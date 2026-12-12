"""SQLite: operational source of truth. Tiny helpers, no ORM."""
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timezone

from backend.config import DB_PATH

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tips(id TEXT PRIMARY KEY, name TEXT, team TEXT, project TEXT, tip TEXT, phone TEXT,
  consent INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS stories(id TEXT PRIMARY KEY, headline TEXT, summary TEXT, angle TEXT, reason TEXT,
  state TEXT, satire INTEGER DEFAULT 0, reinvestigations INTEGER DEFAULT 0, target_name TEXT, target_team TEXT,
  target_phone TEXT, questions TEXT, script TEXT, script_version INTEGER DEFAULT 0, approved_version INTEGER,
  kill_reason TEXT, human_reason TEXT, editor_notes TEXT, segment TEXT, breaking INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS interviews(id TEXT PRIMARY KEY, story_id TEXT, channel TEXT, status TEXT, to_number TEXT,
  call_sid TEXT, conversation_id TEXT, questions TEXT, transcript TEXT, audio_path TEXT, error TEXT,
  created_at TEXT, completed_at TEXT);
CREATE TABLE IF NOT EXISTS claims(id TEXT PRIMARY KEY, story_id TEXT, text TEXT, kind TEXT, speaker TEXT,
  status TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, story_id TEXT, kind TEXT, ref TEXT, timestamp TEXT,
  excerpt TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS evidence(claim_id TEXT, source_id TEXT, relation TEXT,
  PRIMARY KEY(claim_id, source_id, relation));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, type TEXT, story_id TEXT,
  summary TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, story_id TEXT, kind TEXT, path TEXT, url TEXT, provider TEXT,
  latency_ms INTEGER, cache_key TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS breaking_runs(id TEXT PRIMARY KEY, story_id TEXT, phone TEXT, name TEXT, started_at TEXT,
  steps TEXT, total_ms INTEGER, status TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
"""

JSON_COLS = {
    "stories": {"questions", "editor_notes", "segment"},
    "interviews": {"questions", "transcript"},
    "events": {"data"},
    "breaking_runs": {"steps"},
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(3)}"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


_c = _conn()
_c.executescript(SCHEMA)


def _dump(table: str, row: dict) -> dict:
    cols = JSON_COLS.get(table, set())
    return {k: (json.dumps(v) if k in cols and v is not None else v) for k, v in row.items()}


def _load(table: str, row) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k in JSON_COLS.get(table, set()):
        if d.get(k):
            try:
                d[k] = json.loads(d[k])
            except (TypeError, ValueError):
                pass
    return d


def insert(table: str, **row) -> dict:
    if "created_at" in _columns(table) and "created_at" not in row:
        row["created_at"] = now()
    if "updated_at" in _columns(table) and "updated_at" not in row:
        row["updated_at"] = now()
    row = _dump(table, row)
    keys = ",".join(row)
    qs = ",".join("?" for _ in row)
    with _lock:
        cur = _c.execute(f"INSERT OR REPLACE INTO {table}({keys}) VALUES({qs})", tuple(row.values()))
        _c.commit()
    if "id" not in row:
        row["id"] = cur.lastrowid
    return get(table, row["id"]) or row


def update(table: str, id, **fields) -> dict | None:
    if "updated_at" in _columns(table):
        fields["updated_at"] = now()
    fields = _dump(table, fields)
    sets = ",".join(f"{k}=?" for k in fields)
    with _lock:
        _c.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*fields.values(), id))
        _c.commit()
    return get(table, id)


def get(table: str, id) -> dict | None:
    with _lock:
        row = _c.execute(f"SELECT * FROM {table} WHERE id=?", (id,)).fetchone()
    return _load(table, row)


def all(table: str, where: str | None = None, params: tuple = (), order: str | None = None) -> list[dict]:
    sql = f"SELECT * FROM {table}"
    if where:
        sql += f" WHERE {where}"
    if order:
        sql += f" ORDER BY {order}"
    with _lock:
        rows = _c.execute(sql, params).fetchall()
    return [_load(table, r) for r in rows]


def query(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        cur = _c.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        _c.commit()
    return [dict(r) for r in rows]


def kv_get(key: str, default=None):
    r = query("SELECT value FROM kv WHERE key=?", (key,))
    return json.loads(r[0]["value"]) if r else default


def kv_set(key: str, value) -> None:
    query("INSERT OR REPLACE INTO kv(key, value) VALUES(?, ?)", (key, json.dumps(value)))


_cols_cache: dict[str, set] = {}


def _columns(table: str) -> set:
    if table not in _cols_cache:
        with _lock:
            _cols_cache[table] = {r[1] for r in _c.execute(f"PRAGMA table_info({table})").fetchall()}
    return _cols_cache[table]
