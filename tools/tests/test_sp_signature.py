"""sp-signature detect_smells 합성 양성·음성 테스트 (DB 없이 본문 문자열 직접 투입).

실행: python -I tools/tests/test_sp_signature.py
"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("sp_signature", ROOT / "tools" / "sp-signature.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)

POS = """create proc dbo.p @isadmin int, @jumin varchar(14) as
select convert(char(08), v.ackdate) as ackdate, x.name
from vccssme.eccms.dbo.tblack v
join appdb1.dbo.tbl x on appdb1.sf_차세대_공통_암호화관리_복호화(x.jumin_no,0,@isadmin,'jumin') = v.ownersocialno
where replace(v.ackdate,'-','') >= '20260101'
"""

NEG = """create proc dbo.p @isadmin int as
select convert(char(10), v.d, 120) as d,
       appdb1.sf_차세대_공통_암호화관리_복호화(x.jumin_no,0,@isadmin,'jumin') as jumin_no
from appdb1.dbo.tbl x join appdb1.dbo.v v on x.id = v.id
where replace(v.other,'-','') >= '2026'
"""


class Smells(unittest.TestCase):
    def test_positive_all_kinds(self):
        kinds = {s["kind"] for s in M.detect_smells(POS)}
        self.assertEqual(kinds, {"date-truncate", "decrypt-join", "isadmin-gate", "linked-server"})

    def test_negative_none(self):
        # 복호화는 결과 컬럼에만, 3부 이름, 서로 다른 식별자 → smell 0
        self.assertEqual(M.detect_smells(NEG), [])

    def test_comment_ignored(self):
        self.assertEqual(M.detect_smells("-- from a.b.c.d x\n/* join e.f.g.h */ select 1"), [])


if __name__ == "__main__":
    unittest.main()
