# Home Assistant setup

KIRA uses Home Assistant as its body: the Assist pipeline for voice, the intent
engine for speed, and HA's own entities for devices, timers, lists and scenes.
Hermes reaches those devices through its `homeassistant` plugin, which needs one
long-lived token.

Most of what follows is a config entry (UI), because Home Assistant stores those
in `.storage` and YAML cannot create them. The files in
`config/homeassistant/` cover everything that *is* YAML.

## 0. Before you start

- Home Assistant is running and reachable at `http://<HA_HOST>:8123`.
- You have an AI box with the KIRA stack up (`./install-ai-box.sh`), and
  `curl http://<ai-box>:8787/healthz` returns `{"ok": true}`.
- Your `.env` has `HA_HOST`, `KIRA_HOST`, `HASS_TOKEN` and `KIRA_TOKEN`.

## 1. The token (do this first)

Home Assistant → click your name (bottom left) → **Security** → *Long-lived access
tokens* → **Create token**, name it `kira-bridge`.

Copy it into `.env` as `HASS_TOKEN`, then:

```bash
./scripts/render-hermes-config.sh          # uses HA_HOST
docker compose --env-file .env -f compose/ai-box/docker-compose.yml up -d hermes bridge
./scripts/healthcheck.sh
```

A short-lived UI token will not work. If the health check says HA is down, test
it directly:

```bash
curl -H "Authorization: Bearer $HASS_TOKEN" http://$HA_HOST:8123/api/
# {"message": "API running."}
```

## 2. Copy the YAML

`./install-ha-box.sh` stages everything under `staging/homeassistant/`. Copy:

| staged | to | why |
| --- | --- | --- |
| `configuration.yaml` | `/config/configuration.yaml` | merge, do not blindly replace |
| `intent_script.yaml` | `/config/intent_script.yaml` | handlers for the fast sentences |
| `packages/kira_core.yaml` | `/config/packages/` | helpers, rest commands, announce script |
| `packages/kira_routines.yaml` | `/config/packages/` | morning / night / movie / away / cosy |
| `packages/kira_intruder.yaml` | `/config/packages/` | Frigate → bridge → spoken alert |
| `custom_sentences/en/kira.yaml` | `/config/custom_sentences/en/` | instant phrasings |
| `secrets.yaml` | `/config/secrets.yaml` | lat/long and the bridge bearer header |

Rename the entity ids in the packages to yours (`light.bedroom_ceiling`,
`climate.thermostat`, `media_player.living_room_tv`, …). A package that
references a missing entity fails to load as a whole, so delete blocks you do not
have before the first restart.

The `kira_core` package creates the four timers the skills use
(`timer.kitchen`, `timer.living_room`, `timer.bedroom`, `timer.reminders`).
For the to-do lists: `todo.shopping_list` ships with Home Assistant; add
**Settings → Devices & services → Add integration → Local To-do**, name it
`Kira Todo`, and its entity id is `todo.kira_todo`. If you give it another
name, rename the entity id or the skills will fall back to the list they find.

Then **Settings → System → Restart → Check configuration**.

## 3. Voice services (Wyoming)

Settings → Devices & services → **Add integration** → *Wyoming Protocol*, three
times, all pointing at the AI box:

| port | service | used for |
| --- | --- | --- |
| 10300 | faster-whisper | speech to text |
| 10200 | Piper | speech synthesis |
| 10400 | openWakeWord | the local "kira" wake word |

If discovery finds them automatically, accept it. If a port fails, check it from
the HA box:

```bash
printf '{"type":"describe"}\n' | nc -w 2 <ai-box> 10300
```

## 4. The conversation agent

Add integration → **OpenAI Conversation**:

- **API key**: the `KIRA_TOKEN` from your `.env`
- **Base URL**: `http://<ai-box>:8787/v1`
- **Model**: `kira`
- **Control Home Assistant**: **No control**

The last point matters. Home Assistant can expose its own device-control tools to
any OpenAI-compatible agent. Hermes already has the `homeassistant` plugin and
its `ha_*` tools, which are aware of areas, services and safety blocks. Handing a
second copy of the toolset to the same model produces duplicate service calls and
rambling tool loops.

Also check the integration's prompt options: leave the *recommended settings*
alone, and set the **maximum tokens** low (200–300). KIRA speaks two sentences.

### Why the bridge, rather than Hermes directly

Home Assistant would happily talk straight to Hermes' API server on 8642. If it
did, *every* request would be an LLM turn, including "lights off", and the lights
would depend on the GPU being awake.

The bridge sits in front and asks Home Assistant first:

1. `POST /api/conversation/process` with `agent_id: conversation.home_assistant`
2. if the answer is `action_done` or `query_answer`, return it (≈200 ms)
3. otherwise ask Hermes and return its answer

It also streams pipeline stages, the transcript and camera alerts to KIRA CORE.
That is the whole reason it exists — see `replica/architecture.md`.

## 5. The Assist pipeline

Settings → **Voice assistants** → **Add assistant**, name it `KIRA`:

- **Conversation agent**: the OpenAI entry from step 4
- **Speech-to-text**: faster-whisper
- **Text-to-speech**: Piper, voice `en_US-lessac-medium`
- **Wake word**: `kira` (from the openWakeWord service)
- **Preferred**: yes

### Her voice

KIRA's voice is Piper, running on the AI box on port 10200
(`rhasspy/wyoming-piper:2.5.4`). `PIPER_VOICE` in `.env` sets the default voice; the
server downloads it into its `/data` volume on first start and advertises the whole
Piper catalog (a voice asked for by name is downloaded on first use).

- The default is `en_US-lessac-medium`, a US English female voice at 22.05 kHz.
  Medium and high quality voices are 22.05 kHz, which is the rate the satellite
  installer plays (`aplay -r 22050`). Low quality voices are 16 kHz and would sound
  too fast and high on a satellite, so do not pick a `-low` voice.
- Listen before choosing: <https://rhasspy.github.io/piper-samples/> — for example
  `en_GB-alba-medium`, `en_GB-jenny_dioco-medium` or `en_GB-cori-high` for UK English,
  or `en_US-lessac-high` for the default voice at higher quality.
- To change it: set `PIPER_VOICE=en_GB-alba-medium` in `.env`, run
  `docker compose --env-file .env -f compose/ai-box/docker-compose.yml up -d piper`,
  and pick the same voice in the Piper text-to-speech entry of the KIRA Assist pipeline.
- Check it is up: `./scripts/healthcheck.sh` shows `piper OK tcp 10200`, and
  `printf '{"type":"describe"}\n' | nc -w 2 <ai-box> 10200` lists the voices.

Then per satellite: **Settings → Devices & services → Assist satellites** → assign
each one to an **area**. The area names are what "the kitchen" means in every
sentence KIRA resolves. Get these right before complaining about intent matching.

A satellite is a mic, a speaker and a small Linux host — a Raspberry Pi, or any
Debian/Ubuntu PC with a USB mic, which is the cheaper way to start. Name it
`kira-<room>` so the entity is `assist_satellite.kira_<room>`, matching KIRA's
defaults. Hardware, installation and the no-Pi path:
[`satellite.md`](satellite.md).

## 6. Fast sentences

`custom_sentences/en/kira.yaml` defines the phrasings HA should answer without the
model: routines, quiet hours, gaming mode, internet on/off, camera checks,
announcements. Every
one is a latency win. Add the phrasings your household actually uses and delete
the rest; a long file costs nothing but a short one is easier to trust.

Test them in **Developer Tools → Actions → conversation.process** with the HA
agent (`conversation.home_assistant`), which is the same path the bridge tries
first.

## 7. MQTT and Frigate

Settings → Add-ons → **Mosquitto broker** → Install → Start, then create a user
(`frigate`) under Settings → People → Users, with "local access only" off.

In the AI box `.env`:

```
MQTT_HOST=<ha-box-ip>
MQTT_USER=frigate
MQTT_PASSWORD=<that password>
```

Restart Frigate. It should log a connection, and `frigate/events` should appear in
MQTT Explorer (or `mosquitto_sub -v -t 'frigate/#'`).

The intruder automation listens on `frigate/events`, filters `type: new`,
`label: person`, and a zone, then calls the bridge. Tune the zones in
`config/frigate/config.yml` **and** keep the camera names in sync in `.env`
(`KIRA_CAMERAS`, `KIRA_ALERT_MAP`).

## 8. Announcements

`script.kira_announce` is the single way to speak through the house. It:

- refuses to speak during quiet hours unless `force: true` (camera alerts, alarm),
- writes a persistent notification instead when it stays quiet,
- loops over every available `assist_satellite` for `target: all`,
- respects the per-room announcement/DND booleans (`input_boolean.kira_dnd_*`).

If `announce` is missing on your HA version, check **Developer Tools → Actions**
for `assist_satellite.announce`. On older versions, replace the call in
`kira_core.yaml` with `media_player.play_media` against the satellite's speaker
entity.

## 9. Jellyfin

Settings → Add-ons → **Jellyfin** → Install, add your library. Then Settings →
Devices & services → **Add integration** → Jellyfin → the media player appears.

Two things make voice control reliable:

- Rename the media player to something KIRA can guess, and put it in
  `KIRA_MEDIA_PLAYERS` in `.env` as a JSON object keyed by room slug, for example
  `KIRA_MEDIA_PLAYERS='{"living_room":"media_player.living_room_tv"}'` (keep the
  single quotes, the same way as `KIRA_ALERT_MAP`). A comma list is not parsed.
- Create `script.kira_play_<name>` shortcuts for the handful of things you
  actually watch. `media_player.play_media` against Jellyfin is integration-
  specific and hit-and-miss for browsing; a script per favourite always works.

## 10. What "done" looks like

- `./scripts/healthcheck.sh` → core services up
- "KIRA, turn on the kitchen lights" → answered in about a second
- "KIRA, plan dinner with what's in the fridge" → answered in a few seconds,
  from Hermes
- A person at the porch → the hall satellite says something specific, and KIRA
  CORE goes red
- KIRA CORE shows live device state, the transcript, timers, and the model in
  memory
