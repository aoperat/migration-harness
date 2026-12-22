"""묶음 판정 (GC-079 보강) — 이 실행이 부모와 함께 요청된 것인지 preflight 에서 바로 잰다.

왜: 묶음 실행(orchestrator.family)을 쓸지 말지를 사람이 미리 골라야 했다. 인자를 파싱한 시점에 판단 재료가 다 있다 —
BASE_ID(인자), 같은 요청 메시지에 든 같은 부모 페이지(teams_requests), 부모 전달·완료 여부(teams_deliveries·tracker).
어떻게: 읽기만 한다(SQLite). 결과는 state["kin"] 과 경고로 남고 실행을 막지 않는다. 장부는 마지막 동기화
(tools/teams/deliveries.py sync) 시점 기준이라 그 뒤에 온 요청은 보이지 않는다 — 조회 실패·테이블 없음은 '판정 불가'.

case
  family         이미 묶음 실행의 구성원(NOTES 의 [묶음 BASE] 표식)
  together       같은 요청 메시지에 같은 부모의 다른 페이지가 있다 → 묶음 실행 대상인데 단독으로 돌고 있다
  child-late     서브페이지 단독 요청, 부모는 이미 전달 → 연결 뒤 부모를 함께 재전송해야 한다
  child-pending  서브페이지 단독 요청, 부모는 완료했지만 아직 전달 전 → 함께 전달
  child-orphan   서브페이지 단독 요청, 부모 기록 없음 → 연결할 호스트가 없다
  solo           그 밖(부모 단독·판정 재료 없음)
"""
from __future__ import annotations

import sqlite3
from pathlib import Path


def _rows(db: Path, sql: str, params: tuple) -> list[tuple]:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _is_kin(tobe_id: str, base: str) -> bool:
    return tobe_id == base or tobe_id.startswith(base + "_")


def kin_context(db: Path, tobe_id: str, base_id: str, notes: str = "") -> dict:
    out = {"case": "solo", "base": base_id, "is_child": tobe_id != base_id, "co_requested": [],
           "parent_requested_together": False, "parent_delivered": False, "parent_done": False, "known": False}
    if f"[묶음 {base_id}]" in (notes or ""):
        return {**out, "case": "family", "known": True}
    try:
        if not db.is_file():
            return out
        msgs = [r[0] for r in _rows(db, "SELECT DISTINCT message_id FROM teams_requests "
                                        "WHERE tobe_id=? AND status='open'", (tobe_id,))]
        co: list[str] = []
        if msgs:
            q = ",".join("?" * len(msgs))
            co = sorted({r[0] for r in _rows(
                db, f"SELECT tobe_id FROM teams_requests WHERE message_id IN ({q}) AND status='open'", tuple(msgs))
                if r[0] != tobe_id and _is_kin(r[0], base_id)})
        delivered = bool(_rows(db, "SELECT 1 FROM teams_deliveries WHERE tobe_id=? LIMIT 1", (base_id,)))
        done = bool(_rows(db, "SELECT 1 FROM tracker WHERE tobe_id=? AND completed_at IS NOT NULL "
                              "AND completed_at<>'' LIMIT 1", (base_id,)))
    except sqlite3.Error:
        return out
    out.update(known=True, co_requested=co, parent_requested_together=base_id in co,
               parent_delivered=delivered, parent_done=done)
    if co:
        out["case"] = "together"
    elif out["is_child"]:
        out["case"] = "child-late" if delivered else "child-pending" if done else "child-orphan"
    return out


def kin_warning(kin: dict, tobe_id: str) -> str | None:
    base, case = kin["base"], kin["case"]
    if case == "together":
        who = "부모 포함 " if kin["parent_requested_together"] else ""
        return (f"묶음 대상 — 같은 요청에 {base} 계열 {who}{len(kin['co_requested'])}개"
                f"({', '.join(kin['co_requested'])})가 함께 있음. 단독 실행 중 — `family run` 권장(GC-079)")
    if case == "child-late":
        return f"부모 {base} 는 이미 전달됨 — {tobe_id} 연결 뒤 부모를 함께 재전송(baseline --force, --resend)"
    if case == "child-pending":
        return f"부모 {base} 는 완료·미전달 — {tobe_id} 와 연결해 함께 전달"
    if case == "child-orphan":
        return f"부모 {base} 기록 없음(요청·완료·전달 모두) — {tobe_id} 를 여는 화면이 없을 수 있음, 수령팀 확인"
    return None


KIN_LABEL = {"family": "묶음 구성원", "together": "묶음 대상(단독 실행 중)", "child-late": "자식 단독 — 부모 전달됨",
             "child-pending": "자식 단독 — 부모 미전달", "child-orphan": "자식 단독 — 부모 없음", "solo": "단독"}
