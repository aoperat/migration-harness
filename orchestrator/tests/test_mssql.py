import pytest

from orchestrator.adapters.mssql import MssqlReader, ReadOnlyViolation, SpStamp, UnavailableMssql


class FakeCursor:
    def __init__(self, rows, cols):
        self._rows, self.description, self.executed = rows, [(c,) for c in cols], []

    def execute(self, sql, params=()):
        self.executed.append((sql, params))

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, cursor):
        self._cursor, self.closed, self.rolled_back, self.timeout = cursor, False, 0, None

    def cursor(self):
        return self._cursor

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed = True


def reader(rows, cols):
    cur = FakeCursor(rows, cols)
    conns = []

    def connect(cs):
        conns.append(FakeConn(cur))
        return conns[-1]

    return MssqlReader("DSN=x", connect_fn=connect), cur, conns


def test_rejects_non_select():
    r, _, _ = reader([], [])
    with pytest.raises(ReadOnlyViolation):
        r.query("ALTER PROCEDURE x AS SELECT 1")


def test_ping_and_close():
    r, _, conns = reader([(1,)], ["ok"])
    assert r.ping() is True
    assert conns[0].closed


def test_ping_false_on_error():
    def boom(cs):
        raise RuntimeError("down")
    m = MssqlReader("DSN=x", connect_fn=boom)
    assert m.last_error == ""
    assert m.ping() is False
    assert "down" in m.last_error


def test_sp_snapshot_params_and_empty():
    r, cur, conns = reader([("차세대_조회_01", "2026-01-01 00:00:00.000", "2026-02-01 00:00:00.000")],
                           ["name", "create_date", "modify_date"])
    assert r.sp_snapshot([]) == [] and conns == []          # 이름 없으면 접속 안 함
    got = r.sp_snapshot(["차세대_조회_01", "차세대_저장"])
    assert got == [SpStamp("차세대_조회_01", "2026-01-01 00:00:00.000", "2026-02-01 00:00:00.000")]
    sql, params = cur.executed[0]
    assert "IN (?,?)" in sql and params == ("차세대_조회_01", "차세대_저장")


def test_menu_count():
    r, cur, _ = reader([(2,)], ["cnt"])
    assert r.menu_count("VJC003") == 2
    assert cur.executed[0][1] == ("VJC003",)


def test_unavailable():
    u = UnavailableMssql("tools/.db-config.json 없음")
    assert u.ping() is False and u.reason.startswith("tools/")
    assert u.last_error == u.reason


@pytest.mark.parametrize("sql", ["SELECT 1; DROP TABLE x", "SELECT * INTO t FROM x", "select a into #t from b"])
def test_rejects_semicolon_and_into(sql):
    r, _, conns = reader([], [])
    with pytest.raises(ReadOnlyViolation):
        r.query(sql)
    assert conns == []


def test_rollback_called_before_close():
    r, _, conns = reader([(1,)], ["ok"])
    r.query("SELECT 1 AS ok")
    assert conns[0].rolled_back == 1 and conns[0].closed


def test_ping_success_clears_last_error():
    r, _, _ = reader([(1,)], ["ok"])
    r.last_error = "old"
    assert r.ping() is True and r.last_error == ""


@pytest.mark.live
def test_live_ping():
    from orchestrator.config import load_db_connection_string
    cs = load_db_connection_string()
    assert cs, "tools/.db-config.json 필요"
    assert MssqlReader(cs).ping()


# ── MssqlWriter (GC-061 프로그램 등록 전용) ──
from orchestrator.adapters.mssql import MssqlWriter, WriteNotAllowed  # noqa: E402


class _WCur:
    def __init__(self, log):
        self.log = log
        self.description = [("program_id",)]

    def execute(self, sql, params=()):
        self.log.append((sql, tuple(params)))

    def fetchall(self):
        return [("VFF004",)]


class _WConn:
    def __init__(self, log):
        self.log = log
        self.committed = self.rolled = 0

    def cursor(self):
        return _WCur(self.log)

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled += 1

    def close(self):
        self.log.append(("close", ()))


def test_writer_exec_allowed_commits():
    log, conns = [], []

    def connect(cs):
        c = _WConn(log)
        conns.append(c)
        return c
    w = MssqlWriter("cs", allowed=("appdb1.X_저장",), connect_fn=connect)
    rows = w.exec_proc("appdb1.X_저장", {"role_id": "EE001U", "seq": 1})
    assert log[0] == ("EXEC appdb1.X_저장 @role_id=?, @seq=?", ("EE001U", 1))
    assert rows == [{"program_id": "VFF004"}]
    assert conns[0].committed == 1 and conns[0].rolled == 0 and log[-1] == ("close", ())


def test_writer_rejects_unlisted_and_rolls_back_on_error():
    log = []

    class Boom(_WConn):
        def cursor(self):
            class C(_WCur):
                def execute(self, sql, params=()):
                    raise RuntimeError("deadlock")
            return C(self.log)
    box = []

    def connect(cs):
        c = Boom(log)
        box.append(c)
        return c
    w = MssqlWriter("cs", allowed=("appdb1.X_저장",), connect_fn=connect)
    with pytest.raises(WriteNotAllowed):
        w.exec_proc("appdb1.Y_삭제", {})
    assert not box  # 허용 목록 검사는 연결 전에
    with pytest.raises(RuntimeError):
        w.exec_proc("appdb1.x_저장", {"a": 1})  # 대소문자 무시 허용
    assert box[0].rolled == 1 and box[0].committed == 0
