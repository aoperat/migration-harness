#!/usr/bin/env python3
"""
db-import-guideline-conflicts.py — guideline_conflicts 테이블에 15건 upsert

소스: specs/migrate-asis-conflicts-2026-05-08.md (분석 완료 데이터 hardcode)
사용법:
    python tools/db-import-guideline-conflicts.py [--db PATH] [--dry-run]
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
    dict(
        conflict_id="C1", severity="CRITICAL",
        title="DTO suffix 자기 모순 — Detail* 금지 vs 분리 필요",
        area="frontend",
        file_a="phase2a/rules/core.md", location_a="L39",
        rule_a="DetailDto/DetailSearchDto/DetailMasterDto/DetailGrid01Dto — 금지 패턴(미사용 패턴)",
        file_b="phase2a/rules/core.md", location_b="L49",
        rule_b="상세 뷰가 별도 필드 구성이면 → DetailMasterDto, DetailGrid01Dto 분리",
        evidence="Detail*Dto 0건, SearchDto 13건+Grid*Dto 3건만 실존",
        recommended="core.md L49 삭제",
        resolution="immediate",
    ),
    dict(
        conflict_id="C2", severity="CRITICAL",
        title='etcId="search" 권장 vs 빌드 오류(KI-034)',
        area="frontend",
        file_a="phase2b/rules/actions.md", location_a="L400~428",
        rule_a="ButtonCtrl etcId=\"search\" — etcIconMap에 search:'bi-search' 등록 권장",
        file_b="phase2b/rules/controls.md", location_b="L454~471 (KI-034)",
        rule_b="절대 금지 — 허용값 아님 → 빌드 오류",
        evidence="타입정의·etcIconMap 모두 'search' 부재. 빌드 오류 사례 7건 확인(KI-034)",
        recommended="KI-034 정답. actions.md L400~430을 controls.md KI-034 패턴으로 교체",
        resolution="immediate",
    ),
    dict(
        conflict_id="C3", severity="CRITICAL",
        title="headerAlign 기본값 모순 — center 생략가능 vs center 필수",
        area="frontend",
        file_a="phase2b/rules/controls.md", location_a="L42~46",
        rule_a="headerAlign 미지정 시 'center' 기본값 → 생략 가능",
        file_b="phase2b/rules/controls.md", location_b="L48~70",
        rule_b="text 컬럼 headerAlign:'center' 필수 — 미지정 시 left 정렬",
        evidence="DefaultColumn.tsx: textAlign:undefined → CSS 무효 → 브라우저 기본 left",
        recommended="L42~46 삭제, L67~70(필수) 유지",
        resolution="immediate",
    ),
    dict(
        conflict_id="C4", severity="CRITICAL",
        title="APP_EobmuSosogCd TOBE 매핑 — 3종 필드 혼재",
        area="frontend",
        file_a="phase2b/rules/controls.md", location_a="L335",
        rule_a="APP_EobmuSosogCd → user?.eobmuSosog",
        file_b="refs/known-issues.md", location_b="KI-040",
        rule_b="APP_EobmuSosogCd → user.sosogCd",
        evidence="세 필드 모두 실존하며 용도 다름: sosogCd(5자리코드), eobmuSosog(합본텍스트), sosog2(12~16자추출). developer_guide L1134는 Sosog2 사용",
        recommended="용도별 매핑: APP_EobmuBuCd→sosogCd, APP_EobmuSosogCd→sosog2, 표시용→eobmuSosog",
        resolution="policy_needed",
    ),
    dict(
        conflict_id="C5", severity="MAJOR",
        title="SP 이미 존재 시 동작 — 덮어쓰기 vs 생성 중단",
        area="sp",
        file_a="create-sp.md", location_a="L145~146",
        rule_a="이미 존재 → create or alter procedure로 덮어쓰기 (정상)",
        file_b="phase2c/instructions.md", location_b="L57~58",
        rule_b="이미 존재하면 → 생성 중단. 사람이 직접 작성한 proc이므로 덮어쓰지 않는다",
        evidence="create-sp.md는 독립 호출용, phase2c는 파이프라인 내 맥락 — 두 문서 모두 맥락 명시 필요",
        recommended="운영 정책 결정 후 두 문서에 각각 맥락 명시",
        resolution="policy_needed",
    ),
    dict(
        conflict_id="C6", severity="MAJOR",
        title="taa005m 스키마 표기 — 이중(appdb1.appdb1.) vs 단일(appdb1.)",
        area="sp",
        file_a="refs/sp-creation-rules.md", location_a="L57~58",
        rule_a="FROM appdb1.appdb1.taa005m (스키마 이중 표기)",
        file_b="create-sp.md", location_b="L58~59",
        rule_b="from appdb1.taa005m (스키마 단일 표기)",
        evidence="C# GetProc 호출 1,477건 모두 이중표기('appdb1','appdb1.SP명'). SP 본문 내 from절은 별도 검증 필요",
        recommended="DB sys.objects 실측 후 결정",
        resolution="db_needed",
    ),
    dict(
        conflict_id="C7", severity="MAJOR",
        title="forms.md 학년도 예시에 calendarOptions 누락",
        area="frontend",
        file_a="phase2b/rules/forms.md", location_a="L77~117",
        rule_a="displayFormat=\"yyyy\" 사용 예시에 calendarOptions 없음",
        file_b="phase2b/quick-ref.md + controls.md", location_b="L47~59 + KI-042",
        rule_b="displayFormat=\"yyyy\" 사용 시 calendarOptions(zoomLevel:decade) 필수",
        evidence="displayFormat=\"yyyy\" 사용 508개 파일 중 95%+ calendarOptions 동반",
        recommended="forms.md 예시에 calendarOptions 추가",
        resolution="immediate",
    ),
    dict(
        conflict_id="C8", severity="MAJOR",
        title="forms.md 학년도 입력에 TextCtrl 사용 — DxDateCtrl이 정답",
        area="frontend",
        file_a="phase2b/rules/forms.md", location_a="L393~411",
        rule_a="학년도 입력 예시에 TextCtrl 사용",
        file_b="phase2a/instructions.md + phase2b/rules/core.md", location_b="L119 + L14~28",
        rule_b="학년도는 반드시 DxDateCtrl",
        evidence="DxDateCtrl 90.4%(161건), TextCtrl은 readOnly/disabled 9.5%(17건)만",
        recommended="forms.md 예시를 DxDateCtrl로 교체",
        resolution="immediate",
    ),
    dict(
        conflict_id="C9", severity="MAJOR",
        title='SEARCH 버튼 type="submit" 필수 여부 — 실코드 90.5%는 미사용',
        area="frontend",
        file_a="phase2b/quick-ref.md + actions.md", location_a="L123 + L77~79",
        rule_a='ButtonCtrl groupId="SEARCH" type="submit" 필수',
        file_b="phase2b/rules/forms.md", location_b="L406~409",
        rule_b='ButtonCtrl onClick={handleSearch} — groupId/type="submit" 없음',
        evidence='groupId="SEARCH" 단독 521건(90.5%), +type="submit" 55건(9.5%)만',
        recommended='"필수" 표현 재검토 — 실코드 다수파는 type 없음',
        resolution="policy_needed",
    ),
    dict(
        conflict_id="C10", severity="MAJOR",
        title="학점 컬럼명 Hakjeom vs Hagjeom",
        area="spec",
        file_a="refs/column-naming-map.md", location_a="L54",
        rule_a="학점 → Hakjeom/hakjeom",
        file_b="refs/known-issues.md", location_b="KI-027",
        rule_b="한글 '학점' 로마자는 Hagjeom 표준. Hak- 축약 금지",
        evidence="Hagjeom 273건 vs Hakjeom 4건 (비율 68:1)",
        recommended="KI-027 옳음. column-naming-map L54 + 잔존 4건 Hagjeom으로 수정",
        resolution="immediate",
    ),
    dict(
        conflict_id="C11", severity="MAJOR",
        title="SF 함수 접두사 대소문자 — SF_(대문자) vs sf_차세대_(소문자)",
        area="sp",
        file_a="refs/sp-creation-rules.md", location_a="L155",
        rule_a="SF_ 접두사 대문자 유지 — sf_ 소문자 변환 금지",
        file_b="refs/known-issues.md", location_b="KI-010",
        rule_b="TOBE SF는 sf_차세대_ 소문자가 표준(DB 내 80%). DB에서 실제 이름 확인 후 그대로 복사",
        evidence="코드 grep: SF_ 대문자 12건, sf_ 소문자 0건. 단 SP 본문에서 SF 호출 없어 편향 가능성 있음",
        recommended="DB sys.objects 실측 전 단정 보류. KI-010 방향(DB 실측 우선)이 안전",
        resolution="db_needed",
    ),
    dict(
        conflict_id="C12", severity="MINOR",
        title="SP 본문 구조 — as/begin/set vs as/set",
        area="sp",
        file_a="refs/sp-creation-rules.md", location_a="L295~297",
        rule_a="as / begin / set nocount on; (begin 포함 3단 구조)",
        file_b="phase2c/instructions.md + create-sp.md", location_b="L98~100 + L166~167",
        rule_b="as / set nocount on; (begin 없이 2단 구조)",
        evidence="TOBE .sql 파일 표본 미수집. sp-content-rules.md L365~371은 begin 포함 예시 사용",
        recommended="빌더/배포 도구가 어느 쪽을 기대하는지 확인 후 통일",
        resolution="policy_needed",
    ),
    dict(
        conflict_id="C13", severity="MINOR",
        title="SP 헤더 구분선 길이 명세(81/84) vs 실제 예시(83/86)",
        area="sp",
        file_a="refs/sp-creation-rules.md", location_a="L322",
        rule_a="여는 구분선 81자, 닫는 구분선 84자",
        file_b="같은 파일 L279~289 + create-sp.md", location_b="L157~167",
        rule_b="실제 예시: 여는 83자, 닫는 86자",
        evidence="실측: 여는 구분선 83자, 닫는 구분선 86자 — 명세와 2자 차이",
        recommended="sp-creation-rules.md L322 명세를 83/86으로 갱신",
        resolution="immediate",
    ),
    dict(
        conflict_id="C14", severity="MINOR",
        title="viewAlert 한글 하드코딩 — 전면 금지 vs map 없으면 허용",
        area="spec",
        file_a="phase3/checklist.md", location_a="L149",
        rule_a="모든 viewAlert() 첫 번째 인자가 getMsg(코드) 사용 — 하드코딩 한국어 문자열 없음",
        file_b="phase3/quick-ref.md", location_b="L88",
        rule_b="map에 없는 텍스트는 한글 하드코딩 허용",
        evidence="viewAlert(getMsg(...)) 약 385건, viewAlert('한글') 약 341건 — 실코드 약 50:50 혼재",
        recommended="checklist L149 단정형 표현을 'getMsg 우선, map에 없는 경우 한글 허용'으로 완화",
        resolution="policy_needed",
    ),
    dict(
        conflict_id="C15", severity="MINOR",
        title="검증 완료 일시 기록 주체 — 오케스트레이터 vs 이 에이전트",
        area="spec",
        file_a="phase3/quick-ref.md", location_a="L97",
        rule_a="완료 일시는 오케스트레이터 Step4가 기록 — 이 에이전트가 기록하지 않음",
        file_b="phase3/checklist.md", location_b="L363~365",
        rule_b="로그 끝에 검증 완료 일시: YYYY-MM-DD HH:mm 기재",
        evidence="코드 무관, 표현 충돌만. 두 종류의 완료 일시(마이그레이션 완료 vs 갭스캔 검증 완료)가 혼재",
        recommended="quick-ref 표현을 '마이그레이션 최종 완료 일시=오케스트레이터, 갭 스캔 검증 완료 일시=이 에이전트'로 분리",
        resolution="immediate",
    ),
]

SQL = """
INSERT INTO guideline_conflicts
    (conflict_id, severity, title, area,
     file_a, location_a, rule_a,
     file_b, location_b, rule_b,
     evidence, recommended, resolution, status)
VALUES
    (:conflict_id, :severity, :title, :area,
     :file_a, :location_a, :rule_a,
     :file_b, :location_b, :rule_b,
     :evidence, :recommended, :resolution, 'open')
ON CONFLICT(conflict_id) DO UPDATE SET
    severity    = excluded.severity,
    title       = excluded.title,
    area        = excluded.area,
    file_a      = excluded.file_a,
    location_a  = excluded.location_a,
    rule_a      = excluded.rule_a,
    file_b      = excluded.file_b,
    location_b  = excluded.location_b,
    rule_b      = excluded.rule_b,
    evidence    = excluded.evidence,
    recommended = excluded.recommended,
    resolution  = excluded.resolution,
    updated_at  = datetime('now')
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        for r in RECORDS:
            print(f"[DRY] {r['conflict_id']} {r['severity']:8} {r['title'][:60]}")
        print(f"\n총 {len(RECORDS)}건 (dry-run, DB 미변경)")
        return

    try:
        con = sqlite3.connect(args.db)
        con.row_factory = sqlite3.Row
        with con:
            con.executemany(SQL, RECORDS)
        count = con.execute("SELECT COUNT(*) FROM guideline_conflicts").fetchone()[0]
        con.close()
        print(f"guideline_conflicts: {count}건 저장 완료")
    except sqlite3.OperationalError as e:
        print(f"ERROR: 데이터베이스 접근 실패: {e}", file=sys.stderr)
        sys.exit(1)
    except sqlite3.DatabaseError as e:
        print(f"ERROR: 데이터베이스 오류: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
