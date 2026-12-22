"""JSON·Markdown 보고서."""
from __future__ import annotations

import json
from pathlib import Path


def write_json(path: Path, res: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")


def render_md(res: dict) -> str:
    L = [f"# {res.get('tobe_id')} SP 실행 동치 비교", "",
         "같은 DB 에서 ASIS·TOBE SP 를 같은 입력으로 실행(BEGIN TRAN … ROLLBACK)해 결과셋·변경 효과를 비교한 결과. "
         "`DIFF_REUSE` 는 재사용 SP 의 차이 — 이 페이지에서 고치지 않는다(PL 확인).", "",
         "| ASIS | TOBE | 역할 | 구분 | 판정 |", "|---|---|---|---|---|"]
    for p in res.get("pairs", []):
        L.append(f"| {p['asis']} | {p['tobe']} | {p.get('role') or '-'} | {'재사용' if p.get('reuse') else '신규'} | {p['verdict']} |")
    for p in res.get("pairs", []):
        L += ["", f"## {p['tobe']} ← {p['asis']} ({p['verdict']})"]
        if p.get("skip_reason"):
            L.append(f"- 미검사: {p['skip_reason']}")
        pm = p.get("param_map") or {}
        if pm:
            L.append(f"- 공통 파라미터: {', '.join(pm.get('shared') or []) or '-'}")
            if pm.get("asis_only"):
                L.append(f"- ASIS 전용(기본값): {pm['asis_only']}")
            if pm.get("tobe_only"):
                L.append(f"- TOBE 전용(기본값): {pm['tobe_only']}")
        if p.get("excluded_cols"):
            L.append(f"- 사후 상태 비교 제외 컬럼: {p['excluded_cols']}")
        for c in p.get("cases", []):
            rows = c.get("rows")
            line = f"- `{c['name']}` → **{c['verdict']}**"
            if rows:
                line += f" (행 {rows[0]}↔{rows[1]})"
            if c.get("error"):
                line += f" — {c['error']}"
            L.append(line)
            for n in c.get("notes") or []:
                L.append(f"    - {n}")
            for d in (c.get("diff") or [])[:20]:
                L.append(f"    - {d['kind']} row={d['row']} col={d['col']}: ASIS `{d['asis']}` ↔ TOBE `{d['tobe']}` [{d['severity']}]")
            if c.get("asis_only") or c.get("tobe_only"):
                L.append(f"    - 한쪽 전용 컬럼: ASIS {c.get('asis_only')} / TOBE {c.get('tobe_only')}")
    return "\n".join(L) + "\n"
