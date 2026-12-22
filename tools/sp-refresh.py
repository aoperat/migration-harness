#!/usr/bin/env python3
"""
sp-refresh.py — SP 본문 캐시 관리 도구

워크플로 (mcp__mssql 친화):
    1) Claude가 `--list --tobe-id SIB016` 실행 → 캐시 미완료 SP 목록 + sp_helptext SQL 을 JSON 으로 받음
    2) Claude가 mcp__mssql__execute_sql 로 각 SP의 sp_helptext 실행, 결과를 임시 파일에 저장
    3) Claude가 `--save SIB016 조회 --content-file <임시파일>` 실행 → 캐시 디렉토리에 복사 + DB 메타 갱신

사용법:
    python tools/sp-refresh.py --list                        # 전체 캐시 미완료
    python tools/sp-refresh.py --list --tobe-id SIB016       # 특정 페이지만
    python tools/sp-refresh.py --list --all                  # 캐시 유무 무관 전체
    python tools/sp-refresh.py --save SIB016 조회 --content-file body.sql
    python tools/sp-refresh.py --save SIB016 조회 --stdin    # stdin에서 본문 읽기
"""

from __future__ import annotations
import argparse
import io
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
CACHE_ROOT = REPO_ROOT / "state" / "sp-cache"


def open_db(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise SystemExit(f"DB가 존재하지 않습니다: {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def cmd_list(args) -> int:
    conn = open_db(Path(args.db))
    cur = conn.cursor()

    sql = (
        "SELECT tobe_id, sp_role, sp_name, db_name, cache_file, last_cached_at "
        "FROM page_sp_mapping"
    )
    params: list[str] = []
    where: list[str] = []
    if args.tobe_id:
        where.append("tobe_id = ?")
        params.append(args.tobe_id)
    if not args.all_rows:
        where.append("(cache_file IS NULL OR last_cached_at IS NULL)")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY tobe_id, sp_role"

    rows = cur.execute(sql, params).fetchall()

    items: list[dict] = []
    for r in rows:
        sp_name = r["sp_name"]
        # sp_helptext 인자는 따옴표로 감쌈, '..' 안 '를 ''로 이스케이프
        sp_name_lit = sp_name.replace("'", "''")
        items.append(
            {
                "tobe_id": r["tobe_id"],
                "sp_role": r["sp_role"],
                "sp_name": sp_name,
                "db_name": r["db_name"],
                "cache_file": r["cache_file"],
                "last_cached_at": r["last_cached_at"],
                "helptext_sql": f"EXEC sp_helptext N'{sp_name_lit}';",
                "cache_path": str(
                    (CACHE_ROOT / r["tobe_id"] / f"{r['sp_role']}.sql").relative_to(
                        REPO_ROOT
                    )
                ).replace("\\", "/"),
            }
        )

    payload = {
        "count": len(items),
        "filter": {
            "tobe_id": args.tobe_id,
            "include_cached": bool(args.all_rows),
        },
        "items": items,
    }
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    conn.close()
    return 0


def _decode_mcp_json(content: str) -> str:
    """mcp__mssql 결과 텍스트가 JSON 형태이면 SP 본문(definition)을 자동 추출.

    수용 형태:
      1) {"result": "[{\"definition\": \"...\"}]"}   (외부 wrapper + 내부 JSON 문자열)
      2) [{"definition": "..."}]                       (내부 JSON 만)
      3) 일반 텍스트                                    (그대로 반환)
    """
    s = content.strip()
    # case 1: 외부 wrapper
    if s.startswith("{"):
        try:
            outer = json.loads(s)
            inner = outer.get("result")
            if isinstance(inner, str):
                s = inner.strip()
        except json.JSONDecodeError:
            pass
    # case 2: array of dicts
    if s.startswith("["):
        try:
            arr = json.loads(s)
            if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                for k in ("definition", "text", "body"):
                    if arr[0].get(k):
                        return arr[0][k]
        except json.JSONDecodeError:
            pass
    return content


def cmd_save(args) -> int:
    if not args.content_file and not args.stdin:
        raise SystemExit("--content-file PATH 또는 --stdin 중 하나가 필요합니다.")

    conn = open_db(Path(args.db))
    cur = conn.cursor()
    row = cur.execute(
        "SELECT sp_name FROM page_sp_mapping WHERE tobe_id = ? AND sp_role = ?",
        (args.tobe_id, args.sp_role),
    ).fetchone()
    if not row:
        # 가용 sp_role 목록 안내
        roles = [
            r[0]
            for r in cur.execute(
                "SELECT sp_role FROM page_sp_mapping WHERE tobe_id = ? ORDER BY sp_role",
                (args.tobe_id,),
            ).fetchall()
        ]
        print(
            f"[error] {args.tobe_id} / sp_role='{args.sp_role}' 가 page_sp_mapping 에 없습니다.",
            file=sys.stderr,
        )
        if roles:
            print(
                f"        가용 sp_role: {', '.join(roles)}",
                file=sys.stderr,
            )
        else:
            print(
                f"        해당 tobe_id({args.tobe_id}) 자체가 등록되어 있지 않습니다. scan-page-sp-tables.py 를 먼저 실행하세요.",
                file=sys.stderr,
            )
        conn.close()
        return 1

    if args.content_file:
        content_path = Path(args.content_file)
        if not content_path.exists():
            print(f"[error] content-file 이 없습니다: {content_path}", file=sys.stderr)
            conn.close()
            return 1
        content = content_path.read_text(encoding="utf-8", errors="replace")
    else:
        content = sys.stdin.read()

    # mcp__mssql 결과(JSON wrapper) 자동 디코드
    content = _decode_mcp_json(content)

    if not content.strip():
        print("[error] 빈 본문은 저장하지 않습니다.", file=sys.stderr)
        conn.close()
        return 1

    cache_dir = CACHE_ROOT / args.tobe_id
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{args.sp_role}.sql"
    cache_path.write_text(content, encoding="utf-8")

    rel_cache = str(cache_path.relative_to(REPO_ROOT)).replace("\\", "/")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cur.execute(
        """
        UPDATE page_sp_mapping
           SET cache_file = ?, last_cached_at = ?
         WHERE tobe_id = ? AND sp_role = ?
        """,
        (rel_cache, now, args.tobe_id, args.sp_role),
    )
    conn.commit()
    conn.close()

    print(f"[save] {args.tobe_id} / {args.sp_role} → {rel_cache} ({len(content)} bytes)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))
    sub = parser.add_subparsers(dest="mode", required=False)

    # 모드 1: --list (no subcommand, flag 기반으로도 가능)
    parser.add_argument("--list", action="store_true", dest="list_mode")
    parser.add_argument("--tobe-id", help="--list 대상 TOBE_ID 필터")
    parser.add_argument(
        "--all",
        action="store_true",
        dest="all_rows",
        help="--list 시 캐시된 항목도 포함",
    )

    # 모드 2: --save TOBE_ID SP_ROLE
    parser.add_argument("--save", nargs=2, metavar=("TOBE_ID", "SP_ROLE"))
    parser.add_argument("--content-file", help="--save 본문 파일 경로")
    parser.add_argument("--stdin", action="store_true", help="--save 본문을 stdin에서")

    args = parser.parse_args()

    if args.save:
        args.tobe_id, args.sp_role = args.save
        return cmd_save(args)
    if args.list_mode:
        return cmd_list(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
