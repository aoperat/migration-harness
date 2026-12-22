"""CLI — python -m orchestrator run -- <인자> | resume <TOBE_ID> [--action ...] | status <TOBE_ID> | graph"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from datetime import datetime

from langgraph.types import Command

from .adapters.mssql import MssqlReader, MssqlWriter, UnavailableMssql
from .nodes.register import ALLOWED_PROCS
from .args import ArgsError, MigrationArgs, parse_args
from .config import REPO_ROOT, ConfigError, load_config, load_db_connection_string
from .driver import EXIT_BLOCKED, drive
from .graphs.main import Deps, build_main_graph, status_log
from .locks import LockBusy, acquire, release
from .runner import ClaudeCliRunner
from .runs import LOCK_DIR, latest_thread, new_thread_id, open_store, record_run


def make_deps() -> Deps:
    """설정 누락·오류는 모두 ConfigError로 모은다 — main()이 traceback 대신 '❌ 설정 오류' + exit 2로 처리."""
    try:
        config = load_config()
        mcp = REPO_ROOT / "orchestrator" / "mcp.json"
        cs = load_db_connection_string()
        runner = ClaudeCliRunner(REPO_ROOT, mcp_config=mcp if mcp.exists() else None)
    except ConfigError:
        raise
    except FileNotFoundError as e:
        raise ConfigError(f"설정 파일 없음: {e.filename or e}") from e
    except ValueError as e:                     # 예: claude 실행 파일이 .cmd/.bat
        raise ConfigError(str(e)) from e
    mssql = MssqlReader(cs) if cs else UnavailableMssql("tools/.db-config.json 없음")
    writer = MssqlWriter(cs, allowed=ALLOWED_PROCS) if cs else None   # GC-061 — 등록 SP 2개만 쓰기 허용
    return Deps(config=config, runner=runner, mssql=mssql, writer=writer)


def _strip_leading_dashdash(raw: list[str]) -> list[str]:
    """`run -- <인자>`의 구분자 `--` 하나만 제거 — 특이사항 안의 `--`는 보존."""
    return raw[1:] if raw and raw[0] == "--" else raw


def cmd_run(raw: list[str]) -> int:
    text = " ".join(_strip_leading_dashdash(raw))
    try:
        args = parse_args(text)
    except ArgsError as e:
        print(f"❌ 인자 오류: {e}", file=sys.stderr)
        return EXIT_BLOCKED
    deps = make_deps()
    try:
        lock = acquire(LOCK_DIR, args.base_id, args.tobe_id)
    except LockBusy as e:
        print(f"❌ 같은 부모({args.base_id}) 실행 중 — {e.info}", file=sys.stderr)
        return EXIT_BLOCKED
    try:
        conn, saver = open_store()
        app = build_main_graph(deps).compile(checkpointer=saver)
        thread_id = new_thread_id(args.tobe_id, datetime.now())
        status_log(deps, args.tobe_id).init(args.tobe_id, args.asis_id)   # 새 실행만 STATUS를 새로 쓴다
        record_run(conn, thread_id, args.tobe_id, "running", datetime.now())
        print(f"thread_id={thread_id}")
        return drive(app, {"args": asdict(args)}, thread_id, conn, deps, args.tobe_id)
    finally:
        release(lock)


def _load_thread(conn, app, tobe_id: str):
    found = latest_thread(conn, tobe_id)
    if not found:
        return None
    thread_id, status = found
    return thread_id, status, app.get_state({"configurable": {"thread_id": thread_id}})


def _snap_args(snap) -> dict | None:
    return (snap.values or {}).get("args")


def _is_paused(snap) -> bool:
    """대기 중인 interrupt가 있는가 — 있으면 Command(resume=action)으로만 재개해야 한다."""
    return any(getattr(t, "interrupts", ()) for t in snap.tasks)


def _resume_value(action: str | None, note: str | None) -> str | None:
    """interrupt 재개 값 — note 가 있으면 "action|note"."""
    if not action:
        return None
    return f"{action}|{note}" if note else action


LOCK_TTL_S = 6 * 3600     # CLI lock acquire 는 프로세스가 곧 종료되므로 pid 대신 만료시각으로 유효성 판단


def cmd_lock(op: str, base_id: str, tobe_id: str) -> int:
    if op == "acquire":
        try:
            acquire(LOCK_DIR, base_id, tobe_id, ttl_s=LOCK_TTL_S)
        except LockBusy as e:
            print(f"❌ 같은 부모({base_id}) 실행 중 — {e.info}", file=sys.stderr)
            return EXIT_BLOCKED
        print(f"lock acquired: {base_id} ({tobe_id})")
        return 0
    release(LOCK_DIR / f"{base_id}.lock", tobe_id=tobe_id)
    print(f"lock released: {base_id} ({tobe_id})")
    return 0


def cmd_resume(tobe_id: str, action: str | None, note: str | None = None) -> int:
    deps = make_deps()
    conn, saver = open_store()
    app = build_main_graph(deps).compile(checkpointer=saver)
    loaded = _load_thread(conn, app, tobe_id)
    if not loaded:
        print(f"❌ {tobe_id} 실행 이력 없음", file=sys.stderr)
        return EXIT_BLOCKED
    args_d = _snap_args(loaded[2])
    if not args_d:
        print(f"❌ {tobe_id} 체크포인트에 args 없음(thread={loaded[0]}) — 새 실행은 run", file=sys.stderr)
        return EXIT_BLOCKED
    args = MigrationArgs(**args_d)
    try:
        lock = acquire(LOCK_DIR, args.base_id, args.tobe_id)
    except LockBusy as e:
        print(f"❌ 같은 부모({args.base_id}) 실행 중 — {e.info}", file=sys.stderr)
        return EXIT_BLOCKED
    try:
        # 잠금 후 재조회 — 확인~획득 사이에 다른 실행이 새 thread를 만들었거나 진행시켰을 수 있다
        thread_id, status, snap = _load_thread(conn, app, tobe_id)
        if not _snap_args(snap):
            print(f"❌ {tobe_id} 체크포인트에 args 없음(thread={thread_id}) — 새 실행은 run", file=sys.stderr)
            return EXIT_BLOCKED
        if not snap.next:
            print(f"❌ {tobe_id} 이미 종료(status={status}) — 새 실행은 run (thread={thread_id})", file=sys.stderr)
            return EXIT_BLOCKED
        paused = _is_paused(snap)
        if paused and not action:
            print(f"❌ {tobe_id} 사람 판단 대기 중 — --action recheck|proceed|abort 필요", file=sys.stderr)
            return EXIT_BLOCKED
        if not paused and action:
            print(f"❌ --action은 사람 판단 대기(paused) 상태에서만 사용 — 현재 status={status}, "
                  f"--action 없이 resume 하라", file=sys.stderr)
            return EXIT_BLOCKED
        status_log(deps, tobe_id).append("↻", f"재개 — 다음 노드 {list(snap.next)}"
                                             + (f", action={action}" if action else ""))
        graph_input = Command(resume=_resume_value(action, note)) if action else None
        return drive(app, graph_input, thread_id, conn, deps, tobe_id)
    finally:
        release(lock)


def cmd_status(tobe_id: str) -> int:
    conn, saver = open_store()
    found = latest_thread(conn, tobe_id)
    if not found:
        print(f"{tobe_id}: 실행 이력 없음")
        return 0
    thread_id, status = found
    app = build_main_graph(make_deps()).compile(checkpointer=saver)
    snap = app.get_state({"configurable": {"thread_id": thread_id}})
    print(f"{tobe_id}: thread={thread_id} status={status} next={list(snap.next)}")
    return 0


def cmd_graph() -> int:
    print(build_main_graph(make_deps()).compile().get_graph().draw_mermaid())
    return 0


def _spawn_tray() -> None:
    """진행 현황 트레이 아이콘(tools/migrate-tray.pyw)을 띄운다 — 이미 떠 있으면 트레이 쪽 mutex 가 바로 끝낸다.
    MIGRATE_TRAY=0 이거나 테스트 중이면 생략. 실패해도 마이그레이션은 그대로 진행."""
    if os.environ.get("MIGRATE_TRAY", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST") or os.name != "nt":
        return
    tray = Path(__file__).resolve().parent.parent / "tools" / "migrate-tray.pyw"
    if not tray.is_file():
        return
    try:
        subprocess.Popen(["pyw", "-3.14", str(tray)], creationflags=0x00000008 | 0x00000200,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, cwd=str(tray.parent.parent))
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="orchestrator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("raw", nargs=argparse.REMAINDER)
    rs = sub.add_parser("resume")
    rs.add_argument("tobe_id")
    rs.add_argument("--action", choices=["recheck", "proceed", "abort"])
    rs.add_argument("--note")
    lk = sub.add_parser("lock")
    lk.add_argument("op", choices=["acquire", "release"])
    lk.add_argument("base_id")
    lk.add_argument("tobe_id")
    sub.add_parser("status").add_argument("tobe_id")
    sub.add_parser("family").add_argument("rest", nargs=argparse.REMAINDER)   # 묶음(부모+자식) 실행 — orchestrator/family.py
    sub.add_parser("graph")
    ns = ap.parse_args(argv)
    if ns.cmd in ("run", "resume", "family"):
        _spawn_tray()
    if ns.cmd == "family":
        from .family import main as family_main   # 지연 import — family 가 __main__.make_deps 를 쓴다
        return family_main(ns.rest)
    try:
        if ns.cmd == "run":
            return cmd_run(ns.raw)
        if ns.cmd == "resume":
            return cmd_resume(ns.tobe_id, ns.action, ns.note)
        if ns.cmd == "lock":
            return cmd_lock(ns.op, ns.base_id, ns.tobe_id)
        if ns.cmd == "status":
            return cmd_status(ns.tobe_id)
        return cmd_graph()
    except ConfigError as e:
        print(f"❌ 설정 오류: {e}", file=sys.stderr)
        return EXIT_BLOCKED
    except KeyboardInterrupt:
        print("⛔ 사용자 중단 — RESULT/runs에 interrupted 기록, resume 으로 재개 가능", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
