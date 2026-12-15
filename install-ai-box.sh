#!/usr/bin/env bash
# KIRA — one-command install for the AI box.
#
#   ./install-ai-box.sh              set up .env, configs, containers, models
#   ./install-ai-box.sh --check      only report what is missing
#   ./install-ai-box.sh --install-docker
#                                   install Docker + compose plugin system-wide
#                                   (asks for sudo; nothing is installed without
#                                   this flag)
#
# Nothing here talks to a cloud service, needs an account, or sends telemetry.
# Models and container images are the only things downloaded.

set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

CHECK_ONLY=0
INSTALL_DOCKER=0
for arg in "$@"; do
  case "$arg" in
    --check) CHECK_ONLY=1 ;;
    --install-docker) INSTALL_DOCKER=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[36m[kira]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[kira]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31m[kira]\033[0m %s\n' "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1; }

# ------------------------------------------------------------------ preflight
say "checking prerequisites"
MISSING=()
need docker            || MISSING+=("docker")
docker compose version >/dev/null 2>&1 || MISSING+=("docker compose plugin")
need curl              || MISSING+=("curl")
need openssl           || MISSING+=("openssl")
need envsubst          || MISSING+=("gettext-base (envsubst)")
need nvidia-smi        || MISSING+=("NVIDIA driver (nvidia-smi)")
need nvidia-ctk        || MISSING+=("nvidia-container-toolkit (nvidia-ctk)")

if [ "${#MISSING[@]}" -gt 0 ]; then
  warn "missing: ${MISSING[*]}"
  if [ "$INSTALL_DOCKER" -eq 0 ]; then
    cat <<'EOF'

Nothing will be installed system-wide without your say-so. Either install these
yourself, or re-run with --install-docker to let this script do it:

  sudo apt-get update
  sudo apt-get install -y docker.io docker-compose-v2 curl openssl gettext-base
  sudo usermod -aG docker "$USER"      # then log out and back in

This AI-box profile needs an NVIDIA GPU. Install the NVIDIA driver and the
NVIDIA Container Toolkit, then confirm both commands work:

  nvidia-smi
  nvidia-ctk --version

Register the Docker runtime once, then restart Docker:

  sudo nvidia-ctk runtime configure --runtime=docker
  sudo systemctl restart docker

See docs/ollama.md for the CUDA verification steps.

EOF
    exit 1
  fi

  say "installing system packages (you asked for this with --install-docker)"
  sudo apt-get update
  sudo apt-get install -y docker.io docker-compose-v2 curl openssl gettext-base
  sudo usermod -aG docker "$USER" || true
  sudo systemctl enable --now docker
  warn "log out and back in (or 'newgrp docker') so docker works without sudo, then install the NVIDIA driver + container toolkit and re-run this script."
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  die "docker is installed but not usable by $USER. Try: sudo usermod -aG docker \$USER && newgrp docker"
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
  say "prerequisites OK"
  [ -f .env ] && say ".env present" || warn ".env missing (copy .env.example)"
  if [ -f .env ]; then
    docker compose --env-file .env -f compose/ai-box/docker-compose.yml config >/dev/null
  else
    docker compose -f compose/ai-box/docker-compose.yml config >/dev/null
  fi && say "compose file valid" || die "compose file invalid"
  exit 0
fi

# ---------------------------------------------------------------------- .env
if [ ! -f .env ]; then
  say "creating .env from .env.example"
  cp .env.example .env
  chmod 600 .env
fi

# .env is read through the shared parser (see scripts/env.sh for why it is never
# sourced).
# shellcheck source=scripts/env.sh
. "$ROOT/scripts/env.sh"

rand() { openssl rand -hex 24; }

set_env() { # set_env KEY VALUE — replace or append, portable across sed flavours
  local key="$1" value="$2" tmp
  tmp="$(mktemp)"
  awk -v k="$key" -v v="$value" '
    BEGIN { done = 0 }
    $0 ~ "^"k"=" { print k"="v; done = 1; next }
    { print }
    END { if (!done) print k"="v }
  ' .env > "$tmp"
  mv "$tmp" .env
  chmod 600 .env
}

if [ -z "$(env_val KIRA_TOKEN)" ]; then
  set_env KIRA_TOKEN "$(rand)"
  say "generated KIRA_TOKEN"
fi
if [ -z "$(env_val KIRA_HERMES_KEY)" ]; then
  set_env KIRA_HERMES_KEY "$(rand)"
  say "generated KIRA_HERMES_KEY"
fi
# Compose refuses to start searxng without it (`SEARXNG_SECRET:?`).
if [ -z "$(env_val SEARXNG_SECRET)" ]; then
  set_env SEARXNG_SECRET "$(rand)"
  say "generated SEARXNG_SECRET"
fi

# HA token: never echo it, never store it anywhere but .env.
if [ -z "$(env_val HASS_TOKEN)" ]; then
  warn "HASS_TOKEN is empty."
  warn "In Home Assistant: Profile -> Security -> Long-lived access tokens -> Create."
  printf 'Paste the HA long-lived token (input hidden, blank to skip): '
  read -rs token || true
  printf '\n'
  if [ -n "${token:-}" ]; then
    set_env HASS_TOKEN "$token"
    say "HA token saved to .env"
  else
    warn "skipped — the bridge will start but cannot reach Home Assistant until you set it."
  fi
  unset token
fi

# Read once, after the token steps above may have appended to .env. `set -u` is
# on, so every value used below is defined here, with its quotes already gone.
HA_HOST="$(env_val HA_HOST)";                     HA_HOST="${HA_HOST:-192.168.1.10}"
OLLAMA_BASE_URL="$(env_val OLLAMA_BASE_URL)";     OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://ollama:11434/v1}"
KIRA_BRAIN_MODEL="$(env_val KIRA_BRAIN_MODEL)";   KIRA_BRAIN_MODEL="${KIRA_BRAIN_MODEL:-hermes3:8b-64k}"
KIRA_VISION_MODEL="$(env_val KIRA_VISION_MODEL)"; KIRA_VISION_MODEL="${KIRA_VISION_MODEL:-qwen2.5vl:7b}"
KIRA_MEDIA_ROOT="$(env_val KIRA_MEDIA_ROOT)";     KIRA_MEDIA_ROOT="${KIRA_MEDIA_ROOT:-/srv/media}"
HASS_TOKEN="$(env_val HASS_TOKEN)"                 # written into config/hermes/.env
KIRA_HERMES_KEY="$(env_val KIRA_HERMES_KEY)"       # ditto, as API_SERVER_KEY
KIRA_HOST="$(env_val KIRA_HOST)";                 KIRA_HOST="${KIRA_HOST:-localhost}"
OLLAMA_PORT="$(env_val OLLAMA_PORT)";             OLLAMA_PORT="${OLLAMA_PORT:-11434}"
BRIDGE_PORT="$(env_val BRIDGE_PORT)";             BRIDGE_PORT="${BRIDGE_PORT:-8787}"
DASHBOARD_PORT="$(env_val DASHBOARD_PORT)";       DASHBOARD_PORT="${DASHBOARD_PORT:-8088}"
FRIGATE_PORT="$(env_val FRIGATE_PORT)";           FRIGATE_PORT="${FRIGATE_PORT:-5000}"

if [ "$HA_HOST" = "192.168.1.10" ]; then
  warn "HA_HOST is still the example value; edit .env if your HA box is elsewhere."
fi

# ---------------------------------------------------------------- directories
say "creating data directories"
mkdir -p data/bridge config/wakeword

# KIRA_MEDIA_ROOT already carries its /srv/media default from the block above; do
# not default it a second time here, or the two answers can drift apart.
if [ ! -d "$KIRA_MEDIA_ROOT" ]; then
  die "KIRA_MEDIA_ROOT=$KIRA_MEDIA_ROOT does not exist. Mount the 4 TB disk there (or set KIRA_MEDIA_ROOT in .env) before installing."
fi
mkdir -p "$KIRA_MEDIA_ROOT/music" "$KIRA_MEDIA_ROOT/drop" "$KIRA_MEDIA_ROOT/frigate" "$KIRA_MEDIA_ROOT/movies" \
  || die "cannot create media folders under $KIRA_MEDIA_ROOT; mount the 4 TB disk there and make it writable by $USER."
say "media root: $KIRA_MEDIA_ROOT (frigate recordings, music, drop, movies)"
chmod 700 data || true

# --------------------------------------------------------- hermes config file
if [ ! -f config/hermes/config.yaml.tmpl ]; then
  die "config/hermes/config.yaml.tmpl is missing — is this the KIRA repo?"
fi
# Rendered on every run, not only when the file is absent: the brain endpoint and
# the HA address live in .env, and re-running the installer after editing them has
# to pick the new values up instead of keeping the endpoint baked in last time.
# config/hermes/config.yaml is generated — edit config/hermes/config.yaml.tmpl.
say "rendering config/hermes/config.yaml from OLLAMA_BASE_URL=${OLLAMA_BASE_URL}, HA_HOST=${HA_HOST}"
# The renderer is the single place that substitutes the template (gaming mode and
# this installer both call it). It takes each variable from the environment when
# set, so hand it the values read above — those already carry the .env defaults.
OLLAMA_BASE_URL="$OLLAMA_BASE_URL" \
KIRA_BRAIN_MODEL="$KIRA_BRAIN_MODEL" \
KIRA_VISION_MODEL="$KIRA_VISION_MODEL" \
HA_HOST="$HA_HOST" \
  ./scripts/render-hermes-config.sh || die "could not render config/hermes/config.yaml from the template"

# Hermes keeps its own .env inside /opt/data; the HA plugin reads HASS_TOKEN
# from there. Write it without printing the value.
say "writing config/hermes/.env"
{
  printf 'HASS_TOKEN=%s\n' "${HASS_TOKEN:-}"
  printf 'HASS_URL=http://%s:8123\n' "${HA_HOST:-192.168.1.10}"
  printf 'API_SERVER_ENABLED=true\n'
  printf 'API_SERVER_HOST=0.0.0.0\n'
  printf 'API_SERVER_PORT=8642\n'
  printf 'API_SERVER_KEY=%s\n' "${KIRA_HERMES_KEY:-}"
  printf 'API_SERVER_MODEL_NAME=kira\n'
  printf 'HERMES_API_TIMEOUT=1800\n'
  printf 'HERMES_STREAM_READ_TIMEOUT=1800\n'
} > config/hermes/.env
chmod 600 config/hermes/.env

# ------------------------------------------------------------------- compose
# The shell no longer exports .env, so point compose at the same file it already
# mounts as env_file: that is where ${PUID}, ${HA_HOST} and the rest come from.
COMPOSE=(docker compose --env-file .env -f compose/ai-box/docker-compose.yml)

say "validating compose file"
"${COMPOSE[@]}" config >/dev/null || die "compose config invalid"

say "pulling images (this is the slow part)"
"${COMPOSE[@]}" pull ollama hermes bridge frigate openwakeword whisper piper kira-core \
  || warn "some images could not be pulled; continuing with what is available"

say "starting Ollama first"
"${COMPOSE[@]}" up -d ollama

say "waiting for Ollama on :${OLLAMA_PORT}"
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${OLLAMA_PORT}/api/tags" >/dev/null 2>&1; then
    break
  fi
  sleep 2
  [ "$i" -eq 60 ] && die "Ollama did not come up. Check: docker logs kira-ollama"
done

# --------------------------------------------------------------------- models
say "pulling ${KIRA_BRAIN_MODEL%%:*} base model (several GB)"
"${COMPOSE[@]}" exec -T ollama ollama pull "${KIRA_BRAIN_MODEL%%:*}"

say "creating ${KIRA_BRAIN_MODEL} with num_ctx from config/ollama/Modelfile"
"${COMPOSE[@]}" exec -T ollama ollama create "${KIRA_BRAIN_MODEL}" -f /kira/Modelfile

say "pulling vision model ${KIRA_VISION_MODEL}"
"${COMPOSE[@]}" exec -T ollama ollama pull "${KIRA_VISION_MODEL}" \
  || warn "vision model pull failed; camera descriptions will be unavailable until it is pulled"

say "keeping the brain warm"
# curl runs on the host, not inside the Ollama container: the ollama image adds
# only ca-certificates, libvulkan1 and libopenblas0 to ubuntu:24.04, so
# `compose exec ollama curl` failed with "executable file not found" and the
# `|| true` hid it.
curl -fsS "http://127.0.0.1:${OLLAMA_PORT}/api/generate" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"${KIRA_BRAIN_MODEL}\",\"keep_alive\":\"24h\"}" >/dev/null || true

# ------------------------------------------------------------------ up & check
say "starting the rest"
"${COMPOSE[@]}" up -d

say "waiting for the KIRA bridge"
for i in $(seq 1 30); do
  curl -fsS "http://127.0.0.1:${BRIDGE_PORT}/healthz" >/dev/null 2>&1 && break
  sleep 2
  [ "$i" -eq 30 ] && warn "bridge not healthy yet — docker logs kira-bridge"
done

say "wake word model check"
if ls config/wakeword/*.tflite >/dev/null 2>&1; then
  say "found a custom wake word model in config/wakeword"
else
  warn "no .tflite in config/wakeword — train 'kira' first (docs/wake-word.md)."
  warn "openWakeWord is running with the model missing; satellites will not wake."
fi

cat <<EOF

KIRA is up on this box.

  dashboard   http://${KIRA_HOST}:${DASHBOARD_PORT}
  bridge      http://${KIRA_HOST}:${BRIDGE_PORT}/healthz
  frigate     http://${KIRA_HOST}:${FRIGATE_PORT}
  ollama      http://${KIRA_HOST}:${OLLAMA_PORT}

Still manual, and it has to be (see README "Manual steps"):
  1. Home Assistant: add the Wyoming services, build the Assist pipeline.
  2. Home Assistant: add the OpenAI-compatible conversation agent pointing here.
  3. Train the KIRA wake word and drop the .tflite into config/wakeword/.
  4. Flash the satellites (scripts/satellite/).
  5. Verify Ollama's context window: docker exec kira-ollama ollama ps.

Logs: docker compose --env-file .env -f compose/ai-box/docker-compose.yml logs -f
EOF
