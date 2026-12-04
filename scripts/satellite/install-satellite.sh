#!/usr/bin/env bash
# KIRA satellite installer — runs ON the satellite box, over SSH.
#
# A Raspberry Pi is the documented default, but this is plain bash + apt + ALSA:
# any Debian/Ubuntu machine with a USB mic and speaker works too (the appliance's
# Fedora image does not — read-only /usr, no apt).
#
#   scp -r scripts/satellite pi@kira-kitchen:~/
#   ssh pi@kira-kitchen 'bash ~/satellite/install-satellite.sh --name kira-kitchen'
#
# What it installs, all on the Pi:
#   - wyoming-satellite      (mic → HA, wake word, VAD, speaker)
#   - wyoming-openwakeword   (local detection with the KIRA model)
#   - two systemd services so both come back after a reboot
#
# It installs system packages with apt (this is your Pi, so it asks first with
# --yes). No cloud service, no account, no telemetry.
set -Eeuo pipefail

NAME=""
MIC=""
SPEAKER=""
WAKE_URL="tcp://127.0.0.1:10400"
WAKE_MODEL="kira"
SATELLITE_PORT=10700
ASSUME_YES=0
SKIP_PKGS=0

usage() {
  sed -n '2,20p' "$0"
  cat <<'EOF'

Options:
  --name kira-<room>   e.g. kira-kitchen; becomes assist_satellite.kira_<room> (required)
  --mic <alsa-device>  arecord -D value, e.g. plughw:CARD=seeed2micvoicec,DEV=0
  --speaker <device>   aplay -D value, default: the same device as --mic
  --wake-url <url>     local openWakeWord (default) or tcp://<ai-box>:10400
  --model <name>       wake word model name, default kira
  --port <n>           satellite Wyoming port, default 10700
  --yes                do not prompt before apt-get
  --skip-packages      assume git/python3-venv/alsa-utils are already installed
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --name)
      NAME="$2"
      shift 2
      ;;
    --mic)
      MIC="$2"
      shift 2
      ;;
    --speaker)
      SPEAKER="$2"
      shift 2
      ;;
    --wake-url)
      WAKE_URL="$2"
      WAKE_URL="tcp://${WAKE_URL#tcp://}"
      shift 2
      ;;
    --model)
      WAKE_MODEL="$2"
      shift 2
      ;;
    --port)
      SATELLITE_PORT="$2"
      shift 2
      ;;
    --yes)
      ASSUME_YES=1
      shift
      ;;
    --skip-packages)
      SKIP_PKGS=1
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "unknown option: $1" >&2
      exit 2
      ;;
  esac
done

say() { printf '\033[36m[kira]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[kira]\033[0m %s\n' "$*" >&2; }
die() {
  printf '\033[31m[kira]\033[0m %s\n' "$*" >&2
  exit 1
}

[ -n "$NAME" ] || {
  usage
  die "--name is required (e.g. --name kira-kitchen)"
}
case "$NAME" in
  kira-*) ;;
  *)
    warn "name '$NAME' does not follow kira-<room>; KIRA's shipped defaults expect assist_satellite.kira_<room>"
    ;;
esac
[ -n "$MIC" ] || MIC="default"
[ -n "$SPEAKER" ] || SPEAKER="$MIC"
HOME_DIR="$HOME"

# --------------------------------------------------------------- packages
if [ "$SKIP_PKGS" -eq 0 ]; then
  if [ "$ASSUME_YES" -eq 0 ]; then
    cat <<EOF
This will run, as root:

  apt-get update
  apt-get install --no-install-recommends git python3-venv python3-pip \\
      alsa-utils libopenblas-dev

Re-run with --yes to accept, or install those yourself and pass --skip-packages.
EOF
    exit 1
  fi
  say "installing system packages"
  sudo apt-get update
  sudo apt-get install -y --no-install-recommends \
    git python3-venv python3-pip alsa-utils libopenblas-dev
fi

# --------------------------------------------------------------- wake word
if [[ "$WAKE_URL" == tcp://127.0.0.1:* ]]; then
  say "installing local openWakeWord"
  if [ ! -d "$HOME_DIR/wyoming-openwakeword" ]; then
    git clone --depth 1 https://github.com/rhasspy/wyoming-openwakeword.git "$HOME_DIR/wyoming-openwakeword"
  fi
  (cd "$HOME_DIR/wyoming-openwakeword" && script/setup >/dev/null)
  mkdir -p "$HOME_DIR/wyoming-openwakeword/custom"

  if [ -f "$HOME_DIR/kira.tflite" ]; then
    cp "$HOME_DIR/kira.tflite" "$HOME_DIR/wyoming-openwakeword/custom/kira.tflite"
    say "installed the KIRA wake model from ~/kira.tflite"
  elif [ ! -f "$HOME_DIR/wyoming-openwakeword/custom/kira.tflite" ]; then
    warn "no kira.tflite found. Copy the trained model to ~/kira.tflite and re-run,"
    warn "or scp it straight into ~/wyoming-openwakeword/custom/kira.tflite."
    warn "See docs/wake-word.md. The satellite will start but will not wake."
  fi
else
  say "using a remote wake word service at ${WAKE_URL} (no local model needed)"
fi

# --------------------------------------------------------------- satellite
say "installing wyoming-satellite"
if [ ! -d "$HOME_DIR/wyoming-satellite" ]; then
  git clone --depth 1 https://github.com/rhasspy/wyoming-satellite.git "$HOME_DIR/wyoming-satellite"
fi
(cd "$HOME_DIR/wyoming-satellite" && script/setup >/dev/null)

# Silero VAD gives the satellite real end-of-speech detection instead of a timer.
(cd "$HOME_DIR/wyoming-satellite" && .venv/bin/pip3 install --quiet 'pysilero-vad==1.0.0') ||
  warn "pysilero-vad install failed; falling back to silence-timeout VAD"

MIC_CMD="arecord -r 16000 -c 1 -f S16_LE -t raw -D ${MIC}"
SND_CMD="aplay -r 22050 -c 1 -f S16_LE -t raw -D ${SPEAKER}"

# --------------------------------------------------------------- services
say "writing systemd units"

if [[ "$WAKE_URL" == tcp://127.0.0.1:* ]]; then
  sudo tee /etc/systemd/system/wyoming-openwakeword.service >/dev/null <<EOF
[Unit]
Description=Wyoming openWakeWord (${WAKE_MODEL})
After=network-online.target sound.target

[Service]
Type=simple
User=${USER}
WorkingDirectory=${HOME_DIR}/wyoming-openwakeword
ExecStart=${HOME_DIR}/wyoming-openwakeword/script/run \\
  --uri tcp://127.0.0.1:10400 \\
  --custom-model-dir ${HOME_DIR}/wyoming-openwakeword/custom \\
  --preload-model ${WAKE_MODEL} \\
  --threshold 0.6
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable --now wyoming-openwakeword.service
fi

sudo tee /etc/systemd/system/wyoming-satellite.service >/dev/null <<EOF
[Unit]
Description=Wyoming satellite (${NAME})
After=network-online.target sound.target wyoming-openwakeword.service

[Service]
Type=simple
User=${USER}
WorkingDirectory=${HOME_DIR}/wyoming-satellite
ExecStart=${HOME_DIR}/wyoming-satellite/script/run \\
  --name '${NAME}' \\
  --uri tcp://0.0.0.0:${SATELLITE_PORT} \\
  --mic-command '${MIC_CMD}' \\
  --snd-command '${SND_CMD}' \\
  --wake-uri '${WAKE_URL}' \\
  --wake-word-name '${WAKE_MODEL}' \\
  --vad \\
  --audio-enhancement \\
  --event-uri tcp://127.0.0.1:10500
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now wyoming-satellite.service

say "waiting for the satellite to answer"
sleep 4
if (exec 3<>"/dev/tcp/127.0.0.1/${SATELLITE_PORT}") 2>/dev/null; then
  exec 3<&- 3>&-
  say "satellite '${NAME}' is up on tcp://0.0.0.0:${SATELLITE_PORT}"
else
  warn "satellite did not open port ${SATELLITE_PORT}. Check:"
  warn "  journalctl -u wyoming-satellite -n 60 --no-pager"
  warn "  arecord -D ${MIC} -r 16000 -c 1 -f S16_LE -t wav -d 5 /tmp/test.wav && aplay /tmp/test.wav"
fi

cat <<EOF

Next, in Home Assistant:
  Settings -> Devices & services -> Add integration -> Wyoming Protocol
    host: ${NAME}.local (or this box's IP)   port: ${SATELLITE_PORT}
  Then assign the satellite to its area (Settings -> Devices & services ->
  Assist satellites) and pick the KIRA assistant.

Test by hand without HA:
  cd ~/wyoming-satellite && .venv/bin/python -m wyoming_satellite --help
  journalctl -u wyoming-satellite -f

Notes:
  - Audio device names: \`arecord -L\` and \`aplay -L\`. The ReSpeaker 2Mic HAT
    needs its driver script (see docs/satellite.md).
  - Flags differ slightly between wyoming-satellite versions. If the service
    fails on an unknown flag, run \`script/run --help\` and adjust the unit.
EOF
