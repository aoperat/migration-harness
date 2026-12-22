""".claude/agents/*.md 정의 로더 — frontmatter(name·tools·model) + 본문.

`claude -p --agent X --json-schema ...` 조합은 에이전트 도구 목록에 StructuredOutput이 빠져 structured_output이
오지 않는다(스모크 S1 실측). 그래서 러너는 --agent를 쓰지 않고 본문을 --append-system-prompt로 주입하고
built-in 도구를 --tools로 제한한다. 이 모듈은 그 재료를 파싱만 한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config import REPO_ROOT

AGENTS_DIR = REPO_ROOT / ".claude" / "agents"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


@dataclass(frozen=True)
class AgentDef:
    name: str
    tools: tuple[str, ...] | None    # None = frontmatter에 tools 없음(제한 없음, 기본 도구 상속)
    model: str | None
    body: str

    @property
    def builtin_tools(self) -> tuple[str, ...] | None:
        """--tools 대상. MCP 도구(mcp__*)는 --mcp-config로 따로 공급되므로 제외."""
        if self.tools is None:
            return None
        return tuple(t for t in self.tools if not t.startswith("mcp__"))


def _split_frontmatter(text: str, path: Path) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"에이전트 정의에 frontmatter 없음: {path}")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError(f"에이전트 frontmatter 닫는 '---' 없음: {path}") from None
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith((" ", "\t")):
            meta.setdefault(key.strip(), value.strip())
    return meta, "\n".join(lines[end + 1:]).strip()


@lru_cache(maxsize=None)
def load_agent(name: str, agents_dir: Path = AGENTS_DIR) -> AgentDef:
    if not _NAME.fullmatch(name):
        raise ValueError(f"잘못된 에이전트 이름: {name!r}")
    path = Path(agents_dir) / f"{name}.md"
    if not path.is_file():
        raise ValueError(f"알 수 없는 에이전트: {name} ({path} 없음)")
    meta, body = _split_frontmatter(path.read_text(encoding="utf-8-sig"), path)
    raw_tools = meta.get("tools")
    tools = None if raw_tools is None else tuple(t.strip() for t in raw_tools.split(",") if t.strip())
    return AgentDef(name=meta.get("name") or name, tools=tools, model=meta.get("model") or None, body=body)
