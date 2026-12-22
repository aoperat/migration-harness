from orchestrator.adapters.statustable import render_status_table, write_status_table

BASE = {"args": {"tobe_id": "VJC003", "asis_id": "EDC26U"}, "thread_id": "VJC003:1",
        "p1": {"difficulty": 2}, "phase2": {"a": True, "b": True, "c": True},
        "scan": {"pass": 10, "fail": 1, "critical_high": 0},
        "build": {"status": "❌ (CS1061 2건)"}, "start_time": "2026-11-04 10:00", "end_time": "2026-11-04 10:40",
        "flags": {"step5_build": True}, "fix_rounds": {"a": 1, "b": 0, "c": 0}}


def test_table_marks_unimplemented_and_flags():
    md = render_status_table(BASE)
    assert "경로: langgraph · thread=VJC003:1" in md
    assert "| 등록 | ❓ |" in md and "| Playwright | 미구현(Plan 3) |" in md
    assert "| 등록 | ✅ 기등록 |" in render_status_table({**BASE, "register": {"status": "✅ 기등록"}})
    assert "| 빌드 | ❌ (CS1061 2건) |" in md


def test_table_flag_off_build():
    s = {**BASE, "flags": {"step5_build": False}, "build": {}}
    assert "| 빌드 | ⏭ (플래그) |" in render_status_table(s)


def test_table_residual_warning():
    s = {**BASE, "check_a": {"pass": False}}
    assert "⚠️ 잔존" in render_status_table(s)


def test_table_2c_reuse_only():
    s = {**BASE, "phase2": {"a": True, "b": True}, "sp_own": {"existing": ["x"]}}
    assert "| Phase 2c | ⏭ 재사용만 |" in render_status_table(s)
    s2 = {**BASE, "phase2": {"a": True, "b": True}}
    assert "| Phase 2c | ❌ |" in render_status_table(s2)


def test_table_answer_key_row():
    s = {**BASE, "pl_sp": {"given": True, "listed": 3, "notInList": ["x"], "unused": []}}
    assert "| 정답지(GC-054) | 목록 3 · 불일치 1 · 미사용 0 |" in render_status_table(s)
    assert "| 정답지(GC-054) | ❓ |" in render_status_table(BASE)


def test_table_answer_key_not_given():
    s = {**BASE, "pl_sp": {"given": False, "listed": 0, "notInList": [], "unused": []}}
    assert "| 정답지(GC-054) | ❓ (미조회) |" in render_status_table(s)


def test_write_status_table(tmp_path):
    p = tmp_path / "sub" / "X_STATUSTABLE.md"
    write_status_table(p, BASE)
    assert p.read_text(encoding="utf-8").startswith("# VJC003 최종 상태")


def test_table_scan_unchecked_shows_reason():
    s = {**BASE, "scan": {"ran": False, "reason": "Git Bash 없음"}}
    assert "| scan | ⚠️ 미검사 (Git Bash 없음) |" in render_status_table(s)
    assert "| scan | ⚠️ 미검사 (사유 미상) |" in render_status_table({**BASE, "scan": {"ran": False}})


def test_table_sp_exec_row():
    s = {**BASE, "sp_exec": {"status": "쌍 2 · PASS 1 · DIFF 1(재사용 1) · 미검사 0"}}
    assert "| SP 실행동치 | 쌍 2 · PASS 1 · DIFF 1(재사용 1) · 미검사 0 |" in render_status_table(s)
    assert "| SP 실행동치 | ❓ |" in render_status_table(BASE)
