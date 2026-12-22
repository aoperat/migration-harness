#!/usr/bin/env python3
"""
sp.py — 페이지(tobe_id)별 SP/Table 조회 CLI

사용법:
    python tools/sp.py --list SIB016                # SP/Table 목록
    python tools/sp.py --show SIB016 조회           # 캐시된 SP 본문
    python tools/sp.py --show SIB016 조회 --live    # 실시간 조회용 SQL
"""

from __future__ import annotations
import argparse
import io
import sqlite3
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"


def open_db(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise SystemExit(f"DB가 존재하지 않습니다: {db_path}")
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _tracker_info(conn: sqlite3.Connection, tobe_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT tobe_id, asis_id, menu_name FROM tracker WHERE tobe_id = ?",
        (tobe_id,),
    ).fetchone()


def cmd_list(args) -> int:
    conn = open_db(Path(args.db))
    info = _tracker_info(conn, args.tobe_id)
    if not info:
        print(
            f"[error] tracker 에 등록되지 않은 tobe_id: {args.tobe_id}",
            file=sys.stderr,
        )
        return 1

    sps = conn.execute(
        """SELECT sp_role, sp_name, db_name, call_type, method_name, cache_file
             FROM page_sp_mapping
            WHERE tobe_id = ?
            ORDER BY sp_role""",
        (args.tobe_id,),
    ).fetchall()
    tables = conn.execute(
        """SELECT table_name, access_type, via_sp_roles
             FROM page_table_mapping
            WHERE tobe_id = ?
            ORDER BY table_name""",
        (args.tobe_id,),
    ).fetchall()

    title = f"{info['tobe_id']}"
    if info["asis_id"]:
        title += f" (ASIS: {info['asis_id']})"
    if info["menu_name"]:
        title += f" — {info['menu_name']}"
    print(f"# {title}")
    print()

    print(f"## SP ({len(sps)})")
    if not sps:
        print("  (page_sp_mapping 비어있음 — scan-page-sp-tables.py 실행 필요)")
    else:
        for sp in sps:
            cached = "✅" if sp["cache_file"] else "  "
            method = sp["method_name"] or ""
            print(
                f"  {cached} {sp['sp_role']:<14} {sp['call_type']:<28} "
                f"{method:<28} {sp['sp_name']}"
            )
    print()

    print(f"## Table ({len(tables)})")
    if not tables:
        print("  (page_table_mapping 비어있음 — SP 본문 파싱 단계 추후 작업)")
    else:
        for t in tables:
            via = t["via_sp_roles"] or ""
            access = t["access_type"] or ""
            print(f"  {t['table_name']:<24} {access:<10} via {via}")

    conn.close()
    return 0


def cmd_show(args) -> int:
    conn = open_db(Path(args.db))
    row = conn.execute(
        """SELECT sp_name, cache_file
             FROM page_sp_mapping
            WHERE tobe_id = ? AND sp_role = ?""",
        (args.tobe_id, args.sp_role),
    ).fetchone()
    if not row:
        roles = [
            r[0]
            for r in conn.execute(
                "SELECT sp_role FROM page_sp_mapping WHERE tobe_id = ? ORDER BY sp_role",
                (args.tobe_id,),
            ).fetchall()
        ]
        print(
            f"[error] {args.tobe_id} / sp_role='{args.sp_role}' 가 없습니다.",
            file=sys.stderr,
        )
        if roles:
            print(f"        가용 sp_role: {', '.join(roles)}", file=sys.stderr)
        else:
            print(
                f"        해당 tobe_id({args.tobe_id}) 의 SP 매핑이 없습니다. scan-page-sp-tables.py 를 먼저 실행하세요.",
                file=sys.stderr,
            )
        conn.close()
        return 1

    sp_name = row["sp_name"]

    if args.live:
        sp_lit = sp_name.replace("'", "''")
        sys.stdout.write(
            f"-- 실시간 조회용 SQL (Claude는 mcp__mssql__execute_sql, 사람은 SSMS로 실행)\n"
        )
        sys.stdout.write(
            f"SELECT OBJECT_DEFINITION(OBJECT_ID(N'{sp_lit}')) AS definition;\n"
        )
        conn.close()
        return 0

    cache_file = row["cache_file"]
    if not cache_file:
        print(
            f"[error] {args.tobe_id} / {args.sp_role} 캐시가 없습니다.\n"
            f"        - 캐시 수집: python tools/sp-refresh.py --list --tobe-id {args.tobe_id}\n"
            f"        - 또는 --live 옵션으로 실시간 조회 SQL 보기",
            file=sys.stderr,
        )
        conn.close()
        return 1

    cache_path = REPO_ROOT / cache_file
    if not cache_path.exists():
        print(f"[error] 캐시 파일 누락: {cache_path}", file=sys.stderr)
        conn.close()
        return 1

    sys.stdout.write(cache_path.read_text(encoding="utf-8"))
    if not sys.stdout.isatty():
        pass
    else:
        sys.stdout.write("\n")
    conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", metavar="TOBE_ID", dest="list_id")
    group.add_argument(
        "--show",
        nargs=2,
        metavar=("TOBE_ID", "SP_ROLE"),
        dest="show_pair",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="--show 시 캐시 무관 실시간 조회용 SQL 출력",
    )

    args = parser.parse_args()

    if args.list_id:
        args.tobe_id = args.list_id
        return cmd_list(args)
    if args.show_pair:
        args.tobe_id, args.sp_role = args.show_pair
        return cmd_show(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
