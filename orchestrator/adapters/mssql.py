"""MSSQL 읽기 전용 어댑터 (pyodbc + tools/.db-config.json). SELECT 외 문장은 거부한다."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Protocol

import pyodbc


class ReadOnlyViolation(ValueError):
    pass


_INTO = re.compile(r"\bINTO\b", re.I)


class MssqlLike(Protocol):
    last_error: str

    def ping(self) -> bool: ...


@dataclass(frozen=True)
class SpStamp:
    name: str
    create_date: str
    modify_date: str


class MssqlReader:
    def __init__(self, connection_string: str,
                 connect_fn: Callable[[str], Any] | None = None, timeout_s: int = 30) -> None:
        self._cs = connection_string
        self._timeout_s = timeout_s
        self._connect = connect_fn or self._default_connect
        self.last_error = ""

    def _default_connect(self, cs: str) -> Any:
        conn = pyodbc.connect(cs, timeout=self._timeout_s, autocommit=False)
        conn.timeout = self._timeout_s  # 쿼리 타임아웃
        return conn

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        if not sql.lstrip().upper().startswith("SELECT") or ";" in sql or _INTO.search(sql):
            raise ReadOnlyViolation(f"읽기 전용 어댑터에 SELECT 외 문장(또는 ; / INTO 포함): {sql[:60]!r}")
        conn = self._connect(self._cs)
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        finally:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()

    def ping(self) -> bool:
        try:
            ok = self.query("SELECT 1 AS ok")[0]["ok"] == 1
            self.last_error = ""
            return ok
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return False

    def sp_snapshot(self, names: list[str]) -> list[SpStamp]:
        """GC-026 재사용 SP 스냅샷 — sys.procedures name·create_date·modify_date (varchar 121)."""
        if not names:
            return []
        ph = ",".join("?" * len(names))
        rows = self.query(
            "SELECT name, CONVERT(varchar(23), create_date, 121) AS create_date, "
            f"CONVERT(varchar(23), modify_date, 121) AS modify_date FROM sys.procedures WHERE name IN ({ph})",
            tuple(names))
        return [SpStamp(r["name"], r["create_date"], r["modify_date"]) for r in rows]

    def menu_count(self, program_id: str) -> int:
        return int(self.query("SELECT COUNT(*) AS cnt FROM appdb1.taa005m WHERE program_id = ?",
                              (program_id,))[0]["cnt"])


class UnavailableMssql:
    """접속정보가 없을 때의 대체물 — ping()이 False라 preflight가 DB_FAIL로 막는다."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.last_error = reason

    def ping(self) -> bool:
        return False


class WriteNotAllowed(ValueError):
    pass


class MssqlWriter:
    """허용 목록에 있는 SP 만 EXEC 한다(GC-061 프로그램 등록 전용). 그 외는 WriteNotAllowed.

    MssqlReader 는 SELECT 전용으로 그대로 두고, 쓰기는 이 클래스 하나로만 나간다 — 허용 목록이 곧 감사 범위다.
    autocommit=False: 성공 시 commit, 예외 시 rollback 후 재발생. 호출마다 새 연결(짧은 트랜잭션)."""

    def __init__(self, connection_string: str, allowed: tuple[str, ...],
                 connect_fn: Callable[[str], Any] | None = None, timeout_s: int = 30) -> None:
        self._cs = connection_string
        self._allowed = {a.lower() for a in allowed}
        self._timeout_s = timeout_s
        self._connect = connect_fn or self._default_connect

    def _default_connect(self, cs: str) -> Any:
        conn = pyodbc.connect(cs, timeout=self._timeout_s, autocommit=False)
        conn.timeout = self._timeout_s
        return conn

    def exec_proc(self, name: str, params: dict[str, Any]) -> list[dict]:
        if name.lower() not in self._allowed:
            raise WriteNotAllowed(f"허용 목록에 없는 SP: {name}")
        keys = list(params)
        sql = f"EXEC {name} " + ", ".join(f"@{k}=?" for k in keys) if keys else f"EXEC {name}"
        conn = self._connect(self._cs)
        try:
            cur = conn.cursor()
            cur.execute(sql, tuple(params[k] for k in keys))
            rows: list[dict] = []
            if cur.description:
                cols = [c[0] for c in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            conn.commit()
            return rows
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            conn.close()
