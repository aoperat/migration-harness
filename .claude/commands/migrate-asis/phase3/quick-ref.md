# Phase 3 Quick-Ref — 갭 스캔 핵심

> 전체 체크리스트는 `checklist.md` 참조. 이 파일은 **Critical → High → Low** 순서로 검증한다.
>
> **반복 오류 패턴(KI-XXX) 조회**: `known-issues.md` view 또는 SQL 키워드 검색
> → `sqlite3 "{DB_PATH}" "SELECT ki_no, title, fix_summary FROM known_issues WHERE keywords LIKE ? AND status='active'"`
> 자세한 패턴: `refs/db-access.md`

## -1단계 — 백엔드 생성 생략 페이지 확인 (먼저 확인)

SPEC 맨 앞부분에 `## 백엔드 생성 여부: 생략 (출력전용)` 이 있으면 이번 실행은 **파일 2개(TS interface + TSX)만** 생성된 것이 정상이다. 아래 체크리스트 중 Repository/Controller/Service/DTO·SP 관련 항목(`using Acme.App.Dac`, SP 생성 검증 5·5-1단계 등)은 **적용 대상 아님 — 건너뛴다.** 백엔드 파일이 없다고 갭으로 보고하지 않는다. `BuildReportPayload 경량 패턴`이면 통상 6개 파일 + Repository가 SP 미호출(파라미터 조립만)인지만 확인하고 나머지는 그대로 진행.

## 0단계 — 프로그램 자동 스캔 (AI 검증 전 필수)

```bash
# config.md의 TOBE_ROOT 기준으로 파일을 찾아 자동 검증
bash .claude/commands/migrate-asis/phase3/scan.sh <TOBE_ID>

# 예시
bash .claude/commands/migrate-asis/phase3/scan.sh VJC003
```

FAIL 항목이 남아 있으면 AI 검증 진행 불가. FAIL 0건 확인 후 아래 체크리스트 진행.

> **수령팀 표준을 형제 화면 관행으로 되돌리지 않는다 (GC-085)** — 메뉴 화면 조회조건 칸은 `col-md-6 col-xxl-3` 고정(GC-082)이다. 년+월 같은 복합 컨트롤이 좁아 보이거나 형제 화면이 `col-xxl-4` 여도 바꾸지 않는다. THD022 갭 스캔이 이 칸을 `col-xxl-4` 로 되돌린 사례가 있다.

**자동 검증 항목 (총 ~27건)**

| 구분 | 항목 |
|------|------|
| 🔴 Critical | Repository `using Acme.App.Dac` 존재 (KI-004, ast-grep rule-03) |
| 🔴 Critical | DTO 전 프로퍼티 nullable(`?`) + JsonIgnore |
| 🔴 Critical | GridCtrl `dataSource` / `selection={{` 금지 |
| 🔴 Critical | `renderBeforeButtons` 배열 전달 (함수·Fragment 금지, ast-grep rule-01) |
| 🔴 Critical | `useNativeFormValidation` 인자 없는 단독 호출 금지 |
| 🔴 Critical | TS 인터페이스 금지 suffix 없음 |
| 🔴 Critical | DevExtreme DataGrid 직접 사용 금지 |
| 🔴 Critical | `dto.Id` / `dto.Ip` / `dto.Userid` 금지 |
| 🟡 High | `sessionStorage.getItem` 직접 참조 금지 |
| 🟡 High | `formData && (...)` 폼 전체 조건부 렌더링 금지 |
| 🟡 High | 개별 `useState<string>` 과다 사용 경고 |
| 🔴 Critical | 팝업 TSX props에 `{ query }` 패턴 → `{ searchParams }` 로 교체 (KI-009) |
| 🟡 High | 일반 페이지 `PageHeader` import 존재 / 팝업 미포함 |
| 🟡 High | 학년도: `TextCtrl`로 `yy` 처리 금지 — **학사 맥락 한정**(파일에 `haggi` 또는 `학년도` 라벨 존재 시에만 검사, GC-027). 비학사 순수 연도(생산연도·회계연도·예산연도 등, `haggi` 없음)는 `TextCtrl` 유지가 정답 — `phase1/analyze.md` 경우 3 |
| 🟡 High | 학년도-학기: `getYyHaggi` 초기값 존재 |
| 🔴 Critical | DxDateCtrl `displayFormat="yyyy"`이면 `calendarOptions={{ zoomLevel: 'decade', minZoomLevel: 'decade', maxZoomLevel: 'decade' }}` **필수** (KI-042). `yyyyMM`이면 `'year'`. 누락 시 캘린더 풀모드 + onChange 미트리거로 검색조건 갱신 안 됨 |
| 🔴 Critical | DTO에 SF 함수 결과 칼럼(`seq`/`print_seq`/`tag_seq` 등 SF_*_PrintSeq조회 등 varchar 반환)을 `int?`로 매핑 금지 → `string?` 사용 (KI-041, OverflowException) |
| 🔴 Critical | 사용자 정보: `user.eobmuSosog`(합본 텍스트)를 코드 비교(`=== '11017'`)·API body 코드 필드에 사용 금지 → ASIS 쿠키에 맞춰 `APP_EobmuSosogCd`→`user.sosog2` / `APP_EobmuBuCd`→`user.hagbu2` / `APP_EobmuCheoCd`→`user.daehag2` (KI-040·KI-069·GC-033, scan `USERINFO-COMBINED-CMP`) |
| 🟡 High | SPEC `### 권한·사용자조건 분기표`의 **모든 행**이 TSX(프론트 판단)·Controller/Repository(백엔드 판단)에 구현됐는가 — 조건 필드 세그먼트(`hagbu2`↔`sosog2`)·코드 목록·`else` 분기·Visible/Enabled 구분까지 ASIS와 일치 (GC-033) |
| 🔴 Critical | SP 본문에 `SELECT ... INTO #tmp` 또는 `INTO @tmp` 패턴 금지 → **단일 SELECT(인라인 서브쿼리/CTE)로 통합** (KI-043, Dapper 결과셋 무음 0건) |
| 🔴 Critical | TSX의 자식 모달 호출에 `viewAlert('xxx 별도 마이그레이션 후 연결됩니다')` stub 패턴 금지 → `openModalWithComponent` 실제 호출로 교체 (KI-044, Zero-Gap 위반) |
| 🔴 Critical | `DynamicModal()` 사용 시 `<ModalContainer />` JSX 형태로 렌더 — `{ModalContainer}` 변수 형태 금지 (KI-045, "Functions are not valid as a React child" crash) |
| 🔴 Critical | DDL 검색 default `'%'`, 합성코드 ALL-ZERO `'000000'` → **Repository 또는 TSX에서 빈 문자열로 정규화** 후 SP 호출 (KI-017 보강, char(N) padding으로 인한 무음 0건 매치) |
| 🟢 Low | `@ts-ignore` / `eslint-disable` 없음 |
| 🟢 Low | DTO·인터페이스·`dataField` 한글 없음 |
| 🟢 Low | `viewAlert`/`confirm`/`alert`/`window.confirm` 하드코딩 한국어 없음 (ast-grep rule-05/06) |
| 🟢 Low | Repository `rowstate` 소문자 할당 금지 (대문자 C/U/D/I 등 ASIS 원본값 유지, `M`은 SaveType 한정값 — rowstate에 사용 금지, ast-grep rule-07) |
| 🟢 Low | `TODO` / `미구현` / `placeholder` 없음 |
| 🟢 Low | GridCtrl `alignment`/`headerAlignment` 금지 |
| 🟢 Low | `CheckboxCtrl`/`RadioboxCtrl` 금지 props 없음 (ast-grep rule-02) |
| 🟢 Low | SQL 키워드 대소문자 (대문자 없음) |
| 🟢 Low | `ButtonCtrl text` 하드코딩 한국어 없음 |

## 🔴 Critical — 즉시 수정 (빌드 오류·런타임 crash)

| 항목 | 확인 포인트 |
|------|------------|
| **빌드 오류** | Step 4.3 빌드 검증에서 `Build FAILED` 발생 시 이 에이전트가 C# 오류를 즉시 수정 (네임스페이스·using·타입 불일치) |
| Repository `using` | `*Repository.cs`에 **`using Acme.App.Dac;` 존재** (`IDapperRepository` — 누락 시 CS0246) |
| DB 메타·SP명 | SPEC에 `## DB 메타 — SP 명명 고정`이 있고 채워져 있음. Repository `GetProc` 문자열·DB의 TOBE SP 객체 이름이 `### SP 목록`과 **동일** (메타만 보고 재조합한 이름 없음) |
| SP 파라미터 | SPEC SetParam 키 == Repository param 키 (누락 = 런타임 오류) |
| DTO suffix | `SearchDto`/`Grid01Dto`/`ExcelGrid01Dto` 외 suffix 없음 |
| nullable | 모든 DTO 프로퍼티에 `?` + `[JsonIgnore(...WhenWritingNull)]` |
| DDL props (p) | `selectType="p"` → P1/P2/P3 값 SPEC과 일치 |
| DDL props (c) | `selectType="c"` → aSystemCd/aTableNm/aTableColumn 값 SPEC과 일치 |
| GridCtrl props | `data` prop 사용 (`dataSource` 금지), `selectionType` 사용 (`selection` 금지) |
| renderBeforeButtons | `React.ReactNode[]` 배열 전달 (함수·Fragment 금지 → `buttons.map is not a function` crash) |
| useNativeFormValidation | `{ onValid: 콜백 }` 인자 필수 (인자 없으면 → runtime crash) |

## 🟡 High — 기능 누락·오동작

| 항목 | 확인 포인트 |
|------|------------|
| 그리드 이벤트 | SPEC 그리드 이벤트 섹션의 **모든 항목** 구현 여부 |
| 팝업 onClose | 모든 반환 필드 state에 반영 (일부 생략 금지) |
| 학년도-학기 | DxDateCtrl(yyyy) + DDLCommCdCtrl(E82, 값 app_cd1), 단일 라벨, getYyHaggi 초기값 |
| 폼 초기 가시성 | SPEC "항상 표시" 섹션 → 조건부 렌더링 사용 금지 |
| Search X 페이지 | search-box 없음 + useEffect 자동 조회 존재 |
| PageHeader | 일반 페이지에 import + 렌더링 존재 |
| 상태 관리 | DTO 매핑 필드 → 단일 useState 객체 관리 (개별 useState 남발 금지) |
| 마이그레이션 로그 | 파일 구조/컬럼명/SP 변경 테이블 모두 채워짐 |
| C# try/catch (GC-030) | scan `C# CATCH-*` FAIL 0 — 빈 catch·return만·마지막 `catch (Exception ex)` 누락 없음, 특정 예외 선행 |

## 🟢 Low — 스타일·린트

| 항목 | 확인 포인트 |
|------|------------|
| lint 억제 | `eslint-disable`, `@ts-ignore`, `@ts-nocheck` 없음 |
| 한글 필드명 | DTO 속성/Interface 필드/GridCtrl dataField 한글 없음 |
| getMsg | `getMsg(N)` — N이 `refs/getmsg-map.json`에 존재하는 msg_id인지 확인. map에 없는 텍스트는 한글 하드코딩 허용 |
| placeholder | "TODO", "미구현", "추후", stub alert 없음 |

## 수정 후 마이그레이션 로그 업데이트 필수
```markdown
## 갭 스캔 결과
- 대상 서브페이지: {SUBPAGE}
- 갭 항목 수: 0
```
> ⚠️ 마이그레이션 최종 완료 일시는 오케스트레이터 Step 4가 기록 — 이 에이전트는 기록하지 않음. 단, 갭 스캔 검증 완료 일시는 이 에이전트가 직접 기재
