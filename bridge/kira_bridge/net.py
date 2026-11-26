"""The internet gate.

One owner (`NetGate`), one flag (`internet_up`), one rule: nothing outbound
happens unless this says yes. Measured with DNS *and* an HTTP probe, because a
captive portal answers DNS happily and lies about everything else.

Manual offline mode (`internet_manual_offline`) forces the gate closed without
touching the real connection, so the household can cut the web on purpose.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .events import EventBus
from .store import Store

log = logging.getLogger("kira.net")

ProbeFn = Callable[[], Awaitable[tuple[bool, int, str]]]


class NetGate:
    def __init__(self, settings: Settings, store: Store, bus: EventBus,
                 probe: ProbeFn | None = None) -> None:
        self.settings = settings
        self.store = store
        self.bus = bus
        self._probe = probe or self._default_probe
        self._last: dict[str, Any] | None = None
        self._checked_at = 0.0
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        # A fresh probe is mandatory this recently before it is reused.
        self.max_age_s = float(settings.net_interval_s)

    # ------------------------------------------------------------------ state
    @property
    def manual_offline(self) -> bool:
        return self.store.flag("internet_manual_offline")

    def set_manual_offline(self, value: bool) -> dict[str, Any]:
        self.store.set_flag("internet_manual_offline", value)
        snapshot = self.snapshot()
        self.bus.publish({"type": "net", **snapshot})
        return snapshot

    def snapshot(self) -> dict[str, Any]:
        last = self._last or {}
        return {
            "up": bool(last.get("up")) and not self.manual_offline,
            "measured_up": bool(last.get("up")),
            "manual_offline": self.manual_offline,
            "checked_at": last.get("checked_at"),
            "latency_ms": last.get("latency_ms"),
            "reason": "manual_offline" if self.manual_offline else last.get("reason"),
        }

    # ------------------------------------------------------------------ probes
    async def _dns_ok(self) -> bool:
        loop = asyncio.get_running_loop()
        async def one(host: str) -> bool:
            try:
                await asyncio.wait_for(
                    loop.getaddrinfo(host, 443, proto=6), timeout=self.settings.net_timeout_s
                )
                return True
            except (OSError, asyncio.TimeoutError):
                return False
        results = await asyncio.gather(*(one(h) for h in self.settings.net_hosts))
        return any(results)

    async def _http_ok(self) -> bool:
        """A probe counts only if it looks like the real endpoint answered.

        `generate_204` returning 204 is the strong signal. A captive portal
        usually answers 200 with an HTML login page, which does not count.
        """
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.settings.net_timeout_s, connect=self.settings.net_timeout_s),
            follow_redirects=False,
        ) as client:
            for url in self.settings.net_probes:
                try:
                    resp = await client.get(url)
                except httpx.HTTPError:
                    continue
                if resp.status_code == 204:
                    return True
                if resp.status_code == 200 and len(resp.content) < 1024:
                    return True
        return False

    async def _default_probe(self) -> tuple[bool, int, str]:
        started = time.monotonic()
        if not await self._dns_ok():
            return False, int((time.monotonic() - started) * 1000), "dns"
        if not await self._http_ok():
            return False, int((time.monotonic() - started) * 1000), "timeout"
        return True, int((time.monotonic() - started) * 1000), "ok"

    async def check(self) -> dict[str, Any]:
        async with self._lock:
            up, latency_ms, reason = await self._probe()
            previous = self._last.get("up") if self._last else None
            self._last = {
                "up": up,
                "latency_ms": latency_ms,
                "reason": reason,
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            self._checked_at = time.monotonic()
            self.store.add_net_check(up, latency_ms, reason)
            if previous is not None and previous != up:
                self.bus.publish({"type": "net", **self.snapshot()})
            return self.snapshot()

    async def allowed(self, *, fresh: bool = False) -> tuple[bool, str | None]:
        """The gate. `fresh` forces a probe — used before every outbound call."""
        if self.manual_offline:
            return False, "manual_offline"
        age = time.monotonic() - self._checked_at
        if fresh or self._last is None or age > self.max_age_s:
            await self.check()
        if self._last and self._last.get("up"):
            return True, None
        return False, (self._last or {}).get("reason") or "offline"

    # ------------------------------------------------------------------- loop
    async def _loop(self) -> None:
        while True:
            try:
                await self.check()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - the loop must survive
                log.warning("net probe failed: %s", exc)
            await asyncio.sleep(self.settings.net_interval_s)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
