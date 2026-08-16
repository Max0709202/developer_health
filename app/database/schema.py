"""Database schema.

The DDL lives in Python rather than a ``.sql`` data file so that PyInstaller
builds cannot ship a binary with a missing schema.  A copy is also written to
``app/database/schema.sql`` for reference and for DBA-style inspection.

Every statement is idempotent, so ``apply_schema`` doubles as the migration
entry point for a fresh database.
"""

from __future__ import annotations

SCHEMA_VERSION = 1

SCHEMA_SQL = """
-- ---------------------------------------------------------------------------
-- Key/value application settings
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Reminder definitions (both interval based and fixed clock time)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reminders (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    slug             TEXT UNIQUE,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    body             TEXT NOT NULL DEFAULT '',
    category         TEXT NOT NULL DEFAULT 'general',
    kind             TEXT NOT NULL DEFAULT 'interval'
                     CHECK (kind IN ('interval', 'fixed')),
    interval_minutes INTEGER,
    time             TEXT,
    repeat_type      TEXT NOT NULL DEFAULT 'daily'
                     CHECK (repeat_type IN ('daily', 'weekdays', 'weekends', 'once', 'interval')),
    priority         TEXT NOT NULL DEFAULT 'low'
                     CHECK (priority IN ('low', 'medium', 'high')),
    escalate         INTEGER NOT NULL DEFAULT 1,
    builtin          INTEGER NOT NULL DEFAULT 0,
    enabled          INTEGER NOT NULL DEFAULT 1,
    sort_order       INTEGER NOT NULL DEFAULT 100,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- One row per fired reminder, with the user's response
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reminder_events (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    reminder_id      INTEGER REFERENCES reminders (id) ON DELETE SET NULL,
    reminder_title   TEXT NOT NULL DEFAULT '',
    category         TEXT NOT NULL DEFAULT 'general',
    priority         TEXT NOT NULL DEFAULT 'low',
    fired_at         TEXT NOT NULL,
    responded_at     TEXT,
    action           TEXT NOT NULL DEFAULT 'pending'
                     CHECK (action IN ('pending', 'done', 'snooze', 'skip', 'ignored', 'dismissed')),
    escalation_level INTEGER NOT NULL DEFAULT 0,
    day              TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_day ON reminder_events (day);
CREATE INDEX IF NOT EXISTS idx_events_reminder ON reminder_events (reminder_id);
CREATE INDEX IF NOT EXISTS idx_events_action ON reminder_events (action);

-- ---------------------------------------------------------------------------
-- Work sessions detected from logon / unlock / input activity
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS work_sessions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at     TEXT NOT NULL,
    ended_at       TEXT,
    active_seconds INTEGER NOT NULL DEFAULT 0,
    idle_seconds   INTEGER NOT NULL DEFAULT 0,
    source         TEXT NOT NULL DEFAULT 'activity',
    day            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON work_sessions (day);

-- ---------------------------------------------------------------------------
-- Startup health check answers
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS health_checks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    day        TEXT NOT NULL,
    trigger    TEXT NOT NULL DEFAULT 'startup',
    medication TEXT CHECK (medication IN ('yes', 'no', 'later')),
    energy     INTEGER,
    stress     INTEGER,
    discomfort INTEGER,
    note       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_checks_day ON health_checks (day);

-- ---------------------------------------------------------------------------
-- Discrete health actions: water, eye breaks, posture checks, walks
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at TEXT NOT NULL,
    day       TEXT NOT NULL,
    kind      TEXT NOT NULL,
    amount    INTEGER NOT NULL DEFAULT 1,
    note      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_activity_day_kind ON activity_log (day, kind);

-- ---------------------------------------------------------------------------
-- Cached daily rollup (recomputed from the tables above)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_stats (
    day                 TEXT PRIMARY KEY,
    usage_seconds       INTEGER NOT NULL DEFAULT 0,
    breaks_taken        INTEGER NOT NULL DEFAULT 0,
    reminders_fired     INTEGER NOT NULL DEFAULT 0,
    reminders_completed INTEGER NOT NULL DEFAULT 0,
    reminders_ignored   INTEGER NOT NULL DEFAULT 0,
    reminders_snoozed   INTEGER NOT NULL DEFAULT 0,
    reminders_skipped   INTEGER NOT NULL DEFAULT 0,
    water_glasses       INTEGER NOT NULL DEFAULT 0,
    eye_breaks          INTEGER NOT NULL DEFAULT 0,
    posture_checks      INTEGER NOT NULL DEFAULT 0,
    medication_status   TEXT NOT NULL DEFAULT 'unknown',
    health_score        INTEGER NOT NULL DEFAULT 0,
    updated_at          TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Local assistant conversation history
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS assistant_log (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    asked_at TEXT NOT NULL,
    day      TEXT NOT NULL,
    question TEXT NOT NULL,
    answer   TEXT NOT NULL,
    topic    TEXT NOT NULL DEFAULT 'general'
);
"""

# Future schema changes go here as {target_version: (sql, ...)} and are applied
# in ascending order by Database._migrate().
MIGRATIONS: dict = {}
