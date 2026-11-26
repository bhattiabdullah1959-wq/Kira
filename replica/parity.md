## Parity: 82.9 / 100

features 82.9  (45 counted, must-haves 18 of 24 done)

Not shippable yet: 6 must-have features are not done.

## By area, weakest first
- web                           57.7  (5 features)
- media                         73.8  (9 features)
- voice loop                    75.0  (5 features)
- ui                            75.0  (2 features)
- routines                      85.7  (3 features)
- information                   87.5  (4 features)
- announcements                 91.7  (4 features)
- cameras                       91.7  (3 features)
- smart home                   100.0  (5 features)
- timers                       100.0  (3 features)
- lists                        100.0  (2 features)

## Missing, in build order
- [must] information: Live news scores prices and opening hours, partial  (router detects live-data questions, bridge searches + reads, research profile summarises; closed gate refuses; tested with fakes — downgraded: router path tested with a fake web layer; research profile not run)
- [must] media: Local music when the internet is down, partial  (gate closed skips online entirely; note explains why it is local — downgraded: local adapter faked in tests; Jellyfin not reached)
- [must] media: Online-first music with local fallback, partial  (tested: order, 3 s timeout, silent fall-through, source badge and fallback_from — downgraded: fallback logic tested with fake adapters; real YouTube/HA calls not run)
- [must] web: Answer from its own knowledge when the internet is down, partial  (gate-closed turns go to the local model and the transcript is marked LOCAL KNOWLEDGE — downgraded: depends on the local Hermes/Ollama pair, which is not running here)
- [must] web: Say plainly when live data is unavailable, partial  (explicit refusal line by reason (manual_offline / timeout / error); tested — downgraded: refusal path tested with a fake web layer only)
- [must] web: Use the web only when a question needs it, partial  (HA intents first, then a live-data/"look it up" heuristic, then the agent; house commands never search; tested — downgraded: router tested with a fake web layer; HA and Hermes not run)
- [should] media: Local library kept maintained, partial  (drop-folder importer: ffprobe, tags, MusicBrainz, sha duplicate check, rejects, Jellyfin scan — downgraded: importer tested with injected ffprobe/tagger/scanner; real tools not run)
- [should] media: Play music from YouTube or YouTube Music, partial  (MusicRouter tries yt-dlp search then the HA player; stream only. Not run here: no yt-dlp/HA)
- [should] routines: Create a routine by voice, partial  (drafts the steps into memory and says a file edit is needed; cannot write HA scripts from a voice turn)
- [should] ui: Show where an answer came from, partial  (transcript provenance line: SOURCES or LOCAL KNOWLEDGE from the bridge's web event — downgraded: line implemented and panel verified against a live bridge; no live web turn was produced)
- [should] voice loop: Follow-up without repeating the wake word, partial  (HA returns continue_conversation; satellite must honour it; not verified on a Pi)
- [should] voice loop: Interrupt KIRA while it is speaking, partial  (satellite VAD + echo cancellation configured; real barge-in needs hardware)
- [should] voice loop: Mic mute switch, partial  (per-room DND/announcement booleans and quiet hours; physical mute button is satellite hardware)
- [could] web: Offer to retry when the connection returns, no  (for the specific question it could not check)
- [could] announcements: Two-way Drop In style intercom, partial  (speak-only through a satellite; no live return audio channel)
- [could] cameras: Talk to the person through the satellite, partial  (one-way announcement only; the household cannot hear a reply)
- [could] media: Multi-room audio group, partial  (media_player.join when the speakers support it; no snapcast/sync server shipped)

## Left out on purpose (not scored)
- Voice identification of household members: needs cloud voice profiles; local speaker ID is a research project
- Calling and messaging contacts: requires the cloud service and phone numbers
- Shopping or ordering through the assistant: needs an online retail account and payments
- Skill marketplace: Hermes skills replace it for one household
- Music catalogue and streaming service: licensed content; KIRA plays the local Jellyfin library and links out only
- Cloud history and phone app sync: no accounts by design
- Hunches and predictive suggestions: cloud ML over behavioural history

## Yours, not in the original (not scored)
- Read a web page the household names
- Vision model describes an unknown person
- Jellyfin playback control in the home theatre
- Wall dashboard with orb and live state
- System health panel
- Online or offline indicator in the HUD
- Social tab with player and action log
- Move the brain to another machine
- Pause the AI for gaming
- SearXNG search backend
- internet_up connectivity flag
- Manual offline mode toggle
- Browsing isolated from cameras memory and devices
- Per-service social skills off by default
- Read-only social by default
- Confirmation before any social write
- Social credentials in secrets only
- Secrets guard in git
- Social content treated as untrusted
- Social skills isolated from house and cameras
- Social works only when online
- YouTube voice search and play
- YouTube video summaries from captions
- YouTube subscriptions and new uploads
- YouTube playback through Home Assistant
- Instagram read for professional accounts
- Instagram personal account support
- Other social services optional
- Social privacy kill switch
- Social action log
- Social rate limits and session caps
- Guest mode disables social
- Wanted list stored locally
- Offer to add a streamed track to the wanted list
- Voice control of the wanted list
- Read-only playlist import from Spotify
- Purchase links from legitimate stores
- Downloading audio from Spotify
- Drop-folder auto-import
- Tag and cover-art repair via MusicBrainz and Cover Art Archive
- Library structure and scan trigger
- Match imports against the wanted list
- Skip and report corrupt duplicates or unreadable files
- Installed tab in KIRA CORE

## Layout diff: not applicable

The original is voice-first: it has no public web UI, and its phone app needs an
account this build did not use. `replica/screens/` is empty on purpose (see its
README), so `imgdiff.py` has no reference to compare against and no layout score
is computed. The overall score is therefore the feature score, with no 80/20
blend. KIRA CORE is an original surface; its screenshots in `replica/clone-screens/`
are for its own regressions, not for a similarity target. Pixel parity would be
the wrong goal and the brand stage changes every colour anyway.

## Behaviour diff

Honesty note: the original's column is reconstructed from Amazon's published
help pages listed in `replica/recon.md`. No Echo device, account or app was used,
and nothing was scraped. The clone's column is from this build's tests, the seeded
live run and the code; unrun services are marked.

| flow | original (published) | KIRA | difference | call |
| --- | --- | --- | --- | --- |
| F01 lights/switches | 1 utterance, cloud intent | 1 utterance, HA intent, local | none in use; no cloud account | keep |
| F02 scenes | 1 utterance | 1 utterance, HA scene | same | keep |
| F03 timers | 1 utterance, spoken + device card | 1 utterance, HA timer + panel countdown | panel is extra | keep |
| F04 lists | 1 utterance, cloud list | 1 utterance, HA todo | data stays local | keep |
| F05 weather/facts | cloud answer | HA weather; facts from local model or web tool | local model's world knowledge is older | keep (honest) |
| F06 conversation | Alexa+ cloud reasoning, long context | local 8B, bounded memory, no cloud | slower, less world knowledge, private | keep |
| F07 routines | create/edit a routine by voice or app | runs HA scripts by voice; creating one needs a file edit | **clone is behind** on voice authoring | fix later or keep (documented) |
| F08 announcements | one-way announce, Drop In for two-way | one-way announce to satellites | no return audio channel | keep (Drop In is cloud) |
| F09 media | catalogue subscriptions | HA players + local library + YouTube stream | no catalogue, no purchase | keep (licensing) |
| F10 camera person | Guard, cloud processing, optional familiar-face | Frigate + local vision description, no face ID | no recognition claims; local | keep (better privacy) |
| F11 Jellyfin | n/a | HA Jellyfin player + panel shortcuts | extra | keep |
| F12 multi-room | Echo groups | HA `media_player.join` when supported | no sync server; unsynced Pis are honest | partial |
| F13 web, online | always online, cloud search | optional SearXNG + page read, 3 s budget, sources named | code written; sidecars not run here | verify |
| F14 web, offline | keeps answering from cloud | explicit refusal for live data, `LOCAL KNOWLEDGE` mark | deliberate | keep |
| F15 social | app integrations | opt-in official APIs, read-only default, read-back + fresh yes, kill switch | narrower by design, safer | keep |
| F16 music fallback | catalogue playback | YouTube → radio/podcast → local, 3 s each, silent fall-through | code written; no real media player here | verify |
| F17 wanted track | add to library/favourites | local wanted list + store links, never buys | no purchase path | keep |
| F18 drop folder | n/a | tag, de-duplicate, file, scan, match, report rejects | extra; real tools not run | verify |

Happy path stays at **1 utterance** for F01–F09, the same as the original. The
one place the clone adds work is F07 (authoring a new routine), which is called
out in `features.csv` as `partial`, not hidden.

## Top five to build or verify next

These are must-haves blocked on services/hardware, not missing code. Each has a
specific piece of evidence that would promote it.

1. **Live-data lookup (F13/F14).** Start `searxng`, `chromium` and
   `hermes-research`; ask one live question online and one with the gate closed.
   Evidence: a `SOURCES` line with real titles, then a refusal with `LOCAL
   KNOWLEDGE`. Promotes four `partial` must-haves.
2. **Music source fallback (F16).** On the AI box, play a track through yt-dlp and
   the HA media player; then block YouTube and confirm the silent local fallback
   and the `YOUTUBE` / `LOCAL` badge. Promotes two must-haves.
3. **Real drop-folder import (F18).** Drop one tagged MP3 and one corrupt file;
   confirm filing, Jellyfin scan, wanted match, the spoken line and both quarantines.
4. **Voice loop on hardware (F01–F06).** Measure wake → answer p95 for a built-in
   intent, then follow-up and barge-in on a real satellite. Promotes three
   `should` rows and validates the 1.5 s target.
5. **One real social read and one real write (F15).** With an official YouTube
   Data API key, search; with a service the household actually uses, run one
   write through read-back and confirm. Promotes the remaining social `partial`.

## Verdict

**Not shippable** by this stage's own rule: 6 must-have features are `partial`,
all because their services or hardware were not run here (`web` 57.7, `media`
73.8). Score **82.9** (feature only; layout N/A). There is **no open S1 or S2**;
B01–B17 are fixed and re-checked.

What that means in practice: the code, schema, routes, panel and state machines
are built and tested (51 bridge tests, 15 live layer cases, axe clean), and the
house's local core is at 100% in smart home, timers and lists. The gaps are
integration proofs, not unknown behaviour. The moment items 1–2 above run on the
real boxes, the same weighted calculation puts the score at **91.2** and the
must-haves at 24/24; nothing else needs writing first.
