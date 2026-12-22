"""셸 산출 로그의 기계용 요약줄 파서 — LLM 집계 대체(설계 §4.3).

ANSI 색 코드가 섞이면 개별 항목 grep이 0으로 나오던 사고가 있었다 → 반드시 strip_ansi 후 요약줄만 파싱한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_SCAN = re.compile(r"^SCAN_SUMMARY pass=(\d+) fail=(\d+) skip=(\d+) critical_high=(\d+) low=(-?\d+)\s*$", re.M)
_CS = re.compile(r"CS_COMPILE_SUMMARY\s+ran=(\d)\s+own_errors=(\d+)\s+other_errors=(\d+)\s+"
                 r"projects=(\d+)\s+elapsed=(\d+)s\s+reason=([\w-]+)")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


@dataclass(frozen=True)
class ScanSummary:
    ran: bool
    pass_: int = 0
    fail: int = 0
    skip: int = 0
    critical_high: int = 0
    low: int = 0


def parse_scan_summary(log_text: str) -> ScanSummary:
    matches = _SCAN.findall(strip_ansi(log_text))
    if not matches:
        return ScanSummary(ran=False)
    # scan.sh는 실행당 SCAN_SUMMARY를 정확히 1줄 출력한다. tee로 여러 실행이 누적된 로그에는 여러 줄이 있으므로 마지막(최신)을 쓴다.
    p, f, s, ch, lo = (int(x) for x in matches[-1])
    return ScanSummary(True, p, f, s, ch, lo)


@dataclass(frozen=True)
class CsCompile:
    ran: bool
    error_count: int
    other_errors: int
    reason: str
    errors: tuple[str, ...]
    notes: tuple[str, ...]
    elapsed_s: int


def parse_cs_compile(log_text: str) -> CsCompile:
    text = strip_ansi(log_text)
    lines = [ln.strip() for ln in text.splitlines()]
    errors = tuple(ln[len("OWN_ERROR "):] for ln in lines if ln.startswith("OWN_ERROR "))
    notes = tuple(ln for ln in lines if ln.startswith(("ORPHAN_FILE ", "NONSTANDARD ")))
    matches = _CS.findall(text)
    if not matches:
        return CsCompile(False, 0, 0, "no-summary", errors, notes, 0)
    ran, own, other, _projects, elapsed, reason = matches[-1]
    is_ran = ran == "1"
    return CsCompile(is_ran, int(own) if is_ran else 0, int(other), reason, errors, notes, int(elapsed))


def cs_compile_status(cs: CsCompile, recheck_failed: tuple[int, str] | None = None) -> str:
    """verify-fix-core.js:287-295 상태 문자열과 동일. recheck_failed=(수정 전 오류 수, 재검사 사유)."""
    if recheck_failed:
        before, why = recheck_failed
        return f"⚠️ 수정 후 재검사 실패 ({why}, 수정 전 오류 {before})"
    if cs.reason in ("orphan-file", "no-csproj"):
        return "❌ 컴파일 제외 파일 (csproj 미포함)"
    if cs.reason == "nonstandard-names":
        return "❌ 비표준 파일명"
    if cs.reason == "no-cs-files":
        return "⚠️ 백엔드 C# 파일 없음"
    if not cs.ran:
        return f"⚠️ 미검사 ({cs.reason})"
    if cs.error_count > 0:
        return f"❌ 오류 {cs.error_count}"
    if cs.reason == "masked-by-other" or cs.other_errors > 0:
        return f"⚠️ 판정불가 (기존 오류 {cs.other_errors})"
    if cs.reason == "ok":
        return "✅ 오류 0"
    return f"⚠️ 미검사 ({cs.reason})"
