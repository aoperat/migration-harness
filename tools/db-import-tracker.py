#!/usr/bin/env python3
"""
db-import-tracker.py — progress-tracker.md → tracker 테이블 import

소스 구조 (13컬럼):
    | TOBE_ID | ASIS_ID | 메뉴명 | 완료 일시 |
    | Phase1 | Phase2a | Phase2b | Phase2c | Phase3 |
    | Scan | 빌드 | Playwright | Step6 등록 |

Scan 컬럼 파싱:
    - "✅ 29/34"       → scan_pass=29, scan_fail=0,  scan_total=34
    - "⚠️ 27/34 (FAIL 7)" → scan_pass=27, scan_fail=7,  scan_total=34
    - "❓"             → scan_pass=NULL, scan_fail=NULL, scan_total=NULL
    - "⏭"             → 동일 처리

사용법:
    python tools/db-import-tracker.py [--source PATH] [--db PATH] [--dry-run]
"""

from __future__ import annotations
import argparse
import io
import re
import sqlite3
import sys
from pathlib import Path

# Windows cp949 환경에서도 UTF-8 출력 강제
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
DEFAULT_SOURCE_CANDIDATES = [
    REPO_ROOT.parent / "ACME.AI2026" / "specs" / "progress-tracker.md",
    REPO_ROOT / "specs" / "progress-tracker.md",
]


def resolve_default_source() -> Path:
    for p in DEFAULT_SOURCE_CANDIDATES:
        if p.exists():
            return p
    return DEFAULT_SOURCE_CANDIDATES[0]


SCAN_RE = re.compile(r"(?:✅|⚠️)\s*(\d+)\s*/\s*(\d+)(?:\s*\(FAIL\s*(\d+)\))?")


def parse_scan_cell(cell: str) -> tuple[int | None, int | None, int | None]:
    """
    Scan 셀을 (pass, fail, total)로 분해.
    - "✅ 29/34": (29, 0, 34)
    - "⚠️ 27/34 (FAIL 7)": (27, 7, 34)
    - "❓", "⏭", "": (None, None, None)
    """
    if not cell:
        return None, None, None
    cell = cell.strip()
    m = SCAN_RE.search(cell)
    if not m:
        return None, None, None
    p = int(m.group(1))
    t = int(m.group(2))
    f = int(m.group(3)) if m.group(3) else (t - p)
    return p, f, t


def parse_tracker(md_path: Path) -> list[dict]:
    """
    Markdown 표 데이터 행을 dict 리스트로.
    헤더(`TOBE_ID`)와 구분 행(`|---|`)은 건너뜀.
    """
    rows: list[dict] = []
    header_seen = False
    with md_path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            line = raw.rstrip("\n").rstrip()
            if not line.startswith("|"):
                continue
            # 구분 행
            if re.match(r"^\|[\s\-:|]+\|?\s*$", line):
                continue
            # 셀 분리 — 끝의 | 가 없을 수도 있으니 안전하게
            inner = line.strip()
            if inner.startswith("|"):
                inner = inner[1:]
            if inner.endswith("|"):
                inner = inner[:-1]
            cells = [c.strip() for c in inner.split("|")]
            if len(cells) < 13:
                # 컬럼 부족 — 헤더 형태가 아니라 데이터 행이라면 손상으로 간주
                continue

            # 헤더 식별: 'TOBE_ID' 또는 한글 헤더
            if cells[0] in ("TOBE_ID", "tobe_id"):
                header_seen = True
                continue

            # 헤더를 한 번도 못 봤거나, 첫 셀이 ID 형식이 아니면 건너뜀
            if not header_seen:
                continue
            if not re.match(r"^[A-Z][A-Z0-9_]+$", cells[0]):
                continue

            scan_pass, scan_fail, scan_total = parse_scan_cell(cells[9])
            rows.append({
                "tobe_id":      cells[0],
                "asis_id":      cells[1],
                "menu_name":    cells[2] or None,
                "completed_at": cells[3] or None,
                "phase1":       cells[4] or "⏭",
                "phase2a":      cells[5] or "⏭",
                "phase2b":      cells[6] or "⏭",
                "phase2c":      cells[7] or "⏭",
                "phase3":       cells[8] or "⏭",
                "scan_pass":    scan_pass,
                "scan_fail":    scan_fail,
                "scan_total":   scan_total,
                "build":        cells[10] or "⏭",
                "playwright":   cells[11] or "⏭",
                "register":     cells[12] or "⏭",
                "_line": line_no,
            })
    return rows


INSERT_SQL = """
INSERT INTO tracker
    (tobe_id, asis_id, menu_name, completed_at,
     phase1, phase2a, phase2b, phase2c, phase3,
     scan_pass, scan_fail, scan_total,
     build, playwright, register)
VALUES
    (:tobe_id, :asis_id, :menu_name, :completed_at,
     :phase1, :phase2a, :phase2b, :phase2c, :phase3,
     :scan_pass, :scan_fail, :scan_total,
     :build, :playwright, :register)
ON CONFLICT(tobe_id) DO UPDATE SET
    asis_id       = excluded.asis_id,
    menu_name     = excluded.menu_name,
    completed_at  = excluded.completed_at,
    phase1=excluded.phase1, phase2a=excluded.phase2a, phase2b=excluded.phase2b,
    phase2c=excluded.phase2c, phase3=excluded.phase3,
    scan_pass=excluded.scan_pass, scan_fail=excluded.scan_fail, scan_total=excluded.scan_total,
    build=excluded.build, playwright=excluded.playwright, register=excluded.register
"""


def import_to_db(rows, db_path: Path) -> tuple[int, int]:
    if not db_path.exists():
        sys.exit(f"오류: DB 없음 — {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    cur = conn.cursor()
    ok, skip = 0, 0
    for r in rows:
        try:
            cur.execute(INSERT_SQL, {k: v for k, v in r.items() if not k.startswith("_")})
            ok += 1
        except sqlite3.Error as e:
            print(f"  ⚠️ SKIP line {r['_line']} ({r['tobe_id']}): {e}")
            skip += 1
    conn.commit()
    conn.close()
    return ok, skip


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    source = args.source or resolve_default_source()
    if not source.exists():
        sys.exit(f"오류: 소스 없음 — {source}")

    print("╔══════════════════════════════════════════╗")
    print("  tracker import")
    print("╚══════════════════════════════════════════╝")
    print(f"\n소스: {source}\nDB:   {args.db}\n모드: {'DRY-RUN' if args.dry_run else 'WRITE'}\n")

    rows = parse_tracker(source)
    print(f"파싱 완료: {len(rows)}건")

    if not rows:
        sys.exit("⚠️ 행 0건")

    print(f"\n샘플 (처음 3건):")
    for r in rows[:3]:
        scan = f"{r['scan_pass']}/{r['scan_total']}" if r['scan_total'] is not None else "—"
        print(f"  [{r['_line']:>3}] {r['tobe_id']:<15} asis={r['asis_id']:<15} done={r['completed_at']} scan={scan}")

    print(f"\n샘플 (마지막 3건):")
    for r in rows[-3:]:
        scan = f"{r['scan_pass']}/{r['scan_total']}" if r['scan_total'] is not None else "—"
        print(f"  [{r['_line']:>3}] {r['tobe_id']:<15} asis={r['asis_id']:<15} done={r['completed_at']} scan={scan}")

    if args.dry_run:
        print("\n[DRY-RUN] DB 쓰기 생략.")
        return

    ok, skip = import_to_db(rows, args.db)
    print(f"\n결과: affected={ok}, skipped={skip}")

    conn = sqlite3.connect(str(args.db))
    total = conn.execute("SELECT COUNT(*) FROM tracker").fetchone()[0]
    submodules = conn.execute(
        "SELECT submodule, COUNT(*) FROM tracker GROUP BY submodule ORDER BY 2 DESC"
    ).fetchall()
    print(f"\nDB tracker 총 행 수: {total}")
    print(f"\n서브모듈별 분포:")
    for sm, cnt in submodules:
        print(f"  {sm}: {cnt}건")

    print(f"\n샘플 SELECT (SIB010, SIB012, VJA006):")
    for tid in ("SIB010", "SIB012", "VJA006"):
        row = conn.execute(
            "SELECT tobe_id, asis_id, menu_name, phase3, build, scan_pass, scan_fail "
            "FROM tracker WHERE tobe_id=?", (tid,)
        ).fetchone()
        print(f"  {row}")
    conn.close()


if __name__ == "__main__":
    main()
