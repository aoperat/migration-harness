"""그래프 치명 실패 — 재시도 후에도 실패해 이후 단계가 의미 없을 때 노드가 raise 한다.

드라이버가 받아 RESULT.json(status=blocked, reason)을 쓰고 exit 2. checkpoint가 남아 resume 시 이 노드만 재실행된다.
"""


class FatalNodeError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}" if detail else reason)
