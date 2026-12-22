from pathlib import Path

from orchestrator.adapters.tools import ToolResult, parse_summary, run_tool, tools_python


def test_parse_summary_strips_ansi_and_reads_pairs():
    out = "\x1b[0;32mPASS\x1b[0m x\nSIG_RESULT: PASS=3 FAIL=1 CH=1\n"
    assert parse_summary(out, "SIG_RESULT") == {"PASS": 3, "FAIL": 1, "CH": 1}


def test_parse_summary_without_colon():
    out = "x\n\x1b[1mSCAN_SUMMARY\x1b[0m pass=5 fail=0 note=ok\nCS_COMPILE_SUMMARY ran=1 err=0\n"
    assert parse_summary(out, "SCAN_SUMMARY") == {"pass": 5, "fail": 0, "note": "ok"}
    assert parse_summary(out, "CS_COMPILE_SUMMARY") == {"ran": 1, "err": 0}


def test_parse_summary_missing_line_is_none():
    assert parse_summary("no summary here", "SIG_RESULT") is None


def test_parse_summary_last_match_wins():
    assert parse_summary("K: a=1\nK: a=2\n", "K") == {"a": 2}


def test_run_tool_captures_json_and_summary(tmp_path: Path):
    script = tmp_path / "t.py"
    script.write_text('import json,sys\nprint(json.dumps({"a":1}))\nprint("FACTS_RESULT: ok=1 warn=0")\nsys.exit(0)\n',
                      encoding="utf-8")
    r = run_tool([str(script)], cwd=tmp_path, summary_key="FACTS_RESULT", json_stdout=True, timeout_s=30)
    assert isinstance(r, ToolResult) and r.ran and r.returncode == 0
    assert r.json == {"a": 1} and r.summary == {"ok": 1, "warn": 0}


def test_run_tool_missing_script_is_not_ran(tmp_path: Path):
    r = run_tool([str(tmp_path / "nope.py")], cwd=tmp_path, summary_key="X", timeout_s=5)
    assert r.ran is False and "nope.py" in r.error


def test_tools_python_env_override(monkeypatch):
    monkeypatch.setenv("ORCH_TOOLS_PYTHON", "C:/x/python.exe")
    assert tools_python() == "C:/x/python.exe"


# ── C1: bash 경로 해석 (WSL System32\bash.exe 스텁 거부) ──

import os
import shutil

import pytest

from orchestrator.adapters import tools as T


def test_bash_exe_env_override(monkeypatch, tmp_path: Path):
    fake = tmp_path / "bash.exe"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setenv("ORCH_BASH", str(fake))
    assert T.bash_exe() == str(fake)


def test_bash_exe_rejects_system32_stub(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("ORCH_BASH", raising=False)
    monkeypatch.setattr(T.shutil, "which", lambda name: r"C:\WINDOWS\system32\bash.exe")
    git = tmp_path / "Git" / "bin" / "bash.exe"
    git.parent.mkdir(parents=True)
    git.write_text("", encoding="utf-8")
    monkeypatch.setattr(T, "_git_bash_candidates", lambda: [tmp_path / "nope.exe", git])
    assert T.bash_exe() == str(git)


def test_bash_exe_none_when_only_stub(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("ORCH_BASH", raising=False)
    monkeypatch.setattr(T.shutil, "which", lambda name: r"C:\Windows\System32\bash.exe")
    monkeypatch.setattr(T, "_git_bash_candidates", lambda: [tmp_path / "nope.exe"])
    assert T.bash_exe() is None
    sh = tmp_path / "t.sh"
    sh.write_text("echo hi\n", encoding="utf-8")
    r = run_tool([str(sh)], cwd=tmp_path, summary_key=None, timeout_s=5, bash=True)
    assert r.ran is False and "Git Bash 없음" in r.error


def test_bash_exe_accepts_path_bash(monkeypatch):
    monkeypatch.delenv("ORCH_BASH", raising=False)
    monkeypatch.setattr(T.shutil, "which", lambda name: r"C:\Program Files\Git\usr\bin\bash.exe")
    assert T.bash_exe() == r"C:\Program Files\Git\usr\bin\bash.exe"


@pytest.mark.skipif(T.bash_exe() is None if hasattr(T, "bash_exe") else True, reason="Git Bash 없음")
def test_run_tool_really_runs_sh(tmp_path: Path):
    """실제 .sh 실행 — WSL 스텁으로 해석되면 rc=1·summary None 으로 깨진다(C1 재현)."""
    sh = tmp_path / "t.sh"
    sh.write_bytes(b'#!/usr/bin/env bash\necho "noise"\necho "CS_COMPILE_SUMMARY ran=1 err=0"\n')
    r = run_tool([str(sh)], cwd=tmp_path, summary_key="CS_COMPILE_SUMMARY", timeout_s=60, bash=True)
    assert r.ran and r.returncode == 0, (r.returncode, r.stderr)
    assert r.summary == {"ran": 1, "err": 0}


# ── I1: 도구 python 은 -X utf8 (cp949 파이프에서 em-dash·한글 print 크래시 방지) ──

def test_run_tool_python_utf8_without_pythonioencoding(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    script = tmp_path / "u.py"
    script.write_text('print("FAIL [High] 빈 catch — 금지")\nprint("CATCH_RESULT: FAIL=1 CH=1")\n', encoding="utf-8")
    r = run_tool([str(script)], cwd=tmp_path, summary_key="CATCH_RESULT", timeout_s=30)
    assert r.ran and r.returncode == 0, r.stderr
    assert "-X" in r.cmd and "utf8" in r.cmd
    assert r.summary == {"FAIL": 1, "CH": 1}
    assert "빈 catch — 금지" in r.stdout


def test_bash_script_path_is_posix(tmp_path: Path, monkeypatch):
    r"""Git Bash 에 역슬래시 경로를 주면 dirname "$0" 상대경로가 C:\c\… 로 깨진다(VCJ003 실측) — 슬래시로 넘겨야 한다."""
    import orchestrator.adapters.tools as T
    script = tmp_path / "t.sh"
    script.write_text('echo "X_RESULT: ok=1"\n', encoding="utf-8")
    seen = {}

    class P:
        returncode = 0
        stdout = b"X_RESULT: ok=1\n"
        stderr = b""

    def fake_run(cmd, **k):
        seen["cmd"] = cmd
        return P()
    monkeypatch.setattr(T, "bash_exe", lambda: "bash.exe")
    monkeypatch.setattr(T.subprocess, "run", fake_run)
    T.run_tool([str(script)], cwd=tmp_path, summary_key="X_RESULT", timeout_s=5, bash=True)
    assert "\\" not in seen["cmd"][1] and seen["cmd"][1].endswith("/t.sh")
