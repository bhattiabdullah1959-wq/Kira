#!/usr/bin/env bash
# Render config/hermes/config.yaml from the template and the current .env.
#
#   ./scripts/render-hermes-config.sh
#   OLLAMA_BASE_URL=http://192.168.1.30:11434/v1 ./scripts/render-hermes-config.sh
#
# This is the one place the brain's endpoint is decided. Gaming mode and the
# installer both call it, so there is a single answer to "where does KIRA think".
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# .env is read through the shared parser (see scripts/env.sh for why it is never
# sourced). A value given in the environment wins, which is how gaming-mode.sh
# moves the brain.
# shellcheck source=env.sh
. "$ROOT/scripts/env.sh"

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-$(env_val OLLAMA_BASE_URL)}"
KIRA_BRAIN_MODEL="${KIRA_BRAIN_MODEL:-$(env_val KIRA_BRAIN_MODEL)}"
KIRA_VISION_MODEL="${KIRA_VISION_MODEL:-$(env_val KIRA_VISION_MODEL)}"
HA_HOST="${HA_HOST:-$(env_val HA_HOST)}"
KIRA_BRAIN_MODEL="${KIRA_BRAIN_MODEL:-hermes3:8b-64k}"
KIRA_VISION_MODEL="${KIRA_VISION_MODEL:-qwen2.5vl:7b}"
HA_HOST="${HA_HOST:-192.168.1.10}"

TEMPLATE="config/hermes/config.yaml.tmpl"
TARGET="config/hermes/config.yaml"
[ -f "$TEMPLATE" ] || {
  echo "render-hermes: $TEMPLATE missing" >&2
  exit 1
}

: "${OLLAMA_BASE_URL:?OLLAMA_BASE_URL is not set (check .env)}"

command -v envsubst >/dev/null 2>&1 || {
  echo "render-hermes: envsubst is required (apt-get install gettext-base)" >&2
  exit 1
}

# Single quotes on purpose: these are the placeholder names envsubst looks for,
# not shell expansions to perform here.
# shellcheck disable=SC2016
SUBST='${OLLAMA_BASE_URL} ${KIRA_BRAIN_MODEL} ${KIRA_VISION_MODEL} ${HA_HOST}'

# envsubst is a separate process and only sees exported values, so hand it the
# four template variables explicitly — sourcing .env used to export them all.
render() { # render TEMPLATE TARGET
  OLLAMA_BASE_URL="$OLLAMA_BASE_URL" \
    KIRA_BRAIN_MODEL="$KIRA_BRAIN_MODEL" \
    KIRA_VISION_MODEL="$KIRA_VISION_MODEL" \
    HA_HOST="$HA_HOST" \
    envsubst "$SUBST" <"$1" >"$2"
  chmod 600 "$2"
}

render "$TEMPLATE" "$TARGET"

# The research profile is rendered from its own template. It is optional: a
# house without web access never uses it, and a missing template is not a
# reason to fail the install.
RESEARCH_TEMPLATE="config/hermes-research/config.yaml.tmpl"
RESEARCH_TARGET="config/hermes-research/config.yaml"
if [ -f "$RESEARCH_TEMPLATE" ]; then
  render "$RESEARCH_TEMPLATE" "$RESEARCH_TARGET"
  echo "render-hermes: wrote $RESEARCH_TARGET (model ${KIRA_BRAIN_MODEL})"
fi

echo "render-hermes: wrote $TARGET (endpoint ${OLLAMA_BASE_URL}, model ${KIRA_BRAIN_MODEL})"
