"""ASIS↔TOBE SP 쌍 — SPEC '### SP 목록' 표 파싱(기완료 페이지) / Phase 1 spPairs(새 실행)."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_SCHEMA = re.compile(r"^\[?appdb1\]?\.(\[?(appdb1|dbo)\]?\.)?|^\[?dbo\]?\.", re.I)
_ROLE = re.compile(r"_(조회|저장|삭제|엑셀|출력|처리|등록|입력|수정)(?:_\d+)?$")
_TICK = re.compile(r"`([^`]+)`")
_EXCLUDE = re.compile(r"미사용|미연결|미호출")
_REUSE = re.compile(r"재사용|기존 SP|이미 DB|기존 SP 호출만|보호 SP")
_NAME = re.compile(r"^[\w가-힣()]+$")


@dataclass
class Pair:
    asis: str
    tobe: str
    role: str = ""
    reuse: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def bare(name: str) -> str:
    n = name.strip().strip("`").strip()
    n = _SCHEMA.sub("", n)
    return n.strip("[]").strip()


def role_of(tobe: str) -> str:
    m = _ROLE.search(bare(tobe))
    return m.group(1) if m else ""


def is_mutating(role: str) -> bool:
    return role in {"저장", "삭제", "처리", "등록", "입력", "수정"}


def pairs_from_spec(text: str) -> list[Pair]:
    """'### SP 목록' 아래 표에서 한 행에 SP 이름 2개 이상이고 그중 차세대_ 이 있으면 (첫 비차세대, 첫 차세대).
    '미사용·미연결' 행 제외. 같은 쌍은 한 번만."""
    m = re.search(r"^###\s*SP 목록.*?$", text, re.M)
    if not m:
        return []
    body = text[m.end():]
    nxt = re.search(r"^#{1,3}\s", body, re.M)
    if nxt:
        body = body[:nxt.start()]
    out: list[Pair] = []
    seen: set[tuple[str, str]] = set()
    for line in body.splitlines():
        if not line.lstrip().startswith("|") or _EXCLUDE.search(line):
            continue
        names = [bare(t) for t in _TICK.findall(line) if "_" in t and "<" not in t]
        names = [n for n in names if _NAME.match(n)]
        tobe = next((n for n in names if n.startswith("차세대_")), None)
        asis = next((n for n in names if not n.startswith("차세대_")), None)
        if tobe and asis and (asis, tobe) not in seen:
            seen.add((asis, tobe))
            # 단독 실행엔 sp_own 이 없으므로 행 문구(재사용·기존 SP·이미 DB)로 재사용을 추정 — DIFF 를 PL 확인 항목으로 분류하기 위해
            out.append(Pair(asis=asis, tobe=tobe, role=role_of(tobe), reuse=bool(_REUSE.search(line))))
    return out
