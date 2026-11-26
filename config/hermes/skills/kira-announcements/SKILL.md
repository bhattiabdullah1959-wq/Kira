---
name: kira-announcements
description: Speak an announcement in one room or the whole house
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, announce, tts, satellites, kira]
    category: home
---

# KIRA announcements

## When to Use

"Announce that dinner's ready", "tell the kids it's bath time", "say it in the
kitchen", "wake everyone up", "is anyone home". One-way speech, not a two-way
call.

## Procedure

1. **Resolve the target satellites.** List them:
   `ha_list_entities(domain="assist_satellite")`.
   The house has `assist_satellite.kira_kitchen`, `.kira_living_room`,
   `.kira_hall`, `.kira_bedroom`, `.kira_office`. If the request names rooms, use
   those. If it names people, use their usual rooms from MEMORY.md.
2. **Say it.** One call per satellite:
   `ha_call_service(domain="assist_satellite", service="announce",
   entity_id="assist_satellite.kira_kitchen", data={"message": "Dinner's ready."})`
   The message is the sentence to be spoken — write it as speech, not as a
   description of speech.
3. **Whole house.** Loop over every satellite that is not `unavailable` and not
   muted (`input_boolean.kira_dnd_<room>` is `off`). Do not announce to the
   satellite that asked, if the asker is in the same room as the target — you
   will feed back.
4. **Quiet hours.** If `input_boolean.kira_quiet_hours` is `on`, do not announce
   unless the household explicitly said "wake everyone" or it is a camera alert.
   Offer to queue it instead.
5. **Two-way ("drop in").** You cannot open a live audio channel. If asked, say
   plainly that you can speak to a room but cannot listen back, and offer to
   announce + start a conversation on that satellite.

## Pitfalls

- **Feedback loop.** Never announce to the satellite the request came from while
  it is still in a conversation; end the turn with a short reply instead.
- **TTS prosody.** No quotes around the message, no "message:" prefix, no
  emoji. Expand abbreviations: "St." -> "Saint", "Dr." -> "Doctor".
- **Long announcements** are unlistenable. Two sentences maximum; if the text is
  longer, summarise it and offer to send it to the dashboard instead.
- **Unavailable satellites** must be reported, not retried in a loop. "The
  bedroom speaker is offline."
- **Do not use `media_player.play_media` with a TTS URL** when
  `assist_satellite.announce` exists — the announce action queues properly and
  will not cut off a timer alert.

## Verification

Check the satellite entity state after the call. Announcements do not change
state, so verify by exception: if the service call returns an error for an
entity, name that room as the one that did not hear it.
