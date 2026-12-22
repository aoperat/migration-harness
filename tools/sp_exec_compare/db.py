"""DB 접근 — 커서를 주입받아 테스트 가능하게. 이 모듈 어디에도 COMMIT 은 없다."""
from __future__ import annotations

import re

AUDIT_NAME = re.compile(r"^(ip|id|.*_ip|.*_id|.*_dt|.*_date|.*ilsi|.*_time)$", re.I)
DATE_TYPES = {"datetime", "datetime2", "smalldatetime", "date", "time", "datetimeoffset", "timestamp", "rowversion"}
MAX_ROWS = 5000


def sp_meta(cur, name: str) -> dict | None:
    cur.execute("SELECT p.object_id, m.definition FROM sys.procedures p JOIN sys.sql_modules m ON m.object_id=p.object_id "
                "WHERE p.name=%s", (name,))
    row = cur.fetchone()
    if not row:
        return None
    oid, body = row
    cur.execute("SELECT p.name, t.name FROM sys.parameters p JOIN sys.types t ON t.user_type_id=p.user_type_id "
                "WHERE p.object_id=%s ORDER BY p.parameter_id", (oid,))
    params = [(n.lstrip("@"), t) for n, t in cur.fetchall()]
    return {"name": name, "body": body or "", "params": params}


def table_columns(cur, table: str) -> list[tuple[str, str]]:
    cur.execute("SELECT c.name, t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id "
                "WHERE c.object_id=OBJECT_ID(%s) ORDER BY c.column_id", (f"appdb1.{table}",))
    return [(n, t) for n, t in cur.fetchall()]


def sample_values(cur, table: str, col: str, top: int = 3) -> list:
    cur.execute(f"SELECT TOP {int(top)} [{col}] FROM appdb1.[{table}] WHERE [{col}] IS NOT NULL "
                f"GROUP BY [{col}] ORDER BY COUNT(*) DESC")
    return [r[0] for r in cur.fetchall()]


def date_spans(cur, table: str, col: str) -> list[tuple]:
    cur.execute(f"SELECT MIN([{col}]), MAX([{col}]) FROM appdb1.[{table}] WHERE [{col}] IS NOT NULL AND [{col}] <> ''")
    row = cur.fetchone() or (None, None)
    lo, hi = row[0], row[1]
    if not lo or not hi:
        return []
    lo, hi = str(lo)[:8], str(hi)[:8]
    if lo.isdigit() and hi.isdigit() and len(lo) == 8 and len(hi) == 8:
        try:
            from datetime import datetime as _dt
            d0, d1 = _dt.strptime(lo, "%Y%m%d"), _dt.strptime(hi, "%Y%m%d")
            mid = (d0 + (d1 - d0) / 2).strftime("%Y%m%d")   # 정수 중간값은 '20165712' 같은 가짜 날짜가 된다
        except ValueError:
            mid = hi
        return [(lo, hi), (lo, mid), (hi[:6] + "01", hi)]
    return [(lo, hi)]


def key_values_from_rows(rows: list[dict], params: list[str]) -> dict:
    """조회 결과 첫 행에서 이름이 같은 컬럼값을 파라미터에 채운다(변경 SP 키 파라미터용)."""
    if not rows:
        return {}
    r0 = {k.lower(): v for k, v in rows[0].items()}
    return {p: r0[p.lower()] for p in params if p.lower() in r0}


def state_sql(table: str, cols: list[str], exclude: set[str]) -> str:
    keep = [c for c in cols if c not in exclude]
    inner = ", ".join(f"[{c}]" for c in keep) or "1"
    return f"SELECT COUNT(*) AS cnt, CHECKSUM_AGG(CHECKSUM({inner})) AS cs FROM appdb1.[{table}]"


def audit_exclusions(columns: list[tuple[str, str]]) -> set[str]:
    return {n for n, t in columns if t.lower() in DATE_TYPES or AUDIT_NAME.match(n)}


def run_in_tran(cur, sp: str, params: dict, mutation_tables: list[str], exclude_cols: dict) -> dict:
    """BEGIN TRAN → EXEC → 결과셋 전부 → (변경 테이블 사후 상태) → ROLLBACK. 오류도 ROLLBACK.
    exclude_cols 규약: {table: {제외 컬럼}, table+'#all': [전체 컬럼]}."""
    out: dict = {"sets": [], "state": {}, "error": None}
    cur.execute("BEGIN TRAN")
    try:
        keys = list(params)
        # 이름에 괄호가 있는 SP(급여지급조회(대학)_조회 등)는 대괄호 없이 부르면 102 구문 오류 — 항상 [ ] 로 감싼다
        sql = f"EXEC appdb1.[{sp}] " + ", ".join(f"@{k}=%s" for k in keys) if keys else f"EXEC appdb1.[{sp}]"
        cur.execute(sql, tuple(params[k] for k in keys))
        while True:
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()[:MAX_ROWS]
                out["sets"].append([dict(zip(cols, r)) for r in rows])
            if not cur.nextset():
                break
        for t in mutation_tables:
            cur.execute(state_sql(t, list(exclude_cols.get(t + "#all", [])), set(exclude_cols.get(t, set()))))
            cnt, cs = cur.fetchone()
            out["state"][t] = (cnt, cs)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    finally:
        try:
            cur.execute("ROLLBACK TRAN")
        except Exception:  # noqa: BLE001 — SP 내부 ROLLBACK(3903) 등
            pass
    return out
