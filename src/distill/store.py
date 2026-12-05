"""SQLite store for captures."""

import json
import sqlite3
import time
from pathlib import Path

from distill import config

SCHEMA = """
create table if not exists captures (
    id integer primary key,
    ts real not null,
    source text not null,
    user text,
    session_id text,
    request_json text not null,
    response_json text not null,
    model text,
    tokens_in integer,
    tokens_out integer,
    latency_ms integer,
    task_id integer
);
create index if not exists captures_ts on captures(ts);
create index if not exists captures_task on captures(task_id);
"""


def path() -> Path:
    return config.home() / "distill.db"


def connect(p: Path | None = None) -> sqlite3.Connection:
    p = p or path()
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("pragma journal_mode=wal")
    db.executescript(SCHEMA)
    return db


def add(db: sqlite3.Connection, c: dict) -> int:
    with db:
        cur = db.execute(
            "insert into captures (ts, source, user, session_id, request_json, response_json,"
            " model, tokens_in, tokens_out, latency_ms) values (?,?,?,?,?,?,?,?,?,?)",
            (
                c.get("ts", time.time()),
                c["source"],
                c.get("user"),
                c.get("session_id"),
                json.dumps(c["request"]),
                json.dumps(c["response"]),
                c.get("model"),
                c.get("tokens_in"),
                c.get("tokens_out"),
                c.get("latency_ms"),
            ),
        )
    return cur.lastrowid


def prune(db: sqlite3.Connection, days: int) -> int:
    """Delete raw captures older than the retention window."""
    with db:
        return db.execute("delete from captures where ts < ?", (time.time() - days * 86400,)).rowcount
