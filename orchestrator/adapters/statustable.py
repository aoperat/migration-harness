"""{TOBE_ID}_STATUSTABLE.md — migrate-asis.md '최종 상태 표' 형식 + 미구현/플래그/잔존 표기(스펙 §2.4)."""
from __future__ import annotations

from pathlib import Path

UNIMPLEMENTED = "미구현(Plan 3)"


def _phase(state: dict, key: str) -> str:
    p2 = state.get("phase2") or {}
    p1 = state.get("p1") or {}
    if key == "phase1":
        return "✅" if p1 else "❌"
    if key in ("a", "b", "c"):
        if p1.get("backendSkip") and key in ("a", "c"):
            return "⏭ 생략(출력전용)"
        if not p2.get(key):
            # 2c: 라우팅(sp_sig/sp_own)을 지나갔는데 산출이 없으면 신규 SP 없음(재사용만)
            if key == "c" and (state.get("sp_sig") or state.get("sp_own")):
                return "⏭ 재사용만"
            return "❌"
        chk = state.get(f"check_{key}") or {}
        if chk and chk.get("pass") is False:
            return f"⚠️ 잔존 {chk.get('fail', '?')}"
        return "✅"
    return "❓"


def _answer_key(state: dict) -> str:
    """listed 는 정수(len(names)), notInList·unused 는 리스트. given=False 는 '조회 안 함'."""
    pl = state.get("pl_sp")
    if not pl:
        return "❓"
    if pl.get("given") is False:
        return "❓ (미조회)"
    return f"목록 {pl.get('listed', 0)} · 불일치 {len(pl.get('notInList') or [])} · 미사용 {len(pl.get('unused') or [])}"


def render_status_table(state: dict) -> str:
    a = state.get("args", {})
    scan = state.get("scan") or {}
    build = state.get("build") or {}
    flags = state.get("flags") or {}
    build_cell = (build.get("status") or "❓") if flags.get("step5_build") else "⏭ (플래그)"
    if not scan:
        scan_cell = "❓"
    elif scan.get("ran") is False:  # 스펙 §2.4 — 미실행은 숫자 대신 사유
        scan_cell = f"⚠️ 미검사 ({scan.get('reason') or '사유 미상'})"
    else:
        scan_cell = f"pass {scan.get('pass', '?')} / fail {scan.get('fail', '?')} / CH {scan.get('critical_high', '?')}"
    rows = [
        ("TOBE 동기화", (state.get("tobe_sync") or {}).get("status", "❓")),
        ("Phase 1", _phase(state, "phase1")), ("Phase 2a", _phase(state, "a")), ("Phase 2b", _phase(state, "b")),
        ("Phase 2c", _phase(state, "c")), ("Phase 3", "✅" if state.get("p3") else "❌"),
        ("scan", scan_cell),
        ("SP 실행동치", (state.get("sp_exec") or {}).get("status", "❓")),
        ("검증(4.7)", (state.get("verifier") or {}).get("verdict", "❓")),
        ("정답지(GC-054)", _answer_key(state)),
        ("빌드", build_cell), ("등록", (state.get("register") or {}).get("status", "❓")), ("Playwright", UNIMPLEMENTED),
        ("난이도", str((state.get("p1") or {}).get("difficulty", "?"))),
        ("소요시간", f"{state.get('start_time', '?')} → {state.get('end_time', '?')}"),
    ]
    head = (
        f"# {a.get('tobe_id', '?')} 최종 상태\n\n"
        f"경로: langgraph · thread={state.get('thread_id', '?')}\n\n| 단계 | 상태 |\n|---|---|\n"
    )
    return head + "\n".join(f"| {k} | {v} |" for k, v in rows) + "\n"


def write_status_table(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_status_table(state), encoding="utf-8", newline="")
