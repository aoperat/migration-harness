"""SP 본문 분석(정규식) + ASIS↔TOBE 파라미터 매핑. DB 비의존."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_COMMENT = re.compile(r"/\*.*?\*/|--[^\n]*", re.S)
_KW = r"where|on|set|inner|left|right|full|cross|join|group|order|values|select|with|having|union|output"
_FROM = re.compile(
    rf"\b(?:from|join|update|into|delete\s+from)\s+(?:\[?\w+\]?\.)*\[?(\w+)\]?(?:\s+(?:as\s+)?(?!(?:{_KW})\b)(\w+))?", re.I)
_BIND = re.compile(r"(?:(\w+)\.)?\[?(\w+)\]?\s*(=|like|>=|<=|<>|<|>)\s*(?:'%'\s*\+\s*)?@(\w+)", re.I)
_BETWEEN2 = re.compile(r"(?:(\w+)\.)?\[?(\w+)\]?\s+between\s+@(\w+)\s+and\s+@(\w+)", re.I)
_MUT = re.compile(r"\b(?:update|insert\s+into|delete\s+from|delete)\s+(?:\[?\w+\]?\.)*\[?(\w+)\]?", re.I)
_DANGER = [("xp_cmdshell", re.compile(r"xp_cmdshell", re.I)),
           ("sp_send_dbmail", re.compile(r"sp_send_dbmail", re.I)),
           ("OPENQUERY", re.compile(r"\bopen(query|rowset|datasource)\b", re.I)),
           ("BACKUP/RESTORE", re.compile(r"\b(backup|restore)\s+(database|log)\b", re.I)),
           ("4-part name", re.compile(r"\b\w+\.\w+\.\w+\.\w+\b"))]
_NOISE = {"a", "b", "c", "d", "e", "f", "g", "h", "x", "y", "z", "t", "s"}  # 흔한 alias — 테이블명으로 오인 금지
_SKIP_PARAMS = {"pageindex", "pagesize", "rowstate", "ip", "id", "isadmin"}


def strip_comments(body: str) -> str:
    return _COMMENT.sub(" ", body or "")


def alias_map(body: str) -> dict[str, str]:
    """alias → table (table → table 도 포함). 테이블 변수(@t)·임시(#t) 는 제외."""
    out: dict[str, str] = {}
    for tbl, alias in _FROM.findall(strip_comments(body)):
        t = tbl.lower()
        if t in _NOISE:
            continue
        out.setdefault(t, t)
        if alias and alias.lower() not in out:
            out[alias.lower()] = t
    return out


def param_bindings(body: str) -> dict[str, tuple[str, str, str]]:
    """@param(lower) → (table, column, op). 같은 파라미터가 여러 곳이면 첫 것. 페이징·감사 파라미터 제외."""
    clean = strip_comments(body)
    am = alias_map(clean)
    out: dict[str, tuple[str, str, str]] = {}

    def put(alias: str, col: str, op: str, p: str) -> None:
        p = p.lower()
        if p in out or p in _SKIP_PARAMS:
            return
        if alias:
            tbl = am.get(alias.lower())
        else:
            tbl = next(iter(am.values()), None)
        if tbl:
            out[p] = (tbl, col.lower(), op.lower())
    for alias, col, p1, p2 in _BETWEEN2.findall(clean):
        put(alias, col, "between", p1)
        put(alias, col, "between", p2)
    for alias, col, op, p in _BIND.findall(clean):
        put(alias, col, op.lower(), p)
    return out


def wildcard_value(body: str, param: str):
    """'비움' 에 넣을 값. 본문이 NULL 치환(if @p is null set @p='%' / isnull(@p,…)) 이면 NULL.
    like @p+'%' 만 있으면 '%'. 그 외 NULL."""
    clean = strip_comments(body)
    esc = re.escape(param)
    if re.search(rf"@{esc}\s+is\s+null", clean, re.I) or re.search(rf"isnull\s*\(\s*@{esc}\b", clean, re.I):
        return None
    if re.search(rf"like\s+@{esc}\s*\+\s*'%'", clean, re.I):
        return "%"
    return None


def has_order_by(body: str) -> bool:
    return re.search(r"\border\s+by\b", strip_comments(body), re.I) is not None


def mutation_tables(body: str) -> list[str]:
    return sorted({t.lower() for t in _MUT.findall(strip_comments(body)) if t.lower() not in _NOISE})


def danger(body: str) -> list[str]:
    clean = strip_comments(body)
    return [label for label, rx in _DANGER if rx.search(clean)]


@dataclass
class ParamMap:
    shared: list[str] = field(default_factory=list)            # ASIS 표기
    asis_only: dict[str, object] = field(default_factory=dict)
    tobe_only: dict[str, object] = field(default_factory=dict)
    tobe_names: dict[str, str] = field(default_factory=dict)   # lower → TOBE 원래 표기


def _default_for(name: str, typ: str):
    n, t = name.lower(), (typ or "").lower()
    if n == "pageindex":
        return 1
    if n == "pagesize":
        return 100000
    if n == "isadmin":
        return 1
    if n == "ip":
        return "127.0.0.1"
    if n == "id":
        return "SYSTEM"
    if t == "bit":
        return 0
    if t in ("int", "bigint", "smallint", "tinyint", "decimal", "numeric", "float", "real", "money", "smallmoney"):
        return 0
    return None


def map_params(asis: list[tuple[str, str]], tobe: list[tuple[str, str]]) -> ParamMap:
    """(name, type) 목록 두 개 → 이름(소문자) 매칭."""
    tl = {n.lower(): (n, t) for n, t in tobe}
    al = {n.lower(): (n, t) for n, t in asis}
    m = ParamMap(tobe_names={k: v[0] for k, v in tl.items()})
    for k, (n, t) in al.items():
        if k in tl:
            m.shared.append(n)
        else:
            m.asis_only[n] = _default_for(n, t)
    for k, (n, t) in tl.items():
        if k not in al:
            m.tobe_only[n] = _default_for(n, t)
    return m
