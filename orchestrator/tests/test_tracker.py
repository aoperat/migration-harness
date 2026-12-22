import sqlite3

import pytest

from orchestrator.adapters.tracker import (TrackerRow, append_tracker_note, append_tracker_note_once, update_tracker,
                                           upsert_tracker)

DDL = """
CREATE TABLE tracker (
    tobe_id TEXT PRIMARY KEY, asis_id TEXT NOT NULL, menu_name TEXT, completed_at TEXT,
    phase1 TEXT NOT NULL DEFAULT '⏭', phase2a TEXT NOT NULL DEFAULT '⏭', phase2b TEXT NOT NULL DEFAULT '⏭',
    phase2c TEXT NOT NULL DEFAULT '⏭', phase3 TEXT NOT NULL DEFAULT '⏭',
    scan_pass INTEGER, scan_fail INTEGER, scan_total INTEGER,
    build TEXT NOT NULL DEFAULT '⏭', playwright TEXT NOT NULL DEFAULT '⏭', register TEXT NOT NULL DEFAULT '⏭',
    notes TEXT, submodule TEXT GENERATED ALWAYS AS (SUBSTR(tobe_id, 1, 3)) VIRTUAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    spec_conflicts_checked TEXT NOT NULL DEFAULT '❓', spec_ki_checked TEXT NOT NULL DEFAULT '❓',
    spec_sp_checked TEXT NOT NULL DEFAULT '❓', spec_column_checked TEXT NOT NULL DEFAULT '❓',
    exec_path TEXT NOT NULL DEFAULT 'core');
CREATE TRIGGER tr_tracker_updated_at AFTER UPDATE ON tracker FOR EACH ROW
BEGIN UPDATE tracker SET updated_at = datetime('now') WHERE tobe_id = NEW.tobe_id; END;
"""


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "migration.db"
    with sqlite3.connect(p) as c:
        c.executescript(DDL)
    return p


def _row(db, tobe_id):
    with sqlite3.connect(db) as c:
        c.row_factory = sqlite3.Row
        return dict(c.execute("SELECT * FROM tracker WHERE tobe_id=?", (tobe_id,)).fetchone())


def test_upsert_insert_and_backend_skip(db):
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "호실관리", "2026-10-02 14:05", False, 40, 2, 42))
    r = _row(db, "VJC003")
    assert (r["phase1"], r["phase2a"], r["phase2b"], r["phase2c"], r["phase3"]) == ("✅",) * 5
    assert (r["scan_pass"], r["scan_fail"], r["scan_total"]) == (40, 2, 42)
    assert (r["build"], r["register"], r["playwright"]) == ("⏭",) * 3
    upsert_tracker(db, TrackerRow("SOC006", "X", "", "2026-10-02 15:00", True, None, None, None))
    r2 = _row(db, "SOC006")
    assert (r2["phase2a"], r2["phase2c"], r2["menu_name"], r2["scan_pass"]) == ("⏭", "⏭", None, None)


def test_upsert_conflict_keeps_menu_and_followups(db):
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "호실관리", "t1", False, 1, 0, 1))
    update_tracker(db, "VJC003", "build", "✅")
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "", "t2", False, 2, 0, 2))
    r = _row(db, "VJC003")
    assert (r["menu_name"], r["completed_at"], r["scan_pass"], r["build"]) == ("호실관리", "t2", 2, "✅")


def test_update_rejects_unknown_column(db):
    with pytest.raises(ValueError):
        update_tracker(db, "VJC003", "phase1; DROP TABLE tracker", "x")


def test_append_note(db):
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "", "t", False, None, None, None))
    append_tracker_note(db, "VJC003", "⚠️ 게이트 수동통과")
    append_tracker_note(db, "VJC003", "⚠️ 레이아웃 FAIL 2")
    assert _row(db, "VJC003")["notes"] == "⚠️ 게이트 수동통과 / ⚠️ 레이아웃 FAIL 2"


def test_missing_db_raises_and_not_created(tmp_path):
    missing = tmp_path / "nope.db"
    with pytest.raises(sqlite3.OperationalError):
        upsert_tracker(missing, TrackerRow("A", "B", "", "t", False, None, None, None))
    assert not missing.exists()


def test_rowcounts(db):
    row = TrackerRow("VJC003", "EDC26U", "", "t", False, None, None, None)
    assert upsert_tracker(db, row) == 1
    assert append_tracker_note(db, "VJC003", "n") == 1
    assert append_tracker_note(db, "NOPE", "n") == 0


def test_db_path_with_uri_special_chars(tmp_path):
    d = tmp_path / "a#b %20 한글"
    d.mkdir()
    p = d / "migration.db"
    with sqlite3.connect(p) as c:
        c.executescript(DDL)
    row = TrackerRow("X001", "A01", "", "2026-10-02 09:00", False, 1, 0, 1)
    assert upsert_tracker(p, row) == 1
    assert _row(p, "X001")["asis_id"] == "A01"
    assert not (tmp_path / "a").exists()               # '#'에서 잘린 경로로 새 DB를 만들지 않음


def test_append_tracker_note_once_is_idempotent(db):
    upsert_tracker(db, TrackerRow("VJC003", "EDC26U", "호실관리", "2026-10-02 14:05", False, 40, 2, 42))
    append_tracker_note(db, "VJC003", "기존 메모")
    assert append_tracker_note_once(db, "VJC003", "⚠️ 게이트 수동통과") == 1
    assert append_tracker_note_once(db, "VJC003", "⚠️ 게이트 수동통과") == 0
    assert append_tracker_note_once(db, "VJC003", "기존") == 1  # 부분 문자열은 같은 메모가 아니다
    assert _row(db, "VJC003")["notes"] == "기존 메모 / ⚠️ 게이트 수동통과 / 기존"
    assert append_tracker_note_once(db, "NOPE", "x") == 0
