import json
import sqlite3
import operator
from datetime import datetime
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
import pytest

from orchestrator.config import build_config
from orchestrator.driver import EXIT_BLOCKED, EXIT_CRASH, EXIT_OK, EXIT_PAUSED, drive
from orchestrator.errors import FatalNodeError
from orchestrator.graphs.main import Deps
from orchestrator.runner import FakeRunner
from orchestrator.runs import open_store, record_run

CLOCK = lambda: datetime(2026, 10, 2, 9, 0)  # noqa: E731


def make_cfg(tmp: Path):
    keys = ["COMMANDS_ROOT", "TOBE_ROOT", "ASIS_2024_ROOT", "ASIS_2015_ROOT", "SPECS_ROOT", "FIX_LOGS_ROOT"]
    values = {k: str(tmp / k.lower()) for k in keys}
    values.update(LOGS_ROOT=str(tmp / "logs"), DB_PATH=str(tmp / "migration.db"))
    return build_config(values, workspace_root=tmp)


class S(TypedDict, total=False):
    done: Annotated[list, operator.add]
    status: str
    decision: str


def flaky_graph(state_box):
    def a(s):
        return {"done": ["a"]}

    def b(s):
        state_box["b_calls"] += 1
        if state_box["fail_b"]:
            raise FatalNodeError("PHASE2_FAILED", "2b 실패")
        return {"done": ["b"]}

    def done(s):
        return {"status": "ok"}

    g = StateGraph(S)
    g.add_node("a", a); g.add_node("b", b); g.add_node("done", done)
    g.add_edge(START, "a"); g.add_edge(START, "b"); g.add_edge(["a", "b"], "done"); g.add_edge("done", END)
    return g


def setup(tmp_path, graph):
    deps = Deps(config=make_cfg(tmp_path), runner=FakeRunner({}), mssql=None, clock=CLOCK)
    conn, saver = open_store(tmp_path / "o.db")
    app = graph.compile(checkpointer=saver)
    record_run(conn, "T:1", "T", "running", CLOCK())
    return deps, conn, app


def result(tmp_path):
    return json.loads((tmp_path / "logs" / "T_RESULT.json").read_text(encoding="utf-8"))


def test_fatal_then_resume_reruns_only_failed_node(tmp_path):
    box = {"b_calls": 0, "fail_b": True}
    deps, conn, app = setup(tmp_path, flaky_graph(box))
    assert drive(app, {}, "T:1", conn, deps, "T") == EXIT_BLOCKED
    r = result(tmp_path)
    assert (r["status"], r["reason"]) == ("blocked", "PHASE2_FAILED")
    box["fail_b"] = False
    assert drive(app, None, "T:1", conn, deps, "T") == EXIT_OK
    assert box["b_calls"] == 2
    assert sorted(result(tmp_path)["done"]) == ["a", "b"]
    status = (tmp_path / "logs" / "T_STATUS.md").read_text(encoding="utf-8")
    assert "❌ 중단 — PHASE2_FAILED" in status


def test_crash_exit_1(tmp_path):
    def boom(s):
        raise ValueError("bug")
    g = StateGraph(S); g.add_node("x", boom); g.add_edge(START, "x"); g.add_edge("x", END)
    deps, conn, app = setup(tmp_path, g)
    assert drive(app, {}, "T:1", conn, deps, "T") == EXIT_CRASH
    assert result(tmp_path)["status"] == "crashed"


def test_interrupt_pause_and_resume(tmp_path):
    def gate(s):
        return {"decision": interrupt({"critical": 2, "specgate": "fix-logs/T_SPECGATE.md"})}
    def fin(s):
        return {"status": "ok"}
    g = StateGraph(S); g.add_node("gate", gate); g.add_node("fin", fin)
    g.add_edge(START, "gate"); g.add_edge("gate", "fin"); g.add_edge("fin", END)
    deps, conn, app = setup(tmp_path, g)
    assert drive(app, {}, "T:1", conn, deps, "T") == EXIT_PAUSED
    assert result(tmp_path)["interrupt"] == [{"critical": 2, "specgate": "fix-logs/T_SPECGATE.md"}]
    assert drive(app, Command(resume="proceed"), "T:1", conn, deps, "T") == EXIT_OK
    assert result(tmp_path)["decision"] == "proceed"
    assert conn.execute("SELECT status FROM runs WHERE thread_id='T:1'").fetchone()[0] == "ok"


def single_node(fn):
    g = StateGraph(S); g.add_node("x", fn); g.add_edge(START, "x"); g.add_edge("x", END)
    return g


def test_keyboard_interrupt_recorded_then_reraised(tmp_path):
    def ctrl_c(s):
        raise KeyboardInterrupt
    deps, conn, app = setup(tmp_path, single_node(ctrl_c))
    with pytest.raises(KeyboardInterrupt):
        drive(app, {}, "T:1", conn, deps, "T")
    assert result(tmp_path)["status"] == "interrupted"
    assert conn.execute("SELECT status FROM runs WHERE thread_id='T:1'").fetchone()[0] == "interrupted"
    assert "중단(인터럽트)" in (tmp_path / "logs" / "T_STATUS.md").read_text(encoding="utf-8")


def test_finish_failure_does_not_mask_outcome(tmp_path, capsys):
    deps, conn, app = setup(tmp_path, single_node(lambda s: {"status": "ok"}))

    class BrokenConn:                       # runs 갱신이 실패해도 결과 코드는 유지
        def execute(self, *a, **k):
            raise sqlite3.OperationalError("database is locked")

        def commit(self):
            pass

    assert drive(app, {}, "T:1", BrokenConn(), deps, "T") == EXIT_OK
    assert "database is locked" in capsys.readouterr().err
    assert result(tmp_path)["status"] == "ok"


@pytest.mark.parametrize("status,code", [("ok", EXIT_OK), ("paused", EXIT_PAUSED), ("blocked", EXIT_BLOCKED),
                                         ("running", EXIT_BLOCKED)])
def test_state_status_exit_code_table(tmp_path, status, code):
    deps, conn, app = setup(tmp_path, single_node(lambda s: {"status": status}))
    assert drive(app, {}, "T:1", conn, deps, "T") == code


def test_blocked_by_state_has_reason_key(tmp_path):
    """interrupt abort 로 끝난 blocked RESULT 도 커맨드가 읽는 reason 키를 가진다(block_reason 과 같은 값)."""
    from orchestrator.state import MigrationState
    g = StateGraph(MigrationState)
    g.add_node("x", lambda s: {"status": "blocked", "block_reason": "GATE_CRITICAL"})
    g.add_edge(START, "x"); g.add_edge("x", END)
    deps, conn, app = setup(tmp_path, g)
    assert drive(app, {}, "T:1", conn, deps, "T") == EXIT_BLOCKED
    r = result(tmp_path)
    assert r["reason"] == "GATE_CRITICAL" and r["block_reason"] == "GATE_CRITICAL"
