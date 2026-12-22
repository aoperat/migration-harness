import json
import sys
import time
from pathlib import Path

import pytest

from orchestrator.locks import pid_alive
from orchestrator.runner import ClaudeCliRunner, FakeRunner, NodeResult, NodeSpec, default_exec
from orchestrator.runner.agents import load_agent

SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}


def ok_stdout(structured=None, result="done", **extra):
    d = {"type": "result", "subtype": "success", "is_error": False, "result": result,
         "total_cost_usd": 0.01, "duration_ms": 1200, "num_turns": 2, "usage": {"output_tokens": 5}}
    if structured is not None:
        d["structured_output"] = structured
    d.update(extra)
    return json.dumps(d, ensure_ascii=False)


class Exec:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, cmd, input_text, cwd, timeout_s):
        self.calls.append((cmd, input_text, cwd, timeout_s))
        return self.responses.pop(0)


def runner(exec_fn, **kw):
    return ClaudeCliRunner(workspace_root=Path("."), exec_fn=exec_fn, claude_bin="claude", **kw)


def test_build_command_flags(tmp_path):
    r = ClaudeCliRunner(tmp_path, mcp_config=tmp_path / "mcp.json", exec_fn=Exec(), claude_bin="claude")
    cmd = r.build_command(NodeSpec("spec_gate", "p", model="opus", agent="spec-verifier",
                                   schema=SCHEMA, effort="high"), "sid-1")
    assert cmd[:4] == ["claude", "-p", "--output-format", "json"]
    for flag in ["--model", "--json-schema", "--effort", "--mcp-config", "--strict-mcp-config",
                 "--setting-sources", "--permission-mode", "--session-id", "--append-system-prompt", "--tools"]:
        assert flag in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == "project,local"
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == SCHEMA


def test_agent_is_injected_not_passed_as_flag(tmp_path):
    """S1: --agent + --json-schema 조합은 StructuredOutput 도구가 빠져 structured_output이 오지 않는다."""
    r = ClaudeCliRunner(tmp_path, exec_fn=Exec(), claude_bin="claude")
    cmd = r.build_command(NodeSpec("g", "p", agent="spec-verifier", schema=SCHEMA), "sid")
    assert "--agent" not in cmd
    body = cmd[cmd.index("--append-system-prompt") + 1]
    assert body == load_agent("spec-verifier").body
    assert cmd[cmd.index("--tools") + 1] == "Read,Grep,Glob,Bash"     # mcp__ 제외 built-in만
    assert cmd[cmd.index("--model") + 1] == "opus"                      # agent frontmatter model
    assert "--strict-mcp-config" in cmd and "--mcp-config" not in cmd  # mcp 없어도 커넥터 유입 차단


def test_effective_model_precedence(tmp_path):
    r = ClaudeCliRunner(tmp_path, exec_fn=Exec(), claude_bin="claude")
    model = lambda spec: (c := r.build_command(spec, "s"))[c.index("--model") + 1]  # noqa: E731
    assert model(NodeSpec("a", "p", agent="component-standard-checker")) == "sonnet"
    assert model(NodeSpec("a", "p", agent="component-standard-checker", model="haiku")) == "haiku"
    assert model(NodeSpec("a", "p")) == "opus"
    cmd = r.build_command(NodeSpec("a", "p"), "s")
    assert "--append-system-prompt" not in cmd and "--tools" not in cmd


def test_metrics_use_effective_model():
    ex = Exec((0, ok_stdout({"ok": True}), ""))
    res = runner(ex).run(NodeSpec("n", "p", agent="sp-rules-checker", schema=SCHEMA))
    assert res.metrics[0]["model"] == "sonnet"


def test_cmd_or_bat_claude_bin_rejected(tmp_path):
    for name in ("claude.cmd", "CLAUDE.BAT"):
        with pytest.raises(ValueError):
            ClaudeCliRunner(tmp_path, exec_fn=Exec(), claude_bin=str(tmp_path / name))


def test_success_structured_and_prompt_via_stdin():
    ex = Exec((0, ok_stdout({"ok": True}), "SessionEnd hook warning"))
    res = runner(ex).run(NodeSpec("n", "프롬프트 본문", schema=SCHEMA, timeout_s=99))
    assert res.ok and res.output == {"ok": True} and res.attempts == 1
    assert ex.calls[0][1] == "프롬프트 본문" and ex.calls[0][3] == 99
    m = res.metrics[0]
    assert (m["node"], m["cost_usd"], m["duration_ms"]) == ("n", 0.01, 1200)


def test_retry_once_then_success_on_missing_structured_output():
    ex = Exec((0, ok_stdout(None, result="Done"), ""), (0, ok_stdout({"ok": False}), ""))
    res = runner(ex).run(NodeSpec("n", "p", schema=SCHEMA))
    assert res.ok and res.attempts == 2 and len(res.metrics) == 2


def test_fail_after_retries_reports_last_error():
    ex = Exec((-1, "", "timeout after 5s"), (1, "", "boom"))
    res = runner(ex).run(NodeSpec("n", "p", schema=SCHEMA))
    assert not res.ok and res.attempts == 2 and "exit 1" in res.error


def test_schema_violation_and_is_error():
    ex = Exec((0, ok_stdout({"ok": "yes"}), ""), (0, ok_stdout({"ok": True}, is_error=True, subtype="error_max_turns"), ""))
    res = runner(ex).run(NodeSpec("n", "p", schema=SCHEMA))
    assert not res.ok and "error_max_turns" in res.error


def test_text_node_without_schema():
    ex = Exec((0, ok_stdout(None, result="파일 6개 생성 완료"), ""))
    res = runner(ex).run(NodeSpec("phase2b", "p"))
    assert res.ok and res.output is None and res.text == "파일 6개 생성 완료"


def test_empty_text_is_failure():
    ex = Exec((0, ok_stdout(None, result="  "), ""), (0, ok_stdout(None, result=""), ""))
    assert not runner(ex).run(NodeSpec("n", "p")).ok


def test_stdout_with_noise_lines_uses_last_json_line():
    noisy = "warning: something\n" + ok_stdout({"ok": True})
    res = runner(Exec((0, noisy, ""))).run(NodeSpec("n", "p", schema=SCHEMA))
    assert res.ok


def test_fake_runner_script_and_calls():
    fr = FakeRunner({"phase1": [{"specCreated": True}], "phase2b": ["완료"],
                     "phase2c": [NodeResult(ok=False, error="x", attempts=2)]})
    assert fr.run(NodeSpec("phase1", "p")).output == {"specCreated": True}
    assert fr.run(NodeSpec("phase2b", "p")).text == "완료"
    assert not fr.run(NodeSpec("phase2c", "p")).ok
    assert [c.name for c in fr.calls] == ["phase1", "phase2b", "phase2c"]
    try:
        fr.run(NodeSpec("unknown", "p"))
    except AssertionError as e:
        assert "unknown" in str(e)
    else:
        raise AssertionError("스크립트 없는 노드는 실패해야 함")
    fr.assert_drained()                                   # 스크립트 항목 전부 소비됨


def test_fake_runner_assert_drained():
    fr = FakeRunner({"a": ["x", "y"]})
    fr.run(NodeSpec("a", "p"))
    with pytest.raises(AssertionError, match="a"):
        fr.assert_drained()
    fr.run(NodeSpec("a", "p"))
    fr.assert_drained()


# ── I6 / Minor: 비정상 종료·비정형 stdout ─────────────────────────────

def test_nonzero_exit_reports_stdout_result_when_stderr_empty():
    err_json = json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True,
                           "result": "Credit balance is too low"})
    ex = Exec((1, err_json, ""), (1, "plain failure text", ""))
    res = runner(ex).run(NodeSpec("n", "p"))
    first = res.metrics[0]
    assert first["returncode"] == 1
    assert "plain failure text" in res.error            # 마지막 시도: stderr 비면 stdout 앞부분
    ex2 = Exec((1, err_json, ""), (1, err_json, "some stderr"))
    res2 = runner(ex2).run(NodeSpec("n", "p"))
    assert "Credit balance is too low" in res2.error and "error_during_execution" in res2.error
    assert "some stderr" in res2.error


def test_non_dict_json_stdout_is_failure_not_crash():
    ex = Exec((0, "[1, 2]", ""), (0, json.dumps("str"), ""))
    res = runner(ex).run(NodeSpec("n", "p"))
    assert not res.ok and res.attempts == 2


def test_non_str_result_is_guarded():
    ex = Exec((0, ok_stdout(None, result=123), ""), (0, ok_stdout(None, result=None), ""))
    res = runner(ex).run(NodeSpec("n", "p"))
    assert not res.ok and res.attempts == 2


# ── S1 폴백: structured_output 없이 result 텍스트에 JSON ──────────────

def test_structured_fallback_from_fenced_json():
    text = "도구 목록입니다.\n```json\n{\"ok\": true}\n```\n"
    res = runner(Exec((0, ok_stdout(None, result=text), ""))).run(NodeSpec("n", "p", schema=SCHEMA))
    assert res.ok and res.output == {"ok": True} and res.metrics[0]["structured_fallback"] is True


def test_structured_fallback_from_bare_json_text():
    res = runner(Exec((0, ok_stdout(None, result='{"ok": false}'), ""))).run(NodeSpec("n", "p", schema=SCHEMA))
    assert res.ok and res.output == {"ok": False}


def test_structured_fallback_requires_schema_match():
    bad = "```json\n{\"ok\": \"yes\"}\n```"
    ex = Exec((0, ok_stdout(None, result=bad), ""), (0, ok_stdout(None, result="Done"), ""))
    res = runner(ex).run(NodeSpec("n", "p", schema=SCHEMA))
    assert not res.ok and "structured_output 없음" in res.error
    assert all(not m.get("structured_fallback") for m in res.metrics)


def test_structured_output_present_is_not_fallback():
    res = runner(Exec((0, ok_stdout({"ok": True}), ""))).run(NodeSpec("n", "p", schema=SCHEMA))
    assert res.ok and not res.metrics[0].get("structured_fallback")


# ── C1: 타임아웃 시 프로세스 트리 종료 (실제 하위 프로세스) ─────────────

_CHILD = """
import subprocess, sys, time
gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], stdout=sys.stdout, stderr=sys.stderr)
open(sys.argv[1], "w").write(str(gc.pid))
sys.stdout.write("partial"); sys.stdout.flush()
time.sleep(30)
"""


def test_default_exec_timeout_kills_grandchild_holding_stdout(tmp_path):
    script, pidfile = tmp_path / "child.py", tmp_path / "gc.pid"
    script.write_text(_CHILD, encoding="utf-8")
    t0 = time.monotonic()
    rc, out, err = default_exec([sys.executable, str(script), str(pidfile)], "", tmp_path, 2)
    elapsed = time.monotonic() - t0
    assert rc == -1 and "timeout after 2s" in err
    assert elapsed < 15, f"타임아웃 후 {elapsed:.1f}s — 손자 프로세스가 파이프를 붙잡음"
    gc_pid = int(pidfile.read_text())
    for _ in range(50):
        if not pid_alive(gc_pid):
            break
        time.sleep(0.1)
    assert not pid_alive(gc_pid), "손자 프로세스가 고아로 남음"


def test_default_exec_utf8_bytes_roundtrip(tmp_path):
    echo = "import sys; d = sys.stdin.buffer.read(); sys.stdout.buffer.write(d); sys.stderr.buffer.write('오류'.encode())"
    rc, out, err = default_exec([sys.executable, "-c", echo], "한글\n둘째줄", tmp_path, 30)
    assert (rc, out, err) == (0, "한글\n둘째줄", "오류")   # LF가 CRLF로 바뀌지 않음


def test_default_exec_spawn_failure_is_result_not_exception(tmp_path):
    rc, out, err = default_exec([str(tmp_path / "no-such-claude.exe"), "-p"], "x", tmp_path, 5)
    assert rc == -1 and out == "" and err.startswith("spawn 실패")
