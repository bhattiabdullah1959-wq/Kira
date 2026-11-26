---
name: kira-library
description: The wanted list, purchase links and the drop-folder importer
version: 1.0.0
metadata:
  hermes:
    tags: [music, library, wanted, jellyfin, kira]
    category: home
---

# KIRA library and wanted list

## When to Use

"Add this to my wanted list", "install this to my music album", "what did I want
to buy", "did that arrive", "show me the links for it", "scan the drop folder".

## Procedure

1. **Add a track** after a streamed play:

   ```
   POST http://kira-bridge:8080/api/library/items
   Authorization: Bearer $KIRA_TOKEN
   {"title": "...", "artist": "...", "album": "...", "played_from": "youtube"}
   ```

   The bridge de-duplicates by artist+title, so repeat requests are safe.
   "Install this to my music album" means the same thing: add it as *wanted*.
   KIRA cannot buy it and cannot download it from a streaming service.

2. **Links, not purchases.** `POST /api/library/links` with title and artist
   returns Bandcamp, Qobuz and similar links plus `payment: "none"`. Read the
   first link or two and say the household has to complete the purchase.

3. **After the household buys**, the file lands in `/data/drop` and the importer
   files it, tags it, scans Jellyfin and marks the wanted item *added*. If asked
   "did it arrive", `GET /api/library/items?status=added&recent=7`.

4. **Rejections are explained, not hidden.** A duplicate or corrupt file is
   moved to `drop/rejected` and reported with the reason. Never claim an import
   succeeded unless the API says `state: "imported"`.

## Rules

- No payment details, ever. No checkout automation, no store logins.
- Do not edit files in the library by hand; the importer owns that folder.
- A wanted item is not a promise: if the only source is a streaming service,
  say it cannot be bought there legally as a file.
