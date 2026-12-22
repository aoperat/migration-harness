#!/usr/bin/env python3
"""
db-import-known-issues.py — known-issues.md → known_issues 테이블 import

소스 구조:
    각 KI는 `## KI-XXX — 제목` 헤더로 시작.
    본문은 자유 형식 markdown (증상/원인/대처/예방 규칙 등).

추출 전략:
    - ki_no       : 헤더 `## KI-XXX` 에서 추출
    - title       : 헤더 `— 제목` 부분
    - fix_summary : 다음 KI 헤더 직전까지의 본문 전체
    - examples    : 본문에서 `**발생 화면**:` 행 추출 → JSON 배열
    - keywords    : 제목에서 영문 식별자 + 한글 명사 추출
    - category, severity, symptom, root_cause, prevention_rule : NULL (추후 수동 보완)

사용법:
    python tools/db-import-known-issues.py [--source PATH] [--db PATH] [--dry-run]
"""

from __future__ import annotations
import argparse
import io
import json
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
    REPO_ROOT.parent / "ACME.AI2026" / ".claude" / "commands" / "migrate-asis" / "refs" / "known-issues.md",
    REPO_ROOT / ".claude" / "commands" / "migrate-asis" / "refs" / "known-issues.md",
]


def resolve_default_source() -> Path:
    for p in DEFAULT_SOURCE_CANDIDATES:
        if p.exists():
            return p
    return DEFAULT_SOURCE_CANDIDATES[0]


KI_HEADER_RE = re.compile(r"^##\s+(KI-\d+)\s*[—–-]\s*(.+?)\s*$")
EXAMPLE_RE = re.compile(r"\*\*발생\s*화면\*\*\s*[:：]\s*(.+?)(?:\s*\n|$)")
KEYWORD_TOKEN_RE = re.compile(r"`([^`]+)`|([A-Za-z][\w.]*)|([가-힣]+)")


def extract_keywords(title: str, fix_summary: str = "") -> list[str]:
    """제목 + 본문 초반부에서 식별자 키워드 추출"""
    text = title + "\n" + fix_summary[:500]
    seen = set()
    keywords = []
    for m in KEYWORD_TOKEN_RE.finditer(text):
        token = m.group(1) or m.group(2) or m.group(3) or ""
        token = token.strip()
        if len(token) < 2:
            continue
        # 너무 흔한 단어 필터
        if token.lower() in ("the", "and", "for", "with"):
            continue
        if token not in seen:
            seen.add(token)
            keywords.append(token)
        if len(keywords) >= 30:
            break
    return keywords


def parse_known_issues(md_path: Path) -> list[dict]:
    """
    파일을 줄단위로 순회하며 KI 섹션 단위로 분할.
    각 섹션의 본문은 다음 KI 헤더 직전까지.
    """
    items: list[dict] = []
    current: dict | None = None
    body_lines: list[str] = []
    start_line = 0

    def finalize():
        if current is None:
            return
        body = "\n".join(body_lines).strip()
        # 본문에서 발생 화면 추출
        examples = []
        for m in EXAMPLE_RE.finditer(body):
            raw = m.group(1).strip()
            # 'VJD017, SLB003' 또는 'VJD017' 형태 분리
            for tid in re.split(r"[,，·、]", raw):
                tid = tid.strip().strip("`")
                if tid:
                    examples.append(tid)
        current["fix_summary"] = body if body else None
        current["examples"] = json.dumps(examples, ensure_ascii=False) if examples else None
        current["keywords"] = " ".join(extract_keywords(current["title"], body))
        items.append(current)

    with md_path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            m = KI_HEADER_RE.match(line)
            if m:
                finalize()
                current = {
                    "ki_no": m.group(1),
                    "title": m.group(2).strip(),
                    "category": None,
                    "severity": None,
                    "keywords": None,
                    "symptom": None,
                    "root_cause": None,
                    "fix_summary": None,
                    "prevention_rule": None,
                    "related_files": None,
                    "examples": None,
                    "status": "active",
                    "_line": line_no,
                }
                body_lines = []
                start_line = line_no
                continue
            if current is not None:
                # 본문 종료 트리거: 다음 KI 헤더는 위에서 처리됨.
                # 그 외 `## ` 헤더(예: ## 변경 이력)는 KI 영역 종료로 간주
                if line.startswith("## ") and not KI_HEADER_RE.match(line):
                    finalize()
                    current = None
                    body_lines = []
                    continue
                body_lines.append(line)

    # 마지막 KI 마무리
    finalize()
    return items


INSERT_SQL = """
INSERT INTO known_issues
    (ki_no, title, category, severity, keywords,
     symptom, root_cause, fix_summary, prevention_rule,
     related_files, examples, status)
VALUES
    (:ki_no, :title, :category, :severity, :keywords,
     :symptom, :root_cause, :fix_summary, :prevention_rule,
     :related_files, :examples, :status)
ON CONFLICT(ki_no) DO UPDATE SET
    title           = excluded.title,
    keywords        = excluded.keywords,
    fix_summary     = excluded.fix_summary,
    examples        = excluded.examples,
    status          = excluded.status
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
            print(f"  ⚠️ SKIP line {r['_line']} ({r['ki_no']}): {e}")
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
    print("  known_issues import")
    print("╚══════════════════════════════════════════╝")
    print(f"\n소스: {source}\nDB:   {args.db}\n모드: {'DRY-RUN' if args.dry_run else 'WRITE'}\n")

    rows = parse_known_issues(source)
    print(f"파싱 완료: {len(rows)}건")

    if not rows:
        sys.exit("⚠️ 행 0건")

    # 본문 크기 통계
    avg_len = sum(len(r["fix_summary"] or "") for r in rows) / len(rows)
    max_len = max(len(r["fix_summary"] or "") for r in rows)
    print(f"본문 길이: 평균 {avg_len:.0f}자, 최대 {max_len}자")

    print(f"\n샘플 (처음 3건):")
    for r in rows[:3]:
        ex = json.loads(r["examples"]) if r["examples"] else []
        body_preview = (r["fix_summary"] or "")[:50].replace("\n", " ")
        print(f"  [{r['_line']:>4}] {r['ki_no']:<8} {r['title'][:40]:<40} 화면={ex} body='{body_preview}...'")

    print(f"\n샘플 (마지막 3건):")
    for r in rows[-3:]:
        ex = json.loads(r["examples"]) if r["examples"] else []
        body_preview = (r["fix_summary"] or "")[:50].replace("\n", " ")
        print(f"  [{r['_line']:>4}] {r['ki_no']:<8} {r['title'][:40]:<40} 화면={ex} body='{body_preview}...'")

    if args.dry_run:
        print("\n[DRY-RUN] DB 쓰기 생략.")
        return

    ok, skip = import_to_db(rows, args.db)
    print(f"\n결과: affected={ok}, skipped={skip}")

    conn = sqlite3.connect(str(args.db))
    total = conn.execute("SELECT COUNT(*) FROM known_issues").fetchone()[0]
    print(f"\nDB known_issues 총 행 수: {total}")

    print(f"\n샘플 SELECT (KI-001 / KI-045 / 마지막 KI):")
    for q in (
        ("SELECT ki_no, title, examples FROM known_issues WHERE ki_no=?", ("KI-001",)),
        ("SELECT ki_no, title, examples FROM known_issues WHERE ki_no=?", ("KI-045",)),
        ("SELECT ki_no, title FROM known_issues ORDER BY ki_no DESC LIMIT 1", ()),
    ):
        row = conn.execute(q[0], q[1]).fetchone()
        print(f"  {row}")

    print(f"\n키워드 검색 예시 — 'DDLCommCdCtrl':")
    for row in conn.execute(
        "SELECT ki_no, title FROM known_issues WHERE keywords LIKE ? LIMIT 5",
        ("%DDLCommCdCtrl%",)
    ).fetchall():
        print(f"  {row}")
    conn.close()


if __name__ == "__main__":
    main()
