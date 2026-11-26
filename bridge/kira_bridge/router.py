"""The routing decision that makes KIRA feel instant.

Ask Home Assistant first, every time. It answers "lights off" in a couple of
hundred milliseconds with a deterministic intent and no GPU. Only when HA says
`no_intent_match` (its word for "I don't know this one") does the text go to
Hermes, which can plan, chain tools and remember.

This ordering is the whole design. Reversing it would make every command cost a
model turn, and would make the lights depend on the GPU being awake.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from .aliases import AliasBook
from .clients import HomeAssistant, Hermes, UpstreamError
from .config import Settings
from .events import EventBus
from .reply_lint import limit_sentences, strip_promotions
from .store import Store

log = logging.getLogger("kira.router")

# Response types that mean HA understood the request and acted or answered.
ANSWERED_TYPES = {"action_done", "query_answer"}
# Error codes that mean "not my vocabulary" rather than "something broke".
NO_MATCH_CODES = {"no_intent_match", "no_valid_targets"}

PAUSED_REPLY = (
    "Thinking is paused while the machine is busy. Simple commands still work."
)
UNAVAILABLE_REPLY = (
    "I couldn't reach the brain just now. The lights and timers still work."
)
TIMEOUT_REPLY = "That's taking me longer than it should. Ask me again in a moment."

SYSTEM_BRIEF = """You are KIRA, the voice of this house. Your answer is read
aloud by a small speaker, so use one or two short sentences with no markdown,
lists, emoji or URLs. Use the Home Assistant tools for anything physical. Never
say you looked something up online. If you do not know, say so in one sentence.
{satellite}"""

# Narrow alias-lookup questions. Ordinary conversation is never intercepted.
_ALIAS_QUERY_PREFIXES = (
    "which room is ",
    "what room is ",
    "which device is ",
    "what device is ",
    "what is the alias for ",
    "what's the alias for ",
)


def _alias_query_name(text: str) -> str | None:
    """The name in "which room is X", or None for ordinary conversation."""
    query = " ".join(text.lower().strip(" ?.!").split())
    for prefix in _ALIAS_QUERY_PREFIXES:
        if query.startswith(prefix):
            return query[len(prefix):].removeprefix("the ").strip() or None
    if query.startswith("what does ") and query.endswith(" mean"):
        return query[len("what does "):-len(" mean")].removeprefix("the ").strip() or None
    return None

_MARKDOWN = [
    (re.compile(r"```.*?```", re.S), " "),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"!?\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"^\s*#{1,6}\s*", re.M), ""),
    (re.compile(r"[*_]{1,3}([^*_]+)[*_]{1,3}"), r"\1"),
    (re.compile(r"^\s*[-*+]\s+", re.M), ""),
    (re.compile(r"^\s*\d+[.)]\s+", re.M), ""),
    (re.compile(r"https?://\S+"), ""),
]


def clean_for_speech(text: str, limit: int = 480) -> str:
    """Strip anything that sounds wrong through a TTS voice."""
    out = text or ""
    for pattern, replacement in _MARKDOWN:
        out = pattern.sub(replacement, out)
    out = re.sub(r"\s+", " ", out).strip()
    out = out.strip("\"' ")
    if len(out) > limit:
        cut = out[:limit]
        # End on a sentence if one is close enough, otherwise a word.
        for stop in (". ", "! ", "? "):
            idx = cut.rfind(stop)
            if idx > limit // 2:
                return cut[: idx + 1].strip()
        return cut.rsplit(" ", 1)[0].rstrip(",;:") + "."
    return out


@dataclass
class Answer:
    text: str
    engine: str              # "ha" | "hermes" | "paused" | "offline"
    intent: str | None = None
    conversation_id: str | None = None
    latency_ms: int = 0
    fallback_reason: str | None = None

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "engine": self.engine,
            "intent": self.intent,
            "conversation_id": self.conversation_id,
            "latency_ms": self.latency_ms,
            "fallback_reason": self.fallback_reason,
        }


def _speech(payload: dict) -> str:
    response = payload.get("response") or {}
    speech = response.get("speech") or {}
    plain = speech.get("plain") or {}
    return str(plain.get("speech") or "").strip()


def _response_type(payload: dict) -> str:
    return str((payload.get("response") or {}).get("response_type") or "")


def _error_code(payload: dict) -> str:
    data = (payload.get("response") or {}).get("data") or {}
    return str(data.get("code") or "")


class KiraRouter:
    def __init__(
        self,
        settings: Settings,
        ha: HomeAssistant,
        hermes: Hermes,
        store: Store,
        bus: EventBus,
    ) -> None:
        self.settings = settings
        self.ha = ha
        self.hermes = hermes
        self.store = store
        self.bus = bus
        # Filled by the app once the optional web layer exists, so the router
        # still works with no internet stack configured.
        self.web: Any | None = None
        self.aliases = AliasBook.load(getattr(settings, "aliases_path", ""))

    async def handle(
        self,
        text: str,
        *,
        satellite_id: str | None = None,
        source: str = "voice",
        conversation_id: str | None = None,
    ) -> Answer:
        text = (text or "").strip()
        if not text:
            return Answer("I didn't catch that.", "ha")

        started = time.monotonic()
        self.bus.pipeline("thinking", text=text, satellite=satellite_id, source=source)

        # Alias questions are answered locally. A name that is not in the
        # household file is never guessed: ask which room or device was meant.
        # Other unknown names still go to Home Assistant, which owns the area
        # registry; a regex cannot tell a room from "in the evening".
        name = _alias_query_name(text)
        if name:
            canonical = self.aliases.resolve(name)
            if canonical is None:
                return self._ask_alias(name, text, satellite_id, source, started, conversation_id)
            return self._finish(
                Answer(f"{name.capitalize()} means {canonical}.", "local", "alias", conversation_id),
                text, satellite_id, source, started,
            )

        # A duplicate alias is a known word with more than one owner. Asking is
        # safer than picking whichever definition was read last.
        ambiguous = self.aliases.ambiguous_in(text)
        if ambiguous:
            return self._ask_alias(ambiguous, text, satellite_id, source, started, conversation_id)

        # Household aliases are expanded before either brain sees the text. The
        # transcript keeps what the person actually said.
        routed_text = self.aliases.expand(text)

        # ---- 1. Home Assistant's built-in intents: fast, deterministic, safe.
        try:
            payload = await self.ha.converse(
                routed_text, conversation_id=conversation_id, satellite_id=satellite_id
            )
        except UpstreamError as exc:
            log.warning("HA unreachable: %s", exc)
            payload = None

        if payload is not None:
            rtype = _response_type(payload)
            speech = clean_for_speech(_speech(payload))
            speech, promo = strip_promotions(speech)
            speech = limit_sentences(speech)
            if promo:
                log.info("reply lint removed %s from HA answer", promo)
            answer_conversation = payload.get("conversation_id") or conversation_id
            if rtype == "action_done" and not speech and promo:
                # The action happened; do not let an advert replace the receipt.
                speech = "Done."
            if rtype in ANSWERED_TYPES and speech:
                return self._finish(
                    Answer(speech, "ha", rtype, answer_conversation),
                    text, satellite_id, source, started,
                )

        # ---- 1.5 Live-data questions: only the internet can answer these.
        # The gate is the bridge's, not the model's, so a closed gate produces an
        # honest refusal instead of a confident guess.
        web = getattr(self, "web", None)
        if web is not None and web.should_look_up(text):
            result = await web.ask(text)
            speech = clean_for_speech(str(result.get("answer") or ""))
            speech, promo = strip_promotions(speech)
            speech = limit_sentences(speech)
            if promo:
                log.info("reply lint removed %s from web answer", promo)
            if result.get("used_web") and speech:
                return self._finish(
                    Answer(speech, "web", "web", conversation_id),
                    text, satellite_id, source, started,
                )
            if result.get("used_web") and promo:
                return self._finish(
                    Answer("I found a source, but it was only an advert. I won't read that out.",
                           "local", "web_unavailable", conversation_id,
                           fallback_reason="promotional_source"),
                    text, satellite_id, source, started,
                )
            reason = str(result.get("degraded_reason") or "offline")
            if reason == "manual_offline":
                line = "I can't check that live: the internet is switched off."
            elif reason in {"timeout", "offline", "dns"}:
                line = "I can't check that live: the internet is down."
            else:
                line = "I can't check that one live right now. I won't guess."
            return self._finish(
                Answer(line, "local", "web_unavailable", conversation_id,
                       fallback_reason=reason),
                text, satellite_id, source, started,
            )

        # ---- 2. Everything else goes to the agent.
        if self.store.get_setting("brain_mode") == "paused":
            return self._finish(
                Answer(PAUSED_REPLY, "paused", None, conversation_id,
                       fallback_reason="brain paused"),
                text, satellite_id, source, started,
            )

        brief = SYSTEM_BRIEF.format(
            satellite=f"The request came from {satellite_id}." if satellite_id else ""
        )
        try:
            reply = await self.hermes.chat(
                [
                    {"role": "system", "content": brief},
                    {"role": "user", "content": routed_text},
                ]
            )
        except UpstreamError as exc:
            log.warning("hermes unreachable: %s", exc)
            reason = str(exc)
            text_out = TIMEOUT_REPLY if "timeout" in reason.lower() else UNAVAILABLE_REPLY
            return self._finish(
                Answer(text_out, "offline", None, conversation_id, fallback_reason=reason),
                text, satellite_id, source, started,
            )

        cleaned = clean_for_speech(reply)
        cleaned, promo = strip_promotions(cleaned)
        cleaned = limit_sentences(cleaned)
        if promo:
            log.info("reply lint removed %s from model answer", promo)
        if not cleaned:
            fallback = "promotional reply removed" if promo else "empty model reply"
            line = ("I don't have anything useful to add." if promo
                    else "I don't have an answer for that one.")
            return self._finish(
                Answer(line, "offline", None,
                       conversation_id, fallback_reason=fallback),
                text, satellite_id, source, started,
            )
        return self._finish(
            Answer(cleaned, "hermes", None, conversation_id),
            text, satellite_id, source, started,
        )

    # ------------------------------------------------------------------ helpers
    def _ask_alias(
        self,
        name: str,
        text: str,
        satellite_id: str | None,
        source: str,
        started: float,
        conversation_id: str | None,
    ) -> Answer:
        return self._finish(
            Answer(
                self.aliases.question(name),
                "local",
                "alias",
                conversation_id,
                fallback_reason="unknown_alias",
            ),
            text, satellite_id, source, started,
        )

    def _finish(
        self,
        answer: Answer,
        text: str,
        satellite_id: str | None,
        source: str,
        started: float,
    ) -> Answer:
        answer.latency_ms = int((time.monotonic() - started) * 1000)
        self.store.record_run(
            input_text=text,
            answer_text=answer.text,
            engine=answer.engine,
            satellite_id=satellite_id,
            conversation_id=answer.conversation_id,
            source=source if source in {"voice", "text", "automation"} else "text",
            intent=answer.intent,
            latency_ms=answer.latency_ms,
        )
        self.store.add_transcript("user", text, answer.engine)
        self.store.add_transcript("kira", answer.text, answer.engine)
        self.bus.publish({
            "type": "transcript",
            "user": text,
            "kira": answer.text,
            "engine": answer.engine,
            "satellite": satellite_id,
            "latency_ms": answer.latency_ms,
        })
        self.bus.pipeline("speaking", text=answer.text, engine=answer.engine)
        return answer
