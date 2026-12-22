from pathlib import Path

import pytest

from orchestrator.nodes.gate import (gate_after_confirm_route, gate_confirm_node, gate_critical_interrupt,
                                     gate_fix_route, gate_interrupt_route, gate_lite_node, gate_lite_route,
                                     gate_route, missing_candidates_sql, missing_interrupt_payload,
                                     missing_obj_pre_node, missing_route, pl_conflict_findings,
                                     spec_autofix_node, spec_gate_node)
from orchestrator.prompts import render
from orchestrator.runner import NodeResult


# ── 공용 가짜 deps ──
class FakeRunner:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def run(self, spec):
        self.calls.append(spec)
        out = self.outputs.pop(0)
        if out is None:
            return NodeResult(ok=False, error="boom", attempts=2)
        return NodeResult(ok=True, output=out, metrics=[{"node": spec.name}])


class FakeMssql:
    def __init__(self, rows=None, exc=None):
        self.rows, self.exc, self.sql = rows or [], exc, []

    def query(self, sql, params=()):
        self.sql.append(sql)
        if self.exc:
            raise self.exc
        return self.rows


def make_deps(tmp_path, runner=None, mssql=None):
    class P:
        specs_root = tmp_path / "specs"
        fix_logs_root = tmp_path / "fix-logs"
        commands_root = tmp_path / "cmd"
        db_path = tmp_path / "migration.db"

    class C:
        paths = P

    class D:
        config = C

    D.runner = runner
    D.mssql = mssql
    return D


ARGS = {"tobe_id": "VJC003", "subpage": "MAIN", "asis_id": "KJC03S"}
P1 = {"difficulty": 1, "reuseSP": False, "needsConfirm": False, "userCondCount": 0, "userCondRows": 0,
      "asisFile": "C:/asis/KJC03S.aspx", "spNames": ["차세대_산학_X_조회"], "asisSpNames": ["appdb1.산학_X_조회"]}
GATE_OK = {"verdict": "PASS", "critical": 0, "high": 1, "low": 0,
           "findings": [{"severity": "High", "title": "h1", "detail": "d", "recommendation": "r"}]}
GATE_BAD = {"verdict": "FAIL", "critical": 1, "high": 1, "low": 1,
            "findings": [{"severity": "Critical", "title": "c1", "detail": "d", "recommendation": "r"},
                         {"severity": "High", "title": "h1", "detail": "d", "recommendation": "r"},
                         {"severity": "Low", "title": "l1", "detail": "d", "recommendation": "r"}]}


# ── 플랜 원문 테스트 ──
def test_gate_route_triggers():
    base = {"flags": {"spec_verify": True}, "p1": {"difficulty": 1, "reuseSP": False, "needsConfirm": False,
            "userCondCount": 0, "userCondRows": 0}, "equiv": {"same": []}, "pl_sp": {"notInList": []}}
    assert gate_route(base) == "gate_lite"
    assert gate_route({**base, "pl_sp": {"notInList": ["x"]}}) == "spec_gate"
    assert gate_route({**base, "p1": {**base["p1"], "difficulty": 3}}) == "spec_gate"
    assert gate_route({**base, "flags": {"spec_verify": False}}) == "sp_ownership"


def test_pl_conflict_findings_filter():
    g = {"critical": 0, "findings": [{"severity": "High", "title": "PL_CONFLICT: TEC008 출력출력"}, {"severity": "Low", "title": "x"}]}
    assert len(pl_conflict_findings(g)) == 1


def test_missing_payload_shape():
    p = missing_interrupt_payload("VJC003", [{"object": "tke217h", "kind": "table", "referencedBy": "sp", "usage": "u"}], "fix-logs/x.md")
    assert p["point"] == "MISSING_OBJECTS" and set(p["actions"]) == {"recheck", "proceed", "abort"}


def test_missing_candidates_sql_is_select_only():
    assert missing_candidates_sql(["차세대_A", "차세대_B"]).lstrip().upper().startswith("SELECT")


# ── 추가 테스트 ──
def test_gate_route_user_cond_gap_and_equiv():
    base = {"flags": {"spec_verify": True}, "p1": {"difficulty": 1}, "equiv": {"same": []}, "pl_sp": {"notInList": []}}
    assert gate_route({**base, "p1": {"difficulty": 1, "userCondCount": 2, "userCondRows": 1}}) == "spec_gate"
    assert gate_route({**base, "p1": {"difficulty": 1, "userCondCount": 2, "userCondRows": None}}) == "spec_gate"
    assert gate_route({**base, "p1": {"difficulty": 1, "userCondCount": 2, "userCondRows": 2}}) == "gate_lite"
    assert gate_route({**base, "equiv": {"same": [{"tobeSp": "x"}]}}) == "spec_gate"
    assert gate_route({**base, "p1": {"difficulty": 1, "reuseSP": True}}) == "spec_gate"
    assert gate_route({**base, "equiv": None, "pl_sp": None}) == "gate_lite"


def test_missing_candidates_sql_escapes_quote_and_filters():
    sql = missing_candidates_sql(["a'b"])
    assert "N'a''b'" in sql and "referenced_id IS NULL" in sql
    assert "referenced_server_name IS NULL" in sql and "NOT LIKE '#%'" in sql
    for bad in ("INSERT", "UPDATE ", "DELETE", "CREATE", "ALTER", "DROP", "EXEC"):
        assert bad not in sql.upper()


def _spec(tmp_path, body):
    d = tmp_path / "specs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "VJC003_SPEC.md").write_text(body, encoding="utf-8")


DB_META = ("## DB 메타 — SP 명명 고정\n\n| 세그먼트 | 값 |\n|---|---|\n| 6세그먼트 | 차세대_산학_연구관리_과제관리_과제등록 |\n"
           "확정 SP: `차세대_산학_연구관리_과제관리_과제등록_조회`, `Retrieve()` 원천\n\n")


def test_gate_lite_filled_spec_does_not_escalate(tmp_path):
    detail = "### 조회조건\n" + ("- 연도 DDL 기본값 당해연도, 학기 E82 DDLCommCdCtrl P6=Y 로 전달한다.\n" * 12)
    assert len(detail.encode("utf-8")) > 700
    _spec(tmp_path, "# VJC003 SPEC\n\n## 특이사항\n없음\n\n" + DB_META + "## [SUBPAGE: MAIN]\n" + detail + "\n## 레이아웃 정답지\n|a|b|\n")
    out = gate_lite_node(make_deps(tmp_path))({"args": ARGS, "p1": P1})
    gl = out["gate_lite"]
    assert gl["dbMetaFilled"] is True and gl["specByteLen"] > 600
    assert gl["escalate"] is False and gl["reason"] == ""
    assert gate_lite_route(out) == "sp_ownership"


def test_gate_lite_empty_spec_escalates(tmp_path):
    _spec(tmp_path, "")
    out = gate_lite_node(make_deps(tmp_path))({"args": ARGS, "p1": P1})
    assert out["gate_lite"]["escalate"] is True and out["gate_lite"]["dbMetaFilled"] is False
    assert out["gate_lite"]["reason"]
    assert gate_lite_route(out) == "spec_gate"


def test_gate_lite_missing_spec_file_escalates(tmp_path):
    out = gate_lite_node(make_deps(tmp_path))({"args": ARGS, "p1": P1})
    assert out["gate_lite"]["escalate"] is True


def test_gate_lite_todo_in_db_meta_escalates(tmp_path):
    detail = "x" * 900
    _spec(tmp_path, "## DB 메타 — SP 명명 고정\n| 확정 SP | TODO |\n차세대_산학_연구관리_과제관리_과제등록_조회 미확정 확인 필요\n"
                    "## [SUBPAGE: MAIN]\n" + detail + "\n")
    out = gate_lite_node(make_deps(tmp_path))({"args": ARGS, "p1": P1})
    assert out["gate_lite"]["dbMetaFilled"] is False and out["gate_lite"]["escalate"] is True


def test_gate_lite_subpage_section(tmp_path):
    _spec(tmp_path, DB_META + "## [SUBPAGE: MAIN]\n" + "y" * 50 + "\n## [SUBPAGE: _02] 첨부\n" + "z" * 800 + "\n## 마이그레이션 로그 초안\n")
    out = gate_lite_node(make_deps(tmp_path))({"args": {**ARGS, "subpage": "_02"}, "p1": P1})
    assert 800 <= out["gate_lite"]["specByteLen"] < 900 and out["gate_lite"]["escalate"] is False


def test_gate_fix_route():
    assert gate_fix_route({"gate": GATE_BAD}) == "spec_autofix"
    assert gate_fix_route({"gate": GATE_OK}) == "sp_ownership"
    pl = {**GATE_OK, "findings": [{"severity": "High", "title": "PL_CONFLICT: x", "detail": "", "recommendation": ""}]}
    assert gate_fix_route({"gate": pl}) == "pl_conflict_interrupt"
    assert gate_fix_route({"gate": pl, "pl_conflict_override": True}) == "sp_ownership"


def test_gate_after_confirm_route_three_way():
    pl = {**GATE_OK, "findings": [{"severity": "High", "title": "PL_CONFLICT: x"}]}
    assert gate_after_confirm_route({"gate": GATE_BAD}) == "gate_critical_interrupt"
    assert gate_after_confirm_route({"gate": {**GATE_BAD, "findings": pl["findings"]}}) == "gate_critical_interrupt"
    assert gate_after_confirm_route({"gate": pl}) == "pl_conflict_interrupt"
    assert gate_after_confirm_route({"gate": pl, "pl_conflict_override": True}) == "sp_ownership"
    assert gate_after_confirm_route({"gate": GATE_OK}) == "sp_ownership"


def test_gate_interrupt_route():
    assert gate_interrupt_route({"status": "blocked", "fix_rounds": {"gate_recheck": 1}}) == "END"
    assert gate_interrupt_route({"fix_rounds": {"gate_recheck": 1}}) == "spec_gate"
    assert gate_interrupt_route({"fix_rounds": {"gate_recheck": 1}, "gate_overridden": True}) == "sp_ownership"
    assert gate_interrupt_route({"fix_rounds": {"gate_recheck": 0, "pl_recheck": 1}}) == "facts"
    assert gate_interrupt_route({"fix_rounds": {"pl_recheck": 1}, "pl_conflict_override": True}) == "sp_ownership"
    assert gate_interrupt_route({"fix_rounds": {"missing_recheck": 1}}) == "missing_obj_pre"
    assert gate_interrupt_route({"fix_rounds": {"missing_recheck": 1}, "missing_ack": True}) == "sp_ownership"
    assert gate_interrupt_route({}) == "sp_ownership"


def test_gate_interrupt_route_proceed_then_pl_conflict():
    """I4 — GATE_CRITICAL proceed 뒤 같은 게이트 결과의 PL_CONFLICT 는 사람 판단(pl_conflict_interrupt)으로."""
    pl = {"findings": [{"severity": "High", "title": "PL_CONFLICT: A ↔ B"}]}
    assert gate_interrupt_route({"gate": pl, "gate_overridden": True, "fix_rounds": {"gate_recheck": 0}}) == "pl_conflict_interrupt"
    assert gate_interrupt_route({"gate": pl, "gate_overridden": True, "pl_conflict_override": True}) == "sp_ownership"
    assert gate_interrupt_route({"gate": {"findings": []}, "gate_overridden": True}) == "sp_ownership"
    assert gate_interrupt_route({"gate": pl, "status": "blocked"}) == "END"


def test_missing_route():
    assert missing_route({"missing_pre": {"missing": [{"object": "t"}]}}) == "missing_interrupt"
    assert missing_route({"missing_pre": {"missing": [{"object": "t"}]}, "missing_ack": True}) == "gate_route"
    assert missing_route({"missing_pre": {"missing": []}}) == "gate_route"
    assert missing_route({}) == "gate_route"


def test_gate_critical_interrupt_is_interrupt_node():
    # interrupt() 는 그래프 밖에서 호출하면 예외 — 노드가 실제로 interrupt 를 부르는지만 확인한다
    with pytest.raises(RuntimeError):
        gate_critical_interrupt({"args": ARGS, "gate": GATE_BAD})


# ── missing_obj_pre ──
def test_missing_obj_pre_skips_backend_skip(tmp_path):
    m = FakeMssql()
    out = missing_obj_pre_node(make_deps(tmp_path, mssql=m))({"args": ARGS, "p1": {**P1, "backendSkip": True}})
    assert out["missing_pre"]["missing"] == [] and m.sql == [] and out["fix_rounds"] == {"missing_recheck": 0}


def test_missing_obj_pre_no_rows_no_llm(tmp_path):
    r = FakeRunner([])
    out = missing_obj_pre_node(make_deps(tmp_path, runner=r, mssql=FakeMssql([])))({"args": ARGS, "p1": P1})
    assert out["missing_pre"]["dbOk"] is True and out["missing_pre"]["missing"] == [] and r.calls == []


def test_missing_obj_pre_db_error_warns(tmp_path):
    out = missing_obj_pre_node(make_deps(tmp_path, mssql=FakeMssql(exc=RuntimeError("down"))))({"args": ARGS, "p1": P1})
    assert out["missing_pre"]["dbOk"] is False and any("DB" in w for w in out["warnings"])


def test_missing_obj_pre_llm_judges_and_writes_md(tmp_path):
    rows = [{"referenced_by": "산학_X_조회", "obj": "tke217d", "sch": "appdb1", "db": "", "kind": ""},
            {"referenced_by": "산학_X_조회", "obj": "prcsendsms", "sch": "appsms", "db": "", "kind": ""}]
    judged = {"missing": [{"object": "appdb1.tke217d", "kind": "table", "referencedBy": "산학_X_조회", "usage": "FROM tke217d a"},
                          {"object": "appsms.prcsendsms", "kind": "external-db", "referencedBy": "산학_X_조회", "usage": "exec"}],
              "dynamicSqlSps": ["산학_X_조회"]}
    r = FakeRunner([judged])
    m = FakeMssql(rows)
    out = missing_obj_pre_node(make_deps(tmp_path, runner=r, mssql=m))({"args": ARGS, "p1": P1})
    mp = out["missing_pre"]
    assert [x["object"] for x in mp["missing"]] == ["appdb1.tke217d"]
    assert [x["object"] for x in mp["external"]] == ["appsms.prcsendsms"]
    assert mp["dynamicSqlSps"] == ["산학_X_조회"] and out["fix_rounds"] == {"missing_recheck": 0}
    assert "N'산학_X_조회'" in m.sql[0]  # appdb1. 접두 제거
    assert r.calls[0].name == "missing_judge" and "appdb1.tke217d" in r.calls[0].prompt
    md = (tmp_path / "fix-logs" / "VJC003_MISSINGOBJ.md").read_text(encoding="utf-8")
    assert "tke217d" in md and "prcsendsms" not in md
    assert missing_route(out) == "missing_interrupt"


def test_missing_obj_pre_target_sp_missing_without_llm(tmp_path):
    rows = [{"referenced_by": "(호출 대상 — 화면에서 직접 호출)", "obj": "산학_X_조회", "sch": "", "db": "", "kind": "proc"}]
    r = FakeRunner([])
    out = missing_obj_pre_node(make_deps(tmp_path, runner=r, mssql=FakeMssql(rows)))({"args": ARGS, "p1": P1})
    assert out["missing_pre"]["missing"][0]["kind"] == "proc" and r.calls == []
    assert (tmp_path / "fix-logs" / "VJC003_MISSINGOBJ.md").exists()


def test_missing_obj_pre_llm_failure_keeps_candidates(tmp_path):
    rows = [{"referenced_by": "산학_X_조회", "obj": "tke217d", "sch": "", "db": ""}]
    out = missing_obj_pre_node(make_deps(tmp_path, runner=FakeRunner([None]), mssql=FakeMssql(rows)))({"args": ARGS, "p1": P1})
    assert out["missing_pre"]["missing"][0]["kind"] == "unknown" and out["warnings"]


# ── spec_gate / autofix / confirm ──
def _state(**kw):
    return {"args": ARGS, "p1": P1, "equiv": {"same": [], "cross": []}, "pl_sp": {"names": [], "notInList": []}, **kw}


def test_spec_gate_node_resets_rechecks(tmp_path):
    r = FakeRunner([GATE_OK])
    out = spec_gate_node(make_deps(tmp_path, runner=r))(_state())
    assert out["gate"] == GATE_OK and out["fix_rounds"] == {"gate_recheck": 0, "pl_recheck": 0}
    assert r.calls[0].agent == "spec-verifier" and r.calls[0].schema["required"][0] == "verdict"
    assert (tmp_path / "fix-logs" / "VJC003_SPECGATE.md").exists()


def test_spec_gate_node_fatal():
    from orchestrator.errors import FatalNodeError
    with pytest.raises(FatalNodeError):
        spec_gate_node(make_deps(Path("."), runner=FakeRunner([None])))(_state())


def test_spec_gate_writes_plconflict_md(tmp_path):
    g = {**GATE_OK, "findings": [{"severity": "High", "title": "PL_CONFLICT: 엑셀 오타", "detail": "d", "recommendation": "r"}]}
    spec_gate_node(make_deps(tmp_path, runner=FakeRunner([g])))(_state())
    assert "엑셀 오타" in (tmp_path / "fix-logs" / "VJC003_PLCONFLICT.md").read_text(encoding="utf-8")


def test_autofix_then_confirm_merges_high_low(tmp_path):
    fix = {"fixes": [{"findingTitle": "c1", "specSection": "SP 목록", "action": "a→b"}], "notFixed": []}
    confirm = {"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "findings": []}
    r = FakeRunner([fix, confirm])
    deps = make_deps(tmp_path, runner=r)
    st = _state(gate=GATE_BAD)
    st.update(spec_autofix_node(deps)(st))
    assert st["gate_auto_fixed"] is True and st["gate"]["fixReport"] == fix
    assert r.calls[0].model == "opus" and '"c1"' in r.calls[0].prompt
    out = gate_confirm_node(deps)(st)
    assert "a→b" in r.calls[1].prompt and "수정확인 재검증" in r.calls[1].prompt
    assert [f["title"] for f in out["gate"]["findings"]] == ["h1", "l1"]
    assert "fixReport" not in out["gate"]
    assert gate_after_confirm_route(out) == "sp_ownership"
    assert (tmp_path / "fix-logs" / "VJC003_SPECGATE.md").exists()


def test_confirm_without_fix_report_runs_full_gate(tmp_path):
    r = FakeRunner([GATE_BAD])
    out = gate_confirm_node(make_deps(tmp_path, runner=r))(_state(gate={**GATE_BAD, "fixReport": None}))
    assert "SPEC 사전 게이트 검증" in r.calls[0].prompt
    assert gate_after_confirm_route(out) == "gate_critical_interrupt"
    assert "c1" in (tmp_path / "fix-logs" / "VJC003_SPECGATE.md").read_text(encoding="utf-8")


# ── 프롬프트 렌더 ──
def test_spec_gate_prompt_blocks():
    ctx = dict(args=ARGS, p1=P1, spec_path="S.md", commands_root="CMD", db_path="db", missing_pre={},
               equiv={"same": [], "cross": []}, pl_sp={"names": [], "notInList": []})
    plain = render("spec_gate", **ctx)
    assert "축 A" in plain and "축 D" in plain and "축 E" not in plain and "축 F" not in plain
    cross = [{"asisSp": "A", "tobeSp": f"차세대_다른{i}_조회", "createDate": "2026-09-01"} for i in range(17)]
    full = render("spec_gate", **{**ctx, "equiv": {"same": [{"asisSp": "a", "tobeSp": "t", "createDate": "2026-10-01", "plannedSp": "p"}], "cross": cross},
                                  "pl_sp": {"names": ["차세대_정답_조회"], "notInList": ["차세대_오답_조회"]}})
    assert "축 E" in full and "기존 t" in full
    assert "- ASIS A → 차세대_다른14_조회 (2026-09-01)" in full and "차세대_다른15_조회" not in full and "- … 외 2건" in full
    assert "결함으로 보지 않는다" in full
    only_cross = render("spec_gate", **{**ctx, "equiv": {"same": [], "cross": cross[:2]}})
    assert "축 E" in only_cross and "같은 가족" not in only_cross and "외 " not in only_cross and "차세대_다른1_조회" in only_cross
    assert "축 F" in full and "차세대_정답_조회" in full and "PL_CONFLICT: " in full


def test_gate_lite_single_page_spec_without_subpage_heading(tmp_path):
    _spec(tmp_path, "# X SPEC\n" + DB_META + "## DTO 클래스 설계\n" + "w" * 900 + "\n")
    out = gate_lite_node(make_deps(tmp_path))({"args": ARGS, "p1": P1})
    assert out["gate_lite"]["specByteLen"] > 900 and out["gate_lite"]["escalate"] is False


def test_spec_gate_prompt_lists_checklist_missing(tmp_path):
    miss = [{"id": "btn-unwired-btnSearch", "text": "btnSearch('조회') 는 OnClick 미배선", "keywords": ["btnSearch", "OnClick|미배선"]}]
    r = FakeRunner([GATE_OK, GATE_OK])
    spec_gate_node(make_deps(tmp_path, runner=r))(_state(p1={**P1, "checklistMissing": miss}))
    p = r.calls[0].prompt
    assert "축 G(ASIS 구조 체크리스트" in p and "[btn-unwired-btnSearch] btnSearch('조회') 는 OnClick 미배선" in p
    assert "btnSearch, OnClick|미배선" in p and "체크리스트 오탐: {id}" in p
    p1_no_key = {k: v for k, v in P1.items() if k != "checklistMissing"}           # 키 없음 → 기본 [] (StrictUndefined 무사)
    spec_gate_node(make_deps(tmp_path, runner=r))(_state(p1=p1_no_key))
    assert "축 G" not in r.calls[1].prompt
