import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes import post as P
from orchestrator.nodes.post import build_node, build_route, cs_recompile_node, finalize_node, parse_build
from orchestrator.tests.test_tracker_execpath import make_db


def test_parse_build_counts_errors():
    out = "error CS1061: 'X' does not contain 'Y' [C:\a\b.csproj]\n  1 Error(s)"
    assert parse_build(out) == {"ok": False, "errors": 1, "first": "error CS1061: 'X' does not contain 'Y'"}


def test_build_route_skips_fix_on_exec_failure():
    """dotnet 미존재 등 실행 실패(errors=-1)는 LLM 수정 대상이 아니다."""
    assert build_route({"build": {"ok": False, "errors": -1}, "fix_rounds": {}}) == "finalize"
    assert build_route({"build": {"ok": False, "errors": 0}, "fix_rounds": {}}) == "build_fix"


def test_build_route_retry_limit():
    assert build_route({"build": {"ok": False}, "fix_rounds": {"build": 1}}) == "build_fix"
    assert build_route({"build": {"ok": False}, "fix_rounds": {"build": 2}}) == "finalize"
    assert build_route({"build": {"ok": True}, "fix_rounds": {}}) == "finalize"


def test_build_skipped_by_flag():
    class D:
        class config:
            class paths:
                workspace_root = Path(".")
                tobe_root = Path("C:/tobe")
    out = build_node(D())({"flags": {"step5_build": False}, "fix_rounds": {}})
    assert out["build"]["status"] == "⏭ (플래그)" and out["build"]["ok"] is True


def _deps(tmp_path, db=None):
    paths = SimpleNamespace(workspace_root=tmp_path, tobe_root=tmp_path / "tobe", logs_root=tmp_path / "logs",
                            db_path=db)
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "tobe").mkdir(exist_ok=True)
    return SimpleNamespace(config=SimpleNamespace(paths=paths), runner=None, mssql=None,
                           clock=lambda: datetime(2026, 11, 4, 12, 30))


def test_build_node_error_log(tmp_path, monkeypatch):
    d = _deps(tmp_path)
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout=b"error CS0103: The name 'x' does not exist [a.csproj]\n", stderr=b""))
    out = build_node(d)({"flags": {"step5_build": True}, "fix_rounds": {}})
    assert out["build"]["ok"] is False and out["build"]["status"].startswith("❌")
    assert "CS0103" in out["build"]["status"] and "CS0103" in out["build"]["log"]


def test_build_node_ok_and_spawn_fail(tmp_path, monkeypatch):
    d = _deps(tmp_path)
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=b"0 Error(s)", stderr=b""))
    assert build_node(d)({"flags": {"step5_build": True}})["build"]["status"].startswith("✅")

    def boom(*a, **k):
        raise OSError("no dotnet")
    monkeypatch.setattr(P.subprocess, "run", boom)
    o = build_node(d)({"flags": {"step5_build": True}})
    assert o["build"]["ok"] is False and o["build"]["status"].startswith("❌") and o["build"]["errors"] == -1
    assert build_route({**o, "fix_rounds": {}}) == "finalize"


def test_cs_recompile(tmp_path, monkeypatch):
    d = _deps(tmp_path)
    assert cs_recompile_node(d)({"args": {"tobe_id": "X"}, "verifier": {"filesChanged": ["a.tsx"]}}) == {"cs_recompile": {"ran": False}}
    assert cs_recompile_node(d)({"args": {"tobe_id": "X"}}) == {"cs_recompile": {"ran": False}}
    log = "CS_COMPILE_SUMMARY ran=1 own_errors=2 other_errors=0 projects=1 elapsed=3s reason=ok\nOWN_ERROR a.cs(1): CS1\n"
    monkeypatch.setattr(P, "run_tool", lambda *a, **k: ToolResult(True, 0, log))
    o = cs_recompile_node(d)({"args": {"tobe_id": "X"}, "verifier": {"filesChanged": ["A/B.cs"]}})
    assert o["cs_recompile"]["ran"] is True and o["cs_recompile"]["own_errors"] == 2
    assert o["warnings"]


def test_finalize(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    db = make_db(tmp_path)
    d = _deps(tmp_path, db)
    log = tmp_path / "logs" / "VJC003_MIGRATE_LOG.md"
    log.write_text("- 빌드 검증 완료 일시: (Step 5에서 기록)\n- 최종 완료 일시: (Step 7에서 기록)\n- 소요 시간: (Step 7에서 기록)\n",
                   encoding="utf-8")
    calls = []
    monkeypatch.setattr(P, "run_tool", lambda args, **k: (calls.append(Path(args[0]).name), ToolResult(True, 0))[1])
    state = {"args": {"tobe_id": "VJC003", "asis_id": "EDC26U"}, "start_time": "2026-11-04 12:00",
             "phase3_end_time": "2026-11-04 12:20", "p1": {"menuName": "메뉴"},
             "scan": {"ran": True, "pass": 10, "fail": 1, "skip": 2}, "build": {"ok": True, "status": "✅"},
             "gate_overridden": True}
    out = finalize_node(d)(state)
    assert out["status"] == "ok" and out["end_time"] == "2026-11-04 12:30"
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT exec_path, build, scan_pass, scan_total, notes FROM tracker WHERE tobe_id='VJC003'"
                        ).fetchone() == ("langgraph", "✅", 10, 13, "⚠️ 게이트 수동통과")
    assert (tmp_path / "logs" / "VJC003_STATUSTABLE.md").is_file()
    assert "전체 완료" in (tmp_path / "logs" / "VJC003_STATUS.md").read_text(encoding="utf-8")
    assert "소요 시간: 30분" in log.read_text(encoding="utf-8")
    assert calls == ["baseline-capture.py", "db-render-views.sh", "db-dump.sh"]


def test_finalize_swallows_failures(tmp_path, monkeypatch):
    d = _deps(tmp_path, tmp_path / "nope.db")
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(P, "run_tool", boom)
    out = finalize_node(d)({"args": {"tobe_id": "Z1", "asis_id": "Z"}, "start_time": "2026-11-04 12:00"})
    assert out["status"] == "ok" and len(out["warnings"]) >= 3


def test_finalize_scan_unchecked_writes_null_total(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    db = make_db(tmp_path)
    monkeypatch.setattr(P, "run_tool", lambda args, **k: ToolResult(True, 0))
    finalize_node(_deps(tmp_path, db))({"args": {"tobe_id": "VJC003", "asis_id": "EDC26U"}, "start_time": "2026-11-04 12:00",
                                        "p1": {"menuName": "메뉴"}, "scan": {"ran": False, "reason": "Git Bash 없음"}})
    row = sqlite3.connect(db).execute("SELECT scan_pass, scan_fail, scan_total FROM tracker WHERE tobe_id='VJC003'").fetchone()
    assert row == (None, None, None)
