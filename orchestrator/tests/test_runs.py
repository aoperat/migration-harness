import re
from datetime import datetime

from orchestrator.runs import latest_thread, new_thread_id, open_store, record_run, set_run_status
from orchestrator.state import merge_dict


def test_thread_id_format_and_uniqueness_within_same_second():
    now = datetime(2026, 10, 2, 9, 5, 7)
    a, b = new_thread_id("VJC003_01", now), new_thread_id("VJC003_01", now)
    assert re.fullmatch(r"VJC003_01:20261002-090507-[0-9a-f]{4}", a)
    assert a != b                                    # 같은 초 재실행도 PK 충돌 없음


def test_latest_thread_tiebreak_by_insertion_order(tmp_path):
    conn, _ = open_store(tmp_path / "o.db")
    t = datetime(2026, 10, 2, 9, 0, 0)
    record_run(conn, "VJC003:b", "VJC003", "blocked", t)
    record_run(conn, "VJC003:a", "VJC003", "running", t)     # 같은 초, 나중 삽입
    assert latest_thread(conn, "VJC003") == ("VJC003:a", "running")


def test_runs_table_roundtrip(tmp_path):
    conn, saver = open_store(tmp_path / "o.db")
    t1 = datetime(2026, 10, 2, 9, 0, 0)
    t2 = datetime(2026, 10, 2, 10, 0, 0)
    record_run(conn, "VJC003:1", "VJC003", "running", t1)
    record_run(conn, "VJC003:2", "VJC003", "running", t2)
    set_run_status(conn, "VJC003:2", "paused", t2)
    assert latest_thread(conn, "VJC003") == ("VJC003:2", "paused")
    assert latest_thread(conn, "NONE") is None
    assert saver is not None


def test_merge_dict_reducer():
    assert merge_dict({"2a": 1}, {"2b": 2}) == {"2a": 1, "2b": 2}
    assert merge_dict(None, {"2c": 3}) == {"2c": 3}
