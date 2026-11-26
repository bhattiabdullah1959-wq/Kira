#!/usr/bin/env python3
"""Seed a development bridge database with demo library and social rows.

This is for local proof of the panels, not for a household install: it writes
rows that look like a week of use so the Library and Social panels can be tested
with real data instead of empty states. Every row is disposable and the script
clears only the tables it owns.

    python3 scripts/seed-demo.py --db data/dev/kira.sqlite3

Start the bridge with the same KIRA_DB and then the panel through `npm run dev`
(see docs/web-social-library.md).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))

from kira_bridge.store import Store  # noqa: E402

TRACKS = [
    # title, artist, album, status, played_from
    ("Blue in Green", "Miles Davis", "Kind of Blue", "wanted", "youtube"),
    ("Aruarian Dance", "Nujabes", "Modal Soul", "wanted", "youtube"),
    ("Breathe", "Télépopmusik", "Genetic World", "wanted", "youtube"),
    ("Down the Road", "C2C", "Tetra", "bought", "local"),
    ("Teardrop", "Massive Attack", "Mezzanine", "added", "local"),
]

SOCIAL_LOG = [
    # service, kind, target, preview, final state, reason
    ("youtube", "read", None, "lofi hip hop radio", "done", None),
    ("youtube", "read", None, "massive attack teardrop live", "done", None),
    ("reddit", "comment", "r/selfhosted", "Posting my KIRA build notes.", "declined", "not now"),
    ("youtube", "comment", "KIRA CORE walkthrough", "Great install guide.", "voided", "social off"),
]


def seed(db: str) -> None:
    store = Store(db)

    # Only the demo tables, so re-running is safe and predictable.
    for table in ("wanted_items", "social_actions"):
        with store._lock, store._connect() as conn:  # noqa: SLF001 - dev tool
            conn.execute(f"DELETE FROM {table}")

    for title, artist, album, status, played_from in TRACKS:
        item = store.add_wanted(
            title=title, artist=artist, album=album, played_from=played_from,
            note="demo seed",
        )
        if status != "wanted":
            store.update_wanted(
                item["id"],
                status=status,
                bought_at="2026-11-20T18:00:00Z" if status == "bought" else None,
                added_at_lib="2026-11-22T20:30:00Z" if status == "added" else None,
            )

    for service, kind, target, preview, state, reason in SOCIAL_LOG:
        action_id = store.create_social_action(
            service=service, kind=kind, target=target,
            payload_preview=preview, payload_hash="demo-" + action_id_seed(service, kind, preview),
        )
        if state != "asked":
            store.decide_social(action_id, state, decided_by="seed", reason=reason)

    store.set_flag("social_off", False)
    store.set_social_service("youtube", enabled=True, read_only=True)
    store.set_social_service("reddit", enabled=True, read_only=True)

    wanted = store.wanted_items(limit=50)
    print(f"seeded {len(wanted)} wanted rows and {len(store.recent_social_actions())} social actions into {db}")


def action_id_seed(service: str, kind: str, preview: str) -> str:
    import hashlib

    return hashlib.sha256(f"{service}|{kind}|{preview}".encode()).hexdigest()[:12]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "dev" / "kira.sqlite3"))
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    seed(args.db)


if __name__ == "__main__":
    main()
