"""tsx-style-checker 신규 규칙(GRID-KEYEXPR / UTIL-IMPORT-PATH / GRID-DEAD-PROP) 합성 양성·음성 테스트.

실행: python -I -m unittest tools/tests/test_tsx_style_checker.py  (또는 python -I tools/tests/test_tsx_style_checker.py)
"""
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("tsx_style_checker", ROOT / "tools" / "tsx-style-checker.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


class GridKeyExpr(unittest.TestCase):
    def test_pos_missing(self):
        self.assertEqual(len(M.grid_keyexpr_hits("<GridCtrl columns={c} dataSource={d} />")), 1)

    def test_pos_multiline_missing(self):
        src = "<GridCtrl\n  ref={r}\n  gridTitle='a'\n  dataSource={d}\n/>"
        self.assertEqual(len(M.grid_keyexpr_hits(src)), 1)

    def test_pos_arrow_in_attr_not_end(self):
        src = "<GridCtrl\n  onX={(e) => { go(e); }}\n  dataSource={d}\n/>"
        self.assertEqual(len(M.grid_keyexpr_hits(src)), 1)

    def test_neg_string(self):
        self.assertEqual(M.grid_keyexpr_hits("<GridCtrl keyExpr='id' columns={c} />"), [])

    def test_neg_multiline(self):
        src = "<GridCtrl\n  ref={r}\n  keyExpr=\"id\"\n  onX={(e) => e.x > 1}\n/>"
        self.assertEqual(M.grid_keyexpr_hits(src), [])

    def test_neg_array(self):
        self.assertEqual(M.grid_keyexpr_hits("<GridCtrl keyExpr={['a','b']} columns={c}>\n</GridCtrl>"), [])

    def test_neg_keyexpr_in_later_tag(self):
        # 다음 GridCtrl 의 keyExpr 가 앞 태그에 귀속되면 안 됨
        src = "<GridCtrl a={1} />\n<GridCtrl keyExpr='x' />"
        self.assertEqual(len(M.grid_keyexpr_hits(src)), 1)

    def test_neg_comment_and_other_component(self):
        self.assertEqual(M.grid_keyexpr_hits("{/* <GridCtrl a={1} /> */}\n<GridCtrlFoo a={1} />"), [])


class UtilImport(unittest.TestCase):
    def test_pos(self):
        self.assertEqual(len(M.util_import_hits("import { a } from '@shared/lib/helper/util';")), 1)

    def test_pos_double_quote(self):
        self.assertEqual(len(M.util_import_hits('import { a } from "@shared/lib/helper/util"')), 1)

    def test_neg(self):
        self.assertEqual(M.util_import_hits("import { a } from '@shared/lib';"), [])

    def test_neg_comment(self):
        self.assertEqual(M.util_import_hits("// from '@shared/lib/helper/util'\n"), [])


class DeadProp(unittest.TestCase):
    def test_pos(self):
        src = "const columns = [\n { dataField: 'a', type: 'number', numberFormat: '#,##0' },\n];"
        self.assertEqual(len(M.grid_dead_prop_hits(src)), 1)

    def test_neg_none(self):
        src = "const columns = [{ dataField: 'a', type: 'number', decimalDigits: 2 }];"
        self.assertEqual(M.grid_dead_prop_hits(src), [])

    def test_neg_comment_and_string(self):
        src = "// numberFormat: '#'\nconst s = 'numberFormat: x';\n"
        self.assertEqual(M.grid_dead_prop_hits(src), [])


class CliSeverity(unittest.TestCase):
    def _run(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "T.tsx"
            p.write_text(text, encoding="utf-8")
            r = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "tsx-style-checker.py"), str(p)],
                               capture_output=True, text=True, encoding="utf-8")
            return r.stdout

    def test_high_counts_ch(self):
        out = self._run("<GridCtrl columns={c} />")
        self.assertIn("FAIL", out)
        self.assertIn("[High]", out)
        self.assertRegex(out, r"TSX_RESULT: PASS=\d+ FAIL=\d+ SKIP=0 CH=1")

    def test_low_only_ch0(self):
        out = self._run("import { a } from '@shared/lib/helper/util';\n<GridCtrl keyExpr='id' />")
        self.assertIn("[Low]", out)
        self.assertRegex(out, r"CH=0")


# ── GC-072~076 개발자C 선임 물품등록 수정요청 (2026-11-06) ──────────────────
def _field(inner: str) -> str:
    return f'<div className="col-md-4"><div className="item-tit"><label>x</label></div><div className="item-cont">{inner}</div></div>'


class ReadonlyTextCtrl(unittest.TestCase):
    def test_pos_all_disabled(self):
        src = '<div className="form-table"><div className="row">' + _field('<TextCtrl id="a" value={v} disabled />') \
              + _field('<TextCtrl id="b" value={w} readOnly />') + '</div></div>'
        self.assertEqual(len(M.readonly_textctrl_hits(src)), 1)

    def test_neg_mixed_input_form(self):
        src = '<div className="form-table"><div className="row">' + _field('<TextCtrl id="a" value={v} disabled />') \
              + _field('<TextCtrl id="b" value={w} onChange={f} />') + '</div></div>'
        self.assertEqual(M.readonly_textctrl_hits(src), [])

    def test_neg_conditional_disabled(self):
        src = '<div className="form-table">' + _field('<TextCtrl disabled={isLock} />') + _field('<TextCtrl disabled={isLock} />') + '</div>'
        self.assertEqual(M.readonly_textctrl_hits(src), [])

    def test_neg_direct_binding(self):  # 작업자 VFB004_03 패턴
        src = '<div className="form-table">' + _field('<div id="q">{info.qty}</div>') + _field('<div>{info.nm}</div>') + '</div>'
        self.assertEqual(M.readonly_textctrl_hits(src), [])


class NoticeClass(unittest.TestCase):
    def test_pos_plain_p(self):
        self.assertEqual(len(M.notice_class_hits('<div><p className="text-danger">※ 저장 후 반영됩니다.</p></div>')), 1)

    def test_pos_info_text_multiline(self):
        self.assertEqual(len(M.notice_class_hits('<p className="info-text">첫 줄<br />둘째 줄</p>')), 1)

    def test_neg_info_text_one_line(self):
        self.assertEqual(M.notice_class_hits('<p className="info-text">※ 한 줄 안내</p>'), [])

    def test_neg_message_box(self):
        src = '<div className="message-box01"><ul><li>※ 첫째</li><li>※ 둘째</li></ul></div>'
        self.assertEqual(M.notice_class_hits(src), [])

    def test_neg_field_note_and_string_html(self):
        self.assertEqual(M.notice_class_hits(_field('<div className="col-auto">※ 부가세 제외</div>')), [])
        self.assertEqual(M.notice_class_hits('const h = `<span>※ 자주 묻는 질문</span>`;'), [])


class PopupTextButton(unittest.TestCase):
    OPEN = "const openPop = async () => { await openModalWithComponent('t', 'POP', 'system', {}); };\n"

    def test_pos_detached_search_button(self):
        src = self.OPEN + _field('<div className="row"><div className="col"><TextCtrl value={c} /></div>'
                                 '<div className="col-auto"><ButtonCtrl text="검색" onClick={() => void openPop()} /></div></div>')
        self.assertEqual(len(M.popup_text_button_hits(src)), 1)

    def test_neg_input_group_icon(self):  # 작업자 VFB004_01 물품분류코드 패턴
        src = self.OPEN + _field('<div className="input-group"><TextCtrl value={c} />'
                                 '<ButtonCtrl groupId="SEARCH" variant="light" onClick={() => void openPop()} /></div>')
        self.assertEqual(M.popup_text_button_hits(src), [])

    def test_neg_commpopctrl(self):
        self.assertEqual(M.popup_text_button_hits(_field('<CommPopCtrl codeValue={c} componentCode="X" />')), [])

    def test_neg_action_button(self):  # 팝업을 열지 않는 동작 버튼(상한선설정·문서보기)
        src = _field('<TextCtrl value={c} /><ButtonCtrl text="상한선설정" onClick={() => void handleSet()} />')
        self.assertEqual(M.popup_text_button_hits(src), [])


class FormHeader(unittest.TestCase):
    FORM = '<div className="form-table">' + _field('<TextCtrl value={v} onChange={f} />') + '</div>'

    def test_pos_no_header(self):
        self.assertEqual(len(M.form_header_hits('<div id="content">' + self.FORM + '</div>')), 1)

    def test_pos_after_grid(self):
        src = '<GridCtrl keyExpr="k" gridTitle="목록" />' + self.FORM
        self.assertEqual(len(M.form_header_hits(src)), 1)

    def test_neg_sec_header(self):
        src = '<div className="sec-header"><div className="header-gr"><h3 className="tit-h3">회계정보 등록</h3></div></div>' + self.FORM
        self.assertEqual(M.form_header_hits(src), [])

    def test_neg_header_gr_only(self):  # TAB001_06 패턴
        src = '<div className="header-gr mt-3"><h4 className="tit-h3">징계등록</h4></div>' + self.FORM
        self.assertEqual(M.form_header_hits(src), [])

    def test_neg_search_box_and_modal(self):
        sb = '<div className="search-box"><div className="form-table">' + _field('<TextCtrl value={v} onChange={f} />') + '</div></div>'
        self.assertEqual(M.form_header_hits(sb), [])
        modal = 'type Props = { onClose?: (v: null) => void };\n' + self.FORM
        self.assertEqual(M.form_header_hits(modal), [])
        inline = '<ModalBase onClose={c}>' + self.FORM + '</ModalBase>'
        self.assertEqual(M.form_header_hits(inline), [])

    def test_neg_korean_text_before_close(self):  # 한글 뒤 닫는 태그(<div>년</div>) 파싱 — TAB001_12 회귀
        src = '<div className="sec-header"><h3 className="tit-h3">경력</h3></div><div className="form-table">' \
              + _field('<div className="col-auto">년</div><TextCtrl value={v} onChange={f} />') + '</div>'
        self.assertEqual(M.form_header_hits(src), [])


class GridButtonPlace(unittest.TestCase):
    FN = ("const handleDelete = async () => { const rows = await grid01Ref.current?.getSelectedRows(); };\n"
          "const handleAdd = () => { grid01Ref.current?.addRow(); };\n"
          "const handlePick = async () => { const r = await grid01Ref.current?.getSelectedRows(); onClose(r); };\n")

    def test_pos_delete_below_grid(self):
        src = self.FN + '<GridCtrl keyExpr="k" /><div className="btn-gr text-end">' \
              '<ButtonCtrl groupId="DELETE" text={getMsg(\'4\')} onClick={() => void handleDelete()} /></div>'
        self.assertEqual(len(M.grid_button_place_hits(src)), 1)

    def test_pos_add_below_grid(self):
        src = self.FN + '<GridCtrl keyExpr="k" /><div className="btn-gr"><ButtonCtrl groupId="INSERT" text="신규" onClick={handleAdd} /></div>'
        self.assertEqual(len(M.grid_button_place_hits(src)), 1)

    def test_neg_in_toolbar_inline_and_const(self):
        inline = self.FN + '<GridCtrl keyExpr="k" renderAfterButtons={[<ButtonCtrl key="d" groupId="DELETE" onClick={() => void handleDelete()} />]} />'
        self.assertEqual(M.grid_button_place_hits(inline), [])
        const = self.FN + 'const btns = [<ButtonCtrl key="d" groupId="DELETE" onClick={() => void handleDelete()} />];\n' \
                '<GridCtrl keyExpr="k" renderAfterButtons={btns} />'
        self.assertEqual(M.grid_button_place_hits(const), [])

    def test_neg_sec_header_above_grid(self):
        src = self.FN + '<div className="sec-header"><h3 className="tit-h3">목록</h3><div className="btn-gr">' \
              '<ButtonCtrl groupId="DELETE" onClick={handleDelete} /></div></div><GridCtrl keyExpr="k" />'
        self.assertEqual(M.grid_button_place_hits(src), [])

    def test_neg_selection_popup_confirm(self):  # VFPOPMulpumSeontag 패턴 — 선택 확인 버튼
        src = self.FN + '<GridCtrl keyExpr="k" /><div className="btn-gr"><ButtonCtrl groupId="SAVE" text="선택" onClick={handlePick} /></div>'
        self.assertEqual(M.grid_button_place_hits(src), [])


if __name__ == "__main__":
    unittest.main()
