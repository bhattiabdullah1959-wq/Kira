---
name: kira-timers
description: Set, list, extend and cancel household timers, alarms and reminders
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, timers, alarms, reminders, kira]
    category: home
---

# KIRA timers, alarms and reminders

## When to Use

Any request with a duration, a clock time, or the words timer, alarm, remind,
wake me, in ten minutes, at seven.

Simple "set a ten minute timer" is normally handled by Home Assistant's built-in
intent before it reaches you. You are here for the rest: timers with names,
several at once, repeating alarms, reminders tied to a thing ("remind me to take
the bins out at eight"), and anything that has to be cancelled by description.

## Procedure

1. **Find the target satellite** so the alert rings in the right room. The
   request usually names it ("kitchen timer"), otherwise use the satellite the
   message came from (`satellite_id` in context).
2. **Pick the entity.** One `timer.*` helper per room plus named ones:
   `timer.kitchen`, `timer.living_room`, `timer.bedroom`, `timer.reminders`.
   List them with
   `ha_list_entities(domain="timer")` if you are unsure — never invent one.
3. **Start it.**
   `ha_call_service(domain="timer", service="start", entity_id="timer.kitchen",
   data={"duration": "00:10:00"})`
   Duration format is `HH:MM:SS`. Ten minutes is `00:10:00`; ninety seconds is
   `00:01:30`; two hours is `02:00:00`.
4. **Name it** by writing the label into the timer's area/helper name only if
   the household already does that. Otherwise say what it is in the answer:
   "Timer, ten minutes, kitchen."
5. **Cancel or extend.**
   - cancel: `ha_call_service(domain="timer", service="cancel", entity_id=...)`
   - add time: `timer.start` again with the *remaining* time plus the extension.
     Read `timer.finished_at` from `ha_get_state` first; if the timer is idle,
     say so rather than starting a new one by accident.
   - "cancel all timers": `ha_call_service(domain="timer", service="cancel",
     entity_id="all")` — only after the household confirms.
6. **Alarms** are not timers: they are `input_datetime.kira_alarm_*` plus the
   automation `automation.kira_wake_alarm`, which plays the wake script on the
   bedroom satellite. To set one:
   `ha_call_service(domain="input_datetime", service="set_datetime",
   entity_id="input_datetime.kira_alarm_weekday", data={"time": "07:00:00"})`
   then enable `input_boolean.kira_alarm_enabled`. The weekday helper rings
   Monday-Friday (`input_datetime.kira_alarm_weekday`); the weekend helper
   rings Saturday-Sunday (`input_datetime.kira_alarm_weekend`). Ask which one
   if the household does not say.
7. **Reminders** with a thing attached: add the item to `todo.kira_todo` (the
   list from the kira-lists skill) and start `timer.reminders` for the time.
   Say both facts back: "Reminder at eight — bins."

## Pitfalls

- **Do not answer with the raw duration format.** "00:10:00" is unlistenable.
- **Do not start a second timer on a busy helper.** `timer.start` on a running
  timer replaces it silently. Check state first if the room already has one.
- **Midnight.** "At seven" after 20:00 means tomorrow 07:00 unless they say
  tonight. Say which one you chose.
- **The timer helper must exist.** If `ha_list_entities` shows no timer for that
  room, tell them which rooms do have one and offer to use the nearest.
- **Never cancel all timers without a yes.** Cooking depends on them.

## Verification

After starting, `ha_get_state` the timer and confirm the state is `active` and
`finishes_at` is roughly now plus the duration. If it is `idle`, the helper is
disabled or the duration was rejected — say that instead of claiming success.
