import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from orchestrator.args import parse_args
from orchestrator.driver import EXIT_BLOCKED, EXIT_OK, drive
from orchestrator.graphs.main import Deps, build_main_graph, status_log
from orchestrator.runner import FakeRunner
from orchestrator.runs import open_store, record_run

from orchestrator.tests.test_core_graph import Db, base_script, prepare
from orchestrator.tests.test_driver import CLOCK


class FakeDb(Db):
    """ping 결과를 바꿀 수 있는 DB 대역(나머지 조회는 test_core_graph.Db — 정상 경로)."""

    def __init__(self, ok):
        super().__init__()
        self.ok = ok

    def ping(self):
        return self.ok


def run_main(tmp_path: Path, monkeypatch, db_ok: bool, init_status: bool = True) -> int:
    cfg, _ = prepare(tmp_path, monkeypatch)
    deps = Deps(config=cfg, runner=FakeRunner(base_script() if db_ok else {}), mssql=FakeDb(db_ok), clock=CLOCK)
    conn, saver = open_store(tmp_path / "o.db")
    app = build_main_graph(deps).compile(checkpointer=saver)
    a = parse_args("-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003")
    record_run(conn, "VJC003:1", "VJC003", "running", CLOCK())
    if init_status:
        status_log(deps, "VJC003").init("VJC003", "EDC26U")       # 새 실행 시 cmd_run이 하는 일
    return drive(app, {"args": asdict(a)}, "VJC003:1", conn, deps, "VJC003")


def test_ok_path_writes_status_and_result(tmp_path, monkeypatch):
    assert run_main(tmp_path, monkeypatch, True) == EXIT_OK
    r = json.loads((tmp_path / "logs" / "VJC003_RESULT.json").read_text(encoding="utf-8"))
    assert (r["status"], r["start_time"], r["end_time"]) == ("ok", "2026-10-02 09:00", "2026-10-02 09:00")
    assert r["flags"]["spec_verify"] is True
    status = (tmp_path / "logs" / "VJC003_STATUS.md").read_text(encoding="utf-8")
    assert "■ 시작 — ASIS EDC26U → VJC003 (LangGraph)" in status and "✅ 전체 완료" in status


def test_db_fail_blocks(tmp_path, monkeypatch):
    assert run_main(tmp_path, monkeypatch, False) == EXIT_BLOCKED
    r = json.loads((tmp_path / "logs" / "VJC003_RESULT.json").read_text(encoding="utf-8"))
    assert (r["status"], r["reason"]) == ("blocked", "DB_FAIL")


def test_preflight_never_truncates_status(tmp_path, monkeypatch):
    """resume 시 preflight가 다시 돌아도 이전 타임라인(❌ 중단·↻ 재개)이 보존돼야 한다 (I1)."""
    st = tmp_path / "logs" / "VJC003_STATUS.md"
    st.parent.mkdir(parents=True)
    prev = "- [08:00] ❌ 중단 — DB_FAIL\n- [08:01] ↻ 재개\n"
    st.write_text(prev, encoding="utf-8")
    assert run_main(tmp_path, monkeypatch, True, init_status=False) == EXIT_OK
    text = st.read_text(encoding="utf-8")
    assert text.startswith(prev)
    assert "■ 시작" not in text and "✅ 전체 완료" in text


def test_main_graph_runs_register_between_build_and_finalize(tmp_path, monkeypatch):
    """GC-061 — build 뒤·finalize 앞에 register 가 한 번 돌고 결과가 RESULT.json 에 실린다."""
    calls = []

    def fake_register(deps):
        def node(state):
            calls.append("register")
            return {"register": {"ran": False, "status": "⏭ (test)"}}
        return node
    monkeypatch.setattr("orchestrator.graphs.post.register_node", fake_register)
    assert run_main(tmp_path, monkeypatch, True) == EXIT_OK
    r = json.loads((tmp_path / "logs" / "VJC003_RESULT.json").read_text(encoding="utf-8"))
    assert calls == ["register"] and r["register"]["status"] == "⏭ (test)"
    assert "| 등록 | ⏭ (test) |" in (tmp_path / "logs" / "VJC003_STATUSTABLE.md").read_text(encoding="utf-8")


def test_main_graph_runs_sp_exec_compare_before_verifier(tmp_path, monkeypatch):
    """GC-062 — core 뒤·verifier 앞에 sp_exec_compare 가 한 번 돌고 상태표에 행이 실린다."""
    calls = []

    def fake(deps):
        def node(state):
            calls.append("sp_exec_compare")
            return {"sp_exec": {"ran": False, "status": "⏭ (test)"}}
        return node
    monkeypatch.setattr("orchestrator.graphs.main.sp_exec_compare_node", fake)
    assert run_main(tmp_path, monkeypatch, True) == EXIT_OK
    assert calls == ["sp_exec_compare"]
    assert "| SP 실행동치 | ⏭ (test) |" in (tmp_path / "logs" / "VJC003_STATUSTABLE.md").read_text(encoding="utf-8")
