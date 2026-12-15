---
name: kira-routines
description: Run, chain and create multi-step household routines by voice
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, routines, scripts, scenes, kira]
    category: home
---

# KIRA routines

## When to Use

"Good morning", "movie night", "we're going out", "bedtime", "make the house
cosy", or any request that touches three or more things at once. Also: "do that
thing you did last night", "every weekday at seven do this".

A single device action is not a routine — use the built-in intents for those.

## Procedure

1. **Look for an existing script first.** These ship with the repo
   (`config/homeassistant/packages/kira_routines.yaml`):
   - `script.kira_morning` — lights up slowly, heating to weekday setpoint,
     weather read out
   - `script.kira_good_night` — downstairs lights off, TV off, heating to 17,
     quiet hours on, bedroom light fades out. No locks or alarm arming.
   - `script.kira_movie_night` — living room to 15%, TV and Jellyfin on, blinds
     down
   - `script.kira_away` — downstairs lights off, heating to 16, TV off. It does
     not change quiet hours, so camera alerts can still speak; cameras are
     always monitored by Frigate.
   - `script.kira_cosy` — warm white, low brightness, no music
   Call it: `ha_call_service(domain="script", service="turn_on",
   entity_id="script.kira_movie_night")` or `script.kira_movie_night` directly.
2. **Chaining ad hoc requests.** If no script fits but the request is clearly a
   sequence ("lights down and play jazz in the kitchen"), do the steps in order
   with `ha_call_service`, then summarise in one sentence. Maximum four steps;
   beyond that, offer to save it as a routine.
3. **Saving a new routine.** Home Assistant scripts are YAML in
   `packages/kira_routines.yaml`. You cannot edit that file from a satellite
   turn, so:
   - reply with the name and the steps in one short sentence,
   - write the intended steps into MEMORY.md under "routine drafts",
   - tell the household it needs one line added in Home Assistant to become
     permanent. Do not pretend it is saved.
4. **Scheduling.** "Every weekday at seven" belongs in an automation, not a
   script. Create nothing silently: confirm the trigger and the first action,
   then note it as a draft the same way.
5. **Confirm the risky steps.** Arming the alarm, locking doors, turning off
   heating: ask, wait for yes, then run the script.

## Pitfalls

- **Scripts that take a target.** `script.kira_morning` ignores `target`; do not
  pass one and expect a different room.
- **Calling `script.turn_on` on a script that is already running** starts a
  second run. For routines that move covers or ramp lights, that looks broken.
  Check `ha_get_state("script.kira_morning")` for `on` first.
- **Scenes are snapshots, not routines.** "Movie night" is a script because it
  also switches the TV; a `scene.*` only sets states. Prefer the script.
- **Do not list every device you touched.** One sentence: "Movie night. Lights
  low, TV on."

## Verification

After a run, check the two or three entities the routine is *for*
(`ha_get_state` on the living room light and the media player). Report a partial
failure honestly: "Lights are down, but the TV did not answer."
