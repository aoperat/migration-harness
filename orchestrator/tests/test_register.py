"""GC-061 — register 노드 (순수 함수 + 경로별 통합)."""
import json
from datetime import datetime
from types import SimpleNamespace

from orchestrator.adapters.tools import ToolResult
from orchestrator.nodes import register as R

ARGS = {"form": "A", "subpage": "MAIN", "tobe_id": "VFF004", "tobe_path": "ECFF/ARTI/F", "asis_id": "KEF04S"}


# ── 순수 함수 ──

def test_reg_url_and_codes_from_args():
    assert R.reg_url(ARGS) == "/ECFF/ARTI/F/"
    assert R.reg_url({"tobe_path": ""}) == ""
    assert R.guess_codes("VFF004") == {"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"}
    assert R.sort_seq("VFF004") == 4 and R.eobmu_prefix("VFF004") == "VFF"


def test_skip_reasons():
    assert R.skip_reason({**ARGS, "form": "B"}, {"step6_register": True}, writer=object()) == "형식 B"
    assert R.skip_reason({**ARGS, "subpage": "_01"}, {"step6_register": True}, writer=object()) == "서브페이지"
    assert R.skip_reason(ARGS, {"step6_register": False}, writer=object()) == "플래그"
    assert R.skip_reason(ARGS, {"step6_register": True}, writer=None) == "쓰기 어댑터 없음"
    assert R.skip_reason(ARGS, {"step6_register": True}, writer=object()) is None


def test_program_name_from_spec(tmp_path):
    spec = tmp_path / "VFF004_SPEC.md"
    spec.write_text("# VFF004\n\n- **화면명**: 불용및손망실품목록및현황\n", encoding="utf-8")
    assert R.program_name(spec) == "불용및손망실품목록및현황"
    spec.write_text("# 불용품 현황\n본문", encoding="utf-8")
    assert R.program_name(spec) == "불용품 현황"
    assert R.program_name(tmp_path / "none.md") == ""


def test_program_name_formats(tmp_path):
    """SPEC 화면명 표기 4종 (실 SPEC: VFI001 / VFB008 / VFB009)."""
    spec = tmp_path / "X_SPEC.md"
    cases = {
        "# VFI001 SPEC — 장비심의위원회목록및현황\n\n- 화면명: 장비심의위원회목록및현황\n": "장비심의위원회목록및현황",
        "화면명: 수입신고서등록 (taa005m `program_nm`, ASIS URL 일치)\n": "수입신고서등록 (taa005m `program_nm`, ASIS URL 일치)",
        "| 항목 | 값 |\n|---|---|\n| 화면명 | 물품스티커인쇄 (taa005m 행) |\n": "물품스티커인쇄 (taa005m 행)",
    }
    for text, want in cases.items():
        spec.write_text(text, encoding="utf-8")
        assert R.program_name(spec) == want


def test_clean_menu_name():
    assert R.clean_menu_name("수입신고서등록 (taa005m `program_nm`, ASIS URL 일치)", "VFB008") == ("수입신고서등록", "")
    assert R.clean_menu_name("**물품스티커인쇄**", "VFB009") == ("물품스티커인쇄", "")
    assert R.clean_menu_name("물품스티커인쇄 (taa005m 행)", "VFB009") == ("물품스티커인쇄", "")
    # 메뉴명 자체의 괄호는 보존 (WAB002/WAB004 가 같은 이름이 되면 안 됨)
    assert R.clean_menu_name("급여지급조회(대학)", "WAB004") == ("급여지급조회(대학)", "")
    assert R.clean_menu_name("담당교수 검색 (팝업)", "SOA003_01") == ("담당교수 검색 (팝업)", "")
    # VFI001 실사고: H1 폴백 → 접두 제거
    assert R.clean_menu_name("VFI001 SPEC — 장비심의위원회목록및현황", "VFI001") == ("장비심의위원회목록및현황", "")
    assert R.clean_menu_name("VFI001_SPEC - 장비심의", "VFI001") == ("장비심의", "")
    # 거부: CP949 불가 문자 / SPEC·ID 잔존 / 빈값 / 100바이트 초과
    assert R.clean_menu_name("장비 — 현황", "VFI001")[1].startswith("메뉴명에 varchar")
    assert "SPEC" in R.clean_menu_name("장비 SPEC 현황", "VFI001")[1]
    assert R.clean_menu_name("VFI001 SPEC —", "VFI001")[0] == ""
    assert "바이트" in R.clean_menu_name("가" * 51, "VFI001")[1]
    # 이미 깨진 'SPEC ?' 접두 제거, 기호 시작 거부, 정상 끝 '?' 허용 (taa005m '공학교육이란?')
    assert R.clean_menu_name("VFI001 SPEC ? 장비심의", "VFI001") == ("장비심의", "")
    assert R.clean_menu_name("? 장비", "VFI001")[0] == ""
    assert R.clean_menu_name("공학교육이란?", "MGG01G") == ("공학교육이란?", "")


def test_pick_menu_name_prefers_p1_then_spec(tmp_path):
    spec = tmp_path / "VFI001_SPEC.md"
    spec.write_text("# VFI001 SPEC — 장비심의위원회목록및현황\n\n- 화면명: 장비심의위원회목록및현황 (taa005m 행)\n", encoding="utf-8")
    assert R.pick_menu_name("장비심의위원회목록및현황", spec, "VFI001") == ("장비심의위원회목록및현황", [])
    # p1 이 'SPEC ?' 접두로 오염돼도 정리해서 쓴다
    assert R.pick_menu_name("VFI001 SPEC ? 장비", spec, "VFI001")[0] == "장비"
    # p1 이 거부되면 SPEC 화면명으로 (끝 괄호 설명 제거)
    assert R.pick_menu_name("? 장비", spec, "VFI001")[0] == "장비심의위원회목록및현황"
    spec.write_text("# VFI001 SPEC —\n", encoding="utf-8")
    name, why = R.pick_menu_name("", spec, "VFI001")
    assert name == "" and why


def test_pii_flags():
    assert R.pii_flags("PII_RESULT excel=Y print=N strong=jumin weak= sps=2") == ({"excel": True, "print": False}, [])
    flags, warns = R.pii_flags("PII_RESULT excel=W print=W strong= weak=email sps=1")
    assert flags == {"excel": True, "print": True} and len(warns) == 2 and "W" in warns[0]
    flags, warns = R.pii_flags("")
    assert flags == {"excel": False, "print": False} and "미판정" in warns[0]


def test_register_payload_json():
    j = R.register_json("VFF004", "불용품", {"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"},
                        "/ECFF/ARTI/F/", 4, {"excel": True, "print": False}, "2026-11-05")
    row = json.loads(j)[0]
    assert row["ProgramId"] == "VFF004" and row["Url"] == "/ECFF/ARTI/F/" and row["SortSeq"] == 4
    assert row["GaeinExcelYn"] is True and row["GaeinPrintYn"] is False
    assert row["ProgramFrDt"] == "2026-11-05T00:00:00" and row["ProgramToDt"] == "2099-12-31T00:00:00"
    assert (row["SystemCd"], row["SubsystemCd"], row["EobmuCd"]) == ("V", "F", "F")


def test_pipeline_input_warnings():
    v = {"pipelineInputs": [{"title": "등록 코드체계 S/O/A 권고", "detail": "형제 행 기준"}, {"title": "기타", "detail": ""}]}
    assert R.pipeline_warnings(v) == ["등록 전 확인: 등록 코드체계 S/O/A 권고 — 형제 행 기준"]
    assert R.pipeline_warnings(None) == []


# ── 노드 통합 ──

class Db:
    def __init__(self, existing=None, sibling=None, role_cnt=0):
        self.existing, self.sibling, self.role_cnt = existing, sibling, role_cnt

    def query(self, sql, params=()):
        if "taa009m" in sql:
            return [{"cnt": self.role_cnt}]
        if "TOP 1" in sql:
            return [self.sibling] if self.sibling else []
        return [self.existing] if self.existing else []


class Writer:
    def __init__(self):
        self.calls = []

    def exec_proc(self, name, params):
        self.calls.append((name, params))
        return []


EXISTING = {"program_id": "VFF004", "url": "/ECFF/ARTI/F/", "program_nm": "x", "system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"}


def deps_for(tmp_path, db, writer, spec_text="- **화면명**: 테스트화면\n"):
    paths = SimpleNamespace(workspace_root=tmp_path, tobe_root=tmp_path / "tobe", logs_root=tmp_path / "logs",
                            specs_root=tmp_path / "specs", db_path=None)
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "specs").mkdir(exist_ok=True)
    (tmp_path / "specs" / "VFF004_SPEC.md").write_text(spec_text, encoding="utf-8")
    return SimpleNamespace(config=SimpleNamespace(paths=paths), mssql=db, writer=writer,
                           clock=lambda: datetime(2026, 11, 5, 10, 0))


def run(tmp_path, db, writer, monkeypatch, pii="PII_RESULT excel=N print=N strong= weak= sps=0", verifier=None):
    monkeypatch.setattr(R, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout=pii))
    st = {"args": ARGS, "flags": {"step6_register": True}}
    if verifier is not None:
        st["verifier"] = verifier
    return R.register_node(deps_for(tmp_path, db, writer))(st)


def test_already_registered_only_role(tmp_path, monkeypatch):
    w = Writer()
    out = run(tmp_path, Db(existing=EXISTING), w, monkeypatch)
    assert out["register"]["status"] == "✅ 기등록+EE001U"
    assert [c[0] for c in w.calls] == [R.PROC_ROLE] and "warnings" not in out
    assert out["register"]["codes"] == {"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"}
    assert "✔" in (tmp_path / "logs" / "VFF004_STATUS.md").read_text(encoding="utf-8")


def test_already_registered_url_mismatch_warns(tmp_path, monkeypatch):
    w = Writer()
    out = run(tmp_path, Db(existing={**EXISTING, "url": "/ECFF/ARTI/"}, role_cnt=1), w, monkeypatch)
    assert out["register"]["status"] == "✅ 기등록" and not w.calls
    assert any("url 불일치" in x for x in out["warnings"])


def test_new_registration_uses_sibling_codes(tmp_path, monkeypatch):
    db = Db(sibling={"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"})
    seq = [[], [EXISTING]]  # 첫 조회는 없음, 등록 뒤 확인 조회는 있음

    def q(sql, params=()):
        if "taa009m" in sql:
            return [{"cnt": 0}]
        if "TOP 1" in sql:
            return [db.sibling]
        return seq.pop(0)
    db.query = q
    w = Writer()
    out = run(tmp_path, db, w, monkeypatch, pii="PII_RESULT excel=Y print=W strong=jumin weak=email sps=1")
    assert out["register"]["status"] == "✅ 신규+EE001U"
    assert w.calls[0][0] == R.PROC_REGISTER
    payload = json.loads(w.calls[0][1]["json"])[0]
    assert payload["GaeinExcelYn"] is True and payload["GaeinPrintYn"] is True and payload["ProgramNm"] == "테스트화면"
    assert w.calls[0][1]["rowstate"] == "C"
    assert w.calls[1][0] == R.PROC_ROLE and w.calls[1][1]["role_id"] == "EE001U"


def test_new_registration_bad_menu_name_skips(tmp_path, monkeypatch):
    """메뉴명을 확정 못 하면 등록 SP 를 부르지 않는다 (VFI001 'SPEC ?' 메뉴 실사고 재발 방지)."""
    db = Db(sibling={"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"})
    w = Writer()
    monkeypatch.setattr(R, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout="PII_RESULT excel=N print=N"))
    deps = deps_for(tmp_path, db, w, spec_text="# VFF004 SPEC — 불용품 — 현황\n")
    out = R.register_node(deps)({"args": ARGS, "flags": {"step6_register": True}})
    assert out["register"]["status"].startswith("❌") and not any(c[0] == R.PROC_REGISTER for c in w.calls)
    assert any("메뉴명 확정 실패" in x for x in out["warnings"])


def test_new_registration_without_sibling_guesses_and_warns(tmp_path, monkeypatch):
    seq = [[], [EXISTING]]
    db = Db()
    db.query = lambda sql, params=(): [{"cnt": 1}] if "taa009m" in sql else ([] if "TOP 1" in sql else seq.pop(0))
    w = Writer()
    out = run(tmp_path, db, w, monkeypatch)
    assert out["register"]["status"] == "✅ 신규+EE001U" and any("형제 프로그램 없음" in x for x in out["warnings"])
    assert json.loads(w.calls[0][1]["json"])[0]["SystemCd"] == "V"


def test_skip_and_failure_paths(tmp_path, monkeypatch):
    out = R.register_node(deps_for(tmp_path, Db(), None))({"args": ARGS, "flags": {"step6_register": True}})
    assert out["register"]["status"] == "⏭ (쓰기 어댑터 없음)"
    out = R.register_node(deps_for(tmp_path, Db(), Writer()))({"args": {**ARGS, "subpage": "_01"}, "flags": {}})
    assert out["register"]["status"] == "⏭ (서브페이지)"

    class BadWriter(Writer):
        def exec_proc(self, name, params):
            raise RuntimeError("FK_TAA005M_TAA004M")
    out = run(tmp_path, Db(sibling={"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"}), BadWriter(), monkeypatch)
    assert out["register"]["status"].startswith("❌") and any("등록 실패" in x for x in out["warnings"])

    out = run(tmp_path, Db(sibling={"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"}), Writer(), monkeypatch)
    # 등록 SP 뒤 확인 조회가 여전히 빈 결과 → ❌
    assert out["register"]["status"].startswith("❌") and "행이 없음" in out["register"]["status"]


def test_spec_without_name_fails_softly(tmp_path, monkeypatch):
    db = Db(sibling={"system_cd": "V", "subsystem_cd": "F", "eobmu_cd": "F"})
    monkeypatch.setattr(R, "run_tool", lambda *a, **k: ToolResult(True, 0, stdout=""))
    out = R.register_node(deps_for(tmp_path, db, Writer(), spec_text="본문만\n"))({"args": ARGS, "flags": {}})
    assert out["register"]["status"].startswith("❌") and "화면명" in out["register"]["status"]


def test_pipeline_inputs_surface_as_warning(tmp_path, monkeypatch):
    out = run(tmp_path, Db(existing=EXISTING, role_cnt=1), Writer(), monkeypatch,
              verifier={"pipelineInputs": [{"title": "등록 url 권고", "detail": "/ECFF/ARTI/E/"}]})
    assert any(x.startswith("등록 전 확인:") for x in out["warnings"])
