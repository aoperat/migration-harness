"""claude -p 위험 실측 스모크 — 수동 실행: orchestrator/.venv/Scripts/python.exe -m orchestrator.tools.smoke_cli

S1 에이전트 주입(--append-system-prompt + --tools) / S2 대용량 structured output / S3 setting-sources 비용 / S4 동시 3개 / S5 mssql MCP
결과는 docs/superpowers/notes/2026-10-02-orchestrator-smoke.md 에 기록한다.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from ..config import REPO_ROOT
from ..runner import ClaudeCliRunner, NodeSpec

OUT = REPO_ROOT / "docs" / "superpowers" / "notes" / "2026-10-02-orchestrator-smoke.md"
MCP = REPO_ROOT / "orchestrator" / "mcp.json"


def s1_agent(r: ClaudeCliRunner) -> tuple[bool, str]:
    schema = {"type": "object", "required": ["tools"], "properties": {"tools": {"type": "array", "items": {"type": "string"}}}}
    res = r.run(NodeSpec("s1", "도구를 호출하지 말고, 지금 너에게 허용된 도구 이름 전체를 tools 배열로만 보고하라.",
                         model="sonnet", agent="spec-verifier", schema=schema, timeout_s=300))
    if not res.ok:
        return False, res.error
    tools = res.output["tools"]
    # 주입 방식: built-in은 frontmatter(Read/Grep/Glob/Bash)로 제한, StructuredOutput 등은 허용.
    # --strict-mcp-config로 claude.ai 커넥터(mcp__claude_ai_*)가 새어 들어오면 안 된다.
    ok = ("Read" in tools and "Edit" not in tools and "Write" not in tools
          and not any(t.startswith("mcp__claude_ai") for t in tools))
    fb = " (structured_fallback)" if res.metrics[-1].get("structured_fallback") else ""
    return ok, f"tools={tools}{fb}"


def s2_large(r: ClaudeCliRunner) -> tuple[bool, str]:
    item = {"type": "object", "required": ["severity", "title", "detail"],
            "properties": {"severity": {"type": "string", "enum": ["Critical", "High", "Low"]},
                           "title": {"type": "string"}, "detail": {"type": "string", "minLength": 200}}}
    schema = {"type": "object", "required": ["findings"],
              "properties": {"findings": {"type": "array", "minItems": 40, "maxItems": 40, "items": item}}}
    res = r.run(NodeSpec("s2", "가상의 코드리뷰 결함 40개를 만들어 findings로 보고하라. 각 detail은 한국어 250자 이상.",
                         model="haiku", schema=schema, timeout_s=600))
    return (res.ok and len(res.output["findings"]) == 40), (res.error or f"{len(res.output['findings'])}건")


def _cache_tokens(r: ClaudeCliRunner) -> str:
    res = r.run(NodeSpec("s3", "ok 라고만 답하라.", model="haiku", timeout_s=300))
    m = res.metrics[-1]
    return f"cost={m.get('cost_usd')} cache_creation={(m.get('usage') or {}).get('cache_creation_input_tokens')}"


def s3_settings() -> tuple[bool, str]:
    with_user = ClaudeCliRunner(REPO_ROOT, setting_sources=None)
    project_only = ClaudeCliRunner(REPO_ROOT, setting_sources="project,local")
    return True, f"user포함: {_cache_tokens(with_user)} / project,local: {_cache_tokens(project_only)}"


def s4_parallel(r: ClaudeCliRunner) -> tuple[bool, str]:
    schema = {"type": "object", "required": ["n"], "properties": {"n": {"type": "integer"}}}
    specs = [NodeSpec(f"s4-{i}", f"n={i} 을 그대로 보고하라.", model="sonnet", schema=schema, timeout_s=300) for i in range(3)]
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(r.run, specs))
    ok = all(x.ok for x in results) and sorted(x.output["n"] for x in results) == [0, 1, 2]
    return ok, "; ".join(x.error or f"ok {x.metrics[-1].get('duration_ms')}ms" for x in results)


def s5_mcp() -> tuple[bool, str]:
    if not MCP.exists():
        return False, "orchestrator/mcp.json 없음 (Task 0 Step 5)"
    r = ClaudeCliRunner(REPO_ROOT, mcp_config=MCP)
    schema = {"type": "object", "required": ["value"], "properties": {"value": {"type": "integer"}}}
    res = r.run(NodeSpec("s5", "mcp__mssql__execute_sql 도구로 `SELECT 1 AS ok` 를 실행하고 결과 값을 value로 보고하라.",
                         model="haiku", schema=schema, timeout_s=300))
    return (res.ok and res.output["value"] == 1), (res.error or f"value={res.output['value']}")


def main() -> int:
    r = ClaudeCliRunner(REPO_ROOT)
    checks = [("S1 에이전트 주입(spec-verifier 도구 제한)", lambda: s1_agent(r)),
              ("S2 대용량 structured output(40건×250자)", lambda: s2_large(r)),
              ("S3 setting-sources 비용 비교", s3_settings),
              ("S4 동시 3개 실행", lambda: s4_parallel(r)),
              ("S5 mssql MCP via --mcp-config", s5_mcp)]
    lines = [f"# orchestrator 스모크 결과 — {datetime.now():%Y-%m-%d %H:%M}", "", "| 항목 | 결과 | 상세 |", "|---|---|---|"]
    all_ok = True
    for title, fn in checks:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}"
        all_ok &= ok
        lines.append(f"| {title} | {'✅' if ok else '❌'} | {detail.replace('|', '/')[:400]} |")
        print(lines[-1])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
