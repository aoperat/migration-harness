#!/usr/bin/env python
"""tools/sp_revision_note.py — 보호 SP 수정본 메모 (GC-063)

정답지·재사용 SP 에 결함이 있으면 원본을 ALTER 하지 않고 `{원본}_수정본` 을 만든다(sp-creation-rules §8-3).
그 사실을 `state/migration.db` 의 `sp_revisions` 에 남겨 두었다가, 수령팀에 산출물 메시지를 보낼 때 함께 알린다.

사용:
  python tools/sp_revision_note.py record WAB001_01            # Repository 의 *_수정본 호출을 찾아 메모(멱등)
  python tools/sp_revision_note.py add WAB001_01 --original 차세대_…_조회 --revised 차세대_…_조회_05 --reason "…"
  python tools/sp_revision_note.py pending [WAB001_01 …]       # 미보고 메모 + 메시지 문안 출력
  python tools/sp_revision_note.py pending --json [ID …]       # {"rows":[…],"message":"…"}
  python tools/sp_revision_note.py check WAB001_01             # 수정본 호출에 메모가 없으면 exit 1 (scan 규칙)
  python tools/sp_revision_note.py mark-reported [ID …] [--via teams]
  공통: --db PATH (하위 명령 앞에) — 기본 state/migration.db

record 의 사유는 ① MIGRATE_LOG 의 `- [수정본 SP] {원본} → {수정본} — {사유}` 줄 ② SP 헤더 `-- 수정 사유 :` 순으로 찾고,
둘 다 없으면 빈 사유로 남긴다(pending 출력에 "(사유 미기재)" 표시).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "state" / "migration.db"
CONFIG_MD = ROOT / ".claude" / "commands" / "migrate-asis" / "config.md"
MIGRATION_SQL = ROOT / "tools" / "db-migrate-007-sp-revisions.sql"
SUFFIX = "_수정본"
_SP_CALL = re.compile(r'"(?:\[appdb1\]\.\[|appdb1\.)(차세대_[^"\]]+)[\]"]', re.IGNORECASE)
_LOG_LINE = re.compile(r"\[수정본 SP\]\s*(?P<orig>\S+)\s*(?:→|->)\s*(?P<rev>\S+)\s*(?:—|-|:)\s*(?P<reason>.+)")
_HDR_REASON = re.compile(r"--\s*수정 사유\s*:\s*(.+)")


def is_revision(name: str) -> bool:
    return name.endswith(SUFFIX)


def original_of(name: str) -> str:
    return name[: -len(SUFFIX)] if is_revision(name) else name


def read_config() -> dict[str, str]:
    out: dict[str, str] = {}
    if not CONFIG_MD.is_file():
        return out
    for raw in CONFIG_MD.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("## 설명"):
            break
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2 and re.match(r"^[A-Z][A-Z0-9_]*$", cells[0]) and cells[0] not in out:
                out[cells[0]] = cells[1]
    return out


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path or DB_PATH), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sp_revisions'").fetchone()
    if not exists and MIGRATION_SQL.is_file():
        con.executescript(MIGRATION_SQL.read_text(encoding="utf-8"))
        con.commit()
    return con


def page_repo_sp_names(tobe_id: str, tobe_root: Path) -> list[str]:
    """{TOBE_ID}Repository*.cs 정확 파일만 (부모/서브 접두 매칭 함정 회피)."""
    out: list[str] = []
    for f in glob.glob(f"{str(tobe_root).replace(chr(92), '/')}/**/{tobe_id}Repository*.cs", recursive=True):
        try:
            for m in _SP_CALL.finditer(Path(f).read_text(encoding="utf-8", errors="replace")):
                n = m.group(1).strip()
                if n not in out:
                    out.append(n)
        except OSError:
            pass
    return out


def reasons_from_log(tobe_id: str, logs_root: Path) -> dict[str, str]:
    log = logs_root / f"{tobe_id}_MIGRATE_LOG.md"
    out: dict[str, str] = {}
    if not log.is_file():
        return out
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _LOG_LINE.search(line)
        if m:
            out[m.group("rev").strip("`")] = m.group("reason").strip()
    return out


def reason_from_header(sp_name: str) -> str | None:
    """SP 헤더 `-- 수정 사유 :` (pymssql 없거나 DB 실패면 None)."""
    try:
        import pymssql
    except ImportError:
        return None
    try:
        src = (ROOT / "tools" / "sp-checker.py").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"DB_CONFIG\s*=\s*\{(.*?)\}", src, re.S)
        cfg = eval("{" + m.group(1) + "}") if m else None  # noqa: S307 — 저장소 내부 상수 블록(sp-checker 와 단일 출처)
        if not cfg:
            return None
        c = pymssql.connect(**cfg); k = c.cursor()
        k.execute("SELECT LEFT(OBJECT_DEFINITION(OBJECT_ID(%s)), 1200)", (f"appdb1.[{sp_name}]",))
        row = k.fetchone(); c.close()
        if row and row[0]:
            h = _HDR_REASON.search(row[0])
            return h.group(1).strip() if h else None
    except Exception:  # noqa: BLE001
        return None
    return None


def upsert(con: sqlite3.Connection, tobe_id: str, original: str, revised: str, reason: str | None) -> str:
    cur = con.execute("SELECT id, reason FROM sp_revisions WHERE tobe_id=? AND revised_sp=?", (tobe_id, revised))
    row = cur.fetchone()
    if row:
        if reason and not row["reason"]:
            con.execute("UPDATE sp_revisions SET reason=?, original_sp=? WHERE id=?", (reason, original, row["id"]))
            return "updated"
        return "exists"
    con.execute("INSERT INTO sp_revisions (tobe_id, original_sp, revised_sp, reason) VALUES (?,?,?,?)",
                (tobe_id, original, revised, reason))
    return "inserted"


def cmd_record(tobe_id: str, tobe_root: Path | None, logs_root: Path | None) -> int:
    cfg = read_config()
    tobe_root = tobe_root or Path(cfg.get("TOBE_ROOT", ""))
    logs_root = logs_root or Path(cfg.get("LOGS_ROOT", str(ROOT / "migrate-logs")))
    if not tobe_root or not tobe_root.is_dir():
        print(f"TOBE_ROOT 없음: {tobe_root}", file=sys.stderr)
        return 2
    names = [n for n in page_repo_sp_names(tobe_id, tobe_root) if is_revision(n)]
    if not names:
        print(f"[{tobe_id}] Repository 에 *_수정본 호출 없음 — 메모할 것 없음")
        return 0
    log_reasons = reasons_from_log(tobe_id, logs_root)
    with connect() as con:
        for n in names:
            reason = log_reasons.get(n) or reason_from_header(n)
            st = upsert(con, tobe_id, original_of(n), n, reason)
            print(f"[{tobe_id}] {st:8s} {original_of(n)} → {n} — {reason or '(사유 미기재)'}")
        con.commit()
    return 0


def cmd_add(tobe_id: str, original: str, revised: str, reason: str) -> int:
    with connect() as con:
        st = upsert(con, tobe_id, original, revised, reason)
        con.commit()
    print(f"[{tobe_id}] {st} {original} → {revised} — {reason}")
    return 0


def pending_rows(con: sqlite3.Connection, ids: list[str]) -> list[sqlite3.Row]:
    q = "SELECT * FROM sp_revisions WHERE reported_at IS NULL"
    args: list = []
    if ids:
        q += " AND tobe_id IN (%s)" % ",".join("?" * len(ids))
        args = ids
    return con.execute(q + " ORDER BY tobe_id, id", args).fetchall()


def build_message(rows: list[sqlite3.Row]) -> str:
    """수령팀 메시지에 그대로 붙일 문안."""
    if not rows:
        return ""
    lines = ["[SP 수정본 안내] 기존 SP 에 결함이 있어 원본은 그대로 두고 수정본을 만들어 호출했습니다. 원본 보정 후 수정본은 삭제해 주셔도 됩니다."]
    cur = None
    for r in rows:
        if r["tobe_id"] != cur:
            cur = r["tobe_id"]
            lines.append(f"■ {cur}")
        lines.append(f"  - {r['original_sp']} → {r['revised_sp']}")
        lines.append(f"    사유: {r['reason'] or '(사유 미기재)'}")
    return "\n".join(lines)


def cmd_pending(ids: list[str], as_json: bool) -> int:
    with connect() as con:
        rows = pending_rows(con, ids)
    if as_json:
        print(json.dumps({"rows": [dict(r) for r in rows], "message": build_message(rows)}, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("미보고 수정본 메모 없음")
        return 0
    print(f"미보고 수정본 메모 {len(rows)}건\n")
    print(build_message(rows))
    return 0


def cmd_check(tobe_id: str, tobe_root: Path | None) -> int:
    cfg = read_config()
    tobe_root = tobe_root or Path(cfg.get("TOBE_ROOT", ""))
    names = [n for n in page_repo_sp_names(tobe_id, tobe_root) if is_revision(n)] if tobe_root.is_dir() else []
    if not names:
        print(f"[{tobe_id}] 수정본 호출 없음")
        return 0
    with connect() as con:
        have = {r["revised_sp"] for r in con.execute("SELECT revised_sp FROM sp_revisions WHERE tobe_id=?", (tobe_id,))}
    missing = [n for n in names if n not in have]
    for n in names:
        print(f"[{tobe_id}] {'메모 있음' if n in have else '메모 누락'}  {n}")
    return 1 if missing else 0


def cmd_mark(ids: list[str], via: str) -> int:
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as con:
        rows = pending_rows(con, ids)
        if not rows:
            print("미보고 메모 없음")
            return 0
        con.execute("UPDATE sp_revisions SET reported_at=?, reported_via=? WHERE id IN (%s)" % ",".join("?" * len(rows)),
                    [now, via, *[r["id"] for r in rows]])
        con.commit()
    print(f"보고 완료 표시 {len(rows)}건 ({via}, {now})")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", help="migration.db 경로 (기본 state/migration.db — 오케스트레이터는 설정된 db_path 를 넘긴다)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("record"); p.add_argument("tobe_id"); p.add_argument("--tobe-root"); p.add_argument("--logs-root")
    p = sub.add_parser("add"); p.add_argument("tobe_id"); p.add_argument("--original", required=True)
    p.add_argument("--revised", required=True); p.add_argument("--reason", required=True)
    p = sub.add_parser("pending"); p.add_argument("ids", nargs="*"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("check"); p.add_argument("tobe_id"); p.add_argument("--tobe-root")
    p = sub.add_parser("mark-reported"); p.add_argument("ids", nargs="*"); p.add_argument("--via", default="manual")
    a = ap.parse_args(argv)
    if a.db:
        global DB_PATH
        DB_PATH = Path(a.db)
    if a.cmd == "record":
        return cmd_record(a.tobe_id, Path(a.tobe_root) if a.tobe_root else None, Path(a.logs_root) if a.logs_root else None)
    if a.cmd == "add":
        return cmd_add(a.tobe_id, a.original, a.revised, a.reason)
    if a.cmd == "pending":
        return cmd_pending(a.ids, a.json)
    if a.cmd == "check":
        return cmd_check(a.tobe_id, Path(a.tobe_root) if a.tobe_root else None)
    if a.cmd == "mark-reported":
        return cmd_mark(a.ids, a.via)
    return 2


if __name__ == "__main__":
    sys.exit(main())
