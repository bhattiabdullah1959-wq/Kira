"""Keep ads, upsell and filler offers out of KIRA's spoken answers.

The persona already forbids selling, but a model can still produce "By the way,
try our premium plan" or a scraped page can end with a discount code. This lint
runs on every answer that leaves the router and drops the whole sentence that
carries the pitch. It is deliberately narrow: it matches phrases that are almost
always promotional, not ordinary words like "try" or "upgrade" on their own.
"""

from __future__ import annotations

import re

# (label, pattern). Labels are for logs and tests, never spoken.
PROMO_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ad",
        re.compile(
            r"\b(?:by the way|on sale|limited[- ]time|promo(?:tion| code)?|"
            r"sponsor(?:ed|ship)?|coupon|discount)\b",
            re.I,
        ),
    ),
    (
        "upsell",
        re.compile(
            r"\b(?:upgrade to|subscribe|subscription (?:plan|tier|trial|offer)|"
            r"free trial|premium (?:plan|tier)|add to cart|buy now|shop now|order now)\b",
            re.I,
        ),
    ),
    (
        "offer",
        re.compile(
            r"\b(?:anything else|can i interest you|would you like me to also|"
            r"shall i also|try (?:our|the new|it free|kira\+))\b",
            re.I,
        ),
    ),
)

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def promo_hits(text: str) -> list[str]:
    """Return the rule labels that match this text, sorted and de-duplicated."""
    return sorted({label for label, pattern in PROMO_RULES if pattern.search(text or "")})


def limit_sentences(text: str, max_sentences: int = 2) -> str:
    """Keep at most two statements, plus one clarifying question.

    The panel is read aloud; a third declarative sentence is usually the model
    warming up. A question is allowed because it is the one kind of follow-up
    that serves the request instead of pitching something.
    """
    clean = (text or "").strip()
    if not clean:
        return ""
    parts = _SENTENCE.split(clean)
    if len(parts) <= max_sentences:
        return clean
    kept = parts[:max_sentences]
    if parts[max_sentences].strip().endswith("?"):
        kept.append(parts[max_sentences])
    return " ".join(kept).strip()


def strip_promotions(text: str) -> tuple[str, list[str]]:
    """Drop sentences that pitch, upsell or add a filler offer.

    Returns the remaining text and the labels that were removed, so the caller
    can log why an answer changed without putting that detail in the transcript.
    A clean answer is returned unchanged apart from whitespace.
    """
    clean = (text or "").strip()
    if not clean:
        return "", []
    kept: list[str] = []
    removed: set[str] = set()
    for sentence in _SENTENCE.split(clean):
        hits = promo_hits(sentence)
        if hits:
            removed.update(hits)
            continue
        kept.append(sentence)
    return " ".join(kept).strip(), sorted(removed)
