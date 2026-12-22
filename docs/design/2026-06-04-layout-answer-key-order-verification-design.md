# 레이아웃 정답지(Layout Answer-Key) 기반 컴포넌트 순서 검증 — 설계

- 일자: 2026-06-04
- 대상 파이프라인: `migrate-asis` (ASIS→TOBE 마이그레이션) + `migrate-asis-verifier`
- 상태: 설계 승인됨 (구현 계획 작성 전)

## 1. 배경 · 문제

SIC003(장기현장실습수강신청) 마이그레이션에서 **검색창 컴포넌트 순서가 ASIS와 다르게 생성**됐다.
- ASIS 마크업 순서: 학년도 → 학기 → 주차구분 → 이관여부 → 검색 → **모집소속(맨 끝)**
- 생성된 TOBE: 학년도-학기 → **모집소속(2번째)** → 주차구분 → 이관여부 → 검색

원인: `patterns.md`에 "## SPEC 기록 — ASIS UI 테이블 행·열·셀 병합 (Phase 1 필수)" 규칙이 **이미 있으나**,
(a) Phase 1 에이전트에게 주는 지시문일 뿐 **전용 검증 에이전트가 없어** 강제되지 않고,
(b) 검색 컨트롤의 배치 순서가 SPEC에 시각적으로 명확히 기록되지 않아 Phase 2b 생성기가 임의 재배치했다.

기존 검증(`migrate-asis-verifier`)은 ASIS 의미 동치(Step 2)·컴포넌트 표준(Step 2.5)·SP(Step 2.6)는 보지만 **레이아웃 순서**는 별도로 검증하지 않는다.

## 2. 목표 · 비목표

**목표**
- ASIS→TOBE 레이아웃을 **시각적으로 판단 가능한 HTML/마크다운 표(정답지)**로 SPEC에 기록.
- 생성된 TOBE가 그 정답지대로 작성됐는지 **자동·수동 양쪽에서 검증**.
- ASIS→TOBE의 **정당한 변형**(병합·구조 치환 등)을 오탐 없이 허용.

**비목표**
- 픽셀 단위 시각 비교/스크린샷 회귀. (구조·순서만 본다)
- 기존 component-standard-checker(컨트롤 종류·크기 표준) 역할 대체. (순서만 전담)
- ASIS SP·의미 동치 검증. (Step 2/2.6 유지)

## 3. 핵심 결정 (브레인스토밍 확정)

| 항목 | 결정 |
|---|---|
| 정답지 범위 | **화면 전체** — 검색조건 + 입력/상세폼 + 그리드 컬럼 + 버튼 |
| 정답지 형태 | **ASIS↔TOBE 매핑 표** (각 행 = ASIS 컨트롤 → TOBE 칸·컴포넌트 + 변형 태그) |
| 에이전트 구성 | **신규 2개**(producer, conformance-checker) + 기존 **spec-verifier 확장**(샘플↔ASIS 충실성) |
| 검증 배치 | **메인 Phase 3 자동 게이트 + migrate-asis-verifier** 양쪽. producer는 Phase 1. |
| 샘플 위치 | SPEC.md 내장 `## 레이아웃 정답지` (단일 원천) |
| 적용 범위 | 모든 페이지 (표 1개라 저렴) |
| 엄격도 | TOBE 칸 순서 정확 일치. 누락/추가/재배치 = FAIL. 병합·생략은 정답지에 인코딩. |

## 4. 산출물 — `## 레이아웃 정답지 (Layout Answer-Key)`

SPEC.md에 들어가는 영역별 ASIS→TOBE 매핑 표. Phase 2b 생성·conformance 검증의 단일 기준.

### 4.1 표 스키마

| 컬럼 | 의미 |
|---|---|
| 영역 | `검색` / `입력폼` / `그리드` / `버튼` |
| 순 | 영역 내 좌→우·위→아래 순번 (검색=1,2,…; 그리드=c1,c2,…; 버튼=b1,…) |
| ASIS 라벨/컨트롤ID | 표시 텍스트 + ASP 컨트롤 ID |
| rowspan/colspan | 병합 값(없으면 1) |
| → | (구분자) |
| TOBE 칸·컴포넌트 | TOBE에서의 칸 번호(또는 컬럼 위치) + 컴포넌트명 |
| 변형 | `1:1` / `병합` / `분할` / `생략(hidden)` / `신규` |

### 4.2 예시 (SIC003)

```
| 영역 | 순 | ASIS 라벨/컨트롤ID | rs/cs | → | TOBE 칸·컴포넌트 | 변형 |
|------|----|--------------------|-------|---|------------------|------|
| 검색 | 1  | 학년도 ddl학년도    | 1     | → | 1칸 DxDateCtrl    | 병합 |
| 검색 | 2  | 학기 ddl학기        | 1     | → | (1칸 합침) TextCtrl| 병합 |
| 검색 | 3  | 주차구분 ddl주차구분| 1     | → | 2칸 DDLCommCdCtrl | 1:1  |
| 검색 | 4  | 이관여부 ddl이관여부| 1     | → | 3칸 SelectCtrl    | 1:1  |
| 검색 | 5  | 검색 ddl검색+txt검색값| 1   | → | 4칸 SelectCtrl+TextCtrl | 1:1 |
| 검색 | 6  | 모집소속 AAA16U1    | 1     | → | 5칸 CommPopCtrl   | 1:1(끝) |
| 그리드| c1 | 순번(index0)       | rowspan| → | sno              | 1:1  |
| ...  |    |                    |       |   |                  |      |
| 버튼 | b1 | 수강신청이관 btn신청| -     | → | renderBeforeButtons SAVE | 1:1 |
| 버튼 | b2 | 수강취소 btn취소    | -     | → | renderBeforeButtons DELETE | 1:1 |
```

- 근거 HTML 발췌(기존 patterns.md 규칙)는 표 아래에 `<!-- ASIS 파일:행범위 -->` 주석과 함께 첨부 유지.
- 이 표가 patterns.md "SPEC 기록 — ASIS UI 테이블" 규칙을 **정형화·강제화**한다.

## 5. Agent 1 — `layout-sample-producer` (Phase 1, 신규)

- 파일: `.claude/agents/layout-sample-producer.md`
- 권한: Read, Grep, Glob, Bash (읽기 + SPEC Write). 코드 생성 금지.
- 시점: Phase 1 분석 직후, SPEC 게이트(Phase 1.5) 전. ASIS `.aspx`(.cs) + 분석 결과를 읽어 §4 표를 SPEC에 작성.
- 변형 규칙 적용(알려진 규칙 셋, refs에서 로드):
  - 학년도+학기 → 1칸 `학년도-학기` (병합)
  - 입력폼: rowspan 유무로 `<table>` vs `div.form-table` (규칙4)
  - GridView `<asp:BoundField>` → DevExtreme 컬럼 1:1(순서·hidden 보존)
  - 버튼: ASIS 버튼 → `renderBeforeButtons`/`renderAfterButtons` 관행
  - 각 행에 변형 태그 부여, 불명확하면 `❓확인필요` 표기
- 완료 조건: 4개 영역(존재하는 것만) 각각 1행 이상, 모든 ASIS 컨트롤이 표에 등장(생략은 `생략` 태그로 명시).

## 6. spec-verifier 확장 (Phase 1.5 — 샘플↔ASIS 충실성)

- 파일: `.claude/agents/spec-verifier.md` (기존, 축 추가)
- 추가 축 C: "레이아웃 정답지 표가 ASIS 마크업의 **좌→우/위→아래 순서·행수·rowspan**을 누락/재배치 없이 반영했는가."
- ASIS `.aspx`와 정답지 표를 1:1 교차 → 누락 컨트롤·순서 뒤바뀜·rowspan 불일치를 **생성 전**에 결함으로 보고.
- 판정은 기존 spec-verifier 흐름(PASS/FAIL + Critical 등급)에 합류. Critical이면 Phase 1.5 게이트가 자동수정 루프(기존)에 태움.

## 7. Agent 2 — `layout-conformance-checker` (Phase 3 게이트 + verifier, 신규)

- 파일: `.claude/agents/layout-conformance-checker.md`
- 권한: Read, Grep, Glob, Bash. 읽기 전용(수정 금지 — 생성≠검증).
- 입력: SPEC의 `## 레이아웃 정답지`(TOBE 칸) + 생성된 `.tsx`.
- 검증: TSX가 정답지 **TOBE 칸 순서·그룹핑**대로 렌더하는지 — 검색 컨트롤 순서, 폼 필드 순서, 그리드 컬럼 순서(visible+hidden), 버튼 위치/순서.
- **정당한 변형 자동 허용**: ASIS 원본이 아니라 **TOBE 칸**과 비교 → 병합·분할이 이미 인코딩돼 오탐 없음.
- 출력: 위반표(`정답지 순 | 기대 TOBE | 실제 TSX | 판정`) + PASS/FAIL + 심각도(phase3 어휘).

## 8. 파이프라인 연계 (수정 대상 파일)

| 시점 | 변경 | 파일 |
|---|---|---|
| Phase 1 | producer 단계 추가(analyze 후) | `.claude/commands/migrate-asis.md` |
| Phase 1.5 | spec-verifier 레이아웃 축 | `migrate-asis.md` Phase 1.5 + `.claude/agents/spec-verifier.md` |
| Phase 3 / Step 3.4 직후 | conformance-checker 자동 게이트(FAIL→수정 또는 `⚠️`) | `migrate-asis.md` Step 3.4 영역 |
| verifier | Step(2.5-bis) — component-standard-checker와 병렬 디스패치 | `.claude/commands/migrate-asis-verifier.md` |
| 신규 에이전트 정의 | producer, conformance-checker | `.claude/agents/*.md` |
| 변형 규칙 셋(선택) | 알려진 ASIS→TOBE 변형 규칙 참조 | `migrate-asis/refs/`(기존 patterns.md/규칙 재사용) |

> 주의: 새 `subagent_type`은 다음 세션부터 인식됨 → verifier/Phase 지시문에 "인식 안 되면 general-purpose로 대체 + 에이전트 본문을 프롬프트 앞에 붙임" 폴백을 기존 패턴대로 명시.

## 9. 엣지 케이스 · 변형 규칙

- **병합**: 학년도+학기처럼 2 ASIS → 1 TOBE 칸. 정답지에서 두 행이 같은 TOBE 칸 가리킴.
- **생략(hidden)**: ASIS 컬럼이 TOBE 그리드 hidden 컬럼으로. `생략` 태그 + visible=false 기대.
- **신규**: TOBE에만 있는 표시(예: 총건수). `신규` 태그.
- **분할**: 드묾. 1 ASIS → 2 TOBE.
- **버튼 관행**: ASIS 위치와 TOBE `renderBeforeButtons` 관행이 다를 수 있음 → 변형 태그로 흡수, conformance는 TOBE 칸 기준.

## 10. 리스크 · 오픈 이슈

- producer가 변형 태그를 잘못 달면 conformance가 잘못된 기준으로 PASS/FAIL → spec-verifier 축 C가 1차 방어, 끝단 적대적 verifier가 2차.
- 그리드 컬럼이 많은 화면은 표가 길어짐 → 그리드 영역은 "컬럼 순서 목록"으로 축약 허용(헤더텍스트 순서만).
- 적용 범위 전체이므로 Phase 1 토큰 소폭 증가 — 표 1개 수준이라 수용.

## 11. 검증(이 설계가 풀어야 할 것)

- SIC003을 이 파이프라인으로 재생성하면: producer가 모집소속=맨끝으로 정답지 작성 → Phase 2b가 그대로 → conformance PASS. 만약 2b가 재배치하면 Phase 3 게이트에서 FAIL로 즉시 검출.
