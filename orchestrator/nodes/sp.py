"""SP 구간 — sp_ownership(코드, GC-026) → phase2c(LLM) → sp_check(코드, sp-checker) → phase2c_fix(LLM) → sp_signature(코드) · sp_guard(코드)."""
from __future__ import annotations

import json
import re

from ..adapters.textparse import strip_ansi
from ..adapters.tools import run_tool
from ..prompts import render
from .common import COMMON_SP as COMMON, FIX_MAX, bare_sp, llm


def _spec_path(deps, tobe_id: str) -> str:
    return str(deps.config.paths.specs_root / f"{tobe_id}_SPEC.md")


# ── sp_ownership (GC-026 사전 스냅샷) ──

def sp_ownership_node(deps):
    def sp_ownership(state: dict) -> dict:
        p1 = state["p1"]
        names: list[str] = []
        for n in p1.get("spNames", []):
            b = bare_sp(n) if n else ""
            if b and b not in names:
                names.append(b)
        if p1.get("backendSkip") or not names:
            return {"sp_own": {"dbOk": True, "existing": []}}
        try:
            stamps = deps.mssql.sp_snapshot(names)
        except Exception as e:  # noqa: BLE001
            return {"sp_own": {"dbOk": False, "existing": []}, "warnings": [f"재사용 SP 소유권 실측 실패 — {e}"]}
        return {"sp_own": {"dbOk": True, "existing": [
            {"name": s.name, "createDate": s.create_date, "modifyDate": s.modify_date} for s in stamps]}}
    return sp_ownership


def reused_names(state: dict) -> list[str]:
    return [e["name"] for e in (state.get("sp_own") or {}).get("existing", [])]


def new_sp_names(state: dict) -> list[str]:
    reused = {bare_sp(n).lower() for n in reused_names(state)}
    out: list[str] = []
    for n in state["p1"].get("spNames", []):
        b = bare_sp(n) if n else ""
        if b and not COMMON.match(b) and b.lower() not in reused and b not in out:
            out.append(b)
    return out


def phase2c_route(state: dict) -> str:
    return "sp_signature" if state["p1"].get("backendSkip") or not new_sp_names(state) else "phase2c"


# ── phase2c (LLM) ──

def phase2c_node(deps):
    def phase2c(state: dict) -> dict:
        a = state["args"]
        # 템플릿은 StrictUndefined — 부분 상태(키 누락)여도 렌더되도록 쓰는 키만 정규화해 넘긴다
        prompt = render("phase2c", args=a, spec_path=_spec_path(deps, a["tobe_id"]),
                        commands_root=str(deps.config.paths.commands_root),
                        gate={"findings": (state.get("gate") or {}).get("findings") or []},
                        protected=reused_names(state),
                        missing={"missing": (state.get("missing_pre") or {}).get("missing") or []},
                        missing_decision=state.get("missing_decision") or "",
                        equiv={"same": (state.get("equiv") or {}).get("same") or []},
                        pl_sp={"names": (state.get("pl_sp") or {}).get("names") or []},
                        facts=state.get("facts") or {})
        _, m = llm(deps.runner, "phase2c", prompt, model="opus", fatal="PHASE2_FAILED")
        return {"phase2": {"c": True}, "metrics": m, "fix_rounds": {"c": 0}}
    return phase2c


# ── sp_check (tools/sp-checker.py) ──

_HIT = re.compile(r"^\s*FAIL\s+\[(Critical|High|Low|SP)\]\s+(.*)$")
_DETAIL = re.compile(r"^ {7,}(\S.*)$")


def parse_sp_hits(stdout: str) -> list[str]:
    """FAIL 줄(ANSI 제거)과 바로 아래 7칸 이상 들여쓴 상세 줄을 한 hit 로 묶는다."""
    hits: list[str] = []
    cur: str | None = None
    for line in strip_ansi(stdout).splitlines():
        m = _HIT.match(line)
        if m:
            if cur is not None:
                hits.append(cur)
            cur = f"[{m.group(1)}] {m.group(2).rstrip()}"
            continue
        d = _DETAIL.match(line) if cur is not None else None
        if d:
            cur += f" | {d.group(1).rstrip()}"
        elif cur is not None:
            hits.append(cur)
            cur = None
    if cur is not None:
        hits.append(cur)
    return hits


def _sp_check_empty() -> dict:
    return {"ran": False, "pass": 0, "fail": 0, "ch": 0, "hits": []}


def sp_check_node(deps):
    """신규 SP(2c 생성분)만 `--names` 로 검사 — Repository 는 2a 이후 생성되므로 Repository 추출 모드는 첫 이관에서 늘 SKIP."""
    def sp_check(state: dict) -> dict:
        p = deps.config.paths
        names = new_sp_names(state)
        if not names:  # phase2c_route 가 이미 거르지만 방어 — 검사 대상 없음(경고 아님)
            return {"sp_check": _sp_check_empty()}
        r = run_tool([str(p.workspace_root / "tools" / "sp-checker.py"), state["args"]["tobe_id"], str(p.tobe_root),
                      "--names", *names], cwd=p.workspace_root, summary_key="SP_RESULT", timeout_s=600)
        if not r.ran or r.summary is None:
            return {"sp_check": _sp_check_empty(),
                    "warnings": [f"sp-checker 미실행/요약 없음 — {r.error or r.stderr[:200]}"]}
        s = r.summary
        if s.get("SKIP", 0) and not s.get("PASS", 0) and not s.get("FAIL", 0):
            return {"sp_check": _sp_check_empty(),
                    "warnings": [f"sp-checker 미검사 (SKIP={s.get('SKIP')} — DB 미연결·SP 미배포 등) — 신규 SP {len(names)}개"]}
        return {"sp_check": {"ran": True, "pass": r.summary.get("PASS", 0), "fail": r.summary.get("FAIL", 0),
                             "ch": r.summary.get("CH", 0), "hits": parse_sp_hits(r.stdout)}}
    return sp_check


def sp_check_route(state: dict) -> str:
    rounds = (state.get("fix_rounds") or {}).get("c", 0)
    return "phase2c_fix" if (state.get("sp_check") or {}).get("ch", 0) > 0 and rounds < FIX_MAX else "sp_signature"


# ── phase2c_fix (LLM, ⟲ FIX_MAX) ──

def phase2c_fix_node(deps):
    def phase2c_fix(state: dict) -> dict:
        a = state["args"]
        prompt = render("phase2c_fix", args=a, spec_path=_spec_path(deps, a["tobe_id"]), protected=reused_names(state),
                        hits=state["sp_check"]["hits"])
        _, m = llm(deps.runner, "phase2c_fix", prompt, model="opus", timeout_s=1500)
        return {"fix_rounds": {"c": (state.get("fix_rounds") or {}).get("c", 0) + 1}, "metrics": m}
    return phase2c_fix


# ── sp_signature (tools/sp-signature.py, GC-055) ──

def _sig_empty() -> dict:
    return {"ran": False, "path": "", "sps": {}, "uncertain_count": 0, "missing": []}


def sp_signature_node(deps):
    def sp_signature(state: dict) -> dict:
        p = deps.config.paths
        names: list[str] = []
        for n in state["p1"].get("spNames", []):  # 차세대_공통_ 도 포함 — 2a 가 공통 SP 도 호출한다
            b = bare_sp(n) if n else ""
            if b and b not in names:
                names.append(b)
        if state["p1"].get("backendSkip") or not names:
            return {"sp_sig": _sig_empty()}
        out_file = p.logs_root / f"{state['args']['tobe_id']}_SPSIG.json"
        r = run_tool([str(p.workspace_root / "tools" / "sp-signature.py"), "--names", *names, "--out", str(out_file)],
                     cwd=p.workspace_root, summary_key="SPSIG_RESULT", timeout_s=300)
        if not r.ran or r.returncode != 0 or (r.summary or {}).get("SKIP") or not out_file.is_file():
            why = r.error or ("DB 미연결(SKIP=1)" if (r.summary or {}).get("SKIP") else r.stderr[:200] or "출력 파일 없음")
            return {"sp_sig": _sig_empty(), "warnings": [f"SP 시그니처 실측 실패 — {why} (sig 대조 미검사)"]}
        try:
            data = json.loads(out_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            return {"sp_sig": _sig_empty(), "warnings": [f"SP 시그니처 실측 실패 — 출력 JSON 파싱 오류 {e} (sig 대조 미검사)"]}
        sps = {s["name"]: s for s in data.get("sps") or [] if isinstance(s, dict) and s.get("name")}
        return {"sp_sig": {"ran": True, "path": str(out_file), "sps": sps,
                           "uncertain_count": sum(1 for s in sps.values() if s.get("uncertain")),
                           "missing": [n for n, s in sps.items() if not s.get("exists", True)]}}
    return sp_signature


# ── sp_guard (GC-026 사후 실측) ──

def sp_guard_node(deps, key: str = "sp_protect"):
    def sp_guard(state: dict) -> dict:
        snap = (state.get("sp_own") or {}).get("existing", [])
        if not snap:
            return {key: {"checked": False, "reused": [], "altered": []}}
        try:
            now = {s.name: s.modify_date for s in deps.mssql.sp_snapshot([e["name"] for e in snap])}
        except Exception as e:  # noqa: BLE001
            return {key: {"checked": False, "reused": [e["name"] for e in snap], "altered": []},
                    "warnings": [f"sp_guard 실패 — {e}"]}
        altered = [{"name": e["name"], "before": e["modifyDate"], "after": now.get(e["name"], "(DROP됨)")}
                   for e in snap if now.get(e["name"]) != e["modifyDate"]]
        w = [f"⚠ 재사용 SP 보호 위반 의심 {len(altered)}건 — {', '.join(x['name'] for x in altered)} (GC-026)"] if altered else []
        return {key: {"checked": True, "reused": [e["name"] for e in snap], "altered": altered}, "warnings": w}
    return sp_guard
