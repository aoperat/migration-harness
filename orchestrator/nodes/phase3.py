"""Phase 3 구간 — phase3(LLM) → scan(코드)/scan_fix(LLM) ⟲1 → missing_obj_post(코드) → reachability(코드, ORPHAN) → record(코드).

정본: migrate-asis-core.js(phase3Prompt·missing-obj-post), verify-fix-core.js(scan 루프·scanFixPrompt), migrate-asis.md Step 3.6(도달성)·4·4.5.
missing_obj_post 는 JS 의 sonnet 에이전트(MISSINGOBJ_POST)를 읽기 전용 SQL 2종으로 대체한다 — 후보는 gate.missing_candidates_sql,
stillReferenced 는 sys.sql_modules LIKE. scan.sh 는 tracker 를 UPSERT 하므로 테스트에서 실제 실행하지 않는다.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from langgraph.types import interrupt

from ..adapters.logs import fill_placeholders
from ..adapters.textparse import parse_scan_summary, strip_ansi
from ..adapters.tools import run_tool
from ..adapters.tracker import TrackerRow, append_tracker_note_once, upsert_tracker
from ..prompts import render
from ..schemas import load_schema
from .common import FIX_MAX, llm, nlit, scan_cols
from .gate import ACTIONS, missing_candidates_sql
from .sp import new_sp_names, reused_names

SCAN_TIMEOUT_S = 900
SCAN_LOG_TAIL = 12000
_SCAN_FAIL = re.compile(r"^\s*FAIL \[(Critical|High)\]\s*(.*)$", re.M)
_KEEP = re.compile(r"유지|그대로|keep", re.I)


def _ctx(deps, state: dict) -> dict:
    a = state["args"]
    p = deps.config.paths
    mp = state.get("missing_pre") or {}
    # 템플릿은 StrictUndefined — 부분 상태여도 렌더되도록 쓰는 키만 정규화해 넘긴다
    return {"args": a, "p1": state.get("p1") or {},
            "spec_path": str(p.specs_root / f"{a['tobe_id']}_SPEC.md"),
            "log_path": str(p.logs_root / f"{a['tobe_id']}_MIGRATE_LOG.md"),
            "commands_root": str(p.commands_root), "tobe_root": str(p.tobe_root),
            "protected": reused_names(state),
            "missing": {"missing": mp.get("missing") or []},
            "missing_decision": state.get("missing_decision") or "",
            "facts": state.get("facts") or {}}


# ── phase3 (LLM, 갭 스캔) ──

def phase3_node(deps):
    def phase3(state: dict) -> dict:
        out, m = llm(deps.runner, "phase3", render("phase3", **_ctx(deps, state)), model="opus",
                     schema=load_schema("PHASE3"), fatal="PHASE3_FAILED")
        return {"p3": out, "phase3_end_time": f"{deps.clock():%Y-%m-%d %H:%M}", "metrics": m, "fix_rounds": {"scan": 0}}
    return phase3


# ── scan (scan.sh) / scan_fix (LLM) ⟲ FIX_MAX ──

def _scan_log_path(deps, tobe_id: str) -> Path:
    return deps.config.paths.logs_root / f"{tobe_id}_SCAN.log"


def scan_node(deps):
    def scan(state: dict) -> dict:
        p = deps.config.paths
        tobe_id = state["args"]["tobe_id"]
        r = run_tool([str(p.commands_root / "phase3" / "scan.sh"), tobe_id], cwd=p.workspace_root, summary_key=None,
                     timeout_s=SCAN_TIMEOUT_S, bash=True)
        log = _scan_log_path(deps, tobe_id)
        log.parent.mkdir(parents=True, exist_ok=True)
        text = r.stdout + (r.stderr or "")  # JS 의 `2>&1 | tee` 동치
        log.write_text(text if r.ran else f"[scan.sh 미실행] {r.error}\n{text}", encoding="utf-8")
        s = parse_scan_summary(text)
        if not s.ran:
            why = r.error or (f"exit {r.returncode}, SCAN_SUMMARY 없음" if r.ran else "미실행")
            return {"scan": {"ran": False, "reason": why}, "warnings": [f"scan.sh 미실행/요약 없음 — ⚠️ 미검사 ({why})"]}
        return {"scan": {"ran": True, "pass": s.pass_, "fail": s.fail, "skip": s.skip,
                         "critical_high": s.critical_high, "low": s.low}}
    return scan


def scan_route(state: dict) -> str:
    sc = state.get("scan") or {}
    rounds = (state.get("fix_rounds") or {}).get("scan", 0)
    return "scan_fix" if sc.get("ran") and sc.get("critical_high", 0) > 0 and rounds < FIX_MAX else "sp_guard"


def scan_fail_titles(log_text: str) -> list[str]:
    """ANSI 제거 후 `FAIL [Critical|High] …` 줄 — Low 는 수정 대상 아님(verify-fix-core failTitles 동치)."""
    return [f"[{sev}] {title.rstrip()}" for sev, title in _SCAN_FAIL.findall(strip_ansi(log_text))]


def scan_fix_node(deps):
    def scan_fix(state: dict) -> dict:
        a = state["args"]
        p = deps.config.paths
        path = _scan_log_path(deps, a["tobe_id"])
        try:
            text = strip_ansi(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            text = ""
        prompt = render("scan_fix", args=a, commands_root=str(p.commands_root), scan_log_path=str(path),
                        log_path=str(p.logs_root / f"{a['tobe_id']}_MIGRATE_LOG.md"),
                        critical_high=(state.get("scan") or {}).get("critical_high", 0),
                        fail_titles=scan_fail_titles(text), protected=reused_names(state),
                        scan_log=text[-SCAN_LOG_TAIL:])
        out, m = llm(deps.runner, "scan_fix", prompt, model="opus", timeout_s=1800)
        res = {"fix_rounds": {"scan": (state.get("fix_rounds") or {}).get("scan", 0) + 1}, "metrics": m}
        if out is None:
            res["warnings"] = ["scan_fix(LLM) 실패 — 수정 없이 재검사"]
        return res
    return scan_fix


# ── missing_obj_post (GC-034 생성 후) ──

def _like_escape(s: str) -> str:
    return s.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")


def _empty_post() -> dict:
    return {"checked": False, "introduced": [], "substituted": [], "dynamicSqlSps": []}


def missing_obj_post_node(deps):
    def missing_obj_post(state: dict) -> dict:
        names = [] if (state.get("p1") or {}).get("backendSkip") else new_sp_names(state)
        if not names:
            return {"missing_post": _empty_post()}
        asis_missing = [str(m.get("object", "")) for m in (state.get("missing_pre") or {}).get("missing") or [] if m.get("object")]
        known = {n.split(".")[-1].lower() for n in asis_missing}
        decision = state.get("missing_decision") or ""
        # 한계(JS 동일): 결정 문장 하나로 전체 판정 — "A는 대체, B는 유지" 처럼 섞이면 A 도 치환 의심으로 뜬다(경고일 뿐)
        keep = not decision or bool(_KEEP.search(decision))
        try:
            rows = deps.mssql.query(missing_candidates_sql(names))
            introduced = []
            for r in rows:
                if r.get("db"):  # 다른 DB 참조 — 이 서버에서 확인 불가(external-db), 보고 대상 아님
                    continue
                if r.get("kind") != "proc" and str(r["obj"]).lower() in known:
                    continue
                proc = r.get("kind") == "proc"
                introduced.append({"object": ".".join(x for x in (r.get("sch"), r["obj"]) if x),
                                   "kind": "proc" if proc else "unknown", "referencedBy": r["referenced_by"],
                                   "usage": "대상 SP 자체가 DB 에 없음" if proc else "미해결 참조(sys.sql_expression_dependencies)"})
            substituted: list[str] = []
            if keep and asis_missing:
                in_list = ", ".join(nlit(n) for n in names)
                sql = ("SELECT COUNT(*) AS cnt FROM sys.sql_modules m JOIN sys.procedures p ON p.object_id = m.object_id "
                       f"WHERE p.name IN ({in_list}) AND m.definition LIKE ?")
                for n in asis_missing:
                    seg = n.split(".")[-1]
                    if int(deps.mssql.query(sql, (f"%{_like_escape(seg)}%",))[0]["cnt"]) == 0:
                        substituted.append(n)
        except Exception as e:  # noqa: BLE001 — DB 미연결은 미검사(JS 와 동일, 차단 안 함)
            return {"missing_post": _empty_post(), "warnings": [f"참조 객체 존재 검사(생성 후) 실패 — {e} (미검사)"]}
        warnings = []
        if introduced:
            warnings.append("⚠ 생성 SP가 DB에 없는 객체 참조 — "
                            + ", ".join(f"{m['object']}←{m['referencedBy']}" for m in introduced)
                            + " (실행 시 Invalid object name, GC-034)")
        if substituted:
            warnings.append(f"⚠ ASIS 미존재 객체가 TOBE SP에서 사라짐 — {', '.join(substituted)} "
                            "(다른 테이블로 치환 의심, 사람 확인 필요 — GC-034)")
        res = {"missing_post": {"checked": True, "introduced": introduced, "substituted": substituted, "dynamicSqlSps": []}}
        if warnings:
            res["warnings"] = warnings
        return res
    return missing_obj_post


# ── reachability (Step 3.6 — 탐지 전용, 자동 연결 금지) ──

_PRUNE = {"node_modules", "dist", ".git", "bin", "obj"}


def tsx_refs(tobe_root, tobe_id: str) -> int:
    """자기 파일(stem == tobe_id) 외 *.tsx 중 tobe_id 를 식별자 경계로 포함하는 파일 수. apps 폴더가 있으면 그 아래만 본다."""
    root = Path(tobe_root)
    apps = root / "80.Client" / "acme.app.client" / "apps"
    base = apps if apps.is_dir() else root
    pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(tobe_id)}(?![A-Za-z0-9_])")
    count = 0
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in _PRUNE]
        for fn in filenames:
            if not fn.endswith(".tsx") or fn[:-4] == tobe_id:
                continue
            try:
                text = (Path(dirpath) / fn).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if pat.search(text):
                count += 1
    return count


def _orphan_md(a: dict, tsx_path: str) -> str:
    tobe_id = a["tobe_id"]
    base = re.sub(r"_\d{2}$", "", tobe_id)
    base_asis = a.get("asis_base_id") or re.sub(r"_\d{2}$", "", a.get("asis_id") or "") or "{BASE_ASIS}"
    tab = f"{a['tobe_path']}/{tobe_id}" if a.get("tobe_path") else tobe_id
    return (f"# {tobe_id} 미연결(orphan) — 연결 작업 필요\n\n"
            "> 탐지 전용 기록이다 — 부모 파일·메뉴 자동 연결 금지(공유 파일 동시수정·파괴적 재구성 위험). 연결은 사람이 검토하는 별도 1회 작업.\n\n"
            "- 상태: 파일 생성 완료 + lazyMap(glob) 자동 포함 → 로드 가능하나 **진입 경로 없음**\n"
            "- 메뉴(taa005m) 행: 없음 / 탭 호스트 참조: 없음\n"
            f"- tabPath: `{tab}`\n"
            f"- TSX: `{tsx_path or '-'}`\n\n"
            "## 필요한 연결 (둘 중 채택 — 별도 1회 작업)\n"
            f"1. **탭 호스트 연결**: 부모 `{base}.tsx`(또는 별도 컨테이너)가 TabArea/탭으로 tabPath `{tab}` 를 로드하도록 구현.\n"
            f"   - 부모 `{base}.tsx`가 현재 단일 콘텐츠 페이지이면 탭 호스트로 개조 필요(파괴적 변경 — 회귀 주의).\n"
            f"2. **메뉴 등록**: taa005m에 `{tobe_id}` 행 등록(또는 부모 메뉴 하위 탭/parameter 행).\n\n"
            "## 기준\n"
            f"- ASIS 부모 `{base_asis}.aspx` 의 탭 구조(어떤 탭이 어떤 서브페이지를 호출하는지)를 분석해 동일 UX로 연결.\n"
            f"- 권장: 모든 서브페이지(`{base}_01`~)가 존재한 뒤 한 번에 연결하는 별도 작업으로 처리.\n")


def reachability_node(deps):
    def reachability(state: dict) -> dict:
        a = state["args"]
        tobe_id = a["tobe_id"]
        try:
            menu = int(deps.mssql.menu_count(tobe_id))
        except Exception:  # noqa: BLE001 — DB 실패는 미검사(-1)
            menu = -1
        refs = tsx_refs(deps.config.paths.tobe_root, tobe_id)
        main_form_a = a.get("subpage") == "MAIN" and a.get("form") == "A"  # Step 6 가 곧 taa005m 행을 만든다
        orphan = menu == 0 and refs == 0 and not main_form_a
        warnings: list[str] = []
        if main_form_a and menu < 1 and refs == 0:
            status = "등록 대기"
        elif menu >= 1 or refs > 0:
            status = f"✅ 연결 (메뉴 {max(menu, 0)}건 / 호스트참조 {refs}건)"
        elif orphan:
            status = f"❌ 미연결 — 상세 fix-logs/{tobe_id}_ORPHAN.md"
        else:  # menu == -1 && refs == 0
            status = "⚠️ 미검사 (메뉴 조회 실패 · 호스트참조 0)"
            warnings.append(f"도달성 게이트 미검사 — taa005m 조회 실패, 호스트참조 0 ({tobe_id})")
        detail = ""
        if orphan:
            path = deps.config.paths.fix_logs_root / f"{tobe_id}_ORPHAN.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_orphan_md(a, (state.get("p1") or {}).get("tsxPath") or ""), encoding="utf-8")
            detail = str(path)
            if not (state.get("flags") or {}).get("orphan_interrupt"):
                warnings.append(f"⚠ 도달성 미연결(orphan) — 메뉴 0 · 호스트참조 0, 자동 연결 금지 (상세 {path.name})")
        res = {"reach": {"menu": menu, "refs": refs, "orphan": orphan, "status": status, "detail_path": detail},
               "fix_rounds": {"orphan_recheck": 0}}
        if warnings:
            res["warnings"] = warnings
        return res
    return reachability


def reach_route(state: dict) -> str:
    orphan = (state.get("reach") or {}).get("orphan")
    on = (state.get("flags") or {}).get("orphan_interrupt")
    return "orphan_interrupt" if orphan and on and not state.get("orphan_ack") else "record"


def orphan_interrupt(state: dict) -> dict:
    """순수 interrupt 노드 — detail 파일(ORPHAN.md)은 reachability 가 이미 썼다."""
    tobe_id = state["args"]["tobe_id"]
    r = state.get("reach") or {}
    decision = interrupt({"point": "ORPHAN", "tobe_id": tobe_id,
                          "summary": f"도달성 미연결 — 메뉴(taa005m) {r.get('menu')}건 · 호스트참조 {r.get('refs')}건. "
                                     "탐지 전용(자동 연결 금지) — 연결 후 recheck 또는 경고로 진행",
                          "detail_path": r.get("detail_path") or f"fix-logs/{tobe_id}_ORPHAN.md", "actions": ACTIONS})
    action, _, note = str(decision).partition("|")
    action = action.strip()
    if action == "abort":
        return {"status": "blocked", "block_reason": "ORPHAN"}
    if action == "proceed":
        return {"orphan_ack": True, "orphan_note": note.strip(),
                "warnings": [f"⚠ 도달성 미연결(orphan) — 사람 판단으로 진행: {note.strip() or '(사유 미기재)'}"]}
    return {"fix_rounds": {"orphan_recheck": 1}}


def orphan_route(state: dict) -> str:
    if state.get("status") == "blocked":
        return "END"
    if (state.get("fix_rounds") or {}).get("orphan_recheck") and not state.get("orphan_ack"):
        return "reachability"
    return "record"


# ── record (Step 4 생성 완료 일시 + Step 4.5 tracker UPSERT) ──

def decision_notes(state: dict) -> list[str]:
    """사람 proceed 결정 → tracker.notes 문구(스펙 §6). 순서 고정 — 게이트 → 정답지 → 미존재 객체 → orphan."""
    out: list[str] = []
    if state.get("gate_overridden"):
        out.append("⚠️ 게이트 수동통과")
    if state.get("pl_conflict_override"):
        out.append("⚠️ 정답지 불일치 수동승인")
    if state.get("missing_ack") and state.get("missing_decision"):
        out.append(f"미존재 객체 결정: {state['missing_decision']}")
    if state.get("orphan_ack"):
        note = (state.get("orphan_note") or "").strip()
        out.append(f"orphan 수동승인: {note}" if note else "orphan 수동승인")
    return out


def record_node(deps):
    def record(state: dict) -> dict:
        a = state["args"]
        p1 = state.get("p1") or {}
        p = deps.config.paths
        end = state.get("phase3_end_time") or f"{deps.clock():%Y-%m-%d %H:%M}"
        s_pass, s_fail, s_total = scan_cols(state.get("scan"))
        row = TrackerRow(tobe_id=a["tobe_id"], asis_id=a.get("asis_id") or "",
                         menu_name=(p1.get("menuName") or "") if a.get("subpage") == "MAIN" else "",
                         completed_at=end, backend_skip=bool(p1.get("backendSkip")),
                         scan_pass=s_pass, scan_fail=s_fail, scan_total=s_total, exec_path="langgraph")
        warnings: list[str] = []
        try:
            upsert_tracker(p.db_path, row)
            for note in decision_notes(state):  # 스펙 §6 — 사람 proceed 결정은 tracker.notes 에 (resume 재실행 멱등)
                append_tracker_note_once(p.db_path, a["tobe_id"], note)
        except Exception as e:  # noqa: BLE001 — 잠금·경로 오류는 finalize 가 재시도
            warnings.append(f"tracker UPSERT·notes 실패 — {e} (finalize 재시도)")
        log = p.logs_root / f"{a['tobe_id']}_MIGRATE_LOG.md"
        if log.is_file():
            try:
                fill_placeholders(log, {"생성 완료 일시": end})
            except OSError as e:
                warnings.append(f"MIGRATE_LOG 생성 완료 일시 기록 실패 — {e}")
        else:
            warnings.append(f"MIGRATE_LOG 없음 — 생성 완료 일시 미기록 ({log.name})")
        # GC-063 — 보호 SP 수정본(`*_수정본`) 호출을 sp_revisions 에 메모 (수령팀 메시지 안내용, 멱등)
        #   백엔드 생략 페이지는 Repository 가 없으므로 건너뛴다. 메모는 설정된 db_path 에 쓴다(테스트·다른 워크스페이스 격리).
        if not p1.get("backendSkip"):
            rv = run_tool([str(p.workspace_root / "tools" / "sp_revision_note.py"), "--db", str(p.db_path),
                           "record", a["tobe_id"], "--tobe-root", str(p.tobe_root), "--logs-root", str(p.logs_root)],
                          cwd=p.workspace_root, summary_key=None, timeout_s=120)
            if not rv.ran or rv.returncode != 0:
                warnings.append(f"수정본 메모(sp_revision_note record) 실패 — {rv.error or rv.stderr or rv.stdout}".strip())
        res = {"fix_rounds": {"orphan_recheck": 0}}
        if warnings:
            res["warnings"] = warnings
        return res
    return record
