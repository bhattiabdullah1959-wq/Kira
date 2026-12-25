# The KIRA iPhone app (remote use)

A small SwiftUI app that lets you — and a few friends — talk to KIRA when you are
not on the house network. It records your question on the phone, sends it over
HTTPS to your AI box, and plays back the spoken answer. The voice work still
happens in your house: Whisper transcribes, KIRA answers, Piper speaks.

Nothing here needs a cloud account except the optional Cloudflare Tunnel that
gives the bridge a public HTTPS address (Cloudflare's free plan is enough, with
a domain on Cloudflare).

## How it works

```
 iPhone app (KIRA)
   │  HTTPS  —  Kira-unsigned.ipa → sideloaded with Sideloadly/AltStore
   ▼
 Cloudflare Tunnel  (cloudflared, optional compose file)
   │  only  bridge:8787  is published
   ▼
 KIRA bridge  /api/phone/me · /api/phone/chat · /api/phone/voice
   │  WAV 16 kHz mono → whisper :10300 → router → piper :10200 → WAV back
   ▼
 Home Assistant (owner only)  |  research Hermes + web gate (guests)
```

Two kinds of phone token, chosen per person in `.env`:

| role | can do | cannot do |
| --- | --- | --- |
| `guest` | ask questions by voice or text; web searches go through the gated search and the research profile | control lights or media, read cameras, change settings, use the house Hermes profile, appear in the household transcript or the owner's web log |
| `owner` | everything the house router does (Home Assistant intents + Hermes) through the phone API | touch the panel API, cameras, WebSocket or settings (those stay `KIRA_TOKEN` only) |

Both roles are accepted **only** on `/api/phone/*`. Every other route still
requires `KIRA_TOKEN`. The tunnel therefore never needs to publish the wall
panel, Home Assistant or Frigate.

## 1. Give the bridge a public HTTPS address

Use Cloudflare Tunnel (the container is pinned in
`compose/ai-box/docker-compose.tunnel.yml`):

1. Put your domain on Cloudflare (any registrar, free Cloudflare plan). It only
   needs one subdomain, e.g. `kira.example.com`.
2. Cloudflare dashboard → **Zero Trust → Networks → Tunnels → Create a tunnel**
   → **Cloudflared** → name it `kira-phone`. Copy the token shown on the
   install page.
3. Add the token to `.env`:

   ```bash
   KIRA_TUNNEL_TOKEN=<token from step 2>
   ```

4. In the tunnel, add a **Public hostname**:
   - Subdomain: `kira` (or whatever you chose)
   - Domain: your domain
   - Service: **HTTP** → `bridge:8787`

   Do not point it at `kira-core:80`, `192.168.1.10:8123` or Frigate.
5. Start the stack with both compose files:

   ```bash
   docker compose --env-file .env \
     -f compose/ai-box/docker-compose.yml \
     -f compose/ai-box/docker-compose.tunnel.yml up -d
   ```

6. Check it from a phone on mobile data (Wi-Fi off):

   ```bash
   curl https://kira.example.com/healthz
   # {"ok":true,"service":"kira-bridge","version":"1.0.0"}
   ```

   `/healthz` is the only public route; everything else asks for a token.

Keep port 8787 closed on your router. For a quick test without a domain,
`cloudflared tunnel --url http://localhost:8787` prints a random
`*.trycloudflare.com` address. It changes each run, so use it only for a test.

> **Privacy note.** With the tunnel on, your questions and audio travel over TLS
> from the phone to Cloudflare and on to the bridge. Cloudflare terminates TLS at
> its edge, so it is encrypted in transit but not end-to-end to the AI box. Keep
> the tunnel off (and use the LAN address) if that trade is not for you. The
> voice processing itself stays on the AI box.

## 2. Create tokens for you and your friends

Each entry is `name:role:token`, separated by commas. Tokens must be at least
16 characters; make them random:

```bash
openssl rand -hex 24          # run once per person
```

Example `.env`:

```bash
KIRA_PHONE_TOKENS=me:owner:<your token>,alex:guest:<alex token>,sam:guest:<sam token>
KIRA_PHONE_RATE_PER_MIN=12    # default: requests per minute per token
KIRA_PHONE_MAX_CONCURRENT=2   # default: phone turns (chat or voice) running at once
```

Apply it by recreating the bridge (it reads `.env` at container creation):

```bash
docker compose --env-file .env \
  -f compose/ai-box/docker-compose.yml \
  -f compose/ai-box/docker-compose.tunnel.yml up -d --force-recreate bridge
```

- Give `guest` tokens to friends. They can ask KIRA anything, including live
  questions that use the web gate. They cannot reach the house router, the
  homeassistant plugin, cameras, settings or the household transcript.
- Use an `owner` phone token for your own phone. It can control the house, so
  treat it like a house key. A separate owner phone token is better than putting
  `KIRA_TOKEN` on the phone: revoking it means deleting one entry and recreating
  the bridge.
- Revoke a token: remove its entry from `KIRA_PHONE_TOKENS`, recreate the
  bridge, and have the person sign out (or just delete the token from `.env` —
  old tokens stop working at once).
- The bridge rate-limits each phone token (default 12 requests a minute, HTTP
  429 after that). `phone_chat`/`phone_voice` from the same token share it.
- Twenty bad token guesses from one address do not lock out a valid token: the
  bridge checks the token before it counts a failed attempt, so a stranger
  cannot block your friends while the tunnel shares one client address.

### How many people can use it at once

- **Number of people (tokens):** no hard limit. Add as many entries as you need.
- **Per person:** `KIRA_PHONE_RATE_PER_MIN` requests a minute (default 12).
- **At the same time:** `KIRA_PHONE_MAX_CONCURRENT` phone turns, chat or voice
  (default 2). A caller over that limit gets HTTP 503 `Kira is busy right now.
  Try again in a moment.` at once instead of waiting in a long queue.
- **Real ceiling:** the AI box has one RTX 3060 12 GB and one whisper/piper
  pair. One or two voice conversations at a time is the expected load; more
  friends can use KIRA, but they wait for a free turn slot. Home Assistant
  voice turns on the satellites are separate and still share the same GPU.

## 3. Build the IPA and sideload it

The app is in [`ios/`](../ios). It uses SwiftUI and AVFoundation only — no
third-party packages. Building and signing need macOS or GitHub's macOS runner;
sideloading works from Windows, macOS or Linux.

### Option A — GitHub Actions (no Mac needed)

Push this repo to GitHub. The workflow **iOS unsigned build**
(`.github/workflows/ios.yml`) runs on every push to `ios/` or when you press
**Run workflow**. It:

1. downloads the pinned XcodeGen 2.49.1 release (checked against its SHA-256)
   on a `macos-15-intel` runner,
2. generates `Kira.xcodeproj` from `ios/project.yml`,
3. builds `Kira.app` for `iphoneos` with `CODE_SIGNING_ALLOWED=NO`,
4. packages it as `Kira-unsigned.ipa` and uploads it as the artifact
   `Kira-unsigned-ipa`.

Download the artifact and unzip it to get `Kira-unsigned.ipa`.

### Option B — Xcode on a Mac

```bash
brew install xcodegen
cd ios
xcodegen generate
open Kira.xcodeproj
```

Choose the `Kira` scheme, select your iPhone (iOS 16 or newer), set your own
bundle identifier and signing team if Xcode asks, and press Run. Xcode signs it
with your Apple ID and installs it directly.

### Sign and install the unsigned IPA (Sideloadly, AltStore, …)

1. Install [Sideloadly](https://sideloadly.io/) on your computer.
2. Connect the iPhone with a cable.
3. Drag `Kira-unsigned.ipa` into Sideloadly, enter your Apple ID, press **Start**.
4. On the iPhone: **Settings → General → VPN & Device Management** → trust your
   Apple ID certificate.
5. Open **KIRA**.

A free Apple ID signs an app for 7 days; re-sign with Sideloadly when it stops
opening. A paid Apple Developer account signs for up to a year. AltStore does the
same job. The app needs iOS 16 or newer and a microphone.

> **Build status:** the GitHub Actions workflow builds this app and uploads
> `Kira-unsigned-ipa` (verified 2026-12-25, run 51703065878, Xcode 16.4). It has
> not been sideloaded or run on an iPhone, and the redesigned screens have not
> been seen on a real display yet. If the workflow's artifact upload fails with
> a GitHub service timeout, re-run the failed job.

## 4. Connect the phone

On first launch the app asks for two things:

- **Server address**: `https://kira.example.com` (the tunnel hostname). On the
  home LAN, `http://<ai-box>:8787` can be used instead — but only if you keep the
  tunnel off or use the same address everywhere.
- **Your token**: the `guest` or `owner` token you were given.

The app calls `GET /api/phone/me`, saves the token in the iPhone Keychain and
opens the chat. After that it reconnects by itself: on launch, when it comes
back to the foreground, and whenever the network path changes. The status dot in
the top bar shows connected / connecting / offline.

### Invite link (one tap)

Send a friend their URL and token as one link:

```bash
python3 - <<'EOF'
from urllib.parse import urlencode
url = "https://kira.example.com"
token = "PASTE_THEIR_TOKEN"
name = "Alex"
print("kira://connect?" + urlencode({"url": url, "token": token, "name": name}))
EOF
```

Tapping the link opens KIRA, fills the form and connects at once. The app only
accepts invite links whose `url` uses `https://`; an `http://` link is refused,
and a bad link does not break a connection that already works. The link
contains the token, so send it privately (not in a group chat). If it leaks,
remove that entry from `KIRA_PHONE_TOKENS` and recreate the bridge.

### Using the app

- **Chats (side drawer):** tap the sidebar button (top left) to open the chat
  list. **New chat** starts a fresh thread; tap a chat to reopen it; long-press
  a chat to delete it. Chats are saved on the phone only and are deleted when
  you sign out (or when a different person signs in).
- **Chat mode:** the default view. Type in the field and press send, or tap the
  microphone button to ask by voice. Your messages sit in bubbles on the right;
  KIRA's answers are plain text with a small engine label.
- **Talk mode:** tap **Talk** in the top bar to switch. The Kira orb fills the
  screen: it pulses when idle, reacts to your voice while listening, spins fast
  and turns violet while thinking, and shows a waveform while the reply plays.
  Tap the round microphone button to start, tap stop to send. The last exchange
  is shown under the orb, and the **Spoken replies** pill below the button turns
  voice playback on or off. The app records 16 kHz mono WAV, uploads it to
  `/api/phone/voice`, and plays the WAV reply when spoken replies are on. In
  iPhone **Low Power Mode** the orb drops to 20 frames a second and half the
  particles so older phones stay smooth; it also pauses while KIRA is in the
  background.
- **Settings** (gear in the side drawer): shows your name and role, lets you
  change the server or token, toggle spoken replies, and sign out.

## 5. API (for debugging)

All phone routes take `Authorization: Bearer <phone token>`; `KIRA_TOKEN` also
works.

| route | body | returns |
| --- | --- | --- |
| `GET /api/phone/me` | — | `{name, role, voice, version}` |
| `POST /api/phone/chat` | `{"text": "...", "speak": true}` | `{text, reply, engine, audio, audio_mime}` |
| `POST /api/phone/voice` | raw audio body (WAV, m4a, …) | `{transcript, text, reply, engine, audio, audio_mime}` |

`audio` is base64 WAV (Piper's own sample rate, 22.05 kHz for medium/high
voices), or `null` when TTS is off or the Piper service did not answer.

```bash
curl -s https://kira.example.com/api/phone/me -H "Authorization: Bearer $TOKEN"
curl -s https://kira.example.com/api/phone/chat \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"text": "what is the capital of France", "speak": false}'
curl -s https://kira.example.com/api/phone/voice \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: audio/wav' \
  --data-binary @question.wav
```

Limits: 10 MB per recording, 60 seconds of audio after decoding, 2000 characters
per chat message, `KIRA_PHONE_MAX_CONCURRENT` phone turns at once (default 2),
and `KIRA_PHONE_RATE_PER_MIN` requests a minute per token (default 12).

## 6. Troubleshooting

| symptom | first thing to check |
| --- | --- |
| "Cannot reach KIRA" on mobile data | `curl https://kira.example.com/healthz`; is the cloudflared container running? Is the public hostname `http://bridge:8787`? |
| "KIRA refused this token" (401) | token typo, or it was removed from `.env`; recreate the bridge after editing `.env` |
| "This token cannot use that action" (403) | a phone token was used on a non-phone route, or the role is wrong |
| "Too many requests" (429) | wait a minute, or raise `KIRA_PHONE_RATE_PER_MIN` |
| "Kira is busy right now" (503) | `KIRA_PHONE_MAX_CONCURRENT` turns are already running; wait a moment, or raise that value if the box has room |
| 502 "speech recognition is not available" | `docker logs kira-whisper`; the bridge reaches whisper at `whisper:10300` |
| reply arrives but no sound | Piper down (`docker logs kira-piper`), or **Speak replies** is off |
| guest says "I can't reach the brain" | `docker logs kira-hermes-research`; the research profile is separate from the house brain |
| `docker compose` complains `set KIRA_TUNNEL_TOKEN` | the token is blank in `.env`; set it or leave out the tunnel compose file |
