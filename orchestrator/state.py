"""그래프 State (설계 §5.1). 모든 값은 JSON 직렬화 가능한 dict/list/str/int/bool — checkpoint 안정성."""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict


def merge_dict(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


class MigrationState(TypedDict, total=False):
    # 입력 (preflight 이후 불변)
    args: dict                 # asdict(MigrationArgs)
    flags: dict                # asdict(Flags) — 실행 시점 스냅샷 (resume 시 config 변경 영향 차단)
    # 시간·계측
    start_time: str
    phase3_end_time: str
    end_time: str
    metrics: Annotated[list[dict], operator.add]
    # Plan 2 — 스펙 §5
    exec_path: str
    tobe_sync: dict            # GC-060 — preflight 의 TOBE 자동 동기화 결과 (nodes/sync.py)
    kin: dict                  # GC-079 — preflight 의 묶음 판정 (nodes/kin.py)
    sp_exec: dict              # GC-062 — ASIS↔TOBE SP 실행 동치 비교 결과 (nodes/spexec.py)
    facts: dict
    asis_model: dict           # ASIS .aspx(.cs) 정규식 추출 + SPEC 체크리스트 (nodes/asis_model.py, ⑤-lite)
    pl_sp: dict
    equiv: dict
    missing_pre: dict
    missing_post: dict
    missing_ack: bool
    missing_decision: str
    sp_sig: dict
    sp_check: dict
    sig_all: Annotated[dict, merge_dict]
    check_a: Annotated[dict, merge_dict]
    check_b: Annotated[dict, merge_dict]
    fix_rounds: Annotated[dict, merge_dict]
    verifier_dims: Annotated[list[dict], operator.add]
    pl_conflict_override: bool
    orphan_ack: bool
    orphan_note: str           # ORPHAN proceed 의 --note (record 가 tracker.notes 에 남긴다)
    # core (Plan 2)
    p1: dict
    gate: dict | None
    gate_lite: dict | None
    gate_auto_fixed: bool
    gate_overridden: bool
    sp_own: dict
    phase2: Annotated[dict, merge_dict]
    p3: dict
    layout: dict | None
    sp_protect: dict
    # verify_fix (Plan 3)
    scan: dict
    cs_compile: dict
    scan_residual: int
    cs_residual: int
    # 후속 (Plan 3~5)
    reach: dict
    verifier: dict
    cs_recompile: dict
    build: dict
    register: dict
    playwright: dict
    # 진행
    status: str                # running | ok | blocked | paused
    block_reason: str
    warnings: Annotated[list[str], operator.add]
