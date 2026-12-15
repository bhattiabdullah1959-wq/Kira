#!/usr/bin/env bash
# KIRA health check. Read-only: no restarts, no changes.
#
#   ./scripts/healthcheck.sh
#   ./scripts/healthcheck.sh --json
#
# Exits non-zero if a *core* service is down. Frigate and the vision model are
# reported but do not fail the check, because a house with working lights and a
# dead camera is still a working house.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Everything below reads .env and config/ relative to the repo root; reporting on
# whatever directory the caller happened to be in would be worse than not
# reporting at all, so a failed cd ends the run.
cd "$ROOT" || {
  echo "healthcheck: cannot enter $ROOT" >&2
  exit 2
}

# .env is read through the shared parser (see scripts/env.sh for why it is never
# sourced).
# shellcheck source=env.sh
. "$ROOT/scripts/env.sh"

BRIDGE_PORT="$(env_val BRIDGE_PORT)"
BRIDGE_PORT="${BRIDGE_PORT:-8787}"
OLLAMA_PORT="$(env_val OLLAMA_PORT)"
OLLAMA_PORT="${OLLAMA_PORT:-11434}"
FRIGATE_PORT="$(env_val FRIGATE_PORT)"
FRIGATE_PORT="${FRIGATE_PORT:-5000}"
HERMES_PORT="$(env_val HERMES_PORT)"
HERMES_PORT="${HERMES_PORT:-8642}"
HERMES_URL="$(env_val HERMES_URL)"
HERMES_URL="${HERMES_URL:-http://127.0.0.1:${HERMES_PORT}}"
HA_HOST="$(env_val HA_HOST)"
HA_HOST="${HA_HOST:-127.0.0.1}"
# Each service auth-checks with its own secret: HA needs the long-lived HASS_TOKEN,
# Hermes needs API_SERVER_KEY (KIRA_HERMES_KEY). The bridge token is neither.
HASS_TOKEN="$(env_val HASS_TOKEN)"
KIRA_HERMES_KEY="$(env_val KIRA_HERMES_KEY)"

JSON=0
[ "${1:-}" = "--json" ] && JSON=1

BRIDGE="http://127.0.0.1:${BRIDGE_PORT}"
OLLAMA="http://127.0.0.1:${OLLAMA_PORT}"
failures=0
rows=()

# One scratch response body per run. A fixed /tmp/kira-hc-body let two concurrent
# checks overwrite each other between curl and grep, so the answer depended on the
# other run's timing: a healthy service could read DOWN, a broken one OK.
BODY_FILE="$(mktemp "${TMPDIR:-/tmp}/kira-hc-body.XXXXXX")" || {
  echo "healthcheck: cannot create a scratch file in ${TMPDIR:-/tmp}" >&2
  exit 2
}
trap 'rm -f "$BODY_FILE"' EXIT

check() { # check <name> <url> [token] [jq-ish grep]
  local name="$1" url="$2" token="${3:-}" pattern="${4:-}"
  local code
  if [ -n "$token" ]; then
    code=$(curl -s -o "$BODY_FILE" -w '%{http_code}' --max-time 5 \
      -H "Authorization: Bearer ${token}" "$url")
  else
    code=$(curl -s -o "$BODY_FILE" -w '%{http_code}' --max-time 5 "$url")
  fi
  local ok=0
  [ "$code" = "200" ] && ok=1
  if [ "$ok" = "1" ] && [ -n "$pattern" ] && ! grep -q "$pattern" "$BODY_FILE"; then
    ok=0
  fi
  rows+=("$(printf '%-14s %s %s' "$name" "$([ "$ok" = 1 ] && echo OK || echo DOWN)" "http $code")")
  [ "$ok" = "1" ] || failures=$((failures + 1))
  [ "$ok" = "1" ]
}

core_failures=0
check "bridge" "$BRIDGE/healthz" "" "ok" || core_failures=$((core_failures + 1))
check "ollama" "$OLLAMA/api/tags" "" "models" || core_failures=$((core_failures + 1))
check "hermes" "${HERMES_URL}/v1/capabilities" "$KIRA_HERMES_KEY" "capabilities" ||
  core_failures=$((core_failures + 1))
check "homeassistant" "http://${HA_HOST}:8123/api/" "$HASS_TOKEN" "API running" ||
  core_failures=$((core_failures + 1))

# Non-core: reported, not fatal.
check "frigate" "http://127.0.0.1:${FRIGATE_PORT}/api/version" "" "" || true

for name in openwakeword whisper piper; do
  port=""
  case "$name" in
    openwakeword) port=10400 ;;
    whisper) port=10300 ;;
    piper) port=10200 ;;
  esac
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    rows+=("$(printf '%-14s %s' "$name" "OK  tcp $port")")
    exec 3<&- 3>&-
  else
    rows+=("$(printf '%-14s %s' "$name" "DOWN tcp $port")")
    failures=$((failures + 1))
    core_failures=$((core_failures + 1))
  fi
done

if [ -f config/wakeword/kira.tflite ] || ls config/wakeword/*.tflite >/dev/null 2>&1; then
  rows+=("$(printf '%-14s %s' "wake-model" "OK  present")")
else
  rows+=("$(printf '%-14s %s' "wake-model" "MISSING (train it: docs/wake-word.md)")")
  core_failures=$((core_failures + 1))
fi

if [ "$JSON" = 1 ]; then
  printf '{"failures": %d, "core_failures": %d}\n' "$failures" "$core_failures"
else
  printf '%s\n' "${rows[@]}"
  echo
  if [ "$core_failures" -gt 0 ]; then
    echo "${core_failures} core check(s) failing. A working house needs: bridge, ollama, hermes, HA, the three Wyoming services, and a wake model."
  else
    echo "Core services are up. KIRA can hear, think and answer."
  fi
fi

[ "$core_failures" -eq 0 ]
