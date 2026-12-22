#!/usr/bin/env python
"""ASIS↔TOBE SP 실행 동치 비교 (GC-062).

같은 DB(appdb1) 에 공존하는 ASIS SP(산학_·일반_·부속_ …)와 TOBE SP(차세대_) 를 같은 입력으로 실행해
결과셋·변경 효과(영향 테이블 건수+체크섬)를 비교한다. 모든 실행은 BEGIN TRAN … ROLLBACK — 커밋은 이 코드 어디에도 없다.

사용:
  python tools/sp-exec-compare.py {TOBE_ID}                       # specs/{ID}_SPEC.md 의 'SP 목록' 표에서 쌍을 읽음
  python tools/sp-exec-compare.py {TOBE_ID} --pairs-file F.json   # {"pairs":[{asis,tobe,role,reuse}]} (orchestrator 노드)
  옵션: --out migrate-logs/{ID}_SPEXEC.json  --max-cases 30  --spec PATH  --only 차세대_…(부분일치)
출력: {out}.json / {out}.md, 마지막 줄 SPEXEC_RESULT: pairs=N pass=N diff=N diff_reuse=N skip=N error=N
판정: PASS / DIFF(신규 SP — 수정 대상) / DIFF_REUSE(재사용 SP — PL 확인, GC-026) / SKIP / ERROR
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sp_exec_compare import cases as CS, compare as CM, db as DB, pairs as PR, params as PM, report as RP  # noqa: E402

_spec = importlib.util.spec_from_file_location("sp_signature", HERE / "sp-signature.py")
_sig = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sig)  # DB_CONFIG 재사용
import pymssql  # noqa: E402

ROWSTATES = ["C", "U", "D"]


def _is_date_param(name: str) -> bool:
    n = name.lower()
    return n.endswith("_dt") or n.endswith("_ymd") or n.endswith("_date") or n.endswith("_il")


def analyze_pair(con, pair: PR.Pair, max_cases: int) -> dict:
    out: dict = pair.to_dict() | {"cases": [], "verdict": "SKIP"}
    cur = con.cursor()
    a, t = DB.sp_meta(cur, pair.asis), DB.sp_meta(cur, pair.tobe)
    if not a:
        out["skip_reason"] = "ASIS SP 없음(인라인 SQL 또는 명칭 불일치)"
        return out
    if not t:
        out["skip_reason"] = "TOBE SP 없음"
        return out
    dz = PM.danger(a["body"]) + PM.danger(t["body"])
    if dz:
        out["skip_reason"] = f"위험 구문 {sorted(set(dz))} — 실행 안 함"
        return out
    pm = PM.map_params(a["params"], t["params"])
    out["param_map"] = {"shared": pm.shared, "asis_only": pm.asis_only, "tobe_only": pm.tobe_only}
    bind = PM.param_bindings(a["body"])
    samples: dict[str, list] = {}
    dates: dict[tuple[str, str], list[tuple]] = {}
    wild: dict[str, object] = {}
    paired: set[str] = set()
    shared_no_rs = [p for p in pm.shared if p.lower() != "rowstate"]
    for p in shared_no_rs:
        pl = p.lower()
        wild[p] = PM.wildcard_value(a["body"], p)
        b = bind.get(pl)
        if not b or p in paired:
            continue
        tbl, col, op = b
        if op == "between" or _is_date_param(p):
            mates = [q for q in shared_no_rs if q != p and bind.get(q.lower()) == b]
            if mates:
                fr, to = sorted([p, mates[0]], key=lambda x: ("to" in x.lower(), x))
                paired.update({fr, to})
                try:
                    dates[(fr, to)] = DB.date_spans(cur, tbl, col)
                except Exception:  # noqa: BLE001
                    dates[(fr, to)] = []
                continue
        try:
            samples[p] = DB.sample_values(cur, tbl, col)
        except Exception:  # noqa: BLE001 — 테이블 추정 실패
            samples[p] = []
    cases = CS.build_cases(shared_no_rs, samples, dates, wild, max_cases=max_cases)
    mutating = PR.is_mutating(pair.role)
    if mutating and any(p.lower() == "rowstate" for p in pm.shared):
        cases = CS.with_rowstate(cases[:3], ROWSTATES)
    mts = sorted(set(PM.mutation_tables(a["body"])) | set(PM.mutation_tables(t["body"]))) if mutating else []
    excl: dict = {}
    for tb in mts:
        try:
            cols = DB.table_columns(cur, tb)
        except Exception:  # noqa: BLE001
            cols = []
        excl[tb] = DB.audit_exclusions(cols)
        excl[tb + "#all"] = [c for c, _ in cols]
    out["mutation_tables"] = mts
    out["excluded_cols"] = {tb: sorted(excl[tb]) for tb in mts}
    ordered = PM.has_order_by(a["body"]) and PM.has_order_by(t["body"])
    for c in cases:
        c = dict(c)
        name = c.pop("_name")
        a_params = {**c, **pm.asis_only}
        t_params = {**{pm.tobe_names[k.lower()]: v for k, v in c.items()}, **pm.tobe_only}
        ra = DB.run_in_tran(con.cursor(), pair.asis, a_params, mts, excl)
        rt = DB.run_in_tran(con.cursor(), pair.tobe, t_params, mts, excl)
        rec: dict = {"name": name, "params": {k: (None if v is None else str(v)) for k, v in c.items()}, "verdict": "PASS"}
        if ra["error"] or rt["error"]:
            rec["verdict"] = "ERROR"
            rec["error"] = f"ASIS {ra['error']} / TOBE {rt['error']}"
        else:
            sa = ra["sets"][0] if ra["sets"] else []
            st = rt["sets"][0] if rt["sets"] else []
            cmp_ = CM.compare_rows(sa, st, ordered=ordered)
            rec.update(rows=cmp_["rows"], diff=cmp_["diff"], asis_only=cmp_["asis_only"], tobe_only=cmp_["tobe_only"],
                       verdict=cmp_["verdict"])
            if len(ra["sets"]) != len(rt["sets"]):
                rec["verdict"] = "DIFF"
                rec["diff"].append({"row": -1, "col": "resultsets", "asis": len(ra["sets"]), "tobe": len(rt["sets"]),
                                    "severity": "high", "kind": "resultsets"})
            if mts and ra["state"] != rt["state"]:
                rec["verdict"] = "DIFF"
                rec["diff"].append({"row": -1, "col": "table-state", "asis": str(ra["state"]), "tobe": str(rt["state"]),
                                    "severity": "high", "kind": "state"})
        out["cases"].append(rec)
    out["verdict"] = CM.pair_verdict(out["cases"], pair.reuse)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="ASIS↔TOBE SP 실행 동치 비교")
    ap.add_argument("tobe_id")
    ap.add_argument("--pairs")
    ap.add_argument("--pairs-file")
    ap.add_argument("--spec")
    ap.add_argument("--out")
    ap.add_argument("--only", help="TOBE SP 이름 부분 일치 — 그 쌍만")
    ap.add_argument("--max-cases", type=int, default=30)
    a = ap.parse_args()
    root = HERE.parent
    if a.pairs or a.pairs_file:
        raw = json.loads(Path(a.pairs_file).read_text(encoding="utf-8") if a.pairs_file else a.pairs)
        items = raw.get("pairs", []) if isinstance(raw, dict) else raw
        pairs = [PR.Pair(**{k: v for k, v in p.items() if k in ("asis", "tobe", "role", "reuse")}) for p in items]
        for p in pairs:
            p.asis, p.tobe = PR.bare(p.asis), PR.bare(p.tobe)
            p.role = p.role or PR.role_of(p.tobe)
    else:
        spec = Path(a.spec) if a.spec else root / "specs" / f"{a.tobe_id}_SPEC.md"
        pairs = PR.pairs_from_spec(spec.read_text(encoding="utf-8", errors="replace")) if spec.is_file() else []
    if a.only:
        pairs = [p for p in pairs if a.only in p.tobe]
    res: dict = {"tobe_id": a.tobe_id, "pairs": []}
    if not pairs:
        res["note"] = "쌍 없음"
    else:
        try:
            con = pymssql.connect(**_sig.DB_CONFIG, autocommit=False)
        except Exception as e:  # noqa: BLE001
            print(f"DB 연결 실패: {e}")
            print(CM.summary_line([]))
            return 2
        try:
            for p in pairs:
                try:
                    res["pairs"].append(analyze_pair(con, p, a.max_cases))
                except Exception as e:  # noqa: BLE001 — 쌍 하나의 실패가 전체를 막지 않게
                    res["pairs"].append(p.to_dict() | {"cases": [], "verdict": "ERROR", "skip_reason": f"{type(e).__name__}: {str(e)[:200]}"})
                    try:
                        con.rollback()
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            try:
                con.rollback()
            finally:
                con.close()
    out = Path(a.out) if a.out else root / "migrate-logs" / f"{a.tobe_id}_SPEXEC.json"
    RP.write_json(out, res)
    out.with_suffix(".md").write_text(RP.render_md(res), encoding="utf-8", newline="\n")
    for p in res["pairs"]:
        extra = f"  ({p['skip_reason']})" if p.get("skip_reason") else f"  케이스 {len(p.get('cases') or [])}"
        print(f"  {p['verdict']:10} {p['tobe']}  ← {p['asis']}{extra}")
    print(f"보고서: {out.with_suffix('.md')}")
    print(CM.summary_line(res["pairs"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
