---
name: kira-media
description: Control music, the TV and Jellyfin playback, by room
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, media, jellyfin, music, kira]
    category: home
---

# KIRA media control

## When to Use

Play, pause, skip, volume, "put something on", "play the next episode", "pause
the film", "turn the TV off", "is anything playing". Jellyfin is the library;
there is no streaming service, so "play something on Spotify" gets an honest no.

## Procedure

1. **Pick the player.** Configured players (from `KIRA_MEDIA_PLAYERS`, a JSON
   object keyed by room slug; the defaults are `living_room` →
   `media_player.living_room_tv` and `kitchen` → `media_player.kitchen_speaker`).
   List with `ha_list_entities(domain="media_player")`. Match the room named, else
   the last active player from `ha_get_state`.
2. **Transport.**
   - play/pause: `ha_call_service(domain="media_player", service="media_pause",
     entity_id=...)` / `media_play`
   - next/previous: `media_next_track`, `media_previous_track`
   - volume: `volume_set` with `{"volume_level": 0.3}` (0–1). "Volume 30" means
     0.30. Never set 1.0 unless asked.
   - TV off: `media_player.turn_off`
3. **Resume Jellyfin.** If `media_title` is present and state is `paused`, just
   `media_play`. Do not restart the film.
4. **Play a specific thing.** Jellyfin browsing is not fully exposed as a service,
   so use the household's saved shortcuts first: `script.kira_play_<name>` (one
   per favourite). If none matches, try
   `ha_call_service(domain="media_player", service="play_media",
   entity_id="media_player.jellyfin_living_room",
   data={"media_content_id": "the film title", "media_content_type": "movie"})`
   and if the player does not start within a few seconds, say you could not find
   it and offer the shortcuts by name.
5. **Music in a room** uses the same player domain. A `media_player` that is a
   speaker accepts `play_media` with a local library URL or a saved playlist.
   Multi-room grouping: `media_player.join` with `group_members` — only if the
   speakers are already grouped-capable; otherwise run them separately.
6. **Answer honestly about now-playing.** Read `media_title`, `media_artist`,
   `app_name`. One sentence: "Blade Runner, forty minutes in."

## Pitfalls

- **Volume surprises.** Always check the current `volume_level` before raising.
  If it is above 0.5 and the request is vague, set 0.3 rather than the max.
- **`play_media` is integration-specific.** A failure here is normal, not a bug in
  the house. Fall back to the saved shortcuts and say which ones exist.
- **Do not pause the TV when asked to pause the music**, and vice versa — match
  the room and the content type (`media_content_type` starts with `music` or
  `movie`/`tvshow`).
- **No catalogue.** Never offer to play something the library does not have.

## Verification

After a transport call, `ha_get_state` the player: expected `playing` or
`paused`, with the same `media_title`. If the state did not change, report the
player as unresponsive instead of repeating the call three times.
