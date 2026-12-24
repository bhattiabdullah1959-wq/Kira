"""Phone app access: named tokens with roles, and the guest answer path.

A phone token is one entry in `KIRA_PHONE_TOKENS`, formatted
`name:role:token` and separated by commas. Two roles:

* `owner` — full KIRA (Home Assistant intents and the house Hermes profile),
  the same answer a typed dashboard command gets.
* `guest` — questions only. The house router is never called: live questions go
  through the gated web search and the research profile (no Home Assistant
  tools, no house tokens), everything else goes straight to the research
  profile. Guest turns are not written to the household transcript.

Phone tokens are accepted only on `/api/phone/*`. The rest of the API stays
owner-token only, so a friend's token cannot reach cameras, settings or the
house WebSocket even when the bridge is exposed through a tunnel.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .reply_lint import limit_sentences, strip_promotions
from .router import clean_for_speech

log = logging.getLogger("kira.phone")

# Short tokens are guessable; refuse anything that is not at least this long.
MIN_TOKEN_CHARS = 16
_MAX_NAME_CHARS = 40
_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,%d}$" % _MAX_NAME_CHARS)
ROLES = {"owner", "guest"}

GUEST_SYSTEM = (
    "You are KIRA, a friendly voice assistant on a phone. Answer in one or two "
    "short sentences, plain spoken English, with no markdown, lists or URLs. Do "
    "not claim to control anything in a house. If you do not know, say so in "
    "one sentence."
)
GUEST_OFFLINE = "I can't reach the brain just now. Ask me again in a moment."
GUEST_NO_WEB = "I can't look that up right now, and I won't guess."


@dataclass(frozen=True)
class PhoneIdentity:
    name: str
    role: str
    token: str = ""

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


def parse_phone_tokens(raw: str) -> list[PhoneIdentity]:
    """Read `name:role:token` entries; bad entries are logged and skipped."""
    entries: list[PhoneIdentity] = []
    for item in (raw or "").split(","):
        item = item.strip()
        if not item:
            continue
        parts = item.split(":", 2)
        if len(parts) != 3:
            log.warning("ignoring phone token entry: expected name:role:token")
            continue
        name, role, token = (part.strip() for part in parts)
        role = role.lower()
        if not _NAME_RE.match(name):
            log.warning("ignoring phone token entry with an invalid name %r", name[:40])
            continue
        if role not in ROLES:
            log.warning("ignoring phone token entry for %s: role must be owner or guest", name)
            continue
        if len(token) < MIN_TOKEN_CHARS:
            log.warning(
                "ignoring phone token entry for %s: token must be at least %d characters",
                name, MIN_TOKEN_CHARS,
            )
            continue
        entries.append(PhoneIdentity(name=name, role=role, token=token))
    return entries


def identify_phone(provided: str, raw: str) -> PhoneIdentity | None:
    """The entry whose token matches, compared in constant time on bytes."""
    if not provided:
        return None
    candidate = provided.encode("utf-8")
    match: PhoneIdentity | None = None
    # Do not stop at the first match, so timing does not reveal token order.
    for entry in parse_phone_tokens(raw):
        if hmac.compare_digest(candidate, entry.token.encode("utf-8")):
            match = match or entry
    return match


class PhoneRateLimiter:
    """Sliding one-minute window per token, keyed by a digest, not the token."""

    def __init__(self, per_min: int, window_s: float = 60.0) -> None:
        self.per_min = max(1, per_min)
        self.window_s = window_s
        self._hits: dict[str, list[float]] = {}

    @staticmethod
    def _key(identity: PhoneIdentity) -> str:
        if not identity.token:
            return f"owner:{identity.name}"
        return hashlib.sha256(identity.token.encode("utf-8")).hexdigest()

    def allow(self, identity: PhoneIdentity, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        key = self._key(identity)
        recent = [stamp for stamp in self._hits.get(key, []) if now - stamp < self.window_s]
        if len(recent) >= self.per_min:
            self._hits[key] = recent
            return False
        recent.append(now)
        self._hits[key] = recent
        return True


class PhoneGate:
    """How many phone turns may run at once; extra callers are told "busy".

    One house GPU and one whisper/piper pair cannot serve an unlimited crowd:
    without a gate, friends' requests queue inside Ollama and time out one by
    one. The counter is asyncio-safe because every acquire/release runs on the
    bridge's single event loop with no await in between.
    """

    def __init__(self, max_concurrent: int) -> None:
        self.limit = max(1, max_concurrent)
        self.active = 0

    def acquire(self) -> bool:
        if self.active >= self.limit:
            return False
        self.active += 1
        return True

    def release(self) -> None:
        if self.active > 0:
            self.active -= 1


def _speakable(text: str) -> str:
    cleaned = clean_for_speech(text)
    cleaned, promo = strip_promotions(cleaned)
    if promo:
        log.info("guest reply lint removed %s from answer", promo)
    return limit_sentences(cleaned)


async def research_chat(settings: Settings, text: str) -> str:
    """Plain chat with the research profile: no house tools, no house memory."""
    if not settings.research_url:
        return ""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=3.0)) as client:
            resp = await client.post(
                f"{settings.research_url}/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.research_key}",
                    "Content-Type": "application/json",
                    # A fresh session per turn: guests never share history with
                    # each other, with the house profile or with web summaries.
                    "X-Hermes-Session-Id": f"kira-guest-{uuid.uuid4().hex}",
                },
                json={
                    "model": settings.research_model,
                    "messages": [
                        {"role": "system", "content": GUEST_SYSTEM},
                        {"role": "user", "content": text},
                    ],
                    "stream": False,
                    "temperature": 0.4,
                    "max_tokens": 160,
                },
            )
            resp.raise_for_status()
            body = resp.json()
        return str(body["choices"][0]["message"]["content"] or "").strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning("guest research chat failed: %s", exc)
        return ""


async def guest_answer(
    settings: Settings,
    web: Any,
    text: str,
    chat: Callable[[str], Awaitable[str]] | None = None,
) -> tuple[str, str]:
    """Reply for a guest. Returns `(reply, engine)` and never touches the house."""
    chat = chat or (lambda question: research_chat(settings, question))
    if web is not None and web.should_look_up(text):
        result = await web.ask(text, record=False)
        reply = _speakable(str(result.get("answer") or ""))
        if result.get("used_web") and reply:
            return reply, "web"
        return GUEST_NO_WEB, "offline"

    reply = _speakable(await chat(text))
    if reply:
        return reply, "research"

    # No brain answer: one gated lookup is a better fallback than a refusal.
    if web is not None:
        result = await web.ask(text, record=False)
        reply = _speakable(str(result.get("answer") or ""))
        if result.get("used_web") and reply:
            return reply, "web"
    return GUEST_OFFLINE, "offline"
