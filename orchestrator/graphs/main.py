"""메인 그래프 (설계 §4.1). START → preflight → core → sp_exec_compare(GC-062) → verifier(Step 4.7) → post(빌드·등록) → finalize → END.

하위 구간은 add_core/add_verifier/add_post 가 노드를 메인 그래프에 직접 등록한다(compiled subgraph 금지).
구간 경계는 빈 통과 노드(verifier_entry·post_entry) — add_verifier 는 entry 노드에 조건 엣지를, add_post 는 일반 엣지를 건다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph

from ..adapters.logs import StatusLog
from ..adapters.tracker import get_exec_path
from ..args import MigrationArgs
from ..config import Config
from ..errors import FatalNodeError
from ..nodes.common import passthrough as _pass
from ..nodes.kin import KIN_LABEL, kin_context, kin_warning
from ..nodes.post import finalize_node
from ..nodes.spexec import sp_exec_compare_node
from ..nodes.sync import sync_tobe  # nodes.post 는 graphs.main.status_log 를 함수 안에서 지연 import — 순환 없음
from ..runner import Runner
from ..state import MigrationState
from .core import add_core
from .post import add_post
from .verifier import add_verifier


@dataclass
class Deps:
    config: Config
    runner: Runner
    mssql: Any                                 # MssqlReader | UnavailableMssql | 테스트 대역 (ping() 필요)
    clock: Callable[[], datetime] = datetime.now
    writer: Any = None                         # MssqlWriter | None — None 이면 register 노드가 ⏭ (쓰기 불가, GC-061)


def status_log(deps: Deps, tobe_id: str) -> StatusLog:
    return StatusLog(deps.config.paths.logs_root / f"{tobe_id}_STATUS.md", deps.clock)


def _ymdhm(deps: Deps) -> str:
    return f"{deps.clock():%Y-%m-%d %H:%M}"


def make_preflight(deps: Deps):
    def preflight(state: MigrationState) -> dict:
        # STATUS는 append만 — 헤더 생성(init, 파일 truncate)은 새 실행 시 cmd_run 담당. resume 시 이력 보존.
        log = status_log(deps, state["args"]["tobe_id"])
        if not deps.mssql.ping():
            detail = "MSSQL SELECT 1 실패 — tools/.db-config.json·네트워크·서버 상태 확인"
            err = getattr(deps.mssql, "last_error", "")
            if err:
                detail += f" — {err}"
            raise FatalNodeError("DB_FAIL", detail)
        log.append("✔", "preflight — DB 연결 확인")
        # flags 스냅샷 규약: 이후 노드(Plan 2~)는 플래그를 반드시 state["flags"]에서 읽는다.
        # deps.config.flags를 직접 읽으면 resume 시 바뀐 config.md가 반영돼 "실행 시점 스냅샷" 목적이 깨진다.
        out = {"start_time": _ymdhm(deps), "status": "running", "flags": asdict(deps.config.flags), "exec_path": "langgraph"}
        warnings: list[str] = []
        prev = _prev_exec_path(deps, state["args"]["tobe_id"])
        if prev in ("core", "prose"):
            warnings.append(f"경로 전환({prev}→langgraph) — 재생성 주의")
        # GC-060 — TOBE 를 원격 최신으로 받은 뒤 생성한다 (받기 전용·실패는 경고). 플래그는 방금 뜬 스냅샷에서 읽는다.
        sync = sync_tobe(deps, {**state, "flags": out["flags"]})
        out["tobe_sync"] = sync["tobe_sync"]
        warnings.extend(sync.get("warnings") or [])
        log.append("✔" if sync["tobe_sync"].get("ran") else "⏭", f"TOBE 동기화 — {sync['tobe_sync'].get('status')}")
        # GC-079 — 부모와 함께 요청된 것인지 여기서 바로 잰다 (장부·tracker 읽기 전용, 실행은 막지 않음)
        a = state["args"]
        kin = kin_context(deps.config.paths.db_path, a["tobe_id"], MigrationArgs(**a).base_id, a.get("notes") or "")
        out["kin"] = kin
        log.append("✔" if kin["known"] else "⏭", f"묶음 판정 — {KIN_LABEL[kin['case']]}"
                                                  + (f" [{', '.join(kin['co_requested'])}]" if kin["co_requested"] else ""))
        kw = kin_warning(kin, a["tobe_id"])
        if kw:
            warnings.append(kw)
        if warnings:
            out["warnings"] = warnings
        return out
    return preflight


def _prev_exec_path(deps: Deps, tobe_id: str) -> str | None:
    """tracker 에 남은 이전 실행 경로. DB 없음·스키마 불일치·잠금 등 오류는 무시(경고 생략)."""
    db = deps.config.paths.db_path
    try:
        return get_exec_path(db, tobe_id) if db.is_file() else None
    except Exception:  # noqa: BLE001
        return None


def build_main_graph(deps: Deps) -> StateGraph:
    g = StateGraph(MigrationState)
    g.add_node("preflight", make_preflight(deps))
    g.add_node("verifier_entry", _pass)
    g.add_node("post_entry", _pass)
    g.add_node("finalize", finalize_node(deps))
    g.add_node("sp_exec_compare", sp_exec_compare_node(deps))   # GC-062 — Phase 3 뒤·verifier 앞
    g.add_edge(START, "preflight")
    add_core(g, deps, entry="preflight", exit_="sp_exec_compare")
    g.add_edge("sp_exec_compare", "verifier_entry")
    add_verifier(g, deps, entry="verifier_entry", exit_="post_entry")
    add_post(g, deps, entry="post_entry", exit_="finalize")
    g.add_edge("finalize", END)
    return g
