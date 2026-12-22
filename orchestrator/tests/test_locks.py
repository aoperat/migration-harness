import json
import os
import subprocess
import sys
import time

import pytest

from orchestrator.locks import LockBusy, acquire, pid_alive, release


def test_pid_alive_self_and_dead():
    assert pid_alive(os.getpid())
    out = subprocess.run([sys.executable, "-c", "import os;print(os.getpid())"], capture_output=True, text=True)
    assert not pid_alive(int(out.stdout.strip()))
    assert not pid_alive(-1)


def test_acquire_release(tmp_path):
    p = acquire(tmp_path, "VJC003", "VJC003_01")
    info = json.loads(p.read_text(encoding="utf-8"))
    assert info["pid"] == os.getpid() and info["tobe_id"] == "VJC003_01"
    with pytest.raises(LockBusy):
        acquire(tmp_path, "VJC003", "VJC003_02")          # 같은 부모 동시 실행 차단
    acquire(tmp_path, "SIA001", "SIA001")                  # 다른 부모는 허용
    release(p)
    assert not p.exists()


def test_stale_lock_is_reclaimed(tmp_path):
    out = subprocess.run([sys.executable, "-c", "import os;print(os.getpid())"], capture_output=True, text=True)
    (tmp_path / "VJC003.lock").write_text(json.dumps({"pid": int(out.stdout.strip())}), encoding="utf-8")
    p = acquire(tmp_path, "VJC003", "VJC003")
    assert json.loads(p.read_text(encoding="utf-8"))["pid"] == os.getpid()
    assert sorted(x.name for x in tmp_path.iterdir()) == ["VJC003.lock"]   # .stale.* / .tmp 잔재 없음


def test_empty_fresh_lock_is_busy(tmp_path):
    """O_EXCL 생성~기록 사이(빈 파일)를 죽은 잠금으로 오판해 빼앗지 않는다."""
    (tmp_path / "VJC003.lock").write_text("", encoding="utf-8")
    with pytest.raises(LockBusy):
        acquire(tmp_path, "VJC003", "VJC003_01")
    (tmp_path / "VJC003.lock").write_text("{corrupt", encoding="utf-8")
    with pytest.raises(LockBusy):
        acquire(tmp_path, "VJC003", "VJC003_01")


def test_empty_old_lock_is_reclaimed(tmp_path):
    lock = tmp_path / "VJC003.lock"
    lock.write_text("", encoding="utf-8")
    old = time.time() - 60
    os.utime(lock, (old, old))
    p = acquire(tmp_path, "VJC003", "VJC003_01")
    assert json.loads(p.read_text(encoding="utf-8"))["tobe_id"] == "VJC003_01"
    assert sorted(x.name for x in tmp_path.iterdir()) == ["VJC003.lock"]


def test_lock_written_atomically_with_content(tmp_path, monkeypatch):
    """잠금 파일은 처음 보이는 순간부터 JSON 내용을 가진다(임시파일 + os.link)."""
    seen = []
    real_link = os.link

    def spy(src, dst, *a, **k):
        seen.append(json.loads(open(src, encoding="utf-8").read()))
        return real_link(src, dst, *a, **k)

    monkeypatch.setattr(os, "link", spy)
    acquire(tmp_path, "VJC003", "VJC003_01")
    assert seen and seen[0]["pid"] == os.getpid()
    assert sorted(x.name for x in tmp_path.iterdir()) == ["VJC003.lock"]


def test_release_ignores_foreign_lock(tmp_path):
    p = tmp_path / "X.lock"
    p.write_text(json.dumps({"pid": os.getpid() + 999999}), encoding="utf-8")
    release(p)
    assert p.exists()


def test_ttl_lock_survives_dead_pid_and_release_by_tobe_id(tmp_path):
    import json
    from orchestrator.locks import LockBusy, acquire, release
    p = acquire(tmp_path, "B1", "T1", ttl_s=3600)
    info = json.loads(p.read_text(encoding="utf-8"))
    info["pid"] = 2_000_000_000                       # 죽은 pid 흉내
    p.write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(LockBusy):
        acquire(tmp_path, "B1", "T2")
    release(p, tobe_id="T2")                           # 다른 tobe_id → 유지
    assert p.exists()
    release(p, tobe_id="T1")                           # 같은 tobe_id → pid 달라도 해제
    assert not p.exists()
