# Bugs

The rule from the diff stage: a severity-1 or severity-2 bug open means the clone
is not finished. Everything found here is fixed and re-checked; the "unverified"
section is not a bug list, it is a list of things no test here could reach.

| id | sev | where | symptom | cause | fix |
| --- | --- | --- | --- | --- | --- |
| B01 | 2 | panel, core | A huge flat cyan ring was drawn over the WebGL orb | `.orb-fallback { display: grid }` overrode the `hidden` attribute, so the CSS orb showed on top of the canvas | one base rule: `[hidden] { display: none !important }` |
| B02 | 3 | panel, core | Orb was a small ball floating in the top third of a very tall panel | the renderer's parent div had no box, so `height: 100%` on the canvas resolved against an auto height | `#orb-canvas { position: absolute; inset: 0 }` |
| B03 | 2 | panel, core | After B02 the orb overfilled and the rings clipped at the panel edges | scale was computed from panel height, but on a tall narrow panel the width is the constraint | scale from the smaller of the two projected visible extents against the outer ring radius |
| B04 | 3 | panel, house | Toggle showed "ff"/"n" — the On/Off text was clipped inside a 46px switch | visible text inside the switch track | switch is visual only; the accessible name carries device + state (`"Bedroom ceiling, off"`) |
| B05 | 3 | panel, house | axe `label-content-name-mismatch` on all 10 device toggles | `aria-label="Bedroom ceiling"` while the visible text said "On" | the accessible name now contains the visible state, no contradiction |
| B06 | 3 | panel, house | axe `aria-prohibited-attr` on the shortcut groups | `aria-label` on a plain `div` (no role) | `role="group"` on scenes and Jellyfin shortcuts |
| B07 | 3 | panel, timers | axe `scrollable-region-focusable` | the list scrolls but could not be reached by keyboard | `tabindex="0"` and `role="region"` with a name |
| B08 | 3 | panel, media | axe `label-content-name-mismatch` on the volume buttons | visible "Vol −" vs `aria-label="Volume down"` | visible text is now "Vol down" / "Vol up"; the label was redundant |
| B09 | 3 | panel, cameras | Broken-image icon and alt text inside both camera tiles in mock mode | `img` with no source, and `hidden` was overridden (same root cause as B01) | tiles carry a `camera--nosignal` state and say NO SIGNAL |
| B10 | 3 | panel, strip | Phone header broke "KIRA CORE" and the tagline across three lines | no nowrap, and the tagline competed for the row | wordmark `nowrap`, tagline hidden under 560px, smaller clock |
| B11 | 4 | panel, strip | Weather read "partlycloudy 11°C" | HA stores weather states as one word | display map for the common states |
| B12 | 2 | bridge | The panel showed every service "online" while nothing was running | early status code returned static booleans | checks are real (`/proc`, sysfs, `/api/ps`, Wyoming `describe`, HA states) and unknown is `null`, not `false` — fixed during the build, before the panel existed |
| B13 | 3 | panel, library | With no bridge, the panel said "Nothing wanted yet" and left Scan enabled — a confident empty state for unknown data | `refreshLibrary` treated a failed request as a successful empty list | unreachable is its own state: "Bridge not reachable — no wanted list to show.", Scan disabled |
| B14 | 3 | panel, social | With no bridge, Social showed "off" as if the kill switch had been read | failure path fell through to the off rendering | shows `unknown` and a warning chip; controls stay visible but disabled, so the panel never looks like it lost its switch |
| B15 | 3 | panel, net chip | With no bridge, the chip said `OFFLINE` — a measurement that never happened | `up` defaulted to false when the snapshot was missing | `NET —` with "Internet gate: the bridge is not reachable"; unknown is not offline |
| B16 | 3 | panel, social | Chip read `on · read only` while a service had writes enabled and a write was pending | label was hardcoded from the kill switch alone; the API returns SQLite `0/1`, so a `=== false` check also missed it | compares `Boolean(read_only)` across enabled services; reads `on · writes need a yes` |
| B17 | 4 | panel, library | Rows already BOUGHT or INSTALLED still offered a "Bought" button | hide rule only covered `added` | only `wanted` rows offer the purchase-confirmation action |

Re-check (2026-11-25, seeded bridge through the dev proxy): axe WCAG 2.1 AA zero
violations, zero console errors and zero 4xx/5xx on a fresh load at 1440×900 and
432 css px, no horizontal overflow, orb inside the stage, toggles `aria-pressed`
round-trip, typed command reaches the router and the orb reaches `speaking`, alert
dialog opens with the vision description and the orb reaches `alert`.
Layer panels: 5 real wanted rows, 7 social log rows, pending confirmation sheet,
UI decline → `Not done: declined`, kill-switch round-trip, empty drop folder toast.

## To check (seen once, not reproduced)

- A single `Failed to load resource: 503` console line appeared after several
  hours of browser reconnects, with no matching `/api/*` failure in the network
  log. A fresh load of the same build produced zero console errors and zero
  4xx/5xx, so this is not filed as a bug; if it returns, capture the failing URL
  from the network panel first.

## Unverified (needs hardware, not a bug list)

- Wake model hit/false-positive rate in a real room.
- Latency p95 for built-in intents.
- Whisper on household and room names.
- Barge-in and follow-up on a real satellite.
- Ollama throughput at 64k context on the RX 7600.
- Vision quality day/night on the actual cameras.
- Frigate zones and the MQTT → HA → bridge chain.
- HA YAML against real entity ids.
- `assist_satellite.announce` on the installed HA version.
- Zigbee mesh after pairing; Jellyfin per client.
- Panel frame rate on the wall tablet, and burn-in over weeks.
