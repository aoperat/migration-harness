import json
from datetime import datetime

from orchestrator.adapters.logs import StatusLog, fill_placeholders, replace_placeholder, write_result

FIXED = lambda: datetime(2026, 10, 2, 14, 5)  # noqa: E731

LOG = """## 마이그레이션 시간
- 시작 일시: 2026-10-02 13:00
- 생성 완료 일시: (Step 4에서 기록)
- 프로그램 등록 완료 일시: (Step 6에서 기록, 형식A+MAIN만)
- 소요 시간: (최종 완료 일시 − 시작 일시)
"""


def test_status_init_and_append(tmp_path):
    p = tmp_path / "VJC003_STATUS.md"
    log = StatusLog(p, clock=FIXED)
    log.init("VJC003", "EDC26U")
    log.append("▶", "Phase1 시작")
    text = p.read_text(encoding="utf-8")
    assert text.startswith("# VJC003 진행상황 — 실시간 타임라인")
    assert "bash tools/migrate-status.sh VJC003" in text
    assert "- [14:05] ■ 시작 — ASIS EDC26U → VJC003 (LangGraph)" in text
    assert text.rstrip().endswith("- [14:05] ▶ Phase1 시작")


def test_append_creates_missing_file(tmp_path):
    p = tmp_path / "sub" / "X_STATUS.md"
    StatusLog(p, clock=FIXED).append("❌", "크래시")
    assert p.read_text(encoding="utf-8") == "- [14:05] ❌ 크래시\n"


def test_replace_placeholder_only_when_placeholder():
    new, ok = replace_placeholder(LOG, "생성 완료 일시", "2026-10-02 14:05")
    assert ok and "- 생성 완료 일시: 2026-10-02 14:05" in new
    again, ok2 = replace_placeholder(new, "생성 완료 일시", "2099-01-01 00:00")
    assert not ok2 and again == new                      # 멱등: 이미 채운 값은 안 바꿈
    new2, ok3 = replace_placeholder(LOG, "소요 시간", "65분")
    assert ok3 and "- 소요 시간: 65분" in new2           # '에서 기록'이 없는 괄호 자리표시도 치환


def test_fill_placeholders_file(tmp_path):
    p = tmp_path / "L.md"
    p.write_text(LOG, encoding="utf-8")
    changed = fill_placeholders(p, {"생성 완료 일시": "A", "없는 라벨": "B"})
    assert changed == ["생성 완료 일시"]
    assert fill_placeholders(p, {"생성 완료 일시": "C"}) == []


def test_write_result(tmp_path):
    p = tmp_path / "x" / "R.json"
    write_result(p, {"status": "ok", "메모": "한글"})
    assert json.loads(p.read_text(encoding="utf-8")) == {"status": "ok", "메모": "한글"}


def test_real_parenthesized_values_not_replaced():
    real = ("- 빌드: (미실시 — STEP5_BUILD_ENABLED=false)\n"
            "- 등록: (형식 B 팝업 — 등록 대상 아님)\n")
    for label in ("빌드", "등록"):
        new, ok = replace_placeholder(real, label, "X")
        assert not ok and new == real


def test_template_placeholder_variants():
    for ph in ("(Step 4에서 기록)", "(Step 6에서 기록, 형식A+MAIN만)", "(Step 7 완료 후 기록)",
               "(최종 완료 일시 − 시작 일시)"):
        new, ok = replace_placeholder(f"- L: {ph}\n", "L", "V")
        assert ok and new == "- L: V\n", ph


def test_fill_preserves_lf(tmp_path):
    p = tmp_path / "L.md"
    p.write_bytes(LOG.encode("utf-8"))
    fill_placeholders(p, {"생성 완료 일시": "A"})
    raw = p.read_bytes()
    assert b"\r" not in raw and "- 생성 완료 일시: A\n".encode("utf-8") in raw


def test_fill_preserves_crlf(tmp_path):
    p = tmp_path / "L.md"
    p.write_bytes(LOG.replace("\n", "\r\n").encode("utf-8"))
    changed = fill_placeholders(p, {"생성 완료 일시": "A", "소요 시간": "5분"})
    assert len(changed) == 2
    raw = p.read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n") == LOG.count("\n")


def test_status_log_writes_lf_only(tmp_path):
    p = tmp_path / "S.md"
    log = StatusLog(p, clock=FIXED)
    log.init("A", "B")
    log.append("▶", "x")
    assert b"\r" not in p.read_bytes()


def test_write_result_atomic_no_temp_left(tmp_path, monkeypatch):
    import os
    calls = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (calls.append((str(a), str(b))), real(a, b))[1])
    p = tmp_path / "R.json"
    write_result(p, {"a": 1})
    assert calls and calls[0][1] == str(p) and calls[0][0] != str(p)
    assert [x.name for x in tmp_path.iterdir()] == ["R.json"]
