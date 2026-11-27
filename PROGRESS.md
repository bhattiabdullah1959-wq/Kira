# KIRA — progress

Local, self-hosted voice assistant for the house, packaged as two things: a Docker
Compose stack for a normal Linux box (`compose/ai-box`), and a Fedora bootc
appliance image for a dedicated box (`appliance/`). Nothing talks to a cloud
service: no accounts, no API keys, no telemetry.

Last updated: 2026-11-27.

## How this file is used

Stages are small: finish one, show evidence (a command, its output, or a log), commit,
then wait for "continue".

A stage counts as done only when the thing was **run** and its output seen. Anything
else is listed under "Not verified" and never described as working.

## Done — built and exercised

| Area | What exists | Evidence |
| --- | --- | --- |
| Voice stack | Whisper (STT), Piper (TTS), openWakeWord, routed through the bridge | compose file; not run against hardware |
| Brain | Ollama + Hermes with 64k context, `config/ollama/Modelfile` | model create path in installer/`kira models`; not run |
| Brain config | `install-ai-box.sh` renders `config/hermes/config.yaml` on every run through `scripts/render-hermes-config.sh`, so an edited `OLLAMA_BASE_URL`/`HA_HOST` is not left stale | stage-4 run (two installer runs per tree), below |
| Home Assistant | bridge conversation/service calls, announcements, camera→satellite alert map | bridge suite: 89 passed, re-run fresh 2026-11-27 (stage 8) |
| HA staging | `install-ha-box.sh` writes `secrets.yaml` from `KIRA_TOKEN`, skips it (removing any stale copy) when that token is empty, and writes the token verbatim whatever it contains | stage-2 run (4 cases) and stage-3 escaping run, below |
| Panel | `kira-core` status/chat UI | `npm run build` passes, re-run fresh 2026-11-27 (stage 8); not run against a live bridge |
| Gaming mode | pause the brain, free the GPU, move the brain to another host | script logic exercised with stubs |
| `.env` parsing | one parser per tree, never sourced: `scripts/env.sh` (repo) and `appliance/env.sh` (image, at `/usr/local/lib/kira/env.sh`) | `make -C appliance check` green; consumers run against a `.env` with quoted values |
| Version pins | every container on an exact release tag, plus a kernel-exact akmods tag and a digest tag for BIB | 14 manifest lookups, all HTTP 200; a bogus tag returns 404, so the check discriminates |
| Appliances | `appliance/Containerfile`, 3 systemd units, `config.toml`, qcow2 target, `kira-acceptance` | `make check` green; image **not built** |
| Guards | `make check` covers unit names, compose mount paths, `.dockerignore`, `.env.example` sourcing + JSON, single `.env` parser and its sourcing | 8 negative tests, each fails with the expected single reason |
| Installer media root | `install-ai-box.sh` resolves `KIRA_MEDIA_ROOT` once and uses that one value for the existence check, the folder creation and the log line | stage-5 run (3 cases, HEAD vs fixed), below |
| Healthcheck | `scripts/healthcheck.sh` takes one `mktemp` body per run and removes it on exit, so two concurrent runs cannot read each other's responses | stage-6 run (two runs at once, 3 iterations), below |

Stage-2 evidence (`install-ha-box.sh`, HA API stubbed to answer "API running"):

```
A. HEAD version, HASS_TOKEN empty, KIRA_TOKEN=tok-abc123
   secrets.yaml: absent        <- the bug: no file for a box that has a bridge token
B. patched, same .env
   secrets.yaml: present, mode 600, kira_bridge_auth: "Bearer tok-abc123"
C. patched, HASS_TOKEN=hass-xyz, KIRA_TOKEN empty (stale file left by B)
   secrets.yaml: absent        <- stale copy removed, warning printed, exit 0
D. patched, both set
   secrets.yaml: present, mode 600, "Bearer tok-abc123"
```

Stage-3 evidence (`install-ha-box.sh`, HA API stubbed; `secrets.yaml` re-parsed with
PyYAML and the value compared to `Bearer ` + the token from `.env`):

```
A. HEAD (before the fix), KIRA_TOKEN=tok|abc&def
   exit 1, log: sed: -e expression #1, char 31: unknown option to `s'
   secrets.yaml: 0 bytes, mode 644, no kira_bridge_auth line   <- the bug
B. fixed, same token
   exit 0, mode 600, kira_bridge_auth: "Bearer tok|abc&def"
   parsed == "Bearer tok|abc&def"                                        MATCH
C. fixed, KIRA_TOKEN=ab&cd|ef\gh"ij  (pipe, ampersand, backslash, double quote)
   exit 0, mode 600, kira_bridge_auth: "Bearer ab&cd|ef\\gh\"ij"
   parsed == the token from .env, verbatim                              MATCH
D. fixed, KIRA_TOKEN empty, stale file left by C
   exit 0, secrets.yaml: ABSENT        <- the stage-2 gate still holds
```

The file's own bytes carry `\\` and `\"` for case C because the token is escaped for the
YAML double-quoted scalar; PyYAML unescapes it to the one literal token, which is what HA
loads.

Stage-4 evidence (`install-ai-box.sh` run end to end twice per tree: HEAD from
`git archive`, fixed from the working tree. `docker`, `curl`, `nvidia-smi` and
`nvidia-ctk` are stubs because this sandbox has none; `envsubst` is the real 0.21 binary
and the rendering goes through the real `scripts/render-hermes-config.sh`):

```
run 1: .env  OLLAMA_BASE_URL=http://ollama:11434/v1      HA_HOST=192.168.1.10
  both trees, config.yaml mode 600
    base_url "http://ollama:11434/v1"   url "http://192.168.1.10:8123"

run 2: the same .env, edited to
       OLLAMA_BASE_URL=http://192.168.1.30:11434/v1      HA_HOST=10.20.30.40
  HEAD  (if [ ! -f ... ])  base_url "http://ollama:11434/v1"        url "http://192.168.1.10:8123"   <- stale, the bug
  fixed                    base_url "http://192.168.1.30:11434/v1"  url "http://10.20.30.40:8123"    <- re-rendered
  fixed log: render-hermes: wrote config/hermes/config.yaml (endpoint http://192.168.1.30:11434/v1, model hermes3:8b-64k)
  both trees: 0 unsubstituted ${...} left in the file
```

The old code made it worse than plain staleness: `config/hermes/.env` was rewritten on
every run, so `HASS_URL` moved to the new `HA_HOST` while `config.yaml`'s plugin URL kept
the old one — two components disagreeing about where Home Assistant lives.

Stage-5 evidence (`install-ai-box.sh` run end to end on HEAD and on the fixed tree, same
stubs as stage 4; only the media-root section differs between them):

```
defaults of KIRA_MEDIA_ROOT in the installer:  HEAD 2 lines, fixed 1 line

A. KIRA_MEDIA_ROOT=<existing dir>
   HEAD  exit 0  media root: <dir> (frigate recordings, music, drop, movies)
                 dirs created: drop frigate movies music
   fixed exit 0  identical
B. KIRA_MEDIA_ROOT=<path that does not exist>
   HEAD  exit 1  KIRA_MEDIA_ROOT=<path> does not exist. Mount the 4 TB disk there ...
   fixed exit 1  identical message
C. KIRA_MEDIA_ROOT blank in .env
   HEAD  exit 1  KIRA_MEDIA_ROOT=/srv/media does not exist. ...
   fixed exit 1  identical            <- the single default still applies
```

Stage-6 evidence (`scripts/healthcheck.sh` against a fake `curl` that answers all five
HTTP endpoints with the right body and `200`, three listening Wyoming ports and a wake
model present, so a correct run is exit 0 with nothing DOWN):

```
control, one run at a time
  HEAD   exit 0, 0 DOWN        fixed  exit 0, 0 DOWN

two runs at once: run A parked between writing its body and grepping it, 3 iterations
  HEAD   A exit 1, 1 DOWN (bridge DOWN http 200)   B exit 0, 0 DOWN    <- every endpoint answered 200
         B exit 0, 0 DOWN  (same in iterations 2 and 3)
  fixed  A exit 0, 0 DOWN                          B exit 0, 0 DOWN

failure path (two Wyoming ports and the wake model removed, so 4 core checks fail)
  HEAD   exit 1, leaves /tmp/kira-hc-body behind
  fixed  exit 1, leaves 0 /tmp/kira-hc-body.* files   <- trap keeps the exit status
```

`bridge DOWN http 200` is the whole bug in one row: curl got the 200 and the right body,
then grep read run B's body out of the shared `/tmp/kira-hc-body`. The fixed code gives
each run its own file, so the same overlap reports 0 DOWN.

Stage-7 evidence (`make -C appliance image`, 2026-11-27, in the cloud dev container):

```
$ make -C appliance image
sudo podman build --build-arg FEDORA_VERSION=44 --build-arg NVIDIA_DRIVER=nvidia-open \
  --build-arg AKMODS_TAG=main-44-7.1.9-200.fc44 --tag localhost/kira-appliance:latest \
  --file /workspace/.../appliance/Containerfile /workspace/...
sudo: The "no new privileges" flag is set, which prevents sudo from running as root.
make: *** [Makefile:35: image] Error 1            exit 2

podman MISSING   buildah MISSING   docker MISSING
sudo -n: exit 1 ; /etc/subuid: no entry for uid 210459331 ; newuidmap: MISSING
    -> rootless podman is impossible too
free disk on /: 9.7 GB   (the Makefile needs about 15 GB)
```

The build never reached the Containerfile, so this is an environment limit rather than a
build failure: **no image was produced and no line of the Containerfile has been
exercised.**

What could be checked instead — every registry input this invocation passes resolves:

```
quay.io/fedora/fedora-bootc:44                                       HTTP 200
ghcr.io/ublue-os/akmods:main-44-7.1.9-200.fc44                       HTTP 200
ghcr.io/ublue-os/akmods-nvidia-open:main-44-7.1.9-200.fc44           HTTP 200
quay.io/centos-bootc/bootc-image-builder:sha256-a829b782…7319e642    HTTP 200
negative control: fedora/fedora-bootc:44-does-not-exist              HTTP 404
```

Stage-8 evidence (fresh run in this dev container, 2026-11-27. Both trees started with no
dependencies installed, so this is install-then-run: nothing stubbed, no test filtered):

```
$ python3 -m venv /tmp/kira-stage8-venv
$ /tmp/kira-stage8-venv/bin/pip install -r bridge/requirements-dev.txt
exit 0

$ cd bridge && python -m pytest -q
........................................................................ [ 80%]
.................                                                        [100%]
89 passed, 1 warning in 3.29s                                    exit 0

$ cd kira-core && npm ci                 # against the committed 78 505-byte lockfile
exit 0

$ npm run build                          # tsc --noEmit && vite build
vite v6.4.6 building for production...
✓ 26 modules transformed.
dist/index.html                   9.44 kB │ gzip:   2.26 kB
dist/assets/index-D5dMxkQU.css   32.28 kB │ gzip:   6.88 kB
dist/assets/index-D2Op_Bt-.js   531.71 kB │ gzip: 138.60 kB
(!) Some chunks are larger than 500 kB after minification.
✓ built in 1.38s                                                 exit 0
```

Resolved versions on this run:

```
fastapi 0.165.0   uvicorn 0.54.0   httpx 0.29.0   pydantic 2.14.4
pytest 9.2.0      pytest-asyncio 1.5.0
typescript 5.9.3  vite 6.4.6       three 0.170.0        (from package-lock.json)
```

The one pytest warning is pytest-asyncio's `asyncio_default_fixture_loop_scope` being unset
(`bridge/pyproject.toml` sets only `testpaths`/`pythonpath`); Starlette also warns that its
`TestClient` wants `httpx2`. Neither is a failure and neither was silenced. The Vite chunk
warning is three.js in one bundle — the build still exits 0.

`git status --short` after the build was empty: `dist/` and `node_modules/` are gitignored,
so the build left no tracked change.

## Next (in order)

1. **Build the image** on a machine with rootful podman and ~15 GB free (not this dev
   container): `make -C appliance image`, then `qcow2`. Expected first failures: the ublue
   akmods tag/kernel match, or Docker's Fedora repo.
2. **Boot it**: `make -C appliance run`, then `kira-acceptance` inside the VM (and `--ask`
   after `systemctl start kira-models`).
3. **Upgrade path**: `bootc upgrade` → reboot → state intact → `bootc rollback`.
4. **Hardware pass**: HA, Frigate, Jellyfin, RTX 3060, 4 TB disk, satellites.

## Broken / not verified

- **The appliance image has never been built.** `make -C appliance image` was attempted on
  2026-11-27 and stopped on its own first line: no podman/buildah/docker in this container,
  no root (`sudo`: "no new privileges"), no `/etc/subuid` entry or `newuidmap` for a
  rootless fallback, and 9.7 GB free against the ~15 GB the build needs. So nothing in
  `appliance/` has run in a real image: units, symlinked state layout, NVIDIA modules,
  `kira-acceptance`. The four registry tags the build passes were re-verified (HTTP 200;
  a bogus tag returns 404).
- `bootc status` parsing in `appliance/acceptance.sh` was written from memory of the
  format and has never seen real output.
- The Jellyfin tag was verified on its Docker Hub mirror (`linuxserver/jellyfin`);
  `lscr.io` itself has no token endpoint reachable from this dev container, so the
  `lscr.io/...` form in `compose/ha-box` is not directly verified.
- **Python dependency versions are ranges, not pins.** `bridge/requirements.txt` asks for
  `fastapi>=0.115,<1.0` and friends, so a fresh venv resolves to whatever is current —
  today fastapi 0.165.0, uvicorn 0.54.0, httpx 0.29.0, pytest 9.2.0. The 89 tests pass on
  that snapshot, but an earlier report cannot be reproduced from the repo, which is a gap
  against "pin versions of everything". The npm tree is the exception: `npm ci` honours
  `package-lock.json` exactly. Closing this means a constraints file or hash pins, which is
  its own stage, so it is recorded here rather than guessed at.
- `docker compose config` has not been run (no Docker here). Both compose files were
  parsed as YAML instead, and their image lists printed.
- Ollama models are pinned by tag only, not digest — see "Open questions".
- No hardware has been touched: HA, Frigate, Jellyfin, GPU, 4 TB disk.

## Decisions

- **2026-11-25 — package for the box, not the desktop.** A bootc appliance image beats a
  desktop app for a dedicated machine; a desktop tray app is deferred. Record:
  `docs/appliance-decision.md`.
- **2026-11-25 — Fedora N-1 (`fedora-bootc:44`)**, because Docker's Fedora repo trails
  new releases and prebuilt NVIDIA kmods target the current stable kernel.
- **2026-11-25 — NVIDIA via prebuilt signed kmods** (`ghcr.io/ublue-os/akmods-nvidia-open`)
  baked into the same image as the kernel, with a build-time vermagic check so a kernel
  bump fails the build instead of the box.
- **2026-11-25 — the compose file is the single source of truth** for both the appliance
  and the dev path; the appliance adapts read-only `/usr` with symlinks into
  `/var/lib/kira` and `/etc/kira`, including two `.env` symlinks (one for `env_file`, one
  so compose interpolates `${VAR}` from the compose file's own directory).
- **2026-11-26 — `.env` is parsed, never sourced.** It is a compose file of `KEY=value`
  lines and some values are not valid shell (`KIRA_USER_AGENT` has brackets), so
  `. .env` aborted every script under `set -e`. `env_val` strips one layer of surrounding
  quotes, which is what compose's `env_file` parsing delivers.
- **2026-11-26 — one parser per tree, enforced.** `scripts/env.sh` for the repo,
  `appliance/env.sh` shipped at `/usr/local/lib/kira/env.sh` for the image (that tree
  ships separately and does not include `scripts/`). `make check` fails on a duplicate
  definition, a missing source line, or a script that sources `.env`.
- **2026-11-27 — scratch files are per run, `mktemp` plus an `EXIT` trap.** A fixed
  `/tmp/kira-hc-body` let two concurrent `scripts/healthcheck.sh` runs share one response
  body, so a row could read another run's answer (a healthy bridge reported DOWN, and the
  same mechanism would report a broken service OK). The trap removes the file and leaves
  the run's own exit status alone — verified on both the exit 0 and exit 1 paths.
- **2026-11-27 — a value gets one default, in one place.** `KIRA_MEDIA_ROOT` was defaulted
  in the "read every value once" block and again above the media-root check; the second
  copy could disagree with the first (and with what compose interpolates). The existence
  check, the `mkdir` and the log line now all use the single resolved `$KIRA_MEDIA_ROOT`.
- **2026-11-27 — the installer renders `config/hermes/config.yaml` on every run**, not only
  when the file is missing, and calls `scripts/render-hermes-config.sh` rather than keeping
  a second `envsubst` line of its own. `config.yaml` is generated output; the template is
  the source, so re-rendering cannot lose a hand edit worth keeping. This supersedes the
  2026-11-26 "render only when missing" decision, which silently kept an edited
  `OLLAMA_BASE_URL`/`HA_HOST` out of the file. The script stays the standalone re-render
  path (gaming mode calls it too).
- **2026-11-26 — exact release tags, not digests, not `stable`/`latest`.** Every runtime
  image is pinned to a version that upstream actually publishes and that was checked
  against its registry API (table below). A bump is a deliberate one-line change in its
  own commit, and the table is updated in the same commit. Digests are used only where
  upstream publishes no version tag at all (bootc-image-builder).
- **2026-11-26 — the Fedora N-1 exception stays.** quay.io publishes only major streams
  for `fedora-bootc` (43, 44, 45, 46 — no date tags), so `:44` is the most exact tag that
  exists; it is also what keeps the base kernel in the same release as the prebuilt
  modules. Everything else follows the rule above.
- **2026-11-26 — the token is inserted as a `printf` argument, never through `sed` or a
  `${var//pat/rep}` substitution.** `sed "s|…|${KIRA_TOKEN}|"` fails on a `|` (sed rejects
  the expression) and silently rewrites a `&` into the matched text; bash's own
  `${template//pat/$token}` has the same `&` problem in 5.2 (verified on 5.2.37), so it is
  not an escape hatch. The template is split around the placeholder and the token is
  passed as `printf` data, which is literal by construction. The token is also escaped
  for the YAML double-quoted scalar (`\`, `"`) before insertion.
- **2026-11-26 — STT image is `rhasspy/wyoming-whisper`.** The old name
  `rhasspy/wyoming-faster-whisper` has no image on Docker Hub (repo and tags both 404,
  and no GHCR equivalent), so that service could never have pulled. `wyoming-whisper` is
  the published image for the faster-whisper server and takes the same flags.

## Version pins — audited 2026-11-26

Each tag below was resolved with a registry manifest request and returned HTTP 200; the
same request for a deliberately bogus tag returned 404, so the method discriminates.

| What | Pin | Where |
| --- | --- | --- |
| Ollama | `ollama/ollama:0.40.18` | `compose/ai-box` |
| Hermes (brain + research) | `nousresearch/hermes-agent:v0.23.4` | `compose/ai-box` (×2), `.env.example` |
| SearXNG | `searxng/searxng:2026.11.23-a7163d091` | `compose/ai-box` |
| Chromium reader | `zenika/alpine-chrome:124` | `compose/ai-box` |
| Frigate | `ghcr.io/blakeblackshear/frigate:0.18.3` | `compose/ai-box`, `.env.example` |
| Whisper (STT) | `rhasspy/wyoming-whisper:3.9.1` | `compose/ai-box` |
| Piper (TTS) | `rhasspy/wyoming-piper:2.5.4` | `compose/ai-box` |
| openWakeWord | `rhasspy/wyoming-openwakeword:2.1.0` | `compose/ai-box` |
| Home Assistant | `ghcr.io/home-assistant/home-assistant:2026.11.3` | `compose/ha-box` |
| Mosquitto | `eclipse-mosquitto:2.0.23` | `compose/ha-box` |
| Jellyfin | `lscr.io/linuxserver/jellyfin:12.4ubu2604-ls61` | `compose/ha-box` |
| NVIDIA kmods | `ghcr.io/ublue-os/akmods{,-nvidia-open}:main-44-7.1.9-200.fc44` | `appliance/Containerfile`, `appliance/Makefile` |
| bootc-image-builder | `quay.io/centos-bootc/bootc-image-builder:sha256-a829b782…7319e642` | `appliance/Makefile` |
| Fedora base | `quay.io/fedora/fedora-bootc:44` | `appliance/Containerfile` — exception, see above |
| Brain model | `hermes3:8b` → built as `hermes3:8b-64k` from `config/ollama/Modelfile` | `.env.example` |
| Vision model | `qwen2.5vl:7b` | `.env.example` |

Notes on the non-container pins:

- **akmods** is pinned by the kernel it was built for (`7.1.9-200.fc44`), not by `main-44`.
  If Fedora 44 ships a newer kernel before this tag is bumped, the build fails at the
  vermagic check — by design, and the running box keeps its current image. Bump
  `AKMODS_TAG` (Makefile) / `ARG AKMODS_TAG` (Containerfile) to the matching
  `main-44-<kernel>` tag.
- **bootc-image-builder** has no version tags upstream, only `latest` plus digest tags.
  It is pinned to the digest tag that `latest` resolved to when audited.
- **Host packages** (docker-ce, nvidia-container-toolkit) are pinned by the base image
  tag; there are no NEVRA pins, because Docker's Fedora repo prunes old builds and a
  pinned NEVRA would fail to install later. Revisit if a build ever needs bit-identical
  output.
- **Models** are pinned at tag level. `hermes3:8b-64k` is a local model built from
  `hermes3:8b` with the repo's Modelfile, so its content is fixed by the file, but
  re-pulling `8b` is not digest-locked. See "Open questions".
- **How to bump**: change the tag in the file listed, then re-run the manifest check
  (any registry API, `HTTP 200` on the manifest) and update this table in the same
  commit. Do not edit only one of `compose/*` and `.env.example` for the images that
  appear in both.

## Open questions

1. **Model digest pinning.** Should the base models be pulled as
   `hermes3:8b@sha256:…` / `qwen2.5vl:7b@sha256:…`? Doing it properly needs a separate
   `KIRA_BRAIN_BASE` variable, because `KIRA_BRAIN_MODEL` is the *locally built* tag that
   the bridge and panel refer to. Deferred rather than guessed.
2. **Kernel-bump policy for akmods.** The pinned module means a Fedora 44 kernel update
   fails the image build until `AKMODS_TAG` is bumped. Confirm that is the wanted
   behaviour (currently: yes, it is what the vermagic guard is for).

## Commands

```bash
make -C appliance check          # guards; no build, no root
make -C appliance image          # build the image (rootful podman, several GB)
make -C appliance qcow2          # convert to output/qcow2/disk.qcow2
make -C appliance run            # boot it in QEMU (throwaway overlay)
kira-acceptance                  # inside the booted image
```
