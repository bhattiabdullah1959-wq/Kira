#!/bin/sh
# Writes /config.json into the served bundle at container start.
#
# The dashboard needs three things and nothing else is baked into it:
#   HA_URL, HA_TOKEN, BRIDGE_URL, BRIDGE_TOKEN, JELLYFIN_URL, KIRA_LOW_POWER,
#   KIRA_PANEL_ROOM (the room this panel is mounted in; empty = no room)
#
# The token is written with 0644 inside the image's web root on purpose: the
# panel is a LAN-only appliance and the browser must be able to read it. Do not
# expose this container to the internet.
set -eu

# Every value is emitted as a JSON string, so quotes, backslashes and newlines
# in a token or URL cannot break the file.
json_value() {
  _s=$(printf '%s' "$1" | tr -d '\r\n' | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
  printf '"%s"' "$_s"
}

case "${KIRA_LOW_POWER:-0}" in
  1 | true | TRUE | yes | on) low_power=true ;;
  *) low_power=false ;;
esac

{
  printf '{\n'
  printf '  "haUrl": %s,\n' "$(json_value "${HA_URL:-}")"
  printf '  "haToken": %s,\n' "$(json_value "${HA_TOKEN:-}")"
  printf '  "bridgeUrl": %s,\n' "$(json_value "${BRIDGE_URL:-}")"
  printf '  "bridgeToken": %s,\n' "$(json_value "${BRIDGE_TOKEN:-}")"
  printf '  "jellyfinUrl": %s,\n' "$(json_value "${JELLYFIN_URL:-}")"
  printf '  "room": %s,\n' "$(json_value "${KIRA_PANEL_ROOM:-}")"
  printf '  "lowPower": %s\n' "$low_power"
  printf '}\n'
} >/usr/share/nginx/html/config.json

chmod 0644 /usr/share/nginx/html/config.json
echo "[kira] wrote config.json (ha=${HA_URL:-unset} bridge=${BRIDGE_URL:-unset})"
