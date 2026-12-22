#!/usr/bin/env python3
"""
db-import-popup-registry.py — popup-registry.md → popup_registry + popup_asis_mapping import

소스 구조 (4가지 표 유형):
    Type A  — §3,§4,§7-1,§10: | componentCode | 화면명 | searchParams | onClose | 비고/ASIS원본 |
    Type A2 — §5 GEFF/GENA:   | componentCode | 경로  | 화면명     | searchParams | onClose |
    Type B  — §4 sub:         | componentCode | appCode | 화면명 | 비고 |
    Type C  — §6 매핑:        | ASIS 파일 | ASIS 경로 | TOBE componentCode | TOBE appCode | 호출컨트롤 |

사용법:
    python tools/db-import-popup-registry.py [--source PATH] [--db PATH] [--dry-run]
"""

from __future__ import annotations
import argparse
import io
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Iterator

# Windows cp949 환경에서도 UTF-8 출력 강제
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


# ── 정규식 ─────────────────────────────────────────────────

SECTION_RE = re.compile(r"^##\s+\d+(\.\d+|-\d+)?\.?\s+.*?(?:appCode:\s*[\"`]([^\"`]+)[\"`])?.*$")
SECTION_APP_RE = re.compile(r"appCode:\s*[\"`]([^\"`]+)[\"`]")
SEPARATOR_RE = re.compile(r"^\|[\s\-:|]+\|$")
TABLE_ROW_RE = re.compile(r"^\|(.+)\|\s*$")


def split_row(line: str) -> list[str]:
    """| a | b | c |  → ['a', 'b', 'c']"""
    m = TABLE_ROW_RE.match(line.rstrip())
    if not m:
        return []
    return [c.strip() for c in m.group(1).split("|")]


def strip_code_marks(s: str) -> str:
    """ `Foo` → Foo, "Bar" → Bar"""
    return s.strip().strip("`\"'")


def parse_search_params(s: str) -> str | None:
    """`a`, `b`, `c` → JSON 배열 문자열. 빈 셀이면 None."""
    s = s.strip()
    if not s or s == "—" or s == "-":
        return None
    # `백틱` 둘러싼 키 추출
    keys = re.findall(r"`([^`]+)`", s)
    if not keys:
        # 백틱 없으면 콤마로 분리
        keys = [t.strip() for t in s.split(",") if t.strip()]
    return json.dumps(keys, ensure_ascii=False) if keys else None


# ── 파싱 ────────────────────────────────────────────────────

def classify_header(headers: list[str]) -> str | None:
    """헤더 셀 리스트를 보고 표 유형을 식별"""
    hset = [h.lower() for h in headers]
    joined = " | ".join(hset)

    if "asis 팝업 파일" in joined or ("asis 파일" in joined and "tobe componentcode" in joined):
        return "C"  # ASIS → TOBE 매핑
    if "componentcode" in hset[0] and "appcode" in joined and "화면명" in joined:
        return "B"  # 4컬럼: componentCode | appCode | 화면명 | 비고
    if "componentcode" in hset[0] and "경로" in hset[1:] and "화면명" in joined:
        return "A2"  # 5컬럼: componentCode | 경로 | 화면명 | searchParams | onClose
    if "componentcode" in hset[0] and "화면명" in joined and "searchparams" in joined.replace(" ", ""):
        return "A"  # 5컬럼: componentCode | 화면명 | searchParams | onClose | 비고/ASIS원본
    return None


def parse_popup_registry(md_path: Path) -> tuple[list[dict], list[dict]]:
    """
    Markdown 전체를 줄단위로 순회하며 표를 식별, type별로 변환.
    Return: (registry_rows, asis_mapping_rows)
    """
    registry_rows: list[dict] = []
    mapping_rows: list[dict] = []

    current_app_code: str | None = None
    current_path: str | None = None
    current_table_type: str | None = None
    current_headers: list[str] | None = None

    with md_path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            line = raw.rstrip("\n")

            # 섹션 헤더에서 app_code 갱신
            if line.startswith("## ") or line.startswith("### "):
                m = SECTION_APP_RE.search(line)
                if m:
                    current_app_code = m.group(1)
                # 새 섹션 진입 시 테이블 상태 초기화
                current_table_type = None
                current_headers = None
                current_path = None
                continue

            # 경로 라인 (예: "경로: `apps/system/src/pages/common/pop/`")
            if line.strip().startswith("경로:"):
                m = re.search(r"`([^`]+)`", line)
                if m:
                    current_path = m.group(1)
                continue

            # 표 영역
            if not line.startswith("|"):
                # 빈 줄 또는 일반 텍스트 → 표 영역 종료
                if current_headers:
                    current_table_type = None
                    current_headers = None
                continue

            # 구분 행 (|---|---|)
            if SEPARATOR_RE.match(line.strip()):
                continue

            cells = split_row(line)
            if not cells:
                continue

            # 첫 행이 헤더인지 판단
            if current_headers is None:
                # 헤더 후보
                current_headers = cells
                current_table_type = classify_header(cells)
                continue

            # 데이터 행
            if current_table_type is None:
                continue

            if current_table_type == "C":
                # | ASIS 파일 | ASIS 경로 | TOBE componentCode | TOBE appCode | 호출 컨트롤 |
                if len(cells) < 5:
                    continue
                mapping_rows.append({
                    "asis_file": strip_code_marks(cells[0]),
                    "asis_path": strip_code_marks(cells[1]) or None,
                    "tobe_component": strip_code_marks(cells[2]),
                    "tobe_app_code": strip_code_marks(cells[3]),
                    "control_type": strip_code_marks(cells[4]) or None,
                    "_line": line_no,
                })
                continue

            if current_table_type == "B":
                # | componentCode | appCode | 화면명 | 비고 |
                if len(cells) < 4:
                    continue
                registry_rows.append({
                    "tobe_component": strip_code_marks(cells[0]),
                    "tobe_app_code": strip_code_marks(cells[1]),
                    "description": cells[2] or None,
                    "tobe_path": None,
                    "control_type": None,
                    "search_params": None,
                    "return_fields": None,
                    "note": cells[3] or None,
                    "_line": line_no,
                })
                continue

            if current_table_type == "A2":
                # | componentCode | 경로 | 화면명 | searchParams | onClose |
                if len(cells) < 5:
                    continue
                registry_rows.append({
                    "tobe_component": strip_code_marks(cells[0]),
                    "tobe_app_code": current_app_code or "unknown",
                    "description": cells[2] or None,
                    "tobe_path": strip_code_marks(cells[1]) or None,
                    "control_type": None,
                    "search_params": parse_search_params(cells[3]),
                    "return_fields": parse_search_params(cells[4]),
                    "note": None,
                    "_line": line_no,
                })
                continue

            if current_table_type == "A":
                # | componentCode | 화면명 | searchParams | onClose | 비고/ASIS원본 |
                if len(cells) < 5:
                    continue
                registry_rows.append({
                    "tobe_component": strip_code_marks(cells[0]),
                    "tobe_app_code": current_app_code or "unknown",
                    "description": cells[1] or None,
                    "tobe_path": current_path,
                    "control_type": None,
                    "search_params": parse_search_params(cells[2]),
                    "return_fields": parse_search_params(cells[3]),
                    "note": cells[4] or None,
                    "_line": line_no,
                })
                continue

    return registry_rows, mapping_rows


# ── DB 쓰기 ────────────────────────────────────────────────

REG_INSERT_SQL = """
INSERT INTO popup_registry
    (tobe_component, tobe_app_code, description, tobe_path,
     control_type, search_params, return_fields, note)
VALUES
    (:tobe_component, :tobe_app_code, :description, :tobe_path,
     :control_type, :search_params, :return_fields, :note)
ON CONFLICT(tobe_component, tobe_app_code) DO UPDATE SET
    description     = COALESCE(excluded.description,   description),
    tobe_path       = COALESCE(excluded.tobe_path,     tobe_path),
    control_type    = COALESCE(excluded.control_type,  control_type),
    search_params   = COALESCE(excluded.search_params, search_params),
    return_fields   = COALESCE(excluded.return_fields, return_fields),
    note            = COALESCE(excluded.note,          note)
"""

MAP_INSERT_SQL = """
INSERT INTO popup_asis_mapping
    (asis_file, asis_path, tobe_component, tobe_app_code, control_type)
VALUES
    (:asis_file, :asis_path, :tobe_component, :tobe_app_code, :control_type)
ON CONFLICT(asis_file) DO UPDATE SET
    asis_path        = excluded.asis_path,
    tobe_component   = excluded.tobe_component,
    tobe_app_code    = excluded.tobe_app_code,
    control_type     = excluded.control_type
"""


def import_to_db(reg_rows, map_rows, db_path: Path):
    if not db_path.exists():
        sys.exit(f"오류: DB 없음 — {db_path}\n먼저 bash tools/db-init.sh 실행")
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=OFF;")  # mapping이 registry보다 먼저 import될 수 있음 — 임시 해제
    cur = conn.cursor()

    reg_ok, reg_skip = 0, 0
    for r in reg_rows:
        try:
            cur.execute(REG_INSERT_SQL, {k: v for k, v in r.items() if not k.startswith("_")})
            reg_ok += 1
        except sqlite3.Error as e:
            print(f"  ⚠️ registry SKIP line {r['_line']} ({r['tobe_component']}): {e}")
            reg_skip += 1

    map_ok, map_skip = 0, 0
    for r in map_rows:
        try:
            cur.execute(MAP_INSERT_SQL, {k: v for k, v in r.items() if not k.startswith("_")})
            map_ok += 1
        except sqlite3.Error as e:
            print(f"  ⚠️ mapping SKIP line {r['_line']} ({r['asis_file']}): {e}")
            map_skip += 1

    conn.commit()
    conn.close()
    return (reg_ok, reg_skip), (map_ok, map_skip)


# ── 메인 ───────────────────────────────────────────────────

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
    print("  popup_registry + popup_asis_mapping import")
    print("╚══════════════════════════════════════════╝")
    print(f"")
    print(f"소스: {source}")
    print(f"DB:   {args.db}")
    print(f"모드: {'DRY-RUN' if args.dry_run else 'WRITE'}")
    print(f"")

    reg_rows, map_rows = parse_popup_registry(source)
    print(f"파싱 완료: registry={len(reg_rows)} / asis_mapping={len(map_rows)}")

    if not reg_rows and not map_rows:
        sys.exit("⚠️ 파싱된 행이 0건입니다.")

    print(f"\n샘플 registry (처음 3건):")
    for r in reg_rows[:3]:
        print(f"  [{r['_line']:>3}] {r['tobe_component']:<30} app={r['tobe_app_code']:<15} desc={(r['description'] or '')[:25]}")
    print(f"\n샘플 mapping (처음 3건):")
    for r in map_rows[:3]:
        print(f"  [{r['_line']:>3}] {r['asis_file']:<35} → {r['tobe_component']}@{r['tobe_app_code']}")

    if args.dry_run:
        print("\n[DRY-RUN] DB 쓰기 생략.")
        return

    (reg_ok, reg_skip), (map_ok, map_skip) = import_to_db(reg_rows, map_rows, args.db)
    print(f"\n결과: registry affected={reg_ok}, skipped={reg_skip}")
    print(f"     mapping  affected={map_ok}, skipped={map_skip}")

    # 검증
    conn = sqlite3.connect(str(args.db))
    total_reg = conn.execute("SELECT COUNT(*) FROM popup_registry").fetchone()[0]
    total_map = conn.execute("SELECT COUNT(*) FROM popup_asis_mapping").fetchone()[0]
    print(f"\nDB popup_registry        총 행 수: {total_reg}")
    print(f"DB popup_asis_mapping    총 행 수: {total_map}")

    print(f"\n샘플 SELECT (SosogSearch / TCPOPSaeob_01 / CPopSosogSearch.aspx):")
    for q, params in [
        ("SELECT tobe_component, tobe_app_code, description, search_params FROM popup_registry WHERE tobe_component=?", ("SosogSearch",)),
        ("SELECT tobe_component, tobe_app_code, description FROM popup_registry WHERE tobe_component=?", ("TCPOPSaeob_01",)),
        ("SELECT asis_file, tobe_component, tobe_app_code, control_type FROM popup_asis_mapping WHERE asis_file=?", ("CPopSosogSearch.aspx",)),
    ]:
        row = conn.execute(q, params).fetchone()
        print(f"  {row}")
    conn.close()


if __name__ == "__main__":
    main()
