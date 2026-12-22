"""tools/sp_exec_compare 순수 모듈 테스트 (DB 없음)."""
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tools/
from sp_exec_compare import cases as CS, compare as CM, db as DB, pairs as PR, params as PM, report as RP  # noqa: E402

SPEC_A = """
### SP 목록

| 구분 | ASIS SP | TOBE SP | 반환 타입 |
|---|---|---|---|
| 처리(저장) | `appdb1.산학_물품관리_불용및손망실관리_불용및손망실신청품목_처리` | `appdb1.차세대_산학_물품관리_불용및손망실품관리_불용및손망실품폐기처리_저장` (신규) | `IEnumerable<X>` |

### 다음 절
| `차세대_다른것_조회` | `산학_무시_조회` |
"""

SPEC_B = """
### SP 목록
| # | 용도 | ASIS SP명 | TOBE SP명 | 반환 타입 |
|---|---|---|---|---|
| 1 | 현재 급여계좌 | `일반_급여관리_급여관리_급여계좌신청등록_현급여계좌조회` | `차세대_원스탑_일반행정_급여및회계_급여(개인)계좌신청_조회_03` | `IEnumerable<A>` |
| — | 출력 | `일반_급여관리_급여관리_급여계좌신청등록_출력` (ASIS 화면 미연결) | `차세대_원스탑_일반행정_급여및회계_급여(개인)계좌신청_출력` — **목록 미사용** | — |
| 6 | 저장 | `일반_X_등록` | `차세대_일반_Y_저장` (기존 SP 호출만) | `Task<int>` |
"""


# ── pairs ──

def test_bare_strips_schema_and_brackets():
    assert PR.bare("appdb1.[차세대_X_조회]") == "차세대_X_조회"
    assert PR.bare("`appdb1.산학_X_처리`") == "산학_X_처리"
    assert PR.bare("dbo.산학_X") == "산학_X"


def test_pairs_from_spec_variants():
    p = PR.pairs_from_spec(SPEC_A)
    assert [(x.asis, x.tobe, x.role) for x in p] == [
        ("산학_물품관리_불용및손망실관리_불용및손망실신청품목_처리", "차세대_산학_물품관리_불용및손망실품관리_불용및손망실품폐기처리_저장", "저장")]
    q = PR.pairs_from_spec(SPEC_B)
    assert [(x.asis, x.tobe) for x in q] == [
        ("일반_급여관리_급여관리_급여계좌신청등록_현급여계좌조회", "차세대_원스탑_일반행정_급여및회계_급여(개인)계좌신청_조회_03"),
        ("일반_X_등록", "차세대_일반_Y_저장")]
    assert q[0].role == "조회" and q[1].role == "저장"
    assert q[0].reuse is False and q[1].reuse is True  # "(기존 SP 호출만)" 문구 → 재사용 추정
    assert PR.pairs_from_spec("# 없음") == []


def test_role_and_mutating():
    assert PR.role_of("차세대_A_조회_05") == "조회" and PR.role_of("차세대_A_엑셀") == "엑셀" and PR.role_of("차세대_A") == ""
    assert PR.is_mutating("저장") and PR.is_mutating("처리") and not PR.is_mutating("조회")


# ── params ──

BODY = """
create procedure appdb1.산학_X_조회
( @sincheong_fr_dt char(8), @sincheong_to_dt char(8), @sincheong_gb varchar(6), @keyword varchar(50), @pageIndex int, @pageSize int )
as
begin
  -- 주석: a.sincheong_gb = @ignored
  if @sincheong_gb is null set @sincheong_gb = '%'
  select a.sincheong_no, a.sincheong_dt, b.mulpum_nm
    from appdb1.tke320m a
    join appdb1.tke320d b on b.sincheong_no = a.sincheong_no
   where a.sincheong_dt between @sincheong_fr_dt and @sincheong_to_dt
     and a.sincheong_gb like @sincheong_gb + '%'
     and (@keyword is null or b.mulpum_nm like '%' + @keyword + '%')
   order by a.sincheong_no
end
"""


def test_param_bindings_resolve_alias_to_table():
    b = PM.param_bindings(BODY)
    assert b["sincheong_fr_dt"] == ("tke320m", "sincheong_dt", "between")
    assert b["sincheong_to_dt"] == ("tke320m", "sincheong_dt", "between")
    assert b["sincheong_gb"] == ("tke320m", "sincheong_gb", "like")
    assert b["keyword"] == ("tke320d", "mulpum_nm", "like")
    assert "pageindex" not in b and "ignored" not in b


def test_wildcard_and_order_and_mutation_tables():
    assert PM.wildcard_value(BODY, "sincheong_gb") is None       # NULL 치환 경로 → NULL
    assert PM.wildcard_value("where x like @p + '%'", "p") == "%"
    assert PM.wildcard_value("where x = @p", "p") is None
    assert PM.has_order_by(BODY) is True and PM.has_order_by("select 1") is False
    body2 = "update appdb1.tke320m set a=1 where x=@p; delete from appdb1.tke210m where y=@p; insert into appdb1.tke320d(a) values(1)"
    assert PM.mutation_tables(body2) == ["tke210m", "tke320d", "tke320m"]
    assert PM.danger(body2) == []
    assert PM.danger("exec master..xp_cmdshell 'dir'") == ["xp_cmdshell"]
    assert PM.danger("select * from srv.db.dbo.t") == ["4-part name"]


def test_map_params_defaults_and_report():
    asis = [("sincheong_gb", "varchar"), ("pageIndex", "int"), ("pageSize", "int")]
    tobe = [("sincheong_gb", "varchar"), ("isadmin", "bit"), ("ip", "varchar"), ("id", "varchar"), ("extra_no", "int"), ("memo", "varchar")]
    m = PM.map_params(asis, tobe)
    assert m.shared == ["sincheong_gb"]
    assert m.asis_only == {"pageIndex": 1, "pageSize": 100000}
    assert m.tobe_only == {"isadmin": 1, "ip": "127.0.0.1", "id": "SYSTEM", "extra_no": 0, "memo": None}
    assert m.tobe_names["sincheong_gb"] == "sincheong_gb"


# ── cases ──

def test_case_matrix_shapes_and_cap():
    samples = {"sincheong_gb": ["G45001", "G45002", "G45003"], "keyword": ["모니터"]}
    dates = {("sincheong_fr_dt", "sincheong_to_dt"): [("20150101", "20261231"), ("20150101", "20200101"), ("20260101", "20260131")]}
    wild = {"sincheong_gb": None, "keyword": None, "sincheong_fr_dt": None, "sincheong_to_dt": None}
    cs = CS.build_cases(["sincheong_fr_dt", "sincheong_to_dt", "sincheong_gb", "keyword"], samples, dates, wild, max_cases=30)
    assert cs[0] == {"_name": "all-wildcard", "sincheong_fr_dt": None, "sincheong_to_dt": None, "sincheong_gb": None, "keyword": None}
    names = [c["_name"] for c in cs]
    assert names.count("all-null") == 0 or names.count("all-null") == 1  # all-null 은 all-wildcard 와 같으면 중복 제거
    assert any(n.startswith("one:sincheong_gb=") for n in names) and "all-first" in names
    assert len(cs) <= 30 and len({tuple(sorted((k, str(v)) for k, v in c.items())) for c in cs}) == len(cs)
    big = {f"p{i}": ["a", "b", "c"] for i in range(20)}
    out = CS.build_cases(list(big), big, {}, {k: None for k in big}, max_cases=30)
    assert len(out) == 30 and out[-1]["_name"] == "all-first"  # all-null 은 all-wildcard(전부 None) 와 중복 제거됨


def test_rowstate_cases_expand():
    base = [{"_name": "all-wildcard", "sabeon": None}]
    out = CS.with_rowstate(base, ["C", "U", "D"])
    assert [c["rowstate"] for c in out] == ["C", "U", "D"] and out[0]["_name"] == "all-wildcard/rowstate=C"


# ── compare ──

def test_normalize_values():
    assert CM.norm("abc  ") == "abc" and CM.norm(None) is None and CM.norm(1.50) == Decimal("1.5")
    assert CM.norm(Decimal("2.0")) == Decimal("2") and CM.norm(date(2026, 1, 2)) == "2026-01-02"
    assert CM.norm(datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02T03:04:05" and CM.norm(b"\x01") == "01"
    assert CM.norm(True) == 1


def test_compare_resultsets_ordered_and_unordered():
    a = [{"sabeon": "A1", "amt": Decimal("1.0"), "only_a": 1}, {"sabeon": "B2", "amt": 2}]
    b = [{"SABEON": "B2", "amt": 2.0, "decrypted": "x"}, {"SABEON": "A1 ", "amt": 1}]
    r = CM.compare_rows(a, b, ordered=False)
    assert r["verdict"] == "PASS" and r["asis_only"] == ["only_a"] and r["tobe_only"] == ["decrypted"]
    r2 = CM.compare_rows(a, b, ordered=True)
    assert r2["verdict"] == "DIFF" and r2["diff"][0]["row"] == 0
    r3 = CM.compare_rows(a, [b[1]], ordered=False)
    assert r3["verdict"] == "DIFF" and r3["rows"] == (2, 1) and r3["diff"][0]["kind"] == "rowcount"


def test_null_vs_empty_is_low_diff():
    r = CM.compare_rows([{"x": None}], [{"x": ""}], ordered=False)
    assert r["verdict"] == "DIFF" and r["diff"][0]["severity"] == "low"


def test_pair_verdict_and_summary():
    cases = [{"verdict": "PASS"}, {"verdict": "DIFF"}, {"verdict": "ERROR"}]
    assert CM.pair_verdict(cases, reuse=False) == "DIFF" and CM.pair_verdict(cases, reuse=True) == "DIFF_REUSE"
    assert CM.pair_verdict([{"verdict": "PASS"}], reuse=True) == "PASS"
    assert CM.pair_verdict([{"verdict": "PASS"}, {"verdict": "ERROR"}], reuse=False) == "ERROR"
    assert CM.pair_verdict([], reuse=False) == "SKIP" and CM.pair_verdict([{"verdict": "SKIP"}], reuse=False) == "SKIP"
    line = CM.summary_line([{"verdict": "PASS"}, {"verdict": "DIFF"}, {"verdict": "DIFF_REUSE"}, {"verdict": "SKIP"}, {"verdict": "ERROR"}])
    assert line == "SPEXEC_RESULT: pairs=5 pass=1 diff=1 diff_reuse=1 skip=1 error=1"


# ── db (가짜 커서) ──

class FakeCur:
    def __init__(self, results=None, fail_on=None):
        self.sql = []
        self.results = results or []
        self.fail_on = fail_on
        self.description = None
        self._rows = []
        self._sets = []

    def execute(self, sql, params=None):
        self.sql.append((sql.strip(), params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("boom")
        if sql.strip().upper().startswith("EXEC"):
            self._sets = list(self.results)
            self._load()
        elif "CHECKSUM_AGG" in sql:
            self.description = [("cnt",), ("cs",)]
            self._rows = [(7, 123)]

    def _load(self):
        if self._sets:
            cols, rows = self._sets.pop(0)
            self.description = [(c,) for c in cols]
            self._rows = rows
        else:
            self.description = None
            self._rows = []

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def nextset(self):
        if not self._sets:
            return False
        self._load()
        return True


def test_run_in_tran_captures_sets_and_rolls_back():
    cur = FakeCur(results=[(["a", "b"], [(1, "x")]), (["n"], [(5,)])])
    r = DB.run_in_tran(cur, "차세대_X_조회", {"p1": "v", "p2": None}, mutation_tables=[], exclude_cols={})
    assert cur.sql[0][0] == "BEGIN TRAN" and cur.sql[-1][0] == "ROLLBACK TRAN"
    assert cur.sql[1][0] == "EXEC appdb1.[차세대_X_조회] @p1=%s, @p2=%s" and cur.sql[1][1] == ("v", None)
    assert r["sets"] == [[{"a": 1, "b": "x"}], [{"n": 5}]] and r["error"] is None


def test_run_in_tran_mutation_state_and_error():
    cur = FakeCur(results=[(["cnt"], [(3,)])])
    r = DB.run_in_tran(cur, "차세대_X_저장", {"p": 1}, mutation_tables=["tke320m"],
                       exclude_cols={"tke320m": {"sujeong_dt"}, "tke320m#all": ["no", "sujeong_dt", "amt"]})
    assert r["state"] == {"tke320m": (7, 123)}
    assert any("CHECKSUM([no], [amt])" in s for s, _ in cur.sql)
    cur2 = FakeCur(fail_on="EXEC")
    r2 = DB.run_in_tran(cur2, "차세대_X_저장", {"p": 1}, mutation_tables=[], exclude_cols={})
    assert r2["error"] and cur2.sql[-1][0] == "ROLLBACK TRAN"


def test_state_sql_and_audit_exclusions():
    sql = DB.state_sql("tke320m", ["sincheong_no", "sujeong_dt", "ip", "id", "amt"], exclude={"sujeong_dt", "ip", "id"})
    assert sql == "SELECT COUNT(*) AS cnt, CHECKSUM_AGG(CHECKSUM([sincheong_no], [amt])) AS cs FROM appdb1.[tke320m]"
    ex = DB.audit_exclusions([("sincheong_no", "char"), ("sujeong_dt", "datetime"), ("iblyeog_ip", "varchar"), ("amt", "decimal"), ("deungrog_ilsi", "char")])
    assert ex == {"sujeong_dt", "iblyeog_ip", "deungrog_ilsi"}
    assert DB.key_values_from_rows([{"Sabeon": "A1", "x": 1}], ["sabeon", "y"]) == {"sabeon": "A1"}


# ── report ──

def test_render_md_lists_pairs_and_diffs():
    res = {"tobe_id": "VFF003", "pairs": [{"asis": "A", "tobe": "B", "role": "저장", "reuse": False, "verdict": "DIFF",
            "param_map": {"shared": ["p"], "asis_only": {}, "tobe_only": {"isadmin": 1}},
            "cases": [{"name": "all-wildcard", "verdict": "DIFF", "rows": (3, 2),
                       "diff": [{"row": -1, "col": "*", "asis": 3, "tobe": 2, "severity": "high", "kind": "rowcount"}]}]}]}
    md = RP.render_md(res)
    assert "| A | B | 저장 | 신규 | DIFF |" in md and "all-wildcard" in md and "rowcount" in md and "isadmin" in md


def test_positional_alignment_catches_unnamed_column_diff():
    # VFF003 실측: ASIS 무명 컬럼('') ↔ TOBE cheoli_count — 이름 교집합이 없어도 위치로 비교해야 한다
    assert CM.align_columns(["", "x"], ["cheoli_count", "x"]) == [("x", "x", "name"), ("", "cheoli_count", "position")]
    r = CM.compare_rows([{"": 3}], [{"cheoli_count": 2}], ordered=False)
    assert r["verdict"] == "DIFF" and r["diff"][0]["col"] == "↔cheoli_count" and r["asis_only"] == [] and r["tobe_only"] == []
    assert CM.compare_rows([{"": 3}], [{"cheoli_count": 3}], ordered=False)["verdict"] == "PASS"
    # 남은 컬럼 개수가 다르면 위치 짝 없음 → 한쪽 전용으로 보고
    r2 = CM.compare_rows([{"a": 1, "b": 2}], [{"a": 1, "c": 2, "d": 3}], ordered=False)
    assert r2["verdict"] == "PASS" and r2["asis_only"] == ["b"] and r2["tobe_only"] == ["c", "d"]
    # 이름 일치가 있으면 남은 유명 컬럼끼리는 위치로 묶지 않는다(TOBE 복호화 컬럼 추가 = 의도된 차이)
    r3 = CM.compare_rows([{"a": 1, "raw": "enc"}], [{"a": 1, "dec": "plain"}], ordered=False)
    assert r3["verdict"] == "PASS" and r3["asis_only"] == ["raw"] and r3["tobe_only"] == ["dec"]
    # 이름 일치가 전혀 없고 컬럼 수가 같으면 전부 위치로
    assert CM.compare_rows([{"x1": 1, "x2": 2}], [{"y1": 1, "y2": 3}], ordered=False)["verdict"] == "DIFF"


def test_date_spans_use_calendar_midpoint():
    class C:
        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return ("20070321", "20261104")
    spans = DB.date_spans(C(), "t", "c")
    assert spans[0] == ("20070321", "20261104") and spans[2] == ("20261101", "20261104")
    mid = spans[1][1]
    assert len(mid) == 8 and 1 <= int(mid[4:6]) <= 12 and 1 <= int(mid[6:8]) <= 31


def test_decrypt_difference_is_intended_pass():
    enc = "0100000001ffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    r = CM.compare_rows([{"sabeon": "A", "gyejwa_no": enc}], [{"sabeon": "A", "gyejwa_no": "123456789012"}], ordered=False)
    assert r["verdict"] == "PASS" and r["diff"][0]["severity"] == "info" and r["notes"] == ["복호화 컬럼(의도된 차이): gyejwa_no"]
    # 평문끼리 다르면 여전히 DIFF
    assert CM.compare_rows([{"g": "111"}], [{"g": "222"}], ordered=False)["verdict"] == "DIFF"
