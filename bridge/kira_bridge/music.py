"""Music source router: YouTube, then other online sources, then the library.

Deterministic on purpose — no model decides the order, the timeouts or when a
fallback is mentioned. Each attempt has a budget; a failed source is abandoned
silently and the next one tried. Only if *every* online source fails does the
result say so.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx

from .clients import HomeAssistant, UpstreamError
from .config import Settings
from .events import EventBus
from .net import NetGate
from .store import Store

log = logging.getLogger("kira.music")

Adapter = Callable[[str, str, "MusicRouter"], Awaitable[dict[str, Any]]]


class SourceFailed(RuntimeError):
    pass


class MusicRouter:
    def __init__(self, settings: Settings, store: Store, gate: NetGate, bus: EventBus,
                 ha: HomeAssistant, adapters: dict[str, Adapter] | None = None) -> None:
        self.settings = settings
        self.store = store
        self.gate = gate
        self.bus = bus
        self.ha = ha
        self.adapters: dict[str, Adapter] = adapters or {
            "youtube": _youtube,
            "radio": _radio,
            "podcast": _podcast,
            "local": _local,
        }

    def order(self) -> list[str]:
        raw = self.store.get_setting("music_source_order", "youtube,radio,podcast,local")
        return [part.strip() for part in raw.split(",") if part.strip()]

    def set_order(self, order: list[str]) -> list[str]:
        valid = [s for s in order if s in self.adapters]
        if "local" not in valid:
            valid.append("local")
        self.store.set_setting("music_source_order", ",".join(valid))
        return valid

    async def play(self, query: str, room: str | None = None,
                   override: str | None = None) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            raise ValueError("query is required")
        player = self._player(room)
        override = (override or "").strip().lower() or None

        if override == "local":
            return await self._play_local(query, player, room, None)

        ok, reason = await self.gate.allowed(fresh=True)
        if not ok:
            result = await self._play_local(query, player, room, "offline")
            result["note"] = ("internet down, playing from your local library"
                              if result.get("ok") else
                              "internet down and that is not in your local library")
            return result

        online = [s for s in self.order() if s != "local"]
        if override and override in self.adapters:
            online = [override] if override != "local" else []

        fallback_from = None
        for source in online:
            try:
                result = await asyncio.wait_for(
                    self._play_one(source, query, player, room, fallback_from),
                    timeout=self.settings.music_timeout_s + 0.5,
                )
                if result.get("ok"):
                    if fallback_from:
                        result["fallback_from"] = fallback_from
                        result["fallback_notice"] = True
                    return result
                fallback_from = fallback_from or source
            except asyncio.TimeoutError:
                log.info("music source %s timed out", source)
                self.store.record_music_play(
                    query=query, source=source, outcome="timeout",
                    room=room, fallback_from=fallback_from,
                )
                fallback_from = fallback_from or source
            except Exception as exc:  # noqa: BLE001 - _play_one already recorded the failure
                log.info("music source %s failed: %s", source, exc)
                fallback_from = fallback_from or source

        result = await self._play_local(query, player, room, fallback_from or "online")
        if result.get("ok"):
            result["note"] = ("online sources unreachable, playing from your local library"
                              if fallback_from else "playing from your local library")
        else:
            result["note"] = ("online sources unreachable and that is not in your local library"
                              if fallback_from else "that is not in your local library")
        if fallback_from:
            result["fallback_from"] = fallback_from
        return result

    async def _play_local(self, query: str, player: str, room: str | None,
                          fallback_from: str | None) -> dict[str, Any]:
        """The last stop: a miss is a reported result, not a 500."""
        try:
            return await self._play_one("local", query, player, room, fallback_from)
        except SourceFailed as exc:
            return {"ok": False, "source": "local", "badge": "LOCAL",
                    "player": player, "reason": str(exc),
                    "matched_title": None, "latency_ms": None}

    def _player(self, room: str | None) -> str:
        override = self.store.get_setting("music_default_player")
        if room:
            mapped = self.settings.media_players.get(room.strip().lower().replace(" ", "_"))
            if mapped:
                return mapped
        return override or self.settings.default_player

    async def _play_one(self, source: str, query: str, player: str,
                        room: str | None, fallback_from: str | None) -> dict[str, Any]:
        adapter = self.adapters.get(source)
        if adapter is None:
            raise SourceFailed(f"no adapter for {source}")
        started = time.monotonic()
        try:
            played = await adapter(query, player, self)
        except Exception as exc:  # noqa: BLE001 - any adapter error fails this source only
            self.store.record_music_play(
                query=query, source=source, outcome="error", room=room,
                fallback_from=fallback_from,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
            if isinstance(exc, SourceFailed):
                raise
            raise SourceFailed(str(exc) or type(exc).__name__) from exc
        latency = int((time.monotonic() - started) * 1000)
        self.store.record_music_play(
            query=query, source=source, outcome="ok", room=room,
            fallback_from=fallback_from, latency_ms=latency,
            matched_title=played.get("matched_title"),
        )
        badge = {"youtube": "YOUTUBE", "radio": "RADIO", "podcast": "RADIO", "local": "LOCAL"}[source]
        result = {
            "ok": True, "source": source, "badge": badge, "player": player,
            "matched_title": played.get("matched_title"), "latency_ms": latency,
        }
        self.bus.publish({"type": "music", **result})
        return result


# --------------------------------------------------------------------- adapters
async def _youtube(query: str, player: str, router: MusicRouter) -> dict[str, Any]:
    """Resolve and stream. Resolution only: `-g` returns a URL, never a file."""
    try:
        proc = await asyncio.create_subprocess_exec(
            router.settings.ytdlp_path, "--no-playlist", "--no-warnings",
            "--print", "%(title)s", "-g", "-f", "bestaudio",
            f"ytsearch1:{query}",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise SourceFailed("yt-dlp is not available") from exc
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=router.settings.music_timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0:
        raise SourceFailed((err or b"").decode("utf-8", "replace")[:200] or "yt-dlp failed")
    lines = [line.strip() for line in (out or b"").decode("utf-8", "replace").splitlines() if line.strip()]
    if len(lines) < 2:
        raise SourceFailed("no stream URL")
    title, url = lines[0], lines[-1]
    await router.ha.call_service("media_player", "play_media", {
        "entity_id": player, "media_content_id": url,
        "media_content_type": "music", "announce": False,
    })
    return {"matched_title": title}


async def _radio(query: str, player: str, router: MusicRouter) -> dict[str, Any]:
    entity = router.settings.media_players.get("radio")
    if not entity:
        raise SourceFailed("no radio entity configured")
    await router.ha.call_service("media_player", "play_media", {
        "entity_id": entity, "media_content_id": query, "media_content_type": "music",
    })
    return {"matched_title": query}


async def _podcast(query: str, player: str, router: MusicRouter) -> dict[str, Any]:
    entity = router.settings.media_players.get("podcast")
    if not entity:
        raise SourceFailed("no podcast player configured")
    await router.ha.call_service("media_player", "play_media", {
        "entity_id": entity, "media_content_id": query, "media_content_type": "podcast",
    })
    return {"matched_title": query}


async def _local(query: str, player: str, router: MusicRouter) -> dict[str, Any]:
    settings = router.settings
    if not (settings.jellyfin_url and settings.jellyfin_key):
        raise SourceFailed("no local library configured")
    async with httpx.AsyncClient(timeout=httpx.Timeout(settings.music_timeout_s, connect=2.0)) as client:
        resp = await client.get(
            f"{settings.jellyfin_url}/Items",
            params={"searchTerm": query, "IncludeItemTypes": "Audio",
                    "Recursive": "true", "Limit": 1},
            headers={"X-Emby-Token": settings.jellyfin_key},
        )
        resp.raise_for_status()
        items = resp.json().get("Items") or []
    if not items:
        raise SourceFailed("not in the local library")
    item = items[0]
    try:
        await router.ha.call_service("media_player", "play_media", {
            "entity_id": player,
            "media_content_id": f"jellyfin://{item['Id']}",
            "media_content_type": "music",
        })
    except UpstreamError as exc:
        raise SourceFailed(str(exc)) from exc
    return {"matched_title": item.get("Name") or query}


def purchase_links(title: str, artist: str, allowed: list[str]) -> list[dict[str, str]]:
    """Links only. KIRA has no payment code and stores no card."""
    q = quote(f"{artist} {title}".strip())
    catalogue = {
        "bandcamp": ("Bandcamp", f"https://bandcamp.com/search?q={q}"),
        "qobuz": ("Qobuz", f"https://www.qobuz.com/search?q={q}"),
        "7digital": ("7digital", f"https://www.7digital.com/search?q={q}"),
        "fma": ("Free Music Archive", f"https://freemusicarchive.org/search?quicksearch={q}"),
        "jamendo": ("Jamendo", f"https://www.jamendo.com/search?q={q}"),
        "archive": ("Internet Archive", f"https://archive.org/search?query={q}"),
        "ccmixter": ("ccMixter", f"http://ccmixter.org/find?search={q}"),
    }
    return [
        {"store": catalogue[key][0], "url": catalogue[key][1], "kind": key}
        for key in allowed if key in catalogue
    ]
