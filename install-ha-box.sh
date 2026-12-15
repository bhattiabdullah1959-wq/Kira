#!/usr/bin/env bash
# KIRA — prepare the Home Assistant box checklist and validate your .env.
#
#   ./install-ha-box.sh
#
# The HA box runs Home Assistant OS, which is an appliance: there is no shell to
# run `docker compose` in and no root filesystem to edit. So this script does not
# install Home Assistant. It checks what you have, writes the files HA needs into
# a staging folder, and prints the exact clicks for the HA UI.
#
# If you are on the Debian/Docker variant instead, use compose/ha-box and see
# docs/ha-box.md.

set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

say()  { printf '\033[36m[kira]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[kira]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31m[kira]\033[0m %s\n' "$*" >&2; exit 1; }

[ -f .env ] || die ".env is missing. Run install-ai-box.sh first (it creates it), or copy .env.example."

# .env is read through the shared parser (see scripts/env.sh for why it is never
# sourced).
# shellcheck source=scripts/env.sh
. "$ROOT/scripts/env.sh"

HA_HOST="$(env_val HA_HOST)"
HASS_TOKEN="$(env_val HASS_TOKEN)"
KIRA_TOKEN="$(env_val KIRA_TOKEN)"
KIRA_HOST="$(env_val KIRA_HOST)"; KIRA_HOST="${KIRA_HOST:-<ai-box>}"
PIPER_VOICE="$(env_val PIPER_VOICE)"; PIPER_VOICE="${PIPER_VOICE:-en_US-lessac-medium}"

if [ -z "$HA_HOST" ]; then
  die "HA_HOST is not set in .env"
fi
say "checking Home Assistant at http://${HA_HOST}:8123"

if curl -fsS --max-time 5 "http://${HA_HOST}:8123/api/" -H "Authorization: Bearer ${HASS_TOKEN}" | grep -q "API running"; then
  say "Home Assistant API reachable and the token works"
else
  warn "could not reach http://${HA_HOST}:8123/api/ with the token in .env"
  warn "check: HA is on, the IP is right, and the token is a *long-lived* access token"
fi

STAGE="staging/homeassistant"
say "copying HA config into ${STAGE}/"
mkdir -p "$STAGE"
cp -r config/homeassistant/. "$STAGE/"
# The packages build bridge and Frigate URLs with the example AI-box address.
# Render the real KIRA_HOST into the staged copies so a box on another address
# does not have to hand-edit every YAML file. Only staging is changed.
if [ "$KIRA_HOST" = "<ai-box>" ]; then
  warn "KIRA_HOST is empty in .env; the staged YAML keeps the example 192.168.1.20"
elif [ "$KIRA_HOST" != "192.168.1.20" ]; then
  safe_host="${KIRA_HOST//&/\\&}"
  find "$STAGE" -type f -name '*.yaml' -exec sed -i "s|192\.168\.1\.20|${safe_host}|g" {} +
  say "rendered KIRA_HOST=${KIRA_HOST} into the staged YAML"
fi
# secrets.yaml carries the *bridge* bearer token, so it is gated on KIRA_TOKEN —
# not on HASS_TOKEN. They are separate values: an HA token does not make the
# bridge reachable, and gating on it wrote `Bearer ` (or nothing at all) for a
# box whose bridge token was the one that existed.
if [ -n "$KIRA_TOKEN" ]; then
  # The token is data, so it must survive both YAML quoting and the insertion
  # itself. Two layers, because a token can contain anything:
  #   * YAML — the value sits inside a double-quoted scalar, so `\` and `"` are
  #     escaped before it goes in, or the scalar ends early and the parsed value
  #     changes.
  #   * the insertion — this used to be `sed "s|…|${KIRA_TOKEN}|"`, where `&`
  #     expands to the whole match and `|` closes the expression, so a token with
  #     either wrote a corrupted secrets.yaml (or none, when sed rejected the
  #     expression). Here the token is a printf *argument* and the template is
  #     split around the placeholder, so the token is never re-read as syntax.
  #     `${template//pat/$token}` is not a substitute: bash 5.2 expands `&` in
  #     the replacement too (verified on bash 5.2.37).
  yaml_token="${KIRA_TOKEN//\\/\\\\}"
  yaml_token="${yaml_token//\"/\\\"}"
  secrets_template="$(<config/homeassistant/secrets.yaml.example)"
  printf '%s%s%s\n' \
    "${secrets_template%%replace-with-KIRA_TOKEN*}" \
    "$yaml_token" \
    "${secrets_template#*replace-with-KIRA_TOKEN}" \
    > "$STAGE/secrets.yaml"
  chmod 600 "$STAGE/secrets.yaml"
  SECRETS_HINT="${STAGE}/secrets.yaml              -> /config/secrets.yaml   (never commit this)"
  say "wrote ${STAGE}/secrets.yaml from KIRA_TOKEN in .env (token redacted in this output)"
else
  SECRETS_HINT="  (secrets.yaml was not written — see the warning above)"
  # Drop any copy left by an earlier run: a stale file carries the old token.
  rm -f "$STAGE/secrets.yaml"
  warn "KIRA_TOKEN is empty in .env, so ${STAGE}/secrets.yaml was not written."
  warn "The HA rest_commands authenticate to the bridge with it. Run ./install-ai-box.sh"
  warn "(it generates one), then re-run this script."
fi

cat <<EOF

Copy the staged files to the HA box. On HA OS the easiest route is the
Samba or SSH add-on, or the File editor add-on:

  ${STAGE}/configuration.yaml        -> /config/configuration.yaml
  ${STAGE}/intent_script.yaml        -> /config/intent_script.yaml
  ${STAGE}/packages/*.yaml           -> /config/packages/
  ${STAGE}/custom_sentences/en/*.yaml-> /config/custom_sentences/en/
${SECRETS_HINT}

Then, in Home Assistant:

1. Settings -> System -> Restart -> Check configuration, then Restart.
   Any entity id in packages/kira_*.yaml that does not exist on your system will
   stop a package loading. Delete the blocks you do not have first.

2. Settings -> Devices & services -> Add integration -> "Wyoming Protocol"
   three times, all pointing at the AI box (${KIRA_HOST}):
     - port 10300  (faster-whisper, STT)
     - port 10200  (Piper, TTS)
     - port 10400  (openWakeWord, wake word "kira")

3. Add integration -> "OpenAI Conversation":
     API key      ${KIRA_TOKEN:-<KIRA_TOKEN>}
     Base URL     http://${KIRA_HOST}:8787/v1
     Model        kira
     Control Home Assistant: "No control"
       (Hermes already has its own HA tools through the homeassistant plugin;
        giving HA's toolset to the model as well causes duplicate tool calls.)

4. Settings -> Voice assistants -> Add assistant "KIRA":
     Conversation agent  the OpenAI entry you just added
     Speech-to-text      faster-whisper
     Text-to-speech      piper (voice ${PIPER_VOICE})
     Wake word           kira
   Set it as the preferred assistant for the satellites.

5. Settings -> Devices & services -> Assist satellites -> assign each Pi to an
   area (kitchen, hall, bedroom...). The areas are what "the kitchen" means.

6. MQTT (needed by Frigate): Settings -> Add-ons -> Mosquitto broker -> Install,
   then create a user for Frigate and put those credentials in the AI box .env
   as MQTT_USER / MQTT_PASSWORD, with MQTT_HOST=${HA_HOST}.

7. Jellyfin: Settings -> Add-ons -> Jellyfin -> Install, add your library, then
   Settings -> Devices & services -> Add integration -> Jellyfin. Name the
   media player so it matches KIRA_MEDIA_PLAYERS in .env.

Manual steps that cannot be scripted on HA OS are listed in README.md.
EOF
