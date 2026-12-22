from pathlib import Path

import pytest

from orchestrator.errors import FatalNodeError
from orchestrator.nodes.phase1 import answer_key_node, phase1_node, spec_check_node
from orchestrator.runner import FakeRunner
from orchestrator.runner.claude_cli import NodeResult


class Deps:
    def __init__(self, runner, tmp):
        self.runner = runner

        class C:
            class paths:
                pass

        self.config = C()
        self.config.paths.specs_root = tmp
        self.config.paths.logs_root = tmp
        self.config.paths.commands_root = Path("C:/cmd")
        self.config.paths.tobe_root = Path("C:/tobe")
        self.config.paths.asis_2024_root = Path("C:/a24")
        self.config.paths.asis_2015_root = Path("C:/a15")


P1 = {"specCreated": True, "difficulty": 2, "reuseSP": False, "needsConfirm": False, "menuName": "m",
      "spNames": ["차세대_X_조회"], "asisFile": "a.aspx", "tsxPath": "t.tsx", "backendSkip": False,
      "backendSkipReason": "", "userCondCount": 0, "userCondRows": 0, "asisSpNames": []}

ARGS = {"tobe_id": "VJC003", "asis_id": "E", "asis_base_id": "E", "subpage": "MAIN", "tobe_path": "없음", "notes": "없음"}


def test_phase1_prompt_contains_facts_and_pl(tmp_path):
    r = FakeRunner({"phase1": [P1]}); d = Deps(r, tmp_path)
    st = {"args": ARGS, "start_time": "2026-11-04 10:00", "facts": {"taa005m": []},
          "pl_sp": {"given": True, "names": ["차세대_X_조회"], "meta": "엑셀 2026-10-11"}}
    out = phase1_node(d)(st)
    assert out["p1"]["difficulty"] == 2
    assert "사실 묶음" in r.calls[0].prompt and "차세대_X_조회" in r.calls[0].prompt
    assert r.calls[0].model == "opus" and r.calls[0].schema is not None


def test_phase1_prompt_no_facts_no_pl(tmp_path):
    r = FakeRunner({"phase1": [P1]}); d = Deps(r, tmp_path)
    st = {"args": ARGS, "start_time": "2026-11-04 10:00", "facts": {},
          "pl_sp": {"given": False, "names": []}}
    phase1_node(d)(st)
    p = r.calls[0].prompt
    assert "facts 를 확보하지 못했다" in p
    assert "프로그램 목록 SP 정답지" not in p


def test_phase1_prompt_pl_given_empty(tmp_path):
    r = FakeRunner({"phase1": [P1]}); d = Deps(r, tmp_path)
    st = {"args": ARGS, "start_time": "t", "facts": {"a": 1}, "pl_sp": {"given": True, "names": []}}
    phase1_node(d)(st)
    assert "정답지 없음" in r.calls[0].prompt


def test_phase1_prompt_paths_and_korean_unescaped(tmp_path):
    r = FakeRunner({"phase1": [P1]}); d = Deps(r, tmp_path)
    st = {"args": ARGS, "start_time": "2026-11-04 10:00", "facts": {"naming": {"prefix": "차세대_학사"}},
          "pl_sp": {"given": False, "names": []}}
    phase1_node(d)(st)
    p = r.calls[0].prompt
    assert str(tmp_path / "VJC003_SPEC.md") in p and str(tmp_path / "VJC003_MIGRATE_LOG.md") in p
    assert "시작 일시: 2026-11-04 10:00" in p
    assert "차세대_학사" in p  # tojson 이 한글을 \uXXXX 로 이스케이프하지 않는다
    assert "${" not in p


def test_phase1_failure_fatal(tmp_path):
    r = FakeRunner({"phase1": [NodeResult(ok=False, error="boom")]}); d = Deps(r, tmp_path)
    with pytest.raises(FatalNodeError):
        phase1_node(d)({"args": ARGS, "start_time": "t", "facts": {}, "pl_sp": {"given": False, "names": []}})


def test_spec_check_regex_overrides_llm(tmp_path):
    spec = tmp_path / "VJC003_SPEC.md"
    spec.write_text("## SP 목록\n기존 SP 호출만, 신규 생성 금지\n확인 필요: x\n", encoding="utf-8")
    d = Deps(FakeRunner({}), tmp_path)
    out = spec_check_node(d)({"args": {"tobe_id": "VJC003"}, "p1": {**P1, "reuseSP": False, "needsConfirm": False}})
    assert out["p1"]["reuseSP"] is True and out["p1"]["needsConfirm"] is True


def test_spec_check_regex_false_when_absent(tmp_path):
    (tmp_path / "VJC003_SPEC.md").write_text("# 화면명\n## SP 목록\n신규 생성\n", encoding="utf-8")
    d = Deps(FakeRunner({}), tmp_path)
    out = spec_check_node(d)({"args": {"tobe_id": "VJC003"},
                              "p1": {**P1, "reuseSP": True, "needsConfirm": True, "menuName": ""}})
    assert out["p1"]["reuseSP"] is False and out["p1"]["needsConfirm"] is False
    assert out["p1"]["menuName"] == "화면명"


def test_spec_check_missing_raises(tmp_path):
    d = Deps(FakeRunner({}), tmp_path)
    with pytest.raises(FatalNodeError):
        spec_check_node(d)({"args": {"tobe_id": "NOPE"}, "p1": P1})


def test_answer_key_failure_warns(tmp_path):
    r = FakeRunner({"answer_key": [NodeResult(ok=False, error="timeout")]}); d = Deps(r, tmp_path)
    out = answer_key_node(d)({"args": ARGS, "p1": P1})
    assert any("레이아웃 정답지 생성 실패" in w for w in out["warnings"])
    assert r.calls[0].agent == "layout-sample-producer"


def test_answer_key_ok_prompt(tmp_path):
    r = FakeRunner({"answer_key": ["ok"]}); d = Deps(r, tmp_path)
    out = answer_key_node(d)({"args": ARGS, "p1": P1})
    assert out["warnings"] == []
    p = r.calls[0].prompt
    assert "a.aspx" in p and str(tmp_path / "VJC003_SPEC.md") in p and "## 레이아웃 정답지" in p


# ───────────────────────── ASIS 체크리스트 (asis_model, ⑤-lite) ─────────────────────────

AM = {"found": True, "aspx": "C:/a15/GEFF/ECAC/B/KCB22S.aspx",
      "buttons": [{"id": "btnSearch", "unwired": True}], "page_load": {"auto_retrieve": True}, "grid": {"count": 1},
      "checklist": [{"id": "btn-unwired-btnSearch", "text": "btnSearch('조회') 는 OnClick 미배선", "keywords": ["btnSearch", "OnClick|미배선"]},
                    {"id": "compare-values", "text": "CompareValues 공란 보정", "keywords": ["CompareValues"]}]}


def test_phase1_prompt_includes_asis_checklist(tmp_path):
    r = FakeRunner({"phase1": [P1]}); d = Deps(r, tmp_path)
    phase1_node(d)({"args": ARGS, "start_time": "t", "facts": {"a": 1}, "pl_sp": {"given": False, "names": []}, "asis_model": AM})
    p = r.calls[0].prompt
    assert "## ASIS 구조 체크리스트 (코드 추출 — 각 항목을 SPEC 에 반드시 다룬다)" in p
    assert "[btn-unwired-btnSearch] btnSearch('조회') 는 OnClick 미배선 (키워드: btnSearch, OnClick|미배선)" in p
    assert '"unwired": true' in p and "KCB22S.aspx" in p
    assert p.index("사실 묶음") < p.index("ASIS 구조 체크리스트")                      # facts 블록 뒤


def test_phase1_prompt_asis_not_found_and_absent(tmp_path):
    r = FakeRunner({"phase1": [P1, P1]}); d = Deps(r, tmp_path)
    base = {"args": ARGS, "start_time": "t", "facts": {}, "pl_sp": {"given": False, "names": []}}
    phase1_node(d)({**base, "asis_model": {"found": False, "reason": "E.aspx 미발견", "checklist": []}})
    phase1_node(d)(base)
    assert "코드 추출 생략 — E.aspx 미발견" in r.calls[0].prompt
    assert "ASIS 구조 체크리스트" not in r.calls[1].prompt


def test_spec_check_checklist_missing_escalates(tmp_path):
    (tmp_path / "VJC003_SPEC.md").write_text("# 화면\n조회 버튼 btnSearch 는 onClick={handle}\n", encoding="utf-8")
    d = Deps(FakeRunner({}), tmp_path)
    out = spec_check_node(d)({"args": {"tobe_id": "VJC003"}, "p1": {**P1}, "asis_model": AM})
    assert out["p1"]["needsConfirm"] is True                     # 확인 필요 문구 없어도 체크리스트 누락으로 승격
    assert [c["id"] for c in out["p1"]["checklistMissing"]] == ["btn-unwired-btnSearch", "compare-values"]
    assert len(out["warnings"]) == 1 and "체크리스트 2건" in out["warnings"][0]


def test_spec_check_checklist_covered_no_escalation(tmp_path):
    (tmp_path / "VJC003_SPEC.md").write_text("# 화면\nbtnSearch OnClick 미배선 — 정상 동작 구현. CompareValues 보정 반영\n",
                                             encoding="utf-8")
    d = Deps(FakeRunner({}), tmp_path)
    out = spec_check_node(d)({"args": {"tobe_id": "VJC003"}, "p1": {**P1}, "asis_model": AM})
    assert out["p1"]["needsConfirm"] is False and out["p1"]["checklistMissing"] == [] and out["warnings"] == []
    out = spec_check_node(d)({"args": {"tobe_id": "VJC003"}, "p1": {**P1}})                  # asis_model 없음
    assert out["p1"]["checklistMissing"] == [] and out["p1"]["needsConfirm"] is False
