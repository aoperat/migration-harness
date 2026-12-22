#!/usr/bin/env python3
"""
db-import-view-templates.py — popup-registry.md의 정적 설명문 섹션을 view_templates 테이블로 import

대상 섹션 (popup-registry.md):
    §1  팝업 호출 컨트롤 3종류         → sort_order=10  (표 위)
    §2  팝업 선택 기준표               → sort_order=30  (표 1-A app_code 그룹 뒤)
    §7  팝업 연결 판단 절차            → sort_order=70  (asis_mapping 표 뒤)
    §8  코드 템플릿                    → sort_order=80
    §9  신규 팝업 추가 시 업데이트 규칙 → sort_order=90

표 데이터(§3~§6, §7-1, §10)는 자동 생성이므로 여기서 import 안 함.

view 생성 흐름:
    sort_order 10 → §1 컨트롤 3종류 (정적)
    sort_order 20 → ## A. app_code별 컴포넌트 (자동 생성표)
    sort_order 30 → §2 선택 기준 (정적)
    sort_order 60 → ## B. ASIS→TOBE 매핑 (자동 생성표)
    sort_order 70 → §7 판단 절차 (정적)
    sort_order 80 → §8 코드 템플릿 (정적)
    sort_order 90 → §9 업데이트 규칙 (정적)

사용법:
    python tools/db-import-view-templates.py [--source PATH] [--db PATH] [--dry-run]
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

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
DEFAULT_SOURCE_CANDIDATES = [
    REPO_ROOT.parent / "ACME.AI2026" / ".claude" / "commands" / "migrate-asis" / "refs" / "popup-registry.md",
    REPO_ROOT / ".claude" / "commands" / "migrate-asis" / "refs" / "popup-registry.md",
]


def resolve_default_source() -> Path:
    for p in DEFAULT_SOURCE_CANDIDATES:
        if p.exists():
            return p
    return DEFAULT_SOURCE_CANDIDATES[0]


# popup-registry.md에서 추출할 섹션 정의
# (section_key, sort_order, 시작 헤더 정규식, 종료 헤더 정규식, note)
# 종료 헤더는 그 직전까지 본문에 포함 (헤더 라인은 미포함)
SECTIONS_TO_EXTRACT = [
    ("01_controls_overview", 10,
     r"^## 1\. 팝업 호출 컨트롤 3종류",
     r"^## 2\. 팝업 선택 기준표",
     "팝업 호출 컨트롤 3종류 + 코드 예제"),
    ("02_selection_criteria", 30,
     r"^## 2\. 팝업 선택 기준표",
     r"^## 3\. system 공통 팝업",
     "ASIS 패턴별 TOBE 컨트롤 선택 기준"),
    ("07_decision_procedure", 70,
     r"^## 7\. 팝업 연결 판단 절차",
     r"^## 8\. 코드 템플릿",
     "마이그레이션 시 팝업 연결 절차"),
    ("08_code_templates", 80,
     r"^## 8\. 코드 템플릿",
     r"^## 7-1\. ECFF/ECRE 전용 팝업",
     "CommPopCtrl·ButtonModal 코드 템플릿"),
    ("09_update_rules", 90,
     r"^## 9\. 신규 팝업 추가 시 이 파일 업데이트 규칙",
     r"^## 10\. ECFF/CORP 전용 팝업",
     "신규 팝업 추가 시 갱신 규칙"),
]


def extract_sections(md_path: Path) -> list[dict]:
    """
    각 SECTIONS_TO_EXTRACT 항목에 대해 시작~종료 헤더 사이 본문을 추출.
    """
    text = md_path.read_text(encoding="utf-8")
    lines = text.split("\n")

    results = []
    for section_key, sort_order, start_re, end_re, note in SECTIONS_TO_EXTRACT:
        start_pat = re.compile(start_re)
        end_pat = re.compile(end_re)
        start_idx = None
        end_idx = None
        for i, line in enumerate(lines):
            if start_idx is None and start_pat.match(line):
                start_idx = i
                continue
            if start_idx is not None and end_pat.match(line):
                end_idx = i
                break
        if start_idx is None:
            print(f"  ⚠️ 시작 헤더 못 찾음: {start_re}")
            continue
        if end_idx is None:
            # 시작은 있는데 끝이 없으면 파일 끝까지
            end_idx = len(lines)
            print(f"  ℹ️  종료 헤더 못 찾음, 파일 끝까지 사용: {section_key}")

        content = "\n".join(lines[start_idx:end_idx]).rstrip()
        # 끝의 `---` 구분선 제거
        content = re.sub(r"\n---\s*$", "", content)
        results.append({
            "view_name": "popup-registry",
            "section_key": section_key,
            "sort_order": sort_order,
            "content": content,
            "note": note,
        })
    return results


INSERT_SQL = """
INSERT INTO view_templates (view_name, section_key, sort_order, content, note)
VALUES (:view_name, :section_key, :sort_order, :content, :note)
ON CONFLICT(view_name, section_key) DO UPDATE SET
    sort_order = excluded.sort_order,
    content    = excluded.content,
    note       = excluded.note
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    source = args.source or resolve_default_source()
    if not source.exists():
        sys.exit(f"오류: 소스 없음 — {source}")
    if not args.db.exists():
        sys.exit(f"오류: DB 없음 — {args.db}\n먼저 bash tools/db-init.sh 실행")

    print("╔══════════════════════════════════════════╗")
    print("  view_templates import (popup-registry 정적 섹션)")
    print("╚══════════════════════════════════════════╝")
    print(f"\n소스: {source}\nDB:   {args.db}\n모드: {'DRY-RUN' if args.dry_run else 'WRITE'}\n")

    sections = extract_sections(source)
    print(f"\n추출 완료: {len(sections)}개 섹션\n")

    for s in sections:
        body_preview = s["content"][:60].replace("\n", " ")
        print(f"  [{s['sort_order']:>3}] {s['section_key']:<28} ({len(s['content'])}자) — {body_preview}...")

    if args.dry_run:
        print("\n[DRY-RUN] DB 쓰기 생략.")
        return

    conn = sqlite3.connect(str(args.db))
    conn.execute("PRAGMA journal_mode=WAL;")
    cur = conn.cursor()
    ok = 0
    for s in sections:
        cur.execute(INSERT_SQL, s)
        ok += 1
    conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM view_templates WHERE view_name='popup-registry'").fetchone()[0]
    print(f"\n결과: affected={ok}")
    print(f"DB view_templates(popup-registry) 총 행 수: {total}")
    conn.close()


if __name__ == "__main__":
    main()
