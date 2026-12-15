"""The wanted list and the drop-folder importer.

Legal sources only: KIRA never downloads from a streaming service. The household
buys or rips, the file lands in `/data/drop`, and this module tags it, files it,
scans the library and matches it to the wanted list. A licence-checked CC or
public-domain download is the only automated acquisition, and it is not part of
this module's write path.

Rejections are first class: corrupt, unreadable, DRM-protected and duplicate
files are moved aside and reported, never silently imported.
"""

from __future__ import annotations

import asyncio
import calendar
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .events import EventBus
from .store import Store

log = logging.getLogger("kira.library")

AUDIO_EXT = {".mp3", ".flac", ".m4a", ".opus", ".ogg", ".wav", ".aac", ".aiff", ".wma"}
SAFE = re.compile(r"[^\w\s.\-()'&]")


@dataclass
class ProbeResult:
    ok: bool
    duration_s: float | None = None
    container: str | None = None
    tags: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None


def _safe(value: str, fallback: str) -> str:
    cleaned = SAFE.sub("", (value or "").strip()).strip(" .")
    return cleaned[:80] or fallback


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Library:
    def __init__(self, settings: Settings, store: Store, bus: EventBus, ha: Any | None = None,
                 probe: Callable[[Path], ProbeResult] | None = None,
                 tagger: Callable[[Path], dict[str, Any]] | None = None,
                 mb_lookup: Callable[[str, str], Awaitable[dict[str, Any] | None]] | None = None,
                 scanner: Callable[[], Awaitable[bool]] | None = None) -> None:
        self.settings = settings
        self.store = store
        self.bus = bus
        self.ha = ha
        self._probe = probe or self._ffprobe
        self._tagger = tagger or self._mutagen_tags
        self._mb = mb_lookup or self._musicbrainz
        self._scanner = scanner or self._jellyfin_scan
        self._task: asyncio.Task | None = None
        self._mb_lock = asyncio.Lock()
        self._mb_last = 0.0
        self.drop = Path(settings.drop_dir)
        self.library = Path(settings.music_dir)
        self.rejected = Path(settings.rejected_dir)

    # ------------------------------------------------------------------- wanted
    def add(self, *, title: str, artist: str, album: str | None = None,
            duration_s: int | None = None, played_from: str | None = None,
            source_url: str | None = None, note: str | None = None) -> dict[str, Any]:
        existing = self.store.find_wanted_match(artist, title)
        if existing:
            return {"item": existing, "created": False}
        item = self.store.add_wanted(
            title=title, artist=artist, album=album, duration_s=duration_s,
            played_from=played_from, source_url=source_url, note=note,
        )
        self.bus.publish({"type": "library", "action": "wanted", "item": item})
        return {"item": item, "created": True}

    def offer(self, *, title: str, artist: str, album: str | None = None,
              played_from: str = "youtube", source_url: str | None = None) -> dict[str, Any]:
        """One short offer after a streamed track, unless it is already on the list."""
        existing = self.store.find_wanted_match(artist, title)
        if existing:
            if existing.get("declined_at") and self._within_days(existing["declined_at"], 30):
                return {"offer": False, "reason": "recently_declined", "item": existing}
            return {"offer": False, "reason": "already_listed", "item": existing}
        if self.store.flag("library_auto_add"):
            result = self.add(title=title, artist=artist, album=album,
                              played_from=played_from, source_url=source_url)
            return {"offer": False, "reason": "auto_added", "item": result["item"]}
        return {"offer": True, "line": "Want me to add that to your wanted list?",
                "track": {"title": title, "artist": artist, "album": album,
                          "played_from": played_from, "source_url": source_url}}

    def decline(self, item_id: str) -> dict[str, Any] | None:
        return self.store.update_wanted(item_id, declined_at=_utc_now())

    def mark(self, item_id: str, status: str) -> dict[str, Any] | None:
        if status not in {"wanted", "bought", "added"}:
            raise ValueError("status must be wanted, bought or added")
        fields: dict[str, Any] = {"status": status}
        stamp = _utc_now()
        if status == "bought":
            fields["bought_at"] = stamp
        if status == "added":
            fields["added_at_lib"] = stamp
        return self.store.update_wanted(item_id, **fields)

    def links(self, title: str, artist: str) -> list[dict[str, str]]:
        from .music import purchase_links

        return purchase_links(title, artist, self.settings.stores)

    @staticmethod
    def _within_days(stamp: str, days: int) -> bool:
        try:
            then = calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            return False
        return (time.time() - then) < days * 86400

    # ------------------------------------------------------------------- import
    async def import_file(self, path: Path, *, settle: bool = True) -> dict[str, Any]:
        path = Path(path)
        if path.suffix.lower() not in AUDIO_EXT:
            return await self._reject(path, "not an audio file", "unreadable")
        try:
            stat = path.stat()
        except OSError:
            return {"state": "rejected", "reason": "unreadable", "path": str(path)}
        if stat.st_size == 0:
            return await self._reject(path, "zero length", "zero_length")
        if settle and (time.time() - stat.st_mtime) < 2:
            return {"state": "settled", "reason": "still copying", "path": str(path)}

        digest = await asyncio.to_thread(self._sha256, path)
        if self.store.import_by_sha(digest):
            return await self._reject(path, "already imported", "duplicate")

        job_id = self.store.create_import(str(path), digest)
        probe = await asyncio.to_thread(self._probe, path)
        if not probe.ok:
            self.store.update_import(job_id, "rejected", reason=probe.reason or "corrupt")
            return await self._reject(path, probe.reason or "corrupt", probe.reason or "corrupt")

        tags = {**(probe.tags or {}), **(await asyncio.to_thread(self._tagger, path) or {})}
        title = str(tags.get("title") or "").strip()
        artist = str(tags.get("artist") or "").strip()
        album = str(tags.get("album") or "").strip() or None
        if not title or not artist:
            found = await self._mb(artist, title)
            if found:
                title = title or str(found.get("title") or "")
                artist = artist or str(found.get("artist") or "")
                album = album or (str(found["album"]) if found.get("album") else None)
        if not title or not artist:
            self.store.update_import(job_id, "rejected", reason="unreadable")
            return await self._reject(path, "no usable tags", "unreadable")

        destination = self._destination(artist, title, album, path.suffix.lower())
        if destination.exists():
            self.store.update_import(job_id, "rejected", reason="duplicate")
            return await self._reject(path, "destination exists", "duplicate")

        await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.move, str(path), str(destination))
        await asyncio.to_thread(destination.with_suffix(destination.suffix + ".json").write_text, json.dumps({
            "original": path.name, "sha256": digest, "title": title,
            "artist": artist, "album": album, "imported_at": _utc_now(),
        }, indent=2), encoding="utf-8")
        self.store.update_import(job_id, "filed")

        scanned = False
        try:
            scanned = await self._scanner()
        except Exception as exc:  # noqa: BLE001 - a scan failure is not data loss
            log.warning("library scan failed: %s", exc)
        if scanned:
            self.store.update_import(job_id, "scanned")

        match = self.store.find_wanted_match(artist, title)
        spoken = None
        if match:
            self.store.update_wanted(match["id"], status="added", added_at_lib=_utc_now())
            self.store.update_import(job_id, "matched", wanted_id=match["id"])
            spoken = f"Added {title} to your library."
            if self.ha is not None:
                try:
                    await self.ha.announce(self.settings.default_satellite, spoken)
                except Exception as exc:  # noqa: BLE001
                    log.info("announce after import failed: %s", exc)
        else:
            self.store.update_import(job_id, "scanned", reason="no_match")

        self.bus.publish({
            "type": "library", "action": "imported", "title": title, "artist": artist,
            "matched": bool(match), "spoken": spoken, "file": str(destination),
        })
        return {"state": "imported", "title": title, "artist": artist, "album": album,
                "file": str(destination), "matched": bool(match), "spoken": spoken}

    async def _reject(self, path: Path, why: str, reason: str) -> dict[str, Any]:
        try:
            if path.exists():
                await asyncio.to_thread(self._quarantine, path)
        except OSError as exc:
            log.warning("could not quarantine %s: %s", path, exc)
        self.bus.publish({"type": "library", "action": "rejected",
                          "file": str(path), "reason": reason, "detail": why})
        return {"state": "rejected", "reason": reason, "detail": why, "path": str(path)}

    def _quarantine(self, path: Path) -> None:
        """Move a rejected file aside without overwriting an earlier rejection."""
        self.rejected.mkdir(parents=True, exist_ok=True)
        target = self.rejected / path.name
        n = 1
        while target.exists():
            target = self.rejected / f"{path.stem}-{n}{path.suffix}"
            n += 1
        shutil.move(str(path), str(target))

    def _destination(self, artist: str, title: str, album: str | None, suffix: str) -> Path:
        artist_dir = _safe(artist, "Unknown Artist")
        album_dir = _safe(album or "Singles", "Singles")
        return self.library / artist_dir / album_dir / f"{_safe(title, 'Untitled')}{suffix}"

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    async def scan_once(self) -> list[dict[str, Any]]:
        if not self.drop.exists():
            return []
        results = []
        for path in sorted(self.drop.iterdir()):
            if not path.is_file():
                continue
            results.append(await self.import_file(path))
        return results

    # -------------------------------------------------------------------- watcher
    async def _watch(self) -> None:
        while True:
            try:
                await self.scan_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("import scan failed: %s", exc)
            await asyncio.sleep(5)

    def start(self) -> None:
        if self._task is None:
            self.drop.mkdir(parents=True, exist_ok=True)
            self._task = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    # ------------------------------------------------------------------ adapters
    @staticmethod
    def _ffprobe(path: Path) -> ProbeResult:
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-print_format", "json",
                 "-show_format", "-show_streams", str(path)],
                capture_output=True, timeout=15, check=True,
            ).stdout
            data = json.loads(out or b"{}")
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            log.info("ffprobe failed for %s: %s", path, exc)
            return ProbeResult(ok=False, reason="unreadable")
        streams = data.get("streams") or []
        if not any(s.get("codec_type") == "audio" for s in streams):
            return ProbeResult(ok=False, reason="corrupt")
        fmt = data.get("format") or {}
        tags = {str(k).lower(): v for k, v in (fmt.get("tags") or {}).items()}
        duration = None
        try:
            duration = float(fmt.get("duration")) if fmt.get("duration") else None
        except ValueError:
            duration = None
        return ProbeResult(ok=True, duration_s=duration, container=fmt.get("format_name"), tags=tags)

    @staticmethod
    def _mutagen_tags(path: Path) -> dict[str, Any]:
        try:
            from mutagen import File as MutagenFile  # type: ignore
        except ImportError:
            return {}
        try:
            audio = MutagenFile(path, easy=True)
            if audio is None:
                return {}
            def first(key: str) -> str:
                value = audio.get(key)
                if isinstance(value, list):
                    return str(value[0]) if value else ""
                return str(value or "")
            return {"title": first("title"), "artist": first("artist"),
                    "album": first("album"), "date": first("date")}
        except Exception:  # noqa: BLE001 - bad tags are not a crash
            return {}

    async def _musicbrainz(self, artist: str, title: str) -> dict[str, Any] | None:
        if not (artist or title):
            return None
        async with self._mb_lock:
            wait = 1.1 - (time.monotonic() - self._mb_last)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                async with httpx.AsyncClient(
                    timeout=6.0,
                    headers={"User-Agent": self.settings.user_agent},
                ) as client:
                    resp = await client.get(
                        f"{self.settings.musicbrainz_url}/recording",
                        params={"query": f'artist:"{artist}" recording:"{title}"',
                                "fmt": "json", "limit": 1},
                    )
                    resp.raise_for_status()
                    body = resp.json()
            except (httpx.HTTPError, ValueError):
                return None
            finally:
                self._mb_last = time.monotonic()
        recordings = body.get("recordings") or []
        if not recordings:
            return None
        recording = recordings[0]
        credits = recording.get("artist-credit") or []
        name = "".join(
            f"{credit.get('name','')}{credit.get('joinphrase','')}" for credit in credits
        ).strip()
        releases = recording.get("releases") or []
        return {
            "title": recording.get("title"),
            "artist": name or artist,
            "album": (releases[0].get("title") if releases else None),
        }

    async def _jellyfin_scan(self) -> bool:
        settings = self.settings
        if not (settings.jellyfin_url and settings.jellyfin_key):
            return False
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    f"{settings.jellyfin_url}/Library/Refresh",
                    headers={"X-Emby-Token": settings.jellyfin_key},
                )
            return resp.status_code < 300
        except httpx.HTTPError:
            return False
