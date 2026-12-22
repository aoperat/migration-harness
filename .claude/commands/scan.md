# Phase 3 자동 스캔

TOBE 페이지 `$ARGUMENTS`의 Phase 3 자동 검증 스캔을 실행한다.

> 본 커맨드는 **읽기 전용**이다. FAIL 항목을 수정하려면 `/scan-fix`를 사용한다.

---

## 인자

- `$ARGUMENTS` 형식: `<TOBE_ID> [옵션]`
- 예시:
  - `/scan SIB004` — 전체 스캔
  - `/scan SIB004 --since` — 마지막 스캔 이후 변경 파일만
  - `/scan SIB004 --fail` — FAIL 항목만 출력

---

## 실행

`bash .claude/commands/migrate-asis/phase3/scan.sh $ARGUMENTS`

작업 디렉토리는 항상 저장소 루트(`C:\AIWorkSpaces\Acme\AIPrompt\ACME.AI2026.sqlite-migration`).

---

## 검사 범위

- 🔴 **Critical**: 빌드 오류·런타임 crash 유발 (DTO nullable, GridCtrl 금지 props, BaseDto 미정의 필드, 페이징 SP total_count·ORDER BY 등)
- 🟡 **High**: 기능 누락·오동작 (sessionStorage 직접 참조, 학년도-학기 라벨, DDLCommCdCtrl selectType, 페이징 표준 위반 등)
- 🟢 **Low**: 스타일·코드 품질 (한글 변수명, 하드코딩 메시지, lint 억제 주석 등)
- 🔵 **SP 원문 검증** (MSSQL): `sp-checker.py` — SP 본문 패턴 검사 (SP 헤더, INSERT 스키마, CASE 포매팅 등)

자세한 규칙은 [`.claude/commands/migrate-asis/refs/sp-content-rules.md`](migrate-asis/refs/sp-content-rules.md), [`refs/known-issues.md`](migrate-asis/refs/known-issues.md) 참조.

---

## 출력

1. 검사 항목별 PASS/FAIL/SKIP 표시 (FAIL 시 관련 KI 자동 출력)
2. 결과 요약 (`PASS: NN  FAIL: NN  SKIP: NN`)
3. DB `tracker` 테이블 자동 갱신 (`scan_pass`, `scan_fail`, `scan_total`, `phase3` 컬럼)

종료 코드:
- FAIL = 0 → exit 0 (검증 통과)
- FAIL > 0 → exit 1 (수정 필요)

---

## 후속 작업

- FAIL 항목 자동 수정 시도: `/scan-fix $ARGUMENTS`
- 수동 수정 후 재검증: `/scan $ARGUMENTS`
- 증분 재검증: `/scan $ARGUMENTS --since`
