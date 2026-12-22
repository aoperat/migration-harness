"""GC-081~084 scan 규칙 합성 양성·음성 테스트 (개발자C 선임 물품마스터등록 확인사항).

실행: python -I tools/tests/test_receiving_team_format_rules.py
"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = _load("tsx_style_checker", "tsx-style-checker.py")
S = _load("sp_checker", "sp-checker.py")

ITEM = '<div className="{}"><div className="item-tit"><label>a</label></div><div className="item-cont" /></div>'
PAGE = '<PageHeader />\n<div className="search-box"><div className="form-table"><div className="row">{}</div></div></div>'
HEADER = '<div className="sec-header"><div className="btn-gr"><ButtonCtrl groupId="{}" /></div></div>{}'
GOOD_SP = """create procedure appdb1.x
(
    @a    char(1),  -- 가
    @bcd  int       -- 나
)
as
begin
    if (@a = '1')
    begin
        select 1
    end
    else if (exists (select 1))
        select 2
    drop table if exists #t
end
"""


class GridTitle(unittest.TestCase):
    def test_pos(self):
        self.assertEqual(len(T.grid_title_hits("<GridCtrl<IDto> keyExpr='a' data={d} />")), 1)

    def test_neg(self):
        self.assertEqual(T.grid_title_hits("<GridCtrl<IDto>\n ref={r}\n gridTitle=\"목록\"\n keyExpr='a'\n/>"), [])

    def test_neg_comment(self):
        self.assertEqual(T.grid_title_hits("{/* <GridCtrl keyExpr='a' /> */}"), [])

    def test_neg_spread(self):
        self.assertEqual(T.grid_title_hits("<GridCtrl {...props} />"), [])


class SearchCol(unittest.TestCase):
    def test_pos(self):
        self.assertEqual(len(T.search_col_hits(PAGE.format(ITEM.format("col-md-6 col-xxl-4")))), 1)

    def test_neg(self):
        self.assertEqual(T.search_col_hits(PAGE.format(ITEM.format("col-md-6 col-xxl-3"))), [])

    def test_neg_modal(self):
        src = "const A = ({ onClose }: AProps) => 0;\n" + PAGE.format(ITEM.format("col-md-12"))
        self.assertEqual(T.search_col_hits(src), [])

    def test_neg_no_page_header(self):
        src = PAGE.replace("<PageHeader />", "").format(ITEM.format("col-md-12"))
        self.assertEqual(T.search_col_hits(src), [])

    def test_neg_inner_col(self):
        inner = '<div className="col-md-6 col-xxl-3"><div className="item-tit" /><div className="col-auto" /></div>'
        self.assertEqual(T.search_col_hits(PAGE.format(inner)), [])


class FormButtonPlace(unittest.TestCase):
    def test_pos_save(self):
        self.assertEqual(len(T.form_button_place_hits(HEADER.format("SAVE", '<div className="form-table" />'))), 1)

    def test_pos_insert(self):
        self.assertEqual(len(T.form_button_place_hits(HEADER.format("INSERT", '<div className="form-table" />'))), 1)

    def test_neg_grid_next(self):
        src = HEADER.format("SAVE", "<GridCtrl keyExpr='a' /><div className=\"form-table\" />")
        self.assertEqual(T.form_button_place_hits(src), [])

    def test_neg_form_bottom(self):
        src = '<div className="form-table" /><div className="btn-gr text-end"><ButtonCtrl groupId="SAVE" /></div>'
        self.assertEqual(T.form_button_place_hits(src), [])

    def test_neg_other_button(self):
        self.assertEqual(T.form_button_place_hits(HEADER.format("ETC1", '<div className="form-table" />')), [])


class SpFormat(unittest.TestCase):
    def test_neg(self):
        self.assertEqual(S.sp_format_hits(GOOD_SP), ([], [], []))

    def test_pos_type_align(self):
        self.assertTrue(S.sp_format_hits(GOOD_SP.replace("@a    char", "@a char"))[0])

    def test_pos_comment_align(self):
        self.assertTrue(S.sp_format_hits(GOOD_SP.replace("int       --", "int --"))[0])

    def test_neg_single_param(self):
        sql = "create procedure x\n(\n    @a char(1) -- 가\n)\nas\nbegin\n    select 1\nend\n"
        self.assertEqual(S.sp_format_hits(sql), ([], [], []))

    def test_neg_tab_aligned(self):
        sql = GOOD_SP.replace("@a    char", "@a\t\tchar").replace("@bcd  int", "@bcd\tint")
        self.assertEqual(S.sp_format_hits(sql)[0], [])

    def test_pos_no_begin_end(self):
        sql = GOOD_SP.replace("as\nbegin\n", "as\n").rstrip()[:-3] + "\n"
        self.assertEqual(len(S.sp_format_hits(sql)[1]), 2)

    def test_pos_if(self):
        self.assertEqual(len(S.sp_format_hits(GOOD_SP.replace("if (@a = '1')", "if @a = '1'"))[2]), 1)

    def test_pos_else_if(self):
        sql = GOOD_SP.replace("else if (exists (select 1))", "else if exists (select 1)")
        self.assertEqual(len(S.sp_format_hits(sql)[2]), 1)

    def test_neg_if_in_string_comment_drop(self):
        sql = GOOD_SP.replace("select 2", "select 'if x' -- if y")
        self.assertEqual(S.sp_format_hits(sql)[2], [])


if __name__ == "__main__":
    unittest.main()
