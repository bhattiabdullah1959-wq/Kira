#!/usr/bin/env bash
# KIRA satellite — Raspberry Pi 5 (the primary satellite).
#
# The Pi 5 has the headroom to run wake word + VAD + audio enhancement and still
# stay cool, so it is the satellite in the room the household uses most (kitchen
# or living room) and the one used for testing new models.
#
#   scp -r scripts/satellite pi@kira-kitchen:~/
#   ssh pi@kira-kitchen 'bash ~/satellite/pi5-install.sh --name kira-kitchen --yes'
#
# Then add it in Home Assistant as a Wyoming Protocol device on port 10700.
#
# Audio: any USB mic/speaker works. If you use a ReSpeaker 2Mic/4Mic HAT, install
# its driver first:
#   git clone https://github.com/rhasspy/wyoming-satellite.git
#   sudo bash wyoming-satellite/etc/install-respeaker-drivers.sh
#   sudo reboot
#
# Find the ALSA names with `arecord -L` (mic) and `aplay -L` (speaker), then pass
# them as --mic / --speaker.
set -Eeuo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[kira] Pi 5 satellite setup"
echo "[kira] checking this really is a Pi 5 (informational)"
grep -m1 'Model' /proc/cpuinfo || true

exec bash "${DIR}/install-satellite.sh" \
  --port 10700 \
  --model kira \
  "$@"
