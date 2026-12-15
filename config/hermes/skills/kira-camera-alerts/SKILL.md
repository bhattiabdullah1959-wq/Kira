---
name: kira-camera-alerts
description: Explain camera events, check a camera, and speak to a visitor
version: 1.0.0
metadata:
  hermes:
    tags: [homeassistant, frigate, cameras, security, kira]
    category: home
---

# KIRA camera alerts

## When to Use

"Who's at the door", "was there anyone on the drive", "check the front camera",
"what did you see last night", "tell them I'm coming". The automatic path
(Frigate person event -> Home Assistant -> KIRA bridge -> vision model ->
announcement) runs without you; you handle the follow-up questions and the
on-demand checks.

## Procedure

1. **Read the recent events.** The bridge records every described event at
   `GET http://kira-bridge:8787/api/cameras/events` (the bridge container on
   the compose network). If you have no HTTP tool, ask Home Assistant instead:
   `ha_get_state("sensor.kira_last_camera_event")` — the intruder automation
   keeps it updated with camera, time and description.
2. **On-demand check.** Run the snapshot + describe script:
   `ha_call_service(domain="script", service="kira_check_camera",
   entity_id="script.kira_check_camera", data={"camera": "front_door"})`
   It sends the camera's latest frame to the bridge, and the bridge answers
   with a description. The script stores the answer in
   `sensor.kira_last_camera_event`; read it back after a few seconds and speak
   the short version.
3. **Answer from evidence only.** If the latest event is older than the question
   ("anyone tonight"), say the timestamp: "Last person on the drive was at
   twenty past nine." Never invent a description you did not receive.
4. **When a person is at the door, speak to them.** Only on request, or by the
   intruder automation:
   `ha_call_service(domain="assist_satellite", service="announce",
   entity_id="assist_satellite.kira_hall",
   data={"message": "Someone's on their way to the door."})`
   You cannot hear them back. Do not claim a conversation.
5. **Quiet hours (23:00–07:00).** Speak only for a person inside the porch/drive
   zone, not for a car passing. Otherwise record the event and stay silent.

## Pitfalls

- **A person is not an intruder.** Say "someone at the front door" first. Only
  after the household tells you the person is unexpected should you escalate.
- **Face recognition is not on.** The vision model describes clothing, build,
  what they are carrying, and whether they look like a delivery driver. It does
  not identify people, and you must not pretend it does.
- **Night frames** are infrared and monochrome; descriptions get vaguer. Say so
  instead of guessing ("it's dark, I can see a figure at the porch").
- **Never describe a person's race, age estimate, or anything that reads as
  profiling.** Describe clothing, position, and actions only.
- **Do not narrate every car.** The driveway sees the road; that is why the
  Frigate zone exists. Respect it.

## Verification

After a check, confirm the sensor changed (`ha_get_state("sensor.kira_last_camera_event")`
timestamp newer than the request) before you report what you saw. If the camera
is `unavailable`, say the camera is offline rather than that nobody is there.
