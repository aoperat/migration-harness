"""migration.db tracker 갱신 — migrate-asis.md Step 4.5 UPSERT 및 Step 5·6·7 UPDATE와 동일 SQL."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

_UPSERT = """
INSERT INTO tracker
    (tobe_id, asis_id, menu_name, completed_at,
     phase1, phase2a, phase2b, phase2c, phase3,
     scan_pass, scan_fail, scan_total, build, playwright, register, exec_path)
VALUES (?, ?, NULLIF(?, ''), ?, '✅', ?, '✅', ?, '✅', ?, ?, ?, '⏭', '⏭', '⏭', ?)
ON CONFLICT(tobe_id) DO UPDATE SET
    asis_id = excluded.asis_id,
    menu_name = COALESCE(excluded.menu_name, menu_name),
    completed_at = excluded.completed_at,
    phase1 = excluded.phase1, phase2a = excluded.phase2a, phase2b = excluded.phase2b,
    phase2c = excluded.phase2c, phase3 = excluded.phase3,
    scan_pass = excluded.scan_pass, scan_fail = excluded.scan_fail, scan_total = excluded.scan_total,
    exec_path = excluded.exec_path
"""

UPDATABLE_COLUMNS = frozenset({"build", "playwright", "register"})


@dataclass(frozen=True)
class TrackerRow:
    tobe_id: str          # 서브페이지 접미사 포함 (예: SLD004_01)
    asis_id: str          # 서브페이지 접미사 포함
    menu_name: str        # MAIN만, 서브페이지는 ''
    completed_at: str     # PHASE3_END_TIME 'YYYY-MM-DD HH:MM'
    backend_skip: bool    # True면 phase2a·phase2c='⏭'
    scan_pass: int | None
    scan_fail: int | None
    scan_total: int | None
    exec_path: str = "core"   # prose|core|langgraph (DB 트리거가 검증)


def _connect(db_path: Path) -> sqlite3.Connection:
    # mode=rw: DB가 없으면 새로 만들지 않고 OperationalError (잘못된 경로가 빈 DB를 만드는 사고 방지)
    # as_uri(): 경로의 #·?·% 등을 퍼센트 인코딩 — as_posix() 직접 조립은 '#'에서 경로가 잘린다
    conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=rw", uri=True, timeout=30)
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def upsert_tracker(db_path: Path, row: TrackerRow) -> int:
    p2 = "⏭" if row.backend_skip else "✅"
    with closing(_connect(db_path)) as conn, conn:
        return conn.execute(_UPSERT, (row.tobe_id, row.asis_id, row.menu_name, row.completed_at,
                                      p2, p2, row.scan_pass, row.scan_fail, row.scan_total,
                                      row.exec_path)).rowcount


def update_tracker(db_path: Path, tobe_id: str, column: str, value: str) -> int:
    if column not in UPDATABLE_COLUMNS:
        raise ValueError(f"갱신 불가 컬럼: {column!r}")
    with closing(_connect(db_path)) as conn, conn:
        return conn.execute(f"UPDATE tracker SET {column} = ? WHERE tobe_id = ?", (value, tobe_id)).rowcount


def append_tracker_note(db_path: Path, tobe_id: str, note: str) -> int:
    with closing(_connect(db_path)) as conn, conn:
        return conn.execute(
            "UPDATE tracker SET notes = CASE WHEN notes IS NULL OR notes = '' THEN ? "
            "ELSE notes || ' / ' || ? END WHERE tobe_id = ?",
            (note, note, tobe_id)).rowcount


NOTE_SEP = " / "


def append_tracker_note_once(db_path: Path, tobe_id: str, note: str) -> int:
    """같은 메모(구분자 ' / ' 기준 한 조각 전체 일치)가 이미 있으면 추가하지 않는다 — resume 재실행 멱등. 추가 시 1, 아니면 0."""
    with closing(_connect(db_path)) as conn, conn:
        r = conn.execute("SELECT notes FROM tracker WHERE tobe_id = ?", (tobe_id,)).fetchone()
        if r is None or note in (r[0] or "").split(NOTE_SEP):
            return 0
        new = note if not r[0] else r[0] + NOTE_SEP + note
        return conn.execute("UPDATE tracker SET notes = ? WHERE tobe_id = ?", (new, tobe_id)).rowcount


def get_exec_path(db_path: Path, tobe_id: str) -> str | None:
    """tracker 행의 exec_path. 행이 없으면 None."""
    with closing(_connect(db_path)) as conn:
        r = conn.execute("SELECT exec_path FROM tracker WHERE tobe_id = ?", (tobe_id,)).fetchone()
    return r[0] if r else None
