# KIRA and Open Ultron — a written comparison

Written 2026-12-11 after an Instagram reel promoted "Open Ultron" as a free,
local voice assistant for a PC.

How this was made: I read the reel's caption, then the project's public README
([`codeWithNitish01/OpenUltron`](https://github.com/codeWithNitish01/OpenUltron)),
and compared it with what this repo actually contains. I did **not** install
Ultron and did not read its source, so everything about it below comes from its
README. The reel's "full setup guide" is sent only by direct message, so it was
not part of this comparison.

## Short answer

They solve different problems.

- **Open Ultron** makes one Windows PC talk and act on that PC: apps, windows,
  screen, mail, calendar.
- **KIRA** makes a house talk: many rooms, lights, scenes, media, cameras, Home
  Assistant as the source of device truth, no cloud keys at all.

Ultron is the better demo and the faster install. KIRA is the better appliance
and the only one of the two that answers with no internet and no account.

## Side by side

| | KIRA | Open Ultron |
| --- | --- | --- |
| What it is | Whole-house assistant, packaged as a Compose stack and a Fedora bootc image | A desktop assistant app on one PC |
| Where it runs | AI box (RTX 3060), HA box, Raspberry Pi satellites | Windows 10/11 for the orb and PC control; server also on macOS/Linux |
| Rooms | Many, one satellite each, area-aware | One microphone, one machine |
| Wake word | openWakeWord, but you must train `kira.tflite` yourself | "Ultron" wake word ships with it, runs offline on the CPU |
| Speech in | faster-whisper on the AI box, through Home Assistant | faster-whisper locally |
| Speech out | Piper on the AI box | Edge neural TTS, or offline SAPI |
| Brain | Hermes 3 8B, 64k context, on local Ollama | Free NVIDIA Nemotron and OpenRouter `:free` models through OmniRoute, local Ollama `qwen3.5:2b` as fallback |
| Routing | Home Assistant intents first (~200 ms); the model only sees what HA cannot do | Instant local path for time, volume, media, brightness, lock, app launch (~0.1 s); the model for the rest |
| House actions | Lights, scenes, timers, alarms, lists, routines, announcements, Jellyfin, Frigate person alerts spoken on the nearest satellite | None — no Home Assistant, no devices |
| PC actions | None | Opens and closes apps, moves windows, volume, brightness, files, clipboard, browser automation, reads the screen, Gmail read and draft, calendar by secret iCal, reminders |
| Memory | Rolling transcript (200 lines) in SQLite, Hermes memory | Memory tools, plus a "morning brief" |
| Remote use | LAN only | Telegram bot for text or voice when away |
| Screen | KIRA CORE wall panel, LAN, no internet needed | Floating orb plus full-screen HUD at `localhost:5173/jarvis` |
| Accounts and keys | None. No API keys exist to obtain | NVIDIA developer key (free tier), optional OpenRouter key; OmniRoute login-free locally |
| Data leaving the house | NTP, the bridge's 30 s connectivity probe (two public HTTPS URLs, `KIRA_NET_PROBES`), and whatever your own HA integrations do | The text of each question sent to a cloud model, unless you pick Ollama only |
| Licence | MIT | Apache-2.0 (a derivative of Stanford's OpenJarvis) |
| Age and size | 20+ stages, 122 bridge tests, 54 stub runs, 13/13 mutants | Repo created 2026-11-28, 2 commits at the time of writing |
| Known status | Image never built, no hardware run yet (see `PROGRESS.md`) | Not installed or tested by me |

## What the reel says, checked

| Reel claim | Verdict |
| --- | --- |
| "Someone just built Ultron, and it's completely free" | The repo is real and Apache-2.0. "Free" means free tiers and a local model, not "no accounts". |
| "It lives on your PC" | True, and that is its limit: one PC, Windows-first. |
| "Opens your apps, checks your calendar, reads your emails, sees your screen" | In the README's feature list. Mail needs a Google app password, calendar a secret iCal URL. |
| "Add one free API key" | One key is enough for the cloud brain, but you also install OmniRoute and build a named model combo in its dashboard. |
| "It even works without internet" | Only with the Ollama fallback, and only with the offline SAPI voice. The Edge voice needs the network. |
| "Spoken answer in under a second" | Cloud path only. The README says 2–3 s to the first word on local hardware. |
| "No coding needed, paste the guide into an agent" | The README's steps are a clone, `uv sync`, `npm install`, and editing `cloud-keys.env` and `config.toml`. That is a terminal job, not a paste. |
| Comment for the guide | A funnel. The README has everything the guide would say. |

## Where Ultron is ahead of KIRA

1. **Install.** One PC, one repo, no second machine, no Pi, no Zigbee dongle,
   no Home Assistant.
2. **Wake word out of the box.** KIRA has none until you train one.
3. **It acts on the computer.** Screen reading, app and window control, files,
   clipboard. KIRA cannot do any of this.
4. **Fast local commands.** Volume, brightness, media and app launch answer in
   about 0.1 s without a model.
5. **Remote channel.** The Telegram bot works when you are not home. KIRA is
   LAN only by design.
6. **Guard rails that KIRA only partly has.** Secrets, OTPs and card numbers are
   redacted before anything reaches a cloud model — KIRA has no redaction.
   KIRA's yes-before-acting, kill switch and action log cover social writes
   only, not every side effect.

## Where KIRA is ahead of Ultron

1. **No cloud at all.** Not a free tier, not a router, not an optional key.
   Ultron's "privacy" is a policy; KIRA's is the absence of a client.
2. **A house, not a desk.** Rooms, areas, announcements to the nearest
   satellite, camera alerts spoken out loud.
3. **Device truth stays in Home Assistant.** A dead model never breaks the
   lights; the deterministic path answers first.
4. **An appliance, not a session.** bootc image, systemd units, `kira verify`,
   source stamps, rollback. Ultron is a virtualenv on a desktop.
5. **Pinned and proven.** Every image, apt package and Python wheel is fixed,
   with tests and sabotage runs behind it.
6. **The wall panel.** A screen in the kitchen that shows state, transcript and
   alerts. Ultron's HUD is a browser tab on the same PC as the assistant.

## What KIRA should borrow, in order

Effort is a guess, not a measurement.

1. **Redaction before the model.** Low effort, real value: the bridge already
   sees every utterance. Regexes for e-mail addresses, long digit runs and
   "my password is …" before text goes to Hermes would not weaken anything.
   Note: with no cloud client, this protects only the local model and the
   transcript in SQLite, so it is a privacy-file tidy-up rather than a fix.
2. **An approval gate for actions that are hard to undo.** Low effort. KIRA
   has the pattern for social writes (read-back, fresh "yes" within 60 s, action
   log) but not for house actions; a scene or announcement is harmless, but a
   future unlock, alarm-disarm or file action is not. Better to widen the
   pattern before the first dangerous skill exists.
3. **Look-at-this on demand.** Built on 2026-12-11: **Look at screen** in the
   panel's Transcript header sends one frame of a screen you pick to the local
   vision model and speaks the answer. See `PROGRESS.md`. The same route would
   take a camera frame or a phone photo; that part is not built.
4. **An offline wake-word variant that ships.** Low effort, high risk of
   disappointment: a shipped model is trained on other voices. KIRA's
   train-your-own rule is the correct one; if anything, ship two or three
   pretrained words as a *starting point* and say so.
5. **A settings drawer in the panel.** Low effort, cosmetic. Ultron exposes
   wake word, voice and microphone from its tray app; KIRA edits `.env`.

## What KIRA should not copy

- **Free cloud tiers and OmniRoute.** That is the one thing the reel sells and
  the one thing this project forbids. It would add an account, a key file, a
  Node gateway and a second failure path to save a few hundred milliseconds.
- **The Windows desktop orb and tray app.** `docs/appliance-decision.md`
  already chose a bootc appliance over a desktop app. Nothing here changes
  that.
- **The name and the Marvel look.** "Ultron" is a Disney character; the red
  HUD is a costume. KIRA's identity is already decided in `replica/brand.md`.
- **Its install story.** `uv sync` plus a global npm package is fine for a
  developer's laptop. KIRA installs as images with fixed versions, which is
  what an appliance needs.

## What this changes in the repo

One of the three: look-at-this became **Look at screen** (see `PROGRESS.md`,
2026-12-11). Redaction and the approval gate are recorded as options, not as part
of the ranked plan.
