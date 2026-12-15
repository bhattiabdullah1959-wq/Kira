# The HA box (OptiPlex 7020 SFF)

Two supported shapes. Pick one; do not mix them.

## A. Home Assistant OS (the intended setup)

HA OS is an appliance. You flash it, it manages its own containers, and you
extend it with **add-ons** — not with `docker compose` and not by editing the
root filesystem. That is a feature: the OS updates itself and survives.

Install order:

| # | add-on | why | notes |
| --- | --- | --- | --- |
| 1 | **Mosquitto broker** | MQTT for Frigate (and Zigbee2MQTT if you choose it) | create a `frigate` user; put the credentials in the AI box `.env` |
| 2 | **Jellyfin** | the home theatre library | add the mounted `/srv/media` folder; the JellyBox client on the TV points here |
| 3 | **Samba** or **SSH** + **File editor** | to copy `config/homeassistant/` into `/config` | the packages cannot be installed any other way |
| 4 | **Whisper / Piper / openWakeWord** (optional) | only if you would rather not run them on the AI box | duplicate them and point HA at the HA box's ports instead |

### Jellyfin and the 4 TB media disk

The AI box owns the 4 TB SkyHawk at `/srv/media`; Frigate records locally there.
Export `/srv/media` read-only from the AI box to the HA box over NFS or SMB,
mount it in HA OS as network storage, and point Jellyfin at that mount. Do not
put Frigate recordings or the Frigate database on the network share — only the
movie/music library belongs there.

Zigbee is **not** an add-on: ZHA is built into Home Assistant. Plug the Sonoff
dongle into a USB 2 port (USB 3 ports are a known source of interference for
Zigbee), then Settings → Devices & services → **Add integration** → ZHA.

The dongle device path looks like:

```
/dev/serial/by-id/usb-ITead_Sonoff_Zigbee_3.0_USB_Dongle_Plus_<serial>-if00-port0
```

Use the `by-id` path, not `/dev/ttyUSB0`; the number changes.

### Optional Minecraft

There is a Minecraft Server add-on in the community add-on store. It is a bad
neighbour: it will happily eat 4 GB of the OptiPlex's RAM and make Home Assistant
slow. If you run it, cap its memory and keep Jellyfin transcoding off during
play.

## B. Debian + Docker (the variant)

If you want a shell, `compose/ha-box/docker-compose.yml` runs Home Assistant
Container, Mosquitto and Jellyfin. This is the only way to get "everything in
Docker" on that machine. Use **Home Assistant Container**, not Supervised — a
Supervised install on a modified Debian is a support nightmare.

On this variant:

- The Zigbee dongle is passed into the container (`devices:` in the compose file,
  commented out by default).
- Add-ons do not exist. Everything you would install as an add-on is a container
  in the compose file.
- You own the updates: `docker compose pull && docker compose up -d`.

## What runs where (and why)

| service | box | reason |
| --- | --- | --- |
| Home Assistant | HA box | always-on appliance, Zigbee radio attached |
| Mosquitto | HA box | next to HA and Frigate's only dependency |
| Jellyfin | HA box | media library is mounted read-only from the AI box's 4 TB disk; transcoding on its iGPU |
| Frigate | AI box | wants the GPU for detection |
| Ollama, Hermes, bridge | AI box | want the GPU and the RAM |
| Whisper, Piper, openWakeWord | AI box | CPU work, and the custom wake model lives in the repo |
| KIRA CORE | AI box | one more static container, served to the tablets |

The rule of thumb: **GPU work on the AI box, always-on appliance work on the
OptiPlex.** If the AI box is off, the lights still work — Home Assistant handles
every built-in intent without it.

## Networking

Give both boxes static DHCP leases. Ports that must be reachable from the LAN:

| port | service | from |
| --- | --- | --- |
| 8123 | Home Assistant | everywhere on the LAN |
| 8787 | KIRA bridge | HA box (and tablets, for the panel) |
| 8642 | Hermes API | bridge only (same compose network is enough) |
| 8088 | KIRA CORE | tablets |
| 5000 | Frigate UI/API | HA box, tablets |
| 10300/10200/10400 | Wyoming services | HA box, satellites |
| 11434 | Ollama | bridge, and the eGPU laptop in remote mode |
| 1883 | MQTT | Frigate, HA |

None of these should be forwarded from your router. KIRA is a LAN system.

## Backups

Back up three things and you can rebuild in an evening:

1. Home Assistant snapshots (Settings → System → Backups) — to a NAS, not the
   same disk.
2. The AI box's state: the `bridge-data` Docker volume (bridge SQLite at
   `/data/kira.sqlite3`; `scripts/backup-kira.sh` makes a checked online copy
   when the DB is a host file, as in a local checkout) and the `frigate-db`
   volume, the media disk `$KIRA_MEDIA_ROOT` (Frigate recordings, `music/`,
   `drop/`), and `config/hermes/` (memory files `MEMORY.md` / `USER.md`, which
   are the household's preferences).
3. This repository, with your rendered `config/hermes/config.yaml` and `.env`
   kept out of git but backed up somewhere safe.
