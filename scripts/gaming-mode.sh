#!/usr/bin/env bash
# KIRA gaming mode.
#
#   ./scripts/gaming-mode.sh status
#   ./scripts/gaming-mode.sh on                 pause the brain, free the GPU
#   ./scripts/gaming-mode.sh on --keep-brain    pause only, leave Ollama running
#   ./scripts/gaming-mode.sh off                resume on this box
#   ./scripts/gaming-mode.sh remote http://192.168.1.30:11434/v1
#                                               move the brain to the laptop/eGPU
#
# "Paused" still answers every built-in Home Assistant intent: lights, scenes,
# timers and lists never touch the model, so the house keeps working while you
# play. Only new open-ended conversation is turned off.
#
# Stopping Ollama and Frigate releases the RTX 3060 (roughly 6 GB of VRAM) and
# their share of RAM, which is what "gaming mode" is actually for.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# The shell no longer exports .env, so compose needs the file named explicitly
# for ${...} interpolation (it is also what every service mounts as env_file).
COMPOSE=(docker compose -f compose/ai-box/docker-compose.yml)
[ -f .env ] && COMPOSE=(docker compose --env-file .env -f compose/ai-box/docker-compose.yml)

# .env is read through the shared parser (see scripts/env.sh for why it is never
# sourced).
# shellcheck source=env.sh
. "$ROOT/scripts/env.sh"

KIRA_TOKEN="$(env_val KIRA_TOKEN)"
BRIDGE_PORT="$(env_val BRIDGE_PORT)"
BRIDGE_PORT="${BRIDGE_PORT:-8787}"
OLLAMA_PORT="$(env_val OLLAMA_PORT)"
OLLAMA_PORT="${OLLAMA_PORT:-11434}"
OLLAMA_BASE_URL="$(env_val OLLAMA_BASE_URL)"
KIRA_BRAIN_MODEL="$(env_val KIRA_BRAIN_MODEL)"
KIRA_BRAIN_MODEL="${KIRA_BRAIN_MODEL:-hermes3:8b-64k}"

BRIDGE="http://127.0.0.1:${BRIDGE_PORT}"
say() { printf '\033[36m[kira]\033[0m %s\n' "$*"; }
die() {
  printf '\033[31m[kira]\033[0m %s\n' "$*" >&2
  exit 1
}

set_mode() { # set_mode local|remote|paused [endpoint]
  local mode="$1" endpoint="${2:-}"
  curl -fsS -X PUT "$BRIDGE/api/brain" \
    -H "Authorization: Bearer ${KIRA_TOKEN:?KIRA_TOKEN missing from .env}" \
    -H "Content-Type: application/json" \
    -d "{\"mode\":\"${mode}\",\"endpoint\":\"${endpoint}\"}" >/dev/null ||
    die "bridge did not accept mode ${mode} (is it running? ${BRIDGE}/healthz)"
  say "bridge brain mode -> ${mode}"
}

warm() {
  say "warming ${KIRA_BRAIN_MODEL}"
  curl -fsS "http://127.0.0.1:${OLLAMA_PORT}/api/generate" \
    -d "{\"model\":\"${KIRA_BRAIN_MODEL}\",\"keep_alive\":\"24h\"}" >/dev/null ||
    say "warm-up failed; the first answer will be slower"
}

ACTION="${1:-status}"
shift || true

case "$ACTION" in
  status)
    curl -fsS "$BRIDGE/api/brain" \
      -H "Authorization: Bearer ${KIRA_TOKEN}" | python3 -m json.tool 2>/dev/null ||
      die "bridge not reachable at $BRIDGE"
    ;;

  on)
    KEEP=0
    for arg in "$@"; do [ "$arg" = "--keep-brain" ] && KEEP=1; done
    set_mode paused
    "${COMPOSE[@]}" stop frigate >/dev/null 2>&1 && say "frigate stopped (cameras record nothing meanwhile)"
    if [ "$KEEP" -eq 0 ]; then
      "${COMPOSE[@]}" stop ollama >/dev/null 2>&1 && say "ollama stopped (GPU released)"
    else
      say "--keep-brain: ollama left running"
    fi
    say "gaming mode on. Lights, scenes, timers and lists still work."
    ;;

  off)
    "${COMPOSE[@]}" start ollama >/dev/null 2>&1 && say "ollama started"
    # Wait for the API before asking it to load a model.
    for _ in $(seq 1 30); do
      curl -fsS "http://127.0.0.1:${OLLAMA_PORT}/api/tags" >/dev/null 2>&1 && break
      sleep 1
    done
    warm
    "${COMPOSE[@]}" start frigate >/dev/null 2>&1 && say "frigate started"
    # Undo any earlier `remote` override: render Hermes from .env again, then
    # restart it so it stops pointing at the laptop.
    ./scripts/render-hermes-config.sh
    "${COMPOSE[@]}" restart hermes >/dev/null && say "hermes restarted on the .env endpoint"
    set_mode local
    say "gaming mode off. KIRA is thinking again."
    ;;

  remote)
    ENDPOINT="${1:-${OLLAMA_BASE_URL}}"
    [ -n "$ENDPOINT" ] || die "usage: gaming-mode.sh remote http://laptop:11434/v1"
    say "rendering Hermes config with OLLAMA_BASE_URL=${ENDPOINT}"
    OLLAMA_BASE_URL="$ENDPOINT" ./scripts/render-hermes-config.sh
    say "restarting the Hermes gateway so it picks up the new endpoint"
    "${COMPOSE[@]}" restart hermes >/dev/null
    set_mode remote "$ENDPOINT"
    say "the brain now lives at ${ENDPOINT}. Set it back with: gaming-mode.sh off"
    ;;

  *)
    die "unknown action '${ACTION}'. Use: status | on [--keep-brain] | off | remote <endpoint>"
    ;;
esac
