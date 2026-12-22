import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.adapters.tools import ToolResult
from orchestrator.errors import FatalNodeError
from orchestrator.nodes.phase3 import (missing_obj_post_node, orphan_route, phase3_node, reach_route, reachability_node,
                                       record_node, scan_fix_node, scan_node, scan_route, tsx_refs)
from orchestrator.prompts import render
from orchestrator.runner import FakeRunner
from orchestrator.runner.claude_cli import NodeResult
from orchestrator.tests.test_tracker_execpath import make_db


class D:
    class config:
        class paths:
            workspace_root = Path("."); tobe_root = Path("C:/tobe"); logs_root = Path("x"); commands_root = Path("c"); fix_logs_root = Path("x"); db_path = Path("x")

    class mssql:
        @staticmethod
        def menu_count(pid): return 0


def _deps(tmp_path, *, mssql=None, runner=None, db_path=None):
    paths = SimpleNamespace(workspace_root=Path("."), tobe_root=tmp_path / "tobe", logs_root=tmp_path / "logs",
                            commands_root=Path("c"), fix_logs_root=tmp_path / "fix", specs_root=tmp_path / "specs",
                            db_path=db_path or tmp_path / "none.db")
    return SimpleNamespace(config=SimpleNamespace(paths=paths), mssql=mssql, runner=runner,
                           clock=lambda: datetime(2026, 11, 4, 15, 7))


# ── scan ──

def test_scan_node_parses_summary(monkeypatch, tmp_path):
    D.config.paths.logs_root = tmp_path
    monkeypatch.setattr("orchestrator.nodes.phase3.run_tool", lambda *a, **k: ToolResult(True, 1, stdout="\x1b[31mFAIL\x1b[0m x\nSCAN_SUMMARY pass=10 fail=2 skip=1 critical_high=1 low=1"))
    out = scan_node(D())({"args": {"tobe_id": "X"}})
    assert out["scan"]["critical_high"] == 1 and out["scan"]["ran"] is True and (tmp_path / "X_SCAN.log").exists()
    assert scan_route({"scan": out["scan"], "fix_rounds": {"scan": 0}}) == "scan_fix"
    assert scan_route({"scan": out["scan"], "fix_rounds": {"scan": 1}}) == "sp_guard"


def test_scan_node_passes_bash_and_args(monkeypatch, tmp_path):
    seen = {}

    def fake(args, **k):
        seen.update(args=args, **k)
        return ToolResult(True, 0, stdout="SCAN_SUMMARY pass=3 fail=0 skip=0 critical_high=0 low=0")
    monkeypatch.setattr("orchestrator.nodes.phase3.run_tool", fake)
    out = scan_node(_deps(tmp_path))({"args": {"tobe_id": "X"}})
    assert seen["args"] == [str(Path("c") / "phase3" / "scan.sh"), "X"] and seen["bash"] is True
    assert out["scan"] == {"ran": True, "pass": 3, "fail": 0, "skip": 0, "critical_high": 0, "low": 0}
    assert scan_route({"scan": out["scan"], "fix_rounds": {"scan": 0}}) == "sp_guard"


def test_scan_node_without_summary_is_unchecked(monkeypatch, tmp_path):
    monkeypatch.setattr("orchestrator.nodes.phase3.run_tool", lambda *a, **k: ToolResult(False, error="도구 없음: c/phase3/scan.sh"))
    out = scan_node(_deps(tmp_path))({"args": {"tobe_id": "X"}})
    assert out["scan"] == {"ran": False, "reason": "도구 없음: c/phase3/scan.sh"}
    assert "미검사" in out["warnings"][0] and "도구 없음" in out["warnings"][0]
    assert scan_route({"scan": out["scan"], "fix_rounds": {}}) == "sp_guard"


def test_scan_fix_renders_protected_and_log_tail(tmp_path):
    deps = _deps(tmp_path, runner=FakeRunner({"scan_fix": ["ok"]}))
    deps.config.paths.logs_root.mkdir(parents=True)
    log = "x" * 20000 + "\n\x1b[0;31m  FAIL [High]\x1b[0m [TSX-ALERT] alert 사용\n  FAIL [Low] [L1] 경미\nSCAN_SUMMARY pass=1 fail=2 skip=0 critical_high=1 low=1\n"
    (deps.config.paths.logs_root / "X_SCAN.log").write_text(log, encoding="utf-8")
    st = {"args": {"tobe_id": "X", "subpage": "MAIN"}, "scan": {"ran": True, "critical_high": 1},
          "sp_own": {"existing": [{"name": "차세대_보호_조회"}]}, "fix_rounds": {"scan": 0}}
    out = scan_fix_node(deps)(st)
    assert out["fix_rounds"] == {"scan": 1}
    prompt = deps.runner.calls[0].prompt
    assert "- 차세대_보호_조회" in prompt and "[TSX-ALERT] alert 사용" in prompt and "\x1b[" not in prompt
    assert "[L1] 경미" not in prompt.split("## scan 로그")[0]  # Low 는 수정 대상 목록에서 제외
    assert deps.runner.calls[0].model == "opus" and deps.runner.calls[0].timeout_s == 1800
    assert len(prompt) < 12000 + 4000  # 꼬리 12000자만


# ── phase3 ──

def _p3_state(**over):
    st = {"args": {"tobe_id": "X", "subpage": "MAIN", "notes": "없음"}, "p1": {"backendSkip": False, "spNames": ["차세대_A_조회"]},
          "sp_own": {"existing": [{"name": "차세대_B_저장"}]},
          "missing_pre": {"missing": [{"object": "tke217d", "kind": "table", "referencedBy": "asis_sp", "usage": "FROM"}]},
          "missing_decision": "", "facts": {"owner": "홍길동"}}
    st.update(over)
    return st


def test_phase3_node_renders_blocks_and_returns_p3(tmp_path):
    deps = _deps(tmp_path, runner=FakeRunner({"phase3": [{"gapCount": 2, "fixedFiles": ["a.tsx"]}]}))
    out = phase3_node(deps)(_p3_state())
    assert out["p3"] == {"gapCount": 2, "fixedFiles": ["a.tsx"]} and out["phase3_end_time"] == "2026-11-04 15:07"
    assert out["fix_rounds"] == {"scan": 0}
    spec = deps.runner.calls[0]
    assert spec.model == "opus" and spec.schema["required"] == ["gapCount", "fixedFiles"]
    for frag in ("## 재사용 SP 보호", "- 차세대_B_저장", "## 미존재 참조 객체", "- tke217d (table) ← asis_sp: FROM",
                 "(미기재) → 원문 이름 그대로 유지", "작 성 자 : 홍길동", "5-1. SP 내용 검증", "6개 파일 + SP", "## 갭 스캔 결과"):
        assert frag in spec.prompt, frag
    assert "진행기록" not in spec.prompt  # prog 블록 삭제


def test_phase3_prompt_backend_skip_and_minimal_state(tmp_path):
    deps = _deps(tmp_path, runner=FakeRunner({"phase3": [{"gapCount": 0, "fixedFiles": []}]}))
    st = {"args": {"tobe_id": "X", "subpage": "_01", "notes": "없음"}, "p1": {"backendSkip": True}}
    phase3_node(deps)(st)
    p = deps.runner.calls[0].prompt
    assert "2개 파일(TS interface + TSX)" in p and "5-1." not in p and "## 재사용 SP 보호" not in p
    assert "## 미존재 참조 객체" not in p and "담당자 미확인" in p and "·SP 변경 테이블" not in p


def test_phase3_node_fatal(tmp_path):
    deps = _deps(tmp_path, runner=FakeRunner({"phase3": [NodeResult(ok=False, error="boom", attempts=2)]}))
    with pytest.raises(FatalNodeError):
        phase3_node(deps)(_p3_state())


# ── missing_obj_post ──

class FakeMssql:
    def __init__(self, cand_rows, still=()):
        self.cand_rows, self.still, self.sqls = cand_rows, set(still), []

    def query(self, sql, params=()):
        self.sqls.append((sql, params))
        if "sys.sql_modules" in sql:
            seg = params[-1]
            return [{"cnt": 1 if any(s in seg for s in self.still) else 0}]
        return self.cand_rows


_ROWS = [
    {"referenced_by": "차세대_A_조회", "obj": "tke217d", "sch": "appdb1", "db": "", "kind": ""},     # ASIS 에서도 없던 것 → known
    {"referenced_by": "차세대_A_조회", "obj": "tga999m", "sch": "", "db": "", "kind": ""},           # 새로 들어온 미존재
    {"referenced_by": "차세대_A_조회", "obj": "t_ext", "sch": "dbo", "db": "inhousebank", "kind": ""},  # 외부 DB → 제외
    {"referenced_by": "(호출 대상 — 화면에서 직접 호출)", "obj": "차세대_A_조회", "sch": "", "db": "", "kind": "proc"},
]


def test_missing_post_introduced_and_substituted_when_keep(tmp_path):
    ms = FakeMssql(_ROWS, still=())
    out = missing_obj_post_node(_deps(tmp_path, mssql=ms))(_p3_state(missing_decision="원문 유지"))
    mp = out["missing_post"]
    assert mp["checked"] is True
    assert [m["object"] for m in mp["introduced"]] == ["tga999m", "차세대_A_조회"]
    assert mp["substituted"] == ["tke217d"]
    assert any("DB에 없는 객체" in w for w in out["warnings"]) and any("치환 의심" in w for w in out["warnings"])
    like_sql, like_params = ms.sqls[1]
    assert "N'차세대_A_조회'" in like_sql and like_params == ("%tke217d%",)


def test_missing_post_not_substituted_when_still_referenced_or_replaced(tmp_path):
    out = missing_obj_post_node(_deps(tmp_path, mssql=FakeMssql(_ROWS[:1], still=("tke217d",))))(_p3_state())
    assert out["missing_post"]["introduced"] == [] and out["missing_post"]["substituted"] == []
    assert not out.get("warnings")
    ms = FakeMssql([])
    out = missing_obj_post_node(_deps(tmp_path, mssql=ms))(_p3_state(missing_decision="tke220d 로 대체"))
    assert out["missing_post"]["substituted"] == [] and len(ms.sqls) == 1  # 대체 결정이면 본문 검사 생략


def test_missing_post_skips_and_db_failure(tmp_path):
    out = missing_obj_post_node(_deps(tmp_path, mssql=None))(_p3_state(p1={"backendSkip": True, "spNames": ["차세대_A_조회"]}))
    assert out["missing_post"]["checked"] is False and "warnings" not in out

    class Boom:
        def query(self, sql, params=()):
            raise RuntimeError("no db")
    out = missing_obj_post_node(_deps(tmp_path, mssql=Boom()))(_p3_state())
    assert out["missing_post"]["checked"] is False and "미검사" in out["warnings"][0]


# ── reachability ──

def test_reachability_orphan_warning_vs_interrupt(tmp_path, monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.phase3.tsx_refs", lambda root, tobe_id: 0)
    D.config.paths.fix_logs_root = tmp_path
    st = {"args": {"tobe_id": "SIB019_01", "subpage": "_01", "form": "A"}, "flags": {"orphan_interrupt": False}, "p1": {"tsxPath": "x.tsx"}}
    out = reachability_node(D())(st)
    assert out["reach"]["orphan"] is True and (tmp_path / "SIB019_01_ORPHAN.md").exists()
    assert reach_route({**st, "reach": out["reach"]}) == "record"
    assert reach_route({**st, "flags": {"orphan_interrupt": True}, "reach": out["reach"]}) == "orphan_interrupt"
    assert reach_route({**st, "flags": {"orphan_interrupt": True}, "reach": out["reach"], "orphan_ack": True}) == "record"
    assert out["fix_rounds"] == {"orphan_recheck": 0} and len(out["warnings"]) == 1
    assert "자동 연결 금지" in (tmp_path / "SIB019_01_ORPHAN.md").read_text(encoding="utf-8")


def test_reachability_interrupt_mode_has_no_warning(tmp_path, monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.phase3.tsx_refs", lambda root, tobe_id: 0)
    st = {"args": {"tobe_id": "SIB019_01", "subpage": "_01", "form": "A"}, "flags": {"orphan_interrupt": True}, "p1": {}}
    out = reachability_node(_deps(tmp_path, mssql=D.mssql))(st)
    assert out["reach"]["orphan"] is True and "warnings" not in out


def test_reachability_connected_and_main_form_a(tmp_path, monkeypatch):
    monkeypatch.setattr("orchestrator.nodes.phase3.tsx_refs", lambda root, tobe_id: 2)
    st = {"args": {"tobe_id": "SIB019_01", "subpage": "_01", "form": "B"}, "flags": {}, "p1": {}}
    out = reachability_node(_deps(tmp_path, mssql=D.mssql))(st)
    assert out["reach"]["orphan"] is False and out["reach"]["status"].startswith("✅")
    assert not (tmp_path / "fix" / "SIB019_01_ORPHAN.md").exists()

    monkeypatch.setattr("orchestrator.nodes.phase3.tsx_refs", lambda root, tobe_id: 0)

    class Down:
        @staticmethod
        def menu_count(pid): raise RuntimeError("db down")
    st = {"args": {"tobe_id": "SIB019", "subpage": "MAIN", "form": "A"}, "flags": {}, "p1": {}}
    out = reachability_node(_deps(tmp_path, mssql=Down))(st)
    assert out["reach"]["orphan"] is False and out["reach"]["status"] == "등록 대기" and out["reach"]["menu"] == -1


def test_tsx_refs_excludes_self_and_node_modules(tmp_path):
    apps = tmp_path / "80.Client" / "acme.app.client" / "apps" / "M"
    apps.mkdir(parents=True)
    (apps / "SIB019_01.tsx").write_text("export const SIB019_01 = 1", encoding="utf-8")
    (apps / "SIB019.tsx").write_text("tabPath: 'M/SIB019_01'", encoding="utf-8")
    (apps / "SIB019_02.tsx").write_text("SIB019_012 아님", encoding="utf-8")
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "z.tsx").write_text("SIB019_01", encoding="utf-8")
    assert tsx_refs(tmp_path, "SIB019_01") == 1
    assert tsx_refs(tmp_path, "SIB019_09") == 0


def test_orphan_route_three_ways():
    assert orphan_route({"status": "blocked"}) == "END"
    assert orphan_route({"fix_rounds": {"orphan_recheck": 1}}) == "reachability"
    assert orphan_route({"fix_rounds": {"orphan_recheck": 1}, "orphan_ack": True}) == "record"
    assert orphan_route({"fix_rounds": {}}) == "record"


# ── record ──

_LOG = "# X\n\n- 생성 완료 일시: (Step 4에서 기록)\n- 소요 시간: (최종 완료 일시 − 시작 일시)\n"


def test_record_upserts_langgraph_row_and_fills_log(tmp_path):
    db = make_db(tmp_path)
    deps = _deps(tmp_path, db_path=db)
    deps.config.paths.logs_root.mkdir(parents=True)
    log = deps.config.paths.logs_root / "SLD004_01_MIGRATE_LOG.md"
    log.write_text(_LOG, encoding="utf-8")
    st = {"args": {"tobe_id": "SLD004_01", "asis_id": "EDC26U_01", "subpage": "_01"},
          "p1": {"menuName": "메뉴", "backendSkip": True}, "phase3_end_time": "2026-11-04 15:07",
          "scan": {"ran": True, "pass": 10, "fail": 2, "skip": 1, "critical_high": 0, "low": 2}}
    out = record_node(deps)(st)
    row = sqlite3.connect(db).execute("SELECT asis_id, menu_name, completed_at, phase2a, phase2c, scan_pass, scan_fail, "
                                      "scan_total, exec_path FROM tracker WHERE tobe_id='SLD004_01'").fetchone()
    assert row == ("EDC26U_01", None, "2026-11-04 15:07", "⏭", "⏭", 10, 2, 13, "langgraph")
    assert "- 생성 완료 일시: 2026-11-04 15:07\n" in log.read_text(encoding="utf-8")
    assert "(최종 완료 일시 − 시작 일시)" in log.read_text(encoding="utf-8")  # 다른 자리표시는 finalize 몫
    assert out["fix_rounds"] == {"orphan_recheck": 0} and not out.get("warnings")


def test_record_main_menu_and_unchecked_scan_and_db_failure(tmp_path):
    db = make_db(tmp_path)
    st = {"args": {"tobe_id": "SLD004", "asis_id": "EDC26U", "subpage": "MAIN"},
          "p1": {"menuName": "메뉴", "backendSkip": False}, "phase3_end_time": "2026-11-04 15:07", "scan": {"ran": False}}
    out = record_node(_deps(tmp_path, db_path=db))(st)
    row = sqlite3.connect(db).execute("SELECT menu_name, phase2a, scan_pass, scan_total FROM tracker WHERE tobe_id='SLD004'").fetchone()
    assert row == ("메뉴", "✅", None, None)
    assert any("MIGRATE_LOG" in w for w in out.get("warnings", []))  # 로그 파일 없음 경고

    out = record_node(_deps(tmp_path, db_path=tmp_path / "nope" / "x.db"))(st)
    assert any("finalize 재시도" in w for w in out["warnings"])


def test_phase3_template_has_all_numbered_items():
    p = render("phase3", args={"tobe_id": "X", "subpage": "MAIN", "notes": ""}, p1={"backendSkip": False}, spec_path="s",
               log_path="l", commands_root="c", tobe_root="t", protected=[], missing={}, missing_decision="", facts={})
    for n in ("1. ", "2. ", "3. ", "4. ", "5. ", "5-1. ", "6. ", "7. "):
        assert f"\n{n}" in "\n" + p, n


def test_record_writes_proceed_decisions_to_tracker_notes_once(tmp_path):
    """I3 — 사람 proceed 결정(게이트 수동통과·정답지 수동승인·미존재 객체·orphan)을 tracker.notes 에 남긴다. resume 재실행 멱등."""
    db = make_db(tmp_path)
    deps = _deps(tmp_path, db_path=db)
    st = {"args": {"tobe_id": "SLD004", "asis_id": "EDC26U", "subpage": "MAIN"},
          "p1": {"menuName": "메뉴", "backendSkip": False}, "phase3_end_time": "2026-11-04 15:07", "scan": {"ran": False},
          "gate_overridden": True, "pl_conflict_override": True, "missing_ack": True, "missing_decision": "원문 이름 유지",
          "orphan_ack": True, "orphan_note": "부모 탭 연결은 별도 작업"}
    record_node(deps)(st)
    record_node(deps)(st)  # resume 재실행
    notes = sqlite3.connect(db).execute("SELECT notes FROM tracker WHERE tobe_id='SLD004'").fetchone()[0]
    parts = notes.split(" / ")
    assert parts == ["⚠️ 게이트 수동통과", "⚠️ 정답지 불일치 수동승인", "미존재 객체 결정: 원문 이름 유지",
                     "orphan 수동승인: 부모 탭 연결은 별도 작업"]


def test_record_no_decisions_leaves_notes_empty(tmp_path):
    db = make_db(tmp_path)
    st = {"args": {"tobe_id": "SLD004", "asis_id": "EDC26U", "subpage": "MAIN"},
          "p1": {"menuName": "메뉴", "backendSkip": False}, "phase3_end_time": "2026-11-04 15:07", "scan": {"ran": False}}
    record_node(_deps(tmp_path, db_path=db))(st)
    assert sqlite3.connect(db).execute("SELECT notes FROM tracker WHERE tobe_id='SLD004'").fetchone()[0] is None


def test_orphan_proceed_keeps_note(monkeypatch):
    from orchestrator.nodes import phase3 as T
    monkeypatch.setattr(T, "interrupt", lambda payload: "proceed|부모 탭 연결은 별도 작업")
    out = T.orphan_interrupt({"args": {"tobe_id": "X"}, "reach": {"menu": 0, "refs": 0}})
    assert out["orphan_ack"] is True and out["orphan_note"] == "부모 탭 연결은 별도 작업"


def test_scan_node_unchecked_keeps_reason(monkeypatch, tmp_path):
    monkeypatch.setattr("orchestrator.nodes.phase3.run_tool", lambda *a, **k: ToolResult(False, error="Git Bash 없음"))
    out = scan_node(_deps(tmp_path))({"args": {"tobe_id": "X"}})
    assert out["scan"] == {"ran": False, "reason": "Git Bash 없음"}


def test_record_notes_sp_revision_into_configured_db(tmp_path):
    """GC-063 — Repository 가 `*_수정본` 을 부르면 record 노드가 설정된 db_path 의 sp_revisions 에 메모한다(사유는 로그 줄)."""
    db = make_db(tmp_path)
    deps = _deps(tmp_path, db_path=db)
    deps.config.paths.workspace_root = Path(__file__).resolve().parents[2]
    repo = deps.config.paths.tobe_root / "B"
    repo.mkdir(parents=True)
    (repo / "ZZZ996Repository.cs").write_text(
        'var r = await _dapRepo.GetProc<X>("appdb1", "appdb1.차세대_테스트_가족_조회_01_수정본", p);\n', encoding="utf-8")
    deps.config.paths.logs_root.mkdir(parents=True)
    (deps.config.paths.logs_root / "ZZZ996_MIGRATE_LOG.md").write_text(
        _LOG + "- [수정본 SP] 차세대_테스트_가족_조회_01 → 차세대_테스트_가족_조회_01_수정본 — 원본 복호화 누락\n", encoding="utf-8")
    st = {"args": {"tobe_id": "ZZZ996", "asis_id": "X", "subpage": "MAIN"},
          "p1": {"menuName": "메뉴", "backendSkip": False}, "phase3_end_time": "2026-11-04 15:07", "scan": {"ran": False}}
    out = record_node(deps)(st)
    assert not out.get("warnings"), out
    rows = sqlite3.connect(db).execute("SELECT original_sp, revised_sp, reason, reported_at FROM sp_revisions WHERE tobe_id='ZZZ996'").fetchall()
    assert rows == [("차세대_테스트_가족_조회_01", "차세대_테스트_가족_조회_01_수정본", "원본 복호화 누락", None)]
