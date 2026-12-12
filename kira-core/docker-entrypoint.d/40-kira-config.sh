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

cat > /usr/share/nginx/html/config.json <<EOF
{
  "haUrl": "${HA_URL:-}",
  "haToken": "${HA_TOKEN:-}",
  "bridgeUrl": "${BRIDGE_URL:-}",
  "bridgeToken": "${BRIDGE_TOKEN:-}",
  "jellyfinUrl": "${JELLYFIN_URL:-}",
  "room": "${KIRA_PANEL_ROOM:-}",
  "lowPower": ${KIRA_LOW_POWER:-0}
}
EOF

chmod 0644 /usr/share/nginx/html/config.json
echo "[kira] wrote config.json (ha=${HA_URL:-unset} bridge=${BRIDGE_URL:-unset})"
