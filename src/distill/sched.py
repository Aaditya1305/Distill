"""When scheduled training is allowed to run (macOS)."""

import re
import sqlite3
import subprocess
import time

from distill import config

PERIOD = {"nightly": 86400, "weekly": 7 * 86400}
IDLE_SECS = 600
RETRY = 6 * 3600  # after a failed run


def on_ac() -> bool:
    out = subprocess.run(["pmset", "-g", "ps"], capture_output=True, text=True, check=False).stdout
    return "AC Power" in out


def idle_secs() -> float:
    out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, check=False).stdout
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
    return int(m.group(1)) / 1e9 if m else 0.0


def failed_recently(db: sqlite3.Connection, tid: int, now: float) -> bool:
    """The task's latest run failed (or is still going) less than RETRY ago."""
    row = db.execute(
        "select started_at, finished_at from runs where task_id = ? order by id desc limit 1", (tid,)
    ).fetchone()
    return bool(row) and row[1] is None and now - row[0] < RETRY


def retries(db: sqlite3.Connection, now: float) -> bool:
    """Some task's latest run failed long enough ago to try again."""
    rows = db.execute(
        "select started_at from runs r where finished_at is null and id = "
        "(select max(id) from runs where task_id = r.task_id)"
    ).fetchall()
    return any(now - r[0] >= RETRY for r in rows)


def due(db: sqlite3.Connection, cfg: config.Config) -> tuple[bool, str]:
    """(ok, reason). Checks schedule first, then the idle-and-plugged-in rule."""
    if cfg.train_schedule not in PERIOD:
        return False, "schedule is manual"
    now = time.time()
    ok = db.execute("select max(started_at) from runs where finished_at is not null").fetchone()[0] or 0
    if now - ok < PERIOD[cfg.train_schedule] and not retries(db, now):
        return False, f"last run was under a {cfg.train_schedule.removesuffix('ly')} ago"
    return free(cfg)


def free(cfg: config.Config) -> tuple[bool, str]:
    """(ok, reason) for the idle-and-plugged-in rule, when it's on."""
    if cfg.train_when == "idle_and_plugged_in":
        if not on_ac():
            return False, "on battery"
        if idle_secs() < IDLE_SECS:
            return False, "machine in use"
    return True, "due"
