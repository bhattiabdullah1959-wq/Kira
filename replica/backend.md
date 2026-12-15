# KIRA backend

Stage 5 (`replica-backend`). KIRA is a single-household appliance, not a SaaS:
there are no accounts, no teams, no plans and no email list. This file records
what exists, what deliberately does not, and the evidence for each claim.

## Shape

- **Server**: FastAPI (`bridge/kira_bridge/app.py`), one process, one SQLite file,
  one bearer token (`KIRA_TOKEN`). LAN service; `docs/security.md` says do not
  expose it to the internet.
- **Database**: SQLite in WAL mode with `foreign_keys=ON`, 12 tables
  (`replica/schema.sql`, layers in `store.py`). One writer, guarded by a lock.
- **Jobs**: three in-process loops — internet probe (30 s), drop-folder scan
  (5 s), system status (30 s) — plus the resolver calls inside a request.
- **Clients**: Home Assistant REST, Hermes `/v1/chat/completions` (house and
  research profiles), Ollama, Frigate, SearXNG, Chromium CDP, Jellyfin,
  MusicBrainz, YouTube Data API / yt-dlp.

## Auth

- One long random bearer token, compared with `hmac.compare_digest`. A bridge
  with no token refuses to serve (`503`) rather than run open.
- Failed attempts are throttled per client address: 20 in 5 minutes, then `429`
  with `Retry-After: 60` (`tests/test_api.py::test_failed_auth_is_throttled_per_address`).
- WebSocket auth is the token in the query string, checked before the socket is
  accepted.
- **Not built, on purpose**: sign-up, email verification, password reset, magic
  links, OAuth, sessions, roles/teams, account deletion. There is no user model
  to attach them to; adding them would be a different product. If KIRA is ever
  multi-tenant, this section is the first thing that must change.

## Database

- [x] Schema checked in (`replica/schema.sql`) and applied idempotently at
      startup (`SCHEMA` + `SCHEMA_LAYERS`).
- [x] Migration runner: `scripts/db-migrate.sh` (safe to run twice; verified
      against a fresh file — 12 tables created).
- [x] Access rules: there is one household and one token, so every query is
      already scoped to the whole database. There is no second user to test
      against; the equivalent boundary is the auth test above.
- [x] Seed data: not needed. The UI has its own mock backend
      (`kira-core/src/mock.ts`); the database starts empty and real.
- [x] Backups: `scripts/backup-kira.sh` uses SQLite's online backup API,
      verifies `integrity_check`, and keeps 14. Run it from cron/systemd timer;
      back up `data/music` with the normal file backup. Verified locally against
      a copy of the migrated database.
- [ ] Host-level daily backups: to be enabled on the real ai-box (see the
      Backups section of `docs/ha-box.md` and the header of
      `scripts/backup-kira.sh`).

## Payments

**Not applicable.** KIRA sells nothing, has no plans and stores no card data.
The only money-adjacent feature is store *links* for the wanted list, and the
API is explicit: `POST /api/library/links` returns `payment: "none"`. There is
no Stripe integration, so there are no webhooks to verify, no subscription state
to reconcile and no cancellation flow to get wrong.

## Email and jobs

**Email: not applicable.** No accounts, no digests, no marketing. Notifications
are spoken through Home Assistant and shown on the panel.

Jobs that do exist:

| Job | Trigger | Failure handling |
| --- | --- | --- |
| internet probe | 30 s loop + fresh check per web/social call | records `net_checks` with reason; gate stays closed; no retry storm |
| drop-folder scan | 5 s loop | per-file reject with reason in `import_jobs`; loop continues |
| status collection | 30 s loop | logged; last status kept, never invented |
| web lookup | request | timeout, no-result and parse errors all return a degraded reason |
| social execution | confirmed action | failure recorded on the action (`failed`, reason) |
| import scan | Jellyfin call after filing | failure logged; the file stays filed and the import is not marked scanned |

Times are stored UTC (`...Z`); the panel renders local time.

## Integrations

| Integration | API | Auth | Scopes / key | Limits and notes |
| --- | --- | --- | --- | --- |
| Home Assistant | REST + WebSocket | long-lived token | full HA access for the house profile only | LAN; no cloud |
| Hermes house profile | OpenAI-compatible HTTP | `KIRA_HERMES_KEY` | n/a | LAN; HA tools enabled |
| Hermes research profile | OpenAI-compatible HTTP | `KIRA_RESEARCH_KEY` | n/a | separate port 8643; **no** HA platform, no memory mount |
| Ollama | HTTP | none | n/a | LAN |
| SearXNG | HTTP JSON | none (self-hosted) | `search.formats: [html, json]` | LAN only; `limiter: false`; bridge does the throttling |
| Chromium reader | CDP over HTTP | none | n/a | LAN sidecar, incognito, no downloads |
| YouTube search | Data API v3 `search.list` | API key (optional) | key restricted to YouTube Data API | 100 quota units per call, 10k/day default; **no OAuth, read-only** |
| YouTube fallback | `yt-dlp --flat-playlist` | none | n/a | metadata only; never downloads audio |
| MusicBrainz | web service `/ws/2` | none | User-Agent required | **1 request/second**, enforced in `Library._musicbrainz` |
| Cover Art Archive | HTTP | none | n/a | not written yet (see parity) |
| Jellyfin | REST | API key | library refresh + read | LAN |
| Instagram / X / others | — | — | — | **not integrated.** Instagram needs a professional account and app review; no official audio or feed API is claimed |

No OAuth provider review is pending because no OAuth is used. If a service is
added later, its review timeline goes here before any UI promises it.

## Security checklist

- [x] Secrets only in env vars (`env_file: ../../.env`, gitignored) or
      `config/secrets/` (gitignored except its README); never in the client
      bundle (the panel gets only HA URL/token and the bridge token at runtime).
- [x] Input validated on the server for every free-text route
      (`_required_text`: non-empty, trimmed, ≤2000 chars; titles ≤300), service
      and kind validated by `SocialService`, URLs parsed and host-checked.
- [x] Authorisation on every read and write: one bearer token on `/api/*` and
      `/v1/*`, enforced in middleware so new routes cannot forget it; WebSocket
      checks its own token. No second user exists to test isolation with.
- [x] Rate limits: failed auth (20/5 min per address), social writes
      (`KIRA_SOCIAL_WRITES_PER_HOUR`, default 10), music/social share the
      internet gate.
- [x] Webhooks: none exist, so none are unverified.
- [x] Uploads: the only ingest is the drop folder on the host, not an HTTP
      upload. Type, size, SHA-256 duplicates, ffprobe validity and untaggable
      files are checked; rejects are quarantined.
- [x] No user data in URLs (the bridge token is in a header; the WebSocket token
      is the documented exception) and no secrets in logs.
- [x] Web content is untrusted: research profile has no house tools, page text
      is fenced as data in the prompt, private/loopback URLs refused.
- [x] Dependencies: `pip check` and `npm audit` run in this stage (see below).
- [ ] Privacy policy listing processors: not written. The README states
      "local only, no telemetry"; the processors are SearXNG, the sites it
      queries and MusicBrainz/YouTube when those features are used.

## Verification in this stage

- `pytest -q`: **51 passed**, including the new throttle and input-bound tests.
- `scripts/db-migrate.sh` on a fresh path: applied, 12 tables.
- `scripts/backup-kira.sh` against a migrated copy: integrity `ok`.
- `npm run build`: passes.
- Not run: Docker services, real HA/Hermes/Jellyfin/YouTube, host cron.

## Known gaps (honest)

- Cover art is not written to files; MusicBrainz fills missing title/artist only.
- Spotify playlist import is absent rather than faked.
- Voice commands for the wanted list are not classified by the router yet.
- Auth throttling is in-memory: a restart forgets failures (acceptable for a LAN
  appliance, not for a public service).
- No structured log shipping or metrics endpoint; the panel's status readers and
  container logs are the observability.
