from pathlib import Path

import pytest

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes import lanes
from orchestrator.nodes.lanes import (FIX_MAX, check_a_node, check_a_route, check_b_node, check_b_route, join_lanes,
                                      page_files, phase2a_fix_node, phase2a_node, phase2b_node, split_sig_hits)
from orchestrator.prompts import render
from orchestrator.runner import NodeResult
from orchestrator.schemas import load_schema


class D:
    class config:
        class paths:
            workspace_root = Path("."); tobe_root = Path("C:/tobe"); logs_root = Path("x"); specs_root = Path("x"); commands_root = Path("c")
    runner = None


SIG = {"pass": False, "fail": 2, "ch": 2, "low": 0, "hits": [
    {"severity": "High", "kind": "param-missing", "sp": "X", "where": "XRepository.cs:10", "file": "XRepository.cs", "line": 10, "detail": "@id 미전달"},
    {"severity": "High", "kind": "ts-prop-missing", "sp": "X", "where": "X.ts:IXGrid01Dto", "file": "X.ts", "line": None, "detail": "sabeon 없음"}]}

SP_SIG = {"ran": True, "path": "x.json", "sps": {"X": {}}}


def test_split_sig_hits_by_extension():
    back, front = split_sig_hits(SIG["hits"])
    assert [h["file"] for h in back] == ["XRepository.cs"] and [h["file"] for h in front] == ["X.ts"]


def test_check_a_fails_on_sig_mismatch(monkeypatch, tmp_path):
    def fake(args, **k):
        s = str(args[0])
        if s.endswith("cs-compile-check.sh"):
            return ToolResult(True, 0, stdout="CS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=3s reason=ok")
        if s.endswith("cs-catch-checker.py"):
            return ToolResult(True, 0, stdout="CATCH_RESULT: PASS=2 FAIL=0 SKIP=0 CH=0", summary={"PASS": 2, "FAIL": 0, "SKIP": 0, "CH": 0})
        if s.endswith("sig-compare.py"):
            return ToolResult(True, 1, json=SIG, summary={"PASS": 0, "FAIL": 2, "CH": 2, "LOW": 0})
        raise AssertionError(s)
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("XRepository.cs")])
    out = check_a_node(D())({"args": {"tobe_id": "X"}, "sp_sig": SP_SIG, "fix_rounds": {}})
    assert out["check_a"]["pass"] is False and out["check_a"]["sig"]["hits"][0]["kind"] == "param-missing" and len(out["check_a"]["sig"]["hits"]) == 1
    assert out["check_a"]["fail"] == 1 and out["check_a"]["sig"]["ch"] == 1
    assert "sig_all" in out and out["sig_all"]["ran"] is True
    assert check_a_route({"check_a": out["check_a"], "fix_rounds": {"a": 0}}) == "phase2a_fix"
    assert check_a_route({"check_a": out["check_a"], "fix_rounds": {"a": 1}}) == "join_lanes"


def test_check_a_counts_compile_and_catch(monkeypatch):
    def fake(args, **k):
        s = str(args[0])
        if s.endswith("cs-compile-check.sh"):
            return ToolResult(True, 1, stdout="OWN_ERROR XRepository.cs(3,1): error CS0246\n"
                                              "CS_COMPILE_SUMMARY ran=1 own_errors=1 other_errors=0 projects=1 elapsed=3s reason=ok")
        if s.endswith("cs-catch-checker.py"):
            assert k.get("summary_key") == "CATCH_RESULT" and str(args[1]).endswith("XRepository.cs")
            return ToolResult(True, 0, stdout="  \x1b[0;31mFAIL\x1b[0m [High] C# CATCH-EMPTY: x\n         XRepository.cs:5: catch {}\n"
                                              "  \x1b[0;32mPASS\x1b[0m C# CATCH-NO-VAR: y\nCATCH_RESULT: PASS=5 FAIL=1 SKIP=0 CH=1",
                              summary={"PASS": 5, "FAIL": 1, "SKIP": 0, "CH": 1})
        raise AssertionError(s)  # sig_all 캐시가 있으므로 sig-compare 는 부르지 않는다
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("XRepository.cs")])
    out = check_a_node(D())({"args": {"tobe_id": "X"}, "sp_sig": SP_SIG, "sig_all": {"ran": True, **SIG}})
    c = out["check_a"]
    assert c["pass"] is False and c["fail"] == 1 + 1 + 1
    assert c["cs_compile"]["own_errors"] == 1 and "CS0246" in c["cs_compile"]["errors"][0]
    assert c["catch"]["fail"] == 1 and any("CATCH-EMPTY" in h for h in c["catch"]["hits"]) and any("XRepository.cs:5" in h for h in c["catch"]["hits"])
    assert not any("PASS" in h for h in c["catch"]["hits"]) and not any("\x1b" in h for h in c["catch"]["hits"])


def test_check_a_skips_catch_when_no_files(monkeypatch):
    calls = []

    def fake(args, **k):
        calls.append(Path(args[0]).name)
        if calls[-1] == "cs-compile-check.sh":
            return ToolResult(True, 0, stdout="CS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=3s reason=ok")
        raise AssertionError(args)
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [])
    out = check_a_node(D())({"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}})
    assert calls == ["cs-compile-check.sh"] and out["check_a"]["pass"] is True and out["check_a"]["catch"]["fail"] == 0
    assert out["sig_all"]["ran"] is False and out["check_a"]["sig"]["ran"] is False


class _Runner:
    def __init__(self, output=None, ok=True):
        self.specs, self.output, self.ok = [], output, ok

    def run(self, spec):
        self.specs.append(spec)
        return NodeResult(ok=self.ok, output=self.output if spec.schema is not None else None,
                         text="ok", error="" if self.ok else "boom", attempts=1, metrics=[{"node": spec.name}])


def _deps(runner, root=Path("C:/tobe")):
    class Deps:
        class config:
            class paths:
                workspace_root = Path("."); tobe_root = root; logs_root = Path("x"); specs_root = Path("x"); commands_root = Path("c")
    Deps.runner = runner
    return Deps()


def test_check_b_tsx_layout_sig_and_sig_cache(monkeypatch):
    calls = []

    def fake(args, **k):
        calls.append(Path(args[0]).name)
        if calls[-1] == "tsx-style-checker.py":
            return ToolResult(True, 0, stdout="  \x1b[0;31mFAIL\x1b[0m [Low] [X.tsx] search-box 여백 위반 (GC-044)\n"
                                              "TSX_RESULT: PASS=2 FAIL=1 SKIP=0 CH=0", summary={"PASS": 2, "FAIL": 1, "SKIP": 0, "CH": 0})
        raise AssertionError(args)
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("X.tsx")])
    r = _Runner(output={"pass": True, "violations": [], "note": ""})
    out = check_b_node(_deps(r))({"args": {"tobe_id": "X"}, "sp_sig": SP_SIG, "sig_all": {"ran": True, **SIG},
                                  "p1": {"tsxPath": "C:/tobe/X.tsx"}})
    c = out["check_b"]
    assert calls == ["tsx-style-checker.py"]  # sig_all 캐시 재사용 — sig-compare 재실행 없음
    assert c["pass"] is False and c["fail"] == 2 and c["tsx_style"]["fail"] == 1 and c["layout"]["pass"] is True
    assert [h["file"] for h in c["sig"]["hits"]] == ["X.ts"] and c["sig"]["ch"] == 1
    assert r.specs[0].agent == "layout-conformance-checker" and r.specs[0].schema == load_schema("LAYOUT")
    assert "C:/tobe/X.tsx" in r.specs[0].prompt and out["metrics"]


def test_sig_compare_runs_once_across_lanes(monkeypatch):
    calls = []

    def fake(args, **k):
        name = Path(args[0]).name
        calls.append(name)
        if name == "sig-compare.py":
            assert "--side" not in args and "--json" in args and k.get("json_stdout") is True
            return ToolResult(True, 1, json=SIG)
        if name == "cs-compile-check.sh":
            return ToolResult(True, 0, stdout="CS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=3s reason=ok")
        if name == "tsx-style-checker.py":
            return ToolResult(True, 0, stdout="TSX_RESULT: PASS=3 FAIL=0 SKIP=0 CH=0", summary={"PASS": 3, "FAIL": 0})
        return ToolResult(True, 0, stdout="CATCH_RESULT: PASS=6 FAIL=0 SKIP=0 CH=0", summary={"PASS": 6, "FAIL": 0})
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("f")])
    deps = _deps(_Runner(output={"pass": True, "violations": [], "note": ""}))
    st = {"args": {"tobe_id": "X"}, "sp_sig": SP_SIG, "p1": {"tsxPath": "t"}}
    a = check_a_node(deps)(st)
    b = check_b_node(deps)({**st, "sig_all": a["sig_all"]})
    assert calls.count("sig-compare.py") == 1
    assert b["check_b"]["sig"]["hits"][0]["file"] == "X.ts" and b["check_b"]["pass"] is False


def test_stale_sig_all_reruns(monkeypatch):
    calls = []

    def fake(args, **k):
        calls.append(Path(args[0]).name)
        if calls[-1] == "sig-compare.py":
            return ToolResult(True, 0, json={"pass": True, "fail": 0, "ch": 0, "low": 0, "hits": []})
        return ToolResult(True, 0, stdout="CS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=3s reason=ok")
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", fake)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [])
    out = check_a_node(D())({"args": {"tobe_id": "X"}, "sp_sig": SP_SIG, "sig_all": {"ran": True, **SIG, "stale": True}})
    assert calls.count("sig-compare.py") == 1 and out["check_a"]["pass"] is True
    assert out["sig_all"]["stale"] is False and out["sig_all"]["hits"] == []


def test_check_b_layout_failure_is_warning(monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool",
                        lambda args, **k: ToolResult(True, 0, stdout="TSX_RESULT: PASS=3 FAIL=0 SKIP=0 CH=0", summary={"PASS": 3, "FAIL": 0}))
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("X.tsx")])
    out = check_b_node(_deps(_Runner(ok=False)))({"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}, "p1": {}})
    assert out["check_b"]["pass"] is True and out["check_b"]["layout"] is None and out["warnings"]


def test_check_b_route_pass():
    assert check_b_route({"check_b": {"pass": True}, "fix_rounds": {}}) == "join_lanes"
    assert check_b_route({"check_b": {"pass": False}, "fix_rounds": {}}) == "phase2b_fix"
    assert check_b_route({"check_b": {"pass": False}, "fix_rounds": {"b": FIX_MAX}}) == "join_lanes"


def test_page_files_picks_exact_prefix(tmp_path):
    back = tmp_path / "Backend" / "Biz"
    back.mkdir(parents=True)
    for n in ("XRepository.cs", "XService.cs", "XController.cs", "XDto.cs", "X_01Repository.cs", "XYRepository.cs", "Other.cs"):
        (back / n).write_text("", encoding="utf-8")
    (tmp_path / "Backend" / "bin").mkdir()
    (tmp_path / "Backend" / "bin" / "XRepository.cs").write_text("", encoding="utf-8")
    front = tmp_path / "front" / "pages"
    front.mkdir(parents=True)
    for n in ("X.tsx", "X.ts", "X_01.tsx"):
        (front / n).write_text("", encoding="utf-8")
    (tmp_path / "front" / "node_modules").mkdir()
    (tmp_path / "front" / "node_modules" / "X.tsx").write_text("", encoding="utf-8")
    cs = sorted(p.name for p in page_files(tmp_path, "X", "cs"))
    assert cs == ["XController.cs", "XDto.cs", "XRepository.cs", "XService.cs"]
    assert all("bin" not in p.parts for p in page_files(tmp_path, "X", "cs"))
    assert [p.name for p in page_files(tmp_path, "X", "tsx")] == ["X.tsx"]


def test_phase2_nodes_and_fix(monkeypatch):
    r = _Runner()
    st = {"args": {"tobe_id": "X", "subpage": "MAIN", "notes": "없음"},
          "sp_sig": {"ran": True, "path": "C:/s.json", "sps": {"차세대_X_조회": {
              "name": "차세대_X_조회", "exists": True, "uncertain": False, "multiResult": True, "selectCount": 2,
              "rowstates": ["A", "B"], "params": [{"name": "id", "type": "varchar(20)", "has_default": True}],
              "columns": [{"name": "chamyeo_yeobu", "type": "varchar(1)", "nullable": True}]}}},
          "gate": {"findings": [{"id": "F1"}]}, "missing_pre": {"missing": [{"object": "tke1", "kind": "table", "referencedBy": "sp", "usage": "u"}]},
          "missing_decision": "원문 유지"}
    a = phase2a_node(_deps(r))(st)
    b = phase2b_node(_deps(r))(st)
    assert a["phase2"] == {"a": True} and a["fix_rounds"] == {"a": 0} and b["phase2"] == {"b": True} and b["fix_rounds"] == {"b": 0}
    pa, pb = r.specs[0].prompt, r.specs[1].prompt
    assert r.specs[0].model == "opus" and r.specs[0].name == "phase2a" and r.specs[1].name == "phase2b"
    for p in (pa, pb):
        assert "SP 실측 시그니처" in p and "@id:varchar(20)=def" in p and "GetProcMultiTable" in p and "A / B" in p
        assert "chamyeo_yeobu:varchar(1)" in p and "SPEC 게이트 결과" in p and "tke1 (table)" in p and "원문 유지" in p
        assert "${" not in p and "prog(" not in p
    assert "백엔드 4개 파일" in pa and "프론트엔드 2개 파일" in pb

    fx = phase2a_fix_node(_deps(r))({**st, "fix_rounds": {"a": 0}, "check_a": {
        "pass": False, "cs_compile": {"own_errors": 1, "errors": ["XRepository.cs(3,1): error CS0246"], "log": "L"},
        "catch": {"fail": 0, "hits": []}, "sig": {"hits": [SIG["hits"][0]]}}})
    assert fx["fix_rounds"] == {"a": 1} and fx["sig_all"] == {"stale": True}
    p = r.specs[-1].prompt
    assert "CS0246" in p and "param-missing" in p and "@id 미전달" in p and "TSX 표기" not in p and "완료 후 고친 파일" in p


def test_phase2_fatal(monkeypatch):
    from orchestrator.errors import FatalNodeError
    with pytest.raises(FatalNodeError):
        phase2a_node(_deps(_Runner(ok=False)))({"args": {"tobe_id": "X", "subpage": "MAIN", "notes": "없음"}})


def test_templates_render_with_empty_state():
    ctx = lanes._ctx(D(), {"args": {"tobe_id": "X", "subpage": "MAIN", "notes": "없음"}})
    for n in ("phase2a", "phase2b", "layout_check"):
        out = render(n, **ctx)
        assert "SP 실측 시그니처" not in out and "SPEC 게이트" not in out and "미존재 참조 객체" not in out
    assert "정답지 없음" in render("layout_check", **ctx)


def test_join_lanes_warns_residual():
    assert join_lanes({"check_a": {"pass": True}, "check_b": {"pass": True}})["warnings"] == []
    w = join_lanes({"check_a": {"pass": False, "fail": 2}, "check_b": {"pass": True}})["warnings"]
    assert len(w) == 1 and "백엔드" in w[0] and "2" in w[0]


# ───────────────────────── 레인 B 타입검사 (tools/tsc-check.sh) ─────────────────────────

TSC_OWN = ("OWN_ERROR src/pages/J/X.tsx(159,10): error TS2741: Property 'keyExpr' is missing in type '{...}' but required in type 'DxGridProps<IXGrid01Dto>'.\n"
           "MASKED_ERROR ../../../packages/lib/helper/COMMUtil.ts(3,25): error TS2307: Cannot find module 'html2canvas'\n"
           "TSC_RESULT: ran=1 errors=2 own=1 masked=1 elapsed=6s prebuild=0s mode=b")
TSC_OK = ("MASKED_ERROR ../../../packages/lib/helper/COMMUtil.ts(3,25): error TS2307: Cannot find module 'html2canvas'\n"
          "TSC_RESULT: ran=1 errors=1 own=0 masked=1 elapsed=5s prebuild=0s mode=b")


def _client(tmp_path):
    """client_root/apps/ECFF/ACNT/{tsconfig.json, src/pages/J/X.tsx} — app_rel_for 가 apps/ECFF/ACNT 를 찾는 구조."""
    app = tmp_path / "client" / "apps" / "ECFF" / "ACNT"
    (app / "src" / "pages" / "J").mkdir(parents=True)
    (app / "tsconfig.json").write_text("{}", encoding="utf-8")
    tsx = app / "src" / "pages" / "J" / "X.tsx"
    tsx.write_text("", encoding="utf-8")
    return tmp_path / "client", tsx


def _deps_fc(runner, client):
    d = _deps(runner)
    d.config.paths.frontend_client_root = client
    return d


def _tsc_fake(calls, tsc_out):
    def fake(args, **k):
        name = Path(args[0]).name
        calls.append((name, list(args[1:]), k))
        if name == "tsx-style-checker.py":
            return ToolResult(True, 0, stdout="TSX_RESULT: PASS=3 FAIL=0 SKIP=0 CH=0", summary={"PASS": 3, "FAIL": 0})
        if name == "tsc-check.sh":
            from orchestrator.adapters.tools import parse_summary
            return ToolResult(True, 0, stdout=tsc_out, summary=parse_summary(tsc_out, "TSC_RESULT"))
        raise AssertionError(name)
    return fake


def test_app_rel_for(tmp_path):
    client, tsx = _client(tmp_path)
    assert lanes.app_rel_for(tsx, client) == "apps/ECFF/ACNT"
    assert lanes.app_rel_for(tmp_path / "elsewhere" / "X.tsx", client) is None          # client_root 밖
    (client / "tsconfig.json").write_text("{}", encoding="utf-8")                        # 루트 tsconfig 는 앱이 아니다
    stray = client / "loose" / "X.tsx"
    stray.parent.mkdir()
    stray.write_text("", encoding="utf-8")
    assert lanes.app_rel_for(stray, client) is None


def test_check_b_tsc_own_error_fails_and_routes_fix(monkeypatch, tmp_path):
    client, tsx = _client(tmp_path)
    calls = []
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", _tsc_fake(calls, TSC_OWN))
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [tsx])
    r = _Runner(output={"pass": True, "violations": [], "note": ""})
    out = check_b_node(_deps_fc(r, client))({"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}, "p1": {}})
    c = out["check_b"]
    tsc_call = next(x for x in calls if x[0] == "tsc-check.sh")
    assert tsc_call[1] == [str(client), "apps/ECFF/ACNT", "X", "180"] and tsc_call[2]["summary_key"] == "TSC_RESULT"
    assert c["pass"] is False and c["fail"] == 1
    assert c["tsc"]["ran"] is True and c["tsc"]["own"] == 1 and c["tsc"]["masked"] == 1 and c["tsc"]["app"] == "apps/ECFF/ACNT"
    assert "TS2741" in c["tsc"]["own_errors"][0] and "html2canvas" not in " ".join(c["tsc"]["own_errors"])
    assert check_b_route({"check_b": c, "fix_rounds": {"b": 0}}) == "phase2b_fix"
    fx = lanes.phase2b_fix_node(_deps(r))({"args": {"tobe_id": "X"}, "check_b": c, "fix_rounds": {"b": 0}})
    p = r.specs[-1].prompt
    assert fx["fix_rounds"] == {"b": 1} and "TypeScript 타입 오류" in p and "TS2741" in p and "keyExpr" in p
    assert "html2canvas" not in p                                                       # masked 는 수정 대상 아님


def test_check_b_tsc_own_zero_no_effect(monkeypatch, tmp_path):
    client, tsx = _client(tmp_path)
    calls = []
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", _tsc_fake(calls, TSC_OK))
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [tsx])
    out = check_b_node(_deps_fc(_Runner(output={"pass": True, "violations": [], "note": ""}), client))(
        {"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}, "p1": {}})
    c = out["check_b"]
    assert c["pass"] is True and c["fail"] == 0 and c["tsc"]["own"] == 0 and c["tsc"]["masked"] == 1
    assert not any("타입검사" in w for w in out["warnings"])


def test_check_b_tsc_not_run(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool", _tsc_fake(calls, TSC_OK))
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [Path("X.tsx")])
    st = {"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}, "p1": {}}
    lay = {"pass": True, "violations": [], "note": ""}
    out = check_b_node(_deps(_Runner(output=lay)))(st)                               # frontend_client_root 없음
    assert out["check_b"]["tsc"]["ran"] is False and out["check_b"]["pass"] is True
    assert any("타입검사 미실행(FRONTEND_CLIENT_ROOT 미설정)" in w for w in out["warnings"])
    client, _ = _client(tmp_path)
    out = check_b_node(_deps_fc(_Runner(output=lay), client))(st)                    # tsx 가 앱 밖
    assert out["check_b"]["tsc"]["reason"] == "no-app" and any("앱 tsconfig 미발견" in w for w in out["warnings"])
    assert not any(x[0] == "tsc-check.sh" for x in calls)


def test_check_b_tsc_script_failure_warns(monkeypatch, tmp_path):
    client, tsx = _client(tmp_path)
    monkeypatch.setattr("orchestrator.nodes.lanes.run_tool",
                        _tsc_fake([], "TSC_PREBUILD packages rc=1 elapsed=4s\nTSC_RESULT: ran=0 reason=prebuild-failed(rc=1) elapsed=4s"))
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [tsx])
    out = check_b_node(_deps_fc(_Runner(output={"pass": True, "violations": [], "note": ""}), client))(
        {"args": {"tobe_id": "X"}, "sp_sig": {"ran": False, "path": "", "sps": {}}, "p1": {}})
    assert out["check_b"]["tsc"]["ran"] is False and out["check_b"]["pass"] is True     # 미실행은 통과 아님 — 경고로 남긴다
    assert any("타입검사 실패 — prebuild-failed(rc=1)" in w for w in out["warnings"])
