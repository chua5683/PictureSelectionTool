"""SQLite database layer for trips, photos, duplicate groups, preferences, and sync logs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend import config


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_organized_at TEXT
);

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    sha256 TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    source_path TEXT,
    source_type TEXT NOT NULL DEFAULT 'wifi',
    thumb_path TEXT,
    preview_path TEXT,
    file_size INTEGER NOT NULL DEFAULT 0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    taken_at TEXT,
    camera_model TEXT,
    gps_lat REAL,
    gps_lon REAL,
    phash TEXT,
    dhash TEXT,
    color_hist_json TEXT,
    metrics_json TEXT,
    quality_score REAL DEFAULT 0.0,
    group_id INTEGER REFERENCES photo_groups(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | keep | reject | archived
    is_recommended INTEGER NOT NULL DEFAULT 0,
    curated_path TEXT,
    archived_path TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(trip_id, sha256)
);

CREATE TABLE IF NOT EXISTS photo_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    group_type TEXT NOT NULL DEFAULT 'burst', -- burst | single
    recommended_photo_id INTEGER,
    selected_photo_id INTEGER,
    reviewed INTEGER NOT NULL DEFAULT 0,
    avg_similarity REAL DEFAULT 1.0,
    taken_start TEXT,
    taken_end TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS preference_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    preset_name TEXT NOT NULL DEFAULT 'balanced',
    explicit_weights_json TEXT NOT NULL,
    learned_weights_json TEXT NOT NULL,
    learning_rate REAL NOT NULL DEFAULT 0.18,
    feedback_count INTEGER NOT NULL DEFAULT 0,
    similarity_threshold REAL NOT NULL DEFAULT 0.78,
    time_window_seconds INTEGER NOT NULL DEFAULT 45,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL,
    chosen_photo_id INTEGER NOT NULL,
    rejected_photo_id INTEGER NOT NULL,
    feature_diff_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL, -- wifi | shortcut | folder | apple_photos | usb
    device_name TEXT DEFAULT '',
    total_files INTEGER NOT NULL DEFAULT 0,
    imported_files INTEGER NOT NULL DEFAULT 0,
    skipped_duplicates INTEGER NOT NULL DEFAULT 0,
    failed_files INTEGER NOT NULL DEFAULT 0,
    details TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_photos_trip_id ON photos(trip_id);
CREATE INDEX IF NOT EXISTS idx_photos_sha256 ON photos(sha256);
CREATE INDEX IF NOT EXISTS idx_photos_group_id ON photos(group_id);
CREATE INDEX IF NOT EXISTS idx_groups_trip_id ON photo_groups(trip_id);
"""

DEFAULT_EXPLICIT_WEIGHTS = {
    "sharpness": 0.30,
    "exposure": 0.20,
    "faces": 0.20,
    "composition": 0.15,
    "color": 0.15,
}

DEFAULT_LEARNED_WEIGHTS = {
    "sharpness": 0.0,
    "exposure": 0.0,
    "faces": 0.0,
    "composition": 0.0,
    "color": 0.0,
}


def init_db(db_path: Path | None = None) -> None:
    """Initialize all tables and ensure default preference profile & default trip exist."""
    config.ensure_directories()
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        row = conn.execute("SELECT id FROM preference_profile WHERE id = 1").fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO preference_profile (
                    id, preset_name, explicit_weights_json, learned_weights_json,
                    learning_rate, feedback_count, similarity_threshold, time_window_seconds, updated_at
                ) VALUES (1, 'balanced', ?, ?, 0.18, 0, 0.78, 45, ?)
                """,
                (
                    json.dumps(DEFAULT_EXPLICIT_WEIGHTS),
                    json.dumps(DEFAULT_LEARNED_WEIGHTS),
                    utc_now_iso(),
                ),
            )
        trip = conn.execute("SELECT id FROM trips LIMIT 1").fetchone()
        if not trip:
            now = utc_now_iso()
            conn.execute(
                "INSERT INTO trips (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("Camera Roll Sync", "Default album for iPhone sync and photo selection", now, now),
            )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)
