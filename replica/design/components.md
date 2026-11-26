# KIRA CORE components

The system behind the panel: roles, scale, states and behaviour. Values live in
`tokens.json` (the readable form) and `kira-core/src/theme/tokens.css` (what the
app loads); Tailwind maps the token names so components never hold a hex value.
One checker covers both: `python3 scripts/contrast.py [tokens.json]`.

There are no reference screenshots to measure, because the original is
voice-first. What follows is therefore derived from the working panel and then
formalised — the reverse of the usual order, and the reason the panel was built
before this file existed.

Status legend: **built** (in `app.css`, rendered on the panel), **styled** (CSS
primitive added, not yet wired to data — the build stage wires it), **spec** (not
written yet).

## Foundations

| role | token | value | used for |
| --- | --- | --- | --- |
| page | `void` | `#04070d` | background, overlay scrim |
| surface | `panel` | `#09121b` | glass panel fill, sheet fill |
| surface-raised | `chip-surface` | `#0b1520` | chips, log rows, table stripes |
| border | `edge` | `#287a91` | panel edges, control outlines |
| border-strong | `ghost` | `#4f677a` | input outlines, decorative rules |
| text | `ink` | `#e2f4ff` | primary text |
| text-muted | `dim` | `#94acbe` | labels, meta, secondary lines |
| accent | `core` | `#38f6ff` | focus, active tab, orb, ONLINE |
| on-accent | `void` | `#04070d` | text on a filled cyan surface |
| danger | `alert` | `#ff4752` | unknown person, errors |
| warning | `warn` | `#ffbe5c` | degraded, OFFLINE – LOCAL MODE, `bought` |
| success | `good` | `#54ffb2` | healthy, on, `added` |

Type: Orbitron (display, headings and the clock), Rajdhani (body), JetBrains Mono
(labels, numbers, chips). Scale 11 / 13 / 15 / 18 / 28 / 48 with tracking 0.18em
on uppercase labels and 0.32em on the wordmark. Numerals are always tabular.

Space: 4, 8, 12, 16, 20, 28, 32, 48. Panel padding 16, grid gap 12, radius 2
(sharp on purpose), control heights 32 / 40 / 48, chip height 24.

Motion: 120 ms for state, 240 ms for layout, 640 ms for reveals, 4.8 s orb
breathe. Everything animating opacity/transform only; `prefers-reduced-motion`
and `data-power="low"` zero the decorative loops in CSS, not in TypeScript.

---

## Panel — built

```
Panel
  variants  default, orb (spans two rows at ≥1180px), alert (red edge + glow)
  states    idle, hover (corner brackets grow), focus-within (same), alert
  tokens    bg panel/72, border edge/35, radius 2, shadow panel, pad 16
  a11y      <section aria-labelledby>; heading is a real h2; scroll body is
            tabbable with role=region and a name (fixed after axe B07)
  used on   C01–C08, C10–C13
```

## Orb / wake indicator — built

```
Orb
  states    idle (slow breathe), wake (rings expand), listening (level-driven),
            thinking (fast spin), speaking (waveform), alert (red)
  tokens    core (idle..speaking), alert (alert), ring opacity 0.28–0.55
  a11y      canvas aria-hidden; the state is also text in #orb-state-value
            ("idle", "listening", …) so it is never colour-only
  fallback  CSS ring when WebGL is unavailable (browser check, not a feature flag)
  used on   C02, and the alert state on C05
```

## Answer / transcript line — built

```
TranscriptLine
  variants  user, kira, system(error)
  states    settled, streaming (caret), degraded (LOCAL KNOWLEDGE), sourced
  tokens    user: dim; kira: ink; role label: mono xs core (kira) / dim (user)
  a11y      role=log aria-live=polite on the container; each line has a
            visually-hidden "KIRA said" / "You said" prefix
  used on   C03
```

Provenance is part of the line, not a tooltip: source hostnames (max 3, then
"+2 more") under a KIRA answer that used the web, or the literal chip
`LOCAL KNOWLEDGE` when it answered from memory.

## Connectivity chip (C10) — styled

```
ConnectivityChip
  variants  online, offline-auto, offline-manual
  states    steady; offline-manual is a control (toggle) as well as a status
  tokens    online: core text + core/55 border; offline: warn text + warn/55 border;
            chip base: chip-surface, radius 2, height 24, mono 11px, 0.06em
  copy      "ONLINE" / "OFFLINE – LOCAL MODE" / "OFFLINE – MANUAL"
  a11y      role=status on the read-only form, aria-live=polite, so a change is
            announced once; the manual form is a <button aria-pressed>
  used on   C10, top strip
```

## Source badge (C12) — styled

```
SourceBadge
  variants  youtube, radio, podcast, local
  states    steady, fallback (adds a "fallback" note next to it for 8 s)
  tokens    all variants share the chip surface; the *label* carries identity
            (YOUTUBE / RADIO / LOCAL). Colour is not used for source identity —
            red would read as an error and clash with the alert role
  a11y      text label is the accessible name; the badge is not an icon
  used on   C08 now-playing, C12 in the player panel
```

## Status chip (C13) — styled

```
StatusChip
  variants  wanted (dim), bought (warn), added (good)
  states    static; `added` may pulse once on transition
  tokens    chip base + coloured text and 45% border of the same hue
  a11y      the word is the status ("wanted"), never a bare dot; a row's chip is
            included in the row's accessible name
  used on   C13
```

## Confirmation sheet (C11) — styled

```
ConfirmationSheet
  variants  social write (single action), destructive (delete/remove)
  states    awaiting, confirmed, declined, timed out, voided (social off/guest)
  tokens    overlay void/72 + backdrop blur 2px; panel surface; border edge;
            primary "Confirm" core text on core/12 fill; "Cancel" ghost
  layout    max-width 480; title mono xs; the exact payload in ink md, quoted;
            service and target on one dim line; actions right-aligned, 40px tall
  motion    sheet 240ms in; no bounce
  a11y      role=alertdialog aria-modal=true, labelled by the title, focus moves
            to Confirm, Esc cancels, focus returns to the trigger; the 60 s
            countdown is text, not only a ring; timeout = declined and says so
  copy      "Send this DM to Sam: 'running late'. Confirm?" — never "Are you sure?"
  used on   C11
```

## Toast (C13) — styled

```
Toast
  variants  imported ("Added <track> to your library"), rejected ("Skipped one
            file: not readable"), neutral (fallback notice)
  states    enter, visible 6 s, exit; stacking max 3
  tokens    chip-surface, border edge/50, left border 2px good (imported) or
            warn (rejected); mono xs label + ink sm body
  layout    bottom-left above the composer, never over it, pointer-events auto
            on the dismiss only
  a11y      role=status aria-live=polite; dismiss button has a real label
  used on   C13, C12
```

## Button — built

```
Button
  variants  primary (cyan text, cyan/12 fill), secondary (ghost outline),
            ghost (text only), danger (alert text/outline)
  sizes     sm 32, md 40, lg 48
  states    default, hover (fill 18%), active (fill 26%), focus-visible (2px core
            ring, offset 2), disabled (40% opacity, no glow), loading (label kept)
  tokens    radius 2, mono xs uppercase 0.08em
  a11y      real <button type=button>; never a div; loading keeps the accessible
            name; icon-only buttons require an aria-label
  used on   C03, C04, C08, C11, C13
```

## Toggle (device switch) — built

```
Toggle
  sizes     md 46×24
  states    off, on, unavailable (40%), focus-visible, pending (service call in
            flight: 60% and no second click)
  tokens    track ghost/40 off, core/85 on; knob void; radius 2
  a11y      <button aria-pressed>; accessible name is "<device>, on|off" and the
            visible state is aria-hidden — this is what fixed axe B04/B05
  used on   C04
```

## Tab / room group — built

```
Tabs
  variants  room tabs, content tabs (e.g. wanted/all)
  states    selected, unselected, focus-visible, overflow (wraps, never scrolls
            horizontally on a phone)
  tokens    selected: core text + core/60 underline; unselected: dim
  a11y      role=tablist/tab, aria-selected, arrow-key navigation, 32px min height
  used on   C04, C13
```

## Device row / list row / timer row — built

```
Row
  variants  device (name + meta + toggle), timer (name + countdown), list item
            (text + check), action-log row (service + kind + state + time)
  states    default, hover (chip-surface), unavailable, done, rejected
  tokens    name ink sm, meta dim xs mono, countdown tabular
  a11y      rows are not clickable containers; the control inside carries the
            action and its own label
  used on   C04, C08, C11, C13
```

## Camera tile — built

```
CameraTile
  variants  live frame, no-signal, detection (boxes), alert
  states    loading, live, no-signal, stale (age > 2 min shown in dim), alert
  tokens    border edge/40; alert: alert/90 + glow-alert; no-signal: diagonal
            hatch at core/4 + "NO SIGNAL" in dim
  a11y      img alt names the camera; the alert state is also text in the tile
            label; never a silent colour change
  used on   C05
```

## Alert dialog — built

```
AlertDialog
  variants  intruder, system
  states    open, dismissed (Esc, button, 30 s auto)
  tokens    panel surface, alert border 1px + alert glow, title mono 18 alert
  a11y      role=alertdialog, aria-modal, labelled by the title, focus trapped,
            Esc closes, opened by a real event not a timer
  used on   C05
```

## Composer / text input — built

```
Composer
  variants  idle, focused, sending, disabled (bridge down)
  states    placeholder "Ask KIRA — type a command, or press / to focus"
  tokens    input bg panel, border ghost/60, focus border core + ring; height 56
  a11y      <form> with a labelled input (label is visually hidden but present);
            "/" focuses it from anywhere except an input; Enter sends; status line
            is aria-live
  used on   C03
```

## Service dot — built

```
ServiceDot
  variants  good, warn, bad, idle
  tokens    8px, 2px halo, pulse only for `bad`
  a11y      paired with the service name and a state word ("Hermes  online"), so
            the dot is decorative; aria-hidden
  used on   C06, C07
```

## Empty state — built

```
EmptyState
  tokens    mono xs dim, one sentence, no illustration, no emoji
  copy      written per panel: "No timers. Say 'set a timer for ten minutes'."
  a11y      real text, not a CSS content property
  used on   C03–C08, C11–C13
```

---

## Rules that keep the system honest

1. No component holds a hex value; if a colour is missing, add a token first.
2. Colour never carries meaning alone — every state also has a word.
3. The alert hue is reserved for danger. Source identity and status use text.
4. Focus is always visible, 2px, and never removed.
5. Animation is opacity/transform only, and dies under reduced-motion or low power.
6. Hit targets are 32px minimum, 40px for anything on a wall tablet.
7. Numbers are tabular; times are monospaced; labels are uppercase mono.

## What is built where

- **built:** panel, orb, transcript line, button, toggle, tabs, rows, camera tile,
  alert dialog, composer, service dot, empty state, chips (base).
- **styled (build stage wires them):** connectivity chip, source badge, status
  chip, confirmation sheet, toast, action-log row.
- **not started:** the social player panel inside C11; YouTube thumbnails are
  deliberately absent until the build stage decides whether to cache them locally.
