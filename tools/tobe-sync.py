"""TOBE 저장소 최신 받기 (받기 전용 — 커밋·push 는 절대 하지 않는다).

내가 만든 산출물(미추적 파일)이 작업자 push 와 같은 경로라 pull 이 막히는 문제를 자동으로 푼다.
  1. VPN lease 확보 → git fetch
  2. 추적 파일에 로컬 수정이 있으면 중단 (손대지 않음)
  3. 미추적 파일 중 upstream 에 같은 경로로 이미 들어온 것만 고른다 (작업자가 아직 안 올린 파일은 그대로 둠)
  4. 그 파일들의 생성 원본 스냅샷이 없으면 먼저 뜬다 (state/baselines — baseline-capture.py)
  5. 골라낸 파일 삭제 → git merge --ff-only (로컬 커밋이 있어 fast-forward 불가면 중단)
  6. 이번에 받은 변경과 관련된 스냅샷 페이지를 worker-diff.py 로 대조
  7. VPN lease 해제

사용:
  python tools/tobe-sync.py            # 실행
  python tools/tobe-sync.py --dry-run  # 무엇을 지우고 받을지 보기만
  python tools/tobe-sync.py --no-diff  # 대조 생략
소스트리: 도구 > 옵션 > 사용자 지정 작업 → 실행할 스크립트 `{이 저장소}\\tools\\tobe-sync.cmd`, "전체 출력 보기" 체크
        (매개변수 비움 = 실행 / `--dry-run` = 미리보기). 대조 결과: state/worker-diffs/SUMMARY.md
"""
from __future__ import annotations

import argparse
import re
import shutil
from datetime import datetime
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_diff_common as W  # noqa: E402

VPN = W.HERE / "vpn" / "vpn-guard.ps1"
OWNER = "tobe-sync"


def vpn(cmd: str):
    if not VPN.exists():
        return
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(VPN), cmd, "-Owner", OWNER]
    p = subprocess.run(args, capture_output=True)
    last = p.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
    print(f"  VPN {cmd}: {last[0]}")


def py(script: str, *args: str) -> int:
    return subprocess.run([sys.executable, str(W.HERE / script), *args]).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-diff", action="store_true")
    a = ap.parse_args()
    root = W.tobe_root()
    print(f"TOBE: {root}")
    vpn("acquire")
    try:
        print("▶ fetch")
        W.git(root, "fetch", "origin", "--prune")
        branch = W.git(root, "branch", "--show-current").strip()
        ref = W.upstream(root)
        behind = int(W.git(root, "rev-list", "--count", f"HEAD..{ref}").strip() or 0)
        ahead = int(W.git(root, "rev-list", "--count", f"{ref}..HEAD").strip() or 0)
        print(f"  {branch} ↔ {ref}: 받을 커밋 {behind} / 로컬 커밋 {ahead}")
        if ahead:
            sys.exit(f"❌ 로컬에만 있는 커밋 {ahead}개 — 받기 전용 도구라 손대지 않습니다. 소스트리에서 직접 확인하세요.")

        dirty = [l for l in W.git(root, "status", "--porcelain", "--untracked-files=no").splitlines() if l.strip()]
        if dirty:
            print("❌ 추적 파일에 로컬 수정이 있어 중단합니다 (커밋·되돌리기는 직접):")
            for l in dirty[:20]:
                print("   " + l)
            sys.exit(1)

        untracked = W.git(root, "ls-files", "--others", "--exclude-standard").splitlines()
        collide = [p for p in untracked if p and W.show(root, ref, p) is not None]
        keep = len(untracked) - len(collide)
        print(f"  미추적 {len(untracked)}개 중 작업자가 올린 같은 경로 {len(collide)}개 → 지우고 받음 / 나머지 {keep}개 유지")

        # 원격본과 바이트까지 같은 파일(이미지 등 — 작업자가 올린 것과 동일)은 지워도 잃는 게 없다 → 스냅샷 대상에서 뺀다.
        # 2026-11-12: 페이지가 아닌 이미지 8개가 '스냅샷 확인 실패' 로 전체 동기화를 막은 사례.
        def _same_as_remote(path: str) -> bool:
            try:
                return W.git(root, "hash-object", path).strip() == W.git(root, "rev-parse", f"{ref}:{path}").strip()
            except Exception:  # noqa: BLE001
                return False
        differ = [p for p in collide if not _same_as_remote(p)]
        if len(differ) != len(collide):
            print(f"  그중 원격과 내용이 같은 {len(collide) - len(differ)}개는 스냅샷 없이 교체")

        # 페이지가 아닌 파일(이미지 등)은 baseline-capture 대상이 아니다 → 스냅샷 대신 백업 복사 후 교체.
        # 2026-11-17: 작업자가 바꾼 geff_img_card_gaein_bongyo.png 를 페이지로 오인해 '스냅샷 확인 실패' 로 막힌 사례.
        page_re = re.compile(r"^[A-Z]{3}\d{3}(_\d{2})?$")
        non_page = [p for p in differ if not page_re.match(W.page_of(os.path.basename(p)))]
        differ = [p for p in differ if p not in non_page]
        if non_page:
            bdir = W.HERE.parent / "state" / "tobe-sync-backup" / datetime.now().strftime("%Y%m%d-%H%M%S")
            print(f"  페이지가 아닌 다른 내용 파일 {len(non_page)}개 → 백업 후 교체: {bdir}")
            for p in non_page:
                print(f"   {'(dry) ' if a.dry_run else ''}백업 {p}")
                if not a.dry_run:
                    dst = bdir / p
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(root / p, dst)

        pages = sorted({W.page_of(os.path.basename(p)) for p in differ})
        need = []
        for pg in pages:
            man = W.load_manifest(pg)
            mine = [p for p in differ if W.page_of(os.path.basename(p)) == pg]
            if not man or any(p not in man["files"] for p in mine):
                need.append(pg)
        if need:
            print(f"▶ 원본 스냅샷 없음 → 지우기 전에 뜸: {', '.join(need)}")
            if not a.dry_run and py("baseline-capture.py", *need) != 0:
                sys.exit("❌ 스냅샷 실패 — 아무것도 지우지 않았습니다")
            if not a.dry_run:
                missing = [pg for pg in need if not W.load_manifest(pg)]
                if missing:
                    sys.exit(f"❌ 스냅샷 확인 실패 {missing} — 아무것도 지우지 않았습니다")

        for p in collide:
            print(f"   {'(dry) ' if a.dry_run else ''}삭제 {p}")
            if not a.dry_run:
                (root / p).unlink()
        if a.dry_run:
            print("dry-run 종료 — 실제 변경 없음")
            return

        old = W.git(root, "rev-parse", "HEAD").strip()
        if behind:
            print("▶ merge --ff-only")
            W.git(root, "merge", "--ff-only", ref)
        new = W.git(root, "rev-parse", "HEAD").strip()
        changed = W.git(root, "diff", "--name-only", old, new).splitlines() if old != new else []
        print(f"✅ 최신 받기 완료 {old[:9]} → {new[:9]} (변경 파일 {len(changed)})")

        if not a.no_diff:
            have = {p.name for p in W.BASE_ROOT.glob("*") if (p / "manifest.json").exists()}
            touched = sorted(({W.page_of(os.path.basename(p)) for p in changed} | set(pages)) & have)
            if touched:
                print(f"▶ 작업자 수정 대조: {', '.join(touched)}")
                py("worker-diff.py", *touched)
            else:
                print("  대조할 스냅샷 페이지 변경 없음")
    finally:
        vpn("release")


if __name__ == "__main__":
    main()
