"""Task 12 — Step 4.7 verifier (nodes/verifier.py · graphs/verifier.py) + 그래프 테스트 G9."""
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from orchestrator.graphs.main import Deps
from orchestrator.graphs.verifier import add_verifier
from orchestrator.nodes.verifier import active_dims, apply_triage, render_verify_md, tally
from orchestrator.runner import FakeRunner, NodeResult
from orchestrator.schemas import load_schema
from orchestrator.state import MigrationState
from orchestrator.tests.test_driver import CLOCK, make_cfg


# ───────────────────────── 단위 ─────────────────────────

def test_active_dims_by_state():
    st = {"p1": {"backendSkip": False, "spNames": ["차세대_X"]}, "flags": {"verifier_adversarial": True}}
    assert [d["key"] for d in active_dims(st, skip_layout=False)] == ["adv", "comp", "layout", "spequiv", "sprules"]
    # 플랜 테스트 기대값 정정(JS 정본 기준): adv 는 상시 활성 — verifier_adversarial 은 refute 만 켠다 (팀 리드 결정 2026-11-04)
    st2 = {"p1": {"backendSkip": True, "spNames": []}, "flags": {"verifier_adversarial": False}}
    assert [d["key"] for d in active_dims(st2, skip_layout=True)] == ["adv", "comp"]


def test_active_dims_no_front_when_tsx_path_empty():
    st = {"p1": {"backendSkip": False, "spNames": ["차세대_X"], "tsxPath": ""}, "flags": {"verifier_adversarial": True}}
    assert [d["key"] for d in active_dims(st, skip_layout=False)] == ["adv", "spequiv", "sprules"]


def test_tally_counts_confirmed():
    dims = [{"key": "adv", "findings": [{"severity": "High", "title": "a", "verdict": "CONFIRMED"}, {"severity": "Low", "title": "b"}]},
            {"key": "comp", "dead": True}]
    t = tally(dims)
    assert t["counts"] == {"Critical": 0, "High": 1, "Low": 1} and t["deadDimensions"] == ["comp"]


def test_tally_drops_refuted():
    dims = [{"key": "adv", "findings": [{"severity": "Critical", "title": "a", "verdict": "REFUTED", "real": False},
                                        {"severity": "High", "title": "b", "verdict": "CONFIRMED", "real": True}]}]
    t = tally(dims)
    assert t["counts"] == {"Critical": 0, "High": 1, "Low": 0} and t["dropped"] == 1
    assert [f["title"] for f in t["confirmedFindings"]] == ["b"] and t["confirmedFindings"][0]["dim"] == "adv"


def test_apply_triage_gates_and_gc026_hard_guard():
    fs = [{"severity": "High", "title": "SP 헤더 정비", "tobeLoc": "차세대_조회_01"},
          {"severity": "High", "title": "조회조건 누락", "tobeLoc": "X.tsx"},
          {"severity": "Low", "title": "표기", "tobeLoc": "X.tsx"},
          {"severity": "High", "title": "업무", "tobeLoc": ""},
          {"severity": "High", "title": "미분류", "tobeLoc": ""}]
    items = [{"index": 0, "fixable": True, "reasonCode": "mechanical", "reason": "로직 변경 없음", "targetFiles": []},
             {"index": 1, "fixable": True, "reasonCode": "artifact", "reason": "r", "targetFiles": ["C:/t/X.tsx"], "fixHint": "추가"},
             {"index": 2, "fixable": True, "reasonCode": "mechanical", "reason": "r", "targetFiles": ["C:/t/X.tsx"]},
             {"index": 3, "fixable": True, "reasonCode": "business", "reason": "업무 확인"}]
    out = apply_triage(fs, items, reused=["차세대_조회_01"], auto_fix_low=False)
    assert [f["fixable"] for f in out] == [False, True, False, False, False]
    assert out[0]["reasonCode"] == "protected" and "GC-026" in out[0]["reason"]
    assert out[4]["reasonCode"] == "ambiguous"                       # Triage 누락분 = 보수적 제외
    assert apply_triage(fs, items, reused=[], auto_fix_low=True)[2]["fixable"] is True


def test_render_verify_md_highlights_regressions_and_sp_violation():
    res = {"verdict": "FAIL", "verifyTime": "2026-10-02 09:00", "asisId": "A", "counts": {"critical": 0, "high": 1, "low": 0, "droppedFalsePositives": 0},
           "skippedDimensions": ["layout"], "deadDimensions": [], "adversarialUsed": False, "autoFixUsed": True,
           "autoFixCounts": {"fixed": 0, "residual": 1}, "fixedFindings": [],
           "residualFindings": [{"severity": "High", "title": "t", "reasonCode": "business", "reason": "업무"}],
           "filesChanged": [], "regressions": ["X.tsx 미사용 변수"], "pipelineInputs": [],
           "spProtect": {"reused": ["S"], "altered": [{"name": "S", "before": "1", "after": "2"}], "checked": True},
           "dimensions": [{"dim": "adv", "verdict": "FAIL", "summary": "총 1건", "findings": [
               {"category": "누락", "severity": "High", "title": "t", "asisLoc": "a|b", "tobeLoc": "", "detail": "d\nx", "evidence": "e", "real": True}]}]}
    md = render_verify_md(res, "T")
    head = md.split("- 검증 일시")[0]
    assert "본류 자동검증(Step 4.7, langgraph)" in head and "⛔ 재사용 SP 보호 위반(GC-026) — S" in head and "⚠️ 자동수정 회귀 의심 1건" in head
    assert "## 자동수정 완료 (0건)" in md and "## 미수정 잔존 (1건)" in md and "[High] t — (business) 업무" in md
    assert "a\\|b" in md and "d<br>x" in md


# ───────────────────────── 그래프 G9 ─────────────────────────

class DimFakeRunner(FakeRunner):
    """verify_dim 은 Send 로 병렬 실행돼 호출 순서가 비결정적 — agent/model 로 차원을 구분해 큐를 고른다."""

    def run(self, spec):
        if spec.name == "verify_dim":
            spec = type(spec)(**{**spec.__dict__, "name": f"verify_dim:{spec.agent or 'adv'}"})
        return super().run(spec)


class FakeMssql:
    def __init__(self, stamps=None):
        self.stamps = stamps or []

    def ping(self):
        return True

    def sp_snapshot(self, names):
        return list(self.stamps)


FLAGS = {"verify_after": True, "verifier_adversarial": True, "verify_autofix": True, "verify_autofix_low": True}
HIGH = {"category": "누락", "severity": "High", "title": "조회조건 누락", "asisLoc": "A.aspx.cs:10", "tobeLoc": "T.tsx:20",
        "detail": "학기 조건 누락", "evidence": "ASIS haggi ↔ TOBE 없음"}


def _app(tmp_path, runner, mssql=None, checkpointer=None, **kw):
    deps = Deps(config=make_cfg(tmp_path), runner=runner, mssql=mssql or FakeMssql(), clock=CLOCK)
    g = StateGraph(MigrationState)
    g.add_node("start", lambda s: {})
    g.add_node("end", lambda s: {})
    g.add_edge(START, "start")
    add_verifier(g, deps, "start", "end", **kw)
    g.add_edge("end", END)
    return deps, g.compile(checkpointer=checkpointer)


def _input(tmp_path, flags=FLAGS, sp_names=None):
    tsx = tmp_path / "tobe_root" / "front" / "T.tsx"
    tsx.parent.mkdir(parents=True, exist_ok=True)
    tsx.write_text("export default {}", encoding="utf-8")
    log = tmp_path / "logs" / "T_MIGRATE_LOG.md"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("# T 마이그레이션 로그\n", encoding="utf-8")
    return {"args": {"tobe_id": "T", "asis_id": "A", "subpage": "MAIN"}, "flags": dict(flags),
            "p1": {"asisFile": "C:/asis/A.aspx", "tsxPath": str(tsx), "spNames": sp_names or [], "backendSkip": False},
            "sp_own": {"dbOk": True, "existing": []},
            "scan": {"ran": True, "pass": 30, "fail": 1, "critical_high": 0, "low": 1},
            "sig_all": {"ran": True, "pass": False, "fail": 1, "ch": 1, "low": 0,
                        "hits": [{"severity": "High", "kind": "param-missing", "sp": "S", "where": "TRepository.cs:3", "detail": "@id 미전달"}]}}


def _ok(d):
    return d


def test_g9_fix_recheck_and_regression(tmp_path):
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "총 1건", "findings": [HIGH]}],
        "verify_dim:component-standard-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0건", "findings": []}],
        "refute": [{"real": True, "confidence": "high", "reason": "ASIS 에 학기 조건 실재"}],
        "triage": [{"items": [{"index": 0, "fixable": True, "reasonCode": "artifact", "reason": "산출물 누락",
                               "targetFiles": ["T.tsx"], "fixHint": "학기 DDLCommCdCtrl 추가"}]}],
        "fix": [{"fixedTitles": ["조회조건 누락"], "failedTitles": [], "filesChanged": ["T.tsx"], "summary": "학기 추가"}],
        "recheck": [{"resolvedTitles": ["조회조건 누락"], "unresolvedTitles": [], "regressions": ["T.tsx 미사용 import"], "summary": "해소"}],
        "regression_fix": [{"fixedTitles": ["회귀[1]"], "failedTitles": [], "filesChanged": ["T.tsx"], "summary": "import 제거"}],
        "regression_recheck": [{"resolvedTitles": ["회귀[1]"], "unresolvedTitles": [], "regressions": [], "summary": "해소"}],
    })
    deps, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path))
    runner.assert_drained()

    names = [c.name for c in runner.calls]
    assert sorted(names[:2]) == ["verify_dim:adv", "verify_dim:component-standard-checker"]
    assert names[2:] == ["refute", "triage", "fix", "recheck", "regression_fix", "regression_recheck"]
    by = {c.name: c for c in runner.calls}
    assert by["verify_dim:adv"].model == "opus" and by["verify_dim:adv"].agent is None
    assert by["verify_dim:adv"].schema == load_schema("FINDINGS") and by["refute"].schema == load_schema("VERDICT")
    assert by["triage"].schema == load_schema("TRIAGE") and by["fix"].schema == load_schema("FIXRES")
    assert by["recheck"].schema == load_schema("RECHECK") and by["regression_recheck"].schema == load_schema("RECHECK")
    assert "C:/asis/A.aspx" in by["verify_dim:adv"].prompt and "@id 미전달" in by["verify_dim:adv"].prompt  # 코드 검사 참고 주입
    assert "조회조건 누락" in by["refute"].prompt and "결함 목록 (총 1건)" in by["triage"].prompt
    assert "학기 DDLCommCdCtrl 추가" in by["fix"].prompt and "학기 추가" in by["recheck"].prompt
    assert "[1] T.tsx 미사용 import" in by["regression_fix"].prompt and "import 제거" in by["regression_recheck"].prompt

    v = out["verifier"]
    assert v["verdict"] == "PASS" and v["counts"] == {"critical": 0, "high": 0, "low": 0, "droppedFalsePositives": 0}
    assert len(v["fixedFindings"]) == 1 and v["fixedFindings"][0]["fixHint"] == "학기 DDLCommCdCtrl 추가"
    assert v["residualFindings"] == [] and v["regressions"] == [] and v["filesChanged"] == ["T.tsx"]
    assert [r["round"] for r in v["fixRounds"]] == [1, "regression"] and v["fixRounds"][1]["resolved"] == ["회귀[1]"]
    assert v["skippedDimensions"] == ["layout", "spequiv", "sprules"] and v["deadDimensions"] == []
    assert [d["dim"] for d in v["dimensions"]] == ["adv", "comp"] and v["dimensions"][0]["findings"][0]["verdict"] == "CONFIRMED"
    assert out["fix_rounds"] == {"v": 1, "vreg": 1}

    md = (tmp_path / "fix_logs_root" / "T_VERIFY.md").read_text(encoding="utf-8")
    assert "본류 자동검증(Step 4.7, langgraph)" in md and "## 자동수정 완료 (1건)" in md and "회귀 의심" not in md
    log = (tmp_path / "logs" / "T_MIGRATE_LOG.md").read_text(encoding="utf-8")
    assert log.count("## 본류 적대적 검증 결과 (Step 4.7)") == 1 and "- 판정: PASS" in log and "✅ 1건 해소 / 0건 잔존" in log


def test_g9_regression_left_open_is_reported(tmp_path):
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "1", "findings": [HIGH]}],
        "verify_dim:component-standard-checker": [NodeResult(ok=False, error="boom", attempts=2, metrics=[])],
        "refute": [{"real": True, "reason": "실재"}],
        "triage": [{"items": [{"index": 0, "fixable": True, "reasonCode": "artifact", "reason": "r", "targetFiles": ["T.tsx"], "fixHint": "h"}]}],
        "fix": [{"fixedTitles": ["조회조건 누락"], "failedTitles": [], "filesChanged": ["T.tsx"], "summary": "s"}],
        "recheck": [{"resolvedTitles": [], "unresolvedTitles": ["조회조건 누락"], "regressions": ["깨진 JSX"], "summary": "미해소"}],
        "regression_fix": [{"fixedTitles": [], "failedTitles": ["회귀[1]"], "filesChanged": [], "summary": "못 고침"}],
        "regression_recheck": [{"resolvedTitles": [], "unresolvedTitles": ["회귀[1]"], "regressions": ["새 회귀"], "summary": "잔존"}],
    })
    _, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path))
    runner.assert_drained()
    v = out["verifier"]
    assert v["verdict"] == "FAIL" and v["deadDimensions"] == ["comp"] and v["counts"]["high"] == 1
    assert v["regressions"] == ["깨진 JSX", "새 회귀"]
    assert v["residualFindings"][0]["title"] == "조회조건 누락"
    md = (tmp_path / "fix_logs_root" / "T_VERIFY.md").read_text(encoding="utf-8")
    assert "⚠️ 자동수정 회귀 의심 2건" in md and "검증 死 차원: comp" in md
    assert any("회귀" in w for w in out["warnings"])


def test_refuted_finding_skips_autofix(tmp_path):
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 1, "high": 0, "low": 1, "summary": "2", "findings": [
            {**HIGH, "severity": "Critical"}, {**HIGH, "severity": "Low", "title": "표기", "category": "후속입력", "detail": "Step 6 코드체계 S/O/A 권고"}]}],
        "verify_dim:component-standard-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "refute": [{"real": False, "confidence": "high", "reason": "기존 운영 SP 의도된 차이"}],
        "triage": [{"items": [{"index": 0, "fixable": False, "reasonCode": "pipeline", "reason": "후속 Step 입력"}]}],
    })
    _, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path))
    runner.assert_drained()
    v = out["verifier"]
    assert v["verdict"] == "PASS" and v["counts"] == {"critical": 0, "high": 0, "low": 1, "droppedFalsePositives": 1}
    assert v["fixRounds"] == [] and v["pipelineInputs"][0]["title"] == "표기"
    assert "fix" not in [c.name for c in runner.calls]


def test_autofix_off_and_not_adversarial(tmp_path):
    """adversarial off 여도 adv 차원은 돈다(JS 정본) — refute 만 생략된다."""
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "verify_dim:component-standard-checker": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "1", "findings": [HIGH]}],
    })
    _, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path, flags={**FLAGS, "verifier_adversarial": False, "verify_autofix": False}))
    runner.assert_drained()
    v = out["verifier"]
    assert v["verdict"] == "FAIL" and v["autoFixUsed"] is False and v["adversarialUsed"] is False
    assert v["skippedDimensions"] == ["layout", "spequiv", "sprules"] and "refute" not in [c.name for c in runner.calls]
    assert v["dimensions"][1]["findings"][0]["real"] is True and "verdict" not in v["dimensions"][1]["findings"][0]
    md = (tmp_path / "fix_logs_root" / "T_VERIFY.md").read_text(encoding="utf-8")
    assert "## 자동수정 완료" not in md and "조회조건 누락" in md


def test_sp_guard2_reports_only_new_alterations(tmp_path):
    class S:
        def __init__(self, name, m):
            self.name, self.create_date, self.modify_date = name, "2026-01-01", m

    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "1", "findings": [HIGH]}],
        "verify_dim:component-standard-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "verify_dim:sp-equivalence-verifier": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "verify_dim:sp-rules-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "refute": [{"real": True, "reason": "실재"}],
        "triage": [{"items": [{"index": 0, "fixable": True, "reasonCode": "artifact", "reason": "r", "targetFiles": ["T.tsx"], "fixHint": "h"}]}],
        "fix": [{"fixedTitles": ["조회조건 누락"], "failedTitles": [], "filesChanged": ["T.tsx"], "summary": "s"}],
        "recheck": [{"resolvedTitles": ["조회조건 누락"], "unresolvedTitles": [], "regressions": [], "summary": "ok"}],
    })
    mssql = FakeMssql([S("차세대_A", "2026-11-04 10:00"), S("차세대_B", "2026-11-04 09:00")])
    _, app = _app(tmp_path, runner, mssql)
    st = _input(tmp_path, sp_names=["차세대_A", "차세대_B"])
    st["sp_own"] = {"dbOk": True, "existing": [{"name": "차세대_A", "createDate": "x", "modifyDate": "2026-01-01"},
                                               {"name": "차세대_B", "createDate": "x", "modifyDate": "2026-01-01"}]}
    st["sp_protect"] = {"checked": True, "reused": ["차세대_A", "차세대_B"],
                        "altered": [{"name": "차세대_B", "before": "2026-01-01", "after": "2026-11-04 09:00"}]}  # Step 4 이전 위반
    out = app.invoke(st)
    runner.assert_drained()
    v = out["verifier"]
    assert [a["name"] for a in v["spProtect"]["altered"]] == ["차세대_A"] and v["spProtect"]["checked"] is True
    assert any("차세대_A" in r and "GC-026" in r for r in v["regressions"])
    assert "spequiv" in [d["dim"] for d in v["dimensions"]]


def test_g9_state_survives_sqlite_checkpointer(tmp_path):
    """Send 페이로드(_dim·_ref)·verifier 작업 dict 가 checkpoint 직렬화를 통과하는지."""
    from orchestrator.runs import open_store
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "1", "findings": [HIGH]}],
        "verify_dim:component-standard-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "refute": [{"real": True, "reason": "실재"}],
        "triage": [{"items": [{"index": 0, "fixable": True, "reasonCode": "artifact", "reason": "r", "targetFiles": ["T.tsx"], "fixHint": "h"}]}],
        "fix": [{"fixedTitles": ["조회조건 누락"], "failedTitles": [], "filesChanged": ["T.tsx"], "summary": "s"}],
        "recheck": [{"resolvedTitles": ["조회조건 누락"], "unresolvedTitles": [], "regressions": [], "summary": "ok"}],
    })
    conn, saver = open_store(tmp_path / "o.db")
    _, app = _app(tmp_path, runner, checkpointer=saver)
    cfg = {"configurable": {"thread_id": "T:1"}}
    out = app.invoke(_input(tmp_path), cfg)
    runner.assert_drained()
    assert out["verifier"]["verdict"] == "PASS" and app.get_state(cfg).values["verifier"]["autoFixCounts"] == {"fixed": 1, "residual": 0}
    conn.close()


def test_triage_renders_finding_without_locations(tmp_path):
    """asisLoc·tobeLoc 는 FINDINGS 에서 optional — 없어도 triage 렌더(StrictUndefined)·호출이 성공해야 한다."""
    bare = {k: HIGH[k] for k in ("category", "severity", "title", "detail", "evidence")}
    runner = DimFakeRunner({
        "verify_dim:adv": [{"verdict": "FAIL", "critical": 0, "high": 1, "low": 0, "summary": "1", "findings": [bare]}],
        "verify_dim:component-standard-checker": [{"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}],
        "triage": [{"items": [{"index": 0, "fixable": False, "reasonCode": "business", "reason": "업무 확인"}]}],
    })
    _, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path, flags={**FLAGS, "verifier_adversarial": False}))
    runner.assert_drained()
    triage = next(c for c in runner.calls if c.name == "triage")
    assert "위치: ASIS - → TOBE -" in triage.prompt
    assert out["verifier"]["residualFindings"] == [{"severity": "High", "title": "조회조건 누락", "reasonCode": "business", "reason": "업무 확인"}]
    md = (tmp_path / "fix_logs_root" / "T_VERIFY.md").read_text(encoding="utf-8")   # VERIFY.md 표도 위치 키 없이 작성
    assert "| 1 | 누락 | High |  |  | 조회조건 누락: 학기 조건 누락 |" in md


def test_skip_layout_false_runs_layout_dim(tmp_path):
    """단독 검증 경로 대비 — add_verifier(skip_layout=False) 면 layout 차원이 돈다."""
    empty = {"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "summary": "0", "findings": []}
    runner = DimFakeRunner({"verify_dim:adv": [empty], "verify_dim:component-standard-checker": [empty],
                            "verify_dim:layout-conformance-checker": [empty]})
    _, app = _app(tmp_path, runner, skip_layout=False)
    out = app.invoke(_input(tmp_path))
    runner.assert_drained()
    v = out["verifier"]
    assert [d["dim"] for d in v["dimensions"]] == ["adv", "comp", "layout"] and v["skippedDimensions"] == ["spequiv", "sprules"]
    assert v["verdict"] == "PASS" and v["fixRounds"] == []


def test_verify_after_false_makes_no_llm_calls(tmp_path):
    runner = DimFakeRunner({})
    _, app = _app(tmp_path, runner)
    out = app.invoke(_input(tmp_path, flags={**FLAGS, "verify_after": False}))
    runner.assert_drained()
    assert runner.calls == [] and out["verifier"] == {"status": "skipped", "verdict": "⏭ 건너뜀", "filesChanged": [], "regressions": []}
    assert not (tmp_path / "fix_logs_root" / "T_VERIFY.md").exists()
    assert "본류 적대적 검증" not in (tmp_path / "logs" / "T_MIGRATE_LOG.md").read_text(encoding="utf-8")


def test_migrate_log_section_is_replaced_on_rerun(tmp_path):
    from orchestrator.nodes.verifier import SECTION, upsert_section
    text = "# L\n\n## 검증 결함 자동수정 (Step 4.7)\n- a\n"
    once = upsert_section(text, f"{SECTION}\n- 판정: FAIL\n")
    twice = upsert_section(once + "## 다음 절\n- z\n", f"{SECTION}\n- 판정: PASS\n")
    assert twice.count(SECTION) == 1 and "- 판정: PASS" in twice and "FAIL" not in twice
    assert twice.index("## 검증 결함 자동수정") < twice.index(SECTION) < twice.index("## 다음 절")
