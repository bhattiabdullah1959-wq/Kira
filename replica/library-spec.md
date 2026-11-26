# Spec: wanted list, library growth, legal sourcing

Status: **requirements captured, not built.** Scope added to recon; the architect
turns this into a service, the build stage implements it, the test stage proves it.

---

## 0. The one decision that had to be made

The brief says: *"she downloads it from Spotify using spotisaver or a similar tool."*
That route is **not built**, for three independent reasons, any one of which is
enough:

1. **Spotify's terms forbid it.** Premium offline files are encrypted caches, not
   portable audio. Spotify's own community answer calls third-party downloaders
   "against Spotify's terms of use". The Developer Terms forbid copying content.
2. **These tools do not download from Spotify anyway.** spotDL's README: *"finds
   songs from Spotify playlists on YouTube and downloads them."* Spotisaver's own
   page: *"Spotisaver does not download, rip, record, or access audio from Spotify"*
   — it matches audio from "independent external sources". So the audio comes from
   YouTube, and ripping YouTube breaches YouTube's terms instead.
3. **It contradicts a rule already in this repo:** *"Stream only. Never download,
   convert or record streaming audio, and never build features that do."*

The heading of the request is "legal sources only", and the acceptance test already
says KIRA must not be able to complete a purchase. So the design below keeps every
useful behaviour and drops only the illegal download:

- **Wanted list** — the household's shopping list for music, with statuses.
- **Purchase links** — KIRA finds the track at a legitimate store and hands over a
  link. The household buys it. The file lands in the drop folder.
- **Free/CC sources** — where a licence genuinely permits download (Creative
  Commons, public domain), KIRA can fetch the file automatically.
- **Own rips and purchases** — the drop folder imports them, tags them, files them
  and matches them to the wanted list.
- **Spotify, read-only** — the official Web API compares playlists to the local
  library so the wanted list can be filled in. Metadata only, never audio.

If the household ever wants true automatic acquisition, the legal version is a
store with a download API (Bandcamp purchases, Qobuz, 7digital) — and it still
requires a human to pay. KIRA never holds a card.

---

## 1. Wanted list

Local, single file or table, no cloud.

```
WantedItem
  id           integer
  title        text
  artist       text
  album        text (nullable)
  duration_s   integer (nullable, from the source that played it)
  played_from  text   (youtube | radio | podcast | manual)
  source_url   text   (what played, for the offer and the link search)
  added_at     timestamp
  status       wanted | bought | added
  bought_at    timestamp (nullable)
  added_at_lib timestamp (nullable)
  note         text (nullable)
```

- **Statuses mean:** `wanted` (on the list), `bought` (household says they paid /
  the file is expected), `added` (file is in the library and matched).
- **Storage:** SQLite table next to the bridge's existing `pipeline_runs` /
  `transcript` tables. No second database. A JSON export exists for backup.
- **Voice** (all through the `kira-library` skill, all instant, no model call):
  - "add this to my music album" / "install this to my music album" → add with the
    last-played track's metadata, status `wanted`.
  - "what's on my music album?" → read up to six, say how many more.
  - "remove that from my music album" → fuzzy match, confirm if ambiguous.
  - "mark that as bought" → status `bought`.
- **The offer:** after playing a track that is not in the local library, one short
  line: *"Want me to add that to your wanted list?"* Never more than once per
  track per session, never while another question is pending. A setting
  `library.auto_add` adds silently instead (still logged, still announced once).
- **No nagging:** if declined, that track is not offered again for 30 days.

## 2. Purchase links (the legal "get it")

- Allowed stores, configurable in `library.stores`: **Bandcamp, Qobuz, 7digital**
  and, if the household uses it, the Apple/Amazon digital stores. Free/CC sources:
  **Free Music Archive, Jamendo, Internet Archive, ccMixter**.
- Links are built server-side from a search of those stores' public pages/APIs;
  only allowlisted hosts are ever fetched (no arbitrary URL fetch, no SSRF).
- **KIRA cannot buy anything.** There is no payment code, no card storage, no
  checkout automation, no affiliate redirect. It says "here's where to buy it" and
  puts the link in the UI (and, if the household asks, in a spoken-friendly form:
  "I've put the Bandcamp link on the panel").
- For CC/public-domain results, KIRA may download the file itself **only** when the
  licence field says redistribution/download is permitted, and only from the
  allowlisted source. That is the single automated acquisition path, and the log
  records the licence it relied on.

## 3. Auto-import from the drop folder

Watched with `watchdog` (inotify) at `/data/drop`. Pipeline, in order:

1. **Settle** — ignore a file until its size is unchanged across two checks ~2 s
   apart (copies in progress).
2. **Probe** — `ffprobe` for container, duration, codec; read tags with `mutagen`.
   Corrupt, zero-length, DRM-protected or unreadable → move to `/data/drop/rejected`,
   log the reason, report it once ("I skipped one file: it isn't a readable audio
   file"). Never silently imported.
3. **Duplicate check** — SHA-256 of the audio stream plus a normalised
   artist/title/duration match against the library and against items already
   imported. Duplicate → rejected with "already in the library".

   (Optional acoustic fingerprinting via Chromaprint/AcoustID is a later
   enhancement, not a requirement.)
4. **Tag repair** — if title/artist/album are missing or obviously wrong, query
   **MusicBrainz** (one request per second, real User-Agent, as their API requires)
   and fetch art from the **Cover Art Archive**. Never overwrite good tags with
   guesses; record what was filled.
5. **File** — move to `Artist/Album/NN - Title.ext`, embed art, keep the original
   filename in a sidecar `.json` so a re-import is recognisable.
6. **Scan** — trigger the Jellyfin library refresh (`POST /Library/Refresh` with the
   API key) or the Music Assistant scan, depending on which is configured.
7. **Match** — fuzzy match against `WantedItem` rows with status `wanted`/`bought`
   (artist + title, duration within 3 s where known). On match: status `added`,
   timestamp, spoken line *"Added <track> to your library."*, and a toast in the HUD.
8. **Report** — a summary line per batch, never a stream of notifications.

Concurrency: one importer worker, a bounded queue, and a lock on the folder so a
burst of files cannot run two scans at once.

## 4. UI (KIRA CORE)

- **Installed tab** (`C13`): table of wanted items with colour-coded status chips
  (`wanted`, `bought`, `added`), per-row **Play it** button (routes through the
  normal source order), a **Played recently** filter, and a link icon for the store
  result. Empty state explains how items get there.
- **Import toast**: small, non-blocking, names the track, disappears after ~6 s,
  and never covers the composer.
- **Offer chip** in the transcript: "add to wanted list" as a tappable action next
  to the answer, so it works without speaking.

## 5. Acceptance tests

**T-Lib-1 Offer and stream.** Ask for a track that is not in the library, with
YouTube reachable. Assert: it streams from YouTube (never a local file), exactly one
short offer line appears, the item is staged but **not** added until a yes, and a yes
puts it at status `wanted` with the playing source recorded.

**T-Lib-2 Links only.** Ask "where can I get this?". Assert: every returned link
host is on the allowlist (Bandcamp / Qobuz / 7digital / FMA / Jamendo / Internet
Archive / ccMixter), no checkout is opened, no payment call exists in the code path,
and the action log records a link lookup. There is no code that can complete a
purchase — assert by search, not just by behaviour.

**T-Lib-3 Import.** Drop a correctly tagged file: it is filed, scanned, and if it
matches a wanted item it flips to `added`, speaks the line and shows one toast.
Drop a file with no tags: MusicBrainz fills title/artist/album at ≤1 req/s, art
comes from Cover Art Archive, and the filled fields are logged. Drop a truncated
file and a copy of an existing track: both are rejected with a reason, neither is
imported, and the report names them.

**T-Lib-4 No illegal fetch.** Assert no code path invokes spotDL/yt-dlp for
download, no `--audio-format` conversion exists, and the only automated download
goes to an allowlisted CC/PD source with a licence check.

**T-Lib-5 Spotify read-only.** With a Spotify app configured, playlist comparison
reads metadata and writes `wanted` rows; no audio endpoint is called; revoking the
token degrades to "Spotify isn't connected" without breaking anything else.

---

## 6. Non-negotiables

1. No audio from Spotify, ever — metadata only.
2. No stream ripping, no DRM circumvention, no download/convert flags in any tool.
3. KIRA cannot pay for anything and stores no card.
4. Only allowlisted hosts are fetched; the downloader's output goes to the drop
   folder and nowhere else.
5. Rejected files are reported, not silently imported.
6. MusicBrainz at ≤1 request/second with a real User-Agent; Cover Art Archive for art.
7. The wanted list is local; the only network use is store search and optional
   Spotify metadata.
8. Everything here is optional and off until configured.
