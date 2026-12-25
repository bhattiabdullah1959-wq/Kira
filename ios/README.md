# KIRA iPhone app

SwiftUI client for the bridge's `/api/phone/*` routes. It connects over the
optional HTTPS tunnel, records questions as 16 kHz mono WAV, and plays Piper's
spoken reply.

- **Build and sideload:** [`docs/phone.md`](../docs/phone.md)
- **Project:** `project.yml` (XcodeGen); `Kira.xcodeproj` and `Kira/Info.plist`
  are generated — edit `project.yml`, not the generated files.
- **Build without a Mac:** run the **iOS unsigned build** workflow on GitHub and
  download the `Kira-unsigned-ipa` artifact.

The app has no third-party dependencies. It needs iOS 16 or newer. The shell
follows a Claude/ChatGPT layout: chats live in a side drawer, a top-bar switch
moves between **Chat** and **Talk**, and Talk mode draws the KIRA orb natively
(same particle sphere, tilted rings and states as the wall panel).
