"""Task 11 — 메인 그래프 전 구간 배선 시나리오 G1~G8·G11·G12 (FakeRunner + 도구 대역, 실제 LLM·DB·도구 실행 없음)."""
import copy
import json
import shutil
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path

from langgraph.types import Command

from orchestrator.adapters.tools import ToolResult
from orchestrator.adapters.tracker import TrackerRow, upsert_tracker
from orchestrator.args import parse_args
from orchestrator.driver import EXIT_BLOCKED, EXIT_OK, EXIT_PAUSED, drive
from orchestrator.graphs.main import Deps, build_main_graph, status_log
from orchestrator.nodes.asis_model import extract
from orchestrator.runner import FakeRunner, NodeResult
from orchestrator.runs import open_store, record_run
from orchestrator.tests.test_driver import CLOCK, make_cfg
from orchestrator.tests.test_phase1 import P1
from orchestrator.tests.test_tracker_execpath import make_db

SP = "차세대_X_조회"
FX_RAW = json.loads(Path("orchestrator/tests/fixtures/facts_TEC003.json").read_text(encoding="utf-8"))
# 정답지 = SPEC 계획 SP → pl_compare 불일치 0 → 경량 게이트(gate_lite) 경로
FX_OK = copy.deepcopy(FX_RAW)
FX_OK["program_list"]["tobe_sp"] = [SP]
GATE_OK = {"verdict": "PASS", "critical": 0, "high": 0, "low": 0, "findings": []}
GATE_BAD = {"verdict": "FAIL", "critical": 1, "high": 0, "low": 0,
            "findings": [{"severity": "Critical", "title": "t", "detail": "d", "recommendation": "r"}]}
GATE_PL = {"verdict": "FAIL", "critical": 0, "high": 1, "low": 0,
           "findings": [{"severity": "High", "title": f"PL_CONFLICT: {SP} ↔ 엑셀", "detail": "d", "recommendation": "r"}]}
AUTOFIX = {"fixes": [], "notFixed": []}
LAYOUT_OK = {"pass": True, "violations": [], "note": ""}
P3 = {"gapCount": 0, "fixedFiles": []}
SPEC_TEXT = ("# 화면\n## DB 메타 — SP 명명 고정\n" + f"조회 SP: {SP} " + "x" * 100 + "\n## MAIN 상세\n" + "y" * 700 + "\n")


class Stamp:
    def __init__(self, name):
        self.name, self.create_date, self.modify_date = name, "2026-01-01 00:00:00.000", "2026-01-01 00:00:00.000"


class Db:
    last_error = ""

    def __init__(self, stamps=(), cands=(), menu=1):
        self.stamps, self.cands, self.menu = list(stamps), list(cands), menu

    def ping(self):
        return True

    def query(self, sql, params=()):
        if "sql_expression_dependencies" in sql and "VALUES" in sql and self.cands:
            # missing_obj_pre 1회만 후보를 돌려준다(생성 후 missing_obj_post 는 신규 미존재 없음)
            c, self.cands = self.cands, []
            return c
        if "COUNT(*) AS cnt" in sql:
            return [{"cnt": 1}]
        return []

    def sp_snapshot(self, names):
        return [s for s in self.stamps if s.name in names]

    def menu_count(self, pid):
        return self.menu


class Tools:
    """run_tool 대역 — 스크립트 이름별 ToolResult. 호출 기록·시나리오별 결과 교체."""

    def __init__(self, facts=FX_OK, sp_ch=(0,), sig=({"pass": True, "fail": 0, "ch": 0, "low": 0, "hits": []},), tsc=(0,)):
        self.facts, self.sp_ch, self.sig, self.tsc = facts, list(sp_ch), list(sig), list(tsc)
        self.calls: list[str] = []

    def count(self, name):
        return sum(1 for c in self.calls if c == name)

    def __call__(self, args, **k):
        s = Path(str(args[0])).name
        self.calls.append(s)
        if s == "facts-pack.py":
            return ToolResult(True, 0, stdout="FACTS_RESULT: pl=exact", json=copy.deepcopy(self.facts), summary={"pl": "exact"})
        if s == "sp-checker.py":
            ch = self.sp_ch.pop(0) if len(self.sp_ch) > 1 else self.sp_ch[0]
            line = f"SP_RESULT: PASS=1 FAIL={ch} SKIP=0 CH={ch}"
            out = (f"  FAIL [High] 규칙 위반\n{line}" if ch else line)
            return ToolResult(True, 0, stdout=out, summary={"PASS": 1, "FAIL": ch, "SKIP": 0, "CH": ch})
        if s == "sp-signature.py":
            out = Path(args[args.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps({"sps": [{"name": SP, "exists": True, "params": [], "columns": [], "uncertain": False,
                                                "multiResult": False, "selectCount": 1, "rowstates": []}]},
                                      ensure_ascii=False), encoding="utf-8")
            return ToolResult(True, 0, stdout="SPSIG_RESULT: SP=1 OK=1 MISSING=0 UNCERTAIN=0 MULTI=0",
                              summary={"SP": 1, "OK": 1, "MISSING": 0, "UNCERTAIN": 0, "MULTI": 0})
        if s == "sig-compare.py":
            j = self.sig.pop(0) if len(self.sig) > 1 else self.sig[0]
            return ToolResult(True, 0, stdout=json.dumps(j), json=copy.deepcopy(j),
                              summary={"PASS": int(j["pass"]), "FAIL": j["fail"], "CH": j["ch"]})
        if s == "cs-compile-check.sh":
            return ToolResult(True, 0, stdout="CS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=3s reason=ok")
        if s == "scan.sh":
            return ToolResult(True, 0, stdout="SCAN_SUMMARY pass=5 fail=0 skip=0 critical_high=0 low=0")
        if s == "cs-catch-checker.py":
            return ToolResult(True, 0, stdout="CATCH_RESULT: PASS=1 FAIL=0 CH=0", summary={"PASS": 1, "FAIL": 0, "CH": 0})
        if s == "tsx-style-checker.py":
            return ToolResult(True, 0, stdout="TSX_RESULT: PASS=1 FAIL=0", summary={"PASS": 1, "FAIL": 0})
        if s == "tsc-check.sh":
            own = self.tsc.pop(0) if len(self.tsc) > 1 else self.tsc[0]
            out = ("OWN_ERROR src/pages/C/VJC003.tsx(9,1): error TS2741: Property 'keyExpr' is missing\n" * own
                   + f"TSC_RESULT: ran=1 errors={own} own={own} masked=0 elapsed=5s prebuild=0s mode=b")
            return ToolResult(True, 0, stdout=out, summary={"ran": 1, "errors": own, "own": own, "masked": 0})
        return ToolResult(True, 0, stdout="")  # baseline-capture · db-render-views · db-dump


def prepare(tmp_path, monkeypatch, *, tools=None, flags=None, refs=1, tobe="VJC003", paths=None):
    """메인 그래프 전 구간을 실제 실행 없이 돌릴 환경 — 도구 대역 주입 + tracker DB + SPEC. (cfg, tools)."""
    tools = tools or Tools()
    for mod in ("facts", "sp", "lanes", "phase3", "post"):  # run_tool 을 import 한 노드 모듈 전부 (verifier 는 미사용)
        monkeypatch.setattr(f"orchestrator.nodes.{mod}.run_tool", tools)
    monkeypatch.setattr("orchestrator.nodes.facts.tobe_behind", lambda root: 0)
    monkeypatch.setattr("orchestrator.nodes.phase3.tsx_refs", lambda root, tobe_id: refs)
    monkeypatch.setattr("orchestrator.nodes.lanes.page_files", lambda root, tid, kind: [])
    cfg = make_cfg(tmp_path)
    cfg = replace(cfg, paths=replace(cfg.paths, db_path=make_db(tmp_path), **(paths or {})),
                  flags=replace(cfg.flags, **(flags or {})))
    spec = Path(cfg.paths.specs_root) / f"{tobe}_SPEC.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(SPEC_TEXT, encoding="utf-8")
    return cfg, tools


def setup(tmp_path, monkeypatch, script, *, tools=None, db=None, flags=None, refs=1, tobe="VJC003", paths=None):
    cfg, tools = prepare(tmp_path, monkeypatch, tools=tools, flags=flags, refs=refs, tobe=tobe, paths=paths)
    deps = Deps(config=cfg, runner=FakeRunner(script), mssql=db or Db(), clock=CLOCK)
    conn, saver = open_store(tmp_path / "o.db")
    app = build_main_graph(deps).compile(checkpointer=saver)
    asis = "/GEFF/CORP/C/EDC26U_01" if tobe.endswith("_01") else "/GEFF/CORP/C/EDC26U"
    a = parse_args(f"-AS-IS: {asis} -TO-BE: /ECFF/CORP/C/{tobe}")
    record_run(conn, "T1", tobe, "running", CLOCK())
    status_log(deps, tobe).init(tobe, a.asis_id)
    return deps, app, conn, {"args": asdict(a)}, tools


def base_script(p1=P1):
    return {"phase1": [p1], "answer_key": ["ok"], "phase2c": ["ok"], "phase2a": ["ok"], "phase2b": ["ok"],
            "layout_check": [LAYOUT_OK], "phase3": [P3]}


def names(deps):
    return [c.name for c in deps.runner.calls]


def result(tmp_path, tobe="VJC003"):
    return json.loads((tmp_path / "logs" / f"{tobe}_RESULT.json").read_text(encoding="utf-8"))


# ───────────────────────── G1 정상 ─────────────────────────

def test_g1_happy_path_order(tmp_path, monkeypatch):
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, base_script())
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    assert n[:2] == ["phase1", "answer_key"] and n.index("phase2c") < n.index("phase2a")
    assert "spec_gate" not in n                                   # 경량 게이트 통과
    r = result(tmp_path)
    assert r["status"] == "ok" and r["exec_path"] == "langgraph"
    assert r["gate_lite"]["escalate"] is False and r["verifier"]["status"] == "skipped"
    table = (tmp_path / "logs" / "VJC003_STATUSTABLE.md").read_text(encoding="utf-8")
    # GC-061: 등록은 노드가 됐다(테스트 deps 엔 writer 없음 → ⏭). 미구현은 Playwright 만
    assert table.count("미구현(Plan 3)") == 1 and "| 등록 | ⏭ (쓰기 어댑터 없음) |" in table
    assert "thread=T1" in table and "thread=?" not in table
    row = sqlite3.connect(deps.config.paths.db_path).execute("SELECT exec_path FROM tracker WHERE tobe_id='VJC003'").fetchone()
    assert row[0] == "langgraph"
    # check_a·check_b 는 같은 슈퍼스텝이라 sig_all 캐시를 서로 못 본다 — 레인당 1회(최대 2회)
    assert tools.count("facts-pack.py") == 1 and tools.count("sig-compare.py") == 2
    assert sum("Phase2" in w and "잔존" in w for w in r["warnings"]) == 0
    deps.runner.assert_drained()


def test_g1b_path_switch_warning(tmp_path, monkeypatch):
    """이전 완료가 core 경로면 preflight 가 경로 전환 경고."""
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, base_script())
    upsert_tracker(deps.config.paths.db_path, TrackerRow("VJC003", "EDC26U", "m", "2026-10-01 10:00", False, 1, 0, 1))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    assert any("경로 전환(core→langgraph)" in w for w in result(tmp_path)["warnings"])


# ───────────────────────── G1c~e ASIS 체크리스트 · 프론트 타입검사 ─────────────────────────

FX_ASIS = Path("orchestrator/tests/fixtures/asis_KCB22S.aspx")


def asis_setup(tmp_path, monkeypatch, script, *, cover: bool, tools=None):
    """EDC26U(=KCB22S 복사본)를 ASIS 2015 루트에 두고, cover=True 면 체크리스트 키워드를 모두 담은 SPEC 을 쓴다.
    frontend_client_root 를 설정하고 app_rel_for 를 고정해 tsc-check.sh 가 실제로 호출되게 한다."""
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, script, tools=tools,
                                        paths={"frontend_client_root": tmp_path / "client"})
    monkeypatch.setattr("orchestrator.nodes.lanes.app_rel_for", lambda tsx, root: "apps/ECFF/CORP")
    dst = Path(deps.config.paths.asis_2015_root) / "GEFF" / "CORP" / "C"
    dst.mkdir(parents=True)
    shutil.copy(FX_ASIS, dst / "EDC26U.aspx")
    shutil.copy(FX_ASIS.with_name(FX_ASIS.name + ".cs"), dst / "EDC26U.aspx.cs")
    if cover:
        words = " ".join(k.split("|")[0] for c in extract(FX_ASIS)["checklist"] for k in c["keywords"])
        (Path(deps.config.paths.specs_root) / "VJC003_SPEC.md").write_text(
            SPEC_TEXT + "## ASIS 체크리스트 대응\n" + words + "\n", encoding="utf-8")
    return deps, app, conn, inp, tools


def test_g1c_asis_checklist_injected_and_covered(tmp_path, monkeypatch):
    deps, app, conn, inp, tools = asis_setup(tmp_path, monkeypatch, base_script(), cover=True)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    p1_prompt = next(c for c in deps.runner.calls if c.name == "phase1").prompt
    assert "ASIS 구조 체크리스트" in p1_prompt and "btn-unwired-btnSearch" in p1_prompt and "420px" in p1_prompt
    r = result(tmp_path)
    assert r["asis_model"]["found"] is True and len(r["asis_model"]["checklist"]) >= 4
    assert r["p1"]["checklistMissing"] == [] and "spec_gate" not in names(deps)          # 다 다뤘으면 경량 게이트
    assert tools.count("tsc-check.sh") == 1 and r["check_b"]["tsc"]["ran"] is True and r["check_b"]["tsc"]["own"] == 0
    deps.runner.assert_drained()


def test_g1d_asis_checklist_missing_escalates_to_spec_gate(tmp_path, monkeypatch):
    s = {**base_script(), "spec_gate": [GATE_OK]}
    deps, app, conn, inp, _ = asis_setup(tmp_path, monkeypatch, s, cover=False)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    r = result(tmp_path)
    miss = [c["id"] for c in r["p1"]["checklistMissing"]]
    assert "btn-unwired-btnSearch" in miss and r["p1"]["needsConfirm"] is True
    assert names(deps).count("spec_gate") == 1                                          # needsConfirm → 정밀 게이트
    assert any("ASIS 체크리스트" in w and "정밀 게이트로 승격" in w for w in r["warnings"])
    deps.runner.assert_drained()


def test_g1e_tsc_own_error_fixes_lane_b_once(tmp_path, monkeypatch):
    s = {**base_script(), "phase2b_fix": ["ok"], "layout_check": [LAYOUT_OK, LAYOUT_OK]}
    deps, app, conn, inp, tools = asis_setup(tmp_path, monkeypatch, s, cover=True, tools=Tools(tsc=(1, 0)))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    assert n.count("phase2b_fix") == 1 and "phase2a_fix" not in n and tools.count("tsc-check.sh") == 2
    fix = next(c for c in deps.runner.calls if c.name == "phase2b_fix").prompt
    assert "TypeScript 타입 오류" in fix and "TS2741" in fix
    assert result(tmp_path)["check_b"]["pass"] is True
    deps.runner.assert_drained()


# ───────────────────────── G2 출력전용 ─────────────────────────

def test_g2_backend_skip_runs_only_lane_b(tmp_path, monkeypatch):
    p1 = {**P1, "backendSkip": True, "backendSkipReason": "출력전용", "spNames": []}
    s = base_script(p1)
    s.pop("phase2c")
    s.pop("phase2a")
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    assert "phase2a" not in n and "phase2c" not in n and "phase2b" in n
    assert tools.count("sp-signature.py") == 0 and tools.count("cs-compile-check.sh") == 0
    deps.runner.assert_drained()


# ───────────────────────── G3 재사용 SP 만 ─────────────────────────

def test_g3_reuse_only_skips_phase2c(tmp_path, monkeypatch):
    s = base_script()
    s.pop("phase2c")
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s, db=Db(stamps=[Stamp(SP)]))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    assert "phase2c" not in names(deps) and tools.count("sp-checker.py") == 0
    r = result(tmp_path)
    assert r["sp_own"]["existing"][0]["name"] == SP and r["sp_protect"]["checked"] is True
    deps.runner.assert_drained()


# ───────────────────────── G4 SP 검사 → 2c 수정 1회 ─────────────────────────

def test_g4_sp_check_fix_once(tmp_path, monkeypatch):
    s = {**base_script(), "phase2c_fix": ["ok"]}
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s, tools=Tools(sp_ch=(1, 0)))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    assert names(deps).count("phase2c_fix") == 1 and tools.count("sp-checker.py") == 2
    assert result(tmp_path)["sp_check"]["ch"] == 0
    deps.runner.assert_drained()


# ───────────────────────── G5 시그니처 불일치 → 백엔드 레인만 수정 ─────────────────────────

def test_g5_sig_mismatch_fixes_lane_a_only(tmp_path, monkeypatch):
    bad = {"pass": False, "fail": 1, "ch": 1, "low": 0,
           "hits": [{"severity": "High", "kind": "param-missing", "sp": SP, "file": "VJC003Repository.cs", "detail": "@id"}]}
    ok = {"pass": True, "fail": 0, "ch": 0, "low": 0, "hits": []}
    s = {**base_script(), "phase2a_fix": ["ok"]}
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s, tools=Tools(sig=(bad, ok)))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    assert n.count("phase2a_fix") == 1 and "phase2b_fix" not in n
    r = result(tmp_path)
    assert r["check_a"]["pass"] is True and r["check_b"]["pass"] is True
    assert n.index("phase3") > n.index("phase2a_fix")
    steps = [h.next for h in app.get_state_history({"configurable": {"thread_id": "T1"}})]
    assert sum("join_lanes" in s for s in steps) == 1             # join_lanes(defer) 는 두 레인 종료 후 정확히 1회
    deps.runner.assert_drained()


# ───────────────────────── G6 게이트 Critical ⏸ ─────────────────────────

def test_g6_gate_critical_interrupt_then_abort(tmp_path, monkeypatch):
    p1 = {**P1, "difficulty": 3}
    s = {"phase1": [p1], "answer_key": ["ok"], "spec_gate": [GATE_BAD], "spec_autofix": [AUTOFIX], "gate_confirm": [GATE_BAD]}
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, s)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED
    assert result(tmp_path)["interrupt"][0]["point"] == "GATE_CRITICAL"
    assert drive(app, Command(resume="abort"), "T1", conn, deps, "VJC003") == EXIT_BLOCKED
    r = result(tmp_path)
    assert r["status"] == "blocked" and r["block_reason"] == "GATE_CRITICAL"
    assert "phase2c" not in names(deps)
    deps.runner.assert_drained()


def test_g6b_gate_critical_recheck_then_pass(tmp_path, monkeypatch):
    p1 = {**P1, "difficulty": 3}
    s = {**base_script(p1), "spec_gate": [GATE_BAD, GATE_OK], "spec_autofix": [AUTOFIX], "gate_confirm": [GATE_BAD]}
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, s)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED
    assert drive(app, Command(resume="recheck"), "T1", conn, deps, "VJC003") == EXIT_OK
    assert names(deps).count("spec_gate") == 2
    deps.runner.assert_drained()


def test_g6c_gate_critical_proceed_then_pl_conflict_pause(tmp_path, monkeypatch):
    """I4 — Critical 과 PL_CONFLICT 가 함께 남으면 GATE_CRITICAL 이 먼저, proceed 뒤 PL_CONFLICT 도 사람에게 보인다."""
    p1 = {**P1, "difficulty": 3}
    both = {"verdict": "FAIL", "critical": 1, "high": 1, "low": 0,
            "findings": GATE_BAD["findings"] + GATE_PL["findings"]}
    s = {**base_script(p1), "spec_gate": [GATE_BAD], "spec_autofix": [AUTOFIX], "gate_confirm": [both]}
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, s)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED
    assert result(tmp_path)["interrupt"][0]["point"] == "GATE_CRITICAL"
    assert drive(app, Command(resume="proceed|PL 확인 완료"), "T1", conn, deps, "VJC003") == EXIT_PAUSED
    assert result(tmp_path)["interrupt"][0]["point"] == "PL_CONFLICT"
    assert "phase2c" not in names(deps)
    assert drive(app, Command(resume="proceed|엑셀 오타"), "T1", conn, deps, "VJC003") == EXIT_OK
    r = result(tmp_path)
    assert r["gate_overridden"] is True and r["pl_conflict_override"] is True
    notes = sqlite3.connect(deps.config.paths.db_path).execute(
        "SELECT notes FROM tracker WHERE tobe_id='VJC003'").fetchone()[0]
    assert notes == "⚠️ 게이트 수동통과 / ⚠️ 정답지 불일치 수동승인"
    deps.runner.assert_drained()


# ───────────────────────── G7 MISSING_OBJECTS ⏸ ─────────────────────────

def test_g7_missing_objects_proceed_with_note(tmp_path, monkeypatch):
    p1 = {**P1, "asisSpNames": ["ASIS_SP"]}
    cand = [{"referenced_by": "ASIS_SP", "obj": "tke217h", "sch": "", "db": "", "kind": ""}]
    judge = {"missing": [{"object": "tke217h", "kind": "table", "referencedBy": "ASIS_SP", "usage": "SELECT"}], "dynamicSqlSps": []}
    s = {**base_script(p1), "missing_judge": [judge]}
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, s, db=Db(cands=cand))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED
    r = result(tmp_path)
    assert r["interrupt"][0]["point"] == "MISSING_OBJECTS"
    assert (tmp_path / "fix_logs_root" / "VJC003_MISSINGOBJ.md").is_file()
    assert drive(app, Command(resume="proceed|tke217h 유지"), "T1", conn, deps, "VJC003") == EXIT_OK
    c2 = next(c for c in deps.runner.calls if c.name == "phase2c")
    assert "tke217h 유지" in c2.prompt
    assert result(tmp_path)["missing_decision"] == "tke217h 유지"
    deps.runner.assert_drained()


# ───────────────────────── G8 PL_CONFLICT ⏸ ─────────────────────────

def test_g8_pl_conflict_recheck_reruns_facts(tmp_path, monkeypatch):
    # 원본 fixture 정답지(TEC003 SP) ≠ SPEC 계획(차세대_X_조회) → notInList → 정밀 게이트
    s = {**base_script(), "spec_gate": [GATE_BAD], "spec_autofix": [AUTOFIX], "gate_confirm": [GATE_PL]}
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s, tools=Tools(facts=FX_RAW))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED
    assert result(tmp_path)["interrupt"][0]["point"] == "PL_CONFLICT"
    assert (tmp_path / "fix_logs_root" / "VJC003_PLCONFLICT.md").is_file()
    tools.facts = FX_OK                                            # 엑셀 재동기화로 정답지 정정
    assert drive(app, Command(resume="recheck"), "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    # facts·pl_compare 만 재실행(Phase1 재생성 없음) → 불일치 해소 → 게이트 재판정이 경량 게이트로 통과
    assert tools.count("facts-pack.py") == 2 and n.count("phase1") == 1 and n.count("spec_gate") == 1
    r = result(tmp_path)
    assert r["pl_sp"]["notInList"] == [] and r["gate_lite"]["escalate"] is False
    deps.runner.assert_drained()


def test_g8b_pl_conflict_recheck_still_mismatched_reruns_spec_gate(tmp_path, monkeypatch):
    """정답지가 그대로면 재판정이 다시 정밀 게이트로 — spec_gate 2회째에서 통과."""
    s = {**base_script(), "spec_gate": [GATE_PL, GATE_OK]}
    deps, app, conn, inp, tools = setup(tmp_path, monkeypatch, s, tools=Tools(facts=FX_RAW))
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_PAUSED      # spec_gate 직후 PL_CONFLICT (gate_fix_route)
    assert result(tmp_path)["interrupt"][0]["point"] == "PL_CONFLICT"
    assert drive(app, Command(resume="recheck"), "T1", conn, deps, "VJC003") == EXIT_OK
    assert tools.count("facts-pack.py") == 2 and names(deps).count("spec_gate") == 2
    deps.runner.assert_drained()


# ───────────────────────── G11 ORPHAN ─────────────────────────

def test_g11_orphan_flag_off_warns_and_completes(tmp_path, monkeypatch):
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, base_script(), db=Db(menu=0), refs=0, tobe="VJC003_01")
    assert drive(app, inp, "T1", conn, deps, "VJC003_01") == EXIT_OK
    r = result(tmp_path, "VJC003_01")
    assert r["reach"]["orphan"] is True and any("orphan" in w for w in r["warnings"])
    deps.runner.assert_drained()


def test_g11_orphan_flag_on_pauses(tmp_path, monkeypatch):
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, base_script(), db=Db(menu=0), refs=0, tobe="VJC003_01",
                                    flags={"orphan_interrupt": True})
    assert drive(app, inp, "T1", conn, deps, "VJC003_01") == EXIT_PAUSED
    assert result(tmp_path, "VJC003_01")["interrupt"][0]["point"] == "ORPHAN"
    assert drive(app, Command(resume="proceed|별도 연결 작업 예정"), "T1", conn, deps, "VJC003_01") == EXIT_OK
    r = result(tmp_path, "VJC003_01")
    assert r["orphan_ack"] is True and any("별도 연결 작업 예정" in w for w in r["warnings"])
    deps.runner.assert_drained()


# ───────────────────────── G12 레인 실패 → resume ─────────────────────────

def test_g12_lane_a_failure_blocks_then_resume_without_rerunning_lane_b(tmp_path, monkeypatch):
    s = base_script()
    s["phase2a"] = [NodeResult(ok=False, error="boom", attempts=2), "ok"]
    deps, app, conn, inp, _ = setup(tmp_path, monkeypatch, s)
    assert drive(app, inp, "T1", conn, deps, "VJC003") == EXIT_BLOCKED
    r = result(tmp_path)
    assert r["status"] == "blocked" and r["reason"] == "PHASE2_FAILED"
    assert drive(app, None, "T1", conn, deps, "VJC003") == EXIT_OK
    n = names(deps)
    assert n.count("phase2b") == 1 and n.count("phase2a") == 2
    deps.runner.assert_drained()
