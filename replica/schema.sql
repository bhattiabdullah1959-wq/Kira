-- KIRA bridge state. SQLite, one file, single household.
-- Home Assistant remains the store of record for devices, areas, scenes,
-- timers, lists and alarms. Nothing here duplicates HA entities.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- One row per turn that reached the bridge (voice or typed).
CREATE TABLE IF NOT EXISTS pipeline_runs (
  id              TEXT PRIMARY KEY,             -- uuid4
  conversation_id TEXT,                         -- HA conversation_id, if any
  satellite_id    TEXT,                         -- assist_satellite entity or room name
  source          TEXT NOT NULL DEFAULT 'voice'
                  CHECK (source IN ('voice','text','automation')),
  stage           TEXT NOT NULL DEFAULT 'done'
                  CHECK (stage IN ('wake','listening','thinking','speaking','done','error')),
  engine          TEXT NOT NULL DEFAULT 'ha'
                  CHECK (engine IN ('ha','hermes','local','paused')),
  input_text      TEXT NOT NULL,
  answer_text     TEXT,
  intent          TEXT,
  latency_ms      INTEGER,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS pipeline_runs_created ON pipeline_runs (created_at DESC);
CREATE INDEX IF NOT EXISTS pipeline_runs_satellite ON pipeline_runs (satellite_id, created_at DESC);

-- Last N lines shown on the wall panel. Rotated by the bridge.
CREATE TABLE IF NOT EXISTS transcript (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  role       TEXT NOT NULL CHECK (role IN ('user','kira','system')),
  text       TEXT NOT NULL,
  engine     TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS transcript_recent ON transcript (id DESC);

-- Unknown-person events: what Frigate saw and what the vision model said.
CREATE TABLE IF NOT EXISTS camera_events (
  id           TEXT PRIMARY KEY,                -- Frigate event id
  camera       TEXT NOT NULL,
  label        TEXT NOT NULL DEFAULT 'person',
  sub_label    TEXT,
  score        REAL,
  zones        TEXT NOT NULL DEFAULT '[]',      -- json array
  snapshot_ref TEXT,                            -- path or url the bridge kept
  description  TEXT,
  spoken_to    TEXT,                            -- satellite that announced it
  created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS camera_events_created ON camera_events (created_at DESC);
CREATE INDEX IF NOT EXISTS camera_events_camera ON camera_events (camera, created_at DESC);

-- Brain mode: what gaming mode flips, and where the model lives.
CREATE TABLE IF NOT EXISTS settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

INSERT INTO settings (key, value) VALUES
  ('brain_mode', 'local'),
  ('brain_remote_endpoint', ''),
  ('brain_local_endpoint', 'http://ollama:11434/v1'),
  ('brain_model', 'hermes3:8b-64k'),
  ('vision_model', 'qwen2.5vl:7b'),
  ('quiet_hours', '23:00-07:00'),
  ('internet_manual_offline', '0'),
  ('social_off', '0'),
  ('music_source_order', 'youtube,radio,podcast,local'),
  ('library_auto_add', '0'),
  ('library_stores', 'bandcamp,qobuz,7digital,fma,jamendo,archive,ccmixter')
ON CONFLICT (key) DO NOTHING;

-- ============================================================ optional layers
-- Web, social, music sources and the library. Same single writer (the bridge),
-- same single household. Secrets are never stored here.

-- Internet gate history. The bridge keeps the last few thousand and prunes.
CREATE TABLE IF NOT EXISTS net_checks (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  up         INTEGER NOT NULL CHECK (up IN (0, 1)),
  latency_ms INTEGER,
  reason     TEXT CHECK (reason IS NULL OR reason IN
             ('ok','dns','timeout','manual_offline','error')),
  checked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS net_checks_recent ON net_checks (id DESC);

-- One row per gated lookup, whether or not the web was actually used.
CREATE TABLE IF NOT EXISTS web_turns (
  id              TEXT PRIMARY KEY,                 -- uuid4
  question        TEXT NOT NULL,
  used_web        INTEGER NOT NULL CHECK (used_web IN (0, 1)),
  degraded_reason TEXT CHECK (degraded_reason IS NULL OR degraded_reason IN
                  ('offline','manual_offline','timeout','blocked','error')),
  answer_text     TEXT,
  latency_ms      INTEGER,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS web_turns_recent ON web_turns (created_at DESC);

-- Where an answer came from. Empty for LOCAL KNOWLEDGE answers.
CREATE TABLE IF NOT EXISTS web_sources (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  turn_id TEXT NOT NULL REFERENCES web_turns(id) ON DELETE CASCADE,
  rank    INTEGER NOT NULL DEFAULT 0,
  title   TEXT,
  url     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS web_sources_turn ON web_sources (turn_id, rank);

-- Per-service social switches and rate counters. Disabled by default.
CREATE TABLE IF NOT EXISTS social_services (
  service      TEXT PRIMARY KEY CHECK (service IN
               ('youtube','instagram','x','reddit','discord','telegram','whatsapp','tiktok')),
  enabled      INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  read_only    INTEGER NOT NULL DEFAULT 1 CHECK (read_only IN (0, 1)),
  writes_hour  INTEGER NOT NULL DEFAULT 0,
  window_start TEXT,
  updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- Every social action KIRA took or asked to take. Payload is hashed and a short
-- preview kept; tokens never reach this table.
CREATE TABLE IF NOT EXISTS social_actions (
  id              TEXT PRIMARY KEY,                 -- uuid4 / pending id
  service         TEXT NOT NULL,
  kind            TEXT NOT NULL CHECK (kind IN
                  ('read','post','comment','reply','like','follow','dm','delete')),
  target          TEXT,
  payload_preview TEXT,
  payload_hash    TEXT,
  state           TEXT NOT NULL DEFAULT 'asked' CHECK (state IN
                  ('asked','confirmed','declined','blocked','done','failed','voided')),
  reason          TEXT,
  asked_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  decided_at      TEXT,
  decided_by      TEXT CHECK (decided_by IS NULL OR decided_by IN ('voice','ui')),
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS social_actions_recent ON social_actions (created_at DESC);
CREATE INDEX IF NOT EXISTS social_actions_state ON social_actions (state, asked_at DESC);
-- At most one action may be awaiting a human at any time.
CREATE UNIQUE INDEX IF NOT EXISTS social_actions_one_pending
  ON social_actions (state) WHERE state = 'asked';

-- The household's music shopping list. Statuses: wanted -> bought -> added.
CREATE TABLE IF NOT EXISTS wanted_items (
  id           TEXT PRIMARY KEY,
  title        TEXT NOT NULL,
  artist       TEXT NOT NULL,
  album        TEXT,
  duration_s   INTEGER,
  played_from  TEXT CHECK (played_from IS NULL OR played_from IN
               ('youtube','radio','podcast','manual','spotify')),
  source_url   TEXT,
  status       TEXT NOT NULL DEFAULT 'wanted' CHECK (status IN ('wanted','bought','added')),
  offered_at   TEXT,
  declined_at  TEXT,                                -- suppresses re-offer for 30 days
  bought_at    TEXT,
  added_at_lib TEXT,
  note         TEXT,
  created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS wanted_items_status ON wanted_items (status, created_at DESC);
CREATE INDEX IF NOT EXISTS wanted_items_lookup ON wanted_items (lower(artist), lower(title));

-- One row per file seen in the drop folder, including the ones we refused.
CREATE TABLE IF NOT EXISTS import_jobs (
  id         TEXT PRIMARY KEY,
  path       TEXT NOT NULL,
  sha256     TEXT,
  state      TEXT NOT NULL DEFAULT 'settled' CHECK (state IN
             ('settled','probed','rejected','filed','scanned','matched')),
  reason     TEXT CHECK (reason IS NULL OR reason IN
             ('corrupt','unreadable','duplicate','drm','zero_length','scan_failed','no_match')),
  wanted_id  TEXT REFERENCES wanted_items(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS import_jobs_state ON import_jobs (state, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS import_jobs_sha
  ON import_jobs (sha256) WHERE sha256 IS NOT NULL;

-- Every source the music router tried, so the badge and fallback notice are
-- facts rather than guesses.
CREATE TABLE IF NOT EXISTS music_plays (
  id            TEXT PRIMARY KEY,
  query         TEXT NOT NULL,
  room          TEXT,
  source        TEXT CHECK (source IS NULL OR source IN ('youtube','radio','podcast','local')),
  outcome       TEXT CHECK (outcome IS NULL OR outcome IN ('ok','timeout','error','skipped')),
  fallback_from TEXT,
  latency_ms    INTEGER,
  matched_title TEXT,
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS music_plays_recent ON music_plays (created_at DESC);
CREATE INDEX IF NOT EXISTS music_plays_source ON music_plays (source, created_at DESC);
