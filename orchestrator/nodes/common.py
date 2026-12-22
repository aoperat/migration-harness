"""LLM 노드 공통 — NodeSpec 조립, 결과 해석, 치명 실패 변환. 코드 노드 공용 유틸."""
from __future__ import annotations

import re

from ..errors import FatalNodeError
from ..runner import NodeSpec, Runner

_SCHEMA_PREFIX = re.compile(r"^\[?appdb1\]?\.(\[?(appdb1|dbo)\]?\.)?", re.I)

FIX_MAX = 1                                   # 자동 수정 루프 상한(레인·2c·scan·verifier 공통 — JS FIX_RETRIES)
COMMON_SP = re.compile(r"^차세대_공통_", re.I)  # 공통 SP — 신규 생성·equiv 대상 아님


def passthrough(state: dict) -> dict:
    """빈 통과 노드(분기점·구간 경계)."""
    return {}


def nlit(n: str) -> str:
    """T-SQL N'…' 리터럴(작은따옴표 이스케이프)."""
    return "N'" + n.replace("'", "''") + "'"


def md_cell(v, nl: str = " ", cr: str = " ") -> str:
    """마크다운 표 칸 — `|` 이스케이프, 줄바꿈은 nl·cr 로 치환."""
    return str(v if v is not None else "").replace("|", "\\|").replace("\r", cr).replace("\n", nl)


def scan_cols(scan: dict | None) -> tuple[int | None, int | None, int | None]:
    """tracker (scan_pass, scan_fail, scan_total). scan 미실행이면 전부 None. total = pass+fail+skip (scan.sh TOTAL 동치)."""
    sc = scan or {}
    if not sc.get("ran"):
        return None, None, None
    return sc.get("pass"), sc.get("fail"), (sc.get("pass") or 0) + (sc.get("fail") or 0) + (sc.get("skip") or 0)


def bare_sp(name: str) -> str:
    s = _SCHEMA_PREFIX.sub("", str(name).strip())
    s = re.sub(r"^\[?dbo\]?\.", "", s, flags=re.I)
    return re.sub(r"^\[(.*)\]$", r"\1", s)


def llm(runner: Runner, node: str, prompt: str, *, model: str | None = None, agent: str | None = None,
        schema: dict | None = None, timeout_s: int = 2400, fatal: str | None = None):
    """(output|text|None, metrics). schema 있으면 output(dict), 없으면 text(str). 실패 시 fatal 이면 FatalNodeError, 아니면 None."""
    res = runner.run(NodeSpec(name=node, prompt=prompt, model=model, agent=agent, schema=schema, timeout_s=timeout_s))
    if res.ok:
        return (res.output if schema is not None else res.text), res.metrics
    if fatal:
        raise FatalNodeError(fatal, f"{node}: {res.error} (attempts={res.attempts})")
    return None, res.metrics
