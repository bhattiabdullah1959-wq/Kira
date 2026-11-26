# Brand

**Decision in one line:** KIRA stays the name of this private, self-hosted repo.
The screening below found an existing local voice assistant, a commercial AI
assistant and a Home Assistant integration already using it, so **KIRA is not
cleared for a public launch**. The rest of the identity — mark, palette, voice —
is original to this repo.

## 1. The name

### Twenty candidates

| style | candidates | cut |
| --- | --- | --- |
| descriptive | Hearthvoice, Housevoice, Roomwise, Homewire | long, generic or already an app |
| compound | Hearthkey, Roomlink, Lightwise | taken, generic, or too narrow |
| invented | **KIRA**, Vela, Orin, Tala, Sable | only KIRA is the working name |
| metaphor | Hearth, Lantern, Anchor, Ember, Kettle | all in use by other products |
| verb | Hark, Tend, Keep | weak, hard to spell, or taken |

Cut to five: **KIRA, Hearthkey, Roomwise, Tala, Lantern**. The other fifteen
failed for the reasons in the table — mostly existing products in the same or an
adjacent category, or a name too generic to protect.

### Checks, run 2026-11-25

| check | KIRA | Hearthkey | Roomwise | Tala | Lantern |
| --- | --- | --- | --- | --- | --- |
| US trademark | not run ¹ | not run ¹ | not run ¹ | not run ¹ | not run ¹ |
| EU trademark | not run ¹ | not run ¹ | not run ¹ | not run ¹ | not run ¹ |
| Canada | not run ¹ | not run ¹ | not run ¹ | not run ¹ | not run ¹ |
| WIPO global | not run ¹ | not run ¹ | not run ¹ | not run ¹ | not run ¹ |
| domain | kira.com registered (RDAP) | hearthkey.com registered (RDAP) | roomwise.com registered (RDAP) | tala.com registered (RDAP) | lantern.com registered (RDAP) |
| App Store | "Kira - Personal ChatBot" (AI assistant) | no exact app; "Hearthstone" and others | "Roomwise: AI Home Design" | "Tala: AAC app for Non-speakers" | "Lantern: Fast, Secure VPN" |
| Play / web | "Kira AI" on Play; kira-gilt desktop voice assistant; Keene "Kira" IR integration in Home Assistant | hearthkey.app (door-code product, Air & Ember LLC); USPTO serial 99758405 for "HEARTHKEY…" | several Roomwise repos and home-design apps | "Tala – Group Chat", terrastruct/TALA | getlantern/lantern, a VPN with the same name |
| handles | not run ² | not run ² | not run ² | not run ² | not run ² |
| GitHub | krafton-ai/KIRA, tesselode/kira, and maricusik/kira — a **local voice assistant** | two small repos | five repos | terrastruct/TALA | getlantern/lantern |

¹ USPTO TESS/TSDR, EUIPO eSearch and WIPO are interactive, JavaScript or
account-gated and were not queryable from this workspace. **These are screening
checks, not legal clearance.** A trademark lawyer must run the classes 9 and 42
search before any money is spent on a public name.

² X, Instagram and TikTok require a signed-in session. GitHub was checked by
search before its unauthenticated rate limit was reached.

### What the checks mean

- **KIRA fails the public test.** `maricusik/kira` is literally "Kira — local
  voice assistant for macOS"; kira-gilt is a privacy-first desktop assistant;
  Kira AI is an AI assistant on Play; and Home Assistant already has a `kira`
  integration for Keene IR hardware. A public launch would be confusing in the
  exact category.
- **Hearthkey fails too.** `hearthkey.app` is a live door-code product and there
  is a pending USPTO filing for the word.
- **Roomwise** is an App Store home-design app. **Tala** is an AAC speech app.
  **Lantern** is a well-known VPN.

For a **private LAN install** none of this matters: the repo is not sold, there
is no store listing, and no one has to distinguish it from another product. Keep
KIRA there. If this is ever published, commission a fresh naming round with a
proper trademark search; do not reuse KIRA, and do not reuse the four fallbacks.

## 2. Palette

One file: `kira-core/src/theme/tokens.css`. Nothing else hard-codes a colour
except the orb's three.js state table and the favicon, both listed below.

| token | hex | role | contrast on void |
| --- | --- | --- | --- |
| void | `#04070d` | page | — |
| panel | `#09121b` | glass fill | — |
| ink | `#e2f4ff` | primary text | 17.9:1 |
| dim | `#94acbe` | secondary text | 8.6:1 |
| ghost | `#4f677a` | rules, grid, brackets (never body text) | 3.2:1 |
| core | `#38f6ff` | orb, accents, focus ring | 15.2:1 |
| edge | `#287a91` | panel borders | 3.8:1 |
| alert | `#ff4752` | unknown person, errors | 6.0:1 |
| warn | `#ffbe5c` | degraded service | 12.3:1 |
| good | `#54ffb2` | healthy, on | 15.7:1 |
| chip surface | `#0b1520` | raised rows and chips | — |

`python3 scripts/contrast.py replica/design/tokens.json` checks 19 pairs and all
pass WCAG AA (body text 4.5:1, UI edges 3.0:1). The original's blues
(`#00caff`, `#1fb6ff`, `#232f3e`) appear nowhere; `brand.json` lists them so the
sweep catches a regression.

**Known deviation, stated rather than hidden.** The brand skill asks for a
primary hue in a different family from the original's. The brief for this panel
asked for cyan/electric-blue, and the whole HUD — orb, grid, glow, brackets —
was designed and approved in that hue. KIRA's `#38f6ff` is therefore in the same
cyan family as the original's `#00caff`. The differentiation is the mark, the
near-black ground, the sharp brackets, the particle orb and the motion, not the
hue. If this ever becomes a public product, change the accent hue first; for a
private wall panel the brief wins. This is the one brand rule this repo does not
satisfy.

## 3. Logo brief

- **Idea:** an open doorway with a node inside it — the house is yours, the core
  is local. It is a control surface, not a listening ring.
- **Mark type:** symbol plus wordmark. Wordmark is `KIRA` in Orbitron, wide
  tracking; symbol is two square brackets around one solid node.
- **The favicon is the symbol**, drawn in `kira-core/public/favicon.svg`:
  `[ • ]`, not a ring, not a spiral, not a speech bubble. It is legible at 16px
  because it is three shapes and one colour.
- **Deliverables:** SVG symbol and lockup; app icon 1024×1024 PNG with no
  transparency; favicon set (16, 32, 48, 180, 512); social image 1200×630;
  monochrome and one-colour versions.
- **Must not resemble the original's mark:** no ring, no cut circle, no blue
  gradient, no spiral, no letterform that imitates it. Put the original's logo
  and the drafts side by side at 16px before choosing.
- **Do not use** the orb as the logo. It is a live state display, not a static
  mark; screenshotting it produces a different image every time.

## 4. Voice

**Plain, warm, exact.**

- **Plain, not blunt.** Short sentences, no jargon; still say please and sorry
  when a person is waiting.
- **Warm, not chatty.** A dry line is fine; a monologue is not. Never fill a
  silence with an offer.
- **Exact, not robotic.** Say the room, the number and what changed. Do not read
  IDs or service names aloud.

Five do / don't pairs:

| do | don't |
| --- | --- |
| "Kitchen lights off." | "I'll go ahead and turn those off for you now." |
| "The bedroom satellite is offline." | "Hmm, something went wrong, please try again later." |
| "Timer, ten minutes." | "I have set a timer for 600 seconds." |
| "I'm offline, so I can't check that." | A confident guess with no source. |
| "Someone is at the front door." | "An intruder has been detected." |

### Ten strings, rewritten

| where | before | after |
| --- | --- | --- |
| header | `local assistant · no cloud` | `local voice · no cloud` |
| composer placeholder | `type a command, or press / to focus` | `say it, or type it` |
| after sending | `Sent to KIRA.` | `KIRA has it.` |
| no answer | `No answer. Check the bridge log.` | `No answer. The bridge log has the reason.` |
| HA refusal | `Home Assistant did not accept that command.` | `Home Assistant refused that command. Nothing changed.` |
| empty room | `No devices in this room.` | `No devices in this room yet.` |
| no scenes | `No scenes configured.` | `No scenes set up yet.` |
| no timers | `No timers or lists. Say …` | `No timers or lists yet. Say …` |
| first run | `Nothing said yet. Say “KIRA” near a satellite, or type below.` | `Nothing said yet. Say “KIRA”, or type below.` |
| no media | `No media players.` | `No media players yet.` |

The two "Bridge not reachable" strings were left alone because the live-layer
tests assert them (`L-N1`–`L-N3`); their tone already matches.

## 5. Sweep

```bash
python3 replica/sweep.py . --config replica/brand.json
```

`brand.json` holds the names, domains and brand blues to catch.

| result | where |
| --- | --- |
| 0 name hits | code, config, compose files, docs, skills, scripts, YAML, README |
| 0 domain hits | nothing links to the original's endpoints |
| 0 colour hits | none of the original's blues anywhere |
| 0 filename hits | no file or folder is named after it |

The README sentence that used to name the original was reworded during this
stage: "a commercial cloud assistant … used as a feature reference only". The
repo still says what it is without borrowing the name.

## 6. Before publishing (not done here)

1. **Do not publish under KIRA.** Commission a new name and a proper trademark
   search in classes 9 and 42; the screening above is not clearance.
2. Change the accent hue away from cyan, per the deviation in section 2.
3. Register the name's domain and handles only after the search comes back.
4. No app-store listing, no icons and no screenshots of the original anywhere.
5. Keep "no account, no ads, no subscription" in the listing only when the
   fixes in `replica/fixes.md` are merged and tested — today they are planned,
   not shipped.
