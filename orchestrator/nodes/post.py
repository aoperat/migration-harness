"""후속 — cs_recompile(보고만) → build(dotnet build) ⟲2 build_fix → finalize(tracker·baseline·views·dump·RESULT 보강·상태표)."""
from __future__ import annotations

import re
import subprocess
from datetime import datetime

from ..adapters.logs import fill_placeholders
from ..adapters.mutex import file_mutex
from ..adapters.statustable import write_status_table
from ..adapters.textparse import parse_cs_compile
from ..adapters.tools import run_tool
from ..adapters.tracker import TrackerRow, append_tracker_note_once, update_tracker, upsert_tracker
from ..prompts import render
from .common import llm, scan_cols
from .phase3 import decision_notes

BUILD_MAX = 2
_ERR = re.compile(r"error CS\d+: [^\[\r\n]*")
_LOG_TAIL = 8000


def parse_build(out: str) -> dict:
    errs = _ERR.findall(out)
    return {"ok": not errs, "errors": len(errs), "first": errs[0].strip() if errs else ""}


def cs_recompile_node(deps):
    """verifier 가 .cs 를 고쳤을 때만 C# 컴파일 재검사. 보고 전용 — 자동 수정하지 않는다."""
    def cs_recompile(state: dict) -> dict:
        changed = (state.get("verifier") or {}).get("filesChanged") or []
        if not any(str(f).lower().endswith(".cs") for f in changed):
            return {"cs_recompile": {"ran": False}}
        p = deps.config.paths
        tobe_id = state["args"]["tobe_id"]
        r = run_tool([str(p.workspace_root / "tools" / "cs-compile-check.sh"), str(p.tobe_root), tobe_id, "600"],
                     cwd=p.workspace_root, summary_key="CS_COMPILE_SUMMARY", timeout_s=900)
        cs = parse_cs_compile(r.stdout)
        if not r.ran or not cs.ran:
            return {"cs_recompile": {"ran": False, "reason": r.error or cs.reason},
                    "warnings": [f"verifier 수정 후 C# 재검사 미실행 ({r.error or cs.reason})"]}
        out: dict = {"cs_recompile": {"ran": True, "own_errors": cs.error_count, "errors": list(cs.errors)}}
        if cs.error_count > 0:
            out["warnings"] = [f"verifier 수정 후 C# 컴파일 오류 {cs.error_count}건 (보고만, 자동 수정 안 함)"]
        return out
    return cs_recompile


def build_node(deps):
    def build(state: dict) -> dict:
        if not (state.get("flags") or {}).get("step5_build", True):
            return {"build": {"ok": True, "status": "⏭ (플래그)"}}
        p = deps.config.paths
        try:
            # --no-restore 제거(GC-060): 원격에서 새 프로젝트·패키지 참조가 들어온 직후 NETSDK1004·CS0246 로 소스와 무관하게 깨졌다
            with file_mutex():   # 다른 실행의 컴파일 검사·빌드와 겹치지 않게 (GC-079)
                r = subprocess.run(["dotnet", "build", "LEGACYSOLUTION2026.sln"], cwd=str(p.tobe_root),
                                   capture_output=True, timeout=1200)
        except (OSError, subprocess.SubprocessError) as e:
            # errors=-1 — 실행 자체 실패(dotnet 없음·timeout). 코드 오류가 아니므로 build_fix 로 가지 않는다
            return {"build": {"ok": False, "status": f"❌ (실행 실패: {e})", "errors": -1, "log": str(e)}}
        out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        b = parse_build(out)
        ok = b["ok"] and r.returncode == 0
        if ok:
            status = "✅"
        elif b["errors"]:
            status = f"❌ ({b['first']})"
        else:
            status = f"❌ (빌드 실패 exit={r.returncode}, errors {b['errors']})"
        return {"build": {"ok": ok, "status": status, "errors": b["errors"], "log": out[-_LOG_TAIL:]}}
    return build


def build_route(state: dict) -> str:
    b = state.get("build") or {}
    if not b.get("ok", True) and b.get("errors") != -1 and (state.get("fix_rounds") or {}).get("build", 0) < BUILD_MAX:
        return "build_fix"
    return "finalize"


def build_fix_node(deps):
    def build_fix(state: dict) -> dict:
        prompt = render("build_fix", args=state["args"], tobe_root=str(deps.config.paths.tobe_root),
                        log=(state.get("build") or {}).get("log", ""))
        _, m = llm(deps.runner, "build_fix", prompt, model="opus", timeout_s=1500)
        n = (state.get("fix_rounds") or {}).get("build", 0) + 1
        return {"fix_rounds": {"build": n}, "metrics": m}
    return build_fix


def _minutes(start: str, end: str) -> str:
    try:
        f = "%Y-%m-%d %H:%M"
        return f"{int((datetime.strptime(end, f) - datetime.strptime(start, f)).total_seconds() // 60)}분"
    except (ValueError, TypeError):
        return "?"


def finalize_node(deps):
    def finalize(state: dict) -> dict:
        from ..graphs.main import status_log  # 순환 import 회피(graphs.main 이 이 모듈을 import 할 수 있음)
        p = deps.config.paths
        a = state["args"]
        tid = a["tobe_id"]
        end = f"{deps.clock():%Y-%m-%d %H:%M}"
        warns: list[str] = []

        def safe(label, fn):
            try:
                return fn()
            except Exception as e:  # noqa: BLE001 — 후속 단계 개별 실패는 경고로만 남기고 계속
                warns.append(f"finalize/{label} 실패: {type(e).__name__}: {e}")
                return None

        def do_tracker():
            upsert_tracker(p.db_path, TrackerRow(
                tid, a.get("asis_id", ""), (state.get("p1") or {}).get("menuName", "") if a.get("subpage", "MAIN") == "MAIN" else "",
                state.get("phase3_end_time") or end, bool((state.get("p1") or {}).get("backendSkip")),
                *scan_cols(state.get("scan")), exec_path="langgraph"))
            for note in decision_notes(state):  # record 실패분 재시도 — 멱등
                append_tracker_note_once(p.db_path, tid, note)
            b = (state.get("build") or {}).get("status")
            if b:
                update_tracker(p.db_path, tid, "build", b.split(" (")[0] if b.startswith("✅") else b)
            reg = (state.get("register") or {}).get("status")
            if reg and reg != "❓":  # GC-061 — '⏭ (…)'·'❌ (…)' 도 그대로 남긴다(미구현과 구분)
                update_tracker(p.db_path, tid, "register", reg)

        def do_log():
            fill_placeholders(p.logs_root / f"{tid}_MIGRATE_LOG.md", {
                "빌드 검증 완료 일시": end, "최종 완료 일시": end,
                "소요 시간": _minutes(state.get("start_time", ""), end)})

        def do_reg_log():
            reg = state.get("register") or {}
            f = p.logs_root / f"{tid}_MIGRATE_LOG.md"
            if not reg.get("ran") or not f.is_file():
                return
            c = reg.get("codes") or {}
            sec = ("\n## 프로그램 등록\n"
                   f"- ProgramId   : {tid}\n- 결과        : {reg.get('status')}\n- Url         : {reg.get('url')}\n"
                   f"- SystemCd/SubsystemCd/EobmuCd : {c.get('system_cd')}/{c.get('subsystem_cd')}/{c.get('eobmu_cd')}\n"
                   f"- 권한(RoleId): EE001U\n- 등록 일시   : {end}\n")
            f.write_text(f.read_text(encoding="utf-8") + sec, encoding="utf-8", newline="")

        def tool(script, *args, timeout=600, **kw):
            r = run_tool([str(p.workspace_root / "tools" / script), *args], cwd=p.workspace_root,
                         summary_key=None, timeout_s=timeout, **kw)
            if not r.ran or r.returncode != 0:
                raise RuntimeError(r.error or f"exit={r.returncode} {r.stderr[:200]}")

        safe("tracker", do_tracker)
        safe("MIGRATE_LOG", do_log)
        safe("REGISTER_LOG", do_reg_log)
        safe("baseline-capture", lambda: tool("baseline-capture.py", tid, "--with-subpages"))
        safe("db-render-views", lambda: tool("db-render-views.sh", "--in-place", bash=True))
        safe("db-dump", lambda: tool("db-dump.sh", bash=True))
        safe("STATUSTABLE", lambda: write_status_table(p.logs_root / f"{tid}_STATUSTABLE.md",
                                                        {**state, "end_time": end}))
        safe("STATUS", lambda: status_log(deps, tid).append(
            "✅", "전체 완료" + (f" (경고 {len(warns)}건)" if warns else "")))
        out: dict = {"end_time": end, "status": "ok"}
        if warns:
            out["warnings"] = warns
        return out
    return finalize
