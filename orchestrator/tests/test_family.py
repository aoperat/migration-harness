"""GC-079 — 묶음(부모+자식) 실행: 계획 선행 → 병렬 생성 → 연결 → 마무리."""
import copy
import json
from pathlib import Path

import pytest

from orchestrator import family as F
from orchestrator.args import ArgsError, parse_args
from orchestrator.driver import EXIT_BLOCKED, EXIT_OK
from orchestrator.graphs.main import Deps
from orchestrator.runner import FakeRunner
from orchestrator.runs import open_store
from orchestrator.tests.test_core_graph import LAYOUT_OK, P3, SP, SPEC_TEXT, Db, prepare
from orchestrator.tests.test_driver import CLOCK
from orchestrator.tests.test_phase1 import P1

PARENT = "-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003"
CHILD = "-AS-IS: /GEFF/CORP/C/EDC26U_01 -TO-BE: /ECFF/CORP/C/VJC003_01 상세"
PLAN = {"structure": "list-detail", "host": "VJC003", "children": [], "sharedFiles": [], "planWritten": True, "summary": "s"}
WIRE = {"wired": [{"tobeId": "VJC003_01", "how": "replaceWith"}], "unresolved": [], "filesChanged": ["VJC003.tsx"],
        "summary": "s"}


# ── 순수 함수 ──

def test_position_table():
    assert F.position((), None, False) == "none"
    assert F.position(("sp_ownership",), "planned", False) == "planned"
    assert F.position(("post_entry",), "generated", False) == "generated"
    assert F.position(("spec_gate",), "blocked", False) == "plan"
    assert F.position(("phase3",), "blocked", False) == "gen"
    assert F.position(("verify_dim",), "crashed", False) == "gen"
    assert F.position(("build",), "blocked", False) == "post"
    assert F.position(("gate_critical_interrupt",), "paused", True) == "paused"
    assert F.position((), "ok", False) == "done"
    assert F.position((), "blocked", False) == "none"        # abort 로 끝난 실행은 새로 시작


def test_read_members_orders_parent_first_and_rejects_mixed_base(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text(f"# 주석\n{CHILD}\n\n{PARENT}\n", encoding="utf-8")
    assert [m.tobe_id for m in F.read_members(f)] == ["VJC003", "VJC003_01"]
    f.write_text(f"{PARENT}\n-AS-IS: /GEFF/CORP/C/EDC27U -TO-BE: /ECFF/CORP/C/VJC004\n", encoding="utf-8")
    with pytest.raises(ArgsError, match="같은 부모"):
        F.read_members(f)
    f.write_text(f"{PARENT}\n{PARENT}\n", encoding="utf-8")
    with pytest.raises(ArgsError, match="중복"):
        F.read_members(f)


def test_sp_reservation_and_collision():
    p1 = {"spNames": ["appdb1.차세대_A_조회", "[appdb1].[차세대_A_저장]", "차세대_공용_기존"]}
    fresh = F.new_sp_names(p1, {"차세대_공용_기존"})
    assert fresh == ["차세대_A_조회", "차세대_A_저장"]          # 스키마 접두 제거, DB 에 있는 이름은 예약 대상 아님
    reserved = {"차세대_A_조회": "X001"}
    assert F.find_collisions(reserved, fresh, "X001_01") == ["차세대_A_조회"]
    assert F.find_collisions(reserved, fresh, "X001") == []    # 자기 예약은 충돌 아님
    note = F.reservation_note(reserved, "X001", Path("L/X001_FAMILY.md"))
    assert "차세대_A_조회 ← X001" in note and "사용 금지" in note and "X001_FAMILY.md" in note
    assert "연결 단계" in F.reservation_note({}, "X001")


def test_discover_reports_missing_siblings_and_unassigned_targets(tmp_path, monkeypatch):
    asis = tmp_path / "asis" / "B"
    asis.mkdir(parents=True)
    (asis / "KEB10S.aspx.cs").write_text(
        'Response.Redirect("KEB11U_01.aspx?mulpum_no=" + no);\nwindow.open("KEPopSosogSearch.aspx");\n'
        'x = "KEB99U.aspx";', encoding="utf-8")
    monkeypatch.setattr(F, "tsx_refs_self", lambda root, tid: 0)
    rows = [{"asis_id": "KEB10S", "tobe_id": "VFB007"}, {"asis_id": "KEB11U_01", "tobe_id": "VFB007_01"},
            {"asis_id": "KEB11U_02", "tobe_id": "VFB007_02"}]
    members = [parse_args("-AS-IS: /GEFF/ECAR/B/KEB10S -TO-BE: /ECFF/ARTI/B/VFB007")]
    d = F.discover(members, rows, [tmp_path / "asis"], tmp_path / "tobe")
    assert d["host"] == "VFB007" and d["host_in_family"] is True
    assert d["siblings_missing"] == ["VFB007_01", "VFB007_02"]            # 목록엔 있는데 요청에 없음
    assert d["unassigned_targets"] == [{"from": "VFB007", "asis": "KEB99U"}]   # TOBE ID 없는 이동 대상
    assert d["popups"] == ["KEPopSosogSearch"]
    assert len(d["questions"]) == 2 and "KEB99U" in d["questions"][1]


def test_discover_skips_targets_that_are_family_members(tmp_path, monkeypatch):
    """목록 ASIS ID 가 틀려 인자로 정정한 구성원(VFB005_06 ← KEB07U_07)의 화면은 'TOBE ID 없음' 으로 묻지 않는다."""
    asis = tmp_path / "asis" / "B"
    asis.mkdir(parents=True)
    (asis / "KEB07U_01.aspx.cs").write_text('Response.Redirect("KEB07U_07.aspx" + q);', encoding="utf-8")
    monkeypatch.setattr(F, "tsx_refs_self", lambda root, tid: 0)
    rows = [{"asis_id": "KEB07U_01", "tobe_id": "VFB005_01"}, {"asis_id": "KEB07U_06", "tobe_id": "VFB005_06"}]
    members = [parse_args("-AS-IS: /GEFF/ECAR/B/KEB07U_01 -TO-BE: /ECFF/ARTI/B/VFB005_01"),
               parse_args("-AS-IS: /GEFF/ECAR/B/KEB07U_07 -TO-BE: /ECFF/ARTI/B/VFB005_06")]
    d = F.discover(members, rows, [tmp_path / "asis"], tmp_path / "tobe")
    assert d["unassigned_targets"] == [] and not any("KEB07U_07" in q for q in d["questions"])


def test_member_log_does_not_reuse_family_output_name(tmp_path, monkeypatch):
    """구성원 로그가 묶음 출력(_family-{BASE}.out)을 덮어쓰면 안 된다 (VFB005 실사고)."""
    seen = {}

    def fake_run(cmd, cwd, stdout, stderr, env):
        seen["name"] = Path(stdout.name).name
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(F.subprocess, "run", fake_run)
    assert F._spawn_member("VFB005", F.GEN_STOP, tmp_path) == 0
    assert seen["name"] == "_family-member-VFB005.out"


def test_discover_children_only_marks_existing_host(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "tsx_refs_self", lambda root, tid: 1 if tid == "VFB007" else 0)
    members = [parse_args("-AS-IS: /GEFF/ECAR/B/KEB11U_01 -TO-BE: /ECFF/ARTI/B/VFB007_01")]
    d = F.discover(members, [], [tmp_path], tmp_path)
    assert (d["host"], d["host_in_family"], d["host_existing"]) == ("VFB007", False, True)


# ── 묶음 전체 (FakeRunner · 도구 대역) ──

class FamDb(Db):
    """sys.procedures 조회에 existing 을 돌려준다 — 기존 SP 는 예약·충돌 대상이 아니다."""

    def __init__(self, existing=()):
        super().__init__()
        self.existing = list(existing)

    def query(self, sql, params=()):
        if "sys.procedures" in sql and "name IN" in sql:
            return [{"name": n} for n in self.existing if n in params]
        return super().query(sql, params)


def fam_env(tmp_path, monkeypatch, db, script):
    cfg, tools = prepare(tmp_path, monkeypatch)
    (Path(cfg.paths.specs_root) / "VJC003_01_SPEC.md").write_text(SPEC_TEXT, encoding="utf-8")
    monkeypatch.setattr(F, "FAMILIES_DIR", tmp_path / "families")
    monkeypatch.setattr(F, "LANES_DIR", tmp_path / "lanes")
    monkeypatch.setattr(F, "LOCK_DIR", tmp_path / "locks")
    monkeypatch.setattr(F, "load_pl_index", lambda path=None: [])
    monkeypatch.setattr(F, "tsx_refs", lambda root, tid: 1)
    monkeypatch.setattr(F, "tsx_refs_self", lambda root, tid: 0)
    deps = Deps(config=cfg, runner=FakeRunner(script), mssql=db, clock=CLOCK)
    store = open_store(tmp_path / "o.db")
    logs = Path(cfg.paths.logs_root)
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "VJC003_FAMILY.md").write_text("# 연결 약속", encoding="utf-8")   # FakeRunner 는 파일을 쓰지 않는다
    members = F.read_members(_args_file(tmp_path))
    spawn = lambda tid, until, logs_root: F.member_resume(tid, until, deps, store)   # noqa: E731 — 같은 프로세스에서
    return deps, store, members, spawn, logs


def _args_file(tmp_path):
    f = tmp_path / "fam.txt"
    f.write_text(f"{PARENT}\n{CHILD}\n", encoding="utf-8")
    return f


def two(x):
    return [copy.deepcopy(x), copy.deepcopy(x)]


def full_script():
    return {"phase1": two(P1), "answer_key": two("ok"), "phase2c": two("ok"), "phase2a": two("ok"),
            "phase2b": two("ok"), "layout_check": two(LAYOUT_OK), "phase3": two(P3),
            "family_plan": [PLAN], "family_wire": [WIRE]}


def test_family_runs_plan_first_then_generates_wires_and_finishes(tmp_path, monkeypatch):
    deps, store, members, spawn, logs = fam_env(tmp_path, monkeypatch, FamDb(existing=[SP]), full_script())
    said = []
    code = F.run_family(members, parallel=1, deps=deps, store=store, spawn=spawn, say=said.append)
    assert code == EXIT_OK, said
    order = [c.name for c in deps.runner.calls]
    # 계획 선행: 두 구성원의 phase1 이 모두 끝난 뒤에야 연결 약속·생성(phase2c)이 시작된다
    assert order.index("family_plan") > max(i for i, n in enumerate(order) if n == "phase1")
    assert min(i for i, n in enumerate(order) if n == "phase2c") > order.index("family_plan")
    # 연결은 두 구성원 생성이 끝난 뒤 1회
    assert order.count("family_wire") == 1
    assert order.index("family_wire") > max(i for i, n in enumerate(order) if n == "phase3")
    # 구성원 NOTES 에 묶음 안내가 들어갔다 (연결은 연결 단계 담당)
    p1_prompts = [c.prompt for c in deps.runner.calls if c.name == "phase1"]
    assert all("[묶음 VJC003]" in p for p in p1_prompts)
    # 생성 단계 프롬프트는 연결 약속 문서를 읽으라는 안내를 받는다
    assert any("VJC003_FAMILY.md" in c.prompt for c in deps.runner.calls if c.name == "phase2b")
    for tid in ("VJC003", "VJC003_01"):
        assert json.loads((logs / f"{tid}_RESULT.json").read_text(encoding="utf-8"))["status"] == "ok"
    res = json.loads((logs / "VJC003_FAMILY_RESULT.json").read_text(encoding="utf-8"))
    assert res["generated"] == ["VJC003", "VJC003_01"] and res["unconnected"] == [] and res["host_resend"] is False
    lane = json.loads((tmp_path / "lanes" / "fam-VJC003.json").read_text(encoding="utf-8"))
    assert lane["ids"] == ["VJC003", "VJC003_01"] and lane["finished_at"]
    deps.runner.assert_drained()


def test_family_blocks_on_sp_name_collision_before_generation(tmp_path, monkeypatch):
    """두 구성원이 같은 신규 SP 이름을 잡으면(DB 에 없음) 병렬 생성 전에 멈춘다."""
    script = {"phase1": two(P1), "answer_key": two("ok")}
    deps, store, members, spawn, logs = fam_env(tmp_path, monkeypatch, FamDb(existing=[]), script)
    said = []
    code = F.run_family(members, parallel=1, deps=deps, store=store, spawn=spawn, say=said.append)
    assert code == EXIT_BLOCKED and any("SP 이름 충돌" in s for s in said)
    assert "phase2c" not in [c.name for c in deps.runner.calls]
    fam = json.loads((tmp_path / "families" / "VJC003.json").read_text(encoding="utf-8"))
    assert fam["collisions"] and fam["plan_states"] == {"VJC003": "planned", "VJC003_01": "planned"}
    # 둘째 구성원 phase1 프롬프트에는 첫째가 예약한 이름이 '사용 금지' 로 전달됐다
    second = [c.prompt for c in deps.runner.calls if c.name == "phase1"][1]
    assert "사용 금지" in second and "← VJC003" in second


def test_family_continue_skips_finished_stages(tmp_path, monkeypatch):
    """한 번 끝난 묶음을 다시 돌려도 LLM 을 다시 부르지 않는다(구성원 위치를 읽어 남은 단계만)."""
    deps, store, members, spawn, logs = fam_env(tmp_path, monkeypatch, FamDb(existing=[SP]), full_script())
    assert F.run_family(members, parallel=1, deps=deps, store=store, spawn=spawn, say=lambda s: None) == EXIT_OK
    n = len(deps.runner.calls)
    assert F.run_family(members, parallel=1, deps=deps, store=store, spawn=spawn, say=lambda s: None) == EXIT_OK
    assert len(deps.runner.calls) == n
