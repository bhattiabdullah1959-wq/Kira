# Build log

One entry per surface/component. "partial" means it is there but something is
missing, and the missing thing is named.

| # | component | surface / flow | status | notes |
| --- | --- | --- | --- | --- |
| 1 | `bridge/kira_bridge/router.py` | F01–F09 | done | HA-first routing, Hermes fallback, paused/offline lines, markdown scrubbing for TTS. 21 tests. |
| 2 | `bridge/kira_bridge/app.py` | C02–C07, F10 | done | OpenAI-compatible completions (JSON + SSE), dashboard API, intruder hook, camera proxy, WS fan-out, bearer auth. |
| 3 | `bridge/kira_bridge/status.py` | C06, C07 | done | sysfs GPU, /proc host metrics, Ollama `/api/ps`, Wyoming `describe`, HA states. Unmeasurable values are null, never zero. |
| 4 | `config/hermes/*` | F03–F09 | done | Config template with one endpoint variable, persona, six skills. Needs a live HA to prove the service names per HA version. |
| 5 | `config/homeassistant/*` | C03–C08, F01–F12 | partial | Packages, sentences, routines, intruder automation written; entity ids are placeholders and **unverified against a live HA**. Config-entry steps (Wyoming, OpenAI agent, pipeline) are UI-only and documented. |
| 6 | `config/frigate/config.yml` | F10, C05 | partial | Two cameras, person filters, zones; detector defaults to CPU and the ROCm/ONNX switch is documented rather than guessed. RTSP URLs are placeholders. |
| 7 | `compose/*` | all | done | Split per machine, no cloud keys, ROCm device passthrough, health checks, HA OS add-on note. Not executed here (no Docker in this environment, no GPU). |
| 8 | `install-ai-box.sh` | setup | done | Preflight, token generation, config render, model create with 64k context, warm-up, health summary. Never installs system packages without `--install-docker`. |
| 9 | `install-ha-box.sh` | setup | done | Validates `.env` against the HA API, stages HA files, prints the exact UI clicks. Cannot install on HA OS by design. |
| 10 | `scripts/gaming-mode.sh` | gaming | done | paused / off / remote <endpoint>; stops Frigate + Ollama to free the GPU, resumes and warms. |
| 11 | `scripts/healthcheck.sh` | ops | done | Core vs non-core checks, exit code for scripts. |
| 12 | `scripts/satellite/*` | F01, C07 | partial | Shared installer + Pi 5 / Zero 2 W wrappers, systemd units, local wake service, model drop-in. Flags depend on the wyoming-satellite version; **not run on a Pi here**. |
| 13 | `docs/wake-word.md` | F01 | done | Colab notebook links, target phrase, threshold tuning, verification. The model itself is trained by the household. |
| 14 | KIRA CORE shell + theme | C01, C02, C09 | done | Vite/TS/Tailwind, tokens only, bundled OFL fonts, boot animation with synthesised sound, low-power switch, responsive grid. |
| 15 | `kira-core/src/orb.ts` | C02 | done | Three.js particle sphere, three rings, waveform; six states mapped from pipeline events; no post-processing pass; CSS fallback without WebGL. |
| 16 | `kira-core/src/live.ts` | C02–C07 | done | HA WebSocket (states, registries, service calls) plus bridge WebSocket (pipeline, transcript, alerts, health), reconnect with backoff, blob frame cache. |
| 17 | `kira-core/src/ui.ts` | C03–C08 | done | Eight panels, delegation for toggles/scenes/transport, markup diffing to preserve focus, aria-live transcript, alert dialog. |
| 18 | `kira-core/src/mock.ts` | C01–C08 | done | Deliberate mock backend for headless/dev use; labelled as mock in the UI. |
| 19 | parity / brand tooling | stage output | done | `replica/parity.py`, `replica/sweep.py`, `scripts/contrast.py`. |

## What was harder than it looked

- **Choosing the bridge design.** Hermes has an OpenAI-compatible server and a
  Home Assistant plugin, so the obvious wiring is HA → Hermes directly. That
  makes every "lights off" cost a model turn and makes the lights depend on the
  GPU. The bridge exists to keep HA first; it is ~600 lines and worth it.
- **Hermes' plugin is a gateway *and* a toolset.** Reading the docs properly
  changed the design twice: the gateway subscribes to state changes (so the
  `watch_domains` filter matters, or the house floods the agent), and the tools
  are behind Tool Search when it is on.
- **Ollama's 2048-token default.** This is the failure that looks like a bad
  model. It is a `num_ctx` that was never raised, and it is why the Modelfile and
  the `ollama ps` check are in three places.
- **Auth on image endpoints.** `<img src>` cannot send a bearer header, so the
  panel fetches frames with `fetch` + `Authorization` and uses blob URLs. Slightly
  more code, no token in a query string or a log.
- **HA areas are not on states.** Room grouping needs the entity and device
  registries (admin only), with a graceful single-group fallback. The first
  version grouped by `entity_id` prefix, which is wrong for anyone who renames
  entities.
- **Testing a voice assistant with no voice hardware.** Hence the mock backend and
  the `kira:alert` window event: the panel's states and the alert path are real
  code, exercised headlessly, rather than a screenshot with fake text in it.

## Deliberately not built

- No second conversational model, no cloud fallback, no telemetry, no accounts.
- No app. The panel and voice are the surfaces.
- No music catalogue. Jellyfin and local media only.
- No write-back to HA scripts from a voice turn (the skill drafts instead).

## Build stage — web, social, music, wanted list (stage 4)

- `bridge/kira_bridge/net.py`, `web.py`, `social.py`, `music.py`, `library.py` added;
  `config.py` and `store.py` extended (12 tables, new import/social/wanted/net
  methods); `app.py` wires the layers, 19 routes and the startup loops.
- Router: HA intents → live-data lookup through `WebTools.ask` → agent. Closed
  gate returns an explicit refusal, never a guess.
- Tests: `bridge/tests/test_layers.py` (28 new) plus the existing suite — **49
  passed**. Covers gate offline/manual, SSRF refusal, provenance, social
  confirmation/expiry/kill switch/guest/rate, music order and fallback, wanted
  CRUD, duplicate/corrupt imports, router web routing.
- Dashboard: `layers.ts` adds the net chip, transcript provenance, source badge,
  library and social panels and toasts without touching the core HUD. `npm run
  build` (tsc + vite) passes.
- Hermes: four skills (`kira-web`, `kira-music`, `kira-library`,
  `kira-social-youtube`), research profile config/SOUL, compose services for
  SearXNG, Chromium and `hermes-research`; `config/secrets/README.md`.
- Docs: `docs/web-social-library.md`; `.env.example` extended.
- Parity: **93.1** (45 counted, 24/24 must-haves). Untested: Docker services,
  real YouTube/Jellyfin/HA, ROCm, satellites.

## Backend stage (stage 5)

- Auth: constant-time token compare (already present) plus per-address failed-attempt
  throttling in HTTP middleware (20 / 5 min, 429 + Retry-After), so new routes
  cannot forget the token check. Tested.
- Input bounds on every free-text route: `/api/command`, `/api/web/ask`,
  `/api/web/search`, `/api/music/play`, `/api/library/items`, social payloads.
- `scripts/db-migrate.sh` applies the checked-in schema idempotently; verified on
  a fresh database (12 tables). `scripts/backup-kira.sh` uses SQLite's online
  backup API, verifies integrity and keeps 14; verified on a migrated copy.
- `replica/backend.md`: auth, database, payments (N/A and why), email (N/A and
  why), job table with failure handling, integration table (official APIs, keys,
  scopes, rate limits), security checklist, known gaps.
- `pip check`: clean. `npm audit --omit=dev`: 0 vulnerabilities.
- Tests: **51 passed**. Parity recomputed after downgrading fake-backed rows:
  **82.9**, must-haves 18/24 — ten must-haves are now honestly `partial`.

## Test stage (stage 6)

- Local proof stack, so the panels are checked with data instead of empty states:
  `scripts/seed-demo.py` (demo wanted list + social log), a `vite dev`-only
  `/api` + `/ws` proxy and `/config.json` injector in `kira-core/vite.config.ts`
  fed by `KIRA_DEV_BRIDGE_TOKEN`. No token in the repository; nothing added to
  `vite build` or the nginx container.
- Ran the bridge on 127.0.0.1:8765 with the seeded database and the panel
  through the proxy. Verified in the cloud browser at 1440×900 and 432 css px:
  `ONLINE` chip with measured latency, five library rows across all three
  statuses, seven social log rows, pending confirmation sheet, UI decline
  (`Not done: declined`), kill-switch round-trip, empty drop-folder toast, no
  overflow, zero console errors and zero 4xx/5xx on a fresh load.
- Fixed from that pass: B16 (chip claimed read-only while writes were enabled;
  SQLite `0/1` was also missed by a strict boolean check) and B17 (redundant
  Bought action on bought/installed rows). B13–B15 record the no-bridge
  misleading states fixed before this stage.
- `kira-core/e2e/layers.spec.ts` + `playwright.layers.config.ts`: live layer
  suite (net chip, rows, log, kill switch, axe) that skips without a running
  dev stack — no API fixtures, so it cannot pass while the bridge is broken.
- `replica/test-plan.md` covers F01–F18 with cases, the executed results and an
  explicit unverified list. `replica/bugs.md` has B01–B17 and a "to check"
  entry for a single unreproduced 503 console line.
- `features.csv`: online/offline chip promoted to `yes` (measured live); wanted
  list, social log and installed tab notes now cite the live run. Parity
  unchanged at **82.9 / 18 of 24 must-haves**, because the newly verified rows
  were already counted as KIRA extras or already `yes`.
- Live spec aligned to the plan: `layers.spec.ts` now carries L-H1–L-H7,
  L-E1–L-E4, L-N1–L-N3 and L-A1 (15 cases), including the pending read-back
  sheet, the UI decline, the unreachable panels, both widths and the API state
  cases. Requests go through the vite proxy with the token from `/config.json`,
  so the suite still has no fixtures; it is listed by Playwright and typechecked
  by `tsc`.

## Diff stage (stage 7)

- `parity.py`: **82.9**, must-haves **18/24**, no open S1/S2. Six must-haves are
  `partial`, all blocked on services or hardware, not on missing code.
- Layout diff: **not applicable**. The original is voice-first with no public
  web UI and no account was used; `replica/screens/` is empty by design, so no
  `imgdiff.py` comparison and no layout blend. The panel is original work.
- Behaviour diff written in `replica/parity.md` for F01–F18: one utterance on
  the happy path, the same as the original; the one regression is voice-authored
  routines (F07), already declared `partial`. No feature claims the original's
  look or trade dress.
- Top five next actions are verification steps with named evidence, not new
  screens: web stack, music fallback, real import, hardware voice loop, one real
  social write.
- Verdict: **not shippable** until the six `partial` must-haves are proven on the
  real boxes; the local core (smart home, timers, lists) is at 100%.

## Entrepreneur stage (stage 8)

- Sample: **110 real reviews across 4 sources** (App Store 70 from Apple's
  official RSS feed, Google Play 20 read in the browser, ConsumerAffairs 8,
  Hacker News 12 retained from 28 read via the official Algolia API), dates
  2022-12-20 to 2026-11-24. Reddit was blocked without an account and is reported
  as unreachable rather than substituted. Sixteen HN comments about cinema
  cameras, robots, Fire tablets, Apple/Siri, Thread/Matter, Amazon retail or
  personal anecdotes were dropped as off-topic and kept with a reason each in
  `replica/reviews-dropped.csv`.
- `replica/reviews.csv` + `replica/themes.json` + `replica/reviews.py`
  (standard library ranker copied in for reproducibility) ->
  `replica/feedback.md`. 70 rows are star-rated; themes are weighted and thin
  themes are marked.
- Control theme tightened before reporting: it now needs a routine/light/timer
  word within 90 characters of a failure word, so privacy mentions and positive
  sentences no longer count. Count fell from 62 to **12/3**; a note in
  `fixes.md` records the correction. Top themes after cleaning: setup and app
  dependency (43/4), churn (16/4), music/playback (20/4), reliability/offline
  (18/3), control (12/3), privacy (13/4), subscription pressure (12/4), wrong
  answers (9/3), ads and "by the way" (9/4), mishearing (7/3), over-talkative
  (5/3, small).
- `replica/fixes.md`: three ranked lists, seven fixes with size/skill/evidence,
  three positioning options (recommended: the appliance not the service), and a
  claims-to-avoid section. Every one of the 21 evidence quotes used was checked as an
  exact substring of its `reviews.csv` row; none is used as a testimonial.
- Six new `features.csv` rows with `original=no` for the fixes (ads guarantee,
  no account/subscription, HUD offline switch, per-room announcement mute, clear transcript,
  stable aliases). Parity is unchanged at **82.9 / 18 of 24**, as intended:
  rows the original does not have are excluded from the score.

## Brand stage (stage 9)

- Name: kept **KIRA** for this private, self-hosted repo after screening 20
  candidates and checking 5. The checks found `maricusik/kira` (a local voice
  assistant), kira-gilt, Kira AI on Play and the Keene `kira` Home Assistant
  integration, so KIRA is explicitly **not cleared for a public launch**;
  Hearthkey, Roomwise, Tala and Lantern also collide. `replica/brand.md` records
  the date, the evidence and the unrun trademark/handle checks.
- Palette: kept the approved cyan HUD (`#38f6ff` core on `#04070d`). This
  deliberately does not satisfy the skill's different-hue-family rule; the
  reason (the panel brief fixed cyan) and the risk are written down in
  `brand.md` rather than hidden. `scripts/contrast.py`: 19/19 AA pairs pass.
- Mark: replaced the cut-ring favicon, which echoed the original's ring, with an
  original bracket-and-node mark; the logo brief forbids rings, gradients and
  borrowed letterforms.
- Voice: three words (plain, warm, exact), five do/don't pairs, and ten panel
  strings rewritten (send, no answer, HA refusal, four empty states, header
  subtitle, composer placeholder, first run). Two "Bridge not reachable"
  strings stay because the live-layer tests assert them.
- Sweep: `python3 replica/sweep.py . --config replica/brand.json` -> **clean**,
  0 name, domain, colour or filename hits. The README now says "a commercial
  cloud assistant … feature reference only" without naming it.
- `npm run build` passes (tsc + Vite; known >500 kB chunk warning only). Parity
  unchanged at 82.9 / 18 of 24.

## Fixes started (post-brand)

- **#1 no-ads reply lint.** New `bridge/kira_bridge/reply_lint.py` strips the
  sentence carrying an advert, upsell or filler offer from HA, web and model
  answers before speech. Narrow patterns: plain "try" or "upgrade" is not
  flagged; a confirmation question is allowed. `SOUL.md` now states "No selling,
  ever". Tests: 11 lint cases, 3 router cases.
- **#4 visible internet-off switch.** The net chip is a `<button>` with
  `aria-pressed`, `data-net`, an action tooltip and a toast. It calls the
  existing `PUT /api/net/offline`, publishes `kira/net`, and restores on a second
  click. Tests: API round-trip plus browser case `L-H8`; the latter is added but
  not run here because the live suite needs Chromium.
- `features.csv` now marks both rows `yes` (both `original=no`, so parity is
  unchanged at 82.9 / 18 of 24). Full bridge suite: **66 passed**. `npm run
  build` passes. Remaining: #2, #3, #5, #6, #7.

## Fixes #2, #3, #5–#7

- **#2 no account/subscription.** The System panel now carries the visible line
  `No account · no subscription · no ads`; README changed to include "no ads";
  `test_api.py` asserts the bridge settings have no account/billing fields.
  Browser `L-H11` checks the line.
- **#3 brevity.** `limit_sentences()` keeps two statements plus one clarifying
  question and runs after the ad lint on HA, web and model answers. `SOUL.md`
  states the limit. Three new lint cases plus a router case.
- **#4 switch (redesigned).** The internet control is now a track-and-thumb
  switch with `role="switch"`, `aria-checked` and the measured state line
  (`on · 87 ms`, `on · no link`, `off · local`). Browser-verified off → on → off
  at 1440 and 432 css px, no horizontal overflow. Screenshots C09–C12.
- **#5 announcement mute.** Satellites rows expose Mute/Resume for the existing
  `input_boolean.kira_dnd_*` booleans and show `idle` / `listening` /
  `announcements off` / `offline`. The copy and HA names say announcements, and the
  panel says listening stays on. `L-H9` and a cloud-browser check cover it; a
  hardware microphone kill is not claimed or tested.
- **#6 clear transcript.** `DELETE /api/transcript` deletes the SQLite rows,
  publishes `transcript_cleared`, and both backends clear their local copy; the
  panel has a one-tap Clear button. API test and `L-H10`; browser check showed
  `Nothing said yet.` and `Transcript cleared.`
- **#7 aliases.** New `config/aliases.yaml`, a stdlib-only `aliases.py`, a
  `KIRA_ALIASES` setting, router expansion before HA/Hermes, and a read-only
  compose mount. `AliasBook.question()` is wired into the router: "which room is
  X" is answered locally and an unknown X asks. A duplicate name is ambiguous:
  it is left unexpanded and asks with both candidates. Other unknown names go
  to HA's area registry. Nine alias tests and eight router tests.
- Checks: **89 passed** in the full bridge suite; `npm run build` passes (known
  >500 kB warning only); parity unchanged at **82.9 / 18 of 24**. The Playwright
  suite was not executed here (Chromium system libraries); the browser checks
  above were run manually in the cloud browser.
