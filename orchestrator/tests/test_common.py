import pytest

from orchestrator.errors import FatalNodeError
from orchestrator.nodes.common import bare_sp, llm
from orchestrator.prompts import render
from orchestrator.runner import FakeRunner, NodeResult
from orchestrator.schemas import load_schema


def test_render_smoke():
    assert render("_smoke", name="VJC003") == "hello VJC003"


def test_schema_loads_phase1():
    assert "spNames" in load_schema("PHASE1")["properties"]


def test_bare_sp():
    assert bare_sp("[appdb1].[차세대_X]") == "차세대_X" and bare_sp("appdb1.dbo.차세대_Y") == "차세대_Y"


def test_llm_returns_output_and_metrics():
    r = FakeRunner({"phase1": [{"ok": 1}]})
    out, metrics = llm(r, "phase1", "p", model="opus", schema={"type": "object"})
    assert out == {"ok": 1} and metrics[0]["node"] == "phase1"


def test_llm_fatal_raises():
    r = FakeRunner({"phase1": [NodeResult(ok=False, error="boom", attempts=2)]})
    with pytest.raises(FatalNodeError) as e:
        llm(r, "phase1", "p", fatal="PHASE1_FAILED")
    assert e.value.reason == "PHASE1_FAILED"


def test_llm_nonfatal_returns_none():
    r = FakeRunner({"answer_key": [NodeResult(ok=False, error="x", attempts=2)]})
    out, _ = llm(r, "answer_key", "p")
    assert out is None
