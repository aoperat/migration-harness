#!/usr/bin/env python3
"""
scan-page-sp-tables.py — TOBE Repository.cs 자동 파싱 → page_sp_mapping 채움

지원하는 SP 호출 패턴:
    1) 단일 호출      _dapRepo.GetProc<Dto>("db", "[db].[SP]", paramVal)
                      _dapRepo.ExcuteProc("db", "[db].[SP]", paramVal)
    2) 그리드 저장    _dapRepo.GridSaveExcuteListTranProc(
                          conStr: "db",
                          InsertProcName: "[db].[SP]" or null,
                          UpdateProcName: ...,
                          DeleteProcName: ...,
                          ...)

사용법:
    python tools/scan-page-sp-tables.py                 # 전체 스캔 + DB 갱신
    python tools/scan-page-sp-tables.py --dry-run       # DB 변경 없이 출력만
    python tools/scan-page-sp-tables.py --only SIB016   # 특정 TOBE_ID만
    python tools/scan-page-sp-tables.py --tobe-root C:\\path\\to\\TOBE
"""

from __future__ import annotations
import argparse
import io
import re
import sqlite3
import sys
from pathlib import Path
from typing import Iterator

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
CONFIG_MD_CANDIDATES = [
    REPO_ROOT / ".claude" / "commands" / "migrate-asis" / "config.md",
    REPO_ROOT.parent / "ACME.AI2026" / ".claude" / "commands" / "migrate-asis" / "config.md",
]


def resolve_tobe_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    for cfg in CONFIG_MD_CANDIDATES:
        if not cfg.exists():
            continue
        for line in cfg.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\|\s*TOBE_ROOT\s*\|\s*(.+?)\s*\|", line)
            if m:
                return Path(m.group(1).strip()).resolve()
    raise SystemExit(
        "TOBE_ROOT 를 결정할 수 없습니다. --tobe-root 로 지정하거나 config.md 를 확인하세요."
    )


# ── 정규식 ─────────────────────────────────────────────────

# SP 이름은 두 형식 모두 허용:
#   bracket: [appdb1].[차세대_..._조회]
#   dotted : appdb1.차세대_..._조회         (괄호 포함 가능, 종료 문자는 " 뿐)
_SP_NAME_PAT = (
    r"\[[^\]]+\]\.\[[^\]]+\]"        # bracket
    r"|"
    r"[A-Za-z]\w*\.[^\"]+"           # dotted
)

SINGLE_CALL_RE = re.compile(
    r"_dapRepo\.(GetProc(?:<[^>]+>)?|ExcuteProc|ExecuteProc)\s*\(\s*"
    r'\$?@?"([^"]+)"\s*,\s*'
    r'\$?@?"(' + _SP_NAME_PAT + r')"'
)

GRID_SAVE_BLOCK_RE = re.compile(
    r"_dapRepo\.GridSaveExcuteListTranProc\s*\((.*?)\)\s*;",
    re.DOTALL,
)
GRID_SAVE_ARG_RE = re.compile(
    r"(InsertProcName|UpdateProcName|DeleteProcName)\s*:\s*"
    r'\$?@?"(' + _SP_NAME_PAT + r')"'
)

METHOD_RE = re.compile(
    r"^\s*(?:public|private|protected|internal)\s+(?:async\s+)?[\w<>,\s\?]+?\s+(\w+)\s*\(",
    re.MULTILINE,
)

SP_BRACKET_RE = re.compile(r"\[([^\]]+)\]\.\[([^\]]+)\]")
SP_DOTTED_RE = re.compile(r"^[A-Za-z]\w*\.(.+)$")


def extract_sp_role(sp_name: str) -> str:
    """SP 이름의 마지막 한글 토큰(+ 뒤따르는 숫자 토큰)을 sp_role 로 추출.

    bracket / dotted 두 표기 모두 지원:
      [appdb1].[..._조회]            → 조회
      appdb1.차세대_..._조회         → 조회
      [..._저장_01]                   → 저장_01
      appdb1.차세대_..._교과과정등록(원)_조회 → 조회
    """
    m = SP_BRACKET_RE.search(sp_name)
    if m:
        inner = m.group(2)
    else:
        m2 = SP_DOTTED_RE.match(sp_name)
        inner = m2.group(1) if m2 else sp_name
    tokens = inner.split("_")
    if not tokens:
        return inner
    idx = len(tokens) - 1
    while idx > 0 and tokens[idx].isdigit():
        idx -= 1
    return "_".join(tokens[idx:])


def parse_repository(path: Path) -> Iterator[dict]:
    """Repository.cs 파일에서 SP 호출을 추출."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    method_positions: list[tuple[int, str]] = [
        (m.start(), m.group(1)) for m in METHOD_RE.finditer(text)
    ]

    def method_at(pos: int) -> str:
        name = ""
        for p, n in method_positions:
            if p > pos:
                break
            name = n
        return name

    # Pattern 1
    for m in SINGLE_CALL_RE.finditer(text):
        call = m.group(1)
        db = m.group(2)
        sp = m.group(3)
        yield {
            "sp_name": sp,
            "db_name": db,
            "call_type": call.split("<")[0],
            "method_name": method_at(m.start()),
            "sp_role": extract_sp_role(sp),
        }

    # Pattern 2
    for block_m in GRID_SAVE_BLOCK_RE.finditer(text):
        block = block_m.group(1)
        method = method_at(block_m.start())
        # conStr 추출 (없으면 appdb1 기본)
        cm = re.search(r'conStr\s*:\s*"([^"]+)"', block)
        db = cm.group(1) if cm else "appdb1"
        for arg_m in GRID_SAVE_ARG_RE.finditer(block):
            kind = arg_m.group(1)
            sp = arg_m.group(2)
            op_prefix = kind.replace("ProcName", "").lower()  # insert/update/delete
            yield {
                "sp_name": sp,
                "db_name": db,
                "call_type": "GridSaveExcuteListTranProc",
                "method_name": method,
                "sp_role": f"{op_prefix}:{extract_sp_role(sp)}",
            }


def tobe_id_from_filename(path: Path) -> str:
    """SIB016Repository.cs → SIB016, SLB001_04Repository.cs → SLB001_04"""
    stem = path.stem
    return stem[: -len("Repository")] if stem.endswith("Repository") else stem


# ── 메인 ───────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tobe-root", help="TOBE_ROOT 경로 (생략 시 config.md 자동)")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--dry-run", action="store_true", help="DB 변경 없이 출력만")
    parser.add_argument("--only", help="특정 TOBE_ID 만 처리 (예: SIB016)")
    parser.add_argument("--quiet", action="store_true", help="진행률 출력 최소화")
    args = parser.parse_args()

    tobe_root = resolve_tobe_root(args.tobe_root)
    if not tobe_root.exists():
        raise SystemExit(f"TOBE_ROOT 가 존재하지 않습니다: {tobe_root}")

    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"DB가 존재하지 않습니다: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()
    valid_tobe_ids = {row[0] for row in cur.execute("SELECT tobe_id FROM tracker")}

    files = [
        f
        for f in tobe_root.rglob("*Repository.cs")
        if "Repositories" in f.parts
    ]

    total = len(files)
    print(f"[scan] TOBE_ROOT = {tobe_root}")
    print(f"[scan] Repository.cs {total}개, tracker tobe_id {len(valid_tobe_ids)}건")

    rows_to_insert: list[tuple] = []
    skipped_no_tracker: set[str] = set()
    processed: set[str] = set()

    for i, f in enumerate(files, 1):
        tobe_id = tobe_id_from_filename(f)
        if args.only and tobe_id != args.only:
            continue
        if tobe_id not in valid_tobe_ids:
            skipped_no_tracker.add(tobe_id)
            continue
        try:
            sps = list(parse_repository(f))
        except Exception as e:
            print(f"  [warn] {f.name} 파싱 실패: {e}", file=sys.stderr)
            continue
        if not sps:
            continue
        processed.add(tobe_id)
        try:
            rel = str(f.relative_to(tobe_root)).replace("\\", "/")
        except ValueError:
            rel = str(f).replace("\\", "/")

        # 같은 (tobe_id, sp_role) 중복 방지 — 출현 순서대로 _2, _3 suffix
        seen_roles: dict[str, int] = {}
        for sp in sps:
            base_role = sp["sp_role"]
            cnt = seen_roles.get(base_role, 0) + 1
            seen_roles[base_role] = cnt
            role = base_role if cnt == 1 else f"{base_role}#{cnt}"
            rows_to_insert.append(
                (
                    tobe_id,
                    role,
                    sp["sp_name"],
                    sp["db_name"],
                    sp["call_type"],
                    rel,
                    sp["method_name"],
                )
            )

        if not args.quiet and i % 200 == 0:
            print(f"  [scan] {i}/{total} 진행 중...")

    print(f"[scan] 처리된 TOBE_ID {len(processed)}개, SP 호출 {len(rows_to_insert)}건")
    if skipped_no_tracker:
        print(f"[scan] tracker 미등록 skip: {len(skipped_no_tracker)}개")
        if not args.quiet:
            preview = sorted(skipped_no_tracker)[:15]
            for sk in preview:
                print(f"        - {sk}")
            if len(skipped_no_tracker) > len(preview):
                print(f"        ... (+{len(skipped_no_tracker)-len(preview)}개 더)")

    if args.dry_run:
        print("\n[dry-run] DB 변경 없이 종료. 샘플 (최대 30):")
        for r in rows_to_insert[:30]:
            print(f"  {r[0]:10} {r[1]:30} {r[2]}")
        conn.close()
        return 0

    cur.executemany(
        """
        INSERT INTO page_sp_mapping
            (tobe_id, sp_role, sp_name, db_name, call_type, repository_file, method_name)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(tobe_id, sp_role) DO UPDATE SET
            sp_name         = excluded.sp_name,
            db_name         = excluded.db_name,
            call_type       = excluded.call_type,
            repository_file = excluded.repository_file,
            method_name     = excluded.method_name
        """,
        rows_to_insert,
    )
    conn.commit()
    print(f"[scan] page_sp_mapping upsert 완료 ({len(rows_to_insert)}건)")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
