"""TOBE 자동 동기화 (GC-060) — preflight 가 DB 확인 직후 호출한다.

왜: 2026-11-04 7건(VFF003·VFF004·WAB001~004)이 TOBE 가 원격보다 2~3 커밋 뒤처진 채 생성됐다. facts 노드는
fetch 후 "N 커밋 뒤처짐 — tobe-sync 권장" 경고만 남기고 받지는 않았다(JS 코어 Step 0 2-1c 와 동일 정책).
뒤처진 채 생성하면 형제 페이지 참조가 낡고, 작업자가 이미 push 한 경로에 또 만들며, Step 5 빌드가
소스와 무관하게 깨진다(새 프로젝트·패키지 참조 → `--no-restore` 에서 NETSDK1004·CS0246, 2026-11-05 실측).

어떻게: tools/tobe-sync.py 를 그대로 실행한다 — 받기 전용. 로컬 커밋·추적 파일 수정이 있으면 도구가 스스로
중단하고, 미추적 산출물은 원격에 같은 경로로 올라온 것만 스냅샷(state/baselines) 후 지우고 ff-only 로 받는다.
받은 커밋이 있으면 `dotnet restore` 를 1회 돌려 이후 `--no-restore` 빌드(cs-compile-check·Step 5)를 보호한다.
실패는 전부 warning 으로만 남기고 진행한다(동기화가 생성을 막지 않는다). 플래그 TOBE_AUTO_SYNC=false 면 생략.

추가 경고: 이번 페이지의 파일이 이미 git 추적 중이면(작업자가 올린 뒤 재생성) Phase 2 가 작업자 수정을
덮어쓰게 되므로 미리 알린다 — 다음 tobe-sync 는 "추적 파일 로컬 수정" 으로 중단된다.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ..adapters.tools import run_tool

SYNC_TIMEOUT_S = 600
RESTORE_TIMEOUT_S = 600
_DONE = re.compile(r"최신 받기 완료 ([0-9a-f]+) → ([0-9a-f]+) \(변경 파일 (\d+)\)")
_BEHIND = re.compile(r"받을 커밋 (\d+) / 로컬 커밋 (\d+)")


def _last_line(text: str) -> str:
    """실패 사유 한 줄 — tobe-sync 는 finally 에서 'VPN release' 를 마지막에 찍으므로 ❌ 줄(+바로 다음 상세 1줄)을
    우선한다. 2026-11-12: 사유가 늘 'VPN release: lease 해제 완료' 로 가려져 60커밋 뒤처짐을 놓친 실사고."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    for i, l in enumerate(lines):
        if l.startswith("❌"):
            nxt = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith(("VPN", "▶", "❌")) else ""
            return f"{l} {nxt}".strip()
    return lines[-1] if lines else ""


def tracked_page_files(tobe_root: Path, tobe_id: str) -> list[str]:
    """이번 페이지 소유 파일 중 git 이 추적하는 것 — 재생성 시 작업자 수정 덮어쓰기 경고용. git 실패면 []."""
    specs = [f"*/{tobe_id}.tsx", f"*/{tobe_id}.ts",
             *(f"*/{tobe_id}{k}.cs" for k in ("Controller", "Service", "Repository", "Dto"))]
    try:
        r = subprocess.run(["git", "-C", str(tobe_root), "ls-files", "--", *specs],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    return [l.strip() for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else []


def dotnet_restore(tobe_root: Path) -> tuple[bool, str]:
    try:
        r = subprocess.run(["dotnet", "restore", "LEGACYSOLUTION2026.sln", "-v:q"], cwd=str(tobe_root),
                           capture_output=True, timeout=RESTORE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    return r.returncode == 0, _last_line(out)


def sync_tobe(deps, state: dict) -> dict:
    """반환: {"tobe_sync": {...}, "warnings": [...]} — preflight 출력에 merge 한다."""
    p = deps.config.paths
    flags = state.get("flags") or {}
    tobe_id = state["args"]["tobe_id"]
    if not flags.get("tobe_auto_sync", True):
        return {"tobe_sync": {"ran": False, "status": "⏭ (플래그)"}}
    if not (p.tobe_root / ".git").exists():
        return {"tobe_sync": {"ran": False, "status": "⏭ (TOBE 가 git 저장소 아님)"}}

    r = run_tool([str(p.workspace_root / "tools" / "tobe-sync.py")], cwd=p.workspace_root,
                 summary_key=None, timeout_s=SYNC_TIMEOUT_S)
    out = (r.stdout or "") + (r.stderr or "")
    warnings: list[str] = []
    info: dict = {"ran": bool(r.ran), "returncode": r.returncode, "log": out[-2000:]}
    m_b = _BEHIND.search(out)
    if m_b:
        info["behind"], info["ahead"] = int(m_b.group(1)), int(m_b.group(2))
    if not r.ran or r.returncode != 0:
        why = r.error or _last_line(out) or f"exit {r.returncode}"
        info["status"] = f"⚠️ 실패 ({why})"
        warnings.append(f"TOBE 자동 동기화 실패 — {why} (뒤처진 채 생성됨, tools/tobe-sync.py 직접 확인)")
    else:
        m = _DONE.search(out)
        pulled = int(m.group(3)) if m and m.group(1) != m.group(2) else 0
        info["pulled_files"] = pulled
        if pulled or info.get("behind"):
            ok, tail = dotnet_restore(p.tobe_root)
            info["restore"] = ok
            if ok:
                info["status"] = f"✅ 받음 {info.get('behind', '?')}커밋·{pulled}파일 · restore ✔"
            else:
                info["status"] = f"✅ 받음 {pulled}파일 · ⚠️ restore 실패"
                warnings.append(f"dotnet restore 실패 — {tail} (Step 5·C# 컴파일이 NETSDK1004 로 깨질 수 있음)")
        else:
            info["status"] = "✅ 이미 최신"

    tracked = tracked_page_files(p.tobe_root, tobe_id)
    if tracked:
        info["tracked"] = tracked
        warnings.append(f"{tobe_id} 파일 {len(tracked)}개가 이미 git 추적 중 — 재생성 시 작업자 수정을 덮어씀 "
                        "(익스포트 후 git checkout 으로 되돌릴 것)")
    return {"tobe_sync": info, "warnings": warnings}
