"""GC-079 보강 — preflight 묶음 판정: 부모와 함께 요청됐는지 장부로 잰다."""
import sqlite3

from orchestrator.nodes.kin import kin_context, kin_warning


def make_db(tmp_path, reqs=(), deliveries=(), done=()):
    db = tmp_path / "m.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE teams_requests(chat_id, message_id, tobe_id, status DEFAULT 'open');"
        "CREATE TABLE teams_deliveries(tobe_id);"
        "CREATE TABLE tracker(tobe_id, completed_at);")
    con.executemany("INSERT INTO teams_requests(chat_id,message_id,tobe_id,status) VALUES('c',?,?,?)", reqs)
    con.executemany("INSERT INTO teams_deliveries VALUES(?)", [(d,) for d in deliveries])
    con.executemany("INSERT INTO tracker VALUES(?, '2026-11-12 09:36')", [(d,) for d in done])
    con.commit()
    con.close()
    return db


def test_parent_and_child_in_same_request_is_together(tmp_path):
    db = make_db(tmp_path, reqs=[("m1", "VFI001", "open"), ("m1", "VFI001_01", "open"), ("m1", "VFI002", "open")])
    k = kin_context(db, "VFI001_01", "VFI001")
    assert (k["case"], k["co_requested"], k["parent_requested_together"]) == ("together", ["VFI001"], True)
    assert "family run" in kin_warning(k, "VFI001_01")
    k = kin_context(db, "VFI001", "VFI001")                     # 부모 쪽에서 봐도 같은 판정
    assert (k["case"], k["co_requested"]) == ("together", ["VFI001_01"])
    assert kin_context(db, "VFI002", "VFI002")["case"] == "solo"   # 다른 부모는 남남 — VFI001 접두 일치 아님


def test_children_only_request_after_parent_delivered(tmp_path):
    """부모 재언급은 ignored — 함께 요청된 형제만 세고, 부모는 '이미 전달' 로 잡힌다(VFB007 실사례)."""
    reqs = [("m0", "VFB007", "open"), ("m1", "VFB007", "ignored"), ("m1", "VFB007_01", "open"), ("m1", "VFB007_02", "open")]
    db = make_db(tmp_path, reqs=reqs, deliveries=["VFB007"], done=["VFB007"])
    k = kin_context(db, "VFB007_01", "VFB007")
    assert (k["case"], k["co_requested"], k["parent_requested_together"], k["parent_delivered"]) == (
        "together", ["VFB007_02"], False, True)


def test_single_child_cases(tmp_path):
    late = make_db(tmp_path, reqs=[("m1", "X001_01", "open")], deliveries=["X001"], done=["X001"])
    assert kin_context(late, "X001_01", "X001")["case"] == "child-late"
    assert "재전송" in kin_warning(kin_context(late, "X001_01", "X001"), "X001_01")
    (tmp_path / "a").mkdir()
    pend = make_db(tmp_path / "a", reqs=[("m1", "X001_01", "open")], done=["X001"])
    assert kin_context(pend, "X001_01", "X001")["case"] == "child-pending"
    (tmp_path / "b").mkdir()
    orphan = make_db(tmp_path / "b")
    k = kin_context(orphan, "X001_01", "X001")
    assert k["case"] == "child-orphan" and "여는 화면" in kin_warning(k, "X001_01")


def test_family_member_and_unreadable_db(tmp_path):
    k = kin_context(tmp_path / "none.db", "X001_01", "X001", notes="상세 [묶음 X001] 이 페이지는 …")
    assert k["case"] == "family" and kin_warning(k, "X001_01") is None
    k = kin_context(tmp_path / "none.db", "X001", "X001")
    assert (k["case"], k["known"]) == ("solo", False)
    bad = tmp_path / "bad.db"
    sqlite3.connect(bad).close()                                  # 테이블 없음 → 판정 불가, 예외 없음
    assert kin_context(bad, "X001_01", "X001")["known"] is False
