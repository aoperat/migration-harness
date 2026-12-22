"""BASE_ID 단위 실행 잠금 — 같은 부모 서브페이지 동시 실행 시 SP 명명 충돌(TJA011) 방지."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path


class LockBusy(RuntimeError):
    def __init__(self, info: dict) -> None:
        self.info = info
        super().__init__(f"이미 실행 중: {info}")


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


FRESH_LOCK_S = 10      # 빈/손상 잠금이 이보다 새것이면 "생성 중"으로 보고 busy 처리


def _read_info(path: Path) -> dict | None:
    """잠금 내용. 비었거나 손상됐으면 None (FileNotFoundError는 호출자에게)."""
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return info if isinstance(info, dict) else None


def _holder_alive(path: Path, info: dict | None) -> bool:
    """잠금 보유자가 살아 있다고 봐야 하는가. 빈/손상 + 최근 생성은 쓰기 도중일 수 있으므로 살아 있음으로 본다."""
    if info is None:
        return time.time() - path.stat().st_mtime < FRESH_LOCK_S
    try:
        if float(info.get("expires", 0)) > time.time():   # TTL 잠금(CLI lock acquire) — pid 가 이미 죽어도 만료 전까지 유효
            return True
    except (TypeError, ValueError):
        pass
    try:
        return pid_alive(int(info.get("pid", -1)))
    except (TypeError, ValueError):
        return False


def _reclaim(path: Path) -> None:
    """죽은 잠금 회수. 다른 프로세스가 동시에 회수·재생성해도 남의 새 잠금을 지우지 않도록 원자 이동 후 재확인."""
    try:
        info = _read_info(path)
        if _holder_alive(path, info):
            raise LockBusy(info or {"path": str(path), "state": "생성 중(빈/손상 잠금)"})
        stale = path.with_suffix(f".stale.{os.getpid()}")
        os.replace(path, stale)
    except FileNotFoundError:
        return                                   # 이미 누가 회수함 — 재시도
    except PermissionError:
        return                                   # Windows: 다른 프로세스가 읽는 중이라 이동 불가 — 재시도
    try:
        moved = _read_info(stale)
        if _holder_alive(stale, moved):          # 읽은 뒤 바뀐(살아 있는) 잠금을 옮겼다 → 되돌리고 busy
            try:
                os.link(stale, path)
            except FileExistsError:
                pass
            raise LockBusy(moved or {"path": str(path), "state": "생성 중(빈/손상 잠금)"})
    finally:
        stale.unlink(missing_ok=True)


def acquire(lock_dir: Path, base_id: str, tobe_id: str, ttl_s: float | None = None) -> Path:
    """잠금 파일은 내용(JSON)을 가진 임시파일을 os.link로 원자 생성 — 빈 잠금이 보이는 순간이 없다."""
    lock_dir = Path(lock_dir)
    lock_dir.mkdir(parents=True, exist_ok=True)
    path = lock_dir / f"{base_id}.lock"
    data = {"pid": os.getpid(), "tobe_id": tobe_id,
            "started": datetime.now().isoformat(timespec="seconds")}
    if ttl_s:
        data["expires"] = time.time() + ttl_s
    payload = json.dumps(data, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=lock_dir, prefix=f"{base_id}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        for _ in range(3):
            try:
                os.link(tmp, path)
                return path
            except FileExistsError:
                _reclaim(path)                   # 살아 있으면 LockBusy, 죽었으면 회수 후 재시도
        raise LockBusy({"path": str(path)})
    finally:
        os.unlink(tmp)


def release(path: Path, tobe_id: str | None = None) -> None:
    """기본: 자기 pid 의 잠금만 해제. tobe_id 지정 시: pid 무관하게 같은 tobe_id 의 잠금을 해제(별 프로세스 release)."""
    path = Path(path)
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(info, dict):
        return
    if (tobe_id is not None and info.get("tobe_id") == tobe_id) or (tobe_id is None and info.get("pid") == os.getpid()):
        path.unlink(missing_ok=True)
