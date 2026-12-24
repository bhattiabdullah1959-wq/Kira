# KIRA

A whole-house voice assistant that runs in your own house.

You say **"KIRA"**. A Raspberry Pi in the room hears it, the house's own machine
transcribes it, Home Assistant does the simple things instantly, and a local
Hermes Agent model handles anything that needs a thought. It answers out loud
through Piper. Nothing leaves the LAN by default except the connectivity probe
the optional web gate runs (two public HTTPS URLs every 30 s; see
`KIRA_NET_PROBES` below). An optional tunnel for the iPhone app is the one
exception, and it is off unless you start it ([`docs/phone.md`](docs/phone.md)):
no account, no subscription, no ads, no telemetry, no API keys, MIT licensed.

KIRA rebuilds the day-to-day jobs people actually use a smart speaker for —
lights, scenes, timers, alarms, reminders, lists, weather, questions,
conversation, routines, announcements, multi-room speech, camera intruder
alerts, media and Jellyfin control — plus a wall panel ("KIRA CORE") that a
screen-based assistant does not have, and an optional iPhone app that works
from outside the house (voice or text).

It is not a copy of any product's app, cloud or assets. See
[`replica/recon.md`](replica/recon.md) for what was studied (public feature
documentation only) and [`replica/parity.md`](replica/parity.md) for what is
honestly done.

How it compares with a PC voice assistant such as Open Ultron (features,
privacy, what to borrow and what not to):
[`docs/compare-open-ultron.md`](docs/compare-open-ultron.md).

---

## How it works

```
                    ┌──────────────────────────────┐
  "KIRA, lights off"│  Raspberry Pi satellite      │
  ─────────────────►│  openWakeWord (kira.tflite)  │
                    │  VAD + audio enhancement     │
                    └──────────────┬───────────────┘
                                   │ Wyoming (mic audio, speaker audio)
                    ┌──────────────▼───────────────┐
                    │  Home Assistant (OptiPlex)   │
                    │  Assist pipeline             │
                    │   STT  faster-whisper  ──────┼──┐  (AI box, :10300)
                    │   TTS  Piper           ◄─────┼──┘  (AI box, :10200)
                    └──────────────┬───────────────┘
                                   │ conversation agent (OpenAI-compatible)
                    ┌──────────────▼───────────────┐
                    │  KIRA bridge  (:8787)        │
                    │  1. ask HA's own intents     │──► "Turned kitchen lights off"  ~200 ms
                    │  2. else ask Hermes          │──► multi-step answer           seconds
                    └──────────────┬───────────────┘
                                   │ /v1/chat/completions
                    ┌──────────────▼───────────────┐
                    │  Hermes Agent  (:8642)       │
                    │  homeassistant plugin        │──► HA REST: devices, scenes,
                    │  KIRA skills + memory        │    timers, lists, media
                    └──────────────┬───────────────┘
                                   │ custom endpoint
                    ┌──────────────▼───────────────┐
                    │  Ollama (CUDA)               │
                    │  hermes3:8b-64k + qwen2.5vl  │
                    └──────────────────────────────┘

  Frigate (AI box) ──person──► HA automation ──► bridge /api/intruder
                                              ──► vision model describes
                                              ──► KIRA speaks on the nearest satellite
                                              ──► KIRA CORE shows a red alert

  KIRA CORE (wall tablet) ──WebSocket──► HA (device truth)
                          ──WebSocket──► bridge (pipeline, transcript, camera, health)
```

The routing rule is the important part: **Home Assistant answers first, always**.
"Lights off" is a deterministic intent in a few hundred milliseconds and never
touches the GPU. Only when HA says it does not understand does the text go to
Hermes. That means a dead model never breaks the lights.

## Hardware

| role | hardware | what runs on it |
| --- | --- | --- |
| AI box | Ryzen 5 5500, 32 GB RAM, 500 GB NVMe + 4 TB SkyHawk HDD, GeForce RTX 3060 12 GB (CUDA) | Ollama, Hermes Agent, KIRA bridge, Frigate, faster-whisper, Piper, openWakeWord, KIRA CORE; recordings/media on the HDD |
| HA box | OptiPlex 7020 SFF | Home Assistant OS, Mosquitto, Jellyfin (+ optional Minecraft), the Zigbee dongle |
| Primary satellite | Raspberry Pi 5 | Wyoming satellite + local wake word, USB mic/speaker (or 2Mic HAT) |
| First satellite (optional) | any Debian/Ubuntu PC with a USB mic/speaker | the same Wyoming satellite installer; `--wake-url` to the AI box saves it the wake model |
| Room satellites | Raspberry Pi Zero 2 W (64-bit OS) | Wyoming satellite + local wake word |
| Zigbee | Sonoff Zigbee 3.0 USB dongle (ZBDongle-P/E) | ZHA (default) or Zigbee2MQTT |
| Cameras | any RTSP cameras | Frigate detect + record, snapshots for the vision model |
| Wall panel | any tablet or monitor (Chromebook, iPad, Pi + screen) | KIRA CORE in a browser, fullscreen |
| Phone (optional) | iPhone on iOS 16+ | the KIRA app, sideloaded; voice and text over the optional tunnel ([`docs/phone.md`](docs/phone.md)) |
| Optional | laptop with an NVIDIA eGPU | the brain, when you move it (see gaming mode) |

Twelve gigabytes of VRAM and 32 GB of system RAM are the working budget. The
supplied model is `hermes3:8b` quantised, at 64k context. The 12 GB card gives
the 8B model useful headroom over the old 8 GB reference build, while Frigate's
default CPU detector leaves the GPU to Ollama.

## Repository layout

```
compose/ai-box/       Ollama, Hermes, bridge, Frigate, Wyoming services, panel
compose/ha-box/       HA OS add-on notes + a Debian/Docker variant
config/hermes/        config template, KIRA persona (SOUL.md), ten skills
config/aliases.yaml   one household-owned list of room and device names
config/homeassistant/ Assist wiring: packages, sentences, routines, intruder alert
config/frigate/       cameras, person detection, snapshots
config/ollama/        Modelfile that raises the context window
bridge/               the router between Assist and Hermes (FastAPI + SQLite)
kira-core/            the KIRA CORE wall dashboard (Vite + TS + Three.js + Tailwind)
ios/                  the KIRA iPhone app (SwiftUI, XcodeGen) and its build workflow
scripts/              gaming mode, health check, satellite installers, contrast check
docs/                 setup detail for HA, Ollama, satellites, the HA box, wake word
replica/              the recon/architecture/test/parity/brand record for this build
```

## Quick start

Prerequisites: two Linux machines (or one, if you accept a single point of
failure), Raspberry Pi OS 64-bit on the satellites, Docker + compose on the AI
box, Home Assistant running on the HA box.

### 1. The AI box

```bash
git clone <this repo> kira && cd kira
cp .env.example .env
$EDITOR .env           # HA_HOST, KIRA_HOST, TZ, MQTT_HOST; leave the rest
./install-ai-box.sh
```

The installer asks before installing anything system-wide. It generates the
bridge and Hermes tokens, renders the Hermes config, starts the stack, pulls
`hermes3:8b`, creates `hermes3:8b-64k` with the right context window, and prints
what is still manual.

### 2. The wake word

KIRA has no wake word until you train one (about an hour, free Colab GPU):

**→ [`docs/wake-word.md`](docs/wake-word.md)**

```bash
cp ~/Downloads/kira.tflite config/wakeword/kira.tflite
docker compose --env-file .env -f compose/ai-box/docker-compose.yml restart openwakeword
```

### 3. Home Assistant

```bash
./install-ha-box.sh    # validates your .env, stages the HA files, prints the clicks
```

The UI steps (Wyoming services, the OpenAI-compatible conversation agent pointing
at the bridge, the Assist pipeline, satellite areas) are spelled out in
[`docs/home-assistant.md`](docs/home-assistant.md).

### 4. The satellites

```bash
scp -r scripts/satellite pi@kira-kitchen:~/
ssh pi@kira-kitchen 'bash ~/satellite/pi5-install.sh --name kira-kitchen --yes'

scp -r scripts/satellite pi@kira-hall:~/
ssh pi@kira-hall 'bash ~/satellite/pi-zero-2w-install.sh --name kira-hall --yes'
```

Each script installs the Wyoming satellite, a local wake-word service, and two
systemd units. Then add the satellite in HA as a Wyoming device. Names follow
`kira-<room>` (`--name kira-kitchen` → `assist_satellite.kira_kitchen`). Details,
audio device names, the 2Mic HAT driver and the no-Pi USB-mic path:
[`docs/satellite.md`](docs/satellite.md).

### 5. The wall panel

```bash
# already started by the AI box compose; open it on the tablet
http://<ai-box>:8088
```

Fullscreen it, turn the screen off in the tablet settings, and set it to wake on
touch. KIRA CORE works from the LAN with no internet; fonts are bundled, and the
low-power switch halves the particle count for weak tablets.

**Look at screen** in the Transcript header shares one frame of a screen you pick
(any window, a tab, or the whole display, chosen in the browser's own picker). The
vision model on the AI box reads it, KIRA speaks the answer in the room the panel
is in, and the description joins the transcript. You can also ask by voice — the
route is `POST /api/vision/screen` — and the button is the only part that needs a
browser. The frame is not saved and not logged.

Set the room with `KIRA_PANEL_ROOM=kitchen` in `.env` (or `?room=kitchen` on the
panel's address, which is what a second tablet uses). The top strip shows the room
the panel is using, so a typo shows up before the answer fails to speak. KIRA
looks for the satellite in that Home Assistant area, or whose entity id is that room, then for
`assist_satellite.kira_<room>` from the naming contract. With no room set, it
speaks on `KIRA_DEFAULT_SATELLITE`.

### 6. Cameras (optional but this is the best bit)

Set the RTSP URLs in `config/frigate/config.yml`, put the MQTT credentials in
`.env`, restart Frigate. Then edit the zone coordinates for your own porch. When
Frigate sees a person, HA calls the bridge, the vision model describes them, and
the satellite nearest that camera says something like:

> "Someone at the front door. A person in a dark jacket, carrying a cardboard
> box, standing on the porch."

That description also appears in red on KIRA CORE.

### 7. The iPhone app (optional, works outside the house)

A sideloadable SwiftUI app lets you — and friends you invite — ask KIRA by voice
or text from anywhere. Your AI box gets one optional Cloudflare Tunnel
(`compose/ai-box/docker-compose.tunnel.yml`), which publishes only the bridge.
You create tokens in `.env`: a `guest` token can ask questions and search the
web but cannot touch lights, cameras or settings; an `owner` token can control
the house through the phone API.

**→ [`docs/phone.md`](docs/phone.md)** — tunnel, tokens, invite links, building
an unsigned IPA on GitHub Actions, and sideloading it with Sideloadly/AltStore.

## Manual steps you cannot skip

These need a human, a browser, or a physical device. Everything else is scripted.

Before running `install-ai-box.sh`, mount the 4 TB SkyHawk at `/srv/media` (or
set `KIRA_MEDIA_ROOT` in `.env`) and make it writable by your user. The installer
creates `frigate/`, `music/`, `drop/` and `movies/` under it.

1. **Train the wake word** and drop `kira.tflite` into `config/wakeword/`.
   (A model trained on someone else's voice does not work in your house.)
2. **Flash the Pis** with Raspberry Pi OS Lite **64-bit**, enable SSH and Wi-Fi in
   the imager settings, then run the satellite installer per room.
3. **Plug in the Sonoff Zigbee dongle** on the HA box, then Settings → Devices &
   services → ZHA → add the coordinator. Name your areas — the area names are
   what "the kitchen" resolves to.
4. **Set Ollama's context window** (the installer does it, but verify):
   `docker exec kira-ollama ollama ps` — `CONTEXT` must read `65536`, not `2048`.
   See [`docs/ollama.md`](docs/ollama.md) for the VRAM trade-off.
5. **Create the HA long-lived token** (Profile → Security) and put it in `.env`
   as `HASS_TOKEN`, then re-run `install-ai-box.sh`. Nothing can reach the house
   without it.
6. **Add the conversation agent in HA**: base URL `http://<ai-box>:8787/v1`, API
   key `KIRA_TOKEN`, model `kira`, "Control Home Assistant: **No control**".
7. **Assign satellites to areas** in HA. This is what makes "the kitchen" work.
8. **Point each Echo-era habit at KIRA**: the tablets, the phone shortcuts, the
   Jellyfin client. There is nothing to migrate automatically.
9. **Install the NVIDIA driver and Container Toolkit**, then register Docker:
   `nvidia-smi`, `nvidia-ctk runtime configure --runtime=docker`, and restart
   Docker. See [`docs/ollama.md`](docs/ollama.md).
10. **Wire the routers and DNS** so the tablets reach the AI box by name, and the
    HA box reaches the AI box on 8787/8642/10300/10200/10400/5000.

## Moving the brain / gaming mode

The brain's location is one variable (`OLLAMA_BASE_URL` in `.env`) and one
rendered file. There are two ways to use that:

```bash
./scripts/gaming-mode.sh on        # pause thinking, stop Frigate + Ollama, free the GPU
./scripts/gaming-mode.sh off       # warm the model, restart Frigate, resume
./scripts/gaming-mode.sh remote http://192.168.1.30:11434/v1
                                   # render config, restart Hermes, brain moves to the laptop
```

While paused, every built-in intent still works: lights, scenes, timers, lists,
announcements. Only open-ended conversation is off, and the panel says so.

## Health and logs

```bash
./scripts/healthcheck.sh           # read-only; checks bridge, Ollama, Hermes, HA, voice services, wake model
docker compose --env-file .env -f compose/ai-box/docker-compose.yml logs -f bridge
docker compose --env-file .env -f compose/ai-box/docker-compose.yml logs -f hermes
docker exec kira-ollama ollama ps  # model loaded, context, GPU/CPU split
```

## Privacy

- No service in this repo has an outbound cloud dependency at runtime. There are
  no API keys to obtain, and no account to create.
- Audio goes: satellite → HA → Whisper (your AI box) → HA → bridge → Hermes
  (your AI box). It is transcribed and answered locally and not written to disk
  beyond the rolling transcript in `/data/kira.sqlite3` (200 lines, on the AI box).
- Camera snapshots go to your Frigate and, for the description, to your vision
  model. They are not uploaded anywhere.
- A screen you share with **Look at screen** is turned into one JPEG in the panel,
  sent to that same local model, and dropped. It is not written to disk, not put
  in the transcript, and not in a log line.
- The dashboard is a LAN appliance. It holds a Home Assistant token in
  `config.json` inside its container. Do not publish port 8088 to the internet.
- The bridge port 8787 stays LAN-only unless you start the optional phone-app
  tunnel (`docs/phone.md`). That tunnel publishes only `bridge:8787`, every route
  needs a bearer token, and phone tokens are limited to `/api/phone/*`. Guests
  use the research profile and the gated web search only — never Home Assistant,
  the house Hermes profile, cameras or the household transcript. With the tunnel
  on, phone questions and audio pass through Cloudflare (TLS to its edge, not
  end-to-end); leave it off to keep everything on the LAN.
- `Clear` on the transcript deletes the rolling rows from
  `/data/kira.sqlite3`, not only from the screen.
- The satellite Mute control is the room's do-not-disturb boolean: it silences
  announcements, not the microphone. Listening stays on.
- Room and device names live in `config/aliases.yaml`. The bridge expands a
  known alias before Home Assistant sees it and answers "which room is X"
  locally. If one name is listed for two targets, KIRA asks which one. Other
  unknown room names still go to Home Assistant, which owns the area registry.
- In normal use the internet traffic is NTP, the bridge's connectivity probe
  for the optional web/social gate (`KIRA_NET_PROBES`, two public HTTPS URLs
  every `KIRA_NET_INTERVAL_S` = 30 s), and whatever your own HA integrations do.
  Point `KIRA_NET_PROBES` at a LAN URL to keep the probe inside the house.
  Weather is whatever HA's weather entity provides — if that is a cloud
  integration, that is the leak, not KIRA.

## Troubleshooting

| symptom | first thing to check |
| --- | --- |
| satellite hears nothing | `journalctl -u wyoming-satellite -f` on the Pi, then `arecord -D <mic> ... test.wav` |
| wakes but never answers | HA Assist pipeline: is the conversation agent the KIRA bridge, not the default? |
| "couldn't reach the brain" | `docker logs kira-hermes`; is `API_SERVER_KEY` set and matching? |
| slow, rambling answers | `ollama ps`: context 2048 means the Modelfile did not take; CPU spill means lower `num_ctx` |
| lights work, conversation does not | that is gaming mode or a paused brain — `./scripts/gaming-mode.sh status` |
| camera alert never speaks | Frigate MQTT connected? HA automation firing? bridge log shows `/api/intruder`? |
| panel shows mock data | `config.json` was not written: check the dashboard container's env (`HA_URL`, `BRIDGE_TOKEN`) |
| GPU errors in Ollama | `nvidia-smi` on the host, the NVIDIA Docker runtime, and the compose GPU reservation; see `docs/ollama.md` |

## What is verified, and what is not

Built and tested here: the bridge's routing, auth and degradation paths (140
Python tests, including the phone token roles and the voice path against a local
Wyoming protocol server), the panel's TypeScript build, and its rendered layout,
console cleanliness and accessibility in a headless browser at desktop and phone
widths. The theme passes WCAG AA on every text pair. The default Piper voice was
synthesised through a real `wyoming-piper 2.5.4` server over the Wyoming protocol.

Not verified here, because it needs the physical devices: the wake word on real
microphones, Whisper/Piper latency on your CPU, CUDA model load times, the
satellites' audio devices, Frigate's zones against your cameras, the Zigbee mesh,
and the HA UI integrations (they are config entries, not files). That list is in
[`replica/test-plan.md`](replica/test-plan.md) under "needs hardware".

## Credits

KIRA stands on excellent open-source work: [Home Assistant](https://www.home-assistant.io/)
and its Assist pipeline, the [Wyoming protocol](https://github.com/rhasspy/wyoming)
with [wyoming-satellite](https://github.com/rhasspy/wyoming-satellite),
[openWakeWord](https://github.com/dscripka/openWakeWord),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[Piper](https://github.com/rhasspy/piper),
[Hermes Agent](https://github.com/NousResearch/hermes-agent) (MIT, Nous Research),
[Ollama](https://ollama.com/), [Frigate](https://frigate.video/),
[Jellyfin](https://jellyfin.org/), [Three.js](https://threejs.org/) and
[Tailwind CSS](https://tailwindcss.com/).

The panel's fonts (Orbitron, Rajdhani, JetBrains Mono) are SIL Open Font License
1.1; the licences ship in `kira-core/public/fonts/`.

For context on what was rebuilt: this is an original implementation of a local
voice assistant, built from feature research on a commercial cloud assistant and
used as a feature reference only. No proprietary code, asset, logo, voice, wake
word or cloud endpoint is used, and the dashboard's design is original to this
repo.

## Licence

MIT. See [LICENSE](LICENSE).
