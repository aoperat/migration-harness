import json
from pathlib import Path

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes.facts import equiv_node, facts_node, pl_compare_node

FX = json.loads(Path(__file__).parent.joinpath("fixtures/facts_TEC003.json").read_text(encoding="utf-8"))


class Deps:
    class config:
        class paths:
            workspace_root = Path(".")
            logs_root = Path("x")
            tobe_root = Path("C:/tobe")

    clock = staticmethod(lambda: __import__("datetime").datetime(2026, 11, 4, 10, 0))


def test_facts_node_uses_tool_json(monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.facts.run_tool", lambda *a, **k: ToolResult(True, 0, json=FX, summary={"pl": "exact"}))
    monkeypatch.setattr("orchestrator.nodes.facts.tobe_behind", lambda root: 0)
    out = facts_node(Deps())({"args": {"tobe_id": "TEC003", "asis_id": "CEB01S"}})
    assert out["facts"]["family_sps"][0]["asis_prev"].endswith("현황조회")
    assert out["facts"]["owner"] == "개발자A" and "정답지 2건" in out["facts"]["summary"]
    assert out["pl_sp"]["names"][0].endswith("_조회") and out["pl_sp"]["given"] is True
    assert out["pl_sp"]["listed"] == len(FX["program_list"]["tobe_sp"])
    assert "엑셀 2026-10-11" in out["pl_sp"]["meta"]


def test_facts_node_behind_warns(monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.facts.run_tool", lambda *a, **k: ToolResult(True, 0, json=FX))
    monkeypatch.setattr("orchestrator.nodes.facts.tobe_behind", lambda root: 3)
    out = facts_node(Deps())({"args": {"tobe_id": "TEC003", "asis_id": "CEB01S"}})
    assert any("3 커밋 뒤처짐" in w for w in out["warnings"])


def test_facts_node_no_row(monkeypatch):
    fx = dict(FX, program_list={"src": "none", "tobe_sp": [], "rows": []}, warnings=["엑셀 오래됨"])
    monkeypatch.setattr("orchestrator.nodes.facts.run_tool", lambda *a, **k: ToolResult(True, 0, json=fx))
    monkeypatch.setattr("orchestrator.nodes.facts.tobe_behind", lambda root: None)
    out = facts_node(Deps())({"args": {"tobe_id": "TEC003", "asis_id": "CEB01S"}})
    assert out["pl_sp"]["given"] is False and out["pl_sp"]["names"] == []
    assert "엑셀 오래됨" in out["warnings"] and any("프로그램 목록 행 없음" in w for w in out["warnings"])
    assert any("원격 확인 불가" in w for w in out["warnings"])


def test_facts_node_tool_missing_warns(monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.facts.run_tool", lambda *a, **k: ToolResult(False, error="도구 없음"))
    monkeypatch.setattr("orchestrator.nodes.facts.tobe_behind", lambda root: None)
    out = facts_node(Deps())({"args": {"tobe_id": "TEC003", "asis_id": "CEB01S"}})
    assert out["facts"] == {} and any("facts 미확보" in w for w in out["warnings"])


def test_pl_compare_flags_not_in_list_and_unused():
    st = {"p1": {"backendSkip": False, "spNames": ["appdb1.차세대_일반행정_구매관리_X_조회", "차세대_공통_전자결재_상태조회"]},
          "pl_sp": {"given": True, "names": ["차세대_일반_구매관리_X_조회", "차세대_일반_구매관리_X_삭제"]}}
    out = pl_compare_node(st)
    assert out["pl_sp"]["notInList"] == ["차세대_일반행정_구매관리_X_조회"]
    assert out["pl_sp"]["unused"] == ["차세대_일반_구매관리_X_조회", "차세대_일반_구매관리_X_삭제"]


def test_pl_compare_skips_when_not_given():
    assert pl_compare_node({"p1": {"spNames": ["a"]}, "pl_sp": {"given": False, "names": []}}) == {}


def test_equiv_same_family_detected():
    st = {"p1": {"backendSkip": False, "asisSpNames": ["일반_구매관리_공사관리_공사요구정보_현황조회"],
                 "spNames": ["차세대_일반_구매관리_공사및용역관리_공사및용역요구등록_조회_02"]}, "facts": FX}
    out = equiv_node(st)
    assert out["equiv"]["same"][0]["tobeSp"].endswith("_조회") and out["equiv"]["cross"] == [] and out["equiv"]["crossCount"] == 0
    assert len(out["equiv"]["same"]) == 1  # facts.equiv 와 family_sps 중복 제거


def test_equiv_cross_is_list_of_other_families():
    fx = {"db_ok": True, "family_sps": [], "equiv": [{"asis_sp": "ASIS_X_조회", "tobe_sp": "appdb1.차세대_다른프로그램_X_조회", "create_date": "2026-09-01"}]}
    st = {"p1": {"backendSkip": False, "asisSpNames": ["ASIS_X_조회"], "spNames": ["차세대_이번프로그램_Y_조회"]}, "facts": fx}
    eq = equiv_node(st)["equiv"]
    assert eq["same"] == [] and eq["crossCount"] == 1
    assert eq["cross"] == [{"asisSp": "ASIS_X_조회", "tobeSp": "차세대_다른프로그램_X_조회", "createDate": "2026-09-01"}]
