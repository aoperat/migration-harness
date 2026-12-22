import codecs
from pathlib import Path

import pytest

from orchestrator.config import (CONFIG_MD, ConfigError, build_config, load_config,
                                 load_db_connection_string, parse_config_md)

SAMPLE = """# migrate-asis 경로 설정

| 변수 | 값 |
|---|---|
| COMMANDS_ROOT | C:\\W\\.claude\\commands\\migrate-asis |
| TOBE_ROOT | C:\\T |
| ASIS_2024_ROOT | C:\\A24 |
| ASIS_2015_ROOT | C:\\A15 |
| SPECS_ROOT | C:\\W\\specs |
| LOGS_ROOT | C:\\W\\migrate-logs |
| FIX_LOGS_ROOT | C:\\W\\fix-logs |
| FRONTEND_CLIENT_ROOT | C:\\T\\client |
| BACKEND_API_PORT | (미설정 — 백엔드 API 포트 번호, 예: 5000. 비워두면 재시작 건너뜀) |
| DB_PATH | C:\\W\\state\\migration.db |

| 변수 | 값 |
|---|---|
| STEP5_BUILD_ENABLED | false |
| STEP7_PLAYWRIGHT_ENABLED | true |
| VERIFY_AFTER_MIGRATE | true |

## 설명

| 변수 | 설명 |
|---|---|
| COMMANDS_ROOT | migrate-asis 커맨드 파일들이 위치한 디렉토리 |
"""


def test_parse_keeps_first_value_and_ignores_header_rows():
    values = parse_config_md(SAMPLE)
    assert values["COMMANDS_ROOT"] == "C:\\W\\.claude\\commands\\migrate-asis"
    assert "변수" not in values


def test_build_config_paths_flags_and_defaults():
    cfg = build_config(parse_config_md(SAMPLE), workspace_root=Path("C:/W"))
    assert cfg.paths.tobe_root == Path("C:\\T")
    assert cfg.paths.frontend_client_root == Path("C:\\T\\client")
    assert cfg.backend_api_port is None
    f = cfg.flags
    assert (f.step5_build, f.playwright, f.verify_after) == (False, True, True)
    # 값 없음 → migrate-asis.md Step 0 기본값
    assert f.server_restart is False
    assert f.spec_verify is True
    assert f.verifier_adversarial is False
    assert f.verify_autofix is True and f.verify_autofix_low is True
    assert f.use_langgraph is False


def test_missing_required_path_raises():
    with pytest.raises(ConfigError, match="TOBE_ROOT"):
        build_config({"COMMANDS_ROOT": "x"})


def test_port_digits_parsed():
    values = parse_config_md(SAMPLE)
    values["BACKEND_API_PORT"] = "38091"
    assert build_config(values).backend_api_port == 38091


def test_db_connection_string(tmp_path):
    p = tmp_path / ".db-config.json"
    assert load_db_connection_string(p) is None
    p.write_text('{"_comment": "x", "ConnectionString": "DRIVER={ODBC Driver 17 for SQL Server};SERVER=s"}', encoding="utf-8")
    assert load_db_connection_string(p).startswith("DRIVER=")


@pytest.mark.skipif(not CONFIG_MD.exists(), reason="로컬 config.md 없음")
def test_real_config_loads():
    cfg = load_config()
    assert cfg.paths.db_path.name == "migration.db"


REAL_EXAMPLE = CONFIG_MD.parent / "config.md.example"


def test_parse_real_example_template():
    values = parse_config_md(REAL_EXAMPLE.read_text(encoding="utf-8"))
    cfg = build_config(values)
    assert cfg.flags.spec_verify is True
    assert cfg.flags.verify_autofix is True and cfg.flags.verify_autofix_low is True
    assert cfg.flags.step5_build is False
    assert values["TOBE_ROOT"].startswith("C:")
    if "FRONTEND_CLIENT_ROOT" in values:
        assert "설명" not in values["FRONTEND_CLIENT_ROOT"] and "\\" in values["FRONTEND_CLIENT_ROOT"]


def test_three_column_and_explanation_section_ignored():
    text = """| 변수 | 기본값 | 설명 |
|---|---|---|
| STEP5_BUILD_ENABLED | true | Step 5 설명 |
| SPEC_VERIFY_ENABLED | false | x |

## 설명

| 변수 | 설명 |
|---|---|
| FRONTEND_CLIENT_ROOT | 프론트 루트 설명문 |
| TOBE_ROOT | 설명문 |
"""
    v = parse_config_md(text)
    assert v["STEP5_BUILD_ENABLED"] == "true" and v["SPEC_VERIFY_ENABLED"] == "false"
    assert "FRONTEND_CLIENT_ROOT" not in v and "TOBE_ROOT" not in v


def test_required_path_placeholder_rejected():
    values = parse_config_md(SAMPLE)
    values["TOBE_ROOT"] = "(미설정)"
    with pytest.raises(ConfigError, match="TOBE_ROOT"):
        build_config(values)


def test_load_utf8_bom_and_bad_json(tmp_path):
    p = tmp_path / "c.json"
    p.write_bytes(codecs.BOM_UTF8 + '{"ConnectionString": "DRIVER=x"}'.encode("utf-8"))
    assert load_db_connection_string(p) == "DRIVER=x"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_db_connection_string(p)


def test_load_config_utf8_bom(tmp_path):
    p = tmp_path / "config.md"
    p.write_bytes(codecs.BOM_UTF8 + SAMPLE.encode("utf-8"))
    assert load_config(p).paths.tobe_root == Path(r"C:\T")


def test_orphan_interrupt_default_false():
    assert build_config(parse_config_md(SAMPLE)).flags.orphan_interrupt is False


def test_step6_register_default_true():
    assert build_config(parse_config_md(SAMPLE)).flags.step6_register is True
    off = SAMPLE.replace("| VERIFY_AFTER_MIGRATE | true |", "| VERIFY_AFTER_MIGRATE | true |\n| STEP6_REGISTER_ENABLED | false |")
    assert build_config(parse_config_md(off)).flags.step6_register is False


def test_sp_exec_compare_flag_default_true():
    assert build_config(parse_config_md(SAMPLE)).flags.sp_exec_compare is True
