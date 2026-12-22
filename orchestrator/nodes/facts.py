"""facts(②) · pl_compare(GC-054) · equiv(GC-053) — 전부 코드 노드. 판정 규칙은 migrate-asis-core.js 와 동일."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ..adapters.tools import run_tool
from .common import COMMON_SP as COMMON, bare_sp

ROLE_RE = re.compile(r"_(조회|저장|삭제|엑셀|출력)(?:_\d+)?$")


def fam(n: str) -> str:
    return ROLE_RE.sub("", bare_sp(n))


def role(n: str) -> str:
    m = ROLE_RE.search(bare_sp(n))
    return m.group(1) if m else ""


def tobe_behind(tobe_root: Path) -> int | None:
    """TOBE 로컬이 원격보다 뒤처진 커밋 수. 실패·비-git·타임아웃이면 None."""
    try:
        f = subprocess.run(["git", "-C", str(tobe_root), "fetch", "-q"], capture_output=True, timeout=60)
        if f.returncode != 0:
            return None
        r = subprocess.run(["git", "-C", str(tobe_root), "rev-list", "--count", "HEAD..@{u}"],
                           capture_output=True, text=True, timeout=60)
        return int(r.stdout.strip()) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def facts_node(deps):
    def facts(state):
        a = state["args"]
        root = deps.config.paths.workspace_root
        r = run_tool([str(root / "tools" / "facts-pack.py"), a["tobe_id"], a["asis_id"], "--json"],
                     cwd=root, summary_key="FACTS_RESULT", timeout_s=180, json_stdout=True)
        warnings: list[str] = []
        if not r.ran or r.returncode != 0 or not r.json:
            why = r.error or (r.stderr or "")[:200] or f"exit {r.returncode}"
            warnings.append(f"facts 미확보 — {why} (Phase1 자체 조회에 의존)")
            return {"facts": {}, "pl_sp": {"given": False, "names": [], "listed": 0}, "warnings": warnings}

        f = dict(r.json)
        pl = f.get("program_list") or {}
        src = pl.get("src")
        names = [bare_sp(n) for n in (pl.get("tobe_sp") or [])]
        given = src == "exact"
        warnings.extend(f.get("warnings") or [])  # 신선도 경고는 facts-pack 이 이미 생성
        if src == "none":
            warnings.append("프로그램 목록 행 없음 — 정답지 비교 생략")
        elif src == "no-index":
            warnings.append("프로그램 목록 인덱스 없음 — 정답지 비교 생략")
        meta = f"엑셀 {pl.get('excel_modified') or '-'} · 동기화 {pl.get('synced_at') or '-'}"

        behind = tobe_behind(deps.config.paths.tobe_root)
        f["tobe_behind"] = behind
        if behind is None:
            warnings.append("TOBE 원격 확인 불가(VPN/네트워크)")
        elif behind > 0:
            warnings.append(f"TOBE 가 원격보다 {behind} 커밋 뒤처짐 — tools/tobe-sync.py 권장")

        f["summary"] = (f"정답지 {len(names)}건 · 가족 SP {len(f.get('family_sps') or [])} · "
                        f"등가 {len(f.get('equiv') or [])} · taa005m {len(f.get('taa005m') or [])}")
        pl_sp = {"given": given, "names": names if given else [], "listed": len(names) if given else 0,
                 "meta": meta, "notInList": [], "unused": []}
        return {"facts": f, "pl_sp": pl_sp, "warnings": warnings}
    return facts


def pl_compare_node(state):
    """p1.spNames(차세대_공통_ 제외) ↔ 프로그램 목록 정답지 비교. 정답지 없으면 변경 없음."""
    pl = state.get("pl_sp") or {}
    p1 = state.get("p1") or {}
    if not pl.get("given") or p1.get("backendSkip"):
        return {}
    used = [bare_sp(n) for n in (p1.get("spNames") or []) if not COMMON.match(bare_sp(n))]
    listed = list(pl.get("names") or [])
    lset = {n.lower() for n in listed}
    uset = {n.lower() for n in used}
    not_in = [n for n in used if n.lower() not in lset]
    # JS 코어(GC-054)와 동일: 정답지 중 공통 SP 가 아니고 SPEC 확정 SP 에 정확히 없는 것 전부
    unused = [n for n in listed if not COMMON.match(n) and n.lower() not in uset]
    return {"pl_sp": {**pl, "notInList": not_in, "unused": unused}}


def equiv_node(state):
    """GC-053 — 기배포 가족 SP 중 ASIS 이전 SP 가 이번 ASIS SP 와 같고 기능어도 같은 것 = same, 기능어만 같음 = cross."""
    p1 = state.get("p1") or {}
    f = state.get("facts") or {}
    if p1.get("backendSkip") or not f:
        return {}
    asis = {bare_sp(n).lower() for n in (p1.get("asisSpNames") or [])}
    planned = [bare_sp(n) for n in (p1.get("spNames") or [])]
    planned_lc = {n.lower() for n in planned}

    cands: dict[str, dict] = {}  # tobe_sp(lower) -> {asis, tobe, date}
    for fs in f.get("family_sps") or []:
        if fs.get("asis_prev") and bare_sp(fs["asis_prev"]).lower() in asis:
            cands.setdefault(bare_sp(fs["name"]).lower(), {"asis": fs["asis_prev"], "tobe": fs["name"], "date": fs.get("create_date")})
    for eq in f.get("equiv") or []:
        if bare_sp(eq.get("asis_sp", "")).lower() in asis:
            cands.setdefault(bare_sp(eq["tobe_sp"]).lower(), {"asis": eq["asis_sp"], "tobe": eq["tobe_sp"], "date": eq.get("create_date")})

    same, cross = [], []
    for key, c in cands.items():
        r = role(c["tobe"])
        if not r or key in planned_lc:  # 기능어 없음 · 이미 계획된 SP 는 제외
            continue
        mates = [p for p in planned if role(p) == r]
        hit = next((p for p in mates if fam(p).lower() == fam(c["tobe"]).lower()), None)
        if hit:
            same.append({"asisSp": bare_sp(c["asis"]), "tobeSp": bare_sp(c["tobe"]), "createDate": c["date"], "plannedSp": hit})
        elif mates:
            cross.append({"asisSp": bare_sp(c["asis"]), "tobeSp": bare_sp(c["tobe"]), "createDate": c["date"]})
    return {"equiv": {"same": same, "cross": cross, "crossCount": len(cross), "dbOk": bool(f.get("db_ok"))}}
