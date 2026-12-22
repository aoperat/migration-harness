"""verifier 구간 배선 (Step 4.7, 10-02 §4.4). 노드는 메인 그래프에 직접 등록한다 — compiled subgraph 금지(checkpoint·resume 단일화).

entry ─(flags.verify_after)→ verify_init ─Send→ verify_dim ×N → tally ─(adversarial·C/H)Send→ refute ×M → tally2
      └(off)→ verify_skip → exit_         └(차원 0)→ tally          └→ triage|sp_guard2              └→ triage|sp_guard2
triage → fix → recheck ⟲FIX_MAX → regression_fix → regression_recheck ⟲FIX_MAX → sp_guard2 → verify_md → exit_
"""
from __future__ import annotations

from ..nodes import verifier as V

NODES = ("verify_skip", "verify_init", "verify_dim", "tally", "refute", "tally2", "triage", "fix", "recheck",
         "regression_fix", "regression_recheck", "sp_guard2", "verify_md")


def add_verifier(g, deps, entry: str, exit_: str, skip_layout: bool = V.SKIP_LAYOUT_MAIN) -> None:
    """skip_layout=True(본류 기본): 코어 check_b 레이아웃 게이트와 중복이라 layout 차원 생략. 단독 검증 경로는 False 로 호출."""
    g.add_node("verify_skip", V.verify_skip)
    g.add_node("verify_init", V.verify_init_node(deps, skip_layout))
    g.add_node("verify_dim", V.verify_dim_node(deps))
    g.add_node("tally", V.tally_node(deps))
    g.add_node("refute", V.refute_node(deps))
    g.add_node("tally2", V.tally_node(deps))
    g.add_node("triage", V.triage_node(deps))
    g.add_node("fix", V.fix_node(deps))
    g.add_node("recheck", V.recheck_node(deps))
    g.add_node("regression_fix", V.regression_fix_node(deps))
    g.add_node("regression_recheck", V.regression_recheck_node(deps))
    g.add_node("sp_guard2", V.sp_guard2_node(deps))
    g.add_node("verify_md", V.verify_md_node(deps))

    g.add_conditional_edges(entry, V.verify_route, ["verify_init", "verify_skip"])
    g.add_edge("verify_skip", exit_)
    g.add_conditional_edges("verify_init", V.fan_out_dims, ["verify_dim", "tally"])
    g.add_edge("verify_dim", "tally")
    g.add_conditional_edges("tally", V.tally_route, ["refute", "triage", "sp_guard2"])
    g.add_edge("refute", "tally2")
    g.add_conditional_edges("tally2", V.post_tally_route, ["triage", "sp_guard2"])
    g.add_conditional_edges("triage", V.triage_route, ["fix", "sp_guard2"])
    g.add_conditional_edges("fix", V.fix_route, ["recheck", "regression_fix", "sp_guard2"])
    g.add_conditional_edges("recheck", V.recheck_route, ["fix", "regression_fix", "sp_guard2"])
    g.add_conditional_edges("regression_fix", V.regression_fix_route, ["regression_recheck", "sp_guard2"])
    g.add_conditional_edges("regression_recheck", V.regression_recheck_route, ["regression_fix", "sp_guard2"])
    g.add_edge("sp_guard2", "verify_md")
    g.add_edge("verify_md", exit_)
