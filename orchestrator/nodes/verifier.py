"""Step 4.7 — verify_init → 차원 병렬(Send) → tally → refute(Send, adversarial) → tally2 → triage → fix → recheck ⟲FIX_MAX
→ regression_fix → regression_recheck ⟲FIX_MAX → sp_guard2 → verify_md.

정본: `.claude/workflows/verifier-core.js`. resolve 노드는 두지 않는다 — core state(p1·sp_own)를 인계받는다.
작업 상태는 `verifier` dict 하나에 누적하고(`_ctx`·`triaged`·`fixRounds` 등), 최종 `verify_md` 가 verifier-core.js 반환과
같은 키의 dict 로 덮어쓴다. Send 대상 노드(verify_dim·refute)는 reducer 키(`verifier_dims`·`metrics`)에만 쓴다.
"""
from __future__ import annotations

import re
from pathlib import Path

from langgraph.types import Send

from ..prompts import render
from ..schemas import load_schema
from .common import FIX_MAX, llm, md_cell
from .lanes import page_files
from .sp import reused_names, sp_guard_node

# (key, template, agent, model) — agent None = general-purpose(claude -p 기본), model None = agent frontmatter/runner 기본
DIMS = (("adv", "verify_dim_adv", None, "opus"),
        ("comp", "verify_dim_comp", "component-standard-checker", None),
        ("layout", "verify_dim_layout", "layout-conformance-checker", None),
        ("spequiv", "verify_dim_spequiv", "sp-equivalence-verifier", None),
        ("sprules", "verify_dim_sprules", "sp-rules-checker", None))
DIM_ORDER = {k: i for i, (k, *_r) in enumerate(DIMS)}
# 본류 Step 4.7 은 코어 레이아웃 게이트(check_b layout)를 방금 돌렸으므로 layout 차원 중복 생략 (migrate-asis.md skipLayout:true)
SKIP_LAYOUT_MAIN = True
# FIX_MAX(common) — fix 라운드·회귀 정정 라운드 각각 (verifier-core.js FIX_RETRIES)
FIXABLE_CODES = frozenset({"artifact", "mechanical"})
SEVS = ("Critical", "High", "Low")
DIM_TIMEOUT_S = 1500
SIG_HITS_MAX = 30


# ───────────────────────── 순수 함수 ─────────────────────────

def active_dims(state: dict, skip_layout: bool) -> list[dict]:
    """adv 는 항상 활성(JS active:true) — flags.verifier_adversarial 은 refute 팬아웃만 켠다."""
    p1 = state.get("p1") or {}
    has_front = p1.get("tsxPath") != ""         # 키 부재 = 미확인 → 활성 (JS hasFront = tsxPath !== '')
    has_sp = bool(p1.get("spNames")) and not p1.get("backendSkip")
    out = []
    for key, tpl, agent, model in DIMS:
        if key in ("comp", "layout") and not has_front:
            continue
        if key == "layout" and skip_layout:
            continue
        if key in ("spequiv", "sprules") and not has_sp:
            continue
        out.append({"key": key, "template": tpl, "agent": agent, "model": model})
    return out


def _sev(f: dict) -> str:
    s = f.get("severity")
    return s if s in SEVS else "Low"


def tally(dims: list[dict]) -> dict:
    """차원 결과 → 확정 결함·심각도 집계. REFUTED(real=false)는 제외하고 dropped 로 센다. 死 차원은 deadDimensions."""
    counts = {s: 0 for s in SEVS}
    confirmed: list[dict] = []
    dropped = 0
    for d in dims:
        if d.get("dead"):
            continue
        for f in d.get("findings") or []:
            if f.get("verdict") == "REFUTED" or f.get("real") is False:
                dropped += 1
                continue
            counts[_sev(f)] += 1
            confirmed.append({**f, "dim": d["key"]})
    return {"counts": counts, "confirmedFindings": confirmed, "dropped": dropped,
            "deadDimensions": [d["key"] for d in dims if d.get("dead")]}


def live_counts(findings: list[dict], dead: list[str]) -> dict:
    """verifier-core.js tally(list) — outcome!='fixed' 만 센다. 판정은 C+H>0 또는 死 차원 존재 시 FAIL."""
    live = [f for f in findings if f.get("outcome") != "fixed"]
    c, h, l = (sum(1 for f in live if _sev(f) == s) for s in SEVS)
    return {"critical": c, "high": h, "low": l, "verdict": "FAIL" if c + h > 0 or dead else "PASS"}


def apply_triage(findings: list[dict], items: list[dict], reused: list[str], auto_fix_low: bool) -> list[dict]:
    """verifier-core.js Triage 후처리 — 수정 허용 = fixable && reasonCode∈{artifact,mechanical} && (Low 게이트) + GC-026 하드 가드."""
    by_idx = {it.get("index"): it for it in items or [] if isinstance(it, dict)}

    def is_reused(text: str) -> bool:
        return any(n and n in text for n in reused)

    out = []
    for i, f in enumerate(findings):
        it = by_idx.get(i)
        if not it:
            out.append({**f, "fixable": False, "reasonCode": "ambiguous", "reason": "Triage 미분류 — 보수적 제외",
                        "targetFiles": [], "fixHint": ""})
            continue
        targets = list(it.get("targetFiles") or [])
        allowed = it.get("fixable") is True and it.get("reasonCode") in FIXABLE_CODES and (_sev(f) != "Low" or auto_fix_low)
        code, reason = it.get("reasonCode") or "ambiguous", it.get("reason") or ""
        # GC-026 — 재사용 SP 를 가리키는데 코드/문서(.cs/.ts/.tsx/.md) 수정 대상이 없으면(= SP ALTER 가 유일 수단) protected 강제
        code_target = any(re.search(r"\.(cs|tsx?|md)$", str(p), re.I) for p in targets)
        if allowed and not code_target and is_reused(f"{f.get('title', '')} {f.get('tobeLoc', '')} {' '.join(map(str, targets))}"):
            allowed, reason = False, f"[GC-026 코어 강제] 재사용 SP 대상 — 자동수정 금지 (Triage 원판정: {code}/{reason})"
            code = "protected"
        out.append({**f, "fixable": allowed, "reasonCode": code, "reason": reason,
                    "targetFiles": targets, "fixHint": it.get("fixHint") or ""})
    return out


def final_regressions(rounds: list[dict]) -> list[str]:
    """회귀 정정 라운드가 있으면 그 결과가 최종(앞 라운드 회귀 중복 보고 금지) + sp-guard 위반은 항상 포함."""
    reg = next((r for r in reversed(rounds) if r.get("supersedesEarlierRegressions")), None)
    guard = [g for r in rounds if r.get("round") == "sp-guard" for g in r.get("regressions") or []]
    if reg:
        return [*reg.get("regressions", []), *guard]
    return [g for r in rounds for g in r.get("regressions") or []]


def _pending_regressions(rounds: list[dict]) -> list[str]:
    return final_regressions([r for r in rounds if r.get("round") != "sp-guard"])


def _uniq(xs) -> list:
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


def _strs(xs) -> list[str]:
    return [x if isinstance(x, str) else str(x) for x in xs or []]


# ───────────────────────── ctx ─────────────────────────

def _resolve_ctx(deps, state: dict) -> dict:
    """JS resolve 대체 — core state + 파일 탐색으로 프롬프트 공통 ctx 를 만든다(LLM 없음)."""
    a, p, p1 = state["args"], deps.config.paths, state.get("p1") or {}
    tid = a["tobe_id"]
    tsx = p1.get("tsxPath") or ""
    if not tsx or not Path(tsx).is_file():
        found = page_files(p.tobe_root, tid, "tsx")
        tsx = str(found[0]) if found else tsx
    ts = Path(tsx).with_suffix(".ts") if tsx else None
    back = {k: "" for k in ("Dto", "Repository", "Service", "Controller")}
    for f in page_files(p.tobe_root, tid, "cs"):
        for k in back:
            if not back[k] and f.name.startswith(f"{tid}{k}"):
                back[k] = str(f)
    spec = p.specs_root / f"{tid}_SPEC.md"
    return {"asis_file": p1.get("asisFile") or "", "tsx_path": tsx, "ts_path": str(ts) if ts and ts.is_file() else "",
            "tsx_dir": str(Path(tsx).parent) if tsx else "",
            "dto_path": back["Dto"], "repository_path": back["Repository"], "service_path": back["Service"],
            "controller_path": back["Controller"], "spec_path": str(spec), "spec_found": spec.is_file(),
            "scan_log": str(p.logs_root / f"{tid}_SCAN.log"), "migrate_log": str(p.logs_root / f"{tid}_MIGRATE_LOG.md"),
            "commands_root": str(p.commands_root), "db_path": str(p.db_path),
            "sp_names": [str(n) for n in p1.get("spNames") or []], "reused": reused_names(state)}


def _ctx(deps, state: dict) -> dict:
    v = state.get("verifier") or {}
    return {"args": state["args"], **(v.get("_ctx") or _resolve_ctx(deps, state))}


def code_check(state: dict) -> dict:
    """코어가 이미 돌린 scan·sig-compare 결과 요약(차원 프롬프트 참고 주입용)."""
    sig_raw, scan_raw = state.get("sig_all") or {}, state.get("scan") or {}
    sig = None
    if sig_raw:
        hits = [h for h in sig_raw.get("hits") or [] if isinstance(h, dict)]
        lines = [f"[{h.get('severity', '?')}] {h.get('kind', '')} {h.get('sp', '')} @ {h.get('where') or h.get('file') or '?'} — {h.get('detail', '')}"
                 for h in hits[:SIG_HITS_MAX]]
        sig = {"ran": bool(sig_raw.get("ran")), "stale": bool(sig_raw.get("stale")), "fail": sig_raw.get("fail", 0),
               "ch": sig_raw.get("ch", 0), "hits": lines, "more": max(0, len(hits) - SIG_HITS_MAX)}
    scan = None
    if scan_raw:
        scan = {"ran": bool(scan_raw.get("ran")), "pass": scan_raw.get("pass", "?"), "fail": scan_raw.get("fail", "?"),
                "critical_high": scan_raw.get("critical_high", "?"), "low": scan_raw.get("low", "?")}
    smells = [{"sp": name, **sm} for name, s in ((state.get("sp_sig") or {}).get("sps") or {}).items()
              for sm in (s.get("smells") or []) if isinstance(sm, dict)]
    return {"sig": sig, "scan": scan, "smells": smells,
            "spexec_path": (state.get("sp_exec") or {}).get("md", "")}  # GC-062 실행 비교 보고서


def _flags(state: dict) -> dict:
    return state.get("flags") or {}


# ───────────────────────── 노드 ─────────────────────────

def verify_route(state: dict) -> str:
    """entry → (flags.verify_after ? verify_init : verify_skip). False 면 LLM 호출 0."""
    return "verify_init" if _flags(state).get("verify_after") else "verify_skip"


def verify_skip(state: dict) -> dict:
    """VERIFY_AFTER_MIGRATE=false — 상태표·tracker 가 `⏭ 건너뜀` 을 쓰도록 표식만 남긴다 (migrate-asis.md Step 4.7 실행 조건)."""
    return {"verifier": {"status": "skipped", "verdict": "⏭ 건너뜀", "filesChanged": [], "regressions": []}}


def verify_init_node(deps, skip_layout: bool = SKIP_LAYOUT_MAIN):
    def verify_init(state: dict) -> dict:
        f = _flags(state)
        active = [d["key"] for d in active_dims(state, skip_layout)]
        return {"verifier": {"status": "running", "runId": f"{deps.clock():%Y%m%d%H%M%S%f}", "skipLayout": skip_layout,
                             "verifyTime": f"{deps.clock():%Y-%m-%d %H:%M}", "_ctx": _resolve_ctx(deps, state),
                             "activeDimensions": active, "skippedDimensions": [k for k, *_r in DIMS if k not in active],
                             "adversarialUsed": bool(f.get("verifier_adversarial")),
                             "autoFixUsed": bool(f.get("verify_autofix")),
                             "autoFixLow": f.get("verify_autofix_low", True) is not False}}
    return verify_init


def fan_out_dims(state: dict):
    """verify_init 이 고정한 skipLayout(add_verifier 인자)으로 차원을 고른다 — 집계(skippedDimensions)와 항상 일치."""
    dims = active_dims(state, skip_layout=(state.get("verifier") or {}).get("skipLayout", SKIP_LAYOUT_MAIN))
    if not dims:
        return "tally"
    return [Send("verify_dim", {**state, "_dim": d}) for d in dims]


def verify_dim_node(deps):
    def verify_dim(state: dict) -> dict:
        d = state["_dim"]
        v = state.get("verifier") or {}
        prompt = render(d["template"], **_ctx(deps, state), code_check=code_check(state))
        out, m = llm(deps.runner, "verify_dim", prompt, agent=d["agent"], model=d["model"], schema=load_schema("FINDINGS"),
                     timeout_s=DIM_TIMEOUT_S)
        entry = {"run": v.get("runId"), "key": d["key"], "dead": out is None,
                 "verdict": (out or {}).get("verdict") or "ERROR",
                 "summary": (out or {}).get("summary") or ("" if out else "에이전트 응답 없음(死)"),
                 "findings": [f for f in (out or {}).get("findings") or [] if isinstance(f, dict)]}
        return {"verifier_dims": [entry], "metrics": m}
    return verify_dim


def _collect(state: dict) -> tuple[list[dict], dict]:
    """verifier_dims(add reducer) → (차원 결과[DIMS 순, 같은 키는 마지막], refute 기록{(dim, idx): rec}). 이번 runId 것만."""
    run = (state.get("verifier") or {}).get("runId")
    dims: dict[str, dict] = {}
    refutes: dict[tuple, dict] = {}
    for e in state.get("verifier_dims") or []:
        if run is not None and e.get("run") != run:
            continue
        if e.get("refute"):
            refutes[(e["key"], e["index"])] = e
        else:
            dims[e["key"]] = e
    return sorted(dims.values(), key=lambda d: DIM_ORDER.get(d["key"], 99)), refutes


def _apply_refutes(dims: list[dict], refutes: dict) -> list[dict]:
    """refute 기록을 finding 에 병합(verdict·real·refuteReason). 재검증 안 한 결함(Low·비적대 모드)은 real=True (JS 동치)."""
    out = []
    for d in dims:
        fs = []
        for i, f in enumerate(d.get("findings") or []):
            rec = refutes.get((d["key"], i))
            if rec is not None:
                real = rec.get("real") is not False
                fs.append({**f, "real": real, "verdict": "CONFIRMED" if real else "REFUTED", "refuteReason": rec.get("reason", "")})
            else:
                fs.append({**f, "real": True})
        out.append({**d, "findings": fs})
    return out


def tally_node(deps):
    def _tally(state: dict) -> dict:
        v = state.get("verifier") or {}
        dims, refutes = _collect(state)
        dims = _apply_refutes(dims, refutes)
        t = tally(dims)
        return {"verifier": {**v, "dimensions": [{"dim": d["key"], "verdict": "ERROR" if d.get("dead") else d.get("verdict", ""),
                                                   "summary": d.get("summary", ""), "findings": d.get("findings", [])} for d in dims],
                             "confirmedFindings": t["confirmedFindings"], "deadDimensions": t["deadDimensions"],
                             "droppedFalsePositives": t["dropped"]}}
    return _tally


def post_tally_route(state: dict) -> str:
    v = state.get("verifier") or {}
    return "triage" if _flags(state).get("verify_autofix") and v.get("confirmedFindings") else "sp_guard2"


def tally_route(state: dict):
    """adversarial 이면 Critical/High 결함마다 refute Send, 아니면 triage/sp_guard2."""
    v = state.get("verifier") or {}
    if v.get("adversarialUsed"):
        sends = [Send("refute", {**state, "_ref": {"dim": d["dim"], "index": i, "finding": f}})
                 for d in v.get("dimensions") or [] if d.get("verdict") != "ERROR"
                 for i, f in enumerate(d.get("findings") or []) if _sev(f) != "Low"]
        if sends:
            return sends
    return post_tally_route(state)


def refute_node(deps):
    def refute(state: dict) -> dict:
        r = state["_ref"]
        c = _ctx(deps, state)
        prompt = render("verify_refute", args=c["args"], asis_file=c["asis_file"], db_path=c["db_path"], dim_key=r["dim"], f=r["finding"])
        out, m = llm(deps.runner, "refute", prompt, schema=load_schema("VERDICT"))
        rec = {"run": (state.get("verifier") or {}).get("runId"), "refute": True, "key": r["dim"], "index": r["index"],
               "real": True if out is None else out.get("real") is not False,
               "reason": "재검증 死 — 보수적 유지" if out is None else out.get("reason", "")}
        return {"verifier_dims": [rec], "metrics": m}
    return refute


def triage_node(deps):
    def triage(state: dict) -> dict:
        v = state["verifier"]
        findings = v.get("confirmedFindings") or []
        prompt = render("verify_triage", **_ctx(deps, state), findings=findings, auto_fix_low=v.get("autoFixLow", True))
        tr, m = llm(deps.runner, "triage", prompt, model="opus", schema=load_schema("TRIAGE"))
        base = {"fix_rounds": {"v": 0, "vreg": 0}, "metrics": m}
        if tr is None:
            return {**base, "verifier": {**v, "triaged": [], "fixRounds": []},
                    "warnings": ["⚠ Step 4.7 Triage 에이전트 응답 없음 — 자동수정 건너뜀(검증 결과는 그대로 보고)"]}
        triaged = apply_triage(findings, tr.get("items") or [], reused_names(state), v.get("autoFixLow", True))
        return {**base, "verifier": {**v, "triaged": triaged, "fixRounds": []}}
    return triage


def _to_fix(v: dict) -> list[dict]:
    return [f for f in v.get("triaged") or [] if f.get("fixable") and f.get("outcome") != "fixed"]


def triage_route(state: dict) -> str:
    return "fix" if _to_fix(state["verifier"]) else "sp_guard2"


def fix_node(deps):
    def fix(state: dict) -> dict:
        v = state["verifier"]
        to_fix = _to_fix(v)
        fr, m = llm(deps.runner, "fix", render("verify_fix", **_ctx(deps, state), to_fix=to_fix), model="opus",
                    schema=load_schema("FIXRES"))
        out = {"fix_rounds": {"v": (state.get("fix_rounds") or {}).get("v", 0) + 1}, "metrics": m,
               "verifier": {**v, "lastFix": fr, "fixAborted": fr is None}}
        if fr is None:
            out["warnings"] = ["⚠ Step 4.7 수정 에이전트 응답 없음 — 이번 라운드 중단(결함은 미해소로 보고)"]
        return out
    return fix


def _regression_route(state: dict) -> str:
    v = state["verifier"]
    pending = _pending_regressions(v.get("fixRounds") or [])
    return "regression_fix" if pending and (state.get("fix_rounds") or {}).get("vreg", 0) < FIX_MAX else "sp_guard2"


def fix_route(state: dict) -> str:
    return _regression_route(state) if state["verifier"].get("fixAborted") else "recheck"


def recheck_node(deps):
    def recheck(state: dict) -> dict:
        v = state["verifier"]
        fr = v.get("lastFix") or {}
        to_fix = _to_fix(v)
        prompt = render("verify_recheck", **_ctx(deps, state), to_fix=to_fix, fix_summary=fr.get("summary", ""),
                        files_changed=fr.get("filesChanged") or [])
        rc, m = llm(deps.runner, "recheck", prompt, model="opus", schema=load_schema("RECHECK"))
        # 재검증이 "해소"라고 확인한 title 만 fixed 로 인정 (수정 에이전트의 자기보고 신뢰 금지)
        resolved = list(rc.get("resolvedTitles") or []) if rc else []
        mark = lambda fs: [{**f, "outcome": "fixed"} if f.get("title") in resolved else f for f in fs or []]  # noqa: E731
        rnd = {"round": (state.get("fix_rounds") or {}).get("v", 1),
               "claimedFixed": fr.get("fixedTitles") or [], "claimedFailed": fr.get("failedTitles") or [],
               "filesChanged": fr.get("filesChanged") or [], "resolved": resolved,
               "unresolved": (rc.get("unresolvedTitles") or []) if rc else [f["title"] for f in to_fix],
               "regressions": _strs(rc.get("regressions")) if rc else [], "fixSummary": fr.get("summary", ""),
               "recheckSummary": rc.get("summary", "") if rc else "재검증 死"}
        out = {"metrics": m, "verifier": {**v, "triaged": mark(v.get("triaged")), "confirmedFindings": mark(v.get("confirmedFindings")),
                                          "fixRounds": [*(v.get("fixRounds") or []), rnd]}}
        if rc is None:
            out["warnings"] = ["⚠ Step 4.7 재검증 에이전트 死 — 수정건을 미해소로 보수 처리"]
        return out
    return recheck


def recheck_route(state: dict) -> str:
    v = state["verifier"]
    if _to_fix(v) and not v.get("fixAborted") and (state.get("fix_rounds") or {}).get("v", 0) < FIX_MAX:
        return "fix"
    return _regression_route(state)


def regression_fix_node(deps):
    def regression_fix(state: dict) -> dict:
        v = state["verifier"]
        rounds = v.get("fixRounds") or []
        pending = _pending_regressions(rounds)
        files = _uniq(p for r in rounds for p in r.get("filesChanged") or [])
        prompt = render("verify_regfix", **_ctx(deps, state), files_changed=files, regressions=pending)
        rgf, m = llm(deps.runner, "regression_fix", prompt, model="opus", schema=load_schema("FIXRES"))
        out = {"fix_rounds": {"vreg": (state.get("fix_rounds") or {}).get("vreg", 0) + 1}, "metrics": m,
               "verifier": {**v, "lastRegFix": rgf, "regPending": pending}}
        if rgf is None:
            out["warnings"] = [f"⚠ Step 4.7 회귀 정정 에이전트 응답 없음 — 회귀 {len(pending)}건 그대로 보고"]
        return out
    return regression_fix


def regression_fix_route(state: dict) -> str:
    return "regression_recheck" if state["verifier"].get("lastRegFix") is not None else "sp_guard2"


def regression_recheck_node(deps):
    def regression_recheck(state: dict) -> dict:
        v = state["verifier"]
        rgf, pending = v.get("lastRegFix") or {}, v.get("regPending") or []
        prompt = render("verify_regcheck", **_ctx(deps, state), regressions=pending, fix_summary=rgf.get("summary", ""),
                        files_changed=rgf.get("filesChanged") or [])
        rgc, m = llm(deps.runner, "regression_recheck", prompt, model="opus", schema=load_schema("RECHECK"))
        if rgc:
            resolved = rgc.get("resolvedTitles") or []
            still = [g for i, g in enumerate(pending) if not any(f"회귀[{i + 1}]" in s for s in resolved)]
        else:
            still = list(pending)
        newly = _strs(rgc.get("regressions")) if rgc else []
        rnd = {"round": "regression", "claimedFixed": rgf.get("fixedTitles") or [], "claimedFailed": rgf.get("failedTitles") or [],
               "filesChanged": rgf.get("filesChanged") or [], "resolved": (rgc.get("resolvedTitles") or []) if rgc else [],
               "unresolved": still, "regressions": [*still, *newly],      # 최종 잔존 회귀 = 못 고친 것 + 새로 생긴 것
               "fixSummary": rgf.get("summary", ""), "recheckSummary": rgc.get("summary", "") if rgc else "회귀 재검증 死",
               "supersedesEarlierRegressions": True}
        return {"metrics": m, "verifier": {**v, "fixRounds": [*(v.get("fixRounds") or []), rnd]}}
    return regression_recheck


def regression_recheck_route(state: dict) -> str:
    return _regression_route(state)


def sp_guard2_node(deps):
    """GC-026 사후 실측 — 자동수정 라운드가 있었을 때만(JS 동치). 첫 sp_guard 가 이미 보고한 변경(같은 after)은 제외해
    Step 4.7 이 만든 변경만 귀속한다. 위반은 fixRounds 에 'sp-guard' 라운드로 남겨 regressions 에 포함된다."""
    guard = sp_guard_node(deps, key="_guard")

    def sp_guard2(state: dict) -> dict:
        v = state["verifier"]
        reused = reused_names(state)
        rounds = v.get("fixRounds") or []
        if not (v.get("autoFixUsed") and rounds and reused):
            return {"verifier": {**v, "spProtect": {"reused": reused, "altered": [], "checked": False}}}
        g = guard(state)
        res = g["_guard"]
        prior = {(a.get("name"), a.get("after")) for a in (state.get("sp_protect") or {}).get("altered") or []}
        altered = [a for a in res["altered"] if (a["name"], a["after"]) not in prior]
        warns = [w for w in g.get("warnings") or [] if "sp_guard 실패" in w]
        if altered:
            msg = [f"[GC-026 위반] 재사용 SP {a['name']} 이 자동수정 중 변경됨 (modify_date {a['before']} → {a['after']}) — 원복 필요"
                   for a in altered]
            rounds = [*rounds, {"round": "sp-guard", "claimedFixed": [], "claimedFailed": [], "filesChanged": [], "resolved": [],
                                "unresolved": [], "regressions": msg, "fixSummary": "재사용 SP 보호 게이트",
                                "recheckSummary": " / ".join(msg), "supersedesEarlierRegressions": False}]
            warns.append(f"⚠ Step 4.7 재사용 SP 보호 위반 — {', '.join(a['name'] for a in altered)} (회귀로 보고, GC-026)")
        out = {"verifier": {**v, "fixRounds": rounds, "spProtect": {"reused": reused, "altered": altered, "checked": res["checked"]}}}
        if warns:
            out["warnings"] = warns
        return out
    return sp_guard2


# ───────────────────────── verify_md ─────────────────────────

def _cell(x) -> str:
    return md_cell(x, nl="<br>", cr="")


def build_result(state: dict) -> dict:
    """verifier-core.js 반환과 같은 키의 최종 dict."""
    v = state.get("verifier") or {}
    c = v.get("_ctx") or {}
    p1 = state.get("p1") or {}
    confirmed = v.get("confirmedFindings") or []
    final = v.get("triaged") or confirmed
    dead = v.get("deadDimensions") or []
    t = live_counts(confirmed, dead)
    fixed = [f for f in final if f.get("outcome") == "fixed"]
    residual = [f for f in final if f.get("outcome") != "fixed"]
    rounds = v.get("fixRounds") or []
    return {
        "status": "ok", "verdict": t["verdict"], "verifyTime": v.get("verifyTime", ""), "asisId": state["args"].get("asis_id", ""),
        "resolved": {"specFound": c.get("spec_found", False), "asisFile": c.get("asis_file", ""), "hasFront": p1.get("tsxPath") != "",
                     "hasSP": bool(p1.get("spNames")) and not p1.get("backendSkip"), "spNames": c.get("sp_names", []),
                     "tsxPath": c.get("tsx_path", ""), "repositoryPath": c.get("repository_path", ""),
                     "backendSkip": bool(p1.get("backendSkip")), "source": "core-state"},
        "counts": {"critical": t["critical"], "high": t["high"], "low": t["low"], "droppedFalsePositives": v.get("droppedFalsePositives", 0)},
        "skippedDimensions": v.get("skippedDimensions") or [], "deadDimensions": dead,
        "adversarialUsed": bool(v.get("adversarialUsed")), "dimensions": v.get("dimensions") or [],
        "confirmedFindings": final,
        "autoFixUsed": bool(v.get("autoFixUsed")), "autoFixCounts": {"fixed": len(fixed), "residual": len(residual)},
        "fixedFindings": [{"severity": f.get("severity"), "title": f.get("title"), "fixHint": f.get("fixHint") or ""} for f in fixed],
        "residualFindings": [{"severity": f.get("severity"), "title": f.get("title"), "reasonCode": f.get("reasonCode") or "",
                              "reason": f.get("reason") or ""} for f in residual],
        "fixRounds": rounds, "filesChanged": _uniq(p for r in rounds for p in r.get("filesChanged") or []),
        "regressions": final_regressions(rounds),
        "spProtect": v.get("spProtect") or {"reused": reused_names(state), "altered": [], "checked": False},
        "pipelineInputs": [{"title": f.get("title"), "detail": f.get("detail"), "evidence": f.get("evidence")}
                           for f in final if f.get("reasonCode") == "pipeline" or f.get("category") == "후속입력"],
    }


def render_verify_md(res: dict, tobe_id: str) -> str:
    c = res["counts"]
    total = c["critical"] + c["high"] + c["low"]
    L = [f"# {tobe_id} 적대적 검증 리포트 — 본류 자동검증(Step 4.7, langgraph)", ""]
    for a in (res.get("spProtect") or {}).get("altered") or []:
        L.append(f"> ⛔ 재사용 SP 보호 위반(GC-026) — {a['name']}: modify_date {a['before']}→{a['after']}, 원복 필요")
    if res.get("regressions"):
        L.append(f"> ⚠️ 자동수정 회귀 의심 {len(res['regressions'])}건 — 반드시 확인")
        L += [f">   - {g}" for g in res["regressions"]]
    if L[-1] != "":
        L.append("")
    dropped = f", 허위양성 {c['droppedFalsePositives']}건 제거" if res.get("adversarialUsed") else ""
    L += [f"- 검증 일시: {res.get('verifyTime', '')}", f"- ASIS: {res.get('asisId', '')}",
          f"- 판정: {res['verdict']}" + ("  (자동수정 후 기준)" if res.get("autoFixUsed") else ""),
          f"- 결함: 총 {total}건 (Critical {c['critical']} / High {c['high']} / Low {c['low']}){dropped}",
          f"- 건너뛴 차원: {', '.join(res.get('skippedDimensions') or []) or '없음'}"]
    if res.get("deadDimensions"):
        L.append(f"- ⚠️ 검증 死 차원: {', '.join(res['deadDimensions'])} — 재실행 권장")
    L += ["", "---", ""]
    if res.get("autoFixUsed"):
        L.append(f"## 자동수정 완료 ({res['autoFixCounts']['fixed']}건)")
        L += [f"- [{f['severity']}] {f['title']} — {f['fixHint']}" for f in res.get("fixedFindings") or []] or ["- 없음"]
        L += [f"- 변경 파일: {', '.join(res.get('filesChanged') or []) or '없음'}", ""]
        L.append(f"## 미수정 잔존 ({res['autoFixCounts']['residual']}건)")
        L += [f"- [{f['severity']}] {f['title']} — ({f['reasonCode']}) {f['reason']}" for f in res.get("residualFindings") or []] or ["- 없음"]
        L.append("")
    if res.get("pipelineInputs"):
        L.append(f"## 후속 Step 입력 ({len(res['pipelineInputs'])}건 — Step 5·6·7 수행 전 반드시 반영)")
        L += [f"- {p['title']} — {p['detail']}" for p in res["pipelineInputs"]]
        L.append("")
    L.append("## 차원별 결과")
    for d in res.get("dimensions") or []:
        L += ["", f"### {d['dim']} — {d['verdict']}", "", d.get("summary") or "(요약 없음)"]
        fs = d.get("findings") or []
        live = [f for f in fs if f.get("real") is not False]
        if live:
            L += ["", "| # | 분류 | 심각도 | 위치(ASIS) | 위치(TOBE) | 결함 내용 | 근거 |", "|---|---|---|---|---|---|---|"]
            L += [f"| {i} | {_cell(f.get('category'))} | {_cell(f.get('severity'))} | {_cell(f.get('asisLoc'))} | "
                  f"{_cell(f.get('tobeLoc'))} | {_cell(f.get('title'))}: {_cell(f.get('detail'))} | {_cell(f.get('evidence'))} |"
                  for i, f in enumerate(live, 1)]
        refuted = [f for f in fs if f.get("real") is False]
        if res.get("adversarialUsed") and refuted:
            L += ["", "#### 허위양성(제거)", ""]
            L += [f"- [{f.get('severity')}] {f.get('title')} — {f.get('refuteReason', '')}" for f in refuted]
    return "\n".join(L).rstrip() + "\n"


SECTION = "## 본류 적대적 검증 결과 (Step 4.7)"


def migrate_log_section(res: dict, tobe_id: str) -> str:
    c = res["counts"]
    fix = (f"✅ {res['autoFixCounts']['fixed']}건 해소 / {res['autoFixCounts']['residual']}건 잔존"
           if res.get("autoFixUsed") else "⏭ 비활성")
    dropped = f", 허위양성 {c['droppedFalsePositives']}건 제거" if res.get("adversarialUsed") else ""
    dead = f" · ⚠️ 死차원 {', '.join(res['deadDimensions'])}" if res.get("deadDimensions") else ""
    return "\n".join([SECTION,
                      f"- 판정: {res['verdict']}  (자동수정 후 기준)",
                      f"- 자동수정: {fix}",
                      f"- 잔존 결함: Critical {c['critical']} / High {c['high']} / Low {c['low']}{dropped}",
                      f"- 변경 파일: {', '.join(res.get('filesChanged') or []) or '없음'}",
                      f"- 건너뛴 차원: {', '.join(res.get('skippedDimensions') or []) or '없음'}{dead}",
                      f"- 상세: fix-logs/{tobe_id}_VERIFY.md", ""])


def upsert_section(text: str, section: str) -> str:
    """같은 제목 절이 있으면 다음 `## ` 전까지 교체(재개 시 중복 방지), 없으면 끝에 추가."""
    pat = re.compile(rf"^{re.escape(SECTION)}[^\n]*\n.*?(?=^## |\Z)", re.M | re.S)
    if pat.search(text):
        return pat.sub(lambda _m: section + "\n", text, count=1)
    sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    return text + sep + section


def verify_md_node(deps):
    def verify_md(state: dict) -> dict:
        tid = state["args"]["tobe_id"]
        p = deps.config.paths
        res = build_result(state)
        warns: list[str] = []
        md_path = p.fix_logs_root / f"{tid}_VERIFY.md"
        try:
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(render_verify_md(res, tid), encoding="utf-8", newline="")
            res["verifyMd"] = str(md_path)
        except OSError as e:
            warns.append(f"VERIFY.md 작성 실패 — {e}")
        log = p.logs_root / f"{tid}_MIGRATE_LOG.md"
        try:
            text = log.read_text(encoding="utf-8") if log.is_file() else ""
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "w", encoding="utf-8", newline="") as f:
                f.write(upsert_section(text, migrate_log_section(res, tid)))
        except OSError as e:
            warns.append(f"MIGRATE_LOG Step 4.7 절 추가 실패 — {e}")
        if res["regressions"]:
            warns.append(f"⚠ Step 4.7 자동수정 회귀 의심 {len(res['regressions'])}건 — {md_path.name} 확인 필요")
        if res["deadDimensions"]:
            warns.append(f"⚠ Step 4.7 검증 死 차원 {', '.join(res['deadDimensions'])} — 재실행 권장")
        out = {"verifier": res}
        if warns:
            out["warnings"] = warns
        return out
    return verify_md
