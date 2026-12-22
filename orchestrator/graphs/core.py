"""core 구간 배선 (스펙 §3). 노드는 메인 그래프에 직접 등록한다 — compiled subgraph 금지(checkpoint·resume 단일화).

entry → facts ─(pl_recheck)→ pl_compare
              └→ asis_model → phase1 → spec_check → answer_key → pl_compare → equiv → missing_obj_pre ─→ missing_interrupt ⏸
                                                                                        └→ _gate_route
_gate_route ─→ gate_lite ─→ spec_gate ─→ spec_autofix → gate_confirm ─→ gate_critical_interrupt ⏸ | pl_conflict_interrupt ⏸
            └→ sp_ownership ←──────────────────────────────────────────┘
sp_ownership ─→ phase2c → sp_check ⟲ phase2c_fix ─→ sp_signature ═╦═ phase2a → check_a ⟲ phase2a_fix ═╗
             └──────────────────────────────────→ sp_signature   ╚═ phase2b → check_b ⟲ phase2b_fix ═╩═ join_lanes(defer)
join_lanes → phase3 → scan ⟲ scan_fix → sp_guard → missing_obj_post → reachability ─→ orphan_interrupt ⏸ ─→ record → exit_

라우팅 맵의 키는 각 route 함수의 실제 반환 문자열 집합과 정확히 같아야 한다(불일치 = 런타임 KeyError).
"""
from __future__ import annotations

from langgraph.graph import END

from ..nodes import asis_model as AM, facts as F, gate as G, lanes as L, phase1 as P, phase3 as T, sp as S
from ..nodes.common import passthrough as _pass


def after_facts_route(state: dict) -> str:
    """PL_CONFLICT recheck 은 facts·pl_compare 만 재실행한다(스펙 §5 interrupt 표) — asis_model·Phase1(SPEC 재생성)은 다시 돌지 않는다."""
    return "pl_compare" if (state.get("fix_rounds") or {}).get("pl_recheck") else "asis_model"


def lanes_route(state: dict) -> list[str]:
    """출력전용(backendSkip)이면 프론트 레인만."""
    return ["phase2b"] if (state.get("p1") or {}).get("backendSkip") else ["phase2a", "phase2b"]


def add_core(g, deps, entry: str, exit_: str) -> None:
    g.add_node("facts", F.facts_node(deps))
    g.add_node("asis_model", AM.asis_model_node(deps))   # ⑤-lite — ASIS 구조 체크리스트(코드)를 Phase 1 에 주입
    g.add_node("phase1", P.phase1_node(deps))
    g.add_node("spec_check", P.spec_check_node(deps))
    g.add_node("answer_key", P.answer_key_node(deps))
    g.add_node("pl_compare", F.pl_compare_node)
    g.add_node("equiv", F.equiv_node)
    g.add_node("missing_obj_pre", G.missing_obj_pre_node(deps))
    g.add_node("missing_interrupt", G.missing_interrupt_node(deps))
    g.add_node("_gate_route", _pass)                       # 게이트 분기점(빈 노드) — missing proceed 후 재판정에도 쓴다
    g.add_node("gate_lite", G.gate_lite_node(deps))
    g.add_node("spec_gate", G.spec_gate_node(deps))
    g.add_node("spec_autofix", G.spec_autofix_node(deps))
    g.add_node("gate_confirm", G.gate_confirm_node(deps))
    g.add_node("gate_critical_interrupt", G.gate_critical_interrupt)
    g.add_node("pl_conflict_interrupt", G.pl_conflict_interrupt)
    g.add_node("sp_ownership", S.sp_ownership_node(deps))
    g.add_node("phase2c", S.phase2c_node(deps))
    g.add_node("sp_check", S.sp_check_node(deps))
    g.add_node("phase2c_fix", S.phase2c_fix_node(deps))
    g.add_node("sp_signature", S.sp_signature_node(deps))
    g.add_node("phase2a", L.phase2a_node(deps))
    g.add_node("check_a", L.check_a_node(deps))
    g.add_node("phase2a_fix", L.phase2a_fix_node(deps))
    g.add_node("phase2b", L.phase2b_node(deps))
    g.add_node("check_b", L.check_b_node(deps))
    g.add_node("phase2b_fix", L.phase2b_fix_node(deps))
    # 두 레인이 모두 끝난 뒤 1회 — 레인 길이(수정 루프 유무)가 달라 같은 슈퍼스텝에 도착하지 않으므로 defer 로 대기
    g.add_node("join_lanes", L.join_lanes, defer=True)
    g.add_node("phase3", T.phase3_node(deps))
    g.add_node("scan", T.scan_node(deps))
    g.add_node("scan_fix", T.scan_fix_node(deps))
    g.add_node("sp_guard", S.sp_guard_node(deps))
    g.add_node("missing_obj_post", T.missing_obj_post_node(deps))
    g.add_node("reachability", T.reachability_node(deps))
    g.add_node("orphan_interrupt", T.orphan_interrupt)
    g.add_node("record", T.record_node(deps))

    # ── Phase 1 · facts ──
    g.add_edge(entry, "facts")
    g.add_conditional_edges("facts", after_facts_route, {"asis_model": "asis_model", "pl_compare": "pl_compare"})
    g.add_edge("asis_model", "phase1")
    g.add_edge("phase1", "spec_check")
    g.add_edge("spec_check", "answer_key")
    g.add_edge("answer_key", "pl_compare")
    g.add_edge("pl_compare", "equiv")
    g.add_edge("equiv", "missing_obj_pre")

    # ── 게이트 ──
    g.add_conditional_edges("missing_obj_pre", G.missing_route,
                            {"missing_interrupt": "missing_interrupt", "gate_route": "_gate_route"})
    g.add_conditional_edges("_gate_route", G.gate_route,
                            {"gate_lite": "gate_lite", "spec_gate": "spec_gate", "sp_ownership": "sp_ownership"})
    # missing 은 게이트 이전 지점 — proceed(=sp_ownership)·gate 재검은 게이트 재판정(_gate_route)으로
    # pl_conflict_interrupt 키: PL 재검 경로(facts→…→missing)에선 state.gate 가 이전 결과라 직행하면 안 된다 — 재판정으로
    g.add_conditional_edges("missing_interrupt", G.gate_interrupt_route,
                            {"END": END, "missing_obj_pre": "missing_obj_pre", "facts": "facts",
                             "spec_gate": "_gate_route", "sp_ownership": "_gate_route",
                             "pl_conflict_interrupt": "_gate_route"})
    g.add_conditional_edges("gate_lite", G.gate_lite_route, {"spec_gate": "spec_gate", "sp_ownership": "sp_ownership"})
    g.add_conditional_edges("spec_gate", G.gate_fix_route,
                            {"spec_autofix": "spec_autofix", "pl_conflict_interrupt": "pl_conflict_interrupt",
                             "sp_ownership": "sp_ownership"})
    g.add_edge("spec_autofix", "gate_confirm")
    g.add_conditional_edges("gate_confirm", G.gate_after_confirm_route,
                            {"gate_critical_interrupt": "gate_critical_interrupt",
                             "pl_conflict_interrupt": "pl_conflict_interrupt", "sp_ownership": "sp_ownership"})
    for n in ("gate_critical_interrupt", "pl_conflict_interrupt"):
        g.add_conditional_edges(n, G.gate_interrupt_route,
                                {"END": END, "spec_gate": "spec_gate", "facts": "facts",
                                 "missing_obj_pre": "missing_obj_pre", "sp_ownership": "sp_ownership",
                                 "pl_conflict_interrupt": "pl_conflict_interrupt"})

    # ── SP (2c) ──
    g.add_conditional_edges("sp_ownership", S.phase2c_route, {"phase2c": "phase2c", "sp_signature": "sp_signature"})
    g.add_edge("phase2c", "sp_check")
    g.add_conditional_edges("sp_check", S.sp_check_route, {"phase2c_fix": "phase2c_fix", "sp_signature": "sp_signature"})
    g.add_edge("phase2c_fix", "sp_check")

    # ── Phase 2 레인 (병렬) ──
    g.add_conditional_edges("sp_signature", lanes_route, ["phase2a", "phase2b"])
    g.add_edge("phase2a", "check_a")
    g.add_conditional_edges("check_a", L.check_a_route, {"phase2a_fix": "phase2a_fix", "join_lanes": "join_lanes"})
    g.add_edge("phase2a_fix", "check_a")
    g.add_edge("phase2b", "check_b")
    g.add_conditional_edges("check_b", L.check_b_route, {"phase2b_fix": "phase2b_fix", "join_lanes": "join_lanes"})
    g.add_edge("phase2b_fix", "check_b")

    # ── Phase 3 · 도달성 · 기록 ──
    g.add_edge("join_lanes", "phase3")
    g.add_edge("phase3", "scan")
    g.add_conditional_edges("scan", T.scan_route, {"scan_fix": "scan_fix", "sp_guard": "sp_guard"})
    g.add_edge("scan_fix", "scan")
    g.add_edge("sp_guard", "missing_obj_post")
    g.add_edge("missing_obj_post", "reachability")
    g.add_conditional_edges("reachability", T.reach_route, {"orphan_interrupt": "orphan_interrupt", "record": "record"})
    g.add_conditional_edges("orphan_interrupt", T.orphan_route, {"END": END, "reachability": "reachability", "record": "record"})
    g.add_edge("record", exit_)
