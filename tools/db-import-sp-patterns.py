#!/usr/bin/env python3
"""
db-import-sp-patterns.py — sp_migration_patterns 테이블에 19건 upsert

소스: specs/sp-migration-report.md (분석 완료 데이터 hardcode)
사용법:
    python tools/db-import-sp-patterns.py [--db PATH] [--dry-run]
"""
from __future__ import annotations
import argparse
import io
import sqlite3
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"

RECORDS = [
    # ── naming (6건) ──────────────────────────────────────────
    dict(
        category="naming", subcategory="prefix", priority=1,
        pattern_name="차세대_ 접두사 전면 추가",
        asis_pattern="시스템명_대분류_소분류_기능",
        tobe_pattern="차세대_시스템명_대분류_소분류_프로그램명_기능",
        example_asis="학사_입시관리학부_등록관리_등록금고지서_출력",
        example_tobe="차세대_학사_등록관리_등록관리(신입학)_신입생등록금통지서_출력",
        notes="SF도 동일: SF_공통_코드관리_... → sf_차세대_공통_코드관리_...",
    ),
    dict(
        category="naming", subcategory="verb", priority=2,
        pattern_name="기능어 표준화 — _등록 → _저장",
        asis_pattern="_등록",
        tobe_pattern="_저장",
        example_asis="공통_코드관리_공통코드등록_대표코드등록",
        example_tobe="차세대_부속_시스템관리_공통코드관리_공통코드등록_저장",
        notes="268개 프로그램(36.6%) 해당",
    ),
    dict(
        category="naming", subcategory="verb", priority=3,
        pattern_name="기능어 표준화 — _생성 → _저장",
        asis_pattern="_생성",
        tobe_pattern="_저장",
        example_asis="학사_학자금레이아웃_생성",
        example_tobe="차세대_학사_..._저장",
        notes="54개 프로그램(7.4%) 해당",
    ),
    dict(
        category="naming", subcategory="verb", priority=4,
        pattern_name="기능어 표준화 — _레포트 → _출력 / EXCEL → _엑셀",
        asis_pattern="_레포트 / _EXCEL / EXCEL",
        tobe_pattern="_출력 / _엑셀",
        example_asis="학사_등록관리_등록금레포트 / 학사_장학_EXCEL출력",
        example_tobe="차세대_학사_등록관리_..._출력 / 차세대_학사_장학_..._엑셀",
        notes="레포트 13개(1.8%), EXCEL 다수 해당",
    ),
    dict(
        category="naming", subcategory="separation", priority=5,
        pattern_name="SP 기능별 분리 — CRUD 단일 SP → 기능별 분리",
        asis_pattern="단일 SP + @rowstate C/U/D",
        tobe_pattern="_조회 / _저장 / _삭제 / _엑셀 / _출력 분리",
        example_asis="공통_코드관리_공통코드등록_대표코드등록 (rowstate C/U/D 처리)",
        example_tobe="차세대_..._저장, 차세대_..._삭제 (별도 SP)",
        notes="TOBE SP 수가 ASIS보다 증가하는 주요 원인",
    ),
    dict(
        category="naming", subcategory="index", priority=6,
        pattern_name="복수 조회 SP 인덱스 — _조회_01, _조회_02",
        asis_pattern="조회 SP마다 다른 이름",
        tobe_pattern="메인 _조회 + 추가는 _조회_01, _조회_02",
        example_asis="개인별등록환불내역조회_조회A, _조회B",
        example_tobe="차세대_..._개인별등록환불내역조회_조회, _조회_01, _조회_02",
        notes=None,
    ),
    # ── parameter (6건) ────────────────────────────────────────
    dict(
        category="parameter", subcategory="transport", priority=10,
        pattern_name="파라미터 전달 방식 — RequestPacket → Anonymous Object",
        asis_pattern='QP[0].SetParam("@name", value)',
        tobe_pattern="var paramVal = new { prop_name = dto.PropName }; GetProc<T>(db, sp, paramVal)",
        example_asis='QP[0].SetParam("@comm_nm1", " %" + daepyoCd);',
        example_tobe='var paramVal = new { comm_nm1 = dto.DaepyoCd }; await _dapRepo.GetProc<UAA001Dto>(...)',
        notes="PascalCase → snake_case Dapper 자동 변환. 반환값 DataSet → Task<IEnumerable<T>>",
    ),
    dict(
        category="parameter", subcategory="injection", priority=11,
        pattern_name="@id/@ip 파라미터 자동 주입 — BaseDto + ActionFilter",
        asis_pattern="모든 저장 SP 호출마다 @id/@ip 수동 세팅",
        tobe_pattern="BaseDto.CurrentSabeon/@CurrentIp — DtoContextFilterAttribute가 자동 주입",
        example_asis='QP[0].SetParam("@id", COMMCookies.APP_ID); QP[0].SetParam("@ip", COMMCookies.APP_UserIP);',
        example_tobe="var ParamVal = new { id = dto.CurrentSabeon, ip = dto.CurrentIp };",
        notes="SP에 @id/@ip가 있으면 DapperRepository가 DTO 프로퍼티와 자동 매핑",
    ),
    dict(
        category="parameter", subcategory="rowstate", priority=12,
        pattern_name="rowstate 파라미터 완전 제거",
        asis_pattern='SetParam("@rowstate", "C"/"U"/"D")',
        tobe_pattern="rowstate 없음 — _저장/_삭제 SP 분리로 대체",
        example_asis='QP[0].SetParam("@rowstate", "C");',
        example_tobe="await _repo.저장(dto); // _저장 SP 직접 호출",
        notes="일부 SP는 @rowstate + IF 블록 구조 유지 (레거시)",
    ),
    dict(
        category="parameter", subcategory="null", priority=13,
        pattern_name='NULL 처리 방식 — 빈문자열("") → 실제 null',
        asis_pattern='SP 내부에서 빈 문자열("") 체크',
        tobe_pattern="Dapper가 DB 타입과 함께 실제 null 주입. DTO 미존재 파라미터는 자동 null",
        example_asis='if @val = "" set @val = null',
        example_tobe="// SP에서 체크 불필요 — Dapper가 null 그대로 전달",
        notes=None,
    ),
    dict(
        category="parameter", subcategory="date", priority=14,
        pattern_name="날짜 파라미터 전처리 위치 — 호출부 → DTO",
        asis_pattern='호출 코드에서 직접 처리: .ToString().Replace(".", "")',
        tobe_pattern="DTO 속성에서 전처리 완료된 값 사용",
        example_asis='QP[0].SetParam("@cheoli_dt", txt_date.SelectedDate.ToString().Replace(".", ""));',
        example_tobe="cheoli_dt = dto.CheoliDt  // DTO에서 전처리 완료",
        notes=None,
    ),
    dict(
        category="parameter", subcategory="boolean", priority=15,
        pattern_name="Boolean(Y/N) — 변경 없음",
        asis_pattern="Y/N 문자열",
        tobe_pattern="Y/N 문자열 유지",
        example_asis="@chamyeo_yn = 'Y'",
        example_tobe="@chamyeo_yn = 'Y'  -- 동일",
        notes="SP 내부 그리드 표시용은 appdb1.SF_차세대_공통_TOBOOLEAN(컬럼명)으로 0/1 변환",
    ),
    # ── case_format (7건) ──────────────────────────────────────
    dict(
        category="case_format", subcategory="inline", priority=20,
        pattern_name="단순 단일 조건 — 인라인 한 줄",
        asis_pattern="CASE WHEN ... THEN ... ELSE ... END (대소문자 혼용)",
        tobe_pattern="case when A then B else C end (소문자, 한 줄)",
        example_asis="CASE WHEN bogwan_amt > 0 THEN bogwan_amt ELSE 0 END",
        example_tobe="case when a.bogwan_amt > 0 then a.bogwan_amt else 0 end,",
        notes="when 조건 1개, 결과가 짧을 때 사용",
    ),
    dict(
        category="case_format", subcategory="multiline", priority=21,
        pattern_name="복수 조건 — 멀티라인 (4스페이스 들여쓰기)",
        asis_pattern="WHEN 복수여도 한 줄 또는 불규칙 들여쓰기",
        tobe_pattern="case 단독 라인, when/else 4스페이스, end 단독 라인+별칭",
        example_asis="CASE WHEN a.gb = 'Q38001' THEN '타지역' WHEN a.gb = 'Q38002' THEN '본교' ELSE '' END",
        example_tobe="case\n    when a.geojuji_gb = 'Q38001' then '타지역'\n    when a.geojuji_gb = 'Q38002' then '울주,동구,북구'\n    else ''\nend geojuji_nm,",
        notes="when 2개 이상이면 반드시 멀티라인",
    ),
    dict(
        category="case_format", subcategory="nested", priority=22,
        pattern_name="중첩 CASE — 외부 +4sp, 내부 추가 +4sp",
        asis_pattern="불규칙 들여쓰기",
        tobe_pattern="외부 when 4스페이스, 내부 case는 추가 4스페이스(총 8sp)",
        example_asis="CASE WHEN a.gb = 'C01110' THEN CASE WHEN a.hagnyeon = '5' THEN '4' ELSE a.hagnyeon END ELSE '9' END",
        example_tobe="case\n    when a.gwajeong_gb = 'C01110' then\n         case\n             when a.hagnyeon = '5' then '4'\n             else a.hagnyeon\n         end\n    else '9'\nend hagnyeon_gubun,",
        notes=None,
    ),
    dict(
        category="case_format", subcategory="aggregate", priority=23,
        pattern_name="집계 함수 내 CASE — 인라인 강제",
        asis_pattern="집계 내 CASE도 멀티라인으로 작성",
        tobe_pattern="MAX()/SUM() 안에서는 복수 조건이어도 인라인",
        example_asis="MAX(CASE WHEN seq = 1 THEN ... END)",
        example_tobe="convert(char(4), max(case when seq = 1 then rtrim(ltrim(str_value)) else '' end)),",
        notes=None,
    ),
    dict(
        category="case_format", subcategory="where", priority=24,
        pattern_name="WHERE 절 내 CASE — and 기준선 맞춤 멀티라인",
        asis_pattern="WHERE 내 CASE도 SELECT와 동일한 들여쓰기",
        tobe_pattern="and case → 내부 when/else +4sp → end = 값",
        example_asis="WHERE CASE WHEN a.gb = ... THEN ... END = @val",
        example_tobe="  and case\n          when a.jiweon_hagsa_gb in ('Q21005') then '서울'\n          else '본교'\n      end = @jiyeog_gubun",
        notes="and 뒤에 case 바로 배치, 내부는 case에서 4스페이스",
    ),
    dict(
        category="case_format", subcategory="if_block", priority=25,
        pattern_name="IF 블록 내 DML CASE — 인라인",
        asis_pattern="IF 블록 내 CASE도 멀티라인",
        tobe_pattern="if @rowstate = 'C' begin ... case when A then B else null end, ... end",
        example_asis="IF @rowstate = 'C' BEGIN INSERT ... (CASE WHEN ... END) END",
        example_tobe="if @rowstate = 'C'\nbegin\n    insert into ...\n    values (\n        case when @chamyeo_haggi1 = 'Y' then 'O' else null end,\n    );\nend",
        notes="IF 분기가 있는 일부 SP에서 사용 — 완전 분리된 _저장 SP가 원칙",
    ),
    dict(
        category="case_format", subcategory="keyword_case", priority=26,
        pattern_name="CASE 키워드 대소문자 — 모두 소문자",
        asis_pattern="CASE WHEN THEN ELSE END (대문자 혼용)",
        tobe_pattern="case when then else end (소문자 통일)",
        example_asis="CASE WHEN a.bogwan_amt > 0 THEN a.bogwan_amt ELSE 0 END",
        example_tobe="case when a.bogwan_amt > 0 then a.bogwan_amt else 0 end",
        notes="SQL 키워드 전체 소문자 — TOBE SP 표준",
    ),
]

SQL = """
INSERT INTO sp_migration_patterns
    (category, subcategory, pattern_name, asis_pattern, tobe_pattern,
     example_asis, example_tobe, priority, notes)
VALUES
    (:category, :subcategory, :pattern_name, :asis_pattern, :tobe_pattern,
     :example_asis, :example_tobe, :priority, :notes)
"""

SQL_DELETE = "DELETE FROM sp_migration_patterns"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        for r in RECORDS:
            print(f"[DRY] {r['category']:12} {r['subcategory']:12} {r['pattern_name'][:50]}")
        print(f"\n총 {len(RECORDS)}건 (dry-run, DB 미변경)")
        return

    try:
        con = sqlite3.connect(args.db)
        with con:
            con.execute(SQL_DELETE)
            con.executemany(SQL, RECORDS)
            count = con.execute("SELECT COUNT(*) FROM sp_migration_patterns").fetchone()[0]
        print(f"sp_migration_patterns: {count}건 저장 완료")
    except sqlite3.OperationalError as e:
        print(f"ERROR: 데이터베이스 접근 실패: {e}", file=sys.stderr)
        sys.exit(1)
    except sqlite3.DatabaseError as e:
        print(f"ERROR: 데이터베이스 오류: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
