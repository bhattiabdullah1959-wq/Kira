# KIRA — progress

Local, self-hosted voice assistant for the house, packaged as two things: a Docker
Compose stack for a normal Linux box (`compose/ai-box`), and a Fedora bootc
appliance image for a dedicated box (`appliance/`). Nothing talks to a cloud
service: no accounts, no API keys, no telemetry.

Last updated: 2026-11-26.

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
| Home Assistant | bridge conversation/service calls, announcements, camera→satellite alert map | bridge suite: 89 passed (earlier stage) |
| Panel | `kira-core` status/chat UI | `npm run build` passes; not run against a live bridge |
| Gaming mode | pause the brain, free the GPU, move the brain to another host | script logic exercised with stubs |
| `.env` parsing | one parser per tree, never sourced: `scripts/env.sh` (repo) and `appliance/env.sh` (image, at `/usr/local/lib/kira/env.sh`) | `make -C appliance check` green; consumers run against a `.env` with quoted values |
| Appliances | `appliance/Containerfile`, 3 systemd units, `config.toml`, qcow2 target, `kira-acceptance` | `make check` green; image **not built** |
| Guards | `make check` covers unit names, compose mount paths, `.dockerignore`, `.env.example` sourcing + JSON, single `.env` parser and its sourcing | 8 negative tests, each fails with the expected single reason |

## Next (in order)

1. **Fix the three P1 bugs** (below), one commit each, each with a run to show.
2. **Build the image**: `make -C appliance image`, then `qcow2`. Expected first failures:
   the ublue akmods tag/kernel match, or Docker's Fedora repo.
3. **Boot it**: `make -C appliance run`, then `kira-acceptance` inside the VM (and `--ask`
   after `systemctl start kira-models`).
4. **Upgrade path**: `bootc upgrade` → reboot → state intact → `bootc rollback`.
5. **Hardware pass**: HA, Frigate, Jellyfin, RTX 3060, 4 TB disk, satellites.

## Broken / not verified

- **`install-ha-box.sh` gates `secrets.yaml` on the wrong token.** It writes
  `kira_bridge_auth: "Bearer $KIRA_TOKEN"` under `if [ -n "$HASS_TOKEN" ]`, so a box with
  a bridge token but no HA token gets no secrets file, and one with an HA token but an
  empty `KIRA_TOKEN` writes `Bearer ` silently. → P1-1.
- **`install-ai-box.sh` renders `config/hermes/config.yaml` only when it is missing**, so
  changing `OLLAMA_BASE_URL`/`HA_HOST` and re-running leaves the old endpoint. → P1-2.
- **`install-ha-box.sh` puts the token into `sed` unescaped**; a token containing `|` or
  `&` corrupts `secrets.yaml`. → P1-3.
- `install-ai-box.sh` duplicates the media-root default (`KIRA_MEDIA_ROOT` is already
  resolved above it). Cosmetic. → P2-1.
- `scripts/healthcheck.sh` writes a fixed `/tmp/kira-hc-body`; concurrent runs collide. → P2-2.
- **The appliance image has never been built**, so nothing in `appliance/` has run in a
  real image: units, symlinked state layout, NVIDIA modules, `kira-acceptance`.
- `bootc status` parsing in `appliance/acceptance.sh` was written from memory of the
  format and has never seen real output.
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
- **2026-11-26 — no `--render` flag.** Rendering happens when the file is missing;
  `scripts/render-hermes-config.sh` is the re-render path.

## Version pins — open question

Current state: container tags are mostly floating. Audit:

```
ghcr.io/ublue-os/akmods:main-44               (fedora major only)
quay.io/fedora/fedora-bootc:44                (fedora major only)
ollama/ollama:latest
ghcr.io/blakeblackshear/frigate:stable
nousresearch/hermes-agent:stable
searxng/searxng:latest
zenika/alpine-chrome:latest
lscr.io/linuxserver/jellyfin:latest
rhasspy/wyoming-{faster-whisper,piper,openwakeword}:latest
ghcr.io/home-assistant/home-assistant:stable
eclipse-mosquitto:2
KIRA_BRAIN_MODEL=hermes3:8b-64k
KIRA_VISION_MODEL=qwen2.5vl:7b
```

This conflicts with the earlier decision "no version pins in the Containerfile: the image
tag is the pin" and with the appliance decision to follow upstream Fedora N-1. Digests
(`@sha256:…`) or exact tags are the alternative. **Waiting on a decision before changing
any of it** — see "Open questions".

## Open questions

1. **Pinning policy.** Pin every container to a digest (reproducible, but manual bumps and
   a bump is needed for security fixes), pin to exact tags where upstream provides them,
   or keep tracking `stable`/`latest` on purpose for a self-updating home box?
2. **Appliance Fedora version** follows the N-1 policy above, which cannot be a digest
   without losing the "kernel and module built together" property — confirm that is
   acceptable.

## Commands

```bash
make -C appliance check          # guards; no build, no root
make -C appliance image          # build the image (rootful podman, several GB)
make -C appliance qcow2          # convert to output/qcow2/disk.qcow2
make -C appliance run            # boot it in QEMU (throwaway overlay)
kira-acceptance                  # inside the booted image
```
