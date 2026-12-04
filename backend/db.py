"""SQLite storage: player profiles, edited bases, saved agent runs.

Rules: every query is parameterized (no string formatting of values -> no SQL injection);
table names are fixed in code, never taken from input.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager

from backend.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (tag TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS bases    (base_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    base_id TEXT NOT NULL, layout_hash TEXT NOT NULL, events TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS runs_by_base ON runs (base_id, created_at);
"""
MAX_RUNS_PER_BASE = 20  # old runs are pruned so the db can't be grown forever


@contextmanager
def connect():
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.db_path, timeout=10)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)


# ---------- profiles ----------
def get_profile(tag: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT data FROM profiles WHERE tag = ?", (tag,)).fetchone()
    return row[0] if row else None


def save_profile(tag: str, data_json: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO profiles (tag, data, updated_at) VALUES (?, ?, ?) "
                  "ON CONFLICT(tag) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                  (tag, data_json, time.time()))


# ---------- bases ----------
def get_base(base_id: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT data FROM bases WHERE base_id = ?", (base_id,)).fetchone()
    return row[0] if row else None


def save_base(base_id: str, data_json: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO bases (base_id, data, updated_at) VALUES (?, ?, ?) "
                  "ON CONFLICT(base_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                  (base_id, data_json, time.time()))


def list_bases() -> list[str]:
    with connect() as c:
        return [r[0] for r in c.execute("SELECT base_id FROM bases ORDER BY base_id")]


# ---------- agent runs (replay / demo safety net) ----------
def layout_hash(layout_json: str) -> str:
    return hashlib.sha256(layout_json.encode()).hexdigest()[:16]


def save_run(base_id: str, lhash: str, events: list[dict]) -> None:
    with connect() as c:
        c.execute("INSERT INTO runs (base_id, layout_hash, events, created_at) VALUES (?, ?, ?, ?)",
                  (base_id, lhash, json.dumps(events), time.time()))
        c.execute("DELETE FROM runs WHERE base_id = ? AND id NOT IN "
                  "(SELECT id FROM runs WHERE base_id = ? ORDER BY created_at DESC LIMIT ?)",
                  (base_id, base_id, MAX_RUNS_PER_BASE))


def latest_run(base_id: str) -> list[dict] | None:
    with connect() as c:
        row = c.execute("SELECT events FROM runs WHERE base_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
                        (base_id,)).fetchone()
    return json.loads(row[0]) if row else None


def recent_runs(limit: int = 200) -> list[list[dict]]:
    with connect() as c:
        rows = c.execute("SELECT events FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [json.loads(r[0]) for r in rows]
