"""Room and device aliases, loaded from one household-owned file.

`config/aliases.yaml` is deliberately small enough to parse without PyYAML: two
sections, one `key: [alias, alias]` per line. The bridge expands a known alias to
its canonical phrase before asking Home Assistant. An unknown name is left
untouched and the caller can ask, rather than inventing a room.
"""

from __future__ import annotations

import re
from pathlib import Path


class AliasBook:
    def __init__(self, rooms: dict[str, list[str]] | None = None,
                 devices: dict[str, list[str]] | None = None) -> None:
        self.rooms = rooms or {}
        self.devices = devices or {}
        self._canonical: dict[str, str] = {}
        self._ambiguous: dict[str, set[str]] = {}
        for section in (self.rooms, self.devices):
            for key, names in section.items():
                canonical = key.replace("_", " ").strip().lower()
                self._remember(key.lower(), canonical)
                self._remember(canonical.lower(), canonical)
                for name in names:
                    self._remember(name, canonical)
        aliases = sorted(self._canonical, key=len, reverse=True)
        self._pattern = (
            re.compile(r"\b(?:" + "|".join(re.escape(a) for a in aliases) + r")\b", re.I)
            if aliases else None
        )

    @classmethod
    def load(cls, path: str | Path | None) -> "AliasBook":
        if not path:
            return cls()
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError:
            return cls()
        return cls.from_text(text)

    @classmethod
    def from_text(cls, text: str) -> "AliasBook":
        rooms: dict[str, list[str]] = {}
        devices: dict[str, list[str]] = {}
        section: dict[str, list[str]] | None = None
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if not line.strip():
                continue
            stripped = line.strip()
            if not line[0].isspace() and stripped.endswith(":"):
                name = stripped[:-1].strip().lower()
                section = rooms if name == "rooms" else devices if name == "devices" else None
                continue
            if section is None or ":" not in stripped:
                continue
            key, value = stripped.split(":", 1)
            key = key.strip().lower()
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                names = [part.strip().strip("'\"") for part in value[1:-1].split(",") if part.strip()]
            else:
                names = [value.strip("'\"")] if value else []
            if key:
                # A repeated key is the same target with more names, not a
                # silent replacement of the earlier list.
                section.setdefault(key, []).extend(names)
        return cls(rooms, devices)

    def _remember(self, alias: str, canonical: str) -> None:
        alias = (alias or "").strip().lower()
        if not alias:
            return
        existing = self._canonical.get(alias)
        if existing is None:
            self._canonical[alias] = canonical
        elif existing != canonical:
            self._ambiguous.setdefault(alias, {existing}).add(canonical)

    def resolve(self, name: str) -> str | None:
        """Canonical key for an alias, or None if unknown or ambiguous."""
        alias = (name or "").strip().lower()
        if alias in self._ambiguous:
            return None
        return self._canonical.get(alias)

    def ambiguous_in(self, text: str) -> str | None:
        """First ambiguous alias in an utterance, preserving what was said."""
        if not self._pattern or not self._ambiguous:
            return None
        for match in self._pattern.finditer(text or ""):
            if match.group(0).lower() in self._ambiguous:
                return match.group(0)
        return None

    def question(self, name: str) -> str:
        alias = (name or "").strip().lower()
        choices = self._ambiguous.get(alias)
        if choices:
            options = " or ".join(sorted(choices))
            return f'"{name}" could mean {options}. Which one do you mean?'
        return f'I don\'t know "{name}" yet. Which room or device do you mean?'

    def expand(self, text: str) -> str:
        if not self._pattern:
            return text

        def replace(match: re.Match[str]) -> str:
            key = match.group(0).lower()
            if key in self._ambiguous:
                return match.group(0)
            return self._canonical[key]

        return self._pattern.sub(replace, text)
