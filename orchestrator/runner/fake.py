"""테스트용 Runner — 노드 이름별로 정해 둔 결과를 순서대로 반환하고 호출을 기록한다."""
from __future__ import annotations

from .claude_cli import NodeResult, NodeSpec


class FakeRunner:
    def __init__(self, script: dict[str, list]) -> None:
        self._script = {k: list(v) for k, v in script.items()}
        self.calls: list[NodeSpec] = []

    def run(self, spec: NodeSpec) -> NodeResult:
        self.calls.append(spec)
        queue = self._script.get(spec.name)
        if not queue:
            raise AssertionError(f"FakeRunner: 스크립트에 없는 노드 호출 {spec.name}")
        item = queue.pop(0)
        if isinstance(item, NodeResult):
            return item
        metrics = [{"node": spec.name, "attempt": 1, "model": spec.model, "agent": spec.agent, "fake": True}]
        if isinstance(item, dict):
            return NodeResult(ok=True, output=item, attempts=1, metrics=metrics)
        return NodeResult(ok=True, text=str(item), attempts=1, metrics=metrics)

    def assert_drained(self) -> None:
        """스크립트에 소비되지 않은 항목이 남았으면 실패 — 예상한 노드 호출이 일어나지 않은 것."""
        left = {k: len(v) for k, v in self._script.items() if v}
        if left:
            raise AssertionError(f"FakeRunner: 미소비 스크립트 항목 {left}")
