"""config.md(경로·실행 플래그)와 tools/.db-config.json 로더.

플래그 기본값은 migrate-asis.md Step 0 "값이 없으면" 규칙과 동일하다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_MD = REPO_ROOT / ".claude" / "commands" / "migrate-asis" / "config.md"
DB_CONFIG_JSON = REPO_ROOT / "tools" / ".db-config.json"

_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")

REQUIRED_PATH_KEYS = ("COMMANDS_ROOT", "TOBE_ROOT", "ASIS_2024_ROOT", "ASIS_2015_ROOT",
                      "SPECS_ROOT", "LOGS_ROOT", "FIX_LOGS_ROOT", "DB_PATH")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Paths:
    workspace_root: Path
    commands_root: Path
    tobe_root: Path
    asis_2024_root: Path
    asis_2015_root: Path
    specs_root: Path
    logs_root: Path
    fix_logs_root: Path
    db_path: Path
    frontend_client_root: Path | None


@dataclass(frozen=True)
class Flags:
    step5_build: bool
    server_restart: bool
    playwright: bool
    spec_verify: bool
    verify_after: bool
    verifier_adversarial: bool
    verify_autofix: bool
    verify_autofix_low: bool
    use_langgraph: bool
    orphan_interrupt: bool
    tobe_auto_sync: bool = True   # GC-060 — preflight 에서 tools/tobe-sync.py 자동 실행(받기 전용)
    step6_register: bool = True   # GC-061 — post 구간 register 노드(taa005m + EE001U). 형식A·MAIN 만
    sp_exec_compare: bool = True  # GC-062 — Phase 3 뒤 ASIS↔TOBE SP 실행 동치 비교(tools/sp-exec-compare.py)


@dataclass(frozen=True)
class Config:
    paths: Paths
    flags: Flags
    backend_api_port: int | None


def parse_config_md(text: str) -> dict[str, str]:
    """`| KEY | value [| 설명] |` 행을 dict로(2번째 셀=값). `## 설명` 섹션부터는 읽지 않고, 같은 키는 첫 값을 유지한다."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## 설명"):
            break
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 2 and _KEY.match(cells[0]) and cells[0] not in out:
            out[cells[0]] = cells[1]
    return out


def _flag(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() == "true"


def build_config(values: dict[str, str], workspace_root: Path = REPO_ROOT) -> Config:
    missing = [k for k in REQUIRED_PATH_KEYS if not values.get(k)]
    if missing:
        raise ConfigError(f"config.md 필수 경로 누락: {', '.join(missing)}")
    unset = [k for k in REQUIRED_PATH_KEYS if values[k].strip().startswith("(")]
    if unset:
        raise ConfigError(f"config.md 필수 경로 미설정(자리표시 값): {', '.join(unset)}")
    fcr = values.get("FRONTEND_CLIENT_ROOT", "")
    port_raw = values.get("BACKEND_API_PORT", "").strip()
    paths = Paths(
        workspace_root=workspace_root,
        commands_root=Path(values["COMMANDS_ROOT"]),
        tobe_root=Path(values["TOBE_ROOT"]),
        asis_2024_root=Path(values["ASIS_2024_ROOT"]),
        asis_2015_root=Path(values["ASIS_2015_ROOT"]),
        specs_root=Path(values["SPECS_ROOT"]),
        logs_root=Path(values["LOGS_ROOT"]),
        fix_logs_root=Path(values["FIX_LOGS_ROOT"]),
        db_path=Path(values["DB_PATH"]),
        frontend_client_root=Path(fcr) if fcr and not fcr.startswith("(") else None,
    )
    flags = Flags(
        step5_build=_flag(values.get("STEP5_BUILD_ENABLED"), False),
        server_restart=_flag(values.get("STEP7_SERVER_RESTART_ENABLED"), False),
        playwright=_flag(values.get("STEP7_PLAYWRIGHT_ENABLED"), False),
        spec_verify=_flag(values.get("SPEC_VERIFY_ENABLED"), True),
        verify_after=_flag(values.get("VERIFY_AFTER_MIGRATE"), False),
        verifier_adversarial=_flag(values.get("VERIFIER_ADVERSARIAL"), False),
        verify_autofix=_flag(values.get("VERIFY_AUTOFIX"), True),
        verify_autofix_low=_flag(values.get("VERIFY_AUTOFIX_LOW"), True),
        use_langgraph=_flag(values.get("USE_LANGGRAPH"), False),
        orphan_interrupt=_flag(values.get("ORPHAN_INTERRUPT"), False),
        tobe_auto_sync=_flag(values.get("TOBE_AUTO_SYNC"), True),
        step6_register=_flag(values.get("STEP6_REGISTER_ENABLED"), True),
        sp_exec_compare=_flag(values.get("SP_EXEC_COMPARE_ENABLED"), True),
    )
    return Config(paths=paths, flags=flags,
                  backend_api_port=int(port_raw) if port_raw.isdigit() else None)


def load_config(path: Path = CONFIG_MD) -> Config:
    return build_config(parse_config_md(path.read_text(encoding="utf-8-sig")))


def load_db_connection_string(path: Path = DB_CONFIG_JSON) -> str | None:
    """sp-viewer.py와 같은 접속정보 원천. 파일이 없으면 None."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} JSON 해석 실패: {e}") from e
    return data.get("ConnectionString") or None
