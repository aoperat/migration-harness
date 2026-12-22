"""tools/export-checklist.py 순수 판정 테스트 (TOBE 트리·MSSQL 없음 — 합성 파일·임시 SQLite)."""
import importlib.util
import sqlite3
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
_spec = importlib.util.spec_from_file_location("export_checklist", TOOLS / "export-checklist.py")
EC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(EC)


def fake_page(root: Path, tobe_id: str, hashes=None, h="H1"):
    pg = object.__new__(EC.Page)
    pg.id, pg.root = tobe_id, root
    pg.hashes = hashes or {}
    pg.files = {r: "" for r in pg.hashes}
    pg.hash = h
    return pg


def make_apps(tmp: Path, files: dict[str, str]) -> Path:
    apps = tmp / "80.Client" / "acme.app.client" / "apps" / "X" / "src" / "pages"
    apps.mkdir(parents=True)
    for name, text in files.items():
        (apps / name).write_text(text, encoding="utf-8")
    EC._TSX_CACHE = None
    return tmp


def tracker_con(register=""):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE tracker (tobe_id TEXT, phase1 TEXT, phase2a TEXT, phase2b TEXT, phase2c TEXT, "
                "build TEXT, register TEXT)")
    return con


# ── 화면 연결 ──────────────────────────────────────────────────────
def test_reach_sub_opened_by_component_code(tmp_path):
    root = make_apps(tmp_path, {"VFB008.tsx": "const P = { componentCode: 'VFB008_01', appCode: 'ECFF/ARTI/B' };",
                                "VFB008_01.tsx": "export default function VFB008_01() {}"})
    st, detail = EC.chk_reach(tracker_con(), fake_page(root, "VFB008_01"))
    assert st == "PASS" and "VFB008.tsx" in detail


def test_reach_sub_comment_only_is_not_a_link(tmp_path):
    # 2026-11-10 실사고 형태: 부모가 다른 화면(VFB004_07)을 열고, 서브페이지는 주석에만 등장
    root = make_apps(tmp_path, {
        "VFB008.tsx": "/** 상세등록 (KEB03U → VFB008_01 모달) */\nconst P = { componentCode: 'VFB004_07' };",
        "VFB008_01.tsx": "export default function VFB008_01() {}"})
    st, _ = EC.chk_reach(tracker_con(), fake_page(root, "VFB008_01"))
    assert st == "FAIL"


def test_reach_sub_prefix_id_does_not_match(tmp_path):
    # 'VFB008_011' 이나 'XVFB008_01' 은 VFB008_01 참조가 아니다
    root = make_apps(tmp_path, {"A.tsx": "open('VFB008_011'); open('XVFB008_01');"})
    st, _ = EC.chk_reach(tracker_con(), fake_page(root, "VFB008_01"))
    assert st == "FAIL"


def test_reach_sub_tab_path_and_import(tmp_path):
    root = make_apps(tmp_path, {"Host.tsx": "tabPath: '/ECFF/ARTI/B/SIB019_02'", "H2.tsx": "import X from './SIB019_03';"})
    assert EC.chk_reach(tracker_con(), fake_page(root, "SIB019_02"))[0] == "PASS"
    assert EC.chk_reach(tracker_con(), fake_page(root, "SIB019_03"))[0] == "PASS"


def test_reach_main_registered(tmp_path):
    root = make_apps(tmp_path, {"Other.tsx": ""})
    con = tracker_con()
    con.execute("INSERT INTO tracker (tobe_id, register) VALUES ('VFB008', '✅ 신규+EE001U')")
    assert EC.chk_reach(con, fake_page(root, "VFB008"))[0] == "PASS"
    con.execute("UPDATE tracker SET register='⏭ (플래그)'")
    assert EC.chk_reach(con, fake_page(root, "VFB008"))[0] == "FAIL"


# ── 생성 단계 ──────────────────────────────────────────────────────
def test_pipeline_accepts_done_and_skipped():
    con = tracker_con()
    con.execute("INSERT INTO tracker VALUES ('A', '✅', '✅', '✅', '⏭ (재사용)', '✅', '')")
    assert EC.chk_pipeline(con, fake_page(Path("."), "A"))[0] == "PASS"
    con.execute("UPDATE tracker SET build='❌'")
    st, detail = EC.chk_pipeline(con, fake_page(Path("."), "A"))
    assert st == "FAIL" and "build=❌" in detail
    assert EC.chk_pipeline(con, fake_page(Path("."), "NONE"))[0] == "FAIL"


# ── 원본 스냅샷 ────────────────────────────────────────────────────
def test_baseline_match_and_drift(monkeypatch):
    monkeypatch.setattr(EC.W, "load_manifest", lambda _id: {"captured_at": "t", "files": {"a.tsx": "1", "b.cs": "2"}})
    assert EC.chk_baseline(None, fake_page(Path("."), "A", {"a.tsx": "1", "b.cs": "2"}))[0] == "PASS"
    st, detail = EC.chk_baseline(None, fake_page(Path("."), "A", {"a.tsx": "9", "b.cs": "2"}))
    assert st == "FAIL" and "a.tsx" in detail and "--force" in detail
    st, detail = EC.chk_baseline(None, fake_page(Path("."), "A", {"a.tsx": "1"}))
    assert st == "FAIL" and "b.cs" in detail
    monkeypatch.setattr(EC.W, "load_manifest", lambda _id: None)
    assert EC.chk_baseline(None, fake_page(Path("."), "A", {"a.tsx": "1"}))[0] == "FAIL"


# ── 실효 상태 (파일 해시) ──────────────────────────────────────────
def test_effective_stale_when_files_changed():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(EC.MIGRATION_SQL.read_text(encoding="utf-8"))
    EC.save(con, "A", "scan", "auto", "PASS", "ok", "H1")
    EC.save(con, "A", "reach", "auto", "PASS", "ok", None)
    rs = EC.rows(con, "A")
    assert EC.effective(rs["scan"], fake_page(Path("."), "A", h="H1")) == "PASS"
    assert EC.effective(rs["scan"], fake_page(Path("."), "A", h="H2")) == "STALE"
    assert EC.effective(rs["reach"], fake_page(Path("."), "A", h="H2")) == "PASS"   # 해시 무관 항목
    assert EC.effective(None, fake_page(Path("."), "A")) == "MISSING"


def test_force_overrides_pending_human_item(monkeypatch):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(EC.MIGRATION_SQL.read_text(encoding="utf-8"))
    for c in EC.AUTO_CHECKS:
        EC.save(con, "A", c, "auto", "PASS", "ok", None)
    EC.save(con, "A", "human:1", "human", "PENDING", "", None, label="모달 헤더 여부")
    monkeypatch.setattr(EC, "connect", lambda: con)
    monkeypatch.setattr(EC, "load_pages", lambda ids: [fake_page(Path("."), "A", h=None)])
    EC.cmd_override_failing(type("A", (), {"ids": ["A"], "reason": "수령팀 확인 대기 중 전달"})())
    rs = EC.pending_overrides(con, ["A"])
    assert [r["check_id"] for r in rs] == ["human:1"]
    assert "모달 헤더 여부: 수령팀 확인 대기 중 전달" in EC.build_message(rs)


def _mem_con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(EC.MIGRATION_SQL.read_text(encoding="utf-8"))
    return con


def test_override_of_unhashed_check_expires_when_files_change(monkeypatch):
    # 화면 연결(reach)은 해시 무관 항목이지만, 사람이 통과시킨 OVERRIDE 는 그때 파일에 묶여야 한다
    con = _mem_con()
    EC.save(con, "A", "reach", "auto", "OVERRIDE", "미연결", "H1", reason="부모 연결은 작업자 처리")
    monkeypatch.setitem(EC.CHECKS, "reach", lambda con, pg: ("FAIL", "미연결"))
    EC.execute(con, fake_page(Path("."), "A", h="H1"), "reach")
    assert EC.rows(con, "A")["reach"]["status"] == "OVERRIDE"          # 파일 그대로 → 유지
    EC.execute(con, fake_page(Path("."), "A", h="H2"), "reach")
    assert EC.rows(con, "A")["reach"]["status"] == "FAIL"              # 파일 바뀜 → 다시 판단


def test_reported_override_not_reannounced_on_recheck(monkeypatch):
    con = _mem_con()
    EC.save(con, "A", "reach", "auto", "OVERRIDE", "미연결", "H1", reason="사유")
    con.execute("UPDATE export_checks SET reported_at='2026-11-10 10:00'")
    monkeypatch.setitem(EC.CHECKS, "reach", lambda con, pg: ("FAIL", "미연결"))
    EC.execute(con, fake_page(Path("."), "A", h="H1"), "reach")
    assert EC.pending_overrides(con, ["A"]) == []                      # 같은 OVERRIDE 재저장 → 재알림 없음
    EC.save(con, "A", "reach", "auto", "OVERRIDE", "미연결", "H1", reason="새 사유")
    assert len(EC.pending_overrides(con, ["A"])) == 1                  # 사유가 바뀌면 다시 알림


def test_override_message_includes_subpages():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(EC.MIGRATION_SQL.read_text(encoding="utf-8"))
    EC.save(con, "VFB008_01", "reach", "auto", "OVERRIDE", "x", None, reason="부모 연결은 작업자가 처리")
    EC.save(con, "VFB0081", "reach", "auto", "OVERRIDE", "x", None, reason="다른 페이지")
    rs = EC.pending_overrides(con, ["VFB008"])
    assert [r["tobe_id"] for r in rs] == ["VFB008_01"]
    assert "부모 연결은 작업자가 처리" in EC.build_message(rs)


# ── scan 실패 목록: High 먼저·자르지 않음 / 재사용 SP 알림 (2026-11-21) ──────────────
def _scan_out(lines, ch, low):
    body = "\n".join("  " + l for l in lines)
    return f"{body}\nSCAN_SUMMARY pass=10 fail={len(lines)} skip=0 critical_high={ch} low={low}\n"


def test_scan_detail_puts_blocking_lines_first_and_never_cuts_them(monkeypatch):
    lows = [f"FAIL [Low] [SIG-MISMATCH] 참고 불일치 {'가' * 400} {i}" for i in range(6)]      # 2400자 넘는 Low
    highs = ["FAIL [High] [SP_A] set nocount on 누락",
             "FAIL [param-missing] 03 @ X_01Repository.cs:185 — SP 파라미터 @gyejwa_no(varchar) 를 전달하지 않음",
             "FAIL [High] [SIG-MISMATCH] SP 실측 시그니처와 코드 불일치 1건 (GC-055)"]
    out = _scan_out(lows[:3] + highs[:1] + lows[3:] + highs[1:], ch=2, low=6)
    monkeypatch.setattr(EC, "run_sh", lambda *a, **k: (1, out))
    st, detail = EC.chk_scan(None, fake_page(Path("."), "X_01"))
    assert st == "FAIL"
    for h in highs:
        assert h in detail                                   # 잘려도 High 는 전부 남는다
    assert detail.index(highs[2]) < detail.index("FAIL [Low]")   # High 가 Low 보다 앞
    assert EC.blocking_lines(detail) == highs


def test_report_prints_every_blocking_line_untruncated(capsys):
    con = _mem_con()
    highs = ["FAIL [High] [SP_A] set nocount on 누락", "FAIL [High] [SIG-MISMATCH] " + "나" * 300]
    detail = "pass=1 fail=3 critical_high=2 low=1 | " + " / ".join(highs + ["FAIL [Low] x"])
    EC.save(con, "A", "scan", "auto", "FAIL", detail, "H1")
    pg = fake_page(Path("."), "A", hashes={"a.tsx": "h"}, h="H1")
    assert EC.report(con, [pg]) is False
    out = capsys.readouterr().out
    for h in highs:
        assert h in out


def test_reuse_sp_notice_reaches_message_without_override():
    con = _mem_con()
    notice = f"FAIL [Low] [차세대_공통_코드관리_공통코드조회] set nocount on 누락 — {EC.REUSE_NOTICE_MARK} · 수정하지 않음 · SP 담당자 확인 필요)"
    EC.save(con, "T_01", "scan", "auto", "WARN", "pass=1 fail=2 critical_high=0 low=2 | FAIL [Low] 다른 것 / " + notice, "H1")
    EC.save(con, "T_02", "scan", "auto", "WARN", "pass=1 fail=1 critical_high=0 low=1 | FAIL [Low] 다른 것", "H1")
    rs = EC.pending_overrides(con, ["T"])
    assert [r["tobe_id"] for r in rs] == ["T_01"]            # 알림 줄이 있는 WARN 만
    msg = EC.build_message(rs)
    assert "차세대_공통_코드관리_공통코드조회" in msg and "set nocount on 누락" in msg
    assert "점검 미통과 상태로 전달" not in msg               # OVERRIDE 가 아니므로 미통과 머리말 없음
    EC.cmd_mark_con(con, ["T"])
    assert EC.pending_overrides(con, ["T"]) == []            # 보낸 뒤에는 다시 알리지 않는다


def test_override_message_unchanged_and_notice_appended():
    con = _mem_con()
    EC.save(con, "A", "reach", "auto", "OVERRIDE", "미연결", "H1", reason="부모 연결은 작업자 처리")
    msg = EC.build_message(EC.pending_overrides(con, ["A"]))
    assert msg == "[확인 필요 — 점검 미통과 상태로 전달]\n- A 화면 연결(도달성): 부모 연결은 작업자 처리"
