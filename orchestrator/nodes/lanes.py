"""Phase 2 레인 — 2a(백엔드) ∥ 2b(프론트): 생성(LLM) → 검사(코드 + layout LLM) → 수정(LLM) ⟲FIX_MAX.

레인은 서로의 파일을 건드리지 않는다. sig-compare.py 는 백엔드·프론트를 한 번에 대조하므로 결과를 `sig_all`
(merge_dict)에 캐시하고 레인별로 hits 를 확장자로 나눠 쓴다. 수정 노드는 `sig_all.stale=True` 로 캐시를 무효화한다
(merge_dict 라 dict 를 비울 수 없다 — 다음 검사 노드가 stale 을 보고 재실행).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..adapters.textparse import cs_compile_status, parse_cs_compile, strip_ansi
from ..adapters.tools import run_tool
from ..prompts import render
from ..schemas import load_schema
from .common import FIX_MAX, llm

_SKIP_DIRS = {"bin", "obj", "node_modules", ".git"}
_FRONT_EXT = (".ts", ".tsx")


# ───────────────────────── 공용 ─────────────────────────

def page_files(tobe_root, tobe_id: str, kind: str) -> list[Path]:
    """페이지 소유 파일. cs = {ID}Repository*|Service*|Controller*|Dto*.cs (정확 접두 — {ID}_01… 서브페이지 제외),
    tsx = {ID}.tsx. bin/obj/node_modules/.git 하위는 보지 않는다."""
    if kind == "cs":
        pat = re.compile(rf"^{re.escape(tobe_id)}(Repository|Service|Controller|Dto)[^\\/]*\.cs$")
    elif kind == "tsx":
        pat = re.compile(rf"^{re.escape(tobe_id)}\.tsx$")
    else:
        raise ValueError(f"kind: {kind}")
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(str(tobe_root)):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        out.extend(Path(dirpath) / f for f in filenames if pat.match(f))
    return sorted(out)


def split_sig_hits(hits: list[dict]) -> tuple[list[dict], list[dict]]:
    """(백엔드, 프론트). .ts/.tsx → 프론트, 그 외(.cs 등) → 백엔드 (JS 코어의 front=/\\.ts:/ 분기와 동일 취지)."""
    back, front = [], []
    for h in hits or []:
        (front if str(h.get("file") or "").lower().endswith(_FRONT_EXT) else back).append(h)
    return back, front


def _fail_blocks(text: str) -> list[str]:
    """checker 출력에서 FAIL 줄과 그 아래 들여쓴 상세 줄만 (ANSI 제거). PASS/SKIP·요약줄은 버린다."""
    out, on = [], False
    for ln in strip_ansi(text).splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("FAIL"):
            on = True
            out.append(s)
        elif s.startswith(("PASS", "SKIP")) or re.match(r"^[A-Z_]+_RESULT:", s):
            on = False
        elif on and ln[:1].isspace():
            out.append(s)
    return out


def _norm_sig(raw) -> dict:
    """StrictUndefined 템플릿이 읽는 키를 항상 채운다. ran=False 면 sps 를 비워 시그니처 블록을 생략(JS spSigNote 와 동일)."""
    raw = raw or {}
    if not raw.get("ran") or not raw.get("path"):
        return {"ran": False, "path": str(raw.get("path") or ""), "sps": {}}
    sps = {}
    for name, s in (raw.get("sps") or {}).items():
        s = s or {}
        sps[name] = {"exists": s.get("exists", True), "uncertain": bool(s.get("uncertain")),
                     "rowstates": list(s.get("rowstates") or []), "multiResult": bool(s.get("multiResult")),
                     "selectCount": s.get("selectCount", 0),
                     "params": [{"name": p.get("name", "?"), "type": p.get("type") or "?", "has_default": bool(p.get("has_default"))}
                                for p in s.get("params") or []],
                     "columns": [{"name": c.get("name", "?"), "type": c.get("type")} for c in s.get("columns") or []]}
    return {"ran": True, "path": str(raw["path"]), "sps": sps}


def _ctx(deps, state: dict) -> dict:
    a = state["args"]
    p = deps.config.paths
    gate = state.get("gate")
    p1 = {"tsxPath": "", **(state.get("p1") or {})}
    return {"args": a, "spec_path": str(p.specs_root / f"{a['tobe_id']}_SPEC.md"), "commands_root": str(p.commands_root),
            "tobe_root": str(p.tobe_root), "gate": {"findings": [], **gate} if gate else None,
            "missing": {"missing": [], **(state.get("missing_pre") or {})},
            "missing_decision": state.get("missing_decision") or "", "sp_sig": _norm_sig(state.get("sp_sig")),
            "p1": p1, "tsx_path": p1.get("tsxPath") or ""}


def _sig_all(deps, state: dict) -> dict:
    """sig-compare 1회 실행 결과(백엔드+프론트). 캐시(ran 키 있음 & stale 아님)가 있으면 재사용."""
    cached = state.get("sig_all") or {}
    if "ran" in cached and not cached.get("stale"):
        return cached
    base = {"ran": False, "stale": False, "pass": True, "fail": 0, "ch": 0, "low": 0, "hits": [], "note": ""}
    sig = state.get("sp_sig") or {}
    if not sig.get("ran") or not sig.get("path"):
        return {**base, "note": "sp_sig 미실측 — 시그니처 대조 생략 (scan SIG-MISMATCH 가 사후 확인)"}
    p = deps.config.paths
    r = run_tool([str(p.workspace_root / "tools" / "sig-compare.py"), state["args"]["tobe_id"], str(p.tobe_root), str(sig["path"]),
                  "--json"], cwd=p.workspace_root, summary_key="SIG_RESULT", timeout_s=180, json_stdout=True)
    if not r.ran or r.json is None:
        return {**base, "note": r.error or "sig-compare JSON 출력 없음(SPSIG 읽기 실패 SKIP 등)"}
    return {**base, **r.json, "ran": True, "stale": False}


def _lane_sig(all_: dict, side: str) -> dict:
    back, front = split_sig_hits(all_.get("hits") or [])
    hits = back if side == "a" else front
    return {"ran": bool(all_.get("ran")), "ch": sum(1 for h in hits if h.get("severity") == "High"), "hits": hits,
            "note": all_.get("note", "")}


# ───────────────────────── 생성 ─────────────────────────

def phase2a_node(deps):
    def phase2a(state: dict) -> dict:
        _, m = llm(deps.runner, "phase2a", render("phase2a", **_ctx(deps, state)), model="opus", fatal="PHASE2_FAILED")
        return {"phase2": {"a": True}, "fix_rounds": {"a": 0}, "metrics": m}
    return phase2a


def phase2b_node(deps):
    def phase2b(state: dict) -> dict:
        _, m = llm(deps.runner, "phase2b", render("phase2b", **_ctx(deps, state)), model="opus", fatal="PHASE2_FAILED")
        return {"phase2": {"b": True}, "fix_rounds": {"b": 0}, "metrics": m}
    return phase2b


# ───────────────────────── 레인 A — 백엔드 ─────────────────────────

def check_a_node(deps):
    def check_a(state: dict) -> dict:
        p = deps.config.paths
        tobe_id = state["args"]["tobe_id"]
        warn: list[str] = []
        cs = run_tool([str(p.workspace_root / "tools" / "cs-compile-check.sh"), str(p.tobe_root), tobe_id, "300"],
                      cwd=p.workspace_root, summary_key=None, timeout_s=420, bash=True)
        csr = parse_cs_compile(cs.stdout) if cs.ran else None
        own = csr.error_count if csr and csr.ran else 0
        status = cs_compile_status(csr) if csr else f"⚠️ 미검사 ({cs.error or '실행 실패'})"
        if not (csr and csr.ran):
            warn.append(f"Phase2 백엔드 C# 컴파일 검사 — {status}")

        files = page_files(p.tobe_root, tobe_id, "cs")
        catch = {"ran": False, "fail": 0, "ch": 0, "hits": []}
        if files:
            r = run_tool([str(p.workspace_root / "tools" / "cs-catch-checker.py"), *map(str, files)],
                         cwd=p.workspace_root, summary_key="CATCH_RESULT", timeout_s=120)
            if r.ran and r.summary is not None:
                catch = {"ran": True, "fail": int(r.summary.get("FAIL", 0)), "ch": int(r.summary.get("CH", 0)),
                         "hits": _fail_blocks(r.stdout)}
            else:
                warn.append(f"Phase2 백엔드 try/catch 검사 실패 — {r.error or 'CATCH_RESULT 없음'}")

        all_ = _sig_all(deps, state)
        sig = _lane_sig(all_, "a")
        fail = own + catch["fail"] + sig["ch"]
        return {"check_a": {"pass": fail == 0, "fail": fail,
                            "cs_compile": {"ran": bool(csr and csr.ran), "own_errors": own, "errors": list(csr.errors) if csr else [],
                                           "reason": csr.reason if csr else "not-run", "status": status,
                                           "log": strip_ansi(cs.stdout)[-4000:]},
                            "catch": catch, "sig": sig},
                "sig_all": all_, "warnings": warn}
    return check_a


def check_a_route(state: dict) -> str:
    return ("phase2a_fix" if not state["check_a"]["pass"] and (state.get("fix_rounds") or {}).get("a", 0) < FIX_MAX
            else "join_lanes")


def phase2a_fix_node(deps):
    def phase2a_fix(state: dict) -> dict:
        c = state["check_a"]
        cc = c.get("cs_compile") or {}
        cs_errors = ("\n".join(cc.get("errors") or []) or cc.get("log", "")) if cc.get("own_errors") else ""
        prompt = render("lane_fix", **{**_ctx(deps, state), "side": "백엔드(C# — DTO·Repository·Service·Controller)",
                                        "cs_errors": cs_errors, "tsc_errors": "",
                                        "catch_hits": (c.get("catch") or {}).get("hits") or [],
                                        "sig_hits": (c.get("sig") or {}).get("hits") or [], "tsx_hits": [], "layout": None})
        out, m = llm(deps.runner, "phase2a_fix", prompt, model="opus", timeout_s=1500)
        w = [] if out is not None else ["Phase2 백엔드 수정 에이전트 실패 — 재검사 결과를 그대로 인계"]
        return {"fix_rounds": {"a": (state.get("fix_rounds") or {}).get("a", 0) + 1}, "sig_all": {"stale": True},
                "metrics": m, "warnings": w}
    return phase2a_fix


# ───────────────────────── 레인 B — 프론트 ─────────────────────────

def app_rel_for(tsx: Path, client_root: Path) -> str | None:
    """tsx 가 속한 앱 디렉터리(client_root 기준 posix, 예 apps/ECFF/ACNT) — tsx 위로 올라가며 tsconfig.json 이 있는 첫 디렉터리.
    client_root 밖이거나 앱을 못 찾으면 None. client_root 자신(루트 tsconfig 없음)은 앱이 아니다."""
    try:
        root = Path(client_root).resolve()
        cur = Path(tsx).resolve().parent
        cur.relative_to(root)
    except (OSError, ValueError):
        return None
    while cur != root and root in cur.parents:
        if (cur / "tsconfig.json").is_file():
            return cur.relative_to(root).as_posix()
        cur = cur.parent
    return None


def _tsc(deps, tobe_id: str, tsx: str) -> tuple[dict, list[str]]:
    """tools/tsc-check.sh — Step 5 빌드 플래그와 무관한 앱 타입검사. own = {ID}.tsx|.ts 오류(이번 페이지), masked = 그 밖."""
    p = deps.config.paths
    base = {"ran": False, "errors": 0, "own": 0, "masked": 0, "own_errors": [], "log": "", "reason": ""}
    client = getattr(p, "frontend_client_root", None)
    if not client:
        return {**base, "reason": "no-client-root"}, ["Phase2 프론트 타입검사 미실행(FRONTEND_CLIENT_ROOT 미설정)"]
    if not tsx:
        return {**base, "reason": "no-tsx"}, [f"Phase2 프론트 타입검사 미실행({tobe_id}.tsx 미발견)"]
    app = app_rel_for(Path(tsx), Path(client))
    if not app:
        return {**base, "reason": "no-app"}, [f"Phase2 프론트 타입검사 미실행(앱 tsconfig 미발견: {tsx})"]
    r = run_tool([str(p.workspace_root / "tools" / "tsc-check.sh"), str(client), app, tobe_id, "180"],
                 cwd=p.workspace_root, summary_key="TSC_RESULT", timeout_s=420, bash=True)
    sm = r.summary or {}
    log = strip_ansi(r.stdout)[-4000:]
    if not r.ran or not sm.get("ran"):
        reason = r.error or str(sm.get("reason") or "TSC_RESULT 없음")
        return {**base, "reason": reason, "log": log, "app": app}, [f"Phase2 프론트 타입검사 실패 — {reason}"]
    own_lines = [ln[len("OWN_ERROR "):] for ln in strip_ansi(r.stdout).splitlines() if ln.startswith("OWN_ERROR ")]
    return {"ran": True, "errors": int(sm.get("errors", 0)), "own": int(sm.get("own", 0)),
            "masked": int(sm.get("masked", 0)), "own_errors": own_lines, "log": log, "reason": "ok", "app": app,
            "elapsed": str(sm.get("elapsed", ""))}, []


def check_b_node(deps):
    def check_b(state: dict) -> dict:
        p = deps.config.paths
        tobe_id = state["args"]["tobe_id"]
        warn: list[str] = []
        files = page_files(p.tobe_root, tobe_id, "tsx")
        tsx = {"ran": False, "fail": 0, "hits": []}
        if files:
            r = run_tool([str(p.workspace_root / "tools" / "tsx-style-checker.py"), *map(str, files)],
                         cwd=p.workspace_root, summary_key="TSX_RESULT", timeout_s=120)
            if r.ran and r.summary is not None:
                tsx = {"ran": True, "fail": int(r.summary.get("FAIL", 0)), "hits": _fail_blocks(r.stdout)}
            else:
                warn.append(f"Phase2 프론트 TSX 표기 검사 실패 — {r.error or 'TSX_RESULT 없음'}")
        else:
            warn.append(f"Phase2 프론트 — {tobe_id}.tsx 를 찾지 못함 (TSX 표기 검사 생략)")

        ctx = _ctx(deps, state)
        if not ctx["tsx_path"] and files:
            ctx["tsx_path"] = str(files[0])
        lay, m = None, []
        if ctx["tsx_path"]:
            lay, m = llm(deps.runner, "layout_check", render("layout_check", **ctx), agent="layout-conformance-checker",
                         schema=load_schema("LAYOUT"), timeout_s=1500)
            if lay is None:
                warn.append("Phase2 레이아웃 적합성 검증 실패 — PASS 로 간주하고 진행")
        lay_ok = bool(lay.get("pass", True)) if lay else True

        tsc, tw = _tsc(deps, tobe_id, str(files[0]) if files else ctx["tsx_path"])
        warn += tw

        all_ = _sig_all(deps, state)
        sig = _lane_sig(all_, "b")
        fail = tsx["fail"] + (0 if lay_ok else 1) + sig["ch"] + tsc["own"]
        return {"check_b": {"pass": fail == 0, "fail": fail, "tsx_style": tsx, "layout": lay, "tsx_path": ctx["tsx_path"],
                            "sig": sig, "tsc": tsc},
                "sig_all": all_, "metrics": m, "warnings": warn}
    return check_b


def check_b_route(state: dict) -> str:
    return ("phase2b_fix" if not state["check_b"]["pass"] and (state.get("fix_rounds") or {}).get("b", 0) < FIX_MAX
            else "join_lanes")


def phase2b_fix_node(deps):
    def phase2b_fix(state: dict) -> dict:
        c = state["check_b"]
        lay = c.get("layout")
        ctx = _ctx(deps, state)
        ctx["tsx_path"] = ctx["tsx_path"] or c.get("tsx_path") or ""
        tsc = c.get("tsc") or {}
        tsc_errors = "\n".join(tsc.get("own_errors") or []) if tsc.get("own") else ""
        prompt = render("lane_fix", **{**ctx, "side": "프론트(TS interface·TSX)", "cs_errors": "", "tsc_errors": tsc_errors,
                                        "catch_hits": [],
                                        "sig_hits": (c.get("sig") or {}).get("hits") or [],
                                        "tsx_hits": (c.get("tsx_style") or {}).get("hits") or [],
                                        "layout": lay if lay and not lay.get("pass", True) else None})
        out, m = llm(deps.runner, "phase2b_fix", prompt, model="opus", timeout_s=1500)
        w = [] if out is not None else ["Phase2 프론트 수정 에이전트 실패 — 재검사 결과를 그대로 인계"]
        return {"fix_rounds": {"b": (state.get("fix_rounds") or {}).get("b", 0) + 1}, "sig_all": {"stale": True},
                "metrics": m, "warnings": w}
    return phase2b_fix


# ───────────────────────── 합류 ─────────────────────────

def join_lanes(state: dict) -> dict:
    """두 레인 합류 지점(순수) — 잔존 결함을 warnings 로 승격."""
    w = []
    for k, label in (("check_a", "백엔드"), ("check_b", "프론트")):
        c = state.get(k) or {}
        if c and not c.get("pass", True):
            w.append(f"Phase2 {label} 검증 잔존 {c.get('fail')}건 (수정 {FIX_MAX}회 후) — Phase3·4.7 에서 재확인")
    return {"warnings": w}
