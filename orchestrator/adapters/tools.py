"""저장소 tools/*.py · *.sh 를 서브프로세스로 돌리고 요약줄(`KEY: a=1 b=2` 또는 `KEY a=1`)·JSON stdout 을 읽는다.

요약줄은 ANSI 제거 후 마지막 매치만 쓴다(scan.sh 처럼 색이 섞인 출력 대비 — verify-fix-core 집계 오판 재발 방지).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .mutex import file_mutex
from .textparse import strip_ansi

# dotnet build 를 부르는 도구 — 병렬 실행끼리 obj 잠금 충돌이 나지 않게 한 번에 하나씩 (GC-079)
_BUILD_TOOLS = {"cs-compile-check.sh"}


def tools_python() -> str:
    """저장소 도구용 python. 환경변수 ORCH_TOOLS_PYTHON → PATH 의 python → 현재 인터프리터."""
    return os.environ.get("ORCH_TOOLS_PYTHON") or shutil.which("python") or sys.executable


# Windows CreateProcess 는 PATH 보다 System32 를 먼저 탐색 — 맨 "bash" 는 WSL 스텁(System32\bash.exe)으로 풀려 전부 실패한다
_WSL_STUB = re.compile(r"[\\/](system32|sysnative|syswow64)[\\/]bash\.exe$", re.I)
NO_BASH = r"Git Bash 없음 — ORCH_BASH 환경변수로 Git bash.exe 경로를 지정 (WSL System32\bash.exe 는 사용 불가)"


def _git_bash_candidates() -> list[Path]:
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), r"C:\Program Files",
             os.environ.get("ProgramFiles(x86)")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(str(Path(local) / "Programs"))
    out: list[Path] = []
    for r in roots:
        if not r:
            continue
        for rel in (("Git", "bin", "bash.exe"), ("Git", "usr", "bin", "bash.exe")):
            c = Path(r, *rel)
            if c not in out:
                out.append(c)
    return out


def bash_exe() -> str | None:
    """`.sh` 실행용 bash. ORCH_BASH → PATH 의 bash(WSL 스텁이면 거부) → Git 설치 후보. 없으면 None."""
    env = os.environ.get("ORCH_BASH")
    if env:
        return env
    w = shutil.which("bash")
    if w and not _WSL_STUB.search(w):
        return w
    for c in _git_bash_candidates():
        if c.is_file():
            return str(c)
    return None


@dataclass
class ToolResult:
    ran: bool
    returncode: int = -1
    stdout: str = ""
    stderr: str = ""
    json: dict | None = None
    summary: dict | None = None
    error: str = ""
    cmd: list[str] = field(default_factory=list)


def parse_summary(text: str, key: str) -> dict | None:
    """`KEY: a=1 b=x` / `KEY a=1 b=x` 의 마지막 줄을 dict 로. 키 뒤 콜론은 선택, 키 접두 일치(KEY2)는 제외."""
    pat = re.compile(rf"^{re.escape(key)}(?::|[ \t]|$)[ \t]*(.*)$", re.M)
    hits = pat.findall(strip_ansi(text))
    if not hits:
        return None
    out: dict = {}
    for pair in hits[-1].split():
        k, sep, v = pair.partition("=")
        if not sep:
            continue
        out[k] = int(v) if re.fullmatch(r"-?\d+", v) else v
    return out


def _first_json(text: str) -> dict | None:
    for line in strip_ansi(text).splitlines():
        s = line.strip()
        if s.startswith("{"):
            try:
                obj = json.loads(s)
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                continue
    return None


def run_tool(args: list[str], cwd: Path, summary_key: str | None, timeout_s: int,
             json_stdout: bool = False, bash: bool = False,
             python_exe: str | None = None) -> ToolResult:
    """args[0] 은 스크립트 경로(.py → python -I -X utf8, .sh → Git bash). 존재하지 않으면 ran=False.

    -I 는 PYTHONIOENCODING 을 무시하므로(-E 포함) 파이프 stdout 이 cp949 가 된다 — -X utf8 로 강제(reconfigure 없는 도구 보호)."""
    script = Path(args[0])
    if not script.is_file():
        return ToolResult(False, error=f"도구 없음: {script}", cmd=list(args))
    if bash or script.suffix == ".sh":
        exe = bash_exe()
        if not exe:
            return ToolResult(False, error=NO_BASH, cmd=list(args))
        # 역슬래시 경로(C:\…\scan.sh)를 주면 스크립트 안 `dirname "$0"` 상대경로가 `C:\c\…` 로 어긋나 python 보조 검사
        # (cs-catch·tsx-style·sp-checker)가 통째로 SKIP 된다(VCJ003 LG 실행: scan pass 63 vs JS 87). 슬래시로 넘긴다.
        cmd = [exe, script.as_posix()] + list(args[1:])
    else:
        cmd = [python_exe or tools_python(), "-I", "-X", "utf8", str(script)] + list(args[1:])
    # MSYS_NO_PATHCONV 는 orchestrator 자신을 Git Bash 에서 띄울 때 `/GEFF/…` 인자 보호용이다. 자식 bash 스크립트에
    # 그대로 물려주면 스크립트 안의 네이티브 exe(sqlite3 등)에 `/c/…` 경로가 변환 없이 전달돼 "unable to open database"
    # 로 깨진다(VCJ003 실측: db-render-views·db-dump 실패). 자식에는 넘기지 않는다.
    env = {k: v for k, v in os.environ.items() if k != "MSYS_NO_PATHCONV"}
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        if script.name in _BUILD_TOOLS:
            with file_mutex():
                p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, timeout=timeout_s, env=env)
        else:
            p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, timeout=timeout_s, env=env)
    except subprocess.TimeoutExpired:
        return ToolResult(False, error=f"timeout {timeout_s}s", cmd=cmd)
    except OSError as e:
        return ToolResult(False, error=f"spawn 실패: {e}", cmd=cmd)
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return ToolResult(True, p.returncode, out, err,
                      json=_first_json(out) if json_stdout else None,
                      summary=parse_summary(out, summary_key) if summary_key else None, cmd=cmd)
