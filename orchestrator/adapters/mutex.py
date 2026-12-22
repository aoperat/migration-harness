"""프로세스 간 파일 뮤텍스 — 같은 TOBE 솔루션을 여러 실행이 동시에 dotnet build 하지 않게 한다 (GC-079).

묶음 병렬 생성(orchestrator.family)·병렬 레인에서 cs-compile-check.sh(업무 csproj 빌드)와 Step 5 빌드(sln)가
겹치면 obj 파일 잠금으로 소스와 무관한 오류(MSB3021·CS2012)가 난다. 잠금은 OS 가 프로세스 종료 시 풀어 주므로
죽은 프로세스가 잠금을 남기지 않는다. 기다려도 못 얻으면(timeout) 잠금 없이 진행한다 — 뮤텍스가 작업을 막지는 않는다.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

from ..config import REPO_ROOT

BUILD_MUTEX = REPO_ROOT / "state" / "locks" / "dotnet-build.mutex"


def _try_lock(f) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def file_mutex(path: Path = BUILD_MUTEX, timeout_s: float = 1800, poll_s: float = 1.0):
    """with file_mutex(): … — 얻었으면 True, 못 얻고 진행하면 False 를 넘긴다."""
    got = False
    f = None
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        f = open(path, "a+b")
        deadline = time.time() + timeout_s
        while True:
            if _try_lock(f):
                got = True
                break
            if time.time() >= deadline:
                break
            time.sleep(poll_s)
    except OSError:
        pass
    try:
        yield got
    finally:
        if f is not None:
            if got:
                _unlock(f)
            f.close()
