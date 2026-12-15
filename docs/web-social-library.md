# Web, social and the local library

Three optional layers on top of the house assistant. Each is off or empty until
configured, and each fails visibly rather than pretending. The bridge owns every
gate; no model calls the internet, a social API or a media source directly.

## What runs where

| Piece | Where | Job |
| --- | --- | --- |
| `searxng` | ai-box compose | search, JSON only, LAN only, no metrics |
| `chromium` | ai-box compose | headless page reads over CDP, incognito, no GUI |
| `hermes-research` | ai-box compose | second Hermes: web/social tools, **no** HA platform, no household memory |
| `bridge` | ai-box compose | `NetGate`, `WebTools`, `SocialService`, `MusicRouter`, `Library` |
| `kira-core` | ai-box compose | net chip, transcript provenance, library and social panels, toasts |

## Setup

1. `SEARXNG_SECRET`: `install-ai-box.sh` generates a random one in `.env` when
   it is blank. When editing `.env` by hand, set it to `openssl rand -hex 32`.
2. `KIRA_RESEARCH_KEY` in `.env` (any long random string). The research profile
   uses it; the house profile never sees it.
3. `docker compose --env-file .env -f compose/ai-box/docker-compose.yml up -d searxng chromium hermes-research`.
4. `KIRA_JELLYFIN_URL` and `KIRA_JELLYFIN_API_KEY` for library scans.
5. Mount the 4 TB disk at `KIRA_MEDIA_ROOT` (default `/srv/media`). Compose
   bind-mounts `$KIRA_MEDIA_ROOT/drop` and `$KIRA_MEDIA_ROOT/music`; for a local
   development bridge, use `data/dev/drop` and `data/dev/music` as below.
6. Social: leave `config/secrets/` empty until a service is actually wanted.
   One file per secret (`youtube.token`), mode 600.

## Local proof without the AI box

The panels can be exercised against a real bridge process on one machine, with
demo rows and no Home Assistant. This is a development path: `vite dev` proxies
`/api` and `/ws` to the bridge and serves a `/config.json` built from
`KIRA_DEV_BRIDGE_TOKEN`; neither exists in `vite build` or the nginx image.

```bash
python3 -m venv /tmp/kira-venv
/tmp/kira-venv/bin/pip install --require-hashes -r bridge/requirements-dev.lock

mkdir -p data/dev/drop data/dev/music
export KIRA_TOKEN=$(openssl rand -hex 16)
export KIRA_DB=$PWD/data/dev/kira.sqlite3
/tmp/kira-venv/bin/python scripts/seed-demo.py --db "$KIRA_DB"

(cd bridge && KIRA_TOKEN=$KIRA_TOKEN KIRA_DB=$KIRA_DB \
  KIRA_DROP_DIR=$PWD/../data/dev/drop KIRA_MUSIC_DIR=$PWD/../data/dev/music \
  KIRA_REJECTED_DIR=$PWD/../data/dev/drop/rejected \
  /tmp/kira-venv/bin/uvicorn kira_bridge.app:app --host 127.0.0.1 --port 8765) &

(cd kira-core && KIRA_DEV_BRIDGE_TOKEN=$KIRA_TOKEN npx vite --port 3000) &
```

The seed writes five wanted/bought/installed rows and a short social log. The
Social panel still starts from the real database flags: turn social on and
enable a service in the panel (or with `PUT /api/social/{service}/enabled`) to
exercise the confirmation sheet. The demo token lives only in the environment
and the dev process; `scripts/seed-demo.py` and `data/` hold no secrets.

To run the live layer suite against that stack:

```bash
cd kira-core
KIRA_LAYERS_URL=http://127.0.0.1:3000 KIRA_DEV_BRIDGE_TOKEN=$KIRA_TOKEN \
  npx playwright test -c playwright.layers.config.ts
```

## The internet gate

`NetGate` resolves two hostnames and probes two 204 endpoints every 30 s, and
does a fresh check before every web or social call. `PUT /api/net/offline`
forces it closed; the manual switch wins over a successful probe and survives
restarts. The HUD chip reads `ONLINE`, `OFFLINE` or `OFFLINE · MANUAL`, with the
reason and latency in its tooltip.

Live-data questions ("the score", "opening hours", "how much is…") are routed by
the bridge, after Home Assistant's own intents. With the gate closed the answer
is an explicit refusal — never a guess — and the transcript says `LOCAL
KNOWLEDGE`.

## Social

Off by default (`social_off=1`, every service `enabled=0, read_only=1`). A write
needs: service enabled, not read-only, gate up, not guest mode, under the hourly
cap, no other pending action — then a read-back and a fresh yes within 60
seconds. Silence declines. The kill switch voids a pending action immediately and
is re-checked inside execution. Every ask, decision and result is in
`social_actions`.

YouTube is the only service wired today, read-only search, via the Data API key
or `yt-dlp` metadata. Instagram is professional accounts only and is not
configured; nothing else is claimed.

## Music

Order is YouTube → other online → local Jellyfin, with a 3 s timeout per source.
A failure moves on silently; the household hears about it only when every online
source failed, and then it is one sentence. `override: "local"` skips online.
Stream only: the router resolves and asks Home Assistant to play, and never
downloads audio.

## The wanted list and the drop folder

Streamed tracks can be added to a local wanted list (offer, auto-add setting, or
"install this to my music album"). Links are store searches only —
`payment: "none"` is part of the response — and KIRA cannot buy.

Purchases land in `$KIRA_MEDIA_ROOT/drop`. A 5 s watcher checks the file has stopped
growing, hashes it (sha256), runs `ffprobe`, reads tags with mutagen, falls back
to MusicBrainz for missing title/artist (1 req/s, real User-Agent), moves it to
`$KIRA_MEDIA_ROOT/music/Artist/Album/Title.ext` with a sidecar JSON, triggers a Jellyfin
scan, and marks a matching wanted item **added**, speaking "Added <track> to your
library." Duplicates, corrupt files and untaggable files go to
`$KIRA_MEDIA_ROOT/drop/rejected` with a reason and a toast; nothing is imported silently.

## Endpoints

`GET /api/net`, `PUT /api/net/offline`, `POST /api/web/ask`, `POST
/api/web/search`, `POST /api/web/read`, `GET /api/social/actions`, `POST
/api/social/request`, `POST /api/social/{id}/confirm`, `PUT /api/social/off`,
`PUT /api/social/{service}/enabled`, `POST /api/music/play`, `GET|PUT
/api/music/sources`, `GET|POST /api/library/items`, `PATCH|DELETE
/api/library/items/{id}`, `POST /api/library/links`, `POST /api/library/import`,
`GET /api/library/jobs`. All require `Authorization: Bearer $KIRA_TOKEN`.

## What is not verified here

No Docker, GPU, Home Assistant, Jellyfin, YouTube or Chromium sidecar in this
environment. Search, page reads, social confirmation, the gate, source order and
the importer are unit-tested with injected fakes; the compose services and the
real YouTube/Jellyfin calls are not. The "What is verified, and what is not"
section of `README.md` lists what still has to be run on the real boxes.
