"""후속 하위 그래프 배선 — entry → cs_recompile → build ⟲2 build_fix → register(GC-061) → exit_ (finalize 노드는 main 이 등록)."""
from __future__ import annotations

from ..nodes.post import build_fix_node, build_node, build_route, cs_recompile_node
from ..nodes.register import register_node


def add_post(g, deps, entry: str, exit_: str) -> None:
    g.add_node("cs_recompile", cs_recompile_node(deps))
    g.add_node("build", build_node(deps))
    g.add_node("build_fix", build_fix_node(deps))
    g.add_node("register", register_node(deps))          # GC-061 — Step 6 프로그램 등록 + EE001U
    g.add_edge(entry, "cs_recompile")
    g.add_edge("cs_recompile", "build")
    # build_route 의 라벨 "finalize" 는 '빌드 구간 종료' 뜻 — 이제 register 로 간다
    g.add_conditional_edges("build", build_route, {"build_fix": "build_fix", "finalize": "register"})
    g.add_edge("build_fix", "build")
    g.add_edge("register", exit_)
