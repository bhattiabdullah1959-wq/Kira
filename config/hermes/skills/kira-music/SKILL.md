---
name: kira-music
description: Play music through the KIRA router — YouTube, then radio, then the local library
version: 1.0.0
metadata:
  hermes:
    tags: [music, youtube, jellyfin, kira]
    category: home
---

# KIRA music

## When to Use

"Play some jazz", "put on the album I added", "play that song from earlier",
"what am I listening to". Transport controls (pause, skip, volume) belong to
`kira-media`; this skill chooses *what* plays.

## Procedure

1. **Always route through the bridge.** It owns source order, the 3-second
   timeout, the fallback and the play log:

   ```
   POST http://kira-bridge:8787/api/music/play
   Authorization: Bearer $KIRA_TOKEN
   Content-Type: application/json

   {"query": "jazz", "room": "living room"}
   ```

2. **Report the source, once.** The response carries `source` and `badge`
   (`YOUTUBE`, `RADIO`, `LOCAL`). Say "Playing on YouTube" only when the badge
   changes or the user asks. A silent fallback from YouTube to radio is normal:
   mention it only as "radio instead", never as an apology.

3. **If all online sources fail**, the bridge answers with `source: "local"` and
   a note. Say it plainly: "Online sources are unreachable, so this is from your
   library." If the local library has no match either, say nothing is playing.

4. **Offline.** With the gate closed the bridge goes straight to local; it never
   tries the internet. Do not attempt a direct YouTube call yourself.

## Rules

- Stream only. Never download, rip or convert a track, and never suggest a tool
  that does. If asked, explain that KIRA plays and links to stores, and the
  household buys or rips.
- "Add this to my wanted list" is `kira-library`, not this skill.
- One source per request, no autoplay chains, no queue building in this version.
