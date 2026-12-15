"""SQLite state for the bridge: transcript, runs, camera events, settings.

Home Assistant owns devices, areas, scenes, timers and lists. This file only
keeps what HA does not: the rolling transcript the wall panel shows, the
descriptions the vision model produced, and the brain mode.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS pipeline_runs (
  id              TEXT PRIMARY KEY,
  conversation_id TEXT,
  satellite_id    TEXT,
  source          TEXT NOT NULL DEFAULT 'voice',
  stage           TEXT NOT NULL DEFAULT 'done',
  engine          TEXT NOT NULL DEFAULT 'ha',
  input_text      TEXT NOT NULL,
  answer_text     TEXT,
  intent          TEXT,
  latency_ms      INTEGER,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pipeline_runs_created ON pipeline_runs (created_at DESC);

CREATE TABLE IF NOT EXISTS transcript (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  role       TEXT NOT NULL,
  text       TEXT NOT NULL,
  engine     TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS transcript_recent ON transcript (id DESC);

CREATE TABLE IF NOT EXISTS camera_events (
  id           TEXT PRIMARY KEY,
  camera       TEXT NOT NULL,
  label        TEXT NOT NULL DEFAULT 'person',
  sub_label    TEXT,
  score        REAL,
  zones        TEXT NOT NULL DEFAULT '[]',
  snapshot_ref TEXT,
  description  TEXT,
  spoken_to    TEXT,
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS camera_events_created ON camera_events (created_at DESC);

CREATE TABLE IF NOT EXISTS settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""

# Tables for the optional layers (web, social, music sources, library). Kept in
# step with replica/schema.sql; this copy is what the running bridge executes.
SCHEMA_LAYERS = """
CREATE TABLE IF NOT EXISTS net_checks (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  up         INTEGER NOT NULL,
  latency_ms INTEGER,
  reason     TEXT,
  checked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS net_checks_recent ON net_checks (id DESC);

CREATE TABLE IF NOT EXISTS web_turns (
  id              TEXT PRIMARY KEY,
  question        TEXT NOT NULL,
  used_web        INTEGER NOT NULL,
  degraded_reason TEXT,
  answer_text     TEXT,
  latency_ms      INTEGER,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS web_turns_recent ON web_turns (created_at DESC);

CREATE TABLE IF NOT EXISTS web_sources (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  turn_id TEXT NOT NULL REFERENCES web_turns(id) ON DELETE CASCADE,
  rank    INTEGER NOT NULL DEFAULT 0,
  title   TEXT,
  url     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS web_sources_turn ON web_sources (turn_id, rank);

CREATE TABLE IF NOT EXISTS social_services (
  service      TEXT PRIMARY KEY,
  enabled      INTEGER NOT NULL DEFAULT 0,
  read_only    INTEGER NOT NULL DEFAULT 1,
  writes_hour  INTEGER NOT NULL DEFAULT 0,
  window_start TEXT,
  updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS social_actions (
  id              TEXT PRIMARY KEY,
  service         TEXT NOT NULL,
  kind            TEXT NOT NULL,
  target          TEXT,
  payload_preview TEXT,
  payload_hash    TEXT,
  state           TEXT NOT NULL DEFAULT 'asked',
  reason          TEXT,
  asked_at        TEXT NOT NULL,
  decided_at      TEXT,
  decided_by      TEXT,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS social_actions_recent ON social_actions (created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS social_actions_one_pending
  ON social_actions (state) WHERE state = 'asked';

CREATE TABLE IF NOT EXISTS wanted_items (
  id           TEXT PRIMARY KEY,
  title        TEXT NOT NULL,
  artist       TEXT NOT NULL,
  album        TEXT,
  duration_s   INTEGER,
  played_from  TEXT,
  source_url   TEXT,
  status       TEXT NOT NULL DEFAULT 'wanted',
  offered_at   TEXT,
  declined_at  TEXT,
  bought_at    TEXT,
  added_at_lib TEXT,
  note         TEXT,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS wanted_items_status ON wanted_items (status, created_at DESC);

CREATE TABLE IF NOT EXISTS import_jobs (
  id         TEXT PRIMARY KEY,
  path       TEXT NOT NULL,
  sha256     TEXT,
  state      TEXT NOT NULL DEFAULT 'settled',
  reason     TEXT,
  wanted_id  TEXT REFERENCES wanted_items(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS import_jobs_state ON import_jobs (state, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS import_jobs_sha
  ON import_jobs (sha256) WHERE sha256 IS NOT NULL;

CREATE TABLE IF NOT EXISTS music_plays (
  id            TEXT PRIMARY KEY,
  query         TEXT NOT NULL,
  room          TEXT,
  source        TEXT,
  outcome       TEXT,
  fallback_from TEXT,
  latency_ms    INTEGER,
  matched_title TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS music_plays_recent ON music_plays (created_at DESC);
"""

DEFAULTS = {
    "brain_mode": "local",
    "brain_remote_endpoint": "",
    "quiet_hours": "23:00-07:00",
    "internet_manual_offline": "0",
    "social_off": "1",
    "guest_mode": "0",
    "music_source_order": "youtube,radio,podcast,local",
    "music_default_player": "",
    "library_auto_add": "0",
}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class _Connection(sqlite3.Connection):
    """`with Store._connect() as conn:` commits and then closes the connection.

    sqlite3's own context manager only commits; relying on refcounting to close
    leaves the file open longer than the block and hides leaks.
    """

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


class Store:
    def __init__(self, path: str, transcript_limit: int = 200) -> None:
        self.path = path
        self.transcript_limit = transcript_limit
        self._lock = threading.Lock()
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            conn.executescript(SCHEMA_LAYERS)
            for key, value in DEFAULTS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, value, now()),
                )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, factory=_Connection)
        conn.row_factory = sqlite3.Row
        # SQLite sets foreign keys per connection, so every connection turns
        # them on: without it ON DELETE CASCADE never ran.
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ------------------------------------------------------------------ runs
    def record_run(
        self,
        *,
        input_text: str,
        answer_text: str,
        engine: str,
        satellite_id: str | None = None,
        conversation_id: str | None = None,
        source: str = "voice",
        intent: str | None = None,
        latency_ms: int | None = None,
        stage: str = "done",
    ) -> str:
        run_id = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO pipeline_runs
                   (id, conversation_id, satellite_id, source, stage, engine,
                    input_text, answer_text, intent, latency_ms, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, conversation_id, satellite_id, source, stage, engine,
                 input_text, answer_text, intent, latency_ms, now()),
            )
        return run_id

    def recent_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pipeline_runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------ transcript
    def add_transcript(self, role: str, text: str, engine: str | None = None) -> None:
        if not text:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO transcript (role, text, engine, created_at) VALUES (?,?,?,?)",
                (role, text.strip(), engine, now()),
            )
            conn.execute(
                """DELETE FROM transcript WHERE id <= (
                     SELECT MAX(id) FROM transcript
                   ) - ?""",
                (self.transcript_limit,),
            )

    def recent_transcript(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM transcript ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def clear_transcript(self) -> int:
        """Delete every stored transcript row and return how many were removed."""
        with self._lock, self._connect() as conn:
            cursor = conn.execute("DELETE FROM transcript")
            return int(cursor.rowcount or 0)

    # ----------------------------------------------------------- camera events
    def upsert_camera_event(
        self,
        event_id: str,
        camera: str,
        *,
        score: float | None = None,
        zones: Iterable[str] = (),
        snapshot_ref: str | None = None,
        description: str | None = None,
        spoken_to: str | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO camera_events
                     (id, camera, label, score, zones, snapshot_ref, description,
                      spoken_to, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     score = excluded.score,
                     zones = excluded.zones,
                     snapshot_ref = COALESCE(excluded.snapshot_ref, camera_events.snapshot_ref),
                     description = COALESCE(excluded.description, camera_events.description),
                     spoken_to = COALESCE(excluded.spoken_to, camera_events.spoken_to)""",
                (event_id, camera, "person", score, json.dumps(list(zones)),
                 snapshot_ref, description, spoken_to, now()),
            )

    def recent_camera_events(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM camera_events ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        events = []
        for row in rows:
            item = dict(row)
            try:
                item["zones"] = json.loads(item.get("zones") or "[]")
            except ValueError:
                item["zones"] = []
            events.append(item)
        return events

    # -------------------------------------------------------------- settings
    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO settings (key, value, updated_at) VALUES (?,?,?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                                                  updated_at = excluded.updated_at""",
                (key, value, now()),
            )

    def flag(self, key: str, default: bool = False) -> bool:
        return self.get_setting(key, "1" if default else "0") == "1"

    def set_flag(self, key: str, value: bool) -> None:
        self.set_setting(key, "1" if value else "0")

    # --------------------------------------------------------------- net gate
    def add_net_check(self, up: bool, latency_ms: int | None, reason: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO net_checks (up, latency_ms, reason, checked_at) VALUES (?,?,?,?)",
                (1 if up else 0, latency_ms, reason, now()),
            )
            conn.execute(
                "DELETE FROM net_checks WHERE id <= (SELECT MAX(id) FROM net_checks) - 2000"
            )

    def last_net_check(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM net_checks ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    # ---------------------------------------------------------------- web turns
    def record_web_turn(
        self,
        question: str,
        *,
        used_web: bool,
        answer_text: str | None = None,
        degraded_reason: str | None = None,
        latency_ms: int | None = None,
        sources: Iterable[dict[str, str]] = (),
    ) -> str:
        turn_id = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO web_turns
                   (id, question, used_web, degraded_reason, answer_text, latency_ms, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (turn_id, question, 1 if used_web else 0, degraded_reason,
                 answer_text, latency_ms, now()),
            )
            for rank, source in enumerate(sources):
                conn.execute(
                    "INSERT INTO web_sources (turn_id, rank, title, url) VALUES (?,?,?,?)",
                    (turn_id, rank, source.get("title"), source.get("url", "")),
                )
        return turn_id

    def web_sources(self, turn_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT title, url FROM web_sources WHERE turn_id = ? ORDER BY rank", (turn_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def last_web_turn(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM web_turns ORDER BY created_at DESC LIMIT 1").fetchone()
        if not row:
            return None
        turn = dict(row)
        turn["sources"] = self.web_sources(turn["id"])
        return turn

    # ------------------------------------------------------------------- social
    def social_services(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM social_services ORDER BY service").fetchall()
        return [dict(row) for row in rows]

    def social_service(self, service: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM social_services WHERE service = ?", (service,)
            ).fetchone()
        return dict(row) if row else None

    def set_social_service(self, service: str, enabled: bool, read_only: bool | None = None) -> None:
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT read_only FROM social_services WHERE service = ?", (service,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """INSERT INTO social_services
                       (service, enabled, read_only, writes_hour, window_start, updated_at)
                       VALUES (?,?,?,0,?,?)""",
                    (service, 1 if enabled else 0, 1 if (read_only is None or read_only) else 0,
                     now(), now()),
                )
            else:
                keep_read_only = existing["read_only"] if read_only is None else (1 if read_only else 0)
                conn.execute(
                    "UPDATE social_services SET enabled = ?, read_only = ?, updated_at = ? WHERE service = ?",
                    (1 if enabled else 0, keep_read_only, now(), service),
                )

    def pending_social(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM social_actions WHERE state = 'asked' ORDER BY asked_at DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def create_social_action(
        self, *, service: str, kind: str, target: str | None,
        payload_preview: str, payload_hash: str,
    ) -> str:
        action_id = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO social_actions
                   (id, service, kind, target, payload_preview, payload_hash, state,
                    asked_at, created_at)
                   VALUES (?,?,?,?,?,?, 'asked', ?, ?)""",
                (action_id, service, kind, target, payload_preview, payload_hash, now(), now()),
            )
        return action_id

    def decide_social(self, action_id: str, state: str, *, decided_by: str | None = None,
                      reason: str | None = None,
                      from_states: tuple[str, ...] = ("asked",)) -> bool:
        """Move an action's state, guarded by the state it may move from.

        `confirmed` is deliberately not final: the action is confirmed by a
        human, then executed, then finished as done/failed. The guard stops a
        stale id from overwriting a newer decision.
        """
        placeholders = ",".join("?" for _ in from_states)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                f"""UPDATE social_actions
                    SET state = ?, decided_at = ?, decided_by = ?, reason = ?
                    WHERE id = ? AND state IN ({placeholders})""",
                (state, now(), decided_by, reason, action_id, *from_states),
            )
        return cur.rowcount > 0

    def void_pending_social(self, reason: str = "social off") -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """UPDATE social_actions SET state = 'voided', decided_at = ?, reason = ?
                   WHERE state = 'asked'""",
                (now(), reason),
            )
        return cur.rowcount

    def recent_social_actions(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM social_actions ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def social_writes_since(self, service: str, since_iso: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT COUNT(*) AS n FROM social_actions
                   WHERE service = ? AND created_at >= ? AND kind != 'read'""",
                (service, since_iso),
            ).fetchone()
        return int(row["n"]) if row else 0

    # ------------------------------------------------------------------ library
    def add_wanted(
        self, *, title: str, artist: str, album: str | None = None,
        duration_s: int | None = None, played_from: str | None = None,
        source_url: str | None = None, note: str | None = None,
    ) -> dict[str, Any]:
        item_id = str(uuid.uuid4())
        stamp = now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO wanted_items
                   (id, title, artist, album, duration_s, played_from, source_url,
                    status, offered_at, note, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?, 'wanted', ?, ?, ?, ?)""",
                (item_id, title.strip(), artist.strip(), album, duration_s,
                 played_from, source_url, stamp, note, stamp, stamp),
            )
        return self.wanted_item(item_id) or {}

    def wanted_item(self, item_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM wanted_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None

    def wanted_items(self, status: str | None = None, limit: int = 100,
                     added_since: str | None = None) -> list[dict[str, Any]]:
        clauses, params = [], []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if added_since:
            clauses.append("COALESCE(added_at_lib, created_at) >= ?")
            params.append(added_since)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM wanted_items{where} ORDER BY created_at DESC LIMIT ?", params
            ).fetchall()
        return [dict(row) for row in rows]

    def update_wanted(self, item_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"status", "note", "bought_at", "added_at_lib", "declined_at", "offered_at"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.wanted_item(item_id)
        updates["updated_at"] = now()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self._lock, self._connect() as conn:
            conn.execute(
                f"UPDATE wanted_items SET {assignments} WHERE id = ?",
                [*updates.values(), item_id],
            )
        return self.wanted_item(item_id)

    def delete_wanted(self, item_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM wanted_items WHERE id = ?", (item_id,))
        return cur.rowcount > 0

    def find_wanted_match(self, artist: str, title: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM wanted_items
                   WHERE lower(artist) = lower(?) AND lower(title) = lower(?)
                     AND status IN ('wanted','bought')
                   ORDER BY created_at DESC LIMIT 1""",
                (artist.strip(), title.strip()),
            ).fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------ imports
    def create_import(self, path: str, sha256: str | None = None) -> str:
        job_id = str(uuid.uuid4())
        stamp = now()
        with self._lock, self._connect() as conn:
            # sha256 is unique in import_jobs. A rejected file may be dropped
            # again: reuse its row instead of failing on the index.
            existing = conn.execute(
                "SELECT id FROM import_jobs WHERE sha256 = ?", (sha256,)
            ).fetchone() if sha256 else None
            if existing:
                conn.execute(
                    """UPDATE import_jobs SET path = ?, state = 'settled', reason = NULL,
                       updated_at = ? WHERE id = ?""",
                    (path, stamp, existing["id"]),
                )
                return str(existing["id"])
            conn.execute(
                """INSERT INTO import_jobs (id, path, sha256, state, created_at, updated_at)
                   VALUES (?,?,?, 'settled', ?, ?)""",
                (job_id, path, sha256, stamp, stamp),
            )
        return job_id

    def update_import(self, job_id: str, state: str, *, reason: str | None = None,
                      wanted_id: str | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """UPDATE import_jobs SET state = ?, reason = COALESCE(?, reason),
                   wanted_id = COALESCE(?, wanted_id), updated_at = ? WHERE id = ?""",
                (state, reason, wanted_id, now(), job_id),
            )

    def import_by_sha(self, sha256: str) -> dict[str, Any] | None:
        """A previous import that landed in the library. Rejected files may be retried."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM import_jobs
                   WHERE sha256 = ? AND state IN ('filed', 'scanned', 'matched')""",
                (sha256,),
            ).fetchone()
        return dict(row) if row else None

    def recent_imports(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM import_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    # -------------------------------------------------------------------- music
    def record_music_play(
        self, *, query: str, source: str | None, outcome: str | None,
        room: str | None = None, fallback_from: str | None = None,
        latency_ms: int | None = None, matched_title: str | None = None,
    ) -> str:
        play_id = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO music_plays
                   (id, query, room, source, outcome, fallback_from, latency_ms,
                    matched_title, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (play_id, query, room, source, outcome, fallback_from, latency_ms,
                 matched_title, now()),
            )
        return play_id

    def recent_music_plays(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM music_plays ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
