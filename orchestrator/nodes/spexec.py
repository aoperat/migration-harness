"""SP 실행 동치 비교 노드 (GC-062) — tools/sp-exec-compare.py 를 run_tool 로 실행하고 요약만 읽는다.

위치: core(Phase 3·scan·record) 뒤, verifier 앞 — Phase 3 가 SP 를 추가 생성할 수 있어서(WAB001_01 `_조회_05`).
같은 DB 의 ASIS·TOBE SP 를 같은 입력으로 BEGIN TRAN…ROLLBACK 안에서 실행해 결과셋·변경 효과를 비교한다.
DIFF 는 경고로만(실행을 막지 않음). 재사용 SP 의 DIFF 는 'PL 확인 필요' 로 구분(GC-026 — 이 페이지에서 고치지 않는다).
"""
from __future__ import annotations

import json

from ..adapters.tools import run_tool
from .common import bare_sp


def assemble_pairs(state: dict) -> list[dict]:
    """p1.spPairs(Phase 1 출력) + sp_own.existing(재사용 판정) → 도구 입력. asis 가 비면(인라인 SQL) 제외."""
    reused = {bare_sp(e["name"]).lower() for e in (state.get("sp_own") or {}).get("existing", []) if e.get("name")}
    out = []
    for p in (state.get("p1") or {}).get("spPairs") or []:
        asis, tobe = bare_sp(p.get("asis") or ""), bare_sp(p.get("tobe") or "")
        if not asis or not tobe:
            continue
        out.append({"asis": asis, "tobe": tobe, "role": p.get("role") or "", "reuse": tobe.lower() in reused})
    return out


def _status(s: dict) -> str:
    diff = int(s.get("diff", 0)) + int(s.get("diff_reuse", 0))
    skip = int(s.get("skip", 0)) + int(s.get("error", 0))
    return f"쌍 {s.get('pairs', 0)} · PASS {s.get('pass', 0)} · DIFF {diff}(재사용 {s.get('diff_reuse', 0)}) · 미검사 {skip}"


def sp_exec_compare_node(deps):
    def sp_exec_compare(state: dict) -> dict:
        p = deps.config.paths
        tid = state["args"]["tobe_id"]
        if not (state.get("flags") or {}).get("sp_exec_compare", True):
            return {"sp_exec": {"ran": False, "status": "⏭ (플래그)"}}
        if (state.get("p1") or {}).get("backendSkip"):
            return {"sp_exec": {"ran": False, "status": "⏭ (출력전용)"}}
        pairs = assemble_pairs(state)
        if not pairs:
            return {"sp_exec": {"ran": False, "status": "⏭ (쌍 없음)"}}
        pf = p.logs_root / f"{tid}_SPEXEC_PAIRS.json"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps({"pairs": pairs}, ensure_ascii=False), encoding="utf-8")
        out_json = p.logs_root / f"{tid}_SPEXEC.json"
        r = run_tool([str(p.workspace_root / "tools" / "sp-exec-compare.py"), tid, "--pairs-file", str(pf), "--out", str(out_json)],
                     cwd=p.workspace_root, summary_key="SPEXEC_RESULT", timeout_s=1800)
        if not r.ran or r.returncode != 0 or not r.summary:
            why = r.error or (r.stderr or r.stdout or "")[-200:].strip() or f"exit {r.returncode}"
            return {"sp_exec": {"ran": False, "status": f"⚠️ 미검사 ({why[:80]})"}, "warnings": [f"SP 실행 비교 실패 — {why}"]}
        warns: list[str] = []
        try:
            res = json.loads(out_json.read_text(encoding="utf-8"))
            for pr in res.get("pairs", []):
                if pr.get("verdict") == "DIFF_REUSE":
                    warns.append(f"재사용 SP 차이 — PL 확인 필요: {pr['tobe']} ← {pr['asis']}")
                elif pr.get("verdict") == "DIFF":
                    warns.append(f"SP 실행 결과 차이(신규): {pr['tobe']} ← {pr['asis']}")
        except (OSError, json.JSONDecodeError):
            pass
        info = {"ran": True, "status": _status(r.summary), "summary": r.summary, "json": str(out_json),
                "md": str(out_json.with_suffix(".md"))}
        return {"sp_exec": info, "warnings": warns} if warns else {"sp_exec": info}
    return sp_exec_compare
