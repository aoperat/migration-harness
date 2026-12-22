from pathlib import Path

import pytest

from orchestrator.adapters.textparse import (cs_compile_status, parse_cs_compile,
                                             parse_scan_summary, strip_ansi)

ANSI_SCAN = "\x1b[32m✅ PASS\x1b[0m 항목\n\x1b[1mSCAN_SUMMARY pass=41 fail=3 skip=2 critical_high=1 low=2\x1b[0m\n"


def test_strip_ansi():
    assert strip_ansi("\x1b[31mX\x1b[0m") == "X"


def test_scan_summary_with_ansi():
    s = parse_scan_summary(ANSI_SCAN)
    assert s.ran and (s.pass_, s.fail, s.skip, s.critical_high, s.low) == (41, 3, 2, 1, 2)


def test_scan_summary_uses_last_line_and_missing():
    two = "SCAN_SUMMARY pass=1 fail=1 skip=0 critical_high=1 low=0\nSCAN_SUMMARY pass=2 fail=0 skip=0 critical_high=0 low=0\n"
    assert parse_scan_summary(two).pass_ == 2
    assert parse_scan_summary("no summary here").ran is False


CS_OK = "▶ 컴파일: Acme.App.Ecff.csproj\nCS_COMPILE_SUMMARY ran=1 own_errors=0 other_errors=0 projects=1 elapsed=7s reason=ok\n"
CS_ERR = ("OWN_ERROR VJC003Repository.cs(12,5): error CS0246: 'X' 형식을 찾을 수 없습니다\n"
          "  ORPHAN_FILE VJC003Dto.cs\n"
          "\x1b[33mCS_COMPILE_SUMMARY ran=1 own_errors=2 other_errors=0 projects=1 elapsed=9s reason=ok\x1b[0m\n")


def test_parse_cs_ok_and_errors():
    ok = parse_cs_compile(CS_OK)
    assert ok.ran and ok.error_count == 0 and ok.reason == "ok" and ok.elapsed_s == 7
    err = parse_cs_compile(CS_ERR)
    assert err.error_count == 2
    assert err.errors == ("VJC003Repository.cs(12,5): error CS0246: 'X' 형식을 찾을 수 없습니다",)
    assert err.notes == ("ORPHAN_FILE VJC003Dto.cs",)


def test_parse_cs_no_summary_and_not_ran():
    assert parse_cs_compile("").reason == "no-summary"
    nr = parse_cs_compile("CS_COMPILE_SUMMARY ran=0 own_errors=5 other_errors=0 projects=0 elapsed=0s reason=no-csproj")
    assert nr.ran is False and nr.error_count == 0 and nr.reason == "no-csproj"


def _cs(line):
    return parse_cs_compile(line)


def test_status_strings_match_verify_fix_core():
    S = "CS_COMPILE_SUMMARY ran={r} own_errors={o} other_errors={x} projects=1 elapsed=1s reason={why}"
    assert cs_compile_status(_cs(S.format(r=1, o=0, x=0, why="ok"))) == "✅ 오류 0"
    assert cs_compile_status(_cs(S.format(r=1, o=3, x=0, why="ok"))) == "❌ 오류 3"
    assert cs_compile_status(_cs(S.format(r=1, o=0, x=4, why="masked-by-other"))) == "⚠️ 판정불가 (기존 오류 4)"
    assert cs_compile_status(_cs(S.format(r=1, o=0, x=2, why="ok"))) == "⚠️ 판정불가 (기존 오류 2)"
    assert cs_compile_status(_cs(S.format(r=0, o=0, x=0, why="orphan-file"))) == "❌ 컴파일 제외 파일 (csproj 미포함)"
    assert cs_compile_status(_cs(S.format(r=0, o=0, x=0, why="no-csproj"))) == "❌ 컴파일 제외 파일 (csproj 미포함)"
    assert cs_compile_status(_cs(S.format(r=0, o=0, x=0, why="nonstandard-names"))) == "❌ 비표준 파일명"
    assert cs_compile_status(_cs(S.format(r=0, o=0, x=0, why="no-cs-files"))) == "⚠️ 백엔드 C# 파일 없음"
    assert cs_compile_status(_cs(S.format(r=0, o=0, x=0, why="ambiguous-csproj"))) == "⚠️ 미검사 (ambiguous-csproj)"
    assert cs_compile_status(_cs("")) == "⚠️ 미검사 (no-summary)"
    assert cs_compile_status(_cs(S.format(r=1, o=0, x=0, why="ok")), recheck_failed=(2, "no-summary")) \
        == "⚠️ 수정 후 재검사 실패 (no-summary, 수정 전 오류 2)"


_LOGS = Path(__file__).resolve().parents[2] / "migrate-logs"


@pytest.mark.skipif(not (_LOGS / "SOA003_01_SCAN.log").exists(), reason="실로그 없음")
def test_real_scan_log_has_summary():
    text = (_LOGS / "SOA003_01_SCAN.log").read_text(encoding="utf-8", errors="replace")
    s = parse_scan_summary(text)
    assert s.ran and s.pass_ + s.fail > 0
