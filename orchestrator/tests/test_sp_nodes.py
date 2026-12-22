import json
from pathlib import Path

import pytest

from orchestrator.adapters.mssql import SpStamp
from orchestrator.adapters.tools import ToolResult
from orchestrator.errors import FatalNodeError
from orchestrator.nodes.sp import (new_sp_names, phase2c_fix_node, phase2c_node, phase2c_route, sp_check_node,
                                   sp_check_route, sp_guard_node, sp_ownership_node, sp_signature_node)
from orchestrator.runner import FakeRunner
from orchestrator.runner.claude_cli import NodeResult

FIXTURE = Path(__file__).parent / "fixtures" / "spsig_sample.json"


def test_new_sp_names_excludes_reused_and_common():
    st = {"p1": {"backendSkip": False, "spNames": ["appdb1.차세대_A_조회", "차세대_B_저장", "차세대_공통_C"]},
          "sp_own": {"existing": [{"name": "차세대_B_저장"}]}}
    assert new_sp_names(st) == ["차세대_A_조회"]
    assert phase2c_route(st) == "phase2c"
    assert phase2c_route({**st, "sp_own": {"existing": [{"name": "차세대_A_조회"}, {"name": "차세대_B_저장"}]}}) == "sp_signature"


def test_phase2c_route_backend_skip():
    st = {"p1": {"backendSkip": True, "spNames": ["차세대_A_조회"]}, "sp_own": {"existing": []}}
    assert phase2c_route(st) == "sp_signature"


def test_sp_check_parses_result(monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", lambda *a, **k: ToolResult(
        True, 1, stdout="  \x1b[0;31mFAIL\x1b[0m [High] [X] 임시테이블\nSP_RESULT: PASS=3 FAIL=1 SKIP=0 CH=1",
        summary={"PASS": 3, "FAIL": 1, "SKIP": 0, "CH": 1}))

    class D:
        class config:
            class paths:
                workspace_root = Path("."); tobe_root = Path("C:/tobe")
    out = sp_check_node(D())({"args": {"tobe_id": "X"}, "p1": {"spNames": ["차세대_X_저장"]}, "fix_rounds": {}})
    assert out["sp_check"]["ch"] == 1 and "임시테이블" in out["sp_check"]["hits"][0]
    assert sp_check_route({"sp_check": out["sp_check"], "fix_rounds": {"c": 0}}) == "phase2c_fix"
    assert sp_check_route({"sp_check": out["sp_check"], "fix_rounds": {"c": 1}}) == "sp_signature"


def test_sp_check_joins_detail_lines_and_handles_missing_summary(monkeypatch):
    stdout = ("  \x1b[0;32mPASS\x1b[0m [Low] [A] ok\n"
              "  \x1b[0;31mFAIL\x1b[0m [Critical] [차세대_X_저장] 임시테이블 사용\n"
              "         #tmp 선언 12행\n"
              "         #tmp 사용 30행\n"
              "  \x1b[0;31mFAIL\x1b[0m [SP] [차세대_X_조회] 스키마 누락\n"
              "SP_RESULT: PASS=1 FAIL=2 SKIP=0 CH=1")
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool",
                        lambda *a, **k: ToolResult(True, 1, stdout=stdout, summary={"PASS": 1, "FAIL": 2, "SKIP": 0, "CH": 1}))

    class D:
        class config:
            class paths:
                workspace_root = Path("."); tobe_root = Path("C:/tobe")
    hits = sp_check_node(D())({"args": {"tobe_id": "X"}, "p1": {"spNames": ["차세대_X_저장"]}})["sp_check"]["hits"]
    assert hits == ["[Critical] [차세대_X_저장] 임시테이블 사용 | #tmp 선언 12행 | #tmp 사용 30행",
                    "[SP] [차세대_X_조회] 스키마 누락"]

    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", lambda *a, **k: ToolResult(False, error="도구 없음"))
    out = sp_check_node(D())({"args": {"tobe_id": "X"}, "p1": {"spNames": ["차세대_X_저장"]}})
    assert out["sp_check"]["ran"] is False and out["warnings"]
    assert sp_check_route({"sp_check": out["sp_check"], "fix_rounds": {}}) == "sp_signature"


class _SpD:
    class config:
        class paths:
            workspace_root = Path("."); tobe_root = Path("C:/tobe")


def test_sp_check_passes_new_sp_names(monkeypatch):
    """I2 — Repository 는 2a 이후 생성되므로 신규 SP 이름을 --names 로 직접 넘긴다(재사용·공통 SP 제외)."""
    seen = {}

    def fake(args, **k):
        seen["args"] = list(args)
        return ToolResult(True, 0, stdout="SP_RESULT: PASS=4 FAIL=0 SKIP=0 CH=0",
                          summary={"PASS": 4, "FAIL": 0, "SKIP": 0, "CH": 0})
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", fake)
    st = {"args": {"tobe_id": "X"},
          "p1": {"spNames": ["appdb1.차세대_X_조회", "차세대_X_저장", "차세대_공통_C", "차세대_R_조회"]},
          "sp_own": {"existing": [{"name": "차세대_R_조회"}]}}
    out = sp_check_node(_SpD())(st)
    a = seen["args"]
    assert a[1] == "X" and "--names" in a
    assert a[a.index("--names") + 1:] == ["차세대_X_조회", "차세대_X_저장"]
    assert out["sp_check"]["ran"] is True and out["sp_check"]["pass"] == 4


def test_sp_check_skip_only_is_not_ran(monkeypatch):
    """I2 — SKIP 만 있고 PASS=FAIL=0 이면 무검사 통과가 아니라 미검사(ran=False)+경고."""
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", lambda *a, **k: ToolResult(
        True, 0, stdout="  SKIP MSSQL 연결 실패\nSP_RESULT: PASS=0 FAIL=0 SKIP=1 CH=0",
        summary={"PASS": 0, "FAIL": 0, "SKIP": 1, "CH": 0}))
    out = sp_check_node(_SpD())({"args": {"tobe_id": "X"}, "p1": {"spNames": ["차세대_X_저장"]}})
    assert out["sp_check"]["ran"] is False
    assert any("sp-checker 미검사" in w for w in out["warnings"])
    assert sp_check_route({"sp_check": out["sp_check"], "fix_rounds": {}}) == "sp_signature"


def test_sp_check_no_new_sp_skips_tool(monkeypatch):
    called = []
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", lambda *a, **k: called.append(a) or ToolResult(True, 0))
    out = sp_check_node(_SpD())({"args": {"tobe_id": "X"}, "p1": {"spNames": ["차세대_공통_C"]}})
    assert not called and out["sp_check"]["ran"] is False and not out.get("warnings")


def test_sp_checker_cli_names_mode():
    """tools/sp-checker.py parse_cli — --names 뒤는 SP 목록, 앞은 <TOBE_ID> [TOBE_ROOT]."""
    import subprocess
    from orchestrator.adapters.tools import tools_python
    root = Path(__file__).resolve().parents[2]
    code = ("import importlib.util,sys,json;"
            "s=importlib.util.spec_from_file_location('spc', sys.argv[1]);m=importlib.util.module_from_spec(s);"
            "s.loader.exec_module(m);"
            "print('CLI', json.dumps([m.parse_cli(['X','C:/t','--names','A','B']), m.parse_cli(['X']), "
            "m.parse_cli(['X','C:/t'])], ensure_ascii=False))")
    r = subprocess.run([tools_python(), "-I", "-X", "utf8", "-c", code, str(root / "tools" / "sp-checker.py")],
                       capture_output=True, timeout=60)
    out = r.stdout.decode("utf-8", "replace")
    if "CLI" not in out:
        pytest.skip(f"sp-checker import 불가(pymssql 미설치 등): {out[-200:]}")
    import json as _j
    got = _j.loads(out.split("CLI", 1)[1])
    assert got == [["X", "C:/t", ["A", "B"]], ["X", None, None], ["X", "C:/t", None]]
    bad = subprocess.run([tools_python(), "-I", "-X", "utf8", str(root / "tools" / "sp-checker.py"), "X", "--names"],
                         capture_output=True, timeout=60)
    assert bad.returncode == 1 and "인자 오류" in bad.stdout.decode("utf-8", "replace")


def test_sp_signature_reads_file(monkeypatch, tmp_path):
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out_file = tmp_path / "X_SPSIG.json"
    seen = {}

    def fake_run(args, **k):
        seen["args"] = args
        out_file.write_text(json.dumps(fx, ensure_ascii=False), encoding="utf-8")
        return ToolResult(True, 0, summary={"SP": 2, "OK": 2, "MISSING": 0, "UNCERTAIN": 1, "MULTI": 1})
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", fake_run)

    class D:
        class config:
            class paths:
                workspace_root = Path("."); logs_root = tmp_path
    names = [s["name"] for s in fx["sps"]] + ["차세대_공통_코드_조회"]
    out = sp_signature_node(D())({"args": {"tobe_id": "X"}, "p1": {"backendSkip": False, "spNames": names}})
    assert out["sp_sig"]["uncertain_count"] == 1 and out["sp_sig"]["path"] == str(out_file)
    assert out["sp_sig"]["sps"][fx["sps"][0]["name"]]["params"][0]["name"]  # dict(name→sp) 로 변환됨
    assert out["sp_sig"]["ran"] is True and out["sp_sig"]["missing"] == []
    assert "차세대_공통_코드_조회" in seen["args"]  # 공통 SP 도 시그니처 대상
    assert seen["args"][seen["args"].index("--out") + 1] == str(out_file)


def test_sp_signature_skip_warns(monkeypatch, tmp_path):
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", lambda *a, **k: ToolResult(
        True, 0, stdout="SPSIG_RESULT: SP=1 OK=0 MISSING=0 UNCERTAIN=0 MULTI=0 SKIP=1",
        summary={"SP": 1, "OK": 0, "MISSING": 0, "UNCERTAIN": 0, "MULTI": 0, "SKIP": 1}))

    class D:
        class config:
            class paths:
                workspace_root = Path("."); logs_root = tmp_path
    out = sp_signature_node(D())({"args": {"tobe_id": "X"}, "p1": {"backendSkip": False, "spNames": ["차세대_A_조회"]}})
    assert out["sp_sig"]["ran"] is False and out["sp_sig"]["sps"] == {}
    assert any("SP 시그니처 실측 실패" in w for w in out["warnings"])


def test_sp_signature_backend_skip_no_call(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise AssertionError("호출되면 안 됨")
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", boom)

    class D:
        class config:
            class paths:
                workspace_root = Path("."); logs_root = tmp_path
    out = sp_signature_node(D())({"args": {"tobe_id": "X"}, "p1": {"backendSkip": True, "spNames": ["차세대_A_조회"]}})
    assert out["sp_sig"]["ran"] is False and out["sp_sig"]["sps"] == {}


def test_sp_signature_missing_list(monkeypatch, tmp_path):
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fx["sps"][1]["exists"] = False
    out_file = tmp_path / "X_SPSIG.json"

    def fake_run(args, **k):
        out_file.write_text(json.dumps(fx, ensure_ascii=False), encoding="utf-8")
        return ToolResult(True, 0, summary={"SP": 2, "OK": 1, "MISSING": 1, "UNCERTAIN": 1, "MULTI": 1})
    monkeypatch.setattr("orchestrator.nodes.sp.run_tool", fake_run)

    class D:
        class config:
            class paths:
                workspace_root = Path("."); logs_root = tmp_path
    out = sp_signature_node(D())({"args": {"tobe_id": "X"}, "p1": {"backendSkip": False, "spNames": [s["name"] for s in fx["sps"]]}})
    assert out["sp_sig"]["missing"] == [fx["sps"][1]["name"]]


class _Mssql:
    def __init__(self, stamps=None, exc=None):
        self.stamps, self.exc, self.calls = stamps or [], exc, []

    def sp_snapshot(self, names):
        self.calls.append(list(names))
        if self.exc:
            raise self.exc
        return self.stamps


def test_sp_ownership_converts_snapshot():
    class D:
        mssql = _Mssql([SpStamp("차세대_B_저장", "2026-01-01 00:00:00.000", "2026-02-01 00:00:00.000")])
    st = {"p1": {"backendSkip": False, "spNames": ["appdb1.차세대_A_조회", "[dbo].[차세대_B_저장]"]}}
    out = sp_ownership_node(D())(st)
    assert D.mssql.calls == [["차세대_A_조회", "차세대_B_저장"]]
    assert out["sp_own"] == {"dbOk": True, "existing": [
        {"name": "차세대_B_저장", "createDate": "2026-01-01 00:00:00.000", "modifyDate": "2026-02-01 00:00:00.000"}]}

    class E:
        mssql = _Mssql(exc=RuntimeError("연결 실패"))
    out = sp_ownership_node(E())(st)
    assert out["sp_own"] == {"dbOk": False, "existing": []} and "연결 실패" in out["warnings"][0]

    out = sp_ownership_node(E())({"p1": {"backendSkip": True, "spNames": ["차세대_A_조회"]}})
    assert out["sp_own"] == {"dbOk": True, "existing": []}


def test_sp_guard_detects_altered_and_dropped():
    snap = [{"name": "차세대_A", "createDate": "c", "modifyDate": "2026-01-01 00:00:00.000"},
            {"name": "차세대_B", "createDate": "c", "modifyDate": "2026-01-01 00:00:00.000"},
            {"name": "차세대_C", "createDate": "c", "modifyDate": "2026-01-01 00:00:00.000"}]

    class D:
        mssql = _Mssql([SpStamp("차세대_A", "c", "2026-01-01 00:00:00.000"), SpStamp("차세대_B", "c", "2026-11-04 10:00:00.000")])
    out = sp_guard_node(D())({"sp_own": {"existing": snap}})
    g = out["sp_protect"]
    assert g["checked"] is True and g["reused"] == ["차세대_A", "차세대_B", "차세대_C"]
    assert g["altered"] == [{"name": "차세대_B", "before": "2026-01-01 00:00:00.000", "after": "2026-11-04 10:00:00.000"},
                            {"name": "차세대_C", "before": "2026-01-01 00:00:00.000", "after": "(DROP됨)"}]
    assert "GC-026" in out["warnings"][0]

    out = sp_guard_node(D(), key="sp_protect_post")({"sp_own": {"existing": []}})
    assert out == {"sp_protect_post": {"checked": False, "reused": [], "altered": []}}


class _Deps:
    def __init__(self, runner, tmp):
        self.runner = runner

        class C:
            class paths:
                pass
        self.config = C()
        self.config.paths.specs_root = tmp
        self.config.paths.commands_root = Path("C:/cmd")


ARGS = {"tobe_id": "TEC003", "subpage": "MAIN"}


def test_phase2c_prompt_full(tmp_path):
    r = FakeRunner({"phase2c": ["ok"]})
    st = {"args": ARGS, "p1": {"spNames": []},
          "gate": {"findings": [{"severity": "Critical", "item": "조건 누락"}]},
          "sp_own": {"existing": [{"name": "차세대_B_저장"}]},
          "missing_pre": {"missing": [{"object": "tke217h", "kind": "table", "referencedBy": "sp1", "usage": "join"}]},
          "missing_decision": "원문 유지",
          "equiv": {"same": [{"tobeSp": "차세대_X_조회", "plannedSp": "차세대_X_조회_02", "asisSp": "ASIS_조회"}], "cross": []},
          "pl_sp": {"names": ["차세대_일반_X_조회"]}, "facts": {"owner": "개발자A"}}
    out = phase2c_node(_Deps(r, tmp_path))(st)
    assert out["phase2"] == {"c": True} and out["fix_rounds"] == {"c": 0} and out["metrics"]
    p = r.calls[0].prompt
    assert r.calls[0].model == "opus"
    assert "C:\\cmd\\phase2c\\instructions.md".replace("\\", "/") in p.replace("\\", "/")
    assert str(tmp_path / "TEC003_SPEC.md") in p and "SUBPAGE: MAIN" in p
    for s in ("SPEC 게이트 결과", "조건 누락", "재사용 SP 보호", "- 차세대_B_저장", "미존재 참조 객체", "tke217h (table) ← sp1: join",
              "사람(PL) 결정: 원문 유지", "등가 SP", "기존 차세대_X_조회 ↔ SPEC 차세대_X_조회_02 (ASIS ASIS_조회)",
              "프로그램 목록 SP 정답지", "- 차세대_일반_X_조회", '`-- 작 성 자 : 개발자A` — 값 "개발자A" 를 그대로 기입', "GC-052"):
        assert s in p, s
    assert "\n- 스키마는" in p  # 작성자 줄 다음 불릿이 줄바꿈으로 이어진다


def test_phase2c_prompt_minimal(tmp_path):
    r = FakeRunner({"phase2c": ["ok"]})
    phase2c_node(_Deps(r, tmp_path))({"args": ARGS, "p1": {"spNames": []}})
    p = r.calls[0].prompt
    for s in ("SPEC 게이트 결과", "재사용 SP 보호", "미존재 참조 객체", "등가 SP", "프로그램 목록 SP 정답지"):
        assert s not in p, s
    assert "담당자 미확인 → 공란" in p and "`-- 작 성 자 : `" in p


def test_phase2c_fatal_on_failure(tmp_path):
    r = FakeRunner({"phase2c": [NodeResult(ok=False, error="boom", attempts=2, metrics=[])]})
    with pytest.raises(FatalNodeError):
        phase2c_node(_Deps(r, tmp_path))({"args": ARGS, "p1": {"spNames": []}})


def test_phase2c_fix_prompt_and_round(tmp_path):
    r = FakeRunner({"phase2c_fix": ["차세대_X_저장"]})
    st = {"args": ARGS, "sp_own": {"existing": [{"name": "차세대_B_저장"}]},
          "sp_check": {"hits": ["[High] [차세대_X_저장] 임시테이블"]}, "fix_rounds": {"c": 0}}
    out = phase2c_fix_node(_Deps(r, tmp_path))(st)
    assert out["fix_rounds"] == {"c": 1}
    p = r.calls[0].prompt
    assert "절대 ALTER 하지 않는다**: 차세대_B_저장" in p and "임시테이블" in p and "TOBE_ID: TEC003" in p


def test_smells_reach_prompts_and_codecheck():
    from orchestrator.nodes.verifier import code_check
    from orchestrator.prompts import render
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    sps = {s["name"]: s for s in data["sps"]}
    sps[data["sps"][1]["name"]].pop("smells", None)  # smells 키 없는 구버전 JSON 호환
    sig = {"ran": True, "path": "p.json", "sps": sps}
    common = render("_phase2_common", gate=None, missing={"missing": []}, missing_decision="", sp_sig=sig)
    assert "확인 필요(smell)" in common and "date-truncate" in common and "// 확인 필요:" in common
    cc = code_check({"sp_sig": sig})
    assert cc["smells"] and cc["smells"][0]["sp"] == data["sps"][0]["name"]
    out = render("_verify_codecheck", code_check=cc, scan_log="x.log")
    assert "## SP smell" in out and "v.ackdate" in out and "Low" in out
