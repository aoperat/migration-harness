"""state/orchestrator.db — LangGraph SqliteSaver + 페이지별 실행 이력(runs). migration.db와 분리(설계 §2)."""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from .config import REPO_ROOT

ORCH_DB = REPO_ROOT / "state" / "orchestrator.db"
LOCK_DIR = REPO_ROOT / "state" / "locks"


def open_store(db_path: Path = ORCH_DB) -> tuple[sqlite3.Connection, SqliteSaver]:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=30)
    conn.execute("CREATE TABLE IF NOT EXISTS runs (thread_id TEXT PRIMARY KEY, tobe_id TEXT NOT NULL, "
                 "started_at TEXT NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.commit()
    return conn, SqliteSaver(conn)


def new_thread_id(tobe_id: str, now: datetime) -> str:
    # 초 해상도 + 4 hex — 같은 초에 재실행(즉시 blocked 후 스크립트 재시도 등)해도 runs PK가 충돌하지 않는다
    return f"{tobe_id}:{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def record_run(conn: sqlite3.Connection, thread_id: str, tobe_id: str, status: str, now: datetime) -> None:
    ts = now.isoformat(timespec="seconds")
    conn.execute("INSERT INTO runs (thread_id, tobe_id, started_at, status, updated_at) VALUES (?,?,?,?,?)",
                 (thread_id, tobe_id, ts, status, ts))
    conn.commit()


def set_run_status(conn: sqlite3.Connection, thread_id: str, status: str, now: datetime) -> None:
    conn.execute("UPDATE runs SET status = ?, updated_at = ? WHERE thread_id = ?",
                 (status, now.isoformat(timespec="seconds"), thread_id))
    conn.commit()


def latest_thread(conn: sqlite3.Connection, tobe_id: str) -> tuple[str, str] | None:
    row = conn.execute("SELECT thread_id, status FROM runs WHERE tobe_id = ? "
                       "ORDER BY started_at DESC, rowid DESC LIMIT 1",
                       (tobe_id,)).fetchone()
    return (row[0], row[1]) if row else None
