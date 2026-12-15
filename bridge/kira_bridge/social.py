"""Social writes, behind a confirmation that a model cannot skip.

The model may *request*; only this module executes, and only after a human says
yes. Enforcement is in code because a prompt is not a security boundary:

* one pending action per household (a partial unique index enforces it),
* a fresh gate check and a kill-switch re-check *inside* the execution path,
* per-service enable flags, read-only default, hourly write cap,
* tokens read from /run/secrets, never returned, never logged, never spoken.
"""

from __future__ import annotations

import calendar
import hashlib
import logging
import os
import time
from typing import Any, Awaitable, Callable

from .config import Settings
from .events import EventBus
from .net import NetGate
from .store import Store

log = logging.getLogger("kira.social")

SERVICES = ("youtube", "instagram", "x", "reddit", "discord", "telegram", "whatsapp", "tiktok")
READ_KINDS = {"read"}
WRITE_KINDS = {"post", "comment", "reply", "like", "follow", "dm", "delete"}
KINDS = READ_KINDS | WRITE_KINDS

# Only these hosts may ever be contacted, per service. Adapters must use them.
ALLOWED_HOSTS: dict[str, set[str]] = {
    "youtube": {"www.googleapis.com", "youtube.googleapis.com", "www.youtube.com", "i.ytimg.com"},
    "instagram": {"graph.instagram.com", "graph.facebook.com"},
    "x": {"api.twitter.com", "api.x.com"},
    "reddit": {"oauth.reddit.com", "www.reddit.com"},
    "discord": {"discord.com", "discordapp.com"},
    "telegram": {"api.telegram.org"},
    "whatsapp": {"graph.facebook.com"},
    "tiktok": {"open.tiktokapis.com"},
}

Executor = Callable[[dict[str, Any], str | None], Awaitable[str]]


class SocialService:
    def __init__(self, settings: Settings, store: Store, gate: NetGate, bus: EventBus,
                 executors: dict[tuple[str, str], Executor] | None = None) -> None:
        self.settings = settings
        self.store = store
        self.gate = gate
        self.bus = bus
        self.executors = executors or {}

    # ------------------------------------------------------------------ switches
    def status(self) -> dict[str, Any]:
        return {
            "social_off": self.store.flag("social_off", default=True),
            "guest_mode": self.store.flag("guest_mode"),
            "services": self.store.social_services(),
            "pending": self.store.pending_social(),
        }

    def set_off(self, off: bool) -> dict[str, Any]:
        self.store.set_flag("social_off", off)
        voided = self.store.void_pending_social("social off") if off else 0
        self.bus.publish({"type": "social", "social_off": off, "voided": voided})
        return {**self.status(), "voided": voided}

    def set_enabled(self, service: str, enabled: bool, read_only: bool | None = None) -> dict[str, Any]:
        if service not in SERVICES:
            raise ValueError(f"unknown service {service!r}")
        self.store.set_social_service(service, enabled, read_only)
        return self.status()

    # -------------------------------------------------------------------- secret
    def _secret(self, service: str) -> str | None:
        path = os.path.join(self.settings.secrets_dir, f"kira_social_{service}")
        try:
            with open(path, encoding="utf-8") as fh:
                value = fh.read().strip()
        except OSError:
            return None
        return value or None

    # -------------------------------------------------------------------- request
    async def request(self, service: str, kind: str, target: str | None,
                      payload: str) -> dict[str, Any]:
        service = (service or "").strip().lower()
        kind = (kind or "").strip().lower()
        payload = (payload or "").strip()

        if service not in SERVICES:
            return {"blocked": True, "reason": "unknown_service"}
        if kind not in KINDS:
            return {"blocked": True, "reason": "unknown_kind"}
        if self.store.flag("social_off", default=True):
            return {"blocked": True, "reason": "social_off"}
        if self.store.flag("guest_mode"):
            return {"blocked": True, "reason": "guest_mode"}

        row = self.store.social_service(service)
        if not row or not row.get("enabled"):
            return {"blocked": True, "reason": "disabled"}
        if kind in WRITE_KINDS and row.get("read_only"):
            return {"blocked": True, "reason": "read_only"}

        ok, reason = await self.gate.allowed(fresh=True)
        if not ok:
            return {"blocked": True, "reason": reason or "offline"}

        if kind in WRITE_KINDS:
            since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
            if self.store.social_writes_since(service, since) >= self.settings.social_writes_per_hour:
                return {"blocked": True, "reason": "rate_capped"}
            pending = self._expire_stale(self.store.pending_social())
            if pending:
                return {"blocked": True, "reason": "pending_confirmation",
                        "pending_id": pending["id"]}

        preview = payload[:280]
        digest = hashlib.sha256(f"{service}|{kind}|{target or ''}|{payload}".encode()).hexdigest()

        if kind in READ_KINDS:
            action = {"id": "read", "service": service, "kind": kind,
                      "target": target, "payload_preview": preview, "payload_hash": digest}
            result = await self._execute(action)
            self.bus.publish({"type": "social", "action": "read", "service": service,
                              "target": target, "state": result["state"]})
            return {"blocked": False, "state": result["state"], "result": result.get("text")}

        action_id = self.store.create_social_action(
            service=service, kind=kind, target=target,
            payload_preview=preview, payload_hash=digest,
        )
        readback = self.readback(kind, target, payload)
        self.bus.publish({"type": "social", "action": "asked", "id": action_id,
                          "service": service, "kind": kind, "readback": readback})
        return {
            "blocked": False,
            "state": "asked",
            "pending_id": action_id,
            "readback": readback,
            "expires_in_s": 60,
            "note": "wait for a fresh yes; silence means declined",
        }

    @staticmethod
    def readback(kind: str, target: str | None, payload: str) -> str:
        verbs = {
            "post": "Post this", "comment": "Comment", "reply": "Reply",
            "like": "Like", "follow": "Follow", "dm": "Send this DM",
            "delete": "Delete",
        }
        verb = verbs.get(kind, kind.capitalize())
        where = f" to {target}" if target else ""
        if kind in {"post", "comment", "reply", "dm"}:
            return f"{verb}{where}: '{payload[:160]}'. Confirm?"
        return f"{verb}{where}. Confirm?"

    @staticmethod
    def _asked_at(action: dict[str, Any]) -> float | None:
        """Unix time for asked_at. Stored UTC, so parse it as UTC, not local time."""
        try:
            return float(calendar.timegm(
                time.strptime(str(action["asked_at"])[:19], "%Y-%m-%dT%H:%M:%S")
            ))
        except (KeyError, ValueError):
            return None

    def _expire_stale(self, pending: dict[str, Any] | None) -> dict[str, Any] | None:
        """Drop a pending action past its 60 s window so it cannot block new ones."""
        if not pending:
            return None
        asked = self._asked_at(pending)
        if asked is not None and (time.time() - asked) > 60:
            self.store.decide_social(pending["id"], "declined", decided_by="system", reason="expired")
            return None
        return pending

    # -------------------------------------------------------------------- confirm
    async def confirm(self, action_id: str, decision: str, decided_by: str = "voice") -> dict[str, Any]:
        action = self.store.pending_social()
        if not action or action["id"] != action_id:
            return {"state": "stale", "reason": "no matching pending action"}

        # 60 s and it is declined. Silence is never consent.
        asked = self._asked_at(action)
        if asked is not None and (time.time() - asked) > 60:
            self.store.decide_social(action_id, "declined", decided_by=decided_by, reason="expired")
            return {"state": "declined", "reason": "expired"}

        # Re-checked here, inside the decision, so a kill switch is not racy.
        if self.store.flag("social_off", default=True):
            self.store.decide_social(action_id, "voided", decided_by=decided_by, reason="social off")
            return {"state": "voided", "reason": "social_off"}
        if self.store.flag("guest_mode"):
            self.store.decide_social(action_id, "voided", decided_by=decided_by, reason="guest mode")
            return {"state": "voided", "reason": "guest_mode"}

        if decision.lower() not in {"yes", "y", "confirm", "confirmed"}:
            self.store.decide_social(action_id, "declined", decided_by=decided_by)
            self.bus.publish({"type": "social", "action": "declined", "id": action_id})
            return {"state": "declined"}

        if not self.store.decide_social(action_id, "confirmed", decided_by=decided_by):
            return {"state": "stale"}

        result = await self._execute(action)
        state = "done" if result["state"] == "done" else "failed"
        self.store.decide_social(action_id, state, decided_by=decided_by,
                                 reason=result.get("reason"),
                                 from_states=("confirmed",))
        self.bus.publish({"type": "social", "action": state, "id": action_id,
                          "service": action["service"], "kind": action["kind"]})
        return {"state": state, "result": result.get("text"), "reason": result.get("reason")}

    # -------------------------------------------------------------------- execute
    async def _execute(self, action: dict[str, Any]) -> dict[str, Any]:
        key = (action["service"], action["kind"])
        executor = self.executors.get(key)
        if executor is None:
            return {"state": "failed", "reason": "not_supported",
                    "text": "That action is not supported for this service."}
        try:
            text = await executor(action, self._secret(action["service"]))
            return {"state": "done", "text": text}
        except PermissionError as exc:
            return {"state": "failed", "reason": "blocked", "text": str(exc)}
        except Exception as exc:  # noqa: BLE001 - an adapter failure is not a crash
            log.warning("social executor failed: %s", exc)
            return {"state": "failed", "reason": "error"}
