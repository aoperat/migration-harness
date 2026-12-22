"""테스트 케이스 조합 — 결정론. 입력은 db.py 가 샘플링한 값."""
from __future__ import annotations


def build_cases(params: list[str], samples: dict[str, list], dates: dict[tuple[str, str], list[tuple]],
                wild: dict[str, object], max_cases: int = 30) -> list[dict]:
    """params: 케이스에 넣을 파라미터 이름(ASIS 표기). samples: 단일 파라미터 샘플값. dates: (fr,to) 구간 샘플.
    ① all-wildcard ② one:<p>=<v> (파라미터 하나만 샘플) ③ all-first ④ all-null. 중복 제거·상한(②를 뒤에서 자름)."""
    base = {p: wild.get(p) for p in params}
    out: list[dict] = [{"_name": "all-wildcard", **base}]
    for p in params:
        for v in (samples.get(p) or [])[:3]:
            out.append({"_name": f"one:{p}={v}", **base, p: v})
    for (fr, to), spans in dates.items():
        for a, b in (spans or [])[:3]:
            out.append({"_name": f"one:{fr}..{to}={a}-{b}", **base, fr: a, to: b})
    first = dict(base)
    for p in params:
        if samples.get(p):
            first[p] = samples[p][0]
    for (fr, to), spans in dates.items():
        if spans:
            first[fr], first[to] = spans[0]
    out.append({"_name": "all-first", **first})
    out.append({"_name": "all-null", **{p: None for p in params}})
    seen: set = set()
    uniq: list[dict] = []
    for c in out:
        key = tuple(sorted((k, repr(v)) for k, v in c.items() if k != "_name"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(c)
    if len(uniq) > max_cases:
        tail = [c for c in uniq if c["_name"] in ("all-first", "all-null")]
        head = [c for c in uniq if c["_name"] not in ("all-first", "all-null")][: max(0, max_cases - len(tail))]
        uniq = head + tail
    return uniq


def with_rowstate(cases: list[dict], states: list[str]) -> list[dict]:
    return [{**c, "_name": f"{c['_name']}/rowstate={s}", "rowstate": s} for c in cases for s in states]
