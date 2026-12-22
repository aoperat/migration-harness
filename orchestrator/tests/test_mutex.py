"""GC-079 — 빌드 뮤텍스: 한 번에 하나, 못 얻으면 기다렸다가 잠금 없이 진행."""
import threading
import time

from orchestrator.adapters.mutex import file_mutex


def test_mutex_is_exclusive_and_released(tmp_path):
    path = tmp_path / "m.mutex"
    order = []

    def worker(name, hold):
        with file_mutex(path, timeout_s=10, poll_s=0.05) as got:
            order.append((name, "in", got))
            time.sleep(hold)
            order.append((name, "out", got))

    a = threading.Thread(target=worker, args=("a", 0.4))
    a.start()
    time.sleep(0.1)
    b = threading.Thread(target=worker, args=("b", 0))
    b.start()
    a.join(); b.join()
    assert order == [("a", "in", True), ("a", "out", True), ("b", "in", True), ("b", "out", True)]


def test_mutex_times_out_and_proceeds_without_lock(tmp_path):
    path = tmp_path / "m.mutex"
    with file_mutex(path, timeout_s=5) as first:
        t0 = time.time()
        with file_mutex(path, timeout_s=0.3, poll_s=0.05) as second:
            assert first is True and second is False
        assert time.time() - t0 < 3
    with file_mutex(path, timeout_s=1) as again:      # 풀린 뒤에는 다시 얻는다
        assert again is True
