"""결과셋 정규화·비교·판정·요약줄. DB 비의존."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

MAX_DIFF_ROWS = 20


def norm(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, float):
        return Decimal(repr(v)).normalize()
    if isinstance(v, Decimal):
        return v.normalize()
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).hex()
    if isinstance(v, str):
        return v.rstrip()
    return v


import re as _re

# EncryptByKey 암호문(hex 0100000001…) — ASIS 는 암호문을 그대로 주고 TOBE 는 복호화해 준다(의도된 차이, encryption-pattern 표준).
# WAB001_01 실측: gyejwa_no 가 ASIS '0100000001…(암호문)' ↔ TOBE '<복호화된 계좌번호(가림)>'.
_CIPHER = _re.compile(r"^0100000001[0-9a-fA-F]{40,}$")


def _severity(a, b) -> str:
    if (a is None and b == "") or (a == "" and b is None):
        return "low"
    sa, sb = str(a) if a is not None else "", str(b) if b is not None else ""
    if _CIPHER.match(sa) and not _CIPHER.match(sb):
        return "info"   # ASIS 암호문 ↔ TOBE 평문 = 복호화 차이
    return "high"


def _get(row: dict, col: str):
    for k, v in row.items():
        if k.lower() == col:
            return v
    return None


def align_columns(a_cols: list[str], b_cols: list[str]) -> list[tuple[str, str, str]]:
    """(asis_col, tobe_col, how). 이름(소문자) 일치가 기본. 위치 짝은 두 경우만:
    ① 이름 일치가 하나도 없고 컬럼 수가 같다(양쪽 별칭 체계가 다름) → 전부 위치로,
    ② ASIS 무명 컬럼('')은 같은 위치의 TOBE 미매칭 컬럼과 짝(VFF003: '' ↔ cheoli_count).
    그 외 남는 컬럼은 한쪽 전용으로 보고만 한다 — TOBE 복호화 컬럼 추가 같은 의도된 차이를 거짓 DIFF 로 만들지 않기 위해."""
    la = [c.lower() for c in a_cols]
    lb = [c.lower() for c in b_cols]
    named = [(c, c, "name") for c in la if c in lb]
    if not named and la and len(la) == len(lb):
        return [(x, y, "position") for x, y in zip(la, lb)]
    out = list(named)
    matched_b = {c for c in la if c in lb}
    for i, c in enumerate(la):
        if c == "" and i < len(lb) and lb[i] not in matched_b:
            out.append(("", lb[i], "position"))
            matched_b.add(lb[i])
    return out


def compare_rows(asis: list[dict], tobe: list[dict], ordered: bool) -> dict:
    a_cols = list(asis[0].keys()) if asis else []
    b_cols = list(tobe[0].keys()) if tobe else []
    pairs = align_columns(a_cols, b_cols)
    matched_a = {x for x, _, _ in pairs}
    matched_b = {y for _, y, _ in pairs}
    out: dict = {"rows": (len(asis), len(tobe)), "columns": [f"{x}↔{y}" if how == "position" else x for x, y, how in pairs],
                 "asis_only": sorted({c.lower() for c in a_cols} - matched_a), "tobe_only": sorted({c.lower() for c in b_cols} - matched_b),
                 "diff": []}

    def proj(rows, side):
        return [tuple(norm(_get(r, x if side == 0 else y)) for x, y, _ in pairs) for r in rows]
    pa, pb = proj(asis, 0), proj(tobe, 1)
    if not ordered:
        def key(t):
            return tuple("" if x is None else str(x) for x in t)
        pa, pb = sorted(pa, key=key), sorted(pb, key=key)
    if len(pa) != len(pb):
        out["diff"].append({"row": -1, "col": "*", "asis": len(pa), "tobe": len(pb), "severity": "high", "kind": "rowcount"})
    for i, (ra, rb) in enumerate(zip(pa, pb)):
        if ra == rb:
            continue
        for (x, y, how), va, vb in zip(pairs, ra, rb):
            if va != vb:
                out["diff"].append({"row": i, "col": x if how == "name" else f"{x}↔{y}", "asis": None if va is None else str(va),
                                    "tobe": None if vb is None else str(vb), "severity": _severity(va, vb), "kind": "value"})
                if len(out["diff"]) >= MAX_DIFF_ROWS:
                    break
        if len(out["diff"]) >= MAX_DIFF_ROWS:
            out["truncated"] = True
            break
    real = [d for d in out["diff"] if d["severity"] != "info"]
    decrypt_cols = sorted({d["col"] for d in out["diff"] if d["severity"] == "info"})
    if decrypt_cols:
        out["notes"] = [f"복호화 컬럼(의도된 차이): {', '.join(decrypt_cols)}"]
    out["verdict"] = "DIFF" if real else "PASS"
    return out


def pair_verdict(cases: list[dict], reuse: bool) -> str:
    vs = [c.get("verdict") for c in cases]
    if not vs or all(v == "SKIP" for v in vs):
        return "SKIP"
    if "DIFF" in vs:
        return "DIFF_REUSE" if reuse else "DIFF"
    if "ERROR" in vs:
        return "ERROR"
    return "PASS"


def summary_line(pairs: list[dict]) -> str:
    c = {k: 0 for k in ("PASS", "DIFF", "DIFF_REUSE", "SKIP", "ERROR")}
    for p in pairs:
        v = p.get("verdict", "SKIP")
        c[v] = c.get(v, 0) + 1
    return (f"SPEXEC_RESULT: pairs={len(pairs)} pass={c['PASS']} diff={c['DIFF']} diff_reuse={c['DIFF_REUSE']} "
            f"skip={c['SKIP']} error={c['ERROR']}")
