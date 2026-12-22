"""migrate-status-gui — LangGraph 마이그레이션 진행 현황 창 (tkinter, 읽기 전용)

위: 여러 페이지 전체 현황(진행·대기·사람 판단 대기·중단·최근 완료) / 아래: 선택한 페이지의 단계별 타임라인.
state/orchestrator.db(runs·체크포인트), state/lanes/*.json(tools/lane.sh 대기열),
migrate-logs/{ID}_STATUS.md·_RESULT.json 을 몇 초마다 읽는다. 실행 중인 마이그레이션에는 아무것도 쓰지 않는다.
트레이 상주: tools/migrate-tray.pyw (run/resume/lane 시작 때 자동으로 뜬다).

실행:  pyw -3.14 tools/migrate-status-gui.pyw [TOBE_ID]
       bash tools/migrate-status.sh --gui [TOBE_ID]
(Python 3.14 기본 설치에 tkinter 포함. orchestrator .venv 에는 tkinter 가 없다.)

시각 복원 규칙: 체크포인트 k 에 기록된 `branch:to:X` 는 X 가 체크포인트 k+1 에서 시작해
k+2 에서 끝났다는 뜻이다 (체크포인트 ID 는 UUIDv6 라 생성 시각이 들어 있다).
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

REPO = Path(__file__).resolve().parent.parent
ORCH_DB = REPO / "state" / "orchestrator.db"
LOGS = REPO / "migrate-logs"
POLL_MS = 2000

# (단계명, 노드들) — 그래프 순서. 노드 이름은 orchestrator/graphs 기준.
STAGES: list[tuple[str, list[str]]] = [
    ("준비", ["preflight"]),
    ("Phase 1 분석", ["facts", "asis_model", "phase1", "spec_check", "answer_key", "pl_compare", "equiv"]),
    ("SPEC 게이트", ["missing_obj_pre", "missing_interrupt", "_gate_route", "gate_lite", "spec_gate",
                   "spec_autofix", "gate_confirm", "gate_critical_interrupt", "pl_conflict_interrupt"]),
    ("SP 생성", ["sp_ownership", "phase2c", "sp_check", "phase2c_fix", "sp_signature"]),
    ("백엔드·프론트", ["phase2a", "check_a", "phase2a_fix", "phase2b", "check_b", "phase2b_fix", "join_lanes"]),
    ("Phase 3·스캔", ["phase3", "scan", "scan_fix", "sp_guard", "missing_obj_post", "reachability",
                     "orphan_interrupt", "record"]),
    ("SP 실행비교", ["sp_exec_compare"]),
    ("적대적 검증", ["verifier_entry", "verify_skip", "verify_init", "verify_dim", "tally", "refute", "tally2",
                  "triage", "fix", "recheck", "regression_fix", "regression_recheck", "sp_guard2", "verify_md"]),
    ("빌드·등록", ["post_entry", "cs_recompile", "build", "build_fix", "register", "finalize"]),
]
STAGE_OF = {n: i for i, (_, nodes) in enumerate(STAGES) for n in nodes}

LABEL = {
    "preflight": "사전점검·TOBE 동기화", "facts": "사실 수집", "asis_model": "ASIS 모델 추출",
    "phase1": "SPEC 작성", "spec_check": "SPEC 기계검사", "answer_key": "레이아웃 정답지",
    "pl_compare": "프로그램 목록 대조", "equiv": "SP 동치 사전점검",
    "missing_obj_pre": "누락 객체 점검", "missing_interrupt": "사람 판단 (누락 객체)",
    "_gate_route": "게이트 분기", "gate_lite": "간이 게이트", "spec_gate": "SPEC 게이트 검증",
    "spec_autofix": "SPEC 자동수정", "gate_confirm": "게이트 재확인",
    "gate_critical_interrupt": "사람 판단 (게이트 Critical)", "pl_conflict_interrupt": "사람 판단 (목록 충돌)",
    "sp_ownership": "SP 소유권 확인", "phase2c": "SP 생성 (2c)", "sp_check": "SP 검사",
    "phase2c_fix": "SP 수정", "sp_signature": "SP 시그니처 실측",
    "phase2a": "백엔드 생성 (2a)", "check_a": "백엔드 검사", "phase2a_fix": "백엔드 수정",
    "phase2b": "프론트 생성 (2b)", "check_b": "프론트 검사", "phase2b_fix": "프론트 수정",
    "join_lanes": "레인 합류", "phase3": "갭 스캔 (Phase 3)", "scan": "scan.sh 검사",
    "scan_fix": "스캔 자동수정", "sp_guard": "보호 SP 점검", "missing_obj_post": "누락 객체 재점검",
    "reachability": "도달성 점검", "orphan_interrupt": "사람 판단 (고아 페이지)", "record": "tracker 기록",
    "sp_exec_compare": "SP 실행 동치 비교", "verifier_entry": "검증 시작", "verify_skip": "검증 생략",
    "verify_init": "검증 준비", "verify_dim": "5차원 검증", "tally": "결함 집계", "refute": "적대적 재검증",
    "tally2": "재집계", "triage": "결함 분류", "fix": "결함 수정", "recheck": "재검사",
    "regression_fix": "회귀 수정", "regression_recheck": "회귀 재검사", "sp_guard2": "보호 SP 재점검",
    "verify_md": "검증 보고서", "post_entry": "마무리 시작", "cs_recompile": "C# 재컴파일",
    "build": "빌드", "build_fix": "빌드 수정", "register": "프로그램 등록", "finalize": "마무리",
}
DEFERRED = {"join_lanes"}   # defer=True — 앞서 예약돼도 마지막 예약분만 실제 실행

STATUS_TEXT = {"running": "진행 중", "ok": "완료", "paused": "사람 판단 대기", "blocked": "중단(blocked)",
               "crashed": "오류 종료"}
STATUS_COLOR = {"running": "#1565c0", "ok": "#2e7d32", "paused": "#e65100", "blocked": "#c62828",
                "crashed": "#c62828"}
LINE_COLOR = [("❌", "#c62828"), ("⛔", "#c62828"), ("✗", "#c62828"), ("⚠", "#e65100"), ("⏸", "#e65100"),
              ("✅", "#2e7d32"), ("✔", "#2e7d32"), ("■", "#1565c0"), ("↻", "#6a1b9a"), ("⏭", "#757575")]


def uuid6_time(cid: str) -> datetime:
    h = cid.replace("-", "")
    v = int(h[0:8] + h[8:12] + h[13:16], 16)
    return datetime.fromtimestamp((v - 0x01B21DD213814000) / 1e7)


def fmt_dur(sec: float) -> str:
    sec = int(max(sec, 0))
    if sec < 60:
        return f"{sec}초"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}분 {s:02d}초"
    h, m = divmod(m, 60)
    return f"{h}시간 {m:02d}분"


_SEND_MARK = b"langgraph.types\xa4Send\x92"


def _send_target(val) -> str | None:
    """__pregel_tasks 값(msgpack Send(node, arg))에서 노드 이름만 꺼낸다 — msgpack 라이브러리 없이."""
    b = bytes(val or b"")
    i = b.find(_SEND_MARK)
    if i < 0:
        return None
    i += len(_SEND_MARK)
    if i >= len(b):
        return None
    t = b[i]
    if 0xA0 <= t <= 0xBF:            # fixstr
        ln, i = t - 0xA0, i + 1
    elif t == 0xD9 and i + 1 < len(b):  # str8
        ln, i = b[i + 1], i + 2
    else:
        return None
    return b[i:i + ln].decode("utf-8", "replace")


def _msgpack_text(val) -> str:
    """__error__ 값에서 사람이 읽을 문자열만 뽑는다."""
    b = bytes(val or b"")
    if b[:1] == b"\xd9" and len(b) > 2:
        b = b[2:2 + b[1]]
    elif b[:1] == b"\xda" and len(b) > 3:
        b = b[3:3 + int.from_bytes(b[1:3], "big")]
    return b.decode("utf-8", "replace")


def connect() -> sqlite3.Connection | None:
    if not ORCH_DB.exists():
        return None
    try:
        return sqlite3.connect(f"file:{ORCH_DB.as_posix()}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def list_runs(limit: int = 40) -> list[tuple[str, str, str, str]]:
    """(thread_id, tobe_id, started_at, status) 최신순."""
    c = connect()
    if c is None:
        return []
    try:
        return c.execute("SELECT thread_id, tobe_id, started_at, status FROM runs "
                         "ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()


def node_timeline(thread_id: str) -> list[dict]:
    """[{node, start, end|None}] — 체크포인트 순서대로."""
    c = connect()
    if c is None:
        return []
    try:
        cps = [r[0] for r in c.execute(
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id=? AND checkpoint_ns='' "
            "ORDER BY checkpoint_id", (thread_id,))]
        branch: dict[str, dict[str, int]] = {}   # cid → {노드: 병렬 개수}
        errors: dict[str, str] = {}
        for cid, ch, val in c.execute(
                "SELECT checkpoint_id, channel, value FROM writes WHERE thread_id=? AND checkpoint_ns='' "
                "AND (channel LIKE 'branch:to:%' OR channel IN ('__pregel_tasks', '__error__')) "
                "ORDER BY checkpoint_id, idx", (thread_id,)):
            if ch == "__error__":
                errors[cid] = _msgpack_text(val)
                continue
            n = ch[len("branch:to:"):] if ch.startswith("branch:to:") else _send_target(val)
            if not n:
                continue
            d = branch.setdefault(cid, {})
            if ch == "__pregel_tasks":
                d[n] = d.get(n, 0) + 1   # Send 팬아웃 — 병렬 작업 수
            else:
                d.setdefault(n, 1)
    except sqlite3.Error:
        return []
    finally:
        c.close()
    times = [uuid6_time(x) for x in cps]
    out: list[dict] = []
    for k, cid in enumerate(cps):
        if k + 1 >= len(cps):
            break   # 마지막 체크포인트의 예약은 아직 시작 전(다음 체크포인트 없음 = 진행 중 노드가 아님)
        start = times[k + 1]
        end = times[k + 2] if k + 2 < len(cps) else None
        err = errors.get(cps[k + 1])   # k+1 에서 시작한 노드가 남긴 오류(재개 전 실패 포함)
        for n, cnt in branch.get(cid, {}).items():
            out.append({"node": n, "start": start, "end": end, "count": cnt, "error": err})
    # 지연 노드: 같은 노드가 뒤에서 다시 예약되면 앞선 예약분은 실행되지 않은 것
    cleaned = []
    for i, e in enumerate(out):
        if e["node"] in DEFERRED and any(o["node"] == e["node"] for o in out[i + 1:]):
            continue
        cleaned.append(e)
    return cleaned


def read_result(tobe_id: str, thread_id: str) -> dict | None:
    p = LOGS / f"{tobe_id}_RESULT.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if d.get("thread_id") == thread_id else None


def read_status_lines(tobe_id: str) -> list[str]:
    p = LOGS / f"{tobe_id}_STATUS.md"
    try:
        return [ln[2:] for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("- [")]
    except OSError:
        return []


# ---------------------------------------------------------------- 대기열(lane) + 전체 목록
LANES = REPO / "state" / "lanes"
SHOW_DONE_HOURS = 12       # '완료' 행은 최근 N시간 것만
ACTIVE = ("running", "paused", "blocked", "crashed", "interrupted", "planned", "generated")


def read_lanes() -> list[dict]:
    """state/lanes/*.json — tools/lane.sh 가 기록. {lane, started_at, ids[], finished_at|null}."""
    out = []
    if not LANES.is_dir():
        return out
    for p in sorted(LANES.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d.get("ids"), list) and d.get("started_at"):
            d.setdefault("lane", p.stem)
            out.append(d)
    return out


STAGE_SHORT = ["준비", "분석", "게이트", "SP", "코드", "스캔", "SP비교", "검증", "빌드·등록"]
FAILED = ("blocked", "crashed", "interrupted")


def run_progress(thread_id: str | None, status: str) -> tuple[list[str], str]:
    """(단계별 상태 9칸, 현재 작업) — 칸 상태: done / cur / wait(사람 판단) / fail / todo."""
    n = len(STAGES)
    if status == "ok":
        return ["done"] * n, ""
    if not thread_id or status in ("queued", "skipped"):
        return ["todo"] * n, ""
    tl = node_timeline(thread_id)
    cur_i, cur_e, done_upto = None, None, -1
    for e in tl:
        si = STAGE_OF.get(e["node"])
        if si is None:
            continue
        if e["end"] is None:
            if cur_i is None or si < cur_i:
                cur_i, cur_e = si, e
        else:
            done_upto = max(done_upto, si)
    if cur_i is None and status in FAILED:
        errs = [e for e in tl if e.get("error") and e["node"] in STAGE_OF]
        if errs:
            cur_i, cur_e = STAGE_OF[errs[-1]["node"]], errs[-1]
    # planned/generated = 묶음 실행이 일부러 세워 둔 지점(다음 단계 차례 대기) — 실패 아님
    mark = {"running": "cur", "paused": "wait", "planned": "wait", "generated": "wait"}.get(status, "fail")
    if cur_i is None:
        return ["done" if i <= done_upto else "todo" for i in range(n)], ""
    states = ["done" if i < cur_i else mark if i == cur_i else "todo" for i in range(n)]
    extra = f" ×{cur_e['count']}" if cur_e.get("count", 1) > 1 else ""
    return states, LABEL.get(cur_e["node"], cur_e["node"]) + extra


BOX = {"done": ("#66bb6a", "#43a047"), "cur": ("#1e88e5", "#1565c0"), "wait": ("#fb8c00", "#ef6c00"),
       "fail": ("#e53935", "#c62828"), "todo": ("#ffffff", "#bdbdbd")}


class Matrix(ttk.Frame):
    """페이지 × 단계 표 — 단계 칸은 네모 상자를 채워서 표시. 행 클릭 → on_click(key)."""
    RH = 28

    def __init__(self, master, on_click, font, bold):
        super().__init__(master)
        self.on_click, self.font, self.bold = on_click, font, bold
        self.small = ("맑은 고딕", 9)
        self.cols = ([("lane", "레인", 52), ("id", "페이지", 108), ("st", "상태", 92)]
                     + [(f"s{i}", STAGE_SHORT[i], 56) for i in range(len(STAGES))]
                     + [("el", "경과", 92), ("node", "현재 작업", 0)])
        self.head = tk.Canvas(self, height=self.RH, bg="#f5f5f5", highlightthickness=0)
        self.head.pack(fill="x")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.cv = tk.Canvas(body, bg="white", highlightthickness=0)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<MouseWheel>", lambda e: self.cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.rows: list[dict] = []
        self.sel: str | None = None
        self.el_items: dict[str, int] = {}

    def _x(self):
        x, out = 0, {}
        for key, _t, w in self.cols:
            out[key] = (x, w)
            x += w
        return out

    def set_rows(self, rows: list[dict], sel: str | None):
        self.rows, self.sel = rows, sel
        self.redraw()

    def redraw(self):
        W = max(self.cv.winfo_width(), 400)
        xs = self._x()
        nx, _ = xs["node"]
        xs["node"] = (nx, max(W - nx, 80))
        center = ("lane", "st", "el")
        self.head.delete("all")
        for key, title, _w in self.cols:
            x, w = xs[key]
            stage = key.startswith("s")
            mid = stage or key in center
            self.head.create_text(x + (w / 2 if mid else 6), self.RH / 2, text=title,
                                  anchor="center" if mid else "w",
                                  font=self.small if stage else self.bold, fill="#424242")
        self.head.create_line(0, self.RH - 1, W, self.RH - 1, fill="#bdbdbd")
        cv = self.cv
        cv.delete("all")
        self.el_items = {}
        for idx, r in enumerate(self.rows):
            y = idx * self.RH
            if r["key"] == self.sel:
                cv.create_rectangle(0, y, W, y + self.RH, fill="#e3f2fd", outline="")
            st = r["status"]
            color = STATUS_COLOR.get(st, "#333")
            strong = st in ("running", "paused") or st in FAILED
            f = self.bold if strong else self.font
            fg_id = "#212121" if st not in ("queued", "skipped") else "#9e9e9e"
            cy = y + self.RH / 2
            cv.create_text(xs["lane"][0] + xs["lane"][1] / 2, cy, text=r["lane"], font=self.small, fill="#757575")
            cv.create_text(xs["id"][0] + 6, cy, text=r["tobe_id"], anchor="w", font=f, fill=fg_id)
            cv.create_text(xs["st"][0] + xs["st"][1] / 2, cy, text=STATUS_TEXT.get(st, st), font=f, fill=color)
            for i, bs in enumerate(r.get("boxes") or ["todo"] * len(STAGES)):
                x, w = xs[f"s{i}"]
                fill, line = BOX[bs]
                if st in ("queued", "skipped") and bs == "todo":
                    line = "#e0e0e0"
                cv.create_rectangle(x + 10, y + 6, x + w - 10, y + self.RH - 6, fill=fill, outline=line,
                                    width=2 if bs == "cur" else 1)
            self.el_items[r["key"]] = cv.create_text(xs["el"][0] + xs["el"][1] - 6, cy, text=r.get("el", ""),
                                                     anchor="e", font=self.small,
                                                     fill=color if st == "running" else "#616161")
            cv.create_text(xs["node"][0] + 8, cy, text=r.get("node", ""), anchor="w", font=self.small,
                           fill=color if strong else "#616161")
            cv.create_line(0, y + self.RH - 1, W, y + self.RH - 1, fill="#f0f0f0")
        cv.configure(scrollregion=(0, 0, W, max(len(self.rows) * self.RH, 1)))

    def set_el(self, key: str, text: str):
        it = self.el_items.get(key)
        if it:
            self.cv.itemconfigure(it, text=text)

    def see(self, key: str):
        idx = next((i for i, r in enumerate(self.rows) if r["key"] == key), None)
        if idx is None or not self.rows:
            return
        top, bot = self.cv.yview()
        frac = idx / len(self.rows)
        if not top <= frac < bot:
            self.cv.yview_moveto(max(frac - 0.1, 0))

    def _click(self, e):
        idx = int(self.cv.canvasy(e.y) // self.RH)
        if 0 <= idx < len(self.rows):
            self.on_click(self.rows[idx]["key"])


def overview_rows(show_done: bool = True) -> list[dict]:
    """전체 목록 — 진행·판단대기·중단 + 레인 대기열 + (선택) 최근 완료.

    행: {key, lane, tobe_id, status, thread_id|None, started|None, ended|None, order}
    상태: running/paused/blocked/crashed/interrupted/ok/queued/skipped
    """
    c = connect()
    runs: list[tuple] = []
    if c is not None:
        try:
            runs = c.execute("SELECT thread_id, tobe_id, started_at, status, updated_at FROM runs "
                             "ORDER BY started_at DESC LIMIT 300").fetchall()
        except sqlite3.Error:
            runs = []
        finally:
            c.close()
    latest: dict[str, tuple] = {}
    for r in runs:                      # 페이지별 최신 실행
        latest.setdefault(r[1], r)
    rows: dict[str, dict] = {}
    lane_of: dict[str, str] = {}

    def add_run(r, lane=""):
        rows[r[1]] = {"key": r[1], "lane": lane, "tobe_id": r[1], "status": r[3], "thread_id": r[0],
                      "started": r[2], "ended": r[4] if r[3] != "running" else None}

    for ln in read_lanes():
        for tid in ln["ids"]:
            lane_of[tid] = ln["lane"]
            r = latest.get(tid)
            # 묶음 재실행은 계획 스레드를 재사용해 started_at 이 레인보다 이를 수 있다 → updated_at 도 본다
            if r and (r[2] >= ln["started_at"][:19] or (r[4] or "") >= ln["started_at"][:19]):
                add_run(r, ln["lane"])
            elif tid not in rows:
                st = "skipped" if ln.get("finished_at") else "queued"
                rows[tid] = {"key": tid, "lane": ln["lane"], "tobe_id": tid, "status": st,
                             "thread_id": None, "started": None, "ended": None}
    cutoff = datetime.now().timestamp() - SHOW_DONE_HOURS * 3600
    for tid, r in latest.items():
        if tid in rows:
            continue
        if r[3] in ACTIVE:
            add_run(r, lane_of.get(tid, ""))
        elif show_done:
            try:
                ts = datetime.fromisoformat(r[4] or r[2]).timestamp()
            except ValueError:
                continue
            if ts >= cutoff:
                add_run(r, lane_of.get(tid, ""))
    if not show_done:
        rows = {k: v for k, v in rows.items() if v["status"] not in ("ok", "skipped")}
    rank = {"running": 0, "paused": 1, "blocked": 2, "crashed": 2, "interrupted": 2, "planned": 3, "generated": 3,
            "queued": 3,
            "ok": 4, "skipped": 5}
    lane_pos = {tid: i for ln in read_lanes() for i, tid in enumerate(ln["ids"])}
    return sorted(rows.values(), key=lambda x: (rank.get(x["status"], 9), x["lane"],
                                                lane_pos.get(x["tobe_id"], 0),
                                                "" if x["started"] is None else x["started"]))


def summarize(rows: list[dict]) -> dict:
    s = {"running": 0, "queued": 0, "paused": 0, "failed": 0, "ok": 0}
    for r in rows:
        st = r["status"]
        if st in ("blocked", "crashed", "interrupted"):
            s["failed"] += 1
        elif st in s:
            s[st] += 1
    return s


STATUS_TEXT.update({"queued": "대기", "skipped": "미실행", "interrupted": "중단(사용자)",
                    "planned": "계획 완료", "generated": "연결 대기"})   # 묶음 실행(orchestrator.family)의 정지 지점
STATUS_COLOR.update({"queued": "#757575", "skipped": "#9e9e9e", "interrupted": "#c62828",
                     "planned": "#00838f", "generated": "#00838f"})


# ---------------------------------------------------------------- 화면
class App(tk.Tk):
    """위: 전체 목록(진행·대기·판단대기·중단·최근 완료) / 아래: 선택한 페이지 상세 타임라인.

    hide_on_close=True(트레이 모드)면 창 닫기 = 숨기기.
    """

    def __init__(self, want_id: str | None = None, hide_on_close: bool = False, start_hidden: bool = False):
        super().__init__()
        self.title("마이그레이션 진행 현황")
        self.geometry("1040x800")
        self.minsize(900, 600)
        self.font = ("맑은 고딕", 10)
        self.bold = ("맑은 고딕", 10, "bold")
        self.option_add("*Font", self.font)
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=24, font=self.font)
        style.configure("Treeview.Heading", font=self.bold)

        self.rows: list[dict] = []
        self.sel_key: str | None = want_id.upper() if want_id else None
        self.follow = tk.BooleanVar(value=want_id is None)
        self.show_done = tk.BooleanVar(value=True)
        self.thread_id: str | None = None
        self.tobe_id: str | None = None
        self.sig = None
        self.timeline: list[dict] = []
        self.result: dict | None = None
        self.run_status = "running"
        self.started = datetime.now()
        self._stage_cache: dict[tuple, tuple[str, str]] = {}
        self.on_summary = None          # 트레이가 요약 변화를 받는 콜백 (rows, summary)

        if hide_on_close:
            self.protocol("WM_DELETE_WINDOW", self.withdraw)
        if start_hidden:
            self.withdraw()

        # ── 상단 바
        top = ttk.Frame(self, padding=(8, 8, 8, 0))
        top.pack(fill="x")
        self.sum_lbl = tk.Label(top, font=("맑은 고딕", 11, "bold"), anchor="w")
        self.sum_lbl.pack(side="left")
        ttk.Checkbutton(top, text="항상 위", variable=(ontop := tk.BooleanVar(value=False)),
                        command=lambda: self.attributes("-topmost", ontop.get())).pack(side="right")
        ttk.Checkbutton(top, text=f"완료 표시(최근 {SHOW_DONE_HOURS}시간)", variable=self.show_done,
                        command=self.poll_once).pack(side="right", padx=6)
        ttk.Checkbutton(top, text="진행 중 따라가기", variable=self.follow).pack(side="right", padx=6)

        pan = ttk.PanedWindow(self, orient="vertical")
        pan.pack(fill="both", expand=True, padx=8, pady=(6, 0))

        # ── 전체 목록
        of = ttk.LabelFrame(pan, text=" 전체 현황 (진행 · 대기 · 판단대기 · 중단 · 완료) ")
        self.ov = Matrix(of, self.on_pick, self.font, self.bold)
        self.ov.pack(fill="both", expand=True, padx=4, pady=4)
        pan.add(of, weight=2)

        # ── 상세
        df = ttk.Frame(pan)
        head = ttk.Frame(df, padding=(0, 6))
        head.pack(fill="x")
        self.h_title = tk.Label(head, font=("맑은 고딕", 14, "bold"), anchor="w")
        self.h_title.pack(side="left")
        self.h_state = tk.Label(head, font=("맑은 고딕", 11, "bold"), anchor="w", padx=10)
        self.h_state.pack(side="left")
        self.h_time = tk.Label(head, anchor="e", fg="#555")
        self.h_time.pack(side="right")

        strip = ttk.Frame(df, padding=(0, 0, 0, 6))
        strip.pack(fill="x")
        self.stage_lbls = []
        for i, (name, _) in enumerate(STAGES):
            lb = tk.Label(strip, text=name, relief="flat", padx=4, pady=6, font=("맑은 고딕", 9),
                          bg="#eeeeee", fg="#9e9e9e")
            lb.grid(row=0, column=i, sticky="nsew", padx=1)
            strip.columnconfigure(i, weight=1)
            self.stage_lbls.append(lb)

        inner = ttk.PanedWindow(df, orient="vertical")
        inner.pack(fill="both", expand=True)
        tf = ttk.Frame(inner)
        self.tree = ttk.Treeview(tf, columns=("t", "stage", "node", "dur"), show="headings")
        for col, txt, w, anc in (("t", "시작", 70, "center"), ("stage", "단계", 110, "w"),
                                 ("node", "작업", 260, "w"), ("dur", "소요", 110, "e")):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=anc, stretch=(col == "node"))
        self.tree.tag_configure("run", foreground="#1565c0", font=self.bold)
        self.tree.tag_configure("fail", foreground="#c62828", font=self.bold)
        self.tree.tag_configure("wait", foreground="#e65100", font=self.bold)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        inner.add(tf, weight=3)

        lf = ttk.LabelFrame(inner, text=" 진행 기록 (STATUS) · 경고 ")
        self.log = tk.Text(lf, height=7, wrap="word", relief="flat", bg="#fafafa", font=("맑은 고딕", 9))
        self.log.pack(fill="both", expand=True, padx=4, pady=4)
        for sym, color in LINE_COLOR:
            self.log.tag_configure(sym, foreground=color)
        self.log.tag_configure("hint", foreground="#e65100", font=("맑은 고딕", 9, "bold"))
        inner.add(lf, weight=2)
        pan.add(df, weight=5)

        bot = ttk.Frame(self, padding=8)
        bot.pack(fill="x")
        ttk.Button(bot, text="로그 폴더 열기", command=lambda: os.startfile(LOGS)).pack(side="left")
        ttk.Button(bot, text="결과표 열기", command=self.open_table).pack(side="left", padx=6)
        self.foot = ttk.Label(bot, foreground="#888")
        self.foot.pack(side="right")

        self.poll()
        self.tick()

    # ---------- 전체 목록 ----------
    def poll_once(self):
        self.rows = overview_rows(self.show_done.get())
        summ = summarize(self.rows)
        parts = [f"진행 {summ['running']}", f"대기 {summ['queued']}"]
        if summ["paused"]:
            parts.append(f"판단대기 {summ['paused']}")
        if summ["failed"]:
            parts.append(f"중단 {summ['failed']}")
        parts.append(f"완료 {summ['ok']}")
        self.sum_lbl.config(text="  ·  ".join(parts),
                            fg="#c62828" if summ["failed"] else "#e65100" if summ["paused"] else "#1565c0")
        self.render_overview()
        if self.on_summary:
            self.on_summary(self.rows, summ)
        # 선택: 따라가기면 진행 중 첫 행, 아니면 유지
        keys = [r["key"] for r in self.rows]
        if self.follow.get():
            run = next((r["key"] for r in self.rows if r["status"] == "running"), None)
            if run:
                self.sel_key = run
        if self.sel_key not in keys:
            self.sel_key = keys[0] if keys else None
        self.ov.set_rows(self.rows, self.sel_key)
        if self.sel_key:
            self.ov.see(self.sel_key)
        self.select_row()
        self.foot.config(text=f"{datetime.now():%H:%M:%S} 갱신 · {POLL_MS // 1000}초마다 자동")

    def poll(self):
        try:
            self.poll_once()
        finally:
            self.after(POLL_MS, self.poll)

    def progress(self, r: dict) -> tuple[list[str], str]:
        wal = ORCH_DB.with_name(ORCH_DB.name + "-wal")
        live = r["status"] == "running" and wal.exists()
        sig = (r["thread_id"], r["status"], wal.stat().st_mtime if live else 0)
        if sig not in self._stage_cache:
            self._stage_cache = {k: v for k, v in self._stage_cache.items() if k[0] != r["thread_id"]}
            self._stage_cache[sig] = run_progress(r["thread_id"], r["status"])
        return self._stage_cache[sig]

    def render_overview(self):
        for r in self.rows:
            r["boxes"], r["node"] = self.progress(r)
            r["el"] = self.elapsed(r)

    @staticmethod
    def elapsed(r: dict) -> str:
        if not r["started"]:
            return ""
        try:
            s = datetime.fromisoformat(r["started"])
            e = datetime.fromisoformat(r["ended"]) if r["ended"] else datetime.now()
        except ValueError:
            return ""
        return ("▶ " if r["status"] == "running" else "") + fmt_dur((e - s).total_seconds())

    def on_pick(self, key: str):
        if key == self.sel_key:
            return
        self.sel_key = key
        if next((r for r in self.rows if r["key"] == key and r["status"] == "running"), None) is None:
            self.follow.set(False)
        self.ov.set_rows(self.rows, self.sel_key)
        self.select_row()

    def select_row(self):
        r = next((x for x in self.rows if x["key"] == self.sel_key), None)
        if r is None:
            self.h_title.config(text="실행 기록 없음")
            return
        if r["thread_id"] is None:
            self.thread_id, self.tobe_id, self.sig = None, r["tobe_id"], None
            self.timeline, self.result = [], None
            self.run_status = r["status"]
            self.tree.delete(*self.tree.get_children())
            self.h_title.config(text=r["tobe_id"])
            self.h_state.config(text=STATUS_TEXT.get(r["status"]), fg=STATUS_COLOR.get(r["status"], "#333"))
            self.h_time.config(text=f"레인 {r['lane']} 대기열 — 앞 작업이 끝나면 시작")
            for lb in self.stage_lbls:
                lb.config(bg="#eeeeee", fg="#9e9e9e", font=("맑은 고딕", 9))
            self.log.config(state="normal")
            self.log.delete("1.0", "end")
            self.log.insert("end", "아직 시작 전입니다.\n")
            self.log.config(state="disabled")
            return
        if r["thread_id"] != self.thread_id:
            self.thread_id = r["thread_id"]
            self.sig = None
        self.refresh(r)

    # ---------- 상세 ----------
    def refresh(self, r: dict):
        tobe_id = r["tobe_id"]
        files = [ORCH_DB, ORCH_DB.with_name(ORCH_DB.name + "-wal"), LOGS / f"{tobe_id}_STATUS.md",
                 LOGS / f"{tobe_id}_RESULT.json"]
        sig = (self.thread_id, r["status"], tuple(f.stat().st_mtime if f.exists() else 0 for f in files))
        if sig == self.sig:
            return
        self.sig = sig
        self.timeline = node_timeline(self.thread_id)
        self.result = read_result(tobe_id, self.thread_id)
        self.run_status = (self.result or {}).get("status") or r["status"]
        self.tobe_id = tobe_id
        self.started = datetime.fromisoformat(r["started"])
        self.render_tree()
        self.render_log()
        self.tick(once=True)

    def render_tree(self):
        self.tree.delete(*self.tree.get_children())
        last_run = None
        for e in self.timeline:
            n = e["node"]
            stage = STAGES[STAGE_OF[n]][0] if n in STAGE_OF else "-"
            tag = ()
            label = LABEL.get(n, n) + (f"  ×{e['count']} 병렬" if e.get("count", 1) > 1 else "")
            if e["end"] is None:
                tag = {"running": ("run",), "paused": ("wait",)}.get(self.run_status, ("fail",))
            elif e.get("error"):
                tag, label = ("wait",), label + "  (실패 → 재개)"
            iid = self.tree.insert("", "end", values=(e["start"].strftime("%H:%M:%S"), stage,
                                                      label, ""), tags=tag)
            e["iid"] = iid
            last_run = iid
        if last_run:
            self.tree.see(last_run)

    def render_log(self):
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        for ln in read_status_lines(self.tobe_id):
            tag = next((s for s, _ in LINE_COLOR if s in ln[:12]), None)
            self.log.insert("end", ln + "\n", (tag,) if tag else ())
        for e in self.timeline:
            if e.get("error"):
                self.log.insert("end", f"✖ {LABEL.get(e['node'], e['node'])} 오류: {e['error'][:300]}\n", ("❌",))
        if self.run_status == "paused":
            self.log.insert("end", f"\n▶ 사람 판단이 필요합니다: /migrate-asis-lg resume {self.tobe_id} "
                                   "--action recheck|proceed|abort\n", ("hint",))
        elif self.run_status in ("blocked", "crashed", "interrupted"):
            self.log.insert("end", f"\n▶ 실패 노드부터 다시: /migrate-asis-lg resume {self.tobe_id}\n", ("hint",))
        warns = (self.result or {}).get("warnings") or []
        if warns:
            self.log.insert("end", f"\n⚠ 경고 {len(warns)}건\n", ("⚠",))
            for w in warns:
                self.log.insert("end", f"  · {w if isinstance(w, str) else json.dumps(w, ensure_ascii=False)}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def tick(self, once: bool = False):
        # 목록의 경과 칸 (진행 중만 초 단위 갱신)
        for r in self.rows:
            if r["status"] == "running":
                self.ov.set_el(r["key"], self.elapsed(r))
        if self.thread_id and self.tobe_id:
            now = datetime.now()
            st = self.run_status
            for e in self.timeline:
                if "iid" not in e or not self.tree.exists(e["iid"]):
                    continue
                if e["end"] is not None:
                    txt = fmt_dur((e["end"] - e["start"]).total_seconds())
                elif st == "running":
                    txt = "▶ " + fmt_dur((now - e["start"]).total_seconds())
                else:
                    txt = {"paused": "⏸ 대기", "ok": "완료", "planned": "⏸ 묶음 차례 대기",
                           "generated": "⏸ 묶음 차례 대기"}.get(st, "✖ 중단")
                self.tree.set(e["iid"], "dur", txt)
            self.h_title.config(text=self.tobe_id)
            self.h_state.config(text=STATUS_TEXT.get(st, st), fg=STATUS_COLOR.get(st, "#333"))
            end = None
            if st != "running":
                end = max((e["end"] or e["start"] for e in self.timeline), default=self.started)
            self.h_time.config(text=f"시작 {self.started:%H:%M}  ·  경과 "
                                    f"{fmt_dur(((end or now) - self.started).total_seconds())}")
            cur = None
            done_upto = -1
            for e in self.timeline:
                si = STAGE_OF.get(e["node"])
                if si is None:
                    continue
                if e["end"] is None:
                    cur = si if cur is None else min(cur, si)
                else:
                    done_upto = max(done_upto, si)
            for i, lb in enumerate(self.stage_lbls):
                if st == "ok" or (cur is not None and i < cur) or (cur is None and i <= done_upto):
                    lb.config(bg="#c8e6c9", fg="#1b5e20", font=("맑은 고딕", 9))
                elif cur == i:
                    bg = {"running": "#bbdefb", "paused": "#ffe0b2"}.get(st, "#ffcdd2")
                    fg = {"running": "#0d47a1", "paused": "#e65100"}.get(st, "#b71c1c")
                    lb.config(bg=bg, fg=fg, font=("맑은 고딕", 9, "bold"))
                else:
                    lb.config(bg="#eeeeee", fg="#9e9e9e", font=("맑은 고딕", 9))
        if not once:
            self.after(1000, self.tick)

    def open_table(self):
        if not self.tobe_id:
            return
        for name in (f"{self.tobe_id}_STATUSTABLE.md", f"{self.tobe_id}_STATUS.md"):
            p = LOGS / name
            if p.exists():
                os.startfile(p)
                return

    def show(self):
        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))
        self.focus_force()


def dpi_aware():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001 — DPI 설정 실패는 화면이 약간 흐릴 뿐
        pass


def main():
    dpi_aware()
    App(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()


if __name__ == "__main__":
    main()
