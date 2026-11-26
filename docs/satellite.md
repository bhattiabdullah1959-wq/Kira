# Satellites

A satellite is a microphone, a speaker and a small computer that streams audio to
Home Assistant over the Wyoming protocol. KIRA uses two kinds.

| board | role | runs locally |
| --- | --- | --- |
| Raspberry Pi 5 | primary, busiest room | wake word, VAD, audio enhancement, audio streaming |
| Pi Zero 2 W | room satellites | wake word, VAD, audio streaming (nothing else) |

Both are installed by `scripts/satellite/`, which writes two systemd units: the
wake-word service and the satellite itself.

## Flashing

1. Raspberry Pi Imager → **Raspberry Pi OS (other)** → **Raspberry Pi OS (64-bit)
   Lite**. 64-bit is required for the TFLite runtime used by openWakeWord.
2. In the imager's settings: hostname (`kira-kitchen`), user + password, Wi-Fi,
   locale, and enable SSH with password auth.
3. Boot, then `ssh kira-kitchen.local`.

## Install

```bash
scp -r scripts/satellite pi@kira-kitchen:~/
ssh pi@kira-kitchen 'bash ~/satellite/pi5-install.sh --name kitchen --yes'
```

The installer refuses to run apt without `--yes`, and it prints what it will
install first. On a Zero, add `--wake-url <ai-box>:10400` if local detection
stutters.

Copy the trained `kira.tflite` to the Pi before running (or into
`~/wyoming-openwakeword/custom/` afterwards):

```bash
scp config/wakeword/kira.tflite pi@kira-kitchen:~/kira.tflite
```

## Audio devices

Find the names:

```bash
arecord -L     # microphones
aplay -L       # speakers
```

Then test, loudly, before blaming the assistant:

```bash
arecord -D plughw:CARD=seeed2micvoicec,DEV=0 -r 16000 -c 1 -f S16_LE -t wav -d 5 /tmp/t.wav
aplay -D plughw:CARD=seeed2micvoicec,DEV=0 /tmp/t.wav
```

Pass them to the installer:

```bash
bash ~/satellite/pi5-install.sh --name kitchen \
  --mic 'plughw:CARD=seeed2micvoicec,DEV=0' \
  --speaker 'plughw:CARD=seeed2micvoicec,DEV=0' --yes
```

### ReSpeaker 2Mic / 4Mic HAT

The driver must be compiled on the Pi (slow on a Zero, do it once):

```bash
git clone https://github.com/rhasspy/wyoming-satellite.git
sudo bash wyoming-satellite/etc/install-respeaker-drivers.sh
sudo reboot
```

In the ALSA settings, noise suppression **Medium** and auto-gain **15** are a
good starting point. High suppression costs CPU the Zero does not have.

### USB microphone

Simplest and often best: a USB conference puck or a USB mic with a speaker
attached. Set it as `--mic`/`--speaker`; on a Pi 5 you can use different devices
for each.

## Registering with Home Assistant

Settings → Devices & services → **Add integration** → *Wyoming Protocol*:

- host: `kira-kitchen.local` or the Pi's IP
- port: the one the installer used (10700 for the Pi 5 script, 10701 for the Zero)

Then **Settings → Devices & services → Assist satellites** → assign the area. The
area is the only thing that makes "the kitchen" work, so do it for every Pi.

## Room placement (this matters more than the model)

- Mount at mouth height, 1–2 m from where people stand, not on a shelf behind a
  chair.
- Keep the speaker and the mic apart, or the wake word will trigger on KIRA's own
  voice. The satellite's echo cancellation helps; placement helps more.
- Avoid the corner next to the fridge or the boiler: compressor noise raises the
  false-positive rate.
- One satellite per room beats one loud satellite per floor.

## Troubleshooting

```bash
journalctl -u wyoming-satellite -n 80 --no-pager
journalctl -u wyoming-openwakeword -n 40 --no-pager
systemctl status wyoming-satellite
```

| symptom | cause |
| --- | --- |
| `Error: no such device` | wrong ALSA name; run `arecord -L` again |
| wakes but HA hears nothing | satellite added to HA on the wrong port, or the pipeline's STT is not set |
| wakes on the TV | raise `WAKE_THRESHOLD`, move the mic, or retrain with more negative clips |
| stutters / drops words | Zero 2 W overloaded: disable audio enhancement, or move wake detection to the AI box with `--wake-url` |
| answers cut off at the start | Piper and the satellite disagree on sample rate; the installer uses 22050 Hz, which Piper's `medium` voices use |
| it answers itself | speaker too close to the mic, or the satellite is announcing to itself; check `KIRA_ALERT_MAP` |

## Updating

```bash
cd ~/wyoming-satellite && git pull && script/setup
sudo systemctl restart wyoming-satellite
```

Flags change between releases. If a unit fails on an unknown argument, run
`script/run --help` and adjust `/etc/systemd/system/wyoming-satellite.service`.
