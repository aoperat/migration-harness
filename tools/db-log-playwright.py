#!/usr/bin/env python3
"""
db-log-playwright.py — playwright-results/ 스크린샷 파일명에서 tobe_id를 추출해
playwright_runs 테이블에 기록한다.

파일명 규칙: {TOBE_ID}-{suffix}.png  예: SIB006-final.png
사용법:
    # 디렉토리 스캔 (기존 스크린샷 전체 import)
    python tools/db-log-playwright.py [--results-dir PATH] [--dry-run]

    # 단건 기록 (Step7 자동 기록 연동)
    python tools/db-log-playwright.py --tobe-id SIB006 --result pass --screenshot PATH
"""
from __future__ import annotations
import argparse
import io
import re
import sqlite3
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
DEFAULT_RESULTS_DIR = REPO_ROOT / "playwright-results" / "TOBE"

TOBE_ID_RE = re.compile(r"^([A-Z]{2,4}\d{3}(?:_\d{2})?)", re.IGNORECASE)

SQL_INSERT = """
INSERT INTO playwright_runs (tobe_id, test_name, result, screenshot_path)
VALUES (:tobe_id, :test_name, :result, :screenshot_path)
"""


def scan_results_dir(results_dir: Path, dry_run: bool, db_path: str) -> None:
    png_files = sorted(results_dir.glob("*.png"))
    if not png_files:
        print(f"스크린샷 없음: {results_dir}")
        return

    records = []
    for p in png_files:
        m = TOBE_ID_RE.match(p.stem)
        if not m:
            print(f"[SKIP] tobe_id 추출 불가: {p.name}")
            continue
        tobe_id = m.group(1).upper()
        suffix = p.stem[len(m.group(1)):].lstrip("-") or "final"
        result = "fail" if "fail" in p.stem.lower() else "pass"
        records.append(dict(
            tobe_id=tobe_id,
            test_name=suffix,
            result=result,
            screenshot_path=str(p.relative_to(REPO_ROOT)),
        ))
        if dry_run:
            print(f"[DRY] {tobe_id:12} {result:5} {p.name}")

    if dry_run:
        print(f"\n총 {len(records)}건 (dry-run)")
        return

    try:
        con = sqlite3.connect(db_path)
        with con:
            con.executemany(SQL_INSERT, records)
        count = con.execute("SELECT COUNT(*) FROM playwright_runs").fetchone()[0]
        con.close()
        print(f"playwright_runs: {count}건 저장 완료 (이번 추가: {len(records)}건)")
    except sqlite3.OperationalError as e:
        print(f"ERROR: 데이터베이스 접근 실패: {e}", file=sys.stderr)
        sys.exit(1)
    except sqlite3.DatabaseError as e:
        print(f"ERROR: 데이터베이스 오류: {e}", file=sys.stderr)
        sys.exit(1)


def single_record(args: argparse.Namespace) -> None:
    """Step7에서 단건 기록 시 사용"""
    rec = dict(
        tobe_id=args.tobe_id.upper(),
        test_name=args.test_name or "step7",
        result=args.result,
        screenshot_path=args.screenshot or "",
    )
    if args.dry_run:
        print(f"[DRY] {rec}")
        return
    try:
        con = sqlite3.connect(args.db)
        with con:
            con.execute(SQL_INSERT, rec)
        con.close()
        print(f"playwright_runs: {rec['tobe_id']} {rec['result']} 기록 완료")
    except sqlite3.OperationalError as e:
        print(f"ERROR: 데이터베이스 접근 실패: {e}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="playwright-results/ 스크린샷 → playwright_runs 테이블 기록"
    )
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR))
    ap.add_argument("--dry-run", action="store_true")
    # 단건 기록 옵션 (Step7 연동)
    ap.add_argument("--tobe-id", help="단건 기록 시 TOBE ID (예: SIB006)")
    ap.add_argument("--result", choices=["pass", "fail", "skip"],
                    help="단건 기록 시 결과")
    ap.add_argument("--screenshot", help="단건 기록 시 스크린샷 경로 (옵션)")
    ap.add_argument("--test-name", help="단건 기록 시 테스트명 (기본: step7)")
    args = ap.parse_args()

    if args.tobe_id:
        if not args.result:
            ap.error("--tobe-id 사용 시 --result 필수")
        single_record(args)
    else:
        scan_results_dir(Path(args.results_dir), args.dry_run, args.db)


if __name__ == "__main__":
    main()
