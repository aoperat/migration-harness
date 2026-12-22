"""__main__ run/resume 경로 — STATUS 보존(I1)·resume 의미 검증(I2)·설정 오류(I5)·`--` 처리."""
import json
from typing import TypedDict

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

import orchestrator.__main__ as m
from orchestrator.config import ConfigError
from orchestrator.driver import EXIT_BLOCKED, EXIT_OK, EXIT_PAUSED
from orchestrator.graphs.main import Deps
from orchestrator.runner import FakeRunner
from orchestrator.runs import open_store

from orchestrator.tests.test_core_graph import base_script, prepare
from orchestrator.tests.test_driver import CLOCK
from orchestrator.tests.test_main_graph import FakeDb

RAW = ["--", "-AS-IS:", "/GEFF/CORP/C/EDC26U", "-TO-BE:", "/ECFF/CORP/C/VJC003"]


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """실제 메인 그래프 + 도구 대역. FakeRunner 스크립트는 전 구간 1회분 — 테스트당 완주는 최대 1번."""
    db = FakeDb(True)
    cfg, _ = prepare(tmp_path, monkeypatch)
    deps = Deps(config=cfg, runner=FakeRunner(base_script()), mssql=db, clock=CLOCK)
    monkeypatch.setattr(m, "make_deps", lambda: deps)
    monkeypatch.setattr(m, "open_store", lambda: open_store(tmp_path / "o.db"))
    monkeypatch.setattr(m, "LOCK_DIR", tmp_path / "locks")
    return db, tmp_path


def status_text(tmp_path):
    return (tmp_path / "logs" / "VJC003_STATUS.md").read_text(encoding="utf-8")


def result(tmp_path):
    return json.loads((tmp_path / "logs" / "VJC003_RESULT.json").read_text(encoding="utf-8"))


def test_run_inits_status_and_keeps_inner_double_dash(cli):
    db, tmp = cli
    assert m.main(["run"] + RAW + ["특이사항", "--", "확인"]) == EXIT_OK      # 선행 `--`만 제거
    assert "■ 시작 — ASIS EDC26U → VJC003 (LangGraph)" in status_text(tmp)
    assert result(tmp)["args"]["notes"] == "특이사항 -- 확인"


def test_resume_blocked_preserves_status_and_forbids_action(cli, capsys):
    db, tmp = cli
    db.ok = False
    assert m.cmd_run(RAW) == EXIT_BLOCKED
    db.ok = True
    assert m.cmd_resume("VJC003", "proceed") == EXIT_BLOCKED          # blocked엔 --action 금지
    assert "--action" in capsys.readouterr().err
    assert m.cmd_resume("VJC003", None) == EXIT_OK
    text = status_text(tmp)
    assert "■ 시작" in text and "❌ 중단 — DB_FAIL" in text and "↻ 재개" in text and "✅ 전체 완료" in text
    assert text.index("❌ 중단") < text.index("↻ 재개") < text.index("✅ 전체 완료")


def test_resume_finished_thread_is_refused(cli, capsys):
    db, tmp = cli
    assert m.cmd_run(RAW) == EXIT_OK
    before = status_text(tmp)
    assert m.cmd_resume("VJC003", None) == EXIT_BLOCKED
    assert "이미 종료(status=ok)" in capsys.readouterr().err
    assert status_text(tmp) == before


class PS(TypedDict, total=False):
    args: dict
    decision: str
    status: str


GATE_CALLS = {"n": 0}


def paused_graph(deps):
    def gate(s):
        GATE_CALLS["n"] += 1
        return {"decision": interrupt({"critical": 1})}

    g = StateGraph(PS)
    g.add_node("gate", gate)
    g.add_node("fin", lambda s: {"status": "ok"})
    g.add_edge(START, "gate"); g.add_edge("gate", "fin"); g.add_edge("fin", END)
    return g


def test_resume_paused_requires_action(cli, monkeypatch, capsys):
    db, tmp = cli
    monkeypatch.setattr(m, "build_main_graph", paused_graph)
    GATE_CALLS["n"] = 0
    assert m.cmd_run(RAW) == EXIT_PAUSED
    assert m.cmd_resume("VJC003", None) == EXIT_BLOCKED               # --action 없이 재실행 금지
    assert "--action" in capsys.readouterr().err
    assert GATE_CALLS["n"] == 1                            # 인터럽트 노드 재실행 안 함
    assert m.cmd_resume("VJC003", "proceed") == EXIT_OK
    assert result(tmp)["decision"] == "proceed"


def test_resume_without_args_in_checkpoint(cli, capsys):
    db, tmp = cli
    conn, _ = open_store(tmp / "o.db")
    from orchestrator.runs import record_run
    record_run(conn, "VJC003:x", "VJC003", "crashed", CLOCK())       # 체크포인트 없이 runs 행만 존재
    assert m.cmd_resume("VJC003", None) == EXIT_BLOCKED
    assert "args" in capsys.readouterr().err


@pytest.mark.parametrize("exc", [ConfigError("config.md 필수 경로 누락: TOBE_ROOT"), FileNotFoundError("config.md")])
def test_config_error_exit_2_without_traceback(monkeypatch, capsys, exc):
    def boom(*a, **k):
        raise exc
    monkeypatch.setattr(m, "load_config", boom)
    assert m.main(["graph"]) == EXIT_BLOCKED
    assert "❌ 설정 오류" in capsys.readouterr().err


def test_resume_value():
    assert m._resume_value("proceed", "a|b") == "proceed|a|b"
    assert m._resume_value("abort", None) == "abort"
    assert m._resume_value(None, None) is None


def test_lock_subcommand_acquire_busy_release(cli, capsys):
    _, tmp = cli
    lockfile = tmp / "locks" / "EDC26U.lock"
    assert m.main(["lock", "acquire", "EDC26U", "VJC003"]) == EXIT_OK
    assert lockfile.exists()
    # 별 프로세스(CLI 종료 후)에서도 잠금이 유지되어야 한다 — 같은 부모 재획득은 busy
    assert m.main(["lock", "acquire", "EDC26U", "VJC004"]) == EXIT_BLOCKED
    assert "같은 부모(EDC26U)" in capsys.readouterr().err
    # 다른 tobe_id 로는 해제 불가
    assert m.main(["lock", "release", "EDC26U", "VJC004"]) == EXIT_OK
    assert lockfile.exists()
    assert m.main(["lock", "release", "EDC26U", "VJC003"]) == EXIT_OK
    assert not lockfile.exists()
    assert m.main(["lock", "acquire", "EDC26U", "VJC004"]) == EXIT_OK
