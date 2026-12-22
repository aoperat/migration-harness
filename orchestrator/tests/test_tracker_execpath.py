import sqlite3
from pathlib import Path

import pytest

from orchestrator.adapters.tracker import TrackerRow, get_exec_path, upsert_tracker

SCHEMA = Path("state/migration.schema.sql")
MIG = Path("tools/db-migrate-006-exec-path.sql")


def make_db(tmp_path: Path) -> Path:
    db = tmp_path / "m.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    cols = [r[1] for r in conn.execute("PRAGMA table_info(tracker)")]
    if "exec_path" not in cols:  # SQLite ALTER 는 멱등 불가 → 없을 때만 적용
        conn.executescript(MIG.read_text(encoding="utf-8"))
    conn.close()
    return db


def test_upsert_records_exec_path(tmp_path):
    db = make_db(tmp_path)
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "메뉴", "2026-11-04 10:00", False, 1, 0, 1, exec_path="langgraph"))
    assert sqlite3.connect(db).execute("SELECT exec_path FROM tracker WHERE tobe_id='VJC003'").fetchone()[0] == "langgraph"


def test_bad_exec_path_rejected(tmp_path):
    db = make_db(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        upsert_tracker(db, TrackerRow("X1", "A", "", "2026-11-04 10:00", False, 0, 0, 0, exec_path="js"))


def test_get_exec_path(tmp_path):
    db = make_db(tmp_path)
    assert get_exec_path(db, "NOPE") is None
    upsert_tracker(db, TrackerRow("Y1", "A", "", "2026-11-04 10:00", False, 0, 0, 0))
    assert get_exec_path(db, "Y1") == "core"
