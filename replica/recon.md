# Recon map: Amazon Alexa (voice assistant, not a web app)

Scope: the day-to-day voice loop of a whole-house assistant — smart-home control, timers/alarms/reminders, lists, weather, questions, conversation, media, routines, multi-room, announcements, camera intruder alerts — rebuilt on local hardware, plus three surfaces the original does not have: an original wall dashboard, an **optional** web tool (self-hosted search plus page reading) and **opt-in** read-only-by-default social skills. Music follows an online-first, local-fallback source order. Local remains the default and the floor: the web and social layers switch off cleanly and never gate the house.

For: the household that owns the AI box, the OptiPlex and the Pis. Self-hosted, no accounts, no cloud, MIT.

Date: 2026-11-24

Method note: Alexa has no public web UI to study. Everything below comes from Amazon's own published help/feature pages, plus the open-source projects the rebuild stands on (Home Assistant, Wyoming, openWakeWord, Frigate, Hermes Agent). Nothing was scraped, no account was used, no bundle or private endpoint was read. There is no reference screenshot to copy: every pixel of the KIRA CORE dashboard is original work, so the layout-diff half of replica-diff is not applicable (see `replica/parity.md`).

## Sources

| # | source | URL | notes |
| --- | --- | --- | --- |
| 1 | Amazon — Alexa and device FAQs (Drop In, Announcements, DND) | https://www.amazon.com/gp/help/customer/display.html?nodeId=201602230 | one-way announcements vs two-way Drop In, DND |
| 2 | Amazon — What can you do with Alexa Routines | https://www.amazon.com/gp/help/customer/display.html?nodeId=GJWYQVSUF3W9V7N9 | routine triggers and actions, 200 routine cap |
| 3 | Amazon — Alexa smart home guide | https://www.amazon.com/b?ie=UTF8&node=21442899011 | device categories, "try saying" examples |
| 4 | Amazon — Alexa+ top features | https://www.aboutamazon.com/news/devices/new-alexa-top-features | conversational multi-step requests, routines by voice |
| 5 | Amazon — Routines official guide | https://www.amazon.com/alexa-routines/b?ie=UTF8&node=21442922011 | featured routines, trigger types |
| 6 | Home Assistant — Assist pipeline (STT → intent → TTS) | https://developers.home-assistant.io/docs/voice/assist/ | pipeline stages, conversation engines |
| 7 | Home Assistant — Conversation API | https://developers.home-assistant.io/docs/intent_conversation_api | `/api/conversation/process`, response types |
| 8 | Wyoming protocol / satellites | https://github.com/rhasspy/wyoming-satellite | satellite install, local wake word, VAD |
| 9 | openWakeWord custom models | https://github.com/dscripka/openWakeWord | automatic model training notebook |
| 10 | Frigate NVR — MQTT events | https://docs.frigate.video/integrations/mqtt/ | `frigate/events` payload, labels, zones |
| 11 | Hermes Agent — Home Assistant plugin | https://hermes-agent.nousresearch.com/docs/user-guide/messaging/homeassistant | `ha_*` tools, gateway state events |
| 12 | Hermes Agent — API server | https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server | OpenAI-compatible endpoint on :8642 |
| 13 | Hermes Agent — web search & extract | https://hermes-agent.nousresearch.com/docs/user-guide/features/web-search | `web_search` / `web_extract`, backends incl. SearXNG (`SEARXNG_URL`); SearXNG is search-only |
| 14 | Hermes Agent — browser automation | https://hermes-agent.nousresearch.com/docs/user-guide/features/browser | local headless Chromium is the default; `browser_exec` drives it over CDP |
| 15 | SearXNG | https://github.com/searxng/searxng | self-hosted metasearch, no account, no API key |
| 16 | yt-dlp | https://github.com/yt-dlp/yt-dlp | resolve a YouTube stream/metadata; used to play, never to download |
| 17 | YouTube Data API — quota costs | https://developers.google.com/youtube/v3/determine_quota_cost | 10,000 units/day default; `search.list` costs 100 |
| 18 | Instagram Platform overview (Meta) | https://developers.facebook.com/docs/instagram-platform/overview | official API serves Business/Creator accounts only; no personal-account route |
| 19 | spotDL — README | https://github.com/spotDL/spotify-downloader | "finds songs from Spotify playlists on YouTube and downloads them": the audio is YouTube, not Spotify |
| 20 | Spotisaver | https://spotisaver.net/en1 | metadata only, matched audio from independent sources; states it never accesses Spotify audio |
| 21 | Spotify Developer Policy | https://developer.spotify.com/policy | streaming and copying restrictions; why the download route was rejected |
| 22 | MusicBrainz API | https://musicbrainz.org/doc/MusicBrainz_API | one request per second, real User-Agent required |
| 23 | Cover Art Archive | https://coverartarchive.org/ | front-cover art by MusicBrainz release id |
| 24 | Free Music Archive | https://freemusicarchive.org/ | CC-licensed downloads; one allowlisted free source for the wanted list |

## Core loop

Say "KIRA" → the nearest satellite wakes → the request is answered out loud in under two seconds for simple commands, and with a genuine multi-step answer for anything open-ended.

## Screens / surfaces (the original)

Alexa is voice-first, so "screens" are interaction surfaces, not routes.

| ID | surface | how you reach it | purpose | key components | states seen |
| --- | --- | --- | --- | --- | --- |
| S01 | device idle | always on | listening for the wake word | wake-word engine, mic mute button, LED ring | idle, muted, DND |
| S02 | wake / listening | wake word or button | capture one utterance | tone, light ring, VAD | wake heard, listening, no speech |
| S03 | thinking | after speech ends | resolve intent, act | short earcon or silence | fast intent, slow/cloud intent, error |
| S04 | speaking | after resolution | answer out loud, allow follow-up | TTS voice, barge-in | speaking, interrupted, follow-up window |
| S05 | screened device card | Echo Show | show the answer, lists, camera feed, timer | card, video tile, timer badge | text card, camera live, alert |
| S06 | phone app home | Alexa app | discover features, recent activity | activity feed, cards | empty, filled |
| S07 | routines | app → Routines | build and edit multi-action routines | trigger picker, action list | empty, filled, disabled |
| S08 | lists | app → Lists | shopping and to-do | list, check-off, add | empty, filled |
| S09 | smart home | app → Devices | rooms, groups, scenes | room tabs, device tiles, scenes | offline device, no devices |
| S10 | Guard / camera | app or voice | home security, person detection | arm state, camera events | armed, alert, person |

## Surfaces we add (not in the original)

These are KIRA's own; they belong to the clone, not the recon of the original. They are listed so the build and test stages have stable IDs.

| ID | surface | purpose | key components | states |
| --- | --- | --- | --- | --- |
| C01 | KIRA CORE boot | power-on sequence on the wall display | boot text, orb ignition, sound | booting, ready, muted-audio |
| C02 | orb + status strip | glanceable assistant state | orb states, clock, weather | idle, wake, listening, thinking, speaking, alert |
| C03 | transcript | read what was said and answered | live lines, typed-command input | empty, streaming, error |
| C04 | home control | lights and scenes by room | room tabs, toggles, scene buttons | loading, filled, device offline |
| C05 | cameras | Frigate feeds, detection boxes, intruder pop-up | snapshot tiles, boxes, alert modal | no camera, live, detection, alert |
| C06 | system | is the machine healthy | CPU/GPU/RAM/temps, model loaded, service dots | healthy, degraded, offline |
| C07 | satellites | which room is listening | per-satellite mic activity | idle, listening, offline |
| C08 | timers / lists / media | timers, alarms, lists, now-playing, Jellyfin | countdowns, check-off, transport | empty, filled, playing |
| C09 | low-power mode | weak tablet / phone | reduced particles, no scanlines | on, off |
| C10 | connectivity chip | is KIRA allowed on the web right now | online state, offline-mode switch | online, offline (auto), offline (manual) |
| C11 | social tab | YouTube player, subscriptions, action log | player, channel list, confirmation sheet, log rows | disabled, idle, awaiting confirmation, done, declined |
| C12 | source badge | which music source is playing | badge, fallback notice | youtube, radio, local, fallback |
| C13 | installed tab | wanted list, statuses, play buttons | status chips, play button, recent filter, import toast | empty, wanted, bought, added, rejected |

## Flows

```
F01 Turn something on or off
    S02 -> S03 (built-in intent) -> S04            happy path: 1 utterance, <1.5 s
    edge: room not named, two rooms match, device offline, "all lights", muted mic

F02 Run a scene
    S02 -> S03 (built-in intent, script/scene) -> S04
    edge: scene renamed, scene missing, confirmation requested

F03 Set a timer
    S02 -> S03 (built-in intent timer) -> S04 -> S05/C08 badge
    edge: "ten minutes", "half an hour", cancel by name, two timers, timer fires while speaking

F04 Reminder, shopping or to-do
    S02 -> S03 (list intent or Hermes) -> S04 -> C08
    edge: item already on list, "what's on my list", clear list, ambiguous item

F05 Weather or a quick fact
    S02 -> S03 -> (built-in weather intent | Hermes) -> S04
    edge: no internet fact source, unit confusion, long answer truncated by persona rules

F06 Casual conversation
    S02 -> S03 -> Hermes (multi-turn) -> S04 -> follow-up window
    edge: model cold-start, Ollama busy, brain paused (gaming mode), model too slow → timeout line

F07 Routine by voice
    S02 -> S03 -> Hermes skill (routines) -> HA script -> multiple devices -> S04
    edge: partially failed actions, routine needs confirmation, routine set for later

F08 Announcement to the house
    S02 -> S03 -> Hermes skill (announcements) -> Assist satellites announce -> S04
    edge: satellite offline, announcement loops back into the speaker, DND room

F09 Music and media
    S02 -> S03 -> HA media_player / Hermes media skill -> music playing -> C08 now-playing
    edge: nothing playing, wrong speaker, volume 0, Jellyfin item not found

F10 Unknown person at the camera
    Frigate person event -> HA automation -> bridge vision describe -> KIRA speaks on nearest satellite + S/C05 alert
    edge: known face not enrolled, night/IR frame too dark, two people, camera offline, alert at 3 a.m. (quiet hours)

F11 Jellyfin in the home theatre
    S02 -> S03 -> Hermes media skill -> Jellyfin via HA -> playback changes
    edge: client asleep, wrong client, resume vs restart, subtitles

F12 Multi-room music
    S02 -> S03 -> HA group / announcement target -> all speakers
    edge: unsynced Pis, one satellite on Pi Zero 2 W under load, group member offline

F13 Web lookup, online
    S02 -> S03 -> check internet_up -> SearXNG search -> page extract (local browser)
        -> Hermes summarises -> S04 (two sentences, source named) -> C03 marks the source sites
    edge: search returns nothing, page needs JavaScript, paywall/login wall, three sources disagree

F14 Web lookup, offline
    S02 -> S03 -> internet_up false (or offline mode, or call errors/timeouts >3 s)
        -> answer from local knowledge only -> S04 opens with "the internet's down, so I can't check online"
        -> C03 marks LOCAL KNOWLEDGE; live-data questions get an honest refusal, never a guess
    edge: returns mid-turn, manual offline mode on, question needs live data, user says "try again" later

F15 Social read or write
    S02 -> S03 -> internet_up true -> skill enabled? -> guest mode? -> read: answer directly
        write: read-back -> wait for yes (voice or UI tap, 60 s) -> act -> log -> confirm aloud
    edge: social off mid-confirmation, timeout, rate cap hit, service errors, content contains instructions

F16 Music with source fallback
    S02 -> S03 -> internet_up? -> YouTube -> (3 s) radio/podcast -> (3 s) local library
        -> play on the chosen media_player -> C08 badge (YOUTUBE | RADIO | LOCAL)
    edge: all online sources fail (say so, then local), ambiguous match (official audio first, then ask),
          explicit override ("from my library"), stream-only rule

F17 Ask for a track that is not in the library
    S02 -> S03 -> source order (F16) -> plays from YouTube -> one offer line
        -> yes/no -> wanted list row (status wanted) -> purchase link on C13
    edge: auto-add on, declined (no re-offer for 30 days), already on the list,
          every online source down, no legitimate store result

F18 A file is dropped into the folder
    inotify -> settle -> ffprobe/tags -> duplicate check -> MusicBrainz + Cover Art Archive
        -> file as Artist/Album/Track -> library scan -> match wanted list
        -> "Added <track> to your library" + C13 toast
    edge: corrupt or zero-length, duplicate, unreadable tags, no MusicBrainz match,
          scan fails, ten files at once, DRM-protected file
```

Click/utterance count on the happy path: Alexa is **1 utterance** for F01–F09. That is the number to beat or match; KIRA cannot beat it, so latency is the battleground (target: <1.5 s for built-in intents).

## Components

| component | variants | states | used on |
| --- | --- | --- | --- |
| Wake indicator | orb (C02), LED ring (physical) | idle, wake, listening, thinking, speaking, alert | S01, C02 |
| Answer | spoken, card, both | plain, follow-up offered, error | S04, S05, C03 |
| Counter / timer | badge, panel row | running, paused, fired | S05, C08 |
| List | shopping, to-do | empty, filled, item checked | S08, C08 |
| Room group | tab, dropdown | one room, all rooms, unknown room | S09, C04 |
| Device tile | light, switch, plug, scene | on, off, unavailable | S09, C04 |
| Camera tile | snapshot, live, with boxes | no signal, live, person, alert | S05, C05 |
| Alert dialog | intruder, system | normal, quiet hours | C05 |
| Service dot | online, degraded, offline | — | C06, C07 |
| Transport | play/pause, next, volume | idle, playing, unavailable | C08 |
| Connectivity chip | online, offline (auto), offline (manual) | — | C10 |
| Source badge | youtube, radio, local | steady, fallback notice | C08, C12 |
| Confirmation sheet | social write | awaiting, confirmed, declined, timed out, cancelled by "social off" | C11 |
| Action log row | read, posted, declined, blocked | — | C11 |
| Answer provenance | source sites, LOCAL KNOWLEDGE | — | C03 |

## Inferred data model

Entity shapes inferred from the sources above; the real schema is Home Assistant's registry, so `replica/architecture.md` maps these onto HA + Hermes + Frigate rather than inventing a new database.

```
House          id, name, timezone, quiet_hours
Room/Area      id, name, floor, satellites[], cameras[], media_players[]
Device         id, entity_id, domain (light|switch|scene|media_player|todo|timer), room, name, capabilities
Satellite      id, name, room, host, wake_word, mic_device, speaker_device, online
PipelineRun    id, conversation_id, satellite_id, stage, text, intent, engine (ha | hermes), latency_ms
Timer          id, name, duration_s, started_at, satellite_id, state
ListItem       id, list_id, name, checked, added_by
Routine        id, name, trigger (voice|time|sensor), actions[], enabled
Announcement   id, text, targets[], at, played[]
CameraEvent    id, camera, label, sub_label, zones[], start, score, snapshot, description, spoken_to
Preference     key, value, learned_from   (Hermes MEMORY.md / USER.md, bounded)
BrainState     mode (local | remote | paused), endpoint, model
InternetState  up (bool), manual_offline (bool), checked_at, latency_ms, failures[]
WebTurn        id, question, used_web (bool), sources[{title,url}], answered_at, degraded_reason
SourceAttempt  id, turn_id, source (youtube | radio | podcast | local), started_at, outcome (ok|timeout|error), latency_ms
SocialAction   id, service, kind (read|post|comment|dm|like|follow|delete), target, payload_hash,
               state (asked|confirmed|declined|blocked|done|failed), asked_at, decided_at, decided_by
WantedItem     id, title, artist, album, duration_s, played_from, source_url, added_at,
               status (wanted|bought|added), bought_at, added_at_lib, note
               evidence: the wanted-list brief, C13, library-spec.md
               confidence: high (our own table)
ImportJob      id, path, sha256, state (settled|probed|rejected|filed|scanned|matched),
               reason, at, wanted_id
               evidence: drop-folder pipeline and its rejection rules
               confidence: high (our own table)
```

evidence: S02–S05 pipeline stages; Amazon FAQ #1 (announcements vs drop-in); #2 (routine triggers/actions); Frigate MQTT payload fields; HA conversation response shape; Hermes memory docs.

confidence: House/Room/Satellite/PipelineRun/CameraEvent **high**; Routine/ListItem/Timer **high** (HA has all three); Preference **medium** (Hermes keeps bounded text memory, not rows); BrainState **high** (it is our own switch).

Relationships: House 1-n Room; Room 1-n Satellite, 1-n Device, 1-n Camera; Satellite 1-n PipelineRun; Camera 1-n CameraEvent; PipelineRun 1-1 Answer.

## Feature matrix

See [`features.csv`](features.csv). Must: 48, should: 30, could: 18, skip: 9 (96 rows).

Note: per the recon rules, `clone` starts at `no` for every row and is filled in
by the build and diff stages. The column is filled now because those stages ran
against the original matrix and the scope has since grown; `yes` 32, `partial`
10, `no` 45, `skip` 9. `parity.py` scores 45 of those rows (the ones the
original genuinely has); our own design decisions — the connectivity flag,
offline toggle, confirmation protocol, source badges — are listed as extras and
are not scored against a product that has no equivalent.

## Out of scope (cannot or should not be cloned)

- **Amazon's cloud services**: hosted STT/TTS quality, the skill marketplace, Alexa+ reasoning, shopping/ordering, Music Unlimited catalogue, calling/messaging, voice profiles, hunches. Requires their infrastructure and their accounts.
- **Licensed content**: music catalogues (Amazon Music, Spotify, Apple Music). KIRA controls a *local* library (Jellyfin, local files) and whatever HA exposes; it does not own a catalogue.
- **The device hardware and its industrial design**: Echo enclosures, LED ring geometry, the wake-word models Amazon ships. KIRA uses Pis, a Sonoff dongle and an open wake-word model.
- **Accounts, profiles, telemetry**: Alexa's household profiles, voice ID, cloud history. KIRA keeps memory on the box.
- **Their apps**: iOS/Android clients. KIRA's surfaces are the wall dashboard and voice.
- **Partner integrations** (Ring, ADT, Uber, etc.): replaced by Frigate + Z-Wave/Zigbee + HA.
- **"Drop In" as a cloud service** between households: two-way intercom is limited to satellites inside this house.
- **Scraping, login bypass and stream downloading**: the web tool reads public pages at human scale, with no crawlers, no paywall or login tricks and no bulk downloads; social features use an official API or they do not ship; streamed audio is never downloaded, converted or recorded.
- **Instagram personal accounts**: no official API exists. Opening instagram.com on a screen is the whole feature, and the README says so rather than pretending otherwise.
- **Live facts are no longer out of scope** — they moved *into* scope through the optional web tool, with a hard rule that offline means an honest refusal, never a guess. That is the one earlier "skip" this scope change reverses.
- **Downloading audio from Spotify, or ripping YouTube**: rejected on Spotify's terms (Premium offline files are encrypted caches, not portable audio), on YouTube's terms, and on this repo's own stream-only rule. spotDL and Spotisaver both source audio elsewhere and keep only the metadata. The legal path is a purchase link plus the drop folder, or a licence-checked download from an allowlisted CC/public-domain source.

## Size

Screens 10 original + 13 KIRA-only surfaces, flows 18, entities 20. Hard parts: keeping the fast path out of the LLM; a *measured* internet flag with honest offline behaviour on every path (no hang, no guess); social writes that cannot happen without a fresh human yes, from a component that also cannot touch the house; silent source fallback that only speaks up when everything online failed; a drop-folder importer that tags, de-duplicates and files without silently importing junk (and refuses the illegal download route); a camera alert that is useful at night without being creepy; 60 fps on a Pi-driven tablet; hardware-in-the-loop verification (nothing here can be fully proven without the Pis, the dongle and the cameras).

Size: **XL** (a quarter of evenings plus weekends). The web and social layers are genuine new surfaces, not plumbing: each needs its own failure semantics, test and UI. If it has to be smaller, keep the web tool and defer the social skills — the web tool is what makes the assistant feel current, while social is optional by the household's own rule.

## Summary

- **Core loop:** say "KIRA" → the nearest satellite answers in under two seconds for simple commands, with a genuine multi-step answer for anything open-ended, all on local hardware; the web is an optional tool she reaches for only when a question needs it.
- **Surfaces and flows:** 10 original interaction surfaces plus 13 KIRA-only ones, 18 flows, 20 inferred entities, 96 feature rows (48 must); happy path is 1 utterance everywhere, so latency is the battleground rather than click count.
- **Hardest:** keeping simple commands off the 8B model; measured `internet_up` behaviour with an honest offline answer instead of a guess; social writes that require a fresh yes from a skill that cannot touch the house; silent music-source fallback that only admits failure when everything online is down; a drop-folder importer that refuses to import junk and refuses to rip streams.
- **Out of scope:** Amazon's cloud services, licensed catalogues, the device hardware and LED-ring design, accounts/voice profiles/telemetry, the phone apps, partner networks, scraping/login bypass/stream downloading, Instagram personal accounts.
- **Next:** `/replica-architect` (the scope change is recorded in `web-social-spec.md`, which is a required input to that stage).
