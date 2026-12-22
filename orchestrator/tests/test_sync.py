"""GC-060 — preflight TOBE 자동 동기화(nodes/sync.py)."""
from dataclasses import replace
from types import SimpleNamespace

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes import sync as S
from orchestrator.tests.test_driver import make_cfg


def deps_for(tmp_path, git=True):
    cfg = make_cfg(tmp_path)
    if git:
        (cfg.paths.tobe_root / ".git").mkdir(parents=True)
    return SimpleNamespace(config=cfg)


def state_for(auto=True):
    return {"args": {"tobe_id": "VJC003"}, "flags": {"tobe_auto_sync": auto}}


def test_flag_off_skips(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: called.append(a))
    out = S.sync_tobe(deps_for(tmp_path), state_for(auto=False))
    assert out["tobe_sync"] == {"ran": False, "status": "⏭ (플래그)"} and not called


def test_non_git_tobe_skips(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: (_ for _ in ()).throw(AssertionError("호출 금지")))
    out = S.sync_tobe(deps_for(tmp_path, git=False), state_for())
    assert out["tobe_sync"]["ran"] is False and "git" in out["tobe_sync"]["status"]


def test_pulled_runs_restore_and_reports(tmp_path, monkeypatch):
    log = "  dev ↔ origin/dev: 받을 커밋 3 / 로컬 커밋 0\n▶ merge --ff-only\n✅ 최신 받기 완료 03f1f0980 → 9906d6c12 (변경 파일 19)\n"
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout=log))
    restored = []
    monkeypatch.setattr(S, "dotnet_restore", lambda root: (restored.append(root), (True, ""))[1])
    monkeypatch.setattr(S, "tracked_page_files", lambda root, tid: [])
    out = S.sync_tobe(deps_for(tmp_path), state_for())
    ts = out["tobe_sync"]
    assert (ts["behind"], ts["pulled_files"], ts["restore"]) == (3, 19, True) and restored
    assert ts["status"].startswith("✅ 받음 3커밋·19파일") and out["warnings"] == []


def test_already_latest_skips_restore(tmp_path, monkeypatch):
    log = "  dev ↔ origin/dev: 받을 커밋 0 / 로컬 커밋 0\n✅ 최신 받기 완료 9906d6c12 → 9906d6c12 (변경 파일 0)\n"
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout=log))
    monkeypatch.setattr(S, "dotnet_restore", lambda root: (_ for _ in ()).throw(AssertionError("restore 금지")))
    monkeypatch.setattr(S, "tracked_page_files", lambda root, tid: [])
    out = S.sync_tobe(deps_for(tmp_path), state_for())
    assert out["tobe_sync"]["status"] == "✅ 이미 최신" and "restore" not in out["tobe_sync"]


def test_tool_failure_is_warning_not_fatal(tmp_path, monkeypatch):
    log = "❌ 추적 파일에 로컬 수정이 있어 중단합니다 (커밋·되돌리기는 직접):\n    M ECFF/ARTI/X.cs\n"
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: ToolResult(True, 1, stdout=log))
    monkeypatch.setattr(S, "tracked_page_files", lambda root, tid: [])
    out = S.sync_tobe(deps_for(tmp_path), state_for())
    assert out["tobe_sync"]["status"].startswith("⚠️ 실패")
    assert any("TOBE 자동 동기화 실패" in w for w in out["warnings"])


def test_restore_failure_warns(tmp_path, monkeypatch):
    log = "받을 커밋 1 / 로컬 커밋 0\n✅ 최신 받기 완료 a → b (변경 파일 2)\n"
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout=log))
    monkeypatch.setattr(S, "dotnet_restore", lambda root: (False, "error NU1101"))
    monkeypatch.setattr(S, "tracked_page_files", lambda root, tid: [])
    out = S.sync_tobe(deps_for(tmp_path), state_for())
    assert "restore 실패" in out["tobe_sync"]["status"] and any("NU1101" in w for w in out["warnings"])


def test_tracked_page_files_warn_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout="받을 커밋 0 / 로컬 커밋 0\n"))
    monkeypatch.setattr(S, "tracked_page_files", lambda root, tid: ["ECFF/CORP/Controllers/C/VJC003Controller.cs"])
    out = S.sync_tobe(deps_for(tmp_path), state_for())
    assert out["tobe_sync"]["tracked"] == ["ECFF/CORP/Controllers/C/VJC003Controller.cs"]
    assert any("이미 git 추적 중" in w for w in out["warnings"])


def test_flags_default_on():
    cfg = make_cfg(__import__("pathlib").Path("C:/tmp-x"))
    assert cfg.flags.tobe_auto_sync is True
    assert replace(cfg.flags, tobe_auto_sync=False).tobe_auto_sync is False
