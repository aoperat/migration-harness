"""tools/sp-checker.py — 재사용(보호) SP 의 정비성 규칙 등급 테스트 (DB 없음 — 합성 SP 본문)."""
import importlib.util
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
_spec = importlib.util.spec_from_file_location("sp_checker", TOOLS / "sp-checker.py")
SPC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SPC)

NAME = "차세대_공통_코드관리_공통코드조회"
NO_NOCOUNT = f"create procedure appdb1.[{NAME}] (@a char(1)) as begin select a.x as x from appdb1.t a where a.k = @a; end"


def nocount_line(capsys, reused):
    SPC.CH_CNT = SPC.FAIL_CNT = 0
    SPC.check_sp(NAME, NO_NOCOUNT, reused)
    out = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    return next(l for l in out.splitlines() if "set nocount on 누락" in l)


def test_reused_sp_nocount_is_low_and_marked(capsys):
    line = nocount_line(capsys, True)
    assert "FAIL [Low]" in line
    assert SPC.REUSE_NOTICE_MARK in line          # 익스포트 안내 문안이 이 표식으로 줄을 찾는다


def test_new_sp_nocount_stays_high(capsys):
    assert "FAIL [High]" in nocount_line(capsys, False)


def test_undetermined_sp_nocount_stays_high(capsys):
    assert "FAIL [High]" in nocount_line(capsys, None)


def test_reused_sp_other_high_rules_unchanged(capsys):
    # 정비성 규칙(Rule 7)만 낮춘다 — 스키마 누락 같은 실제 결함은 재사용 SP 라도 High
    defn = f"create procedure appdb1.[{NAME}] as begin insert into tbl (a) values (1); end"
    SPC.check_sp(NAME, defn, True)
    out = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    assert any("FAIL [High]" in l and "스키마 누락" in l for l in out.splitlines())
