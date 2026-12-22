#!/usr/bin/env python3
"""
db-import-column-map.py — column-naming-map.md → column_map 테이블 import

사용법:
    python tools/db-import-column-map.py [--source PATH] [--db PATH] [--dry-run]

기본 경로:
    source = ../ACME.AI2026/.claude/commands/migrate-asis/refs/column-naming-map.md
             (메인 워크트리 우선, 없으면 현 워크트리)
    db     = state/migration.db

검증:
    - import 후 행 수 출력
    - 한글 PRIMARY KEY 중복 시 INSERT OR REPLACE (마지막 값 우선)
    - --dry-run: 파싱만 하고 DB 쓰기 없이 결과 출력
"""

from __future__ import annotations
import argparse
import io
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Iterator

# Windows cp949 환경에서도 UTF-8 출력 강제
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ── 경로 ────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent  # 워크트리 루트

DEFAULT_DB = REPO_ROOT / "state" / "migration.db"

# 메인 워크트리(ACME.AI2026) 또는 현 워크트리(.sqlite-migration) 자동 탐색
DEFAULT_SOURCE_CANDIDATES = [
    REPO_ROOT.parent / "ACME.AI2026" / ".claude" / "commands" / "migrate-asis" / "refs" / "column-naming-map.md",
    REPO_ROOT / ".claude" / "commands" / "migrate-asis" / "refs" / "column-naming-map.md",
]


def resolve_default_source() -> Path:
    for p in DEFAULT_SOURCE_CANDIDATES:
        if p.exists():
            return p
    return DEFAULT_SOURCE_CANDIDATES[0]


# ── 파싱 ────────────────────────────────────────────────────

TABLE_ROW_RE = re.compile(
    r"^\|\s*(?P<korean>[^|]+?)\s*"
    r"\|\s*(?P<dto>[^|]+?)\s*"
    r"\|\s*(?P<ts>[^|]+?)\s*"
    r"\|\s*(?P<note>[^|]*?)\s*\|\s*$"
)

SEPARATOR_RE = re.compile(r"^\|[\s\-:]+\|.*$")


def parse_column_map(md_path: Path) -> Iterator[dict]:
    """
    Markdown에서 column 매핑 행만 추출.
    헤더(`| 한글 | DTO | TS | 비고 |`)와 구분 행(`|------|...|`)은 건너뛴다.
    `## 도메인별 접두사 가이드` 이후는 본문이 아닌 가이드라 무시.
    """
    in_table = False
    skip_after = False

    with md_path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            line = raw.rstrip("\n")

            # 헤더 체크: 표 영역 종료 트리거
            if line.startswith("## "):
                if "고정 매핑" in line:
                    in_table = True
                    continue
                else:
                    # 다른 ## 섹션 진입 → 표 영역 종료
                    in_table = False
                    skip_after = True
                    continue

            if not in_table:
                continue

            # 구분 행 (|---|---|)
            if SEPARATOR_RE.match(line):
                continue

            m = TABLE_ROW_RE.match(line)
            if not m:
                continue

            korean = m.group("korean").strip()
            dto = m.group("dto").strip()
            ts = m.group("ts").strip()
            note = m.group("note").strip()

            # 헤더 행 식별
            if korean == "한글" or korean.startswith("한글"):
                continue

            # 빈 한글은 스킵
            if not korean:
                continue

            yield {
                "korean": korean,
                "dto_name": dto if dto else None,
                "ts_name": ts if ts else None,
                "english": ts if ts else (dto.lower() if dto else None),
                "note": note if note else None,
                "category": "common",  # 현재 파일은 모두 공용 매핑
                "_line": line_no,
            }


# ── DB 쓰기 ────────────────────────────────────────────────

INSERT_SQL = """
INSERT INTO column_map (korean, english, dto_name, ts_name, category, note)
VALUES (:korean, :english, :dto_name, :ts_name, :category, :note)
ON CONFLICT(korean) DO UPDATE SET
    english   = excluded.english,
    dto_name  = excluded.dto_name,
    ts_name   = excluded.ts_name,
    category  = excluded.category,
    note      = excluded.note
"""


def import_to_db(rows: list[dict], db_path: Path) -> tuple[int, int]:
    """
    DB에 행 import. 기존 행은 UPSERT (한글 PRIMARY KEY 기준).
    Return: (inserted+updated, skipped)
    """
    if not db_path.exists():
        sys.exit(f"오류: DB 파일 없음 — {db_path}\n먼저 bash tools/db-init.sh 실행")

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    cursor = conn.cursor()

    affected = 0
    skipped = 0
    for row in rows:
        try:
            cursor.execute(INSERT_SQL, {k: v for k, v in row.items() if not k.startswith("_")})
            affected += 1
        except sqlite3.Error as e:
            print(f"  ⚠️ SKIP line {row.get('_line', '?')} ({row.get('korean', '?')}): {e}")
            skipped += 1

    conn.commit()
    conn.close()
    return affected, skipped


# ── 메인 ───────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=None, help="column-naming-map.md 경로")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="대상 SQLite DB 경로")
    parser.add_argument("--dry-run", action="store_true", help="DB 쓰기 없이 파싱 결과만 출력")
    args = parser.parse_args()

    source = args.source or resolve_default_source()
    if not source.exists():
        sys.exit(f"오류: 소스 파일 없음 — {source}")

    print(f"╔══════════════════════════════════════════╗")
    print(f"  column_map import")
    print(f"╚══════════════════════════════════════════╝")
    print(f"")
    print(f"소스: {source}")
    print(f"DB:   {args.db}")
    print(f"모드: {'DRY-RUN (DB 미변경)' if args.dry_run else 'WRITE'}")
    print(f"")

    rows = list(parse_column_map(source))
    print(f"파싱 완료: {len(rows)}건")

    if not rows:
        sys.exit("⚠️ 파싱된 행이 0건입니다. 소스 파일 구조 확인 필요.")

    # 미리보기 (처음 5건)
    print(f"\n샘플 (처음 5건):")
    for r in rows[:5]:
        print(f"  [{r['_line']:>3}] {r['korean']:<15} → DTO={r['dto_name']:<15} TS={r['ts_name']:<15} note={r['note'] or ''}")

    # 중복 한글 검출
    seen = {}
    dups = []
    for r in rows:
        if r["korean"] in seen:
            dups.append((r["korean"], seen[r["korean"]], r["_line"]))
        else:
            seen[r["korean"]] = r["_line"]
    if dups:
        print(f"\n⚠️ 중복 한글 PRIMARY KEY (마지막 값으로 UPSERT):")
        for kor, first, last in dups:
            print(f"  {kor}: line {first} → line {last}")

    if args.dry_run:
        print(f"\n[DRY-RUN] DB 쓰기 생략. 실제 import 하려면 --dry-run 제거 후 재실행.")
        return

    affected, skipped = import_to_db(rows, args.db)
    print(f"\n결과: affected={affected}, skipped={skipped}")

    # 검증 SELECT
    conn = sqlite3.connect(str(args.db))
    total = conn.execute("SELECT COUNT(*) FROM column_map").fetchone()[0]
    print(f"DB column_map 총 행 수: {total}")
    print(f"\n샘플 SELECT (학년도, 학기, 사번):")
    for kor in ("학년도", "학기", "사번"):
        row = conn.execute("SELECT korean, english, dto_name, ts_name FROM column_map WHERE korean=?", (kor,)).fetchone()
        if row:
            print(f"  {row[0]:<10} → english={row[1]:<10} dto={row[2]:<10} ts={row[3]}")
        else:
            print(f"  {kor}: NOT FOUND")
    conn.close()


if __name__ == "__main__":
    main()
