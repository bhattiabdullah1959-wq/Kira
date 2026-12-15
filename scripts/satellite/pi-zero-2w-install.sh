#!/usr/bin/env bash
# KIRA satellite — Raspberry Pi Zero 2 W (the room satellites).
#
# The Zero 2 W is just fast enough for local wake word detection, VAD and audio
# streaming, and no more. What this wrapper does differently from the Pi 5:
#
#   - no local Whisper or Piper (that would melt it): STT/TTS stay on the AI box
#   - audio enhancement kept at Medium in the service (CPU), not High
#   - 64-bit Raspberry Pi OS Lite is required for the TFLite runtime
#   - the 2Mic HAT needs its driver compiled on the Pi (slow, do it once)
#
#   scp -r scripts/satellite pi@kira-hall:~/
#   ssh pi@kira-hall 'bash ~/satellite/pi-zero-2w-install.sh --name kira-hall --yes'
#
# If the Zero stutters on the wake word, point it at the AI box's wake service
# instead of running one locally:
#   ... --wake-url 192.168.1.20:10400
set -Eeuo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[kira] Pi Zero 2 W satellite setup"
echo "[kira] checking architecture (needs 64-bit Raspberry Pi OS Lite)"
uname -m
if [ "$(uname -m)" != "aarch64" ]; then
  echo "[kira] WARNING: this is a 32-bit OS. Local wake word detection and the"
  echo "[kira]          TFLite runtime need 64-bit. Reflash with Raspberry Pi OS"
  echo "[kira]          (other) -> Raspberry Pi OS (64-bit) Lite."
fi

# Use the ondemand governor when the kernel offers it: the Zero 2 W is
# thermally limited and the wake model is bursty. Some Pi kernels only expose
# schedutil/powersave, so leave anything else alone and say so.
GOV=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
if [ -w "$GOV" ] && [ "$(cat "$GOV")" != ondemand ]; then
  if echo ondemand | sudo tee "$GOV" >/dev/null 2>&1; then
    echo "[kira] CPU governor set to ondemand"
  else
    echo "[kira] CPU governor is $(cat "$GOV"); ondemand is not available, leaving it"
  fi
fi

exec bash "${DIR}/install-satellite.sh" \
  --port 10701 \
  --model kira \
  "$@"
