# Satellites

A satellite is a microphone, a speaker and a small computer that streams audio to
Home Assistant over the Wyoming protocol. KIRA uses two kinds.

| board | role | runs locally |
| --- | --- | --- |
| Raspberry Pi 5 | primary, busiest room | wake word, VAD, audio enhancement, audio streaming |
| Pi Zero 2 W | room satellites | wake word, VAD, audio streaming (nothing else) |

Both are installed by `scripts/satellite/`, which writes two systemd units: the
wake-word service and the satellite itself. A Pi is the recommended host, not a
requirement: before the Pis arrive, any always-on Debian/Ubuntu machine with a
USB mic and a speaker can be the first satellite — see
[Starting without a Pi](#starting-without-a-pi-usb-mic-on-a-pc).

## Naming — `kira-<room>`

`--name` becomes the device name in Home Assistant, and HA derives the Assist
satellite entity from it: `kira-kitchen` → `assist_satellite.kira_kitchen`. Every
shipped default expects that prefix — `KIRA_DEFAULT_SATELLITE`, the
`KIRA_ALERT_MAP` example, the routine and intruder packages — so a satellite
called plain `kitchen` is never chosen for an announcement or a camera alert.

Use `--name kira-<room>`, and give the machine the same hostname, so
`kira-kitchen.local` resolves. If HA ends up with a different entity id (it
de-duplicates against entities that already exist), put the real one in
`KIRA_DEFAULT_SATELLITE` and `KIRA_ALERT_MAP` in `.env`.

## Flashing

1. Raspberry Pi Imager → **Raspberry Pi OS (other)** → **Raspberry Pi OS (64-bit)
   Lite**. 64-bit is required for the TFLite runtime used by openWakeWord.
2. In the imager's settings: hostname (`kira-kitchen`), user + password, Wi-Fi,
   locale, and enable SSH with password auth.
3. Boot, then `ssh kira-kitchen.local`.

## Install

```bash
scp -r scripts/satellite pi@kira-kitchen:~/
ssh pi@kira-kitchen 'bash ~/satellite/pi5-install.sh --name kira-kitchen --yes'
```

The installer refuses to run apt without `--yes`, and it prints what it will
install first. On a Zero, add `--wake-url <ai-box>:10400` if local detection
stutters. The name follows the rule above: `--name kira-kitchen`, not
`--name kitchen`.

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
bash ~/satellite/pi5-install.sh --name kira-kitchen \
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

## Starting without a Pi (USB mic on a PC)

The Pi scripts are thin wrappers: `pi5-install.sh` and `pi-zero-2w-install.sh`
only pin the Wyoming port and the model name, then `exec` the generic
`install-satellite.sh`. That script is plain bash — apt, a Python venv,
`arecord`/`aplay`, two systemd units — with nothing ARM-specific in it, so an
always-on Debian/Ubuntu machine with a USB mic and a speaker is a working
satellite and the cheapest way to start.

It needs apt (so not the Fedora bootc appliance, whose `/usr` is read-only), a
mic `arecord` can open at 16 kHz mono, a speaker, and LAN access to both Home
Assistant and the AI box. The test commands above work unchanged; use
`arecord -L` and `aplay -L` for the names.

```bash
scp -r scripts/satellite user@box:~/
ssh user@box 'bash ~/satellite/install-satellite.sh \
  --name kira-kitchen \
  --mic plughw:CARD=YourMic,DEV=0 \
  --speaker plughw:CARD=YourMic,DEV=0 \
  --wake-url 192.168.1.20:10400 \
  --yes'
```

`--wake-url` points at the AI box's `openwakeword` container on port 10400, so
the satellite needs neither `kira.tflite` nor the CPU for wake detection. Drop
the flag to run openWakeWord locally; the installer then expects
`~/kira.tflite`.

The unit binds `0.0.0.0:10700`, so HA on another machine can add it as a
Wyoming device. One satellite is one mic and one speaker: two rooms need two
instances on different ports (the installer writes a single unit, so a second
one is a hand copy) or, more simply, two machines.

This path is not the one the scripts were written for, and no satellite has been
installed on hardware in this project yet — treat the first run as the test.

## Registering with Home Assistant

Settings → Devices & services → **Add integration** → *Wyoming Protocol*:

- host: `kira-kitchen.local` or the box's IP
- port: the one the installer used (10700 by default, 10701 for the Zero wrapper)

Then **Settings → Devices & services → Assist satellites** → assign the area. The
area is the only thing that makes "the kitchen" work, so do it for every
satellite, Pi or not.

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
