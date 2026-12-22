"""GC-062 — sp_exec_compare 노드."""
from types import SimpleNamespace

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes import spexec as X


def deps(tmp_path):
    (tmp_path / "logs").mkdir(exist_ok=True)
    return SimpleNamespace(config=SimpleNamespace(paths=SimpleNamespace(workspace_root=tmp_path, logs_root=tmp_path / "logs")))


def test_pairs_assembled_with_reuse_flag():
    st = {"p1": {"spPairs": [{"asis": "appdb1.A", "tobe": "차세대_X_조회", "role": "조회"},
                             {"asis": "", "tobe": "차세대_X_저장", "role": "저장"}]},
          "sp_own": {"existing": [{"name": "appdb1.차세대_X_조회"}]}}
    assert X.assemble_pairs(st) == [{"asis": "A", "tobe": "차세대_X_조회", "role": "조회", "reuse": True}]
    assert X.assemble_pairs({"p1": {}}) == []


def test_node_skip_paths(tmp_path):
    n = X.sp_exec_compare_node(deps(tmp_path))
    assert n({"args": {"tobe_id": "V"}, "flags": {"sp_exec_compare": False}, "p1": {}})["sp_exec"]["status"] == "⏭ (플래그)"
    assert n({"args": {"tobe_id": "V"}, "flags": {}, "p1": {"backendSkip": True}})["sp_exec"]["status"] == "⏭ (출력전용)"
    assert n({"args": {"tobe_id": "V"}, "flags": {}, "p1": {"spPairs": []}})["sp_exec"]["status"] == "⏭ (쌍 없음)"


def test_node_runs_tool_and_warns_on_diff(tmp_path, monkeypatch):
    calls = []

    def fake(args, **k):
        calls.append(list(args))
        (tmp_path / "logs" / "V_SPEXEC.json").write_text(
            '{"pairs":[{"tobe":"차세대_X_조회","asis":"A","verdict":"DIFF_REUSE"},{"tobe":"차세대_X_저장","asis":"B","verdict":"DIFF"},'
            '{"tobe":"차세대_X_엑셀","asis":"C","verdict":"PASS"}]}', encoding="utf-8")
        return ToolResult(True, 0, stdout="SPEXEC_RESULT: pairs=3 pass=1 diff=1 diff_reuse=1 skip=0 error=0",
                          summary={"pairs": "3", "pass": "1", "diff": "1", "diff_reuse": "1", "skip": "0", "error": "0"})
    monkeypatch.setattr(X, "run_tool", fake)
    st = {"args": {"tobe_id": "V"}, "flags": {}, "p1": {"spPairs": [{"asis": "A", "tobe": "차세대_X_조회", "role": "조회"}]},
          "sp_own": {"existing": [{"name": "차세대_X_조회"}]}}
    out = X.sp_exec_compare_node(deps(tmp_path))(st)
    assert "--pairs-file" in calls[0] and calls[0][0].endswith("sp-exec-compare.py")
    assert out["sp_exec"]["status"] == "쌍 3 · PASS 1 · DIFF 2(재사용 1) · 미검사 0"
    assert any("재사용 SP 차이 — PL 확인 필요" in w and "차세대_X_조회" in w for w in out["warnings"])
    assert any("차이(신규)" in w and "차세대_X_저장" in w for w in out["warnings"])
    assert out["sp_exec"]["md"].endswith("V_SPEXEC.md")


def test_node_tool_failure_is_warning(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "run_tool", lambda *a, **k: ToolResult(True, 2, stdout="DB 연결 실패: x\nSPEXEC_RESULT: pairs=0", summary={"pairs": "0"}))
    st = {"args": {"tobe_id": "V"}, "flags": {}, "p1": {"spPairs": [{"asis": "A", "tobe": "차세대_X_조회", "role": "조회"}]}}
    out = X.sp_exec_compare_node(deps(tmp_path))(st)
    assert out["sp_exec"]["ran"] is False and out["sp_exec"]["status"].startswith("⚠️ 미검사") and out["warnings"]
