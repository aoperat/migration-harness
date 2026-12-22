import pytest

from orchestrator.runner.agents import AgentDef, load_agent


def test_load_real_spec_verifier():
    a = load_agent("spec-verifier")
    assert isinstance(a, AgentDef)
    assert a.name == "spec-verifier" and a.model == "opus"
    assert a.tools == ("Read", "Grep", "Glob", "Bash", "mcp__mssql__execute_sql")
    assert a.builtin_tools == ("Read", "Grep", "Glob", "Bash")
    assert a.body.startswith("너는 마이그레이션 SPEC의") and "---" not in a.body.splitlines()[0]
    assert "tools:" not in a.body.split("\n", 3)[0]


def test_load_real_layout_sample_producer():
    a = load_agent("layout-sample-producer")
    assert a.tools == ("Read", "Grep", "Glob", "Bash", "Write", "Edit")
    assert a.model == "opus" and a.body.startswith("너는 레이아웃 정답지 생성 전문가다.")


def test_unknown_agent_and_bad_name():
    with pytest.raises(ValueError):
        load_agent("no-such-agent-xyz")
    with pytest.raises(ValueError):
        load_agent("../CLAUDE")


def test_frontmatter_without_tools_and_model(tmp_path):
    (tmp_path / "bare.md").write_text("---\nname: bare\ndescription: x\n---\n\n본문\n", encoding="utf-8")
    a = load_agent("bare", agents_dir=tmp_path)
    assert a.tools is None and a.builtin_tools is None and a.model is None and a.body == "본문"


def test_missing_frontmatter_is_error(tmp_path):
    (tmp_path / "nofm.md").write_text("본문만\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_agent("nofm", agents_dir=tmp_path)
