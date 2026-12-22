"""LLM 노드 실행기 — `claude -p` 하위 프로세스 (설계 §3.1).

출력계약: schema 노드는 structured_output이 schema를 만족해야 성공. "Done"류 압축 응답은 실패로 잡혀 1회 재시도된다.
재시도 정책: timeout도 같은 횟수로 재시도한다 — 40분 노드는 재시도 비용이 크므로 노드별 retries/timeout_s를 의식해 정할 것.

에이전트: `--agent`는 쓰지 않는다. `--agent` + `--json-schema` 조합은 StructuredOutput 도구가 빠져 structured_output이
오지 않는다(스모크 S1 실측). 대신 정의 본문을 --append-system-prompt로 주입하고 built-in 도구를 --tools로 제한한다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

import jsonschema

from .agents import AGENTS_DIR, AgentDef, load_agent

ExecFn = Callable[[list[str], str, Path, int], tuple[int, str, str]]

DEFAULT_MODEL = "opus"
_KILL_GRACE_S = 10          # 트리 종료 후 파이프가 닫히길 기다리는 상한 — 넘으면 출력 포기
_FENCE = re.compile(r"```(?:json)?[ \t]*\r?\n(.*?)```", re.S | re.I)


@dataclass(frozen=True)
class NodeSpec:
    name: str                    # 그래프 노드 이름 — metrics·FakeRunner 키
    prompt: str
    model: str | None = None     # opus | sonnet | haiku — 없으면 agent frontmatter model, 그것도 없으면 opus
    agent: str | None = None     # .claude/agents 정의명 (예: spec-verifier) — 본문 주입 + 도구 제한
    schema: dict | None = None   # 있으면 --json-schema + 검증
    timeout_s: int = 2400
    effort: str | None = None


@dataclass
class NodeResult:
    ok: bool
    output: dict | None = None
    text: str = ""
    error: str = ""
    attempts: int = 0
    metrics: list[dict] = field(default_factory=list)


class Runner(Protocol):
    def run(self, spec: NodeSpec) -> NodeResult: ...


# ── 하위 프로세스 ────────────────────────────────────────────────────

def _kill_tree(p: subprocess.Popen) -> None:
    """직계 자식만 죽이면 MCP 서버 등 손자가 stdout을 붙잡아 communicate가 끝나지 않는다 → 트리 전체 종료."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        p.kill()
    except OSError:
        pass


def _decode(b: bytes | None) -> str:
    return (b or b"").decode("utf-8", errors="replace")


def default_exec(cmd: list[str], input_text: str, cwd: Path, timeout_s: int) -> tuple[int, str, str]:
    win = sys.platform == "win32"
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             cwd=str(cwd), start_new_session=not win)
    except OSError as e:          # FileNotFoundError(claude 없음) 포함 — 예외 대신 실패 결과로 라우팅
        return -1, "", f"spawn 실패: {e}"
    try:
        # bytes로 전달 — text 모드는 Windows에서 \n을 \r\n으로 바꾼다
        out, err = p.communicate(input_text.encode("utf-8"), timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        try:
            out, _ = p.communicate(timeout=_KILL_GRACE_S)
        except subprocess.TimeoutExpired:
            out = b""             # 고아 손자가 여전히 파이프를 쥐고 있음 — 출력 포기
        return -1, _decode(out), f"timeout after {timeout_s}s"
    except BaseException:
        _kill_tree(p)             # Ctrl-C 등 — 자식 트리를 남기지 않는다
        raise
    return p.returncode, _decode(out), _decode(err)


# ── stdout 해석 ──────────────────────────────────────────────────────

def _parse_stdout(out: str) -> dict:
    """claude -p --output-format json 결과 객체. dict가 아니면 ValueError(JSONDecodeError 포함)."""
    out = out.strip()
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        data = None
        for line in reversed(out.splitlines()):
            if line.lstrip().startswith("{"):
                data = json.loads(line)
                break
        if data is None:
            raise
    if not isinstance(data, dict):
        raise ValueError(f"stdout JSON이 객체가 아님: {type(data).__name__}")
    return data


def _as_text(value) -> str:
    return value if isinstance(value, str) else ""


def _json_from_text(text: str, schema: dict) -> dict | None:
    """structured_output이 없을 때 result 텍스트(```json 펜스 또는 맨 JSON)에서 schema를 만족하는 객체를 찾는다."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    i, j = text.find("{"), text.rfind("}")
    if 0 <= i < j:
        candidates.append(text[i:j + 1])
    for c in candidates:
        try:
            obj = json.loads(c.strip())
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        try:
            jsonschema.validate(obj, schema)
        except jsonschema.ValidationError:
            continue
        return obj
    return None


def _usage_metrics(data: dict) -> dict:
    return {"cost_usd": data.get("total_cost_usd"), "duration_ms": data.get("duration_ms"),
            "num_turns": data.get("num_turns"), "usage": data.get("usage")}


# ── 러너 ─────────────────────────────────────────────────────────────

class ClaudeCliRunner:
    def __init__(self, workspace_root: Path, mcp_config: Path | None = None,
                 setting_sources: str | None = "project,local", exec_fn: ExecFn = default_exec,
                 claude_bin: str | None = None, retries: int = 1, agents_dir: Path = AGENTS_DIR) -> None:
        self.workspace_root = Path(workspace_root)
        self.mcp_config = mcp_config
        self.setting_sources = setting_sources
        self.exec_fn = exec_fn
        self.claude_bin = claude_bin or shutil.which("claude") or "claude"
        if Path(self.claude_bin).suffix.lower() in (".cmd", ".bat"):
            # cmd.exe 셔틀: --json-schema·본문의 % ^ & 인용이 깨지고, 타임아웃 시 직계 자식이 cmd.exe가 된다
            raise ValueError(f"claude 실행 파일이 배치 스크립트임({self.claude_bin}) — claude.exe 경로를 지정하라")
        self.retries = retries
        self.agents_dir = Path(agents_dir)

    def _agent(self, spec: NodeSpec) -> AgentDef | None:
        return load_agent(spec.agent, self.agents_dir) if spec.agent else None

    def effective_model(self, spec: NodeSpec) -> str:
        agent = self._agent(spec)
        agent_model = agent.model if agent and agent.model != "inherit" else None
        return spec.model or agent_model or DEFAULT_MODEL

    def build_command(self, spec: NodeSpec, session_id: str) -> list[str]:
        agent = self._agent(spec)
        cmd = [self.claude_bin, "-p", "--output-format", "json", "--model", self.effective_model(spec),
               "--permission-mode", "bypassPermissions", "--session-id", session_id]
        if spec.schema is not None:
            cmd += ["--json-schema", json.dumps(spec.schema, ensure_ascii=False)]
        if agent:
            cmd += ["--append-system-prompt", agent.body]
            if agent.builtin_tools is not None:
                cmd += ["--tools", ",".join(agent.builtin_tools)]
        if spec.effort:
            cmd += ["--effort", spec.effort]
        if self.mcp_config:
            cmd += ["--mcp-config", str(self.mcp_config)]
        cmd += ["--strict-mcp-config"]   # mcp_config가 없어도 — claude.ai 커넥터 등 외부 MCP 유입 차단
        if self.setting_sources:
            cmd += ["--setting-sources", self.setting_sources]
        return cmd

    def run(self, spec: NodeSpec) -> NodeResult:
        metrics: list[dict] = []
        last_error = ""
        total = self.retries + 1
        for attempt in range(1, total + 1):
            ok, output, text, error, metric = self._once(spec, attempt)
            metrics.append(metric)
            if ok:
                return NodeResult(True, output, text, "", attempt, metrics)
            last_error = error
        return NodeResult(False, None, "", last_error, total, metrics)

    def _once(self, spec: NodeSpec, attempt: int):
        session_id = str(uuid.uuid4())
        rc, out, err = self.exec_fn(self.build_command(spec, session_id), spec.prompt,
                                    self.workspace_root, spec.timeout_s)
        metric = {"node": spec.name, "attempt": attempt, "model": self.effective_model(spec), "agent": spec.agent,
                  "session_id": session_id, "returncode": rc}
        data, parse_error = None, None
        try:
            data = _parse_stdout(out)
        except ValueError as e:
            parse_error = e
        if data is not None:
            metric.update(_usage_metrics(data))
        if rc != 0:
            return False, None, "", _exit_error(rc, data, out, err), metric
        if data is None:
            return False, None, "", f"stdout JSON 파싱 실패: {parse_error}", metric
        if data.get("is_error") or data.get("subtype") != "success":
            return False, None, "", (f"claude 오류: subtype={data.get('subtype')} "
                                     f"result={str(data.get('result'))[:300]}"), metric
        text = _as_text(data.get("result"))
        if spec.schema is None:
            if not text.strip():
                return False, None, "", "빈 응답", metric
            return True, None, text, "", metric
        output = data.get("structured_output")
        if output is None:
            output = _json_from_text(text, spec.schema)
            if output is None:
                return False, None, "", "structured_output 없음 (출력계약 위반)", metric
            metric["structured_fallback"] = True        # result 텍스트의 JSON을 schema 검증 후 채택
            return True, output, text, "", metric
        try:
            jsonschema.validate(output, spec.schema)
        except jsonschema.ValidationError as e:
            return False, None, "", f"schema 검증 실패: {e.message}", metric
        return True, output, text, "", metric


def _exit_error(rc: int, data: dict | None, out: str, err: str) -> str:
    """claude는 오류 시에도 stdout에 JSON(result·subtype)을 내고 stderr는 비는 경우가 많다."""
    parts: list[str] = []
    if data is not None:
        parts.append(f"subtype={data.get('subtype')} result={str(data.get('result'))[:300]}")
    if err.strip():
        parts.append(err.strip()[:500])
    elif data is None and out.strip():
        parts.append(out.strip()[:500])
    return f"exit {rc}: " + (" / ".join(parts) or "(출력 없음)")
