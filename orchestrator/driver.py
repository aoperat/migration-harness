"""그래프 실행 드라이버 — 종료 경로 단일화 (설계 §5.3).

exit 0 ok / 1 crash(checkpoint 보존, resume 가능; Ctrl-C는 interrupted 기록 후 재raise) / 2 blocked(FatalNodeError, resume 시 실패 노드만 재실행) / 3 paused(interrupt).
"""
from __future__ import annotations

import sqlite3
import sys
from typing import Any

from .adapters.logs import write_result
from .errors import FatalNodeError
from .graphs.main import Deps, status_log
from .runs import set_run_status

EXIT_OK, EXIT_CRASH, EXIT_BLOCKED, EXIT_PAUSED = 0, 1, 2, 3
# 그래프가 state["status"]로 끝낸 경우의 종료 코드. 표에 없는 값(blocked·running 등)은 EXIT_BLOCKED.
EXIT_BY_STATUS = {"ok": EXIT_OK, "paused": EXIT_PAUSED}


def _public(state: dict) -> dict:
    return {k: v for k, v in state.items() if not k.startswith("__")}


def _safe(what: str, fn, *args) -> None:
    """종료 기록(STATUS·RESULT·runs) 실패가 원래 결과(종료 코드·예외)를 가리지 않게 한다."""
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ {what} 기록 실패 — {type(e).__name__}: {e}", file=sys.stderr)


def _stamp_thread(path, thread_id: str) -> None:
    """finalize 는 thread_id 를 모른다(state 키 아님) — 상태표 첫 머리의 `thread=?` 를 실제 thread_id 로 치환."""
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        if "thread=?" in text:
            path.write_text(text.replace("thread=?", f"thread={thread_id}", 1), encoding="utf-8", newline="")


def drive(app, graph_input: Any, thread_id: str, conn: sqlite3.Connection, deps: Deps, tobe_id: str) -> int:
    cfg = {"configurable": {"thread_id": thread_id}}
    result_path = deps.config.paths.logs_root / f"{tobe_id}_RESULT.json"
    log = status_log(deps, tobe_id)

    def finish(status: str, payload: dict, code: int) -> int:
        _safe("RESULT.json", write_result, result_path, {"status": status, "thread_id": thread_id, **payload})
        _safe("STATUSTABLE thread", _stamp_thread, deps.config.paths.logs_root / f"{tobe_id}_STATUSTABLE.md", thread_id)
        _safe("runs 상태", set_run_status, conn, thread_id, status, deps.clock())
        return code

    try:
        out = app.invoke(graph_input, cfg)
    except FatalNodeError as e:
        _safe("STATUS", log.append, "❌", f"중단 — {e.reason}: {e.detail} (resume {tobe_id} 로 실패 노드부터 재실행)")
        return finish("blocked", {"reason": e.reason, "detail": e.detail}, EXIT_BLOCKED)
    except Exception as e:  # noqa: BLE001 — 크래시도 RESULT를 남기고 checkpoint를 보존한다
        _safe("STATUS", log.append, "❌", f"크래시 — {type(e).__name__}: {e} (resume 가능)")
        return finish("crashed", {"error": f"{type(e).__name__}: {e}"}, EXIT_CRASH)
    except BaseException as e:  # KeyboardInterrupt·SystemExit — 기록만 남기고 그대로 전파
        _safe("STATUS", log.append, "⛔", f"중단(인터럽트) — {type(e).__name__} (resume {tobe_id} 로 재개 가능)")
        finish("interrupted", {"error": type(e).__name__}, EXIT_CRASH)
        raise

    if out.get("__interrupt__"):
        payload = [i.value for i in out["__interrupt__"]]
        _safe("STATUS", log.append, "⏸",
              f"사람 판단 대기 — python -m orchestrator resume {tobe_id} --action recheck|proceed|abort")
        return finish("paused", {"interrupt": payload}, EXIT_PAUSED)

    state = _public(out)
    status = state.pop("status", "ok")
    if status == "blocked" and state.get("block_reason") and "reason" not in state:
        state["reason"] = state["block_reason"]  # interrupt abort — 커맨드는 FatalNodeError 와 같은 reason 키를 읽는다
    return finish(status, state, EXIT_BY_STATUS.get(status, EXIT_BLOCKED))
