"""asis_model — ASIS .aspx(.cs) 정규식 추출 + 체크리스트(⑤-lite). KCB22S 는 테스트용으로 꾸며 낸 가짜 예제 화면(도서 대출 내역 조회)."""
import shutil
from pathlib import Path

from orchestrator.nodes.asis_model import (asis_model_node, build_checklist, covered, extract, find_asis_aspx,
                                           missing_items)

FX = Path("orchestrator/tests/fixtures/asis_KCB22S.aspx")


def ids(cl):
    return [c["id"] for c in cl]


# ───────────────────────── KCB22S 예제 화면 ─────────────────────────

def test_kcb22s_extract():
    m = extract(FX)
    assert m["found"] is True and m["cs"].endswith("asis_KCB22S.aspx.cs")
    unwired = [b for b in m["buttons"] if b["unwired"]]
    assert [b["id"] for b in unwired] == ["btnSearch"] and unwired[0]["handler"] and unwired[0]["onclick"] == ""
    g = m["grid"]
    assert g["count"] == 1 and g["allow_paging"] == [] and g["no_paging"] is True
    assert g["scroll_heights"] == ["420px"] and len(g["headers"]) == 8 and "도서명(저자)" in g["headers"]
    assert m["compare_values"]["present"] is True
    assert m["compare_values"]["calls"][0]["args"] == "ComparedType.Date, ref strFrLoanDt, ref strToLoanDt"
    assert [p["name"] for p in m["set_params"]] == ["@fr_datt", "@to_datt", "@sabeon"]
    assert m["set_params"][2]["expr"] == "COMMCookies.APP_GaeinNo.ToString()"
    pl = m["page_load"]
    assert pl["auto_retrieve"] is True and pl["not_postback_calls"] == ["InitControls", "Retrieve"] and not pl["postback_branch"]
    assert m["literals"]["time_display"] == [":00:00", ":24:00"] and m["literals"]["cs_time_suffix"] == ["00", "24"]
    assert m["user_cond_count"] == 0 and m["cookies"] == ["APP_GaeinNo"] and m["popups"] == []


def test_kcb22s_checklist():
    cl = extract(FX)["checklist"]
    assert len(cl) >= 4
    for need in ("btn-unwired-btnSearch", "grid-no-paging", "compare-values", "set-params", "pageload-auto-retrieve",
                 "time-literal-display", "grid-columns", "cookie-APP_GaeinNo"):
        assert need in ids(cl), need
    btn = next(c for c in cl if c["id"] == "btn-unwired-btnSearch")
    assert btn["keywords"][0] == "btnSearch" and "OnClick" in btn["keywords"][1]
    assert "420px" in next(c for c in cl if c["id"] == "grid-no-paging")["text"]
    sp = next(c for c in cl if c["id"] == "set-params")
    assert [k.split("|")[0] for k in sp["keywords"]] == ["fr_datt", "to_datt", "sabeon"]


def test_kcb22s_vcj003_spec_pattern():
    """VCJ003 통제 비교 재현: A(LG) SPEC 은 ComDivScroll 높이만 옮기고 페이징 결정·OnClick 미배선을 안 다뤘다."""
    cl = extract(FX)["checklist"]
    cover_all = " ".join(k.split("|")[0] for c in cl for k in c["keywords"])
    assert missing_items(cover_all, cl) == []
    a_like = cover_all.replace("OnClick", "").replace("페이징", "") + " ComDivScroll Height=420px onClick={x}"
    assert ids(missing_items(a_like, cl)) == ["btn-unwired-btnSearch", "grid-no-paging"]


# ───────────────────────── 키워드 규약 ─────────────────────────

def test_covered_semantics():
    item = {"keywords": ["btnSearch", "OnClick|미배선"]}
    assert covered("btnSearch 는 OnClick 없음", item)
    assert covered("btn Search 미배선", item)                  # 공백 무시
    assert not covered("btnSearch onClick={...}", item)        # 대소문자 구분 — React onClick 은 커버 아님
    assert not covered("OnClick 미배선", item)                  # 원소 전부 필요
    assert missing_items("x", [{"id": "a", "text": "", "keywords": []}]) == []   # 키워드 없는 항목은 대상 아님


# ───────────────────────── 합성 ASIS ─────────────────────────

def _write(tmp: Path, name: str, aspx: str, cs: str) -> Path:
    p = tmp / f"{name}.aspx"
    p.write_text(aspx, encoding="utf-8")
    (tmp / f"{name}.aspx.cs").write_text(cs, encoding="utf-8")
    return p


def test_wired_in_code_and_postback_only(tmp_path):
    aspx = ('<asp:Button ID="btnSave" runat="server" Text="저장" />\n'
            '<asp:GridView ID="g" runat="server" AllowPaging="True" PageSize="20">'
            '<Columns><asp:TemplateField HeaderText="{chk01:}"/><asp:BoundField HeaderText="수강신청<br/>여부"/></Columns>'
            '</asp:GridView>\n<script>function x(){ window.open("a.aspx"); }</script>')
    cs = ("public partial class X : WebFormBase {\n"
          "  override protected void OnInit(EventArgs e) { this.btnSave.Click += new EventHandler(this.btnSave_Click); }\n"
          "  protected void Page_Load(object sender, EventArgs e) {\n"
          "    if(!IsPostBack) Init(); else Retrieve();\n"
          "  }\n"
          "  private void Init() { }\n"
          "  private void Retrieve() { QP[0].SetParam(\"@app_table_pk\", a); QP[0].SetParam(\"@iblyeog_id\", COMMCookies.APP_GaeinNo);"
          " QP[0].SetParam(\"@Hagbeon\", b); }\n"
          "  protected void btnSave_Click(object s, EventArgs e) { if (COMMCookies.APP_EobmuBuCd == \"11027\") { } }\n"
          "}\n")
    m = extract(_write(tmp_path, "X01S", aspx, cs))
    b = m["buttons"][0]
    assert b["wired_in_code"] is True and b["unwired"] is False
    assert m["page_load"]["postback_branch"] is True and m["page_load"]["auto_retrieve"] is False
    assert m["grid"]["no_paging"] is False and m["grid"]["page_size"] == ["20"]
    assert m["user_cond_count"] == 1 and m["popups"][0]["call"] == "window.open"
    assert m["cookies_audit_only"] == ["APP_GaeinNo"]
    cl = m["checklist"]
    assert "pageload-postback-only" in ids(cl) and "grid-no-paging" not in ids(cl) and "user-cond" in ids(cl)
    assert "popups" in ids(cl) and "cookie-APP_GaeinNo" not in ids(cl) and "cookie-APP_EobmuBuCd" in ids(cl)
    assert next(c for c in cl if c["id"] == "cookie-APP_EobmuBuCd")["keywords"] == ["APP_EobmuBuCd|EobmuBuCd|hagbu2"]
    assert next(c for c in cl if c["id"] == "grid-columns")["keywords"] == ["수강신청여부"]      # {chk01:} 제외·<br/> 제거
    sp = next(c for c in cl if c["id"] == "set-params")
    assert sp["keywords"] == ["Hagbeon|hagbeon|HAGBEON"]                                         # 인프라·감사 인자 제외


def test_indirect_auto_retrieve(tmp_path):
    cs = ("protected void Page_Load(object sender, EventArgs e)\n{\n  if (!this.IsPostBack)\n  {\n    InitPageSetting();\n  }\n}\n"
          "private void InitPageSetting()\n{\n  // Retrieve();\n  this.Retrieve학과();\n}\n")
    m = extract(_write(tmp_path, "Y01S", "<div/>", cs))
    assert m["page_load"]["auto_retrieve"] is True and m["page_load"]["via"] == "InitPageSetting→Retrieve학과"


def test_no_codebehind(tmp_path):
    p = tmp_path / "Z01S.aspx"
    p.write_text('<asp:Button id="b" runat="server" />', encoding="utf-8")
    m = extract(p)
    assert m["cs"] == "" and m["buttons"][0]["unwired"] is False and m["page_load"]["found"] is False
    assert build_checklist(m) == []


# ───────────────────────── 탐색 · 노드 ─────────────────────────

def test_find_priority_2024_then_2015(tmp_path):
    r24, r15 = tmp_path / "a24", tmp_path / "a15"
    for r in (r24 / "GEFF" / "X", r15 / "GEFF" / "Y", r15 / "bin"):
        r.mkdir(parents=True)
    (r15 / "GEFF" / "Y" / "kcb22s.aspx").write_text("x", encoding="utf-8")
    (r15 / "bin" / "KCB22S.aspx").write_text("x", encoding="utf-8")            # bin 하위는 보지 않는다
    p, src = find_asis_aspx({"asis_id": "KCB22S"}, [r24, r15])
    assert p == r15 / "GEFF" / "Y" / "kcb22s.aspx" and src == str(r15)        # 대소문자 무시
    (r24 / "GEFF" / "X" / "KCB22S.aspx").write_text("x", encoding="utf-8")
    assert find_asis_aspx({"asis_id": "KCB22S"}, [r24, r15])[0] == r24 / "GEFF" / "X" / "KCB22S.aspx"
    given = tmp_path / "given" / "KCB22S.aspx"
    given.parent.mkdir()
    given.write_text("x", encoding="utf-8")
    assert find_asis_aspx({"asis_id": "KCB22S", "asis_path": str(given.with_suffix(""))}, [r24, r15]) == (given, "args")
    assert find_asis_aspx({"asis_id": "NOPE"}, [r24, tmp_path / "missing"]) == (None, "")


class _D:
    def __init__(self, r24, r15):
        class C:
            class paths:
                pass
        self.config = C()
        self.config.paths.asis_2024_root = r24
        self.config.paths.asis_2015_root = r15


def test_node_found_and_missing(tmp_path):
    r15 = tmp_path / "a15" / "GEFF" / "ECAC" / "B"
    r15.mkdir(parents=True)
    shutil.copy(FX, r15 / "KCB22S.aspx")
    shutil.copy(FX.with_name(FX.name + ".cs"), r15 / "KCB22S.aspx.cs")
    node = asis_model_node(_D(tmp_path / "a24", tmp_path / "a15"))
    out = node({"args": {"asis_id": "KCB22S"}})
    assert out["asis_model"]["found"] is True and out["asis_model"]["source"] == str(tmp_path / "a15")
    assert "btn-unwired-btnSearch" in ids(out["asis_model"]["checklist"]) and "warnings" not in out
    miss = node({"args": {"asis_id": "NOPE01S"}})
    assert miss["asis_model"] == {"found": False, "reason": miss["asis_model"]["reason"], "checklist": []}
    assert "NOPE01S.aspx 미발견" in miss["warnings"][0]
