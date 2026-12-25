# KIRA — progress

Local, self-hosted voice assistant for the house, packaged as two things: a Docker
Compose stack for a normal Linux box (`compose/ai-box`), and a Fedora bootc
appliance image for a dedicated box (`appliance/`). Nothing talks to a cloud
service: no accounts, no API keys, no telemetry.

Last updated: 2026-12-25.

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
| Home Assistant | bridge conversation/service calls, announcements, camera→satellite alert map | bridge suite: 140 passed, re-run fresh 2026-12-24 (phone app) |
| HA staging | `install-ha-box.sh` writes `secrets.yaml` from `KIRA_TOKEN`, skips it (removing any stale copy) when that token is empty, and writes the token verbatim whatever it contains | stage-2 run (4 cases) and stage-3 escaping run, below |
| Panel | `kira-core` status/chat UI | `npm run build` passes, re-run fresh 2026-11-27 (stage 8); not run against a live bridge |
| Phone app | bridge `/api/phone/*` with `guest`/`owner` tokens and Wyoming voice (whisper + piper); SwiftUI app in `ios/` with KIRA theme, chat sidebar, Chat/Talk switch, native orb (Low Power Mode guard) and app icon; optional Cloudflare Tunnel compose file; `docs/phone.md` | bridge suite: 145 passed (22 phone tests, fake local Wyoming server, real ffmpeg decode; review fixes below); app **compiles on GitHub Actions** (run 51703065878, then 51705806728 after the orb low-power guard; artifact `Kira-unsigned-ipa`, 15 Swift files + app icon); **not sideloaded, UI not viewed; see below** |
| Gaming mode | pause the brain, free the GPU, move the brain to another host | script logic exercised with stubs |
| `.env` parsing | one parser per tree, never sourced: `scripts/env.sh` (repo) and `appliance/env.sh` (image, at `/usr/local/lib/kira/env.sh`) | `make -C appliance check` green; consumers run against a `.env` with quoted values |
| Version pins | every container on an exact release tag, plus a kernel-exact akmods tag and a digest tag for BIB | 14 manifest lookups, all HTTP 200; a bogus tag returns 404, so the check discriminates |
| Appliances | `appliance/Containerfile`, 3 systemd units, `config.toml`, qcow2 target, `kira-acceptance` | `make check` green; image **not built** |
| Guards | `make check` covers unit names, compose mount paths, `.dockerignore`, `.env.example` sourcing + JSON, single `.env` parser and its sourcing | 8 negative tests, each fails with the expected single reason |
| Release verdicts | `kira verify`, `kira-acceptance` and `kira update` all ask `appliance/checks.sh`: six facts about what the box runs, five about whether it works (healthz, media mount, ownership, `.env` mode, secrets present). 54 runs in `appliance/test/run.sh` (39 verdicts, 15 stub refusals) assert every one, every `kira` verb, `kira prepare`'s second run, `--json` and every guard, run by `make check` | passes against a stub engine; no image built, no container started, no real curl or mountpoint |
| Suite sensitivity | `make mutants` breaks thirteen behaviours in a temporary copy — stamps, verdicts, an unhealthy bridge, an ownership mismatch, an empty secret, warnings, a guard, a fatal error — and requires the suite to fail in the assertion each mutation names | 13/13 caught in 68 s; a mutation that changes nothing is refused before any suite run |
| Shell lint | `make check` runs `shellcheck -x --source-path=SCRIPTDIR` (0.11.0) and `shfmt -i 2 -ci -d` (3.14.1) over 23 shell files: the 12 in `appliance/`, the 9 in `scripts/` (including `satellite/`) and the 2 root installers `install-ai-box.sh` / `install-ha-box.sh`. All lists are wildcards, so a new script is gated on arrival | 25 findings fixed, then clean; an unquoted expansion, an indented line and an unguarded `cd` each fail the gate |
| Installer media root | `install-ai-box.sh` resolves `KIRA_MEDIA_ROOT` once and uses that one value for the existence check, the folder creation and the log line | stage-5 run (3 cases, HEAD vs fixed), below |
| Healthcheck | `scripts/healthcheck.sh` takes one `mktemp` body per run and removes it on exit, so two concurrent runs cannot read each other's responses | stage-6 run (two runs at once, 3 iterations), below |
| Bridge deps | `bridge/requirements.lock` (runtime) and `requirements-dev.lock` (tests): every transitive package at `==` with sha256 hashes, generated by pip-tools; `bridge/Dockerfile` installs with `--require-hashes` | stage-9 run (fresh venvs from both locks, plus a tampered-hash control), below |
| Bridge base image | `bridge/Dockerfile` builds on `python:3.12-slim@sha256:191083cd…1b4b` (a real image index, not a tag: Python 3.12.16), so the OS layer is fixed too | digest resolved at the registry, HTTP 200 with a 404 control (stage 10), below |
| Bridge apt layer | `bridge/apt-pins.txt` pins ffmpeg and its 204 dependencies at exact `=` versions, installed from `snapshot.debian.org` at `20261123T000000Z` | apt resolved the closure against that snapshot and the base image's own dpkg status; every pin checked against the index, and a wrong pin refused (stage 11), below |
| Refresh path | `kira update` rebuilds the two images built from source (bridge, kira-core), reports the before/after image IDs and restarts the stack; `kira.service` deliberately never builds | 8 cases against a stub `docker` (stage 12), below |
| Refresh visibility | `kira update` hashes each image's build inputs — the Dockerfile, and with it the base reference — into the `kira.sources` image label, then reads the label back off each image it built and **refuses to restart the stack** if it is missing or does not match, and after the restart **compares each container's image ID with the image it just built** rather than trusting `compose up`'s exit status, printing each service's tag ID before and after the build so a one-tag move is visible; `kira-acceptance` compares the same label with the sources this release ships for the bridge **and** the panel, so a forgotten `kira update` shows up as WARN (never a failure) | stub runs: 5 cases (stage 15) + 4 cases (stage 16), below |
| On-box verifier | `kira verify` runs the stamp and container checks against the running engine and prints PASS/FAIL per step, exit 1 on any FAIL — the checklist below, mechanised, changing nothing. It calls the same `appliance/checks.sh` verdicts as `kira-acceptance` and `kira update`, so none of them can disagree about a stamp (stage 20, rewritten after review) | stub runs: 6 cases (stage 19), 5 (stage 20), 7 verify + 6 acceptance + 6 update (stage-20 review), below |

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

Stage-9 evidence (2026-11-27, this dev container; pip-tools 7.7.0 on Python 3.12.3, the same
minor version as the `python:3.12-slim` base):

```
$ pip-compile --generate-hashes --output-file=requirements.lock requirements.txt
$ pip-compile --generate-hashes --output-file=requirements-dev.lock requirements-dev.txt
exit 0

$ wc -l requirements.lock requirements-dev.lock
   694 requirements.lock       721 requirements-dev.lock      (hash lines included)

runtime pins, 25 packages: fastapi 0.165.0  starlette 1.10.0  pydantic 2.14.4
  pydantic-core 2.50.5  anyio 4.16.0  httpx 0.29.0  httpcore 1.0.9  h11 0.16.0
  uvicorn 0.54.0  uvloop 0.23.0  httptools 0.9.0  websockets 17.4  watchfiles 1.3.0
  click 8.5.1  pyyaml 6.0.4  python-dotenv 1.2.4  mutagen 1.48.1  yt-dlp 2026.11.23
  + annotated-doc, annotated-types, certifi, idna, typing-extensions, typing-inspection,
    opentelemetry-api
dev extras, 6 packages: pytest 9.2.0  pytest-asyncio 1.5.0  iniconfig 2.3.1
  packaging 26.4  pluggy 1.7.0  pygments 2.21.0
```

Install and test from the locks, in empty venvs:

```
$ python3 -m venv /tmp/kira-lock-verify
$ pip install --require-hashes -r bridge/requirements.lock              exit 0
$ pip check                                    No broken requirements found.
imports ok: fastapi 0.165.0 starlette 1.10.0 pydantic 2.14.4 yt-dlp 2026.11.23

$ python3 -m venv /tmp/kira-dev-verify
$ pip install --require-hashes -r bridge/requirements-dev.lock          exit 0
$ cd bridge && python -m pytest -q
89 passed, 1 warning in 2.76s                                           exit 0
```

That is one warning, down from two: the pytest-asyncio
`asyncio_default_fixture_loop_scope` warning is gone because `bridge/pyproject.toml` now sets
it to `"function"`. The remaining one is Starlette's `TestClient`/`httpx2` note.

Hash enforcement, including the two controls that did **not** discriminate — both matter,
because a control that passes for the wrong reason would have been reported as proof:

```
1. altered one hash of one package, --dry-run
     exit 0   <- proves nothing: dry-run downloads nothing, and the venv already had it
2. altered one hash of one package, real install in an empty venv
     exit 0   <- still proves nothing: a package lists several hashes (sdist + wheels) and
                 pip accepts any one of them, so one bad entry is not a mismatch
3. rewrote BOTH h11 hashes, real install in an empty venv
     exit 1   ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.
              h11==0.16.0 from .../h11-0.16.0-py3-none-any.whl
```

Stage-10 evidence (2026-11-27, this dev container: digest resolved at the registry and read
the image config. No container tool exists here, so **no build** — see "Broken"):

```
GET https://registry-1.docker.io/v2/library/python/manifests/3.12-slim
HTTP/2 200
content-type         : application/vnd.oci.image.index.v1+json
docker-content-digest: sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

same request for that digest                      HTTP/2 200, same docker-content-digest
negative control, digest with one nibble changed  HTTP 404   (…51b4c)
negative control, tag 3.12-slim-does-not-exist    HTTP 404
```

The two 404s are the point: the endpoint refuses a wrong digest rather than falling back to
the tag, so the value written into the Dockerfile is the one that gets pulled.

What that digest contains (index → amd64 sub-manifest → config blob):

```
mediaType          application/vnd.oci.image.index.v1+json
linux platforms    amd64  arm64/v8  arm/v5  arm/v7  386  ppc64le  riscv64  s390x
                   (+7 entries with no platform: buildkit attestations)
amd64 sub-manifest sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217
config created     2026-11-24T05:02:20.803590292Z
PYTHON_VERSION     3.12.16
PYTHON_SHA256      b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c
```

`bridge/Dockerfile` line now reads `FROM python:3.12-slim@sha256:191083cd…1b4b`; the bump
recipe (two `curl`s, verified by running them as written above) sits in the header comment.

Stage-11 evidence (2026-11-27, this dev container. No container tool, so **no build**: what
ran is real `apt-get` against the real snapshot, with the base image's own dpkg status as its
installed set):

The base image carries its provenance in `/etc/apt/sources.list.d/debian.sources`:

```
# http://snapshot.debian.org/archive/debian/20261123T000000Z
URIs: http://deb.debian.org/debian
Suites: trixie trixie-updates
Components: main
...
# http://snapshot.debian.org/archive/debian-security/20261123T000000Z
URIs: http://deb.debian.org/debian-security
Suites: trixie-security
```

So `20261123T000000Z` is read out of the image, not chosen: it is the snapshot the
interpreter itself was built from, and it is what the apt layer is now held to. That snapshot
still serves all three suites (following the archive's redirects):

```
dists/trixie/Release           HTTP 200  Suite: stable          Date: Sat, 21 Nov 2026 09:15 UTC
dists/trixie-updates/Release   HTTP 200  Suite: stable-updates  Date: Sun, 22 Nov 2026 20:11 UTC
dists/trixie-security/Release  HTTP 200  Suite: stable-security Date: Sun, 22 Nov 2026 19:58 UTC
Packages.xz  trixie 13.3 MB   trixie-updates 1.1 kB   trixie-security 309 kB
```

Resolution, with the image's `/var/lib/dpkg/status` (87 packages) as the installed set and
signature verification left on (`InRelease` checked against the image's own keyring):

```
$ apt-get -s install --no-install-recommends ffmpeg
0 upgraded, 205 newly installed, 0 to remove and 0 not upgraded
Inst ffmpeg (7:7.1.5-0+deb13u1 Debian:13.8/stable, Debian-Security:13/stable-security [amd64])
```

`0 upgraded` is the load-bearing number: every dependency of that closure is satisfied by
the versions the base image already has, so pinning to this snapshot needs no downgrades.

Then the same install line with all 205 pins, using the exact sources file the Dockerfile's
`printf` emits:

```
apt-get update                        exit 0, three InRelease files verified
apt-get -s install ... $PINS          exit 0, 0 upgraded, 205 newly installed
Inst set vs bridge/apt-pins.txt       IDENTICAL      (diff of both lists, sorted)
```

Controls, including the one that did not discriminate and had to be redone:

```
ffmpeg=7:7.1.5-0+deb13u99                  E: Version ... was not found          exit 100
libavutil59=7:9.99-1, rest of list intact  E: Version ... was not found          exit 100
  first attempt: libavcodec63=7:9.99-1 -> exit 0. Not a control at all: trixie has
  libavcodec61, so the sed matched nothing and apt installed the untouched list. Redone
  above on a package that really is in the closure.
a pin removed, nothing else changed        exit 0, libavutil59 re-resolved to the same
  version -> at a frozen snapshot the pins do not change the answer; their job is to make a
  vanished or replaced version fail the build instead of being silently substituted.
```

Eight packages fetched from the snapshot and hashed against their `Packages` entry (the
security archive is a separate tree, so its debs 404 under `debian/` — first attempt, then
fetched from `debian-security/`):

```
ffmpeg / libavcodec61 / libavformat61 / libavutil59 / libswscale8 / libswresample5 /
fontconfig / libx264-164          8/8 sha256 MATCH
```

`bridge/apt-pins.txt` — 205 pins, sha256 `390dd7f2c5ed9913...9e8b01d1d3a95e6e` — is what the Dockerfile
installs; the list is mirrored here so the file and the record can be diffed:

```
ffmpeg=7:7.1.5-0+deb13u1
fontconfig-config=2.15.0-2.3
fontconfig=2.15.0-2.3
fonts-dejavu-core=2.37-8
fonts-dejavu-mono=2.37-8
libaom3=3.12.1-1+deb13u1
libasound2-data=1.2.14-1+deb13u1
libasound2t64=1.2.14-1+deb13u1
libass9=1:0.17.3-1+deb13u1
libasyncns0=0.8-6+b5
libatomic1=14.2.0-19
libavc1394-0=0.5.4-5+b2
libavcodec61=7:7.1.5-0+deb13u1
libavdevice61=7:7.1.5-0+deb13u1
libavfilter10=7:7.1.5-0+deb13u1
libavformat61=7:7.1.5-0+deb13u1
libavutil59=7:7.1.5-0+deb13u1
libblas3=3.12.1-6
libbluray2=1:1.3.4-1+b2
libbrotli1=1.1.0-2+deb13u1
libbs2b0=3.1.0+dfsg-8+b1
libcaca0=0.99.beta20-5+deb13u1
libcairo-gobject2=1.18.4-1+b1
libcairo2=1.18.4-1+b1
libcdio-cdda2t64=10.2+2.0.2-1+b1
libcdio-paranoia2t64=10.2+2.0.2-1+b1
libcdio19t64=2.2.0-4.1~deb13u1
libchromaprint1=1.5.1-7
libcjson1=1.7.18-3.1+deb13u1
libcodec2-1.2=1.2.0-3
libcom-err2=1.47.2-3+b12
libdatrie1=0.2.13-3+b1
libdav1d7=1.5.1-1
libdbus-1-3=1.16.2-2
libdc1394-25=2.2.6-5
libdecor-0-0=0.2.2-2
libdeflate0=1.23-2
libdrm-amdgpu1=2.4.124-2
libdrm-common=2.4.124-2
libdrm-intel1=2.4.124-2
libdrm2=2.4.124-2
libdvdnav4=6.1.1-3+b1
libdvdread8t64=6.1.3-2
libedit2=3.1-20250104-1
libelf1t64=0.192-4
libexpat1=2.9.0-1~deb13u1
libfftw3-double3=3.3.10-2+b1
libflac14=1.5.0+ds-2
libflite1=2.2-7
libfontconfig1=2.15.0-2.3
libfreetype6=2.13.3+dfsg-1+deb13u2
libfribidi0=1.0.16-1
libgbm1=25.0.7-2+deb13u1
libgdk-pixbuf-2.0-0=2.42.12+dfsg-4+deb13u1
libgdk-pixbuf2.0-common=2.42.12+dfsg-4+deb13u1
libgfortran5=14.2.0-19
libgl1-mesa-dri=25.0.7-2+deb13u1
libgl1=1.7.0-1+b2
libglib2.0-0t64=2.84.4-3~deb13u5
libglvnd0=1.7.0-1+b2
libglx-mesa0=25.0.7-2+deb13u1
libglx0=1.7.0-1+b2
libgme0=0.6.3-7+b2
libgnutls30t64=3.8.9-3+deb13u4
libgomp1=14.2.0-19
libgraphite2-3=1.3.14-2+deb13u1
libgsm1=1.0.22-1+b2
libgssapi-krb5-2=1.21.3-5+deb13u2
libharfbuzz0b=10.2.0-1+deb13u1
libhwy1t64=1.2.0-2+b2
libidn2-0=2.3.8-2
libiec61883-0=1.2.0-7
libjack-jackd2-0=1.9.22~dfsg-4
libjbig0=2.1-6.1+b2
libjpeg62-turbo=1:2.1.5-4
libjxl0.11=0.11.2-0.1~deb13u3
libk5crypto3=1.21.3-5+deb13u2
libkeyutils1=1.6.3-6
libkrb5-3=1.21.3-5+deb13u2
libkrb5support0=1.21.3-5+deb13u2
liblapack3=3.12.1-6
liblcms2-2=2.16-2+deb13u2
liblerc4=4.0.0+ds-5
liblilv-0-0=0.24.26-1
libllvm19=1:19.1.7-3+b1
libmbedcrypto16=3.6.6-0.1~deb13u1
libmp3lame0=3.100-6+b3
libmpg123-0t64=1.32.10-1+deb13u1
libmysofa1=1.3.3+dfsg-1
libnorm1t64=1.5.9+dfsg-3.1+b2
libnuma1=2.0.19-1
libogg0=1.3.5-3+b2
libopenal-data=1:1.24.2-1
libopenal1=1:1.24.2-1
libopenjp2-7=2.5.3-2.1~deb13u2
libopenmpt0t64=0.7.13-1+b1
libopus0=1.5.2-2
libp11-kit0=0.25.5-3
libpango-1.0-0=1.56.3-1
libpangocairo-1.0-0=1.56.3-1
libpangoft2-1.0-0=1.56.3-1
libpciaccess0=0.17-3+b3
libpgm-5.3-0t64=5.3.128~dfsg-2.1+b1
libpixman-1-0=0.44.0-3
libplacebo349=7.349.0-3
libpng16-16t64=1.6.48-1+deb13u6
libpocketsphinx3=0.8+5prealpha+1-15+b4
libpostproc58=7:7.1.5-0+deb13u1
libpulse0=17.0+dfsg1-2+b1
librabbitmq4=0.15.0-1+deb13u2
librav1e0.7=0.7.1-9+b2
libraw1394-11=2.1.2-2+b2
librist4=0.2.11+dfsg-1
librsvg2-2=2.60.0+dfsg-1+deb13u1
librubberband2=3.3.0+dfsg-2+b3
libsamplerate0=0.2.2-4+b2
libsdl2-2.0-0=2.32.4+dfsg-1
libsensors-config=1:3.6.2-2
libsensors5=1:3.6.2-2
libserd-0-0=0.32.4-1
libsharpyuv0=1.5.0-0.1
libshine3=3.1.1-2+b2
libslang2=2.3.3-5+b2
libsnappy1v5=1.2.2-1
libsndfile1=1.2.2-2+deb13u1
libsodium23=1.0.18-1+deb13u1
libsord-0-0=0.16.18-1
libsoxr0=0.1.3-4+b2
libspeex1=1.2.1-3
libsphinxbase3t64=0.8+5prealpha+1-21+b1
libsratom-0-0=0.6.18-1
libsrt1.5-gnutls=1.5.4-1+deb13u1
libssh-4=0.11.5-0+deb13u1
libsvtav1enc2=2.3.0+dfsg-1
libswresample5=7:7.1.5-0+deb13u1
libswscale8=7:7.1.5-0+deb13u1
libtasn1-6=4.20.0-2+deb13u1
libthai-data=0.1.29-2
libthai0=0.1.29-2+b1
libtheoradec1=1.2.0~alpha1+dfsg-6
libtheoraenc1=1.2.0~alpha1+dfsg-6
libtiff6=4.7.0-3+deb13u3
libtwolame0=0.4.0-2+b2
libudfread0=1.1.2-1+b2
libunibreak6=6.1-3
libunistring5=1.3-2
libusb-1.0-0=2:1.0.28-1
libva-drm2=2.22.0-3
libva-x11-2=2.22.0-3
libva2=2.22.0-3
libvdpau1=1.5-3+b1
libvidstab1.1=1.1.0-2+b2
libvorbis0a=1.3.7-3
libvorbisenc2=1.3.7-3
libvorbisfile3=1.3.7-3
libvpl2=1:2.14.0-1+b1
libvpx9=1.15.0-2.1+deb13u1
libvulkan1=1.4.309.0-1
libwayland-client0=1.23.1-3
libwayland-cursor0=1.23.1-3
libwayland-egl1=1.23.1-3
libwayland-server0=1.23.1-3
libwebp7=1.5.0-0.1
libwebpmux3=1.5.0-0.1
libx11-6=2:1.8.12-1
libx11-data=2:1.8.12-1
libx11-xcb1=2:1.8.12-1
libx264-164=2:0.164.3108+git31e19f9-2+b1
libx265-215=4.1-2
libxau6=1:1.0.11-1
libxcb-dri3-0=1.17.0-2+b1
libxcb-glx0=1.17.0-2+b1
libxcb-present0=1.17.0-2+b1
libxcb-randr0=1.17.0-2+b1
libxcb-render0=1.17.0-2+b1
libxcb-shape0=1.17.0-2+b1
libxcb-shm0=1.17.0-2+b1
libxcb-sync1=1.17.0-2+b1
libxcb-xfixes0=1.17.0-2+b1
libxcb1=1.17.0-2+b1
libxcursor1=1:1.2.3-1
libxdmcp6=1:1.1.5-1
libxext6=2:1.3.4-1+b3
libxfixes3=1:6.0.0-2+b4
libxi6=2:1.8.2-1
libxkbcommon0=1.7.0-2
libxml2=2.12.7+dfsg+really2.9.14-2.1+deb13u3
libxrandr2=2:1.5.4-1+b3
libxrender1=1:0.9.12-1
libxshmfence1=1.3.3-1
libxss1=1:1.2.3-1+b3
libxv1=2:1.0.11-1.1+b3
libxvidcore4=2:1.3.7-1+b2
libxxf86vm1=1:1.1.4-1+b4
libz3-4=4.13.3-1
libzimg2=3.0.5+ds1-1+b2
libzix-0-0=0.6.2-1
libzmq5=4.3.5-1+b3
libzvbi-common=0.2.44-1
libzvbi0t64=0.2.44-1
mesa-libgallium=25.0.7-2+deb13u1
ocl-icd-libopencl1=2.3.3-1
shared-mime-info=2.4-5+b2
x11-common=1:7.7+24+deb13u1
xkb-data=2.42-1
```

Stage-12 evidence (`kira update`, 2026-11-27, this dev container. No container tool exists here,
so the shipped script was run against a stub `docker` that records its arguments and fakes
image IDs; only its four absolute paths pointed at a temp tree, nothing else changed):

```
A. refresh on a running box (sources changed)
   kira: rebuilding bridge and kira-core from the sources in this release
   kira: images rebuilt: imgA imgB -> imgC imgD
   kira: stack restarted from the rebuilt images
   exit=0
   docker compose … images -q ; build ; images -q ; up -d --remove-orphans

B. nothing changed in the sources
   kira: image IDs unchanged: the sources match what is already built
   exit=0

C. build fails (snapshot unreachable)
   kira: build failed — the running containers were left untouched
   exit=1, up calls=0          <- a failed rebuild does not tear the stack down

D. first run, no containers yet
   kira: built imgC imgD; no containers were running yet
   exit=0

E. up -d fails after a good build     exit=1
F. missing /etc/kira/.env             exit=1  "run: kira prepare"
G. unknown subcommand                 exit=1  usage: kira {prepare|models|update}
H. no argument                        exit=1  same usage
```

`bash -n` on both scripts and `make -C appliance check` stay green. Not proven: a real
`docker compose build`, and that compose recreates both containers from the new image IDs.

Stage-13 evidence (staleness check, 2026-11-27, this dev container: no container tool, so
`kira-acceptance` ran with stub `systemctl`/`docker`/`curl`/`bootc`/`mountpoint` against a temp
tree; `bridge/stamp.sh` itself was exercised for real):

The stamp is content, not time. Same sources in three layouts, then one changed input each:

```
repo bridge/                      b5b14fd45ffdda1a3adeff495970e72858132240b704724662d0502ce9a8d44b
/usr/share/kira/bridge (release)  b5b14fd4…a8d44b   identical
/app in the image (only what it copies)  b5b14fd4…a8d44b   identical
edited kira_bridge/app.py         5a0722984b4270c3…  changed
edited apt-pins.txt               5508083fdf94ec84…  changed
edited requirements.lock          0ac88a0b0e5c9ec9…  changed
added pyproject.toml (not shipped)  b5b14fd4…a8d44b   unchanged, by design
```

Then the section itself, four runs:

```
A. container built from these sources
   PASS  bridge runs the sources this release ships (b5b14fd4…)
   27 passed, 0 failed, 2 skipped, 0 warned      RESULT: pass    exit=0

B. container built from an older release
   WARN  bridge image predates the shipped sources (running 00000000…, release b5b14fd4…) — run: kira update
   26 passed, 0 failed, 2 skipped, 1 warned      RESULT: pass    exit=0   <- warning, not failure

C. container predates the stamp itself (docker exec fails)
   WARN  the running bridge has no source stamp — built before this release, so run: kira update
   26 passed, 0 failed, 2 skipped, 1 warned      RESULT: pass    exit=0

D. control: bridge container absent
   FAIL  kira-bridge is exited
   25 passed, 1 failed, 3 skipped, 0 warned      RESULT: FAIL    exit=1
```

Case C is what a box upgraded from an earlier release hits: the stamp is not in the old image
at all, and its absence is the evidence. Case D is the control showing a warning cannot mask a
real failure. `kira-acceptance -h` also stopped using a fixed line range — it now prints the
header comment up to the first line of code.

Stage 14 replaced the runtime hash with a stamp recorded at build time — the panel turned out
to be a multi-stage image with no sources inside it — so the mechanics below are superseded
while the behaviour and exit codes are not.

Stage-14 evidence (panel coverage, 2026-11-27, this dev container. The review came first,
because it changed the design):

Fresh-eyes review of stage 13, three findings:

1. **The runtime hash could not extend to the panel — the mechanism, not just the wiring, was
   wrong.** `kira-core/Dockerfile` is multi-stage: `node:22-alpine` builds, `nginx:1.27-alpine`
   ships only `dist/`, so `docker exec … sh /app/stamp.sh` has nothing to hash there.
2. **Asking the container to hash itself was more than the question needs.** Both images now
   record the hash while building, in `/usr/local/share/kira/sources.sha`, and acceptance reads
   that value. It also means acceptance no longer executes a script inside a container to
   answer a provenance question.
3. A `bridge/Dockerfile` comment still said `stamp.sh` was in the image so acceptance could
   "ask the running container", which this stage made false; corrected.

Panel stamp: three layouts, then one changed input each.

```
repo kira-core                 75b4ca29ef58007f442cabaf7d3f5471d8b2d9970e3002f14009011a9d6961cd
release tree (no node_modules) 75b4ca29…61cd   identical
build stage (with node_modules) 75b4ca29…61cd   identical
edited src/orb.ts              0f42644e…      changed
edited package.json            7647ea61…      changed
edited nginx.conf              0e7c40f8…      changed
touched node_modules           unchanged      (not hashed)
edited an e2e test             unchanged      (not hashed)
```

Four acceptance runs, bridge and panel in the same section:

```
A. both current          PASS bridge (b5b14fd4…)      PASS panel (75b4ca29…)
                         28 passed, 0 failed, 2 skipped, 0 warned    RESULT: pass   exit=0
B. bridge stale          WARN bridge predates shipped sources        PASS panel
                         27 passed, 0 failed, 2 skipped, 1 warned    RESULT: pass   exit=0
C. panel has no stamp    PASS bridge                              WARN panel: no source stamp
                         27 passed, 0 failed, 2 skipped, 1 warned    RESULT: pass   exit=0
D. neither has a stamp   WARN bridge                              WARN panel
                         26 passed, 0 failed, 2 skipped, 2 warned    RESULT: pass   exit=0
```

`bridge/stamp.sh` and its hash are untouched by this stage (`b5b14fd4…a8d44b`), so a box that
picked up stage 13 keeps its stamp; the panel simply gains one it never had.

Not verified: neither image has been built, so the panel's `COPY --from=build /build-stamp
/usr/local/share/kira/sources.sha` reaching the nginx stage, and the `docker exec … cat` path
on a real container, are both untested.

Stage 15 replaced that in-image stamp with an image label computed by `kira update`, which now
covers the Dockerfile and the base reference; the runs above still describe the behaviour.

Stage-15 evidence (closing the Dockerfile / base-digest gap, 2026-11-27, this dev container — no
container tool, so nothing below involves a real build):

The stamp used to hash only files that exist inside the image, which by construction cannot
include the Dockerfile or the base digest. It is now computed by `kira update` from the tree it
is building — where the Dockerfile is just another input — and compose carries it into the
image as a label. Same hash function, wider input set, one source of truth.

Bridge stamp, sensitive to exactly the two cases that used to slip through:

```
as committed                          55b5e8178d1974887e48bec6f73d36570d06f295f9865ad320661440f574837e
a comment line added to the Dockerfile aeffe56668a11bd4c5f20832153b983f58e1372bb7eb684e93b7f2781cf7e8f8
base digest swapped for sha256:000…0  0ae3ae6c66158f47a66ec2dcb41c4f068749e709867a0bc01179bae55d4ebae9
```

Panel stamp, the same two edits:

```
as committed                          f332a647c0b33a03a547b5acb53948bf113b8e92c6ca20adf51ac21ccb0a5ad7
a comment line added to the Dockerfile 26be73f1a74f75773b1b99138fdc73f83a153a17cc8935485774d3b9aee35955
node base tag 22 → 22.99 in FROM       e15e37c05982a1a70872c0bb5f475e5d9801a6bbaf7aac980428efe06250c362
```

`kira update` computes both and exports them; the stub build sees them in its environment:

```
kira: sources: bridge 55b5e817…, panel f332a647…
   env seen by build: bridge=55b5e817…837e panel=f332a647…5ad7
```

Compose carries them (file parsed with PyYAML, and it is still valid YAML):

```
bridge    {'kira.sources': '${KIRA_BRIDGE_SOURCES:-none}'}
kira-core {'kira.sources': '${KIRA_PANEL_SOURCES:-none}'}
```

Acceptance reads the label off the image behind each container, so a stopped container still
answers and the check no longer needs `docker exec` at all:

```
A. both current     PASS …(55b5e817…)      PASS …(f332a647…)    28 passed, 0 failed, 0 warned    exit=0
B. bridge stale     WARN …                 PASS …               27 passed, 0 failed, 1 warned    exit=0
C. no labels        WARN “no source stamp — built before this release or without kira update” ×2
                                                                26 passed, 0 failed, 2 warned    exit=0
D. bridge stopped   PASS (label still readable); the stack check is what fails, as it should
E. panel absent     PASS bridge, SKIP panel                       27 passed, 0 failed, 3 skipped  exit=0
```

A build made outside `kira update` gets the default `none` and is reported as unstamped rather
than as current — the honest answer, since nothing recorded what went into it.

Both Dockerfiles lost their in-image stamp steps (`RUN sh ./stamp.sh > …` in the bridge, and
the panel's `COPY --from=build` of the stamp), and `stamp.sh` is now used only from the tree:
by `kira update` and by acceptance.

Stage-16 evidence (the stamp is verified, not assumed, 2026-11-27, this dev container — stub
`docker`, so no real build and no real label here either):

The one link nobody could test from inside this repo is compose turning `build.labels` into
image metadata. Rather than trust it, `kira update` now reads the label back off each image the
build just produced and stops before `compose up` if it is missing or wrong — the old
containers keep running, exactly as on a failed build. The read-back addresses the images as
`<project>-<service>`, which is `kira-ai-bridge` and `kira-ai-kira-core` because the compose
file pins `name: kira-ai` at the top — so the reference does not depend on where the tree
lives. (The first cut set explicit `image:` names instead; see the review below for why that
was both wrong and a behaviour change.)

```
A. both labels correct     stamped 55b5e817… / stamped f332a647…    -> up -d ran,    exit=0
B. bridge label missing    kira-ai-bridge is stamped '<no value>', where this release's
                           sources hash to 55b5e817…                 -> up -d NOT run, exit=1
C. panel label from another  kira-ai-kira-core is stamped '1111…', where this release's
   build                     sources hash to f332a647…                -> up -d NOT run, exit=1
D. label is 'none'         kira-ai-bridge is stamped 'none', …        -> up -d NOT run, exit=1
```

So the untested hand-off is no longer a silent hazard: if compose ignores the label, the update
fails loudly with the image named, and the box keeps the build it was already running.

Stage-16 review, fresh eyes (2026-11-27):

1. **The explicit `image:` names were wrong on two counts, and are gone.** The stage assumed the
   image name comes from the project directory (`ai-box`); the compose file pins `name: kira-ai`
   at the top, so the images were always `kira-ai-bridge` / `kira-ai-kira-core`. Setting
   `image: ai-box-bridge` would have retagged both images under new names on the first real
   update — and no stub here could have caught that, because a stub echoes whatever name it is
   handed. Second, `image:` beside `build:` puts `compose up` under `pull_policy` (“Compose
   attempts to pull the image first and then builds from source” when the policy is unset), on a
   box whose premise is starting local images without the network. Removing the keys fixes both;
   the pinned project name was already all the determinism the read-back needed.
2. **`verify_stamp` lost its special cases.** Three branches collapsed into one comparison: an
   empty, `none` or `<no value>` label can never equal a 64-character hash, so a single `!=`
   plus a message that prints what it found says everything the three-branch version did.
3. **The failure message was over-claiming.** “The running stack was left untouched” was true of
   the containers but not of the box: `compose build` has already moved the `:latest` tag, so the
   next start picks the new image up. The message now says that instead.
4. **Kept after review:** verifying before `compose up` (a wrong stamp is worth refusing to
   start on), and verifying even when the image IDs did not move (the label is the thing being
   checked, not the ID).

Stage-17 evidence (the stack actually switched, 2026-11-27, this dev container — stub `docker`
modelling image and container IDs, so no real recreate happened here):

`docker compose up -d` exiting 0 proves compose was satisfied, not that a container was
replaced. `kira update` now compares each container's `.Image` with the ID of the image the
build just tagged, and stops — after the restart, with the fix in the message — when they
disagree:

```
A. both recreated      bridge: kira-bridge runs the image just built (111111111111…)
                       kira-core: kira-core runs the image just built (222222222222…)   exit=0
B. bridge left behind  bridge: kira-bridge runs aaaaaaaaaaaa… but the build produced
                       111111111111… — not the image this release built; if compose left it
                       in place, replace it: docker compose -f …/docker-compose.yml up -d
                       --force-recreate bridge                                          exit=1
C. panel never started kira-core: kira-core does not exist (or could not be inspected)
                       after compose up returned 0; check: docker compose -f
                       …/docker-compose.yml logs kira-core                              exit=1
D. new image, exited   bridge: kira-bridge has the image just built but its state is
                       'exited' — check: docker logs kira-bridge          WARN only,       exit=0
```

D is deliberately not fatal: the image is the right one, so whether the process stays up is a
health question, and `kira-acceptance` plus the healthcheck already answer it.

Stage-17 review, fresh eyes (2026-11-27):

1. **False failure: possible in principle, not for these images.** `verify_running` compares
   `docker image inspect -f '{{.Id}}'` with the container's `.Image`. On the classic image store
   both are the image ID, and these two images are built locally for this box on one platform,
   so they must agree. The case where they legitimately differ is a multi-platform image on the
   containerd image store: the tag resolves to an index digest while the container records the
   platform manifest. That cannot happen for a locally built single-platform image — but it
   would the moment anyone adds `buildx --platform` to these builds, so it is worth knowing
   before doing that.
2. **The messages named causes the check cannot see.** “compose up did not recreate it” and
   “was not started by compose up” were inferences from one observation each (IDs differ; a
   name does not resolve). They now state what was read and offer the remedy conditionally — a
   container whose name does not resolve might also be an unreachable daemon, and an ID
   mismatch might be a container recreated from something else.
3. **The exits were undocumented, and one of them is worse than the code said.** A build failure
   can leave one tag moved and the other not, because compose builds service by service; the
   old message only claimed the *containers* were untouched, which was true but read as “nothing
   changed”. The full picture per exit is now in “What a failed `kira update` leaves behind”.

Stage-18 evidence (per-service image IDs, 2026-11-27, this dev container — stub `docker`
answering `image inspect` from files, so no real build here):

Two things were wrong with the old before/after line. It printed one sorted list for the whole
stack, so it could say that something moved but never which tag; and it was built from
`compose images`, which reports what the *created containers* run — those cannot change until
`compose up`, so a successful rebuild still printed “image IDs unchanged”. The update now reads
the ID each tag points at, once before and once after the build, and prints one line per
service:

```
A. both tags moved       bridge:    aaaaaaaaaaaa -> 111111111111
                         kira-core: cccccccccccc -> 222222222222
B. only one tag moved    bridge:    aaaaaaaaaaaa -> 111111111111
                         kira-core: cccccccccccc -> cccccccccccc
C. neither moved         bridge:    aaaaaaaaaaaa -> aaaaaaaaaaaa
                         kira-core: cccccccccccc -> cccccccccccc
D. first build           bridge:    none -> 111111111111
                         kira-core: none -> 222222222222
```

B is the case the old line could not show and the state a half-failed update leaves behind —
see “What a failed `kira update` leaves behind”. The “images rebuilt: …” line that earlier
stages' evidence quotes is gone; it compared container images, which is why it always reported
no change.

Stage-18 review, fresh eyes (2026-11-27):

1. **The tag ID is the right measure, and it is worth being precise about what it measures.**
   It answers “did the build produce a different image for this service”, which is the question
   a one-tag move asks. It is also exactly what `compose up` will start and what `verify_running`
   then compares against, so the two lines bracket the switch from both sides. What it does not
   answer is whether the image is *right* — that is `verify_stamp`'s hash, and the two are
   consistent: the stamp is part of the image config, so a source change moves the stamp and
   with it the tag ID. A missing tag before the first build reads `none`; that is a state, not
   a failure.
2. **Two of the three lines were unnecessary, and one over-claimed.** The report printed extra
   sentences for “nothing moved” and “first build”, neither of which told the reader anything
   the `->` lines had not already said. The “nothing moved” sentence also asserted “the sources
   match what is already built” — a cause inferred from a tag that did not move, which is the
   same over-claiming the previous review removed from the container messages. Both are gone;
   the two `->` lines are the whole report.
3. **A latent trap went with them.** The old “nothing changed” branch compared the *truncated*
   IDs it printed (12 hex characters). Harmless at that width, but comparing a display value is
   the kind of thing that becomes wrong later; with the branch gone, shortening is purely
   cosmetic and the comment now says so.

Stage-19 evidence (a runnable on-box check, 2026-11-27, this dev container — stub `docker`, so
the command is verified and the engine is not):

`kira verify` performs what the previous stage wrote down as a manual checklist: each image's
`kira.sources` label against the hash of the shipped tree, and each container's image and state
against its tag. Unlike the checks inside `kira update`, it does not stop at the first problem —
one line per step is the point, so a half-working box shows all of its faults at once. Exit 1 if
anything failed; it changes nothing.

```
A. all good             6 PASS, 0 FAIL   exit=0
B. no stamp on bridge   5 PASS, 1 FAIL   exit=1  “bridge: kira-ai-bridge carries no kira.sources
                                                  label — compose did not apply build.labels”
C. stale panel stamp    5 PASS, 1 FAIL   exit=1  “kira-core: … is stamped deadbeef… but this
                                                  release hashes to f332a647…”
D. bridge on old image  5 PASS, 1 FAIL   exit=1  “bridge: kira-bridge runs aaaaaaaaaaaa… but
                                                  kira-ai-bridge is 111111111111…”
E. panel container gone 4 PASS, 2 FAIL   exit=1  “kira-core: kira-core does not exist — the stack
                                                  is not running” + “state is 'unknown', …”
F. bridge exited        5 PASS, 1 FAIL   exit=1  “bridge: kira-bridge state is 'exited', not
                                                  running”
```

Two harness corrections were needed before those numbers meant anything, and both were in the
stub rather than the code: a hash passed in with a `sha256:` prefix made every image look stale,
and a missing container still reported `running`. The second is the instructive one — the stub
was kinder than a real engine, which is exactly how a check comes out green for the wrong reason.

Stage-20 evidence (one definition, three callers, 2026-11-27, this dev container — stub `docker`
for all three commands):

`kira-acceptance` had its own copy of the stamp comparison, so it and `kira verify` could drift
apart and leave a box that one command called current and the other stale. The verdicts now come
from `appliance/checks.sh` — shipped at `/usr/local/lib/kira/checks.sh`, and `make check` fails
if any script defines its own or stops sourcing it. It is three functions, one fact each
(`release_stamp`, `release_container`, `release_state`), because the first draft bundled them
into one eight-field tuple and the review below explains why that was wrong. Each caller keeps
its own severity and wording: a stale box is a FAIL from `kira verify`, a WARN from an
acceptance run, and a refusal from `kira update`.

`kira verify`, same six lines and the same exit codes after the swap:

```
PASS  bridge: kira-ai-bridge carries this release's stamp (55b5e817…)
PASS  bridge: kira-bridge runs the image its tag points at (111111111111…)
PASS  bridge: kira-bridge is running
PASS  kira-core: kira-ai-kira-core carries this release's stamp (f332a647…)
PASS  kira-core: kira-core runs the image its tag points at (222222222222…)
PASS  kira-core: kira-core is running
```

`kira-acceptance`, the same function, five box states:

```
A. all good          PASS bridge … sources this release ships / PASS bridge: runs the image its
                     tag points at / PASS panel … / PASS panel …      30 passed, 2 skipped, 0 warned
B. bridge unstamped  WARN bridge: the image behind kira-bridge carries no source stamp …
                                                                                   1 warned
C. panel stale       WARN panel image predates the shipped sources (built deadbeef…,
                     release f332a647…) — run: kira update                            1 warned
D. bridge old image  WARN bridge: kira-bridge runs aaaaaaaaaaaa… while kira-ai-bridge is
                     111111111111… — run: kira update                                  1 warned
E. panel absent      SKIP panel: kira-core does not exist, so its image cannot be compared
                                                                       no duplicate state line
```

All five exit 0 with `RESULT: pass`: the verdicts are warnings because acceptance reports health,
not release discipline. The good case is now 30 passed / 2 skipped — two PASS lines more than the
stage-14 evidence, one per service, for the container-against-tag check acceptance did not
previously make.

`kira update` used to keep its own fail-fast pair (`verify_stamp`, `verify_running`); after the
review below, it calls the same three functions and keeps only what is its own — *when* to check
(before and after `compose up`), that a miss is fatal, and the remedy in the message. It passes
the hash it told compose to build, the one place its question genuinely differs from the other
two's, and that difference is now a parameter instead of a copied comparison.

Stage-20 review (fresh eyes, same day): the seam was one function too wide

Two questions — is `release_status` the right seam, and should `kira update` use it? The first
answered no, the second yes, so the stage was rebuilt rather than defended.

**Too wide, and positional.** `release_status` answered three questions at once and returned
eight tab-separated fields read positionally. A caller that reads seven names from eight fields
does not error: `read` appends the extra value to the last variable, so `state` would quietly
become `running<TAB>sha256:…` and the report would lie. The three facts also do not share a
lifetime — update wants the stamp *before* `compose up` and the container *after*, so a bundled
verdict is either work it does not need or a question it did not ask. It is now three functions,
one fact each, two or three fields wide.

**`EXPECTED` is the second half of the fix.** The hash to compare against is not always “this
release”: update must compare with the hash it told compose to build, verify and acceptance with
one computed from the tree on disk. Making it a parameter is what lets update share the function
without either side lying about which hash it meant.

**Update was the third copy and should not have been left out.** `verify_stamp` and
`verify_running` each re-implemented a comparison the other two scripts already had. They now
call the shared functions and keep only what is theirs: when to check, that a miss is fatal, and
the remedy in the message. All six of its stage-17 paths print their wording unchanged.

**A real bug fell out of it.** The old function read the label without first asking whether the
image existed, so a box that had never built was told “carries no kira.sources label — compose
did not apply build.labels”: a confident, wrong cause, and the same defect in the stage-19
`kira verify`. A missing tag is now its own `no-image` status, and each caller says it once:

```
FAIL  bridge: kira-ai-bridge is not a known image — check: docker image inspect kira-ai-bridge
SKIP  panel: kira-ai-kira-core does not exist, so nothing can be compared      (acceptance)
```

Re-verified against the stub `docker` after the rewrite: `kira verify` seven states (A 6 PASS/exit
0, B 5/1, C 5/1, D 5/1, E 4/2, F 5/1, G image missing 3 PASS/1 FAIL), `kira-acceptance` six
(A 30 passed/2 skipped/0 warned, B/C/D 1 warned each, E panel gone 3 skipped, F image absent 1
skip and no warning), `kira update` six (happy 0, build fails 1, up leaves the old container 1,
container absent after up 1, build lost the stamp 1, container exits after up 0 with a warning).
`make check` green with the widened guard: no script may define any `release_*` check.

Two harness faults again, recorded because each made a scenario pass for the wrong reason:
seeding the container with the *new* image made “compose recreated it” and “compose left it”
indistinguishable, and leaving a stale container behind the absent-panel flag turned “does not
exist” into “runs the wrong image”. Both were hand-built in `/tmp`, both were wrong, and both
would have been wrong again — which is why the scenarios now live in `appliance/test/run.sh`,
with `image` and `container` as separate setup facts precisely so that mistake cannot recur
quietly. See the next block.

Stage-20 follow-up: the stub scenarios are in the repo now (2026-11-27)

The scenarios that prove the three commands agree were written by hand in `/tmp`, wrong twice,
and gone after a reboot. A verdict suite nothing runs is a claim, not a check — so the same
states now live in `appliance/test/run.sh`, and `make check` runs it.

What runs: 43 invocations against a stub engine — 28 that assert a verdict or a message, 15 that
assert a stub refuses a call it does not model — covering every state a box can be in
— 7 for `kira verify`, 6 for `kira-acceptance`, 6 for `kira update`, and one that injects two
defects at once and requires both commands to find both. Each asserts the exit code, the
PASS/FAIL or warned count, the wording of the verdict, and that no full 64-character image ID
was printed (the reports truncate on purpose, via `release_short`).

The engine is `appliance/test/bin/docker`: `img.<tag>`, `label.<tag>`, `ctr.<name>`,
`state.<name>` and a few flag files. `image` and `container` are separate helpers because an
earlier version seeded the container with the new image, which silently collapsed “compose
recreated it” and “compose left it”. The other stubs (`curl`, `systemctl`, `mountpoint`,
`nvidia-smi`, `bootc`) answer as a healthy box so the acceptance report reaches its release
section. `envsubst` delegates rather than replaces: `kira prepare` renders with gettext's version, so the
wrapper looks along `PATH` for a real one and execs it, falling back to `$VAR`/`${VAR}
substitution only where gettext is absent. A stand-in that always won would mean the suite
tested the stand-in.

The scripts are not modified to be testable: `run.sh` copies them with `/usr/share/kira`,
`/var/lib/kira` and `/etc/kira` redirected into a temp directory, and refuses to continue if
that redirect stops matching, so a silently unrewritten copy cannot test the host instead.
It also runs `kira prepare` for real rather than fabricating the state the report expects.

```
$ make -C appliance check
== the three commands agree, against a stub engine
test: ok — 53 runs against the stub engine, no verdict disagreed
check: ok
```

Proven to fail, not just to pass: four mutations were applied and restored, each caught —

```
checks.sh: stale stamp read as ok          → verify: bridge image predates the release: exit 0, wanted 1
checks.sh: stale container read as ok      → verify: container runs the previous image: FAIL lines 0, wanted 1
acceptance.sh: missing-stamp warn → ok     → acceptance: bridge image carries no stamp: wants "1 warned"
kira: verify always passes the state check  → update: … but its state is 'exited' (no such warning)
```

That last one is the sharing working as intended: mutating the copy in `kira` broke `kira
update`, which now reads the same function.

Review of the suite itself (fresh eyes, same day) cut three things that were not earning their
place: a `compose images` branch no scenario reached (kira only mentions that command in a
comment), two container writes in `up` that `kira update` never looks at, and two environment
knobs — `KIRA_TEST_KEEP` and `KIRA_TEST_VERBOSE` — that existed only for whoever was debugging.
The knobs are gone and the behaviour is unconditional: a failing run prints the command's own
FAIL/WARN lines under each broken assertion (once, not once per assertion) and keeps the prepared
temporary directory, and a passing run deletes it. A test that keeps evidence only when asked is
a test whose first failure has no evidence.

Two guards keep the suite honest about itself. The stub `docker` exits 2 on anything it does not
model — `ps`, `compose logs`, an inspect format it does not know — instead of returning success,
because an unimplemented command that succeeds reads as “no such image” and can satisfy a check
that should have failed; the old `image inspect` fallback, which answered any unknown `-f`
template with the image ID, was that same defect in miniature. And `make check` refuses a
non-executable file in `appliance/test/bin`: git records the mode, and a stub that cannot run
makes its command look absent. Both were proven by breaking them, not by passing:

```
stub docker ps                              → exit 2, "stub docker: not implemented: ps"
stub docker image inspect -f {{.RepoTags}}  → exit 2
stub docker compose logs kira-bridge        → exit 2
inspect) renamed so the stub lacks it       → suite exit 1: verify: everything matches:
                                              PASS lines 2, wanted 6; FAIL lines 4, wanted 0
chmod -x appliance/test/bin/curl            → NOT EXECUTABLE … check: FAILED (make exit 2)
```

The sabotage case is the one that matters: with `inspect` unimplemented, `kira verify` printed
four failures instead of six passes, so the stub's silence could not pass as an answer.

The same rule then reached the other stubs, which had the same defect in a worse form: `curl`
returned 200 to every URL, `systemctl` said `enabled` to every unit name, `bootc` answered every
invocation, and `mountpoint` confirmed every path. Each now models exactly what the report asks
and exits 2 on anything else. The endpoints come from `STUB_URLS`, which `run.sh` builds from the
same ports it writes into `.env`, so the stub's idea of the bridge and the report's cannot drift
apart. `nvidia-smi` still exits 1 for “no card” and now refuses arguments, but it is worth being
plain about it: the report treats *any* failure there as no GPU, so that guard is diagnostic and
not verdict-changing — it cannot fail the suite, and does not pretend to.

What makes the rest verdict-changing is sabotage: the appliance asking for something the stub
does not model.

```
acceptance asks :8787/healthzz          → suite exit 1: FAIL bridge is not answering on :8787/healthz
acceptance asks systemctl kira.servce   → suite exit 1: FAIL kira.service is not enabled
acceptance asks `bootc show`            → suite exit 1: FAIL bootc status did not report an image
acceptance asks `mountpoint -q /media`  → suite exit 1: … does not mention: is a mount point
```

That last one needed an addition to the suite: the all-good acceptance scenario asserted only
“0 failed”, and a refused mountpoint check turns into a SKIP, not a failure. It now also asserts
the positive lines — `is a mount point`, `kira.service is enabled`, `systemd reached running` —
which is how the guard became visible. It immediately earned that: the first version of the
`mountpoint` stub counted `-q` as the path (`1 -q` where two arguments arrive) and rejected the
call it was supposed to allow.

Those sabotages are now part of the suite rather than an experiment I ran once: fifteen `guard` calls
assert that `docker`, `curl`, `systemctl`, `bootc`, `mountpoint` and `nvidia-smi` each exit 2 on a
call they do not model, so `make check` enforces the rule instead of trusting the next person to
repeat it by hand. The cases are one per dispatch layer rather than one per stub: docker is asked
for an unknown command, an unknown compose subcommand, and an unknown format for both an image
and a container; and later, when `kira models` arrived, three more for `compose exec` — an
unknown service, an unknown program and an unknown ollama action, none of which had a guard
until that gap was pointed out. That container-format case was missing from the first version,
and removing its guard is what showed the case earns its line. The curl flag case passes an *allowed* URL, because the stub
parses flags before URLs and a refused URL would hide which guard did the work. `envsubst` is
excluded on purpose — a filter, every input valid, nothing to refuse — and over-strictness is
caught from the other side, since the verdict runs need the modelled answers.

Reviewing that section cut its helper to three lines: it now calls `run_cmd` and `want_rc 2`,
where the first version counted runs, captured output and reset the reporting flag itself — the
same bookkeeping `run_cmd` already does. Nothing else changed: the assertions stay on exit
status, not on the stub's message, so they do not couple to wording that exists to be read by a
person debugging, not by a test. At thirteen cases the section was regrouped by stub with the comments cut to the
one that prevents a false pass, and counting guards against each stub's refusal branches is what
found the gap: curl had four ways to refuse and two guards. The count now matches for every stub
(docker 7, curl 4, one each for the rest) with one exception worth stating — curl's
no-URL branch is not observable through the exit code, because the URL check answers the same
way when it is removed; that case pins the contract and the message, not the branch.

Removing a guard is now a failing check:

```
curl:      unknown-URL branch → `:`        → suite exit 1: guard: curl refuses 'http://127.0.0.1:9999/':
                                             exit 0, wanted 2
docker:    unknown-command branch → exit 0 → suite exit 1: guard: docker refuses 'ps': exit 0, wanted 2
docker:    container-format branch → `:`    → suite exit 1: guard: docker refuses
                                             'inspect -f {{.Name}} kira-bridge': exit 0, wanted 2
systemctl: default branch → exit 0         → suite exit 1: guard: systemctl refuses
                                             'is-enabled nginx.service': exit 0, wanted 2
```

**`kira prepare` is covered now too**, having previously been called by the suite without being
checked. The two scenarios assert the two different promises inside that one function.
*Preserved*: a hand-written `KIRA_TOKEN` survives a second run, a local `aliases.yaml` edit
survives, and the log must not say `generated`, `created …/conf/.env` or `seeded …/aliases.yaml`
— a regenerated token locks the bridge out of its own configuration. *Derived*: the rendered
config and hermes's `.env` are rebuilt from `.env` on every boot by design, so asking them to
stay byte-identical would pin the bug; instead the scenario asserts identical output while the
inputs are unchanged, then changes `KIRA_BRAIN_MODEL` and asserts the new value arrives while
the token still does not change. A third run rotates `HASS_TOKEN` and requires the new value in
`state/hermes/.env` — which is the function's own justification for rewriting that file (“adding
HASS_TOKEN later takes effect on the next boot”), turned into an assertion. Setting that value needed a helper: the suite writes its own
`.env`, so a key the shipped example has was simply absent and the first `sed` matched nothing
— which the scenario reported as a failure to propagate, correctly. The helper now
replaces-or-appends and stops if the line did not land.

Each of those bites when the behaviour is broken:

```
ensure_secret overwrites every key     → FAIL prepare: … output should not mention: generated;
                                         KIRA_TOKEN was regenerated: the hand-written value is gone
conf/.env rebuilt from the example     → FAIL prepare: … output should not mention: created …/conf/.env
KIRA_BRAIN_MODEL pinned in the renderer→ FAIL prepare: … the new KIRA_BRAIN_MODEL did not reach
                                         the rendered config
HASS_TOKEN pinned in hermes's renderer → FAIL prepare: … hermes .env still carries the previous
                                         HASS_TOKEN
```

**`kira`'s own verbs are covered too** — the ones the suite had never called. Two scenarios assert
the usage line: no argument and an unknown one both exit 1 and print `usage: kira
{prepare|models|update|verify}`, which is what a mistyped systemd `ExecStart` or a user reaching
for a verb that was never built sees. Two more run `kira models` against the stub engine, which
needed `compose exec` in the docker stub — modelled per program (`ollama pull`, `ollama create`,
the warm-up `curl`) and failing per model through `fail-pull.<model>`, because “the pull failed”
is only meaningful if the stub knows which pull. The happy path asserts the four lines a person
reads (base pull, 64k create, vision pull, `models ready: …`); the failure path makes the vision
pull fail and asserts a warning, exit 0, and a report that still finishes.

The stub's first `exec` handler did not shift past the word `exec` and read it as the service
name, so `kira models` exited 2 — the new scenario caught that immediately, as exit 2 from the
stub rather than a wrong message.

```
unknown verb exits 0                  → FAIL kira: an unknown subcommand …: exit 0, wanted 1
vision pull failure no longer warned  → FAIL models: … output does not mention: vision model
                                        pull failed
final line reworded                   → FAIL models: … does not mention: models ready:
                                        hermes3:8b-64k, qwen2.5vl:7b
```

**Sensitivity is a check now, not a ritual** (`make mutants`, same day). Every mutation above
was applied by hand, and three of them silently did nothing — a wrong argument position, a wrong
column, a backtick inside a quoted command — each of which looks exactly like “not caught”, the
one answer that teaches the wrong thing. So the sabotages are a table instead:
`appliance/test/mutants.py`, thirteen behaviours, each applied to a temporary copy of the tree and
each required to make the suite fail.

What keeps the harness honest:

- *A copy, not the tree.* `appliance/` is copied; `bridge/`, `kira-core/`, `compose/` and
  `config/` are symlinked, because `kira-core` is 123 MB and ten copies of it would make the
  target too slow to run. Any mutation whose path resolves outside the copy is refused — a
  symlinked tree must never be writable by a sabotage.
- *A baseline first.* The unmutated copy must pass, or a failing suite would make every mutation
  look caught.
- *Attribution per mutation.* Each entry names the assertion that must notice. Without it the
  harness passed 10/10 while one mutation was caught by the wrong check: rebuilding `.env` every
  boot is noticed by acceptance's ownership assertion before `kira prepare`'s own scenario, so
  the prepare coverage it claimed was never exercised. That entry now requires
  `prepare: a second run keeps secrets and local edits`.
- *Restoration proven, not assumed.* The file is copied back from the pristine tree and its
  sha256 must match the original before the next mutation starts.
- *“Changes nothing” is a failure.* `old == new` is rejected before any suite run, an entry whose
  text no longer exists is rejected, a malformed entry is rejected, and a text change with no
  behavioural effect is reported as NOT CAUGHT. The table is code and it rots; none of that may
  read as a covered mutation.

```
$ make -C appliance mutants
mutants: baseline passes (10 mutations to try)
  caught      checks.sh: a stale stamp reads as ok
              FAIL  verify: bridge image predates the release: exit 0, wanted 1
  caught      checks.sh: a container on the wrong image reads as ok
              FAIL  verify: container runs the previous image: exit 0, wanted 1
  caught      acceptance: an unstamped image stops warning
              FAIL  acceptance: bridge image carries no stamp: output does not mention: 1 warned
  caught      kira verify_running: a stopped container passes
              FAIL  update: container has the new image but is not up: … state is 'exited'
  caught      kira models: a failed vision pull goes unwarned
              FAIL  models: a failed vision pull warns and still finishes: …
  caught      kira: an unknown verb exits 0
              FAIL  kira: no subcommand prints the usage line: exit 0, wanted 1
  caught      kira prepare: .env is rebuilt on every run
              FAIL  prepare: a second run keeps secrets and local edits: … mention: generated
  caught      kira update: a failed build is not fatal
              FAIL  update: build fails, containers untouched: … mention: build failed — …
  caught      checks.sh: an unhealthy bridge reports as ok
              FAIL  verify: the bridge answers but is unhealthy: exit 0, wanted 1
  caught      checks.sh: an ownership mismatch reads as ok
              FAIL  verify: media directories have the wrong owner: exit 0, wanted 1
  caught      checks.sh: an empty secret counts as set
              FAIL  verify: a required secret is empty: exit 0, wanted 1
  caught      stub docker: compose exec accepts any service
              FAIL  guard: docker refuses 'compose exec -T redis ollama pull hermes3': exit 0
  caught      stub curl: any URL answers 200
              FAIL  guard: curl refuses 'http://127.0.0.1:9999/': exit 0, wanted 2
mutants: 13/13 caught          (68 s wall)
```

The harness's own failure modes, each proven by inserting the bad entry:

```
old == new (changes nothing)     → BROKEN  no-op probe: the mutation changes nothing
                                   exit 2, before any suite run
a comment reworded (text only)   → NOT CAUGHT  inert probe; 10/11 caught; exit 1
an entry with four fields        → mutants: entry 0 is malformed — want 5 strings; exit 2
```

The first version of that table had neither the attribution field nor the validation step — my
own probe entries were malformed and died on unpacking, which is the same defect the harness is
built to catch, one level up. Sixty-eight seconds (thirteen mutations × the suite) is cheap
enough to run before a commit and too slow to sit inside `make check`, so it is its own target.

**`kira verify` proves the box works, not just that it is assembled** (same day). The gap was not
theoretical: a box could carry this release's stamp, run the right container on the right image,
and still answer nothing — bridge up with a dead dependency, media disk never attached, a secret
the boot never generated. `kira verify` passed all of that, and it is the only check that runs
unattended after `kira update`.

Five facts moved into `checks.sh`, one function each, same `<status>\t<evidence>` shape as the
stamps:

```
release_health URL           ok | no-curl | unhealthy, <curl's own words>
release_mount PATH           ok | not-mounted
release_owner PATH EXPECTED  ok | no-path | mismatch, <uid:gid>
release_perms FILE EXPECTED  ok | missing | wrong, <mode>
release_secret KEY VALUE     ok | empty
```

`release_secret` takes the value rather than reading `.env`, because the parser is shared too and
this file should not know where `/etc/kira` is. It never prints the value: a check that leaks a
token into a log is worse than the fault it reports.

The acceptance report was moved onto all five (healthz, mount, `drop` ownership, Hermes's home,
`.env` mode, secrets), so the same fact has one definition and only the severity differs — FAIL
from verify, SKIP or WARN from the report, exactly as with the stamps. A healthy box is now
twelve PASS lines: six stamp/container, one healthz, three media (mount, directories, owner) and
two secrets (mode, presence).

`kira verify --json` prints the same findings as one document, because a monitor cannot parse
PASS lines:

```
{ "ok": false, "checked": 12, "failed": 1,
  "checks": [ { "ok": true,  "message": "bridge: kira-ai-bridge carries this release's stamp (…)" },
              { "ok": false, "message": "media: /srv/media is not a mount point — …" } ] }
```

The findings are collected once and printed once, so the two modes cannot disagree; progress
lines go to stderr, so stdout parses on its own; the exit code is the same 1. Messages are
escaped before they reach the document, because curl's error text is not ours and a JSON
report that only parses on good days is not machine-readable.

Two stubs grew a modelled failure rather than a new refusal: `curl` answers `health-fail` with
exit 22 and its own `503` wording for `/healthz`, and `mountpoint` answers `no-mount` with exit 1,
which is what the real one does for a path that is not a mount point. Neither is a stub
shortcoming, so neither exits 2.

Ten new scenarios — nine verdicts and the `.env` guard — take the suite to 53 runs. Each new
verdict was sabotaged, and each bled:

```
owner check always passes        → FAIL verify: media directories have the wrong owner: exit 0, wanted 1
unhealthy reports as ok          → FAIL verify: the bridge answers but is unhealthy: exit 0, wanted 1
an empty secret counts as set    → FAIL verify: a required secret is empty: exit 0, wanted 1
media directory check removed    → FAIL verify: a media directory is missing: exit 0, wanted 1
JSON document always says ok     → FAIL verify --json: a fault is reported…: not the documented document
```

A sixth attempt, to make the unhealthy branch report `ok`, did not apply at all — a literal `\n`
inside double quotes, instead of a newline — and the suite passing was the correct answer to a
mutation that never happened. That is the seventh time a silently inert edit has looked like a
passing test in this project, and the reason `make mutants` now refuses a table entry whose text
is not found.

**Review of the verify extension** (fresh eyes, an hour later). What came out, and why each cut was
safe:

- *Two statuses nothing could ever reach.* `release_owner` answered `no-path` and `release_perms`
  answered `missing`, but every call site guards first (`[ -d ]`, `-s`, and verify's own `.env`
  guard), so neither branch had ever run and neither could. Both are gone. Removing `missing` on
  the strength of an untested guard would have been a guess, so the guard is now the 53rd
  scenario: no `.env` at all stops verify before any check.
- *A parameter that only echoed.* `release_secret KEY VALUE` printed the key back to a caller that
  had passed it in. It takes the value now, and both call sites lost a variable they read and
  never used. `release_mount` likewise stopped printing the path it was given. The evidence is
  now only what the caller could not know: a mode it never asked about, an owner it guessed at,
  curl's own words.
- *A loop written twice.* `report` had two loops that had to print the same list in the same order,
  and two `$( … && printf true || printf false)` boolean tricks. One loop, one `flag`/`word`
  pair, and the overall `ok` computed only in JSON mode.
- *Dead locals and dead setup.* `verify_secrets` assigned `mode=""` and used `detail`;
  `verify_media` read a `detail` it discarded; acceptance read `mount_path` and `secret_k` it
  discarded; and the unknown-option scenario reset the stub engine that verify never reaches,
  because arguments are parsed before any check runs.

What did *not* get cut: the five verdicts. Each is used by both commands (`release_owner` answers a
question `[ -d ]` cannot, `release_health` is the only way either learns whether the bridge
replies) and none is a wrapper over another. Smaller would have meant fewer facts, not less code.

The mutation entry for the empty-secret check followed the signature change from `$2` to `$1`.
Had it not, `make mutants` would have refused it as stale text rather than skipping it — which is
the whole reason that harness validates its own table before running anything.

**The appliance's shell has a linter now** (shellcheck 0.11.0, shfmt 3.14.1, both
pinned). `make check` runs both over the 12 shell files in `appliance/`. Twenty-one findings, none
of them noise once read:

- *`checks.sh` claimed `#!/bin/sh`* and used `local` and `${id:0:12}` — eight findings all saying
  the same true thing: the file is bash and both callers are bash. It says
  `#!/usr/bin/env bash` now. (`env.sh` is the opposite case: sourced, never executed, so it has
  no shebang and a `# shellcheck shell=bash` directive instead.)
- *Seven `[ cond ] && ok … || bad …`* (six in acceptance, one in the suite's `trap`). ShellCheck's
  warning is real: `bad` runs when `ok` fails, not only when the condition does, and the failure
  counters are exactly what would then double-count. All are `if/then/else`.
- *Two `release_*` sources named `/usr/local/lib/kira/…`*, which does not exist off the box.
  `# shellcheck source=env.sh` alone was not enough — the path resolves against the working
  directory, so linting from the repo root still complained. `--source-path=SCRIPTDIR` makes the
  directive mean what it looks like it means.
- *One SC2016 in `kira`*: `envsubst '${OLLAMA_BASE_URL} …'` must not expand, so it is a disable
  with the reason on the line above, not a rewrite.
- *One unused variable*: `COMPOSE` in acceptance, left behind when the freshness checks moved
  into `checks.sh`.

`shfmt -i 2 -ci` rewrote eleven files (585 insertions, 249 deletions), almost all of it the
suite's scenario one-liners becoming one statement per line. That is not only cosmetic: it makes
the mutation anchors stable, and two of them had to be re-anchored because of it — refused as
stale text rather than silently skipped, which is what the harness is for. `-kp` was tried first
and rejected: it preserves the original column offsets, so splitting `name=…; stub_reset;
healthy` produced setup lines pushed thirty columns across the page.

The gate was wrong twice before it was right, both caught by running it: `env.sh`'s missing
shebang, and then my comment explaining the directive — the line began with the word
`shellcheck`, so the linter parsed the explanation as a directive and reported SC1073.

Proven to bite:

```
unquoted "$CONF/.env"          → SC2086            → check: FAILED
one line indented by hand      → shfmt -d non-empty → check: FAILED
scripts/healthcheck.sh's cd    → SC2164            → check: FAILED
tools absent from PATH         → "skip: shellcheck/shfmt not installed (…); STRICT=1 makes this fail"
                                 check: ok
```

That skip is the one soft spot, and it is the repo's existing convention: without python3 the TOML
and JSON guards skip the same way, and `STRICT=1` is the gate for anything that must not be
green by default.

**The lint pass, re-read.** Two questions, both settled by measurement rather than by taste.

*Was the reformat worth its churn?* 978 changed lines, of which 776 survive `git diff -w`. Almost
all of it is one statement per line, driven by 105 multi-statement lines in `run.sh` alone (57 in
`kira`, 47 in `acceptance.sh`). That the reformat is behaviour-free is not an inference from the
suite passing: strip every space, tab, newline and `;` from both sides of the commit and five of
the eleven files come out byte-identical (`bootc`, `curl`, `envsubst`, `mountpoint`, `systemctl` —
the stubs, where nothing but layout moved). The other six differ only where a finding is named
above, plus the shebang and its comment. Worth it: the churn buys a gate that runs on every future
edit, and it caught a latent portability bug (`checks.sh` claiming `sh` while using bash
substrings) that no test on this box could have caught.

Two of my own choices did not survive the re-read. The `case` arms lost their column alignment —
unavoidable, shfmt has no flag to keep it, and one statement per line is readable. The other was
`>"$file"` where the tree had written `> "$file"`, and `shfmt -sr` looked like the fix until it
was measured: it also rewrites `2>/dev/null` to `2> /dev/null`, and the pre-lint tree writes
redirects unspaced 62 times and spaced 0 times. `-sr` would have traded 62 regressions for 4
improvements, so it was reverted and the flags stand as they were. The measurement is the point:
the reformat is defensible, that one detail inside it is not the repo's, and 134 lines of
re-churn to change it was the wrong price.

**`scripts/` is linted too now.** Nine shell files (`scripts/*.sh`, `scripts/satellite/*.sh`): the
host installers' helpers, the backup, healthcheck, gaming-mode and satellite scripts. Four
findings, three of them real:

- *`scripts/env.sh` had no dialect* (SC2148). Sourced, never executed, so it takes the same
  `# shellcheck shell=bash` directive as `appliance/env.sh`, with the reason written in the file.
- *`healthcheck.sh` ran `cd "$ROOT"` unguarded* (SC2164). Everything below reads `./.env` and
  `config/` relative to the root, so a failed `cd` would have reported on whatever directory the
  caller happened to be in — worse than not reporting. It exits 2 now, naming the path.
- *`backup-kira.sh` pruned with `ls -1t | tail`* (SC2012), which cannot survive a backup directory
  whose path has spaces — the NAS case its own header advertises. It sorts `find -printf '%T@\t%p'`
  numerically instead. The pruning was then exercised, not assumed: five planted backups with known
  mtimes and `BACKUP_KEEP=2` leave the newest two, a directory named `nas mount/` with
  `BACKUP_KEEP=1` leaves one, and a missing database still exits 1.
- *`render-hermes-config.sh` hands `${VAR}` names to envsubst in single quotes* (SC2016): a disable
  with its reason, like the one in `kira`.

`shfmt -i 2 -ci` rewrote six of the nine (`install-satellite.sh` most of all: its argument loop is
now one arm per line); the other three were already formatted. `make check` lints all 21 files in
one invocation, and the count it prints comes from the same wildcards it passes to the tools — so a
new appliance script, suite file, stub or `scripts/` file is covered on arrival instead of waiting
to be appended to a hand-kept list. The old list could be dodged by forgetting it; that was the
review's least visible finding and the cheapest to close.

Not covered, and now by exactly two files: `install-ai-box.sh` and `install-ha-box.sh` at the repo
root. Same shell, same gate available; they are not in `scripts/`, which is what this stage was
asked for. (The "fourteen files" this entry used to claim for `scripts/` was a guess that never met
the directory listing: the real count is nine.)

One process note: while proving the formatting gate I reverted `appliance/kira` with
`git checkout`, which was the *committed* file, not my working copy. The reformatting is
deterministic so re-applying it lost nothing, but the mistake is worth recording: the tree was
dirty on purpose.

Still not covered, and not hidden: no engine, so nothing here proves `docker image inspect`
returns real labels or that `compose up` recreates anything; the GPU, `--ask` and bootc-rollback
branches are skipped by the stubs; and `envsubst` is not the real one. `kira verify`'s new
verdicts have the same limit in a new place — healthz is answered by the curl stub, the mount by
the mountpoint stub, and an ownership mismatch is produced by changing `PUID` rather than by
`chown` (no root here). Those are the on-box checklist's job, and the checklist now says how to
perform each by hand.

**One naming rule for satellites: `kira-<room>`.** The docs and the installers said
`--name kitchen`, while every shipped default — `KIRA_ALERT_MAP`, the routine and
intruder packages, the bridge's fallback satellite — named
`assist_satellite.kira_kitchen`. A satellite installed the documented way would have
been invisible to camera alerts and library announcements, and `.env.example` never
mentioned `KIRA_DEFAULT_SATELLITE` at all, though `bridge/kira_bridge/config.py`
reads it.

The convention is the one the defaults already used: the satellite's `--name` is
`kira-<room>`, HA derives `assist_satellite.kira_<room>` from it, and the box's
hostname is the same (`kira-kitchen.local`). README, `docs/satellite.md`,
`docs/wake-word.md`, both Pi wrappers and `install-satellite.sh` now show that form;
`install-satellite.sh` warns (does not fail) on a name without the prefix, so the
mismatch shows up at install time instead of as an alert that goes nowhere.
`.env.example` gained the missing `KIRA_DEFAULT_SATELLITE=assist_satellite.kira_hall`
with the rule written next to it.

`docs/satellite.md` also gained **Starting without a Pi**: the Pi wrappers only pin
the port and the model, and `install-satellite.sh` is generic bash + apt + ALSA, so a
Debian/Ubuntu box with a USB conference puck can be the first satellite, pointed at
the AI box's wake service with `--wake-url <ai-box>:10400`.

Evidence: every command example in README, `docs/` and the two wrappers now passes
`--name kira-<room>` (the one remaining `--name kitchen` is the satellite doc's
explicit counter-example), and `make -C appliance check` is green (it also lints the
three edited scripts). Not verified: no satellite installed on any hardware, and the `assist_satellite` entity
id HA derives from a device name was not exercised against a live HA — the doc says
what to do if HA picks a different id.

**2026-12-11 — "Look at screen": the first thing KIRA looks at on purpose.** The
Transcript header gained a button. It asks the browser for one frame of a screen the
user picks (`getDisplayMedia`), scales it to 1600 px wide, and sends a JPEG data URL to
`POST /api/vision/screen`. The bridge asks the local `qwen2.5vl:7b` the same way it asks
about a camera snapshot, speaks the answer on `KIRA_DEFAULT_SATELLITE`, and puts both
lines in the transcript. The payload is decoded, size-checked (6 MB) and magic-checked
(JPEG or PNG) before the model sees it; the image is never written to disk, never put
in the transcript and never in a log line (a failure logs the byte count only).
`speak: false` keeps it silent, and a dead satellite loses the speech, not the
description.

Evidence: bridge suite **97 passed** (8 new cases in `bridge/tests/test_vision.py`: auth,
four refused payloads, oversize 413, success with announce, silent, dead speaker, model
failure, empty answer); `npm run build` clean (tsc + vite, 534 kB bundle). Not verified:
no real vision model was called and no browser was driven, so the capture path, the
spoken answer and the button's appearance were not seen. iOS Safari has no
`getDisplayMedia`; the button is written to say so.

**2026-12-25 — Talk orb low-power guard.**
- **Low Power Mode switch.** `KiraOrbView` reads
  `ProcessInfo.processInfo.isLowPowerModeEnabled` and listens for
  `NSProcessInfoPowerStateDidChange` while it is on screen. In Low Power Mode
  the timeline runs at 20 fps instead of 30, and `OrbEngine.draw(light: true)`
  draws half the particles, half the ring segments (61 points instead of 121)
  and every other waveform bar.
- **Even half density.** The particle set is built as two interleaved Fibonacci
  spheres of half the count each, so the every-other-dot subset is still an
  even sphere instead of an uneven spiral.
- **Less per-frame work in every mode.** Ring unit-circle points, ring tilt
  trigonometry and the waveform x / envelope / phases are precomputed once in
  `OrbEngine.init`; the Canvas loop only spins, yaws and projects them. The
  soft glow moved out of the Canvas into a static SwiftUI background gradient
  (the colour still eases with the orb state). The timeline pauses while the
  app is not active (`scenePhase != .active`), and Reduce Motion still holds
  one still frame.
- **Docs.** `docs/phone.md` notes the Low Power Mode behaviour under Talk mode.

Evidence: GitHub Actions run **51705806728** (attempt 1, commit `6799d3e`)
completed success on `macos-15-intel` with Xcode 16.4 / iPhoneOS 18.5 SDK: all
15 Swift files compiled, `Kira-unsigned.ipa` was packaged and artifact
`Kira-unsigned-ipa` was uploaded (854,444 bytes). All Swift files also parse
with tree-sitter-swift (syntax only). Not verified: Low Power Mode, the 20 fps
schedule and the orb motion were not observed on an iPhone or simulator (none
in this container), and no frame time was measured. See "Broken / not
verified".

**2026-12-25 — iPhone app redesign: KIRA brand, chat sidebar, Chat/Talk switch and the orb.**
- **Rebrand.** New `ios/Kira/Theme.swift` takes the wall panel's palette
  (`kira-core/src/theme/tokens.css`: void `#04070D`, chip `#0B1520`, ink
  `#E2F4FF`, dim `#94ACBE`, core `#38F6FF`, warn/good/alert) so both surfaces
  look like one product. The app icon
  (`ios/Kira/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png`, 1024 px RGB,
  no alpha) is the orb on the void background; `project.yml` sets
  `ASSETCATALOG_COMPILER_APPICON_NAME`, `CFBundleIconName` and
  `UIUserInterfaceStyle: Dark`.
- **Claude/ChatGPT layout.** `ChatView.swift` is now a shell: top bar (chat
  list button, chat title and connection state, Chat/Talk switch), a chat pane,
  and a slide-in `SidebarView.swift` drawer with New chat, the chat list
  (relative time, long-press delete) and the account row with Settings. User
  messages sit in right-hand bubbles; KIRA answers are plain left-hand text
  with a small orb mark and engine label. The empty chat shows the live orb and
  three suggestion chips. The composer keeps text and voice, with the recording
  note and error banner above it.
- **Chat history on the phone.** `Models.swift` adds `Conversation` and makes
  `ChatMessage` Codable; `AppModel` keeps `conversations` and `activeID`,
  titles a chat from its first user line, saves to
  `Application Support/Kira/chats.json` (ISO-8601 dates, atomic, file
  protection) and deletes the file on sign-out or when a different identity
  signs in. `startNewChat`, `selectChat` and `deleteChat` are in `AppModel`.
- **Talk mode and the orb.** `OrbView.swift` redraws the panel's orb natively in
  SwiftUI `Canvas` with the same geometry and state table as
  `kira-core/src/orb.ts`: Fibonacci-sphere particles in three depth bands, the
  three tilted rings, the 64-point waveform, eased colour and speed changes,
  the same `idle` / `wake` / `listening` / `thinking` / `speaking` / `alert`
  styles, on a 45° camera at z = 4.6. Runs at 30 fps; reduce-motion holds one
  frame. `TalkView.swift` drives it from `AppModel.orbState` (listening while
  recording, thinking while sending, speaking while the WAV reply plays, idle
  otherwise) with live mic level from `AudioRecorder` metering. Big mic button
  and spoken-replies pill; the last exchange sits under the orb.
  `AudioPlayer` now reports when playback ends. The same orb is the Connect
  screen hero and the empty-chat mark.
- **Docs.** `docs/phone.md` "Using the app" covers chats, both modes and where
  the speaker toggle lives; `ios/README.md` describes the layout.

Evidence: GitHub Actions run **51703065878** (attempt 2, commit `a84d537`)
completed success on `macos-15-intel` with Xcode 16.4 / iPhoneOS 18.5 SDK:
XcodeGen generated the project, `xcodebuild ... CODE_SIGNING_ALLOWED=NO build`
compiled all 15 Swift files (including the new Canvas orb), packaged
`Kira-unsigned.ipa` and uploaded artifact `Kira-unsigned-ipa` (850,162 bytes).
Attempt 1 built and packaged too; only the artifact upload timed out in
GitHub's CreateArtifact API, and the rerun passed. The downloaded IPA was
opened and checked: `Payload/Kira.app` holds the compiled `Kira` binary,
`Assets.car`, `AppIcon60x60@2x.png`, and an Info.plist with
`CFBundleDisplayName KIRA`, `CFBundleIconName AppIcon`, `CFBundleIcons`,
`UIUserInterfaceStyle Dark` and `MinimumOSVersion 16.0`. The icon was rendered
and inspected (particle sphere, three rings, cyan on void); `ios/project.yml`
and both asset-catalog JSON files parse; all Swift files parse with
tree-sitter-swift (syntax only). Not verified: no one has seen the app on a
screen (no simulator, iPhone or screenshot in this container), so the sidebar,
title truncation, Chat/Talk switch, orb motion and layout are unconfirmed; the
app was not sideloaded. See "Broken / not verified".

**2026-12-24 — Phone app: remote KIRA for the owner and a few friends.**
- **Bridge phone API.** `GET /api/phone/me`, `POST /api/phone/chat`,
  `POST /api/phone/voice` accept a named token from `KIRA_PHONE_TOKENS`
  (`name:role:token`, tokens ≥ 16 chars, constant-time compare) or
  `KIRA_TOKEN`. Phone tokens reach `/api/phone/*` only; any other
  `/api/` or `/v1/` route with a phone token is refused with 403. A sliding
  one-minute window (`KIRA_PHONE_RATE_PER_MIN`, default 12) returns 429 per
  token. Guest turns go to the gated web search (live questions) or the
  research Hermes profile (plain questions) — the house router is never
  called, so guests cannot touch Home Assistant, cameras or the household
  transcript. Owner phone tokens use the house router and are recorded like a
  typed panel command.
- **Voice in, voice out.** `voice.py` is a Wyoming client for the existing
  `whisper:10300` and `piper:10200` services (pinned `wyoming==1.12.0` in the
  hashed lock). WAV 16 kHz mono takes a pure-Python fast path; other formats
  go through the bridge image's ffmpeg. Recordings are capped at 10 MB and
  60 s. STT failure is 502; TTS failure returns the text with `audio: null`.
- **Remote access without a house-network hop.** Optional
  `compose/ai-box/docker-compose.tunnel.yml` adds
  `cloudflare/cloudflared:2026.12.2` and publishes only the bridge. New
  `.env.example` keys: `KIRA_PHONE_TOKENS`, `KIRA_PHONE_RATE_PER_MIN`,
  `KIRA_TUNNEL_TOKEN`.
- **iOS app.** `ios/` holds a SwiftUI app (iOS 16+, no third-party packages):
  connect screen, chat, 16 kHz mono WAV recording, WAV reply playback, Keychain
  token storage, automatic reconnect on launch/foreground/network change, and
  `kira://connect?url=…&token=…&name=…` invite links. `ios/project.yml` is the
  XcodeGen project; `.github/workflows/ios.yml` builds an unsigned IPA on a
  macOS runner for Sideloadly/AltStore signing. Docs: `docs/phone.md`.

Evidence: bridge suite **140 passed** (18 new cases in
`bridge/tests/test_phone.py`: token parsing and scoping, guest vs owner routing,
rate limit, Wyoming transcribe and synthesize round trips against a real local
TCP server, WAV decode fast path, ffmpeg resample, `/api/phone/voice` end to end
with fake whisper/piper servers, STT failure 502); `wyoming==1.12.0` was the
only package added by `pip-compile` (both locks re-generated, hashes kept); all
new YAML (`docker-compose.tunnel.yml`, `ios/project.yml`, the workflow) parses.
Not verified: the Swift app was never compiled (no macOS/Xcode/Swift here), the
workflow never ran, nothing was sideloaded, the tunnel was never started against
real Cloudflare, and the phone voice path never talked to the real whisper or
piper containers — only to local fake Wyoming servers and this container's
ffmpeg, not the bridge image's.

**2026-12-24 — Phone app review before first sideload and public tunnel.**
- **Auth lockout closed (bridge).** `auth_guard` used to return 429 before it
  looked at the bearer token, counted per client address. Behind the tunnel
  every request has the same client address, so one stranger sending 20 bad
  guesses every 5 minutes could stop every friend from using Kira. It now
  checks the token first; only an invalid token is counted, and a valid token
  still works while the failure window is full.
- **Overload is now bounded.** `PhoneGate` allows `KIRA_PHONE_MAX_CONCURRENT`
  phone turns at once (chat or voice, default 2); extra callers get HTTP 503
  `Kira is busy right now. Try again in a moment.` at once. The answer to "how
  many people": no limit on tokens, `KIRA_PHONE_RATE_PER_MIN` (12) requests a
  minute per token, 2 turns running at once by default, and the one RTX 3060 /
  whisper / piper pair is the real ceiling. HA satellite voice is separate and
  shares the GPU.
- **Body caps cannot be bypassed with chunked encoding.** `/api/phone/voice`
  and `/api/phone/chat` read the request stream with a hard byte limit (10 MB
  audio, 64 KB JSON) instead of trusting `Content-Length`; `/api/phone/chat`
  parses its own bounded JSON.
- **ffmpeg is pinned to the local temp file.** `-protocol_whitelist file` on
  the input and `pipe` on the output, plus `-nostdin`: an uploaded playlist can
  no longer make ffmpeg fetch an HTTP/FTP/file URL from inside the compose
  network. Verified with real ffmpeg 7.0.2 on an 8 kHz WAV resample.
- **Guest lookups leave no house trace.** `WebTools.ask(record=False)` is used
  by `guest_answer`: no `web_turns` row, no `web` event on the panel bus. Guest
  answers also send a fresh `X-Hermes-Session-Id` per turn (both in
  `research_chat` and `research_summariser`), so guests cannot read each
  other's history through the research gateway. Hermes' own session behaviour
  is unverified here (no gateway running).
- **iOS fixes (not yet compiled).** `AppModel.handle(url:)` now requires
  `kira://connect`, an `https://` server URL and a valid token, and a failed
  invite no longer overwrites a working session; `failed(_:)` and `refresh`
  keep `connected` on HTTP errors, go `offline` only on network errors, and
  sign out on 401; `connect` keeps an existing session on a bad edit;
  `KiraApp` marks the `.task` closure `@MainActor`; Keychain items are
  `AfterFirstUnlockThisDeviceOnly`; requests use
  `reloadIgnoringLocalCacheData`; `project.yml` adds
  `NSLocalNetworkUsageDescription` for LAN use.

Evidence: bridge suite **145 passed** (new cases: valid token survives the
failure window, chunked audio over the cap is 413 before decoding, busy gate
returns 503 with Retry-After 5, ffmpeg arguments carry the protocol whitelist,
guest web lookup writes no `web_turns` row; `test_api.py` auth-throttle test
updated for the new order). `test_decode_audio_other_rates_use_ffmpeg` ran
against the sandbox's real ffmpeg 7.0.2 with the new flags. Not verified: the Swift changes were not compiled here (no Swift compiler in this container).
The first GitHub macOS runs on arm64 `macos-15` never started: both were
cancelled after "The job was not acquired by Runner of type hosted even after
multiple attempts". The workflow now uses `macos-15-intel` (x64, 4 CPU / 14 GB)
and downloads the pinned XcodeGen 2.49.1 release zip with a SHA-256 check
instead of `brew install xcodegen`, which sat for over 7 minutes on the first
Intel run. Build outcome is on the Actions tab (latest `iOS unsigned build`
run). No tunnel, Cloudflare, real whisper/piper or Hermes gateway was
exercised.

**2026-12-15 — Full review, stage 7: features the house needs.**
- **Timers now ring.** Home Assistant's `timer.*` helper only changes state when
  it finishes, so every KIRA timer (the quick sentence and the timers the
  kira-timers skill starts) finished in silence. New `kira_timer_finished`
  automation in `kira_core.yaml` listens for `timer.finished` and announces "The
  kitchen timer is done." on all satellites, or "Your reminder is due." for
  `timer.reminders`. `force: true` so quiet hours do not swallow a timer; the
  per-room mute booleans still apply.
- **Internet gate by voice.** "internet off" / "turn off the internet" /
  "offline mode on" and the opposite now run through `KiraInternetOff` and
  `KiraInternetOn` → `rest_command.kira_net_offline` (`PUT /api/net/offline`,
  the same call the panel's Internet switch makes).
- **Panel reload keeps context.** `live.ts` now also seeds up to 6 recent
  camera events from `/api/state` when the WebSocket opens; the 10 s camera
  renderer picks them up without replaying the alert sound. Live events are
  never overwritten by the snapshot.

Evidence: YAML load + Jinja renders of the timer condition, the announcement
line for `timer.kitchen` / `timer.reminders` / `timer.living_room`, and the
`kira_net_offline` payload for `true` / `false` / undefined (all parse as JSON);
`cd kira-core && npm run build` exit 0; bridge suite **122 passed**;
`make -C appliance check` exit 0 (54 stub runs, 23 shell files). Not verified:
nothing ran inside a live Home Assistant instance, and no browser/e2e test of
the panel ran.

**2026-12-15 — Full review, stage 6: docs match the tree.**
- README: "Nothing leaves the LAN" and "only NTP" now name the two-URL 30 s
  connectivity probe (`KIRA_NET_PROBES`, `KIRA_NET_INTERVAL_S`) and how to point
  it at a LAN address; test count 105 → 122.
- `docs/compare-open-ultron.md`: same probe correction; 122 bridge tests and 54
  stub runs; the guard-rails row and the approval-gate suggestion now credit
  KIRA's social-only yes-before-acting, kill switch and action log.
- `docs/web-social-library.md`: `SEARXNG_SECRET` is generated by the installer;
  the dead `docs/manual-steps.md` reference now points at the README's
  "What is verified, and what is not" section.
- `replica/backend.md`, `replica/skipped.md`: dead `manual-steps.md` references
  replaced.
- `docs/ha-box.md` backups: real locations (`bridge-data` volume with
  `/data/kira.sqlite3`, `frigate-db` volume, `$KIRA_MEDIA_ROOT` recordings/music/
  drop, `config/hermes/`), not `data/`.
- `replica/architecture.md`: Frigate `0.18.3` with CPU detector (not `-rocm` /
  RX 7600), 12 GB RTX 3060 with CUDA (not 8 GB / ROCm) in three places.
- PROGRESS Done rows: bridge count 122, shell lint 23 files; Commands line
  21 → 23 files.

Evidence: grep over README, docs and replica shows no stale counts or dead
`manual-steps.md` refs left (historical `build-log.md` and old PROGRESS log
outputs are left as written). Prose only.

**2026-12-15 — Full review, stage 5: panel, ops and installers.**
- Panel transcript: a typed dashboard command was pushed locally *and* arrives as
  the bridge's `transcript` WebSocket event, so every line showed twice. Removed
  the local push. A freshly opened panel was blank until the next turn: on WS
  open it now fetches `/api/state` and seeds the last 40 transcript lines (only
  if the snapshot is at least as long as what arrived live meanwhile).
- Low power: restoring the stored preference clicked the button, which toggled a
  panel that had booted low back to high, and a stored "off" was ignored. Both
  directions now call one setter.
- nginx: `X-Content-Type-Options` and `Referrer-Policy` were dropped in every
  location that sets `Cache-Control` (nginx `add_header` inheritance); repeated
  in each location with `always`.
- `config.json` entrypoint: values were interpolated raw (a quote or backslash
  produced invalid JSON) and `lowPower` came from the shell; values are now
  escaped and `lowPower` is a JSON boolean (config.ts does `Boolean(raw.lowPower)`, so
  the string "0" would be true).
- `gaming-mode.sh off` now re-renders Hermes config from `.env` and restarts
  `hermes`, undoing an earlier `remote`.
- `appliance/kira`: `models` waits up to 30 s for `/api/tags` before pulling or
  creating a model; `prepare` prints the HASS_TOKEN hint only when it is empty
  and stops passing the removed vision template variable. The stub harness now
  allows the `/api/tags` URL.
- Pi Zero installer: sets the governor to `ondemand` only when it differs, and
  says so when the kernel does not offer it.
- `.dockerignore` for `bridge/` and `kira-core/`; kira-core base images pinned by
  index digest (`node:22-alpine` `sha256:2dcba0c1…`, `nginx:1.27-alpine`
  `sha256:65645c7b…`, resolved 2026-12-15).
- Root installers formatted with shfmt, two SC2015 sites fixed, and added to the
  appliance Makefile lint gate (21 → 23 host shell files).

Evidence: `cd kira-core && npm run build` exit 0 (`tsc --noEmit` + vite build);
`make -C appliance check` exit 0 (54 stub runs, 23 shell files linted); the
entrypoint tested under `/bin/sh` and parsed with `json.load` for quote/backslash
and 1/0. Not verified: no browser or e2e run of the panel, no Docker build (so
the digest pins are untested here), no live `gaming-mode.sh remote/off` run.

**2026-12-15 — Full review, stage 4: Home Assistant and Hermes config.**
- Wake alarm: `kira_alarm_weekend` existed but was not a trigger, while the
  weekday helper rang every day. The automation now has two time triggers
  (`weekday`/`weekend` ids) and a condition that lets weekday ring Mon–Fri and
  weekend ring Sat–Sun.
- "timer ten minutes": the intent did `minutes | int` on a text slot ("ten" became
  0 s) and the speech read "Timer, ten minutes." The intent maps number words
  one…sixty to digits and lets digits pass through. The self-referential fixed
  slots (`minutes: "{minutes}"`, `message: "{message}"`) were removed.
- `kira_away` turned quiet hours on as a crude away marker, which would silence
  driveway camera alerts while out. Removed. The routines skill now describes
  `kira_good_night` and `kira_away` as the scripts actually are (no locks, no
  alarm arming); good-night speech no longer says "Locking the house down".
- `kira_core`: added `timer.living_room`, `timer.bedroom`, `timer.reminders`
  (referenced by the skills, never defined). `docs/home-assistant.md` now says
  how to add the Local To-do `Kira Todo` (`todo.kira_todo`); the lists skill asks
  the agent to discover todo entities before using one.
- `sensor.kira_routines` counted every script while its names attribute listed
  only KIRA ones; the count now uses the same filter.
- `configuration.yaml` header no longer claims a fresh HA OS copy works without
  `default_config:`; it explains merging and keeping HA's own line.
- Hermes: removed the unused `${KIRA_VISION_MODEL}` from the template,
  renderer and installer. Skills: `kira-web` dead `kira-house` ref, camera-alerts
  dead `KIRA_BRIDGE_URL` ref, YouTube `rate_limited` → `rate_capped` + `disabled`,
  timers/lists aligned with the real entities.

Evidence: all six HA YAML files load; Jinja renders checked (`ten`/`twenty`/`15`
timer → `00:10:00`/`00:20:00`/`00:15:00`, alarm condition for Mon/Sat × both
trigger ids, routine count 2 of 4 fake scripts, no self-referential slots);
`make -C appliance check` exit 0; `bash -n install-ai-box.sh` ok. Not verified:
no live HA instance, Hassil matching not run, retry against real renderer not run
beyond lint.

**2026-12-15 — Full review, stage 3: web, social, music and library layers.**
- Social: confirmation expiry parsed the UTC `asked_at` with `time.mktime` (local
  time), so in Europe/Berlin a fresh "yes" was declined as expired and in New York
  expiry never happened. Now `calendar.timegm`. A stale pending action (older than
  60 s) is expired before a new write is checked, so it cannot block writes forever.
- Music: the local fallback and offline-local path catch `SourceFailed` into an
  `ok: False` result (Jellyfin not configured or a miss was a 500); a failed source
  is recorded once, not twice; an unexpected adapter error becomes `SourceFailed`;
  a yt-dlp timeout reaps its child and a missing yt-dlp is reported.
- Library: sha256, ffprobe, mutagen tags and file moves run in `asyncio.to_thread`
  so a slow file cannot stall every request for 15 s. A rejected file can be dropped
  again: `import_by_sha` matches imported states only and `create_import` reuses the
  existing row for that sha. Quarantine keeps earlier same-name rejections
  (`track-1.mp3`). Decline window and stamps use UTC (`timegm`/`gmtime`).
- Web: `read` streams the body and stops at `page_max_bytes` (it downloaded the
  whole thing first); `_public_host` rejects anything not `ip.is_global`, closing
  `100.64.0.0/10`; the DNS check runs in a thread; network errors become
  `RuntimeError("page unreachable")` instead of a 500.

Evidence: bridge suite **122 passed** (10 new: TZ-stable social confirm, stale
pending unblock, local miss result, offline local miss, repeated rejected drop,
unique quarantine, UTC decline window, shared-range rejection, streamed size limit,
network error mapping). Not verified: no real SearXNG, Jellyfin or yt-dlp here.

**2026-12-15 — Full review, stage 2: bridge core correctness.**
- `/v1/chat/completions` returns 422 for bad JSON, a non-object body or non-list
  `messages` (these raised 500 before). `/api/web/search` validates `limit` (integer,
  1–10) and `/api/intruder` turns a non-list `zones` value into `[]` (capped at 20).
- `_allowed_snapshot` rejects a non-numeric or out-of-range port; `_fetch_snapshot`
  catches `httpx.InvalidURL` so one bad allowed URL falls through to the event-id
  fallback instead of a 500.
- `camera_event_snapshot` URL-quotes `event_id` (it was interpolated raw, so `..`
  or `?` could reshape the Frigate URL).
- `_satellite_for_room` now matches `assist_satellite.kira_<room>` entity ids and
  resolves an area through `POST /api/template` (`area_id`/`area_entities`). The
  old code read `attributes.area_id` from `/api/states`, which HA never sends, so
  the area branch never matched in production.
- `Kira.start()` reopens the HA, Hermes and Ollama HTTP clients that `stop()`
  closed, so a second lifespan (the test suite, an in-process restart) is not
  left with closed clients. `status()` takes a lock so a cold start cannot run
  two collections at once.
- Token comparison encodes to bytes first (`compare_digest` raises `TypeError` on
  non-ASCII strings, which was a 500 instead of a 401).
- HA/Hermes/Ollama response-shape guards: non-object JSON now yields `UpstreamError`
  or an empty list instead of `AttributeError`.
- yt-dlp timeout reaps its child (`proc.wait()`), and a missing binary is reported
  as unavailable rather than a 500.
- Every `Store._connect()` is now a `sqlite3.Connection` subclass that closes on
  `with` exit; before, only refcounting closed the file.

Evidence: bridge suite **112 passed** (7 new: chat JSON shapes, search limit,
intruder zones, quoted event id, client reopen across lifespans, store close, room
entity-id match; the room tests now fake `render_template` instead of the nonexistent
`area_id` attribute). Not verified: no real HA/Ollama/Hermes here.

**2026-12-15 — Full review, stage 1: installers, Hermes isolation, camera-alert timeout.**
- `install-ai-box.sh` generates `SEARXNG_SECRET` when blank (compose refused to start
  searxng without it), and the closing log hint passes `--env-file .env`.
- The house `hermes` service now sets `HERMES_WEB_ENABLED=false` and
  `HERMES_BROWSER_ENABLED=false`: the bridge's internet gate is the only web path.
  `hermes-research` no longer mounts the whole `.env` (it was handed `KIRA_TOKEN` and
  `HASS_TOKEN`) and mounts only the web and social skills.
- Chromium's CDP port is no longer published on the host; only the bridge on the
  compose network reaches it.
- `rest_command.kira_intruder` gets `timeout: 40`, above the bridge's 30 s vision wait
  (HA's default 10 s would abort a slow description).
- Four Hermes skills called the bridge on port 8080 (SearXNG's port) instead of 8787.
- `install-ha-box.sh` prints the real `PIPER_VOICE` and omits the `secrets.yaml` copy
  line when the file was not written.
- `.env.example` drops the unused `KIRA_WAKE_WORD` and `CHROMIUM_PORT`.

Evidence: stub installer run: `generated SEARXNG_SECRET` (48 hex chars in `.env`), hint
carries `--env-file .env`; ha-box run with `PIPER_VOICE=en_GB-alba-medium` and
`KIRA_HOST=10.20.30.40` printed the custom voice, substituted the host into staged
`kira_core.yaml`, and showed the secrets line with a token and the "not written" hint
without one. `bash -n` and `shellcheck -S warning` clean on both installers; compose and
HA YAML parse. Not verified: no real compose/HA/Hermes container here.

**2026-12-15 — Cleanup pass over today's commits (no behaviour change).**
- compose: the NVIDIA reservation was copied into both `ollama` and `bridge`; it is now
  one `x-gpu: &gpu` anchor merged with `<<: [*restart, *gpu]`.
- `status.py`: dropped the `shutil.which("nvidia-smi")` guard (`subprocess.run` raises
  `FileNotFoundError`, which the existing `OSError` catch handles), simplified the
  first-line read in `_parse_nvidia_smi`, and call `ollama.up()` directly in the gather.
- `store.py`: removed the duplicate `PRAGMA foreign_keys = ON` from `SCHEMA`;
  `_connect()` sets it on every connection, including the one that runs `SCHEMA`.
- HA `kira_announce_go`: the mute check and announce action were copied for the `all`
  and single-target branches; one `repeat` now loops over a `for_each` that renders every
  available satellite for `all` and `[target]` otherwise.
- `docs/wake-word.md`: says the log ends with `Ready` instead of "discover kira";
  `docs/home-assistant.md` wraps the long compose line; the docker stub comment is shorter.

Evidence: bridge suite 105 passed; `make -C appliance check` exit 0 (21 shell files linted,
54 stub runs); compose parses with both `ollama` and `bridge` carrying the GPU reservation;
HA YAML parses and every template compiles; `for_each` renders a list for `all` and
`[target]` for one entity; the mute template gives False for muted kitchen and True for
hall and garage. Not verified: no Docker or Home Assistant here.

**2026-12-15 — Review fixes: compose `--env-file`, blank `KIRA_HOST`, off-loop GPU read.**
A second read of the day's diff found four small problems, all fixed:
- Every `docker compose -f compose/ai-box/docker-compose.yml ...` example (README.md,
  `docs/home-assistant.md`, `docs/wake-word.md`, `docs/web-social-library.md`, `docs/ollama.md`,
  `config/ollama/Modelfile`, the compose header) ran from the repo root without `--env-file .env`.
  Compose takes the project directory from the compose file (`compose/ai-box`), so it would fail
  on `${KIRA_HERMES_KEY:?...}`. All now pass `--env-file .env`.
- `install-ha-box.sh`: with `KIRA_HOST=` empty, my earlier substitution wrote the placeholder
  `<ai-box>` into staged URLs. It now warns and leaves the example IP.
- `bridge/kira_bridge/status.py`: `nvidia-smi` ran synchronously in the event loop; it now runs
  in `asyncio.to_thread` inside the existing `asyncio.gather`.
- README test count 104 -> 105; `docs/wake-word.md` no longer says `preload`.

Evidence: bridge suite 105 passed; `make -C appliance check` exit 0 (21 shell files linted, 54
stub runs); `bash -n` and `shellcheck -S warning` clean on `install-ha-box.sh`. Not verified:
no compose run (no Docker here), no real HA box.

**2026-12-15 — Dropped the wake-word flag that does nothing.** Both the compose command and
the satellite installer passed `--preload-model kira` to
`rhasspy/wyoming-openwakeword:2.1.0`. In v2.1.0 the option is marked deprecated and never
read (checked in `wyoming_openwakeword/__main__.py`); custom `.tflite` models in
`--custom-model-dir` are discovered at start-up instead. The flag is gone from both places,
and the compose file says why so it is not added back.

Evidence: `make -C appliance check` green (21 shell files linted, 54 stub runs). Not
verified: no wake-word container was run.

**2026-12-15 — The system card can show the RTX 3060 now.** `gpu_metrics()` only read AMD's
sysfs (`/sys/class/drm/card*/device/gpu_busy_percent`), so on the specified NVIDIA box the
panel's gpu and vram rows were always n/a or — (temp is the host CPU sensor and
was unaffected). It now asks `nvidia-smi --query-gpu=...` when the binary is present
and keeps the AMD sysfs path as fallback; `bridge` in
`compose/ai-box/docker-compose.yml` gets the same NVIDIA reservation as Ollama, with
`NVIDIA_DRIVER_CAPABILITIES=utility,compute` so nvidia-smi is mounted into the container.

Evidence: suite **105 passed** (new `_parse_nvidia_smi` case: real line parses, empty and
`N/A` lines give None); compose re-parsed with PyYAML, bridge now carries the deploy block
and the capabilities env; the call runs in `asyncio.to_thread` so nvidia-smi cannot stall the
status fetch. Not verified: no NVIDIA GPU or container tool here, so nvidia-smi inside the
bridge container has not been seen working; if the bind-mount does not provide it, the panel
keeps showing n/a exactly as before.

**2026-12-15 — `kira models` warms the brain with host curl too.** The appliance's own model
command still ran `docker compose exec -T ollama curl ...`, which fails on the Ollama image
(no curl there), behind `|| warn`. It now reads `OLLAMA_PORT` and calls
`http://127.0.0.1:<port>/api/generate` from the host, the same as `install-ai-box.sh`.

Evidence: `make -C appliance check` green — 54 stub runs (one new: `fail-warmup` gives the
"warm-up request failed" warning and still exits 0); the curl stub now models
`http://127.0.0.1:11434/api/generate`, and the docker stub no longer accepts `exec ... curl`,
so a revert would be refused by the stub. `systemd-analyze` is absent here, so the gate ran
without `STRICT=1`. Not verified: no real Ollama or Docker.

**2026-12-15 — Her voice is set up and tested through a real Wyoming server.**
The default voice is `en_US-lessac-medium` (`PIPER_VOICE` in `.env`; compose passes
`--voice` to `rhasspy/wyoming-piper:2.5.4`). That image's entrypoint adds
`--data-dir /data` and `--uri tcp://0.0.0.0:10200` (checked in the v2.5.4
`docker_run.sh`), and the server downloads the voice on first start.

What ran: `wyoming-piper` 2.5.4 installed from the v2.5.4 source into a venv, started as
`python -m wyoming_piper --uri tcp://127.0.0.1:10200 --data-dir <empty> --voice
en_US-lessac-medium`. It downloaded `en_US-lessac-medium.onnx` (63 201 294 bytes, md5
`2fc642b5…` matching the voices.json catalog entry) and its `.onnx.json` (4 885 bytes)
in about 3 s, logged Ready, answered Describe with **181** advertised voices including
`en_US-lessac-medium`, and synthesised over Wyoming: "This is KIRA, the voice of your
house. The kitchen lights are off." (3.56 s) and a camera alert line (6.25 s) — both
22 050 Hz, mono, 16-bit PCM. In the same process the server downloaded and synthesised
`en_GB-alba-medium` (4.71 s) and `en_GB-jenny_dioco-medium` (3.49 s) on demand. The
bridge's own `wyoming_describe` returned True for `127.0.0.1:10200` and False for a
closed port. Direct `piper` CLI runs took 0.95–1.34 s per line on this dev CPU. The
`en_US-amy-low` config confirms low voices are 16 000 Hz while medium/high are 22 050 Hz
— the rate the satellite installer plays — so the docs now say to pick medium or high.

Samples (in gitignored `data/voice-samples/`): `kira-us-lessac-hello.wav`,
`kira-us-lessac-alert.wav`, `kira-gb-alba-hello.wav`, `kira-gb-jenny-hello.wav`.
`docs/home-assistant.md` gained a "Her voice" note (how to change it, samples page,
why not `-low`), and `.env.example` comments on `PIPER_VOICE`.

Not verified: no Docker on this machine, no speaker, no microphone, no Home Assistant
pipeline — nobody has heard the voice through a satellite.

**2026-12-15 — `KIRA_MEDIA_PLAYERS` now has the shape the bridge parses.** The example
in `.env.example` was a comma list, but `config.py` reads it with `_json_map`, so the
documented value was silently ignored and the fallback players were used.
`.env.example` now shows the JSON object keyed by room slug (single-quoted, like
`KIRA_ALERT_MAP`), `docs/home-assistant.md` says the same, and the media skill lists
the defaults that actually exist (`media_player.living_room_tv`,
`media_player.kitchen_speaker`). Also corrected in README: the test count (104) and
the skill count (ten); the duplicated `make -C appliance check` line is gone from the
Commands block. Evidence: the quoted value read back through `scripts/env.sh` and
`json.loads` gives a two-key dict with the expected room slugs. Not verified: no real
Home Assistant media player here.

**2026-12-15 — Home Assistant packages: muting works, the quick timer exists, the camera description is not overwritten, and KIRA_HOST is rendered in.**
Four defects in `config/homeassistant/` as shipped:

- `script.kira_announce_go` ignored the per-room `input_boolean.kira_dnd_<room>`
  booleans that the panel's Mute button flips (README and docs said it respected
  them). Both the `all` repeat and the single-target branch now skip a muted room:
  `assist_satellite.kira_<room>` maps to that room's boolean; a room with no
  boolean is not muted.
- `KiraTimerQuick` called `timer.start` on `timer.kitchen`, a timer that did not
  exist; HA refused the action while KIRA confirmed a timer. `timer.kitchen` is now
  a helper in `kira_core.yaml`.
- The intruder automation published `{"description": "person detected"}` to
  `kira/events/last` after the bridge had already published the real description
  (retained) to the same topic, replacing it. That publish is gone; the bridge is
  the only writer.
- `install-ha-box.sh` copied the packages verbatim, whose rest_command, snapshot
  and CORS URLs say `192.168.1.20`; a box with another `KIRA_HOST` broke. The script
  now renders `KIRA_HOST` into the staged YAML copies (source files untouched) and
  says so.

Evidence: all 6 HA YAML files parse (PyYAML with `!secret`/`!include`/
`!include_dir_named` stubs); all 56 Jinja templates parse; the DND templates were
rendered for kitchen (muted → False, skipped), hall (not muted → True) and garage
(no boolean → True); the intruder automation now has one action (rest_command).
`install-ha-box.sh` with stub curl: `KIRA_HOST=10.20.30.40` replaced 6 occurrences
across kira_core (3), kira_intruder (2), configuration (1), with none of
`192.168.1.20` left in staging and the source still at 3; the default host printed
no render message and exited 0; bash -n and shellcheck (warnings) clean. Not
verified: no Home Assistant instance here to run the scripts in.

**2026-12-15 — Bridge review fixes: camera snapshots, service names, idle Ollama, foreign keys.**
A fresh-eyes read of the bridge found four defects, all fixed here.

1. **Camera pictures never reached the vision model on the shipped path.** The HA
automation sends `snapshot_url: http://192.168.1.20:5000/api/events/<id>/snapshot.jpg`
(`KIRA_HOST`), while `_allowed_snapshot` allowed only the hosts of `FRIGATE_URL`
(`frigate`) and `HA_URL`. The URL was refused, no picture was fetched, and every alert
said "I couldn't get a clear look". `Settings.kira_host` (`KIRA_HOST`) is now an
allowed host, and `_fetch_snapshot` tries the supplied URL when allowed, then
Frigate's own `/api/events/<event_id>/snapshot.jpg` (event id URL-quoted) as a
fallback. A foreign host is still refused and never contacted.
2. **Status service lights were shifted.** `status.py` read the Wyoming results by
position (0 whisper, 1 piper, 2 openwakeword) but `settings.wyoming` is ordered
openWakeWord, Whisper, Piper. Results are now matched by service name, case-insensitively.
3. **An idle Ollama showed down.** `services.ollama` was true only when `/api/ps`
listed a loaded model. `Ollama.up()` now asks `/api/version`, so a healthy server
with nothing loaded reads online; the loaded-model list stays separate.
4. **Foreign keys were off at runtime.** `PRAGMA foreign_keys = ON` ran only on the
one connection that created the tables. Every connection sets it now, so the
schema's `ON DELETE CASCADE` / `SET NULL` actually apply.

Evidence: bridge suite **104 passed** (4 new cases: allowed hosts and foreign-host
refusal, event-id fallback fetch, Wyoming-by-name and idle-Ollama status, per-connection
`foreign_keys`). `wyoming_describe` was also run against a real `wyoming-piper 2.5.4`
on `127.0.0.1:10200` (`True`) with a closed port as control (`False`). Not verified:
no real Home Assistant, Frigate or Ollama here.

**2026-12-15 — The installer warms the brain with host curl, not a curl the Ollama image does not have.**
`install-ai-box.sh` ended with `docker compose exec -T ollama curl ... /api/generate` behind
`|| true`. Ollama's image adds only ca-certificates, libvulkan1 and libopenblas0 to
ubuntu:24.04 (checked in the v0.40.18 Dockerfile), so curl is absent and the warm-up silently
did nothing. The request now runs from the host, where curl is already a prerequisite.

Evidence: the whole installer run with stub docker/curl/envsubst and a temp media root:
exit 0; the call log shows the generate request as host `curl -fsS
http://127.0.0.1:11434/api/generate -H Content-Type: application/json -d
{"model":"hermes3:8b-64k","keep_alive":"24h"}`, and no `docker ... exec ... curl` call.
`bash -n` clean. Not verified: no real Ollama or Docker here.

**2026-12-15 — Removed the invalid `wyoming:` block from the Home Assistant config.**
`config/homeassistant/configuration.yaml` listed the three AI-box Wyoming services
under a `wyoming:` key. Home Assistant's Wyoming integration has
`CONFIG_SCHEMA = cv.empty_config_schema("wyoming")` (checked in core 2026.11.3), so a
list there fails the configuration check; the services are config entries added in
the UI, which docs/home-assistant.md and install-ha-box.sh already told the user to
do. The block is gone and a comment says why. Not verified: no Home Assistant here
to run the check against.

**2026-12-15 — Health check: each service proves who it is, and Hermes is on a published port.**
`scripts/healthcheck.sh` sent `KIRA_TOKEN` as the bearer token to every auth-checked
endpoint. Home Assistant's `/api/` needs `HASS_TOKEN` and Hermes' `/v1/capabilities` needs
`API_SERVER_KEY` (written from `KIRA_HERMES_KEY`), so on a correct box both checks would
have returned 401 and the health check would have called HA and Hermes DOWN. Each check
now gets its own token from `.env`. Hermes' API port 8642 was also not published in
`compose/ai-box/docker-compose.yml`, although the health check asks `127.0.0.1:8642` and
README says the HA box reaches it; the port is now mapped as
`${HERMES_PORT:-8642}:8642` and documented in `.env.example`. The health check reads
`HERMES_PORT` for its default URL instead of hard-coding 8642.

Evidence: a stub `curl` that returns 200 only when the request carries the matching
token, three listening ports and a stub wake model. Healthy box: all 9 rows OK, exit 0,
with hermes seeing `Authorization: Bearer hermes-secret` and HA seeing
`Authorization: Bearer ha-secret`. Changing `KIRA_HERMES_KEY` to a wrong value:
`hermes DOWN http 401`, everything else OK, exit 1. shellcheck and shfmt clean; compose
re-parsed with PyYAML. Not verified: no real Home Assistant or Hermes, and compose was
not run (no container tool here).

**2026-12-14 — The panel shows its room, so a mistyped `?room=` is visible first.**
The top strip has a small `room <name>` label next to the clock (11 px, same font as the
other strip labels). It reads the same `config.room` that Look at screen sends, so a typo
appears before the answer fails to speak, not after. With no room set it reads `room —`.
Long names stop at 14 rem with an ellipsis, and the tooltip gives the full value and how
to change it.

Evidence: I opened the panel in a browser at `?room=kitchen` and read the element: text
`room kitchen`, tooltip `Look at screen speaks in kitchen. Change it with
?room=<name>.`, 103 px wide at 11 px; without the parameter it reads `room —` with the
no-room tooltip. `npm run build` clean (tsc + vite, 534.96 kB). Not verified: no real
Home Assistant, so no announce was heard in a room.

**2026-12-13 — Trimmed the panel-room stage, and how a second room gets a panel.**
A second read of the 2026-12-12 change removed what it did not need: the `room` echo in
the `/api/vision/screen` answer and in the `screen_look` bus event (nothing read it), the
friendly-name step and the `kira_`-prefix step in the satellite lookup (the naming contract
fallback returns the same entity id), the mock's room plumbing, a status sentence that
printed the slug (`said it in the living_room`), one test that the area test already
covered, and a `.env.example` comment that said a second room needs a second `kira-core`
service. The lookup is now: entity id as given, area, entity id equal to the room,
`assist_satellite.kira_<room>`, default satellite.

A second room needs no new service, image or port: the one `kira-core` panel serves every
screen, so each tablet opens `http://<ai-box>:<DASHBOARD_PORT>/?room=bedroom`. The room is
read from the address, so nothing is rebuilt. Cost is one cheap tablet or an old phone per
room, and the tablet needs no speaker: the answer plays on that room's satellite.

Evidence: bridge suite **100 passed** after the trim; panel `npm run build` clean. Not
verified: no real Home Assistant, so no announce was heard in a room; the panel was not
opened in a browser.

**2026-12-12 — Look at screen speaks in the panel's room.** The answer was always
spoken on `KIRA_DEFAULT_SATELLITE` (the hall by default), even on a kitchen panel. The
panel now has a room: `KIRA_PANEL_ROOM` in `.env` writes `room` into `config.json`, and
`?room=kitchen` on the panel address overrides it for a tablet. The panel sends that room
with `POST /api/vision/screen`, and the bridge picks the speaker: an entity id as given, else
the satellite whose Home Assistant area, entity id or friendly name is that room, else
`assist_satellite.kira_<room>` (the installer's naming contract), else the default
satellite. With no room set, nothing changes. If the room has no speaker, HA refuses the
announce, the description is still returned, and the panel says no satellite answered.

Evidence: bridge suite **101 passed** (4 new cases in `bridge/tests/test_vision.py`: room by
name, room by area with an entity HA named itself, naming contract when HA states fail, dead
room speaker keeping the description); panel `npm run build` clean. Not verified: no real
Home Assistant or satellite, so the announce to a real room speaker was not heard, and the
panel was not opened in a browser for this change.

**2026-12-11 — Open Ultron comparison.** `docs/compare-open-ultron.md` sets KIRA beside
Open Ultron, a Windows desktop voice assistant built on Stanford's OpenJarvis and
promoted by an Instagram reel: features, privacy, hardware, and eight of the reel's
claims checked against the project README. Ultron was not installed and its source was
not read, so its column is its own documentation. The comparison found no defect in
KIRA and changed no code. It records one decision (below) and three options that are
not in the ranked plan: redaction before the model, an approval gate for actions that
are hard to undo, and on-demand vision ("KIRA, what is this?").

## Next (in order)

1. **Build the image** on a machine with rootful podman and ~15 GB free (not this dev
   container): `make -C appliance image`, then `qcow2`. Expected first failures: the ublue
   akmods tag/kernel match, or Docker's Fedora repo.
2. **Boot it**: `make -C appliance run`, then `kira-acceptance` inside the VM (and `--ask`
   after `systemctl start kira-models`).
3. **Upgrade path**: `bootc upgrade` → reboot → state intact → `bootc rollback`.
4. **Hardware pass**: HA, Frigate, Jellyfin, RTX 3060, 4 TB disk, satellites.
5. **Build the bridge image once** (`podman build -t localhost/kira-bridge bridge/`) so the
   base digest and the 205 apt pins are exercised by a real build, not only by resolution.
   See "Broken".
6. **Run a refresh end to end on the box**: after the first `bootc upgrade`, `kira update`,
   confirm the bridge and panel image IDs move and `kira-acceptance` passes. So far it has only
   run against a stub `docker`. The first routine apt bump is due 2026-12-27 either way.
7. **Build and sideload the iPhone app**: run the `iOS unsigned build` workflow on GitHub, sign
   the IPA in Sideloadly, then start the tunnel and test `/api/phone/voice` against the real
   whisper/piper containers. See `docs/phone.md`.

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
- **The bridge image is pinned end to end but has never been built.** Base digest, apt
  packages and Python wheels are all fixed, yet no container tool exists in this dev
  container, so not one line of `bridge/Dockerfile` has been executed. The apt pins were
  proven by an `apt-get` simulation against the same snapshot and the same dpkg status
  (stage 11), not by a build. Two smaller gaps follow from that: the simulation used apt
  2.8.4 (this container's) while the image ships apt 3.0.4, so the resolver is one minor
  version off; and the build now depends on snapshot.debian.org staying reachable — if the
  archive goes away the build fails rather than silently floating, which is the intended
  trade.
- **"Look at screen" has never seen a real model or a real browser.** The route is
  covered by 8 tests with the vision call stubbed, and the panel type-checks and builds,
  but no screenshot was captured and no description was spoken. The first run against
  `qwen2.5vl:7b` may need its prompt or `num_predict` adjusted.
- **The container comparison has also only run against a stub.** Stage 17's check is exercised
  with a stub `docker` that models image IDs; it is not known from here whether compose ever
  really leaves an old container in place on this appliance, and the non-`running` warning path
  was only simulated in a stub.
- **The read-back assumes compose v2 honours the top-level `name: kira-ai`.** That pin is what
  makes the image `kira-ai-bridge`; a v1 `docker-compose` would ignore it, derive `ai-box-bridge`
  from the directory, and `kira update` would stop with “stamped 'nothing'”. The appliance
  installs docker-ce, whose compose is v2, so this is a guard rather than a live risk.
- **No real build has ever written the label that the checks read.** Nothing here proves
  `docker compose build` applies `build.labels` or that `docker image inspect` returns it —
  there is no container tool in this dev container, and every run above honours a stub that
  answers `docker inspect` / `docker image inspect` from files. What changed in stage 16 is the
  consequence of being wrong: `kira update` now reads the label back and refuses to restart the
  stack on a missing or mismatched one, so the first real update on the box either confirms the
  hand-off or says so loudly instead of leaving a silently unstamped image running.
- **`kira update` has only been exercised against a stub `docker`.** The control flow is
  tested (build → restart, unchanged IDs reported, a failed build leaves the containers
  alone), but the real thing on a box is not: that `docker compose build` rebuilds both images
  from the release's sources, and that compose then recreates both containers. Until a box
  runs it, an upgrade followed by nothing keeps the previous bridge running — which is at
  least the safe direction, and is why the command reports the IDs it saw.
- **The phone app compiles on GitHub but has never been run or sideloaded.** The 2026-12-25
  redesign (new `Theme.swift`, `OrbView.swift`, `SidebarView.swift`, `TalkView.swift`, rewritten
  `ChatView.swift`, `AppModel.swift`, `ConnectView.swift`, `SettingsView.swift`, app icon catalog)
  was compiled by GitHub Actions run 51703065878 (attempt 2, commit `a84d537`, Xcode 16.4 /
  iPhoneOS 18.5 SDK) and uploaded as `Kira-unsigned-ipa`; the IPA was opened and holds the
  `Kira` binary, `Assets.car` and `AppIcon60x60@2x.png`. The orb low-power guard (commit
  `6799d3e`) compiled in run 51705806728 (attempt 1, artifact `Kira-unsigned-ipa`, 854,444
  bytes), but Low Power Mode itself was never switched on for the app: the 20 fps schedule,
  the half-particle path, the pause in the background and the redrawn glow were not observed,
  and no frame time was measured. No one has
  seen the app on a screen: there is no simulator, iPhone or screenshot here, so layout,
  spacing, sidebar, Chat/Talk switch and orb motion are visually unverified, and nothing has
  been sideloaded. The phone endpoints were tested against local fake Wyoming servers; the
  real `wyoming-whisper:3.9.1` and `wyoming-piper:2.5.4` containers
  were not reachable, and the ffmpeg fallback ran with this container's ffmpeg rather than the
  bridge image's. The Cloudflare tunnel was not started (no Docker, no Cloudflare account or
  domain here), so `cloudflare/cloudflared:2026.12.2` is a registry tag only, like the other
  unpulled images.
- `docker compose config` has not been run (no Docker here). All three compose files were
  parsed as YAML instead, and their image lists printed.
- Ollama models are pinned by tag only, not digest — see "Open questions".
- No hardware has been touched: HA, Frigate, Jellyfin, GPU, 4 TB disk.

## Security refresh policy — the pinned bridge layer

Pinning the apt layer to a snapshot means nothing in the bridge image changes until the pins
are bumped. That is the price of a build that cannot drift; this section is the other half of
the trade — when a bump happens, how it is done, and what the box runs in between.

### What is frozen, and what still moves

| Layer | Held by | How it moves |
| --- | --- | --- |
| Bridge apt packages (ffmpeg + 204) | `bridge/apt-pins.txt` at snapshot `20261123T000000Z` | a rebuild from new pins |
| Bridge base (Debian 13.8, Python 3.12.16) | `python:3.12-slim@sha256:191083cd…1b4b` | bumping to a new digest |
| Bridge Python packages | `requirements.lock` (25) + `requirements-dev.lock` (31, 6 of them test-only), hashed | `pip-compile`, then commit |
| Fedora host, docker-ce, NVIDIA | `fedora-bootc:44` and the vendor repos | any appliance rebuild — no NEVRA pins |
| Service images (ollama, frigate, …) | exact tags | an explicit `docker compose pull`, then a restart |

So the box is not unpatched everywhere: the Fedora layer picks up fixes on every rebuild. It
is the bridge's own apt layer — 205 packages — that waits for a pin bump. In that layer the
only packages that parse untrusted input are `ffmpeg` and the libav libraries, through
`ffprobe` on files dropped into the import folder; nothing there listens on a port.

### When the pins get bumped

| Trigger | Target |
| --- | --- |
| Routine | every **30 days**. First one due **2026-12-27** |
| Security | a DSA covering a pinned package (or a fix for a CVE in one): within **7 days** |
| Critical | a pinned package with a known-exploited or remotely reachable issue: **24–48 hours**, no waiting for the cycle |
| Base image | `python:3.12-slim` moving to a new 3.12 patch: the digest **and** the snapshot move together — the pins have to exist in the archive the new image was built from |

The clock is this project's, not Debian's. A 30-day cycle bounds the window at about five
weeks worst case, and it is written down so it can be held to. Nothing enforces it
automatically — see "What the box runs until then".

### How a bump is done

1. **Pick the snapshot.** The newest `YYYYMMDDThhmmssZ` whose `dists/trixie-security/Release`
   answers 200 and carries the fixed version —
   `https://snapshot.debian.org/archive/debian-security/<ts>/dists/trixie-security/Release`.
2. **Re-resolve; do not hand-edit.** Same recipe as stage 11: a throwaway apt directory seeded
   with the current base image's `/var/lib/dpkg/status`, then
   `apt-get -s install --no-install-recommends ffmpeg`; write `bridge/apt-pins.txt` from the
   `Inst` lines.
3. **Keep the diff.** `git diff bridge/apt-pins.txt` is the security record: which packages
   moved, from which version, to which.
4. **Check it before believing it.** Every pin present in the snapshot's index at that exact
   version; `apt-get -s` exits 0 with `0 upgraded`; a sample of debs hash-matches the index.
5. **Test.** `pytest -q` from the dev tree against `requirements-dev.lock` (89 tests), then a
   real `podman build -t localhost/kira-bridge bridge/` on a machine that has podman.
6. **Commit together**: `apt-pins.txt`, the `DEBIAN_SNAPSHOT` arg (and `FROM`, if the base
   moved), the pin table, and a new row in the log below — one commit, so the change and its
   reason are one object.
7. **Deliver and upgrade**: build the appliance image, get it to the box (a registry, or
   `podman save`/`load` into the box's own storage — the MVP has no registry, see the decision
   record), then `bootc switch`/`bootc upgrade`, reboot, `kira-acceptance`. The transport
   syntax is bootc's own; it has not been exercised here.
8. **Rebuild the containers from the new sources.** This is the step that is easy to miss:
   `kira.service` starts the images that already exist — deliberately, see the unit's comment —
   and `/var/lib/docker` survives the upgrade, so without this the box keeps the bridge built
   from the *previous* sources. One command: `kira update`. It rebuilds both source-built
   images (bridge and kira-core), prints the image IDs before and after so the change is
   visible, reads the source stamp back off each image, and only then restarts the stack. A
   failed build, or a stamp that did not land in the image, leaves the running containers alone.
   After the restart it confirms each container is running the image that was just built, and
   refuses to call the update done if one is still on the previous image.
9. **Confirm on the box**: `kira update` reported the IDs moved (or said they did not, meaning
   the release did not change those sources), `docker compose … exec bridge ffmpeg -version`
   shows the new pin, and `kira-acceptance` reports `PASS bridge image was built from the sources
   this release ships` — the same check prints WARN, without failing, if the image is still the
   old one.

### What the box runs until then

The last image that was built, tested and switched to — the top row of the log below. Nothing
on the box updates itself: no `dnf-automatic`, no `rpm-ostreed-automatic`, no
`unattended-upgrades`, no registry, and `kira.service` starts only what is already in
`/var/lib/docker`. `docs/appliance-decision.md` chose that deliberately and named the registry
as the missing piece. The consequence, stated plainly: **a box nobody refreshes keeps running
the release it was switched to, indefinitely.** The exposure window is the 30 days of this
policy plus however long a rebuild is put off, and putting it off is a decision someone makes
on purpose, not an update that quietly fails. One command carries a release's bridge into the
containers: `kira update` (step 8 above). Without it a successful `bootc upgrade` still leaves
the previous bridge running.

To see where a box actually stands, without trusting this file:

```
bootc status                                             # which image is running
cat /usr/share/kira/bridge/apt-pins.txt                  # the pins shipped in that image
docker compose -f /usr/share/kira/compose/ai-box/docker-compose.yml exec bridge ffmpeg -version
```

### Refresh log

| Date | Snapshot | ffmpeg | Pins | Why | Image built |
| --- | --- | --- | --- | --- | --- |
| 2026-11-27 | `20261123T000000Z` | `7:7.1.5-0+deb13u1` | 205, initial | first pinning; no CVE behind it | no — no container tool here |

## What a failed `kira update` leaves behind

`kira update` changes two things in that order — the image tags in `/var/lib/docker`, then the
running containers — so a failure can stop between them. `kira.service` starts whatever the tags
point at, which is why the second column matters as much as the third.

| Stops at | Image tags | Running containers | What to do |
|---|---|---|---|
| `.env` missing, no docker, a stamp cannot be computed | unchanged | unchanged | fix the named problem, run it again |
| `compose build` fails | **partly moved** — compose builds service by service, so one tag can already point at a new image while the other does not | unchanged, still the old ones | read the build error and run it again; the old stack keeps serving meanwhile. Do not reboot before it succeeds: a restart would start the mix |
| a stamp is missing or wrong (`verify_stamp`) | **both moved** to the images just built | unchanged, still the old ones | this is the compose-ignores-`build.labels` case. Nothing is functionally broken — the images are the right ones, only unverifiable. Fix the label plumbing, run it again |
| `compose up` fails | both moved | **unknown** — compose recreates service by service and an abort can leave old, new and stopped containers at once | `kira-acceptance` shows what is actually up; `docker compose -f … up -d` retries the start |
| a container still runs the old image (`verify_running`) | both moved | live, but that container is on a **mix**: the others were already recreated | the command the update prints: `docker compose -f … up -d --force-recreate <service>` |
| a container is absent (`verify_running`) | both moved | that container is **missing**, so the stack is degraded — no bridge means no assistant | `docker compose -f … up -d` |
| success | both moved | both recreated, running the new images (or warned as not `running`) | — |

The order is the design: the update refuses to start a stack on an image whose stamp it cannot
verify, because a wrong stamp is worth refusing. What it cannot do is un-move a tag — so any
failure after the build leaves the *tags* on the new images and only the *containers* on the old
ones. That asymmetry is why the messages say what the next start will use instead of claiming
nothing changed.

## On-box checklist — the checks that have only run against stubs

Stages 15–18 exist because the machine that wrote them has no Docker. `kira verify` now runs
steps 1–3 on the appliance and prints PASS/FAIL per step (exit 1 on any FAIL), so start there;
the rest are actions rather than checks. It also proves the box *works* rather than merely being
assembled: the bridge answering `/healthz`, the media disk mounted with directories owned by
PUID:PGID, and `/etc/kira/.env` at mode 600 with the four secrets non-empty. All three commands
ask the same functions (`appliance/checks.sh`, installed as
`/usr/local/lib/kira/checks.sh`) and only disagree on severity — `kira verify` FAILs, the
acceptance report SKIPs or WARNs, `kira update` refuses — so none of them can disagree about what
the box is. Keep the output: the hashes, IDs and curl's own error are the evidence, not the exit
codes.

```bash
C="-f /usr/share/kira/compose/ai-box/docker-compose.yml"

# 0. steps 1–3 in one command, PASS/FAIL per step, exit 1 on any FAIL
kira verify
kira verify --json   # same findings as one document for whatever watches from outside
#    want "checked": 12 and "failed": 0 on a healthy box; progress lines go to stderr, so
#    stdout parses as JSON on its own.

# 0b. what the three new verdicts ask, by hand
curl -fsS http://127.0.0.1:8787/healthz                    # verify_endpoint
mountpoint -q /srv/media                                   # verify_media, line 1
stat -c '%u:%g' /srv/media/{frigate,music,drop,movies}     # verify_media, line 3
stat -c '%a' /etc/kira/.env                                # verify_secrets, line 1
grep -cE '^(KIRA_TOKEN|KIRA_HERMES_KEY|KIRA_RESEARCH_KEY|SEARXNG_SECRET)=.+' /etc/kira/.env
#    want 4. Presence only — never print the values into a log you will paste somewhere.

# 1. does compose apply build.labels at all? the one link nothing here could test
docker image inspect -f '{{index .Config.Labels "kira.sources"}}' kira-ai-bridge kira-ai-kira-core
#    want two 64-char hashes. "<no value>" or "none" means the label did not land.

# 2. are they this release's hashes?
sh /usr/share/kira/bridge/stamp.sh; sh /usr/share/kira/kira-core/stamp.sh
#    want the same two values — this pair is exactly what kira-acceptance compares.

# 3. do the containers run what the tags point at?  (what verify_running compares)
docker image inspect -f '{{.Id}}' kira-ai-bridge kira-ai-kira-core
docker inspect -f '{{.Name}} {{.Image}} {{.State.Status}}' kira-bridge kira-core
#    want each container's .Image equal to the matching tag's .Id, state "running".

# 4. a normal update, watching the per-service lines
kira update
#    want "bridge:    <old> -> <new>" and "kira-core: <old> -> <new>" (note which one moved),
#    "image stamped …" twice, then "runs the image just built …" twice.

# 5. the unstamped path, end to end and reversible: same sources, no label
KIRA_BRIDGE_SOURCES=none docker compose $C build bridge
docker compose $C up -d bridge
kira-acceptance     # want: WARN bridge: … carries no source stamp — run: kira update
kira update         # recomputes the real stamp, rebuilds, restarts
kira-acceptance     # want: PASS bridge image was built from the sources this release ships

# 6. not inducible safely: a container left on the old image. That needs a build that moves
#    the tag without recreating the container, so the first two checks stay the only
#    evidence for that branch until it happens by accident.
```

## Decisions

- **2026-12-24 — phone access is a scoped API behind an optional tunnel, never the house API.**
  Friends get `guest` phone tokens: the phone routes are the only place such a token is
  accepted, and a guest answer uses the gated web search and the research Hermes profile (no
  Home Assistant plugin, no house token) instead of the house router. That keeps the tunnel
  useful without handing guests lights, cameras, settings or the household transcript. Only
  the bridge is published (not the panel, HA or Frigate), the tunnel compose file is opt-in,
  and the owner keeps a separate revocable phone token rather than putting `KIRA_TOKEN` on a
  phone. Rejected: exposing the panel or bridge with one shared token, and a Tailscale subnet
  router, which would put friends on the house LAN.
- **2026-12-11 — take no dependency from Open Ultron; take three patterns.** Ultron's
  speed on a PC comes from free NVIDIA and OpenRouter tiers behind a local router, and
  its PC control from a Windows desktop app. Both break standing choices (no accounts or
  keys; `docs/appliance-decision.md` chose an appliance over a desktop app), so the
  comparison borrows ideas only — redaction before the model, an approval gate on side
  effects, on-demand vision — and nothing else. Record: `docs/compare-open-ultron.md`.
- **2026-12-04 — satellites are named `kira-<room>`; the entity id is the contract.**
  `--name` is what HA turns into `assist_satellite.<slug>`, and every shipped default
  (alert map, fallback satellite, routine and intruder packages) already assumed the
  `kira_` prefix. Changing the examples was cheaper and less error-prone than
  rewriting those defaults and the panel's mock data, and it keeps the announced
  entity name recognisable in HA. The installer warns rather than fails on a name
  without the prefix: a household that edits `KIRA_ALERT_MAP` and
  `KIRA_DEFAULT_SATELLITE` to match may name satellites however it likes, but it has
  to do so deliberately.
- **2026-11-27 — shfmt runs `-i 2 -ci`, never `-sr`, and its file list is a wildcard.** `-sr` (a
  space after redirect operators) reads better for `> "$file"` but rewrites `2>/dev/null` to
  `2> /dev/null`, and this tree writes redirects unspaced 62 times to 0. A formatter is only worth
  its churn while it agrees with the code around it, and on that count `-sr` disagrees with the
  dominant spelling, so it is not in the gate — the 4 spaced redirects gave way instead. The file
  lists are `$(wildcard …)` rather than a hand-kept list for the same reason the gate exists: a new
  script that nobody remembered to add would be the one file that never gets checked.
- **2026-11-27 — “is this box stamped” has one definition, one fact per function.**
  `kira-acceptance` compared the label itself, so did `kira verify`, and so did `kira update`;
  three copies of the same comparison eventually disagree, and the disagreement surfaces as a box
  one command calls current while another calls it stale. All three now call
  `appliance/checks.sh`, which holds no opinion on severity — verify renders a bad verdict as
  PASS/FAIL, acceptance as PASS/WARN, update as a refusal with its remedy. The functions are
  split per fact (`release_stamp`, `release_container`, `release_state`) rather than bundled:
  update needs the stamp before `compose up` and the container after, and a wide function would
  force it to ask three questions to get one answer. `release_stamp` takes the hash to compare
  against as a parameter, because update must compare with the hash it told compose to build
  while the other two compare with one computed from the tree. `make check` enforces the
  sharing: no script may define any `release_*` check, and all three must source it.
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
- **2026-11-27 — the bridge installs from hashed locks, one for runtime and one for tests.**
  `requirements.txt` stays the hand-edited input (ranges like `fastapi>=0.115,<1.0`, and
  `yt-dlp` moved into it from the Dockerfile's bare install); pip-tools compiles it to
  `requirements.lock` with every transitive package at `==` plus sha256 hashes, and the
  Dockerfile installs with `--require-hashes`. A separate `requirements-dev.lock` adds pytest
  and pytest-asyncio so a test run is reproducible without putting test tooling in the image.
  `asyncio_default_fixture_loop_scope = "function"` is set explicitly for the same reason: the
  pytest-asyncio default moved across the 1.x line, so leaving it unset would let a version
  bump change async-fixture behaviour while the code stayed identical.
- **2026-11-27 — the apt layer is pinned to a snapshot, not to a mirror.** `ffmpeg` was the
  last unpinned thing in the bridge image, and pinning it alone would not have been enough: on
  `deb.debian.org` its ~200 dependencies move independently. The timestamp `20261123T000000Z`
  is not invented — the base image's own `/etc/apt/sources.list.d/debian.sources` records it
  as the snapshot that image was built from, so the apt layer is held to the same archive the
  interpreter came from. `apt-pins.txt` carries every package as `pkg=version`, so the
exception is deliberate: if the archive loses a version, the build fails loudly instead of
substituting a different one.
- **2026-11-27 — the bridge base image is pinned by digest, the index and not the arch.**
  `python:3.12-slim` is rebuilt for every Python 3.12 patch and every Debian slim rebuild, so
  the same commit could install onto a different OS layer and the digest is the only thing
  that stops it. Pinning the index digest rather than the amd64 sub-manifest keeps the same
  Dockerfile correct on an arm64 builder (it resolves to that platform's image), while the
  amd64 sub-manifest is recorded for reference. A digest never moves on its own, so a bump is
  a deliberate edit to `bridge/Dockerfile` plus this table in one commit — the opposite of the
  tag behaviour the earlier stages relied on.
- **2026-11-27 — the apt pins refresh by rebuilding, on a 30-day clock plus DSA triggers, never
  by patching the running box.** A snapshot pin trades automatic patching for a build that
  cannot drift, so the trade is written down instead of left implicit: a routine bump every 30
  days (first due 2026-12-27), 7 days for a DSA touching a pinned package, 24–48 hours for a
  known-exploited one, and the base digest moves with the snapshot in the same commit. Patching
  in place was rejected because it would make the running box diverge from the image that can
  be rebuilt — the exact thing the lock files, the digest and the pins exist to prevent. The
  cost is honest: the box keeps what it was switched to until someone does this, which is why
  the procedure and the log live in this file and not in someone's memory.
- **2026-11-27 — a refresh is a command, `kira update`, not `--build` in the unit.** The gap
  was that `kira.service` starts whatever is already in `/var/lib/docker`, so a `bootc upgrade`
  on its own left the previous bridge running. Building in the unit would have closed it
  silently, but the bridge build fetches 205 apt packages from a snapshot plus the wheels: at
  boot that needs the network and minutes of the box's time, and compose abandons the entire
  start when a build fails — which would trade a stale bridge for no assistant at all.
  `kira update` rebuilds both source-built images (bridge, kira-core), prints the image IDs
  before and after so the change is visible rather than assumed, restarts the stack, and
  refuses to touch the containers if the build fails. The cost is one manual step, and the
  refresh procedure already had one.
- **2026-11-27 — `kira update` checks the containers, not just the exit status.**
  `docker compose up -d` returns 0 once it has done what it decided was necessary; a container
  it judges up to date, or one it failed to recreate, keeps running the previous image while the
  tag has already moved to the new one, and the update would still print “stack restarted”. So
  each container's image ID is compared with the image now carrying the tag, and a mismatch
  stops the update with the `--force-recreate` line that fixes it. A container holding the right
  image but not in state `running` is a warning, not a failure: `kira update` replaces images,
  it is not a health check — that is what the acceptance script and the healthcheck are for.
- **2026-11-27 — `kira update` verifies the stamp it just wrote before restarting.** Compose
  applying `build.labels` to image metadata is the one step neither this repo's tests nor
  acceptance can exercise without a container tool, and its failure mode is quiet: a perfectly
  good build whose images simply carry no stamp. So the label is read back off each image after
  the build, compared with the value this run computed, and any miss — absent, `none`, or a
  different hash — stops the update before `compose up`, leaving the previous containers
  running. The read-back targets `<project>-<service>`: the compose file pins `name: kira-ai`, so
  the names are deterministic without also changing how `compose up` resolves an image. An
  `image:` key was tried first and reverted (review note below) — it would have retagged both
  images, and it hands `compose up` to `pull_policy` on a box built around local-only images.
- **2026-11-27 — staleness is measured by hashing sources, and reported as a warning.** A
  forgotten `kira update` is otherwise invisible: the container keeps answering on old code.
  Timestamps cannot detect it — file mtimes inside a bootc image are build metadata, not source
  dates — so `bridge/stamp.sh` hashes the Dockerfile (and with it the base reference),
  `apt-pins.txt`, `requirements.lock` and `kira_bridge/` — every input of the build —
  `kira update` records the result on the image as a label, and acceptance compares it with the
  release tree. A mismatch, or an image with no stamp at all, prints WARN and leaves the exit
  status alone: a stale bridge still answers, and an acceptance script that fails on a
  hand-fixable condition is one people learn to skim. It cannot be computed inside the image —
  the Dockerfile is not in there, the base digest is one line of it, and the panel's runtime stage
  holds only `dist/` — so the hash is taken by `kira update` over the tree it is about to build
  and compose carries it into the image as the `kira.sources` label: one hash function, and the
  Dockerfile is just another input. (The first cut hashed only what the image contains, which
  left a release that moved only the base digest undetected; stage 15 closed that.) An image
  built outside `kira update` carries the default `none` and is reported as unstamped — the
  honest answer, since nothing recorded what went into it.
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

## Version pins — audited 2026-11-26, extended 2026-11-27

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
| Shell lint | `shellcheck 0.11.0`, `shfmt 3.14.1` (static GitHub release binaries) | `appliance/Makefile` — developer tools, not shipped in the image |
| Bridge runtime | `bridge/requirements.lock` — 25 packages at `==` with sha256 hashes | `bridge/`, installed by `bridge/Dockerfile` |
| Bridge tests | `bridge/requirements-dev.lock` — the same 25 plus pytest 9.2.0, pytest-asyncio 1.5.0, iniconfig, packaging, pluggy, pygments (6 more) | `bridge/` |
| Bridge base image | `python:3.12-slim@sha256:191083cd…1b4b` (index digest; amd64 sub-manifest `sha256:4a68d316…8217`), Python 3.12.16 | `bridge/Dockerfile` |
| Bridge OS packages | `snapshot.debian.org` `20261123T000000Z` (trixie 13.8, trixie-updates, trixie-security); `ffmpeg=7:7.1.5-0+deb13u1` plus 204 pinned dependencies | `bridge/apt-pins.txt`, rewritten sources in `bridge/Dockerfile` |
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
- **Python is pinned in the lock files.** `bridge/requirements.lock` and
  `requirements-dev.lock` are generated output: edit `requirements.txt`, then re-run
  `pip-compile --generate-hashes` (pip-tools 7.7.0, Python 3.12 — the base image's minor) and
  commit both the input and the locks together. A package whose hash does not match is
  refused at install time. The interpreter and OS layer underneath those packages are fixed
  by `bridge/Dockerfile`'s `FROM python:3.12-slim@sha256:…` (stage 10, resolved 2026-11-27);
  the `apt-get install ffmpeg` on top of it is still unpinned, see "Broken".
- **Digest pins are audited the same way as tags**: one registry manifest request that must
  return `HTTP 200` with the expected `docker-content-digest`, plus a request for a digest
  with one character changed, which must return `404`. A digest that resolves is the whole
  check — unlike a tag, it cannot be re-pointed afterwards.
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
make -C appliance check          # guards, the stub verdict suite, and lint of 23 files (appliance/ + scripts/ + the two root installers) with shellcheck 0.11.0 and shfmt 3.14.1; `STRICT=1` fails if missing
make -C appliance test           # just the stub verdict suite (appliance/test/run.sh)
make -C appliance mutants        # 13 sabotages, ~70 s
make -C appliance image          # build the image (rootful podman, several GB)
make -C appliance qcow2          # convert to output/qcow2/disk.qcow2
make -C appliance run            # boot it in QEMU (throwaway overlay)
kira-acceptance                  # inside the booted image
kira verify                      # inside the appliance: stamps, containers, healthz, media, secrets
kira verify --json               # the same findings as one JSON document
```
