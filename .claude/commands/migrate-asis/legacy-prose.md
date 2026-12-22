# migrate-asis 산문 폴백 (legacy-prose)

> ⚠️ **폴백 전용 문서.** 본류는 Workflow 코어가 전담한다:
> - `[LEGACY-A]` Phase 1~3 산문 — `EXEC_HARNESS = false` 일 때만 사용 (정본: `.claude/workflows/migrate-asis-core.js`)
> - `[LEGACY-B]` Step 3.4~3.5 산문 — `EXEC_VERIFY_FIX = false` 일 때만 사용 (정본: `.claude/workflows/verify-fix-core.js`)
>
> 코어 프롬프트와 이 문서가 다르면 **코어 JS가 정본**이다. 프롬프트 개선은 코어에 먼저 반영하고,
> 이 문서로의 back-port는 선택(폴백 유지보수 시점에 일괄)이다.
> 이 문서의 `{...}` 변수는 migrate-asis.md Step 0에서 확정된 값을 그대로 사용한다.

---

# [LEGACY-A] Phase 1 실행 ~ Phase 3 실행 (EXEC_HARNESS = false 전용)

## Phase 1 실행 — 분석 에이전트

**Task tool로 general-purpose 에이전트를 foreground로 실행한다.**

Task 프롬프트:
```
ASIS 분석 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref **단독 우선** — 토큰 절약 원칙):
   {COMMANDS_ROOT}\phase1\quick-ref.md        ← 핵심 규칙 요약 (반드시 먼저 읽기)
   {COMMANDS_ROOT}\refs\column-naming-map.md  ← 한글→영문 컬럼명 고정 매핑 (필수)

   **analyze.md 전체 로드 금지.** quick-ref로 불확실한 항목이 있을 때만
   `Grep/Read`로 {COMMANDS_ROOT}\phase1\analyze.md 의 해당 섹션만 조회한다
   (예: 특정 규칙명·키워드로 Grep → 매칭된 범위만 Read offset/limit으로 로드).

2. 위 지시에 따라 분석을 수행한다:
   ASIS_BASE_ID: {ASIS_BASE_ID}
   ASIS_ID: {ASIS_ID}  (서브페이지 접미사 포함, SUBPAGE=MAIN이면 ASIS_BASE_ID와 동일)
   TOBE_ID: {TOBE_ID}
   SUBPAGE: {SUBPAGE}  (MAIN 또는 _01, _02, ...)
   TOBE_PATH_OVERRIDE: {TOBE_PATH 또는 "없음"}
   NOTES: {NOTES 또는 "없음"}  ← 특이사항. "없음"이 아니면 SPEC.md의 "## 특이사항" 섹션에 반드시 기재한다.
   COMMANDS_ROOT: {COMMANDS_ROOT}
   TOBE_ROOT: {TOBE_ROOT}
   ASIS_2024_ROOT: {ASIS_2024_ROOT}
   ASIS_2015_ROOT: {ASIS_2015_ROOT}

   TOBE_PATH_OVERRIDE가 "없음"이 아니면 → phase1/analyze.md의 3단계·4단계를 건너뛰고
   아래 값을 SPEC 글로벌 설정에 직접 사용한다:
   - 모듈: {TOBE_PATH의 앞 두 세그먼트, 예: GEFF/BUDG}
   - SubModule 폴더: {TOBE_PATH의 마지막 세그먼트, 예: F}
   - TOBE 백엔드 루트: {모듈}/{Acme.App.모듈 점 표기법 변환, 예: GEFF/BUDG/Acme.App.GEFF.BUDG}
   - TOBE 프론트 루트: 80.Client/acme.app.client/apps/{모듈}/src
   - 참조 스타일 Glob 경로도 위 모듈 기준으로 변경

   분석 범위 (SUBPAGE에 따라 달라짐):
   - SUBPAGE=MAIN: {ASIS_BASE_ID}.aspx + {ASIS_BASE_ID}.aspx.cs 만 상세 분석
     (전체 서브페이지 Glob은 참조용으로만 실행 → SPEC "화면 구성 목록"에 기재)
   - SUBPAGE=_NN: {ASIS_BASE_ID}.aspx.cs (부모, 컨텍스트용) +
                  {ASIS_BASE_ID}_NN.aspx + {ASIS_BASE_ID}_NN.aspx.cs 상세 분석

3. {SPECS_ROOT}/{TOBE_ID}_SPEC.md 파일을 생성한다.
   SPEC에는 요청된 SUBPAGE 섹션을 상세하게 작성한다.
   다른 서브페이지는 "화면 구성 목록"에 이름만 나열하고 상세 내용은 작성하지 않는다.

   **필수 — `## DB 메타 — SP 명명 고정` (프로시저 생성·Repository 이전에 SPEC에 고정)**  
   - 위치: `## 글로벌 설정`(또는 모듈 설정) **다음**, `[SUBPAGE: …]` 상세 및 `### SP 목록` **이전** 권장.  
   - `phase1/analyze.md`의 **「DB 메타 — SP 명명 고정」** 절차에 따라, MCP/DB 조회 결과를 **그대로** 표에 붙여 넣고, SP 6세그먼트에 쓸 **최종 문자열**과 **확정 TOBE SP명 전체**를 명시한다.  
   - `taa005m` 등에 `{TOBE_ID}` 행이 없으면: 임의 추정으로 SP명을 채우지 말고, 미등록·확인 필요를 SPEC에 명시한다.

4. {LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md 파일을 생성한다.
   파일의 맨 첫 번째 섹션으로 아래 내용을 포함한다 (다른 내용보다 앞에 위치):
   ## 마이그레이션 시간
   - 시작 일시: {START_TIME}
   - 생성 완료 일시: (Step 4에서 기록)
   - 빌드 검증 완료 일시: (Step 5에서 기록)
   - 프로그램 등록 완료 일시: (Step 6에서 기록, 형식A+MAIN만)
   - Playwright 검증 완료 일시: (Step 7에서 기록)
   - 최종 완료 일시: (Step 7 완료 후 기록)
   - 소요 시간: (최종 완료 일시 − 시작 일시)

   ## 페이지 난이도
   - 난이도: {N}점 / 5점
   - 근거: {채점 근거 한 줄 요약}

   **채점 기준 (ASIS 분석 결과를 바탕으로 판단)**

   | 점수 | 기준 |
   |------|------|
   | 1점 | 그리드 1개·검색폼, SP 1개(조회만), 팝업 없음, 특수 컨트롤 없음, 저장 없음 |
   | 2점 | 그리드 1~2개 또는 탭, SP 1~2개, 단순 조회용 팝업 ≤1개, 특수 컨트롤 없음 |
   | 3점 | 그리드 2개 이상 또는 폼 입력+CRUD, SP 3~5개, 신규 팝업 1개 또는 특수 컨트롤 1개(트리/차트), 연계 드롭다운 |
   | 4점 | 다중 탭+그리드+폼, SP 6~8개, 팝업 2개 이상, 특수 컨트롤 2개 이상, 복잡한 계산/집계 로직, Excel 출력 |
   | 5점 | 위 복합 + SP 9개 이상 또는 Excel 업로드, 계층 트리+그리드 연동, 인라인 그리드 편집+트랜잭션, 비표준 UI 패턴 |

   ⚠️ 채점은 ASIS 파일 분석 완료 후 판단한다. 경계에 걸리면 높은 점수를 선택한다.

   ## 토큰 사용량 (추정)
   - 생성 파일 크기: (Step 4에서 기록)
   - SPEC 파일 크기: (Step 4에서 기록)
   - 출력 토큰 추정: (Step 4에서 기록)
   - 입력 토큰 추정: (Step 4에서 기록)
   > 파일 크기 기반 추정값 (4 bytes ≈ 1 token). 실제 세션 토큰은 ASIS 소스·참조파일·시스템 프롬프트 포함으로 더 높음.

   ⚠️ 시작 일시는 반드시 위에서 전달받은 {START_TIME} 값을 그대로 사용한다.
   "현재 시각"을 추정하거나 새로 계산하지 않는다.

완료 조건:
   - SPEC.md에 요청된 SUBPAGE({SUBPAGE})의 상세 섹션이 존재할 것.
   - `## DB 메타 — SP 명명 고정` 섹션이 있고, 원천 조회 표·고정 문자열·확정 TOBE SP명 목록이 비어 있지 않을 것(미등록 시에도 추정 금지 및 후속 조치 명시).
   - MIGRATE_LOG.md의 `## 페이지 난이도` 섹션에 점수(1~5)와 근거가 기록되어 있을 것.
```

→ Phase 1 에이전트가 완료될 때까지 기다린다.

---

## Phase 1 완료 검증 — SPEC 파일 존재 확인 (오케스트레이터 직접 실행, 필수)

**Phase 2를 시작하기 전에 반드시 아래 검증을 수행한다. SPEC 파일이 없으면 Phase 2를 절대 실행하지 않는다.**

**Bash tool로 직접 확인:**

```bash
test -f "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" && echo "SPEC_OK" || echo "SPEC_MISSING"
```

- **`SPEC_OK`** → Phase 2로 진행한다.
- **`SPEC_MISSING`** → **즉시 중단**한다. Phase 2a·2b·2c 에이전트를 **일절 실행하지 않는다.**
  아래 메시지를 출력하고 사용자에게 알린다:

  ```
  ❌ SPEC 파일 생성 실패 — Phase 2를 중단합니다.

  Phase 1 에이전트가 SPEC 파일을 생성하지 못했습니다:
    {SPECS_ROOT}/{TOBE_ID}_SPEC.md

  SPEC 없이 생성된 파일은 근거 없는 추정으로 채워지므로 Phase 2를 실행하지 않습니다.

  조치 후 다시 실행해 주세요:
  1. Phase 1 에이전트 로그에서 오류 원인 확인 (DB 연결·파일 경로·권한 등)
  2. {SPECS_ROOT} 디렉토리 존재 여부 확인
  3. /migrate-asis 명령 재실행
  ```

---

## Phase 1.4 — 레이아웃 정답지 생성 (layout-sample-producer)

SPEC_OK 확인 후 Phase 1.5 게이트 전에 실행한다.

**Task tool로 `layout-sample-producer` 에이전트를 foreground로 실행한다.**
(`subagent_type` 미인식 시 — 새 정의는 다음 세션부터 로드 — `general-purpose`로 대체하고
 `.claude/agents/layout-sample-producer.md` 본문을 Task 프롬프트 앞에 붙인다.)

Task 프롬프트(`{...}` 치환):
```
레이아웃 정답지 생성이다. {COMMANDS_ROOT}/refs/layout-answer-key.md 를 읽고,
ASIS 원본({ASIS_FILE}.aspx)의 검색/입력폼/그리드/버튼 컨트롤을 마크업 등장 순서대로 추출해
{SPECS_ROOT}/{TOBE_ID}_SPEC.md 에 `## 레이아웃 정답지` 표를 작성하라.
COMMANDS_ROOT: {COMMANDS_ROOT}
```
→ 완료까지 대기 후 Phase 1.5로 진행.

---

## Phase 1.5 — SPEC 적대적 게이트 (선택적, 오케스트레이터 직접 실행)

> **목적**: SPEC이 ASIS를 잘못 옮긴 채로 Phase 2가 6개 파일·SP 호출을 생성하는 것을 **생성 전에** 차단한다.
> SPEC 오류는 하류로 증폭되므로 가장 싼 단계(SPEC)에서 막는 게 ROI가 높다.
> **누락 사례**: SIC003 — SPEC이 ASIS 조회 핵심 필터(`gigan_gb`)를 "없음"으로 오단정, 확정 TOBE SP가 다른 화면(단기) 원천인데 그대로 지목 → Critical 3건이 끝단 verifier에서야 발견됨.

**1) 실행 조건 판단 (게이트 자체를 돌릴지)**

`EXEC_SPEC_VERIFY`(= config `SPEC_VERIFY_ENABLED`, 기본 `true`)가 `false`면 이 단계 전체를 건너뛰고 Phase 2로 진행한다.
`true`이면 아래 **선택적 트리거** 중 하나라도 해당할 때만 게이트 에이전트를 실행한다 (모든 페이지 강제 아님 — 토큰 절약):

| 트리거 | 판단 방법 (Bash) |
|---|---|
| 난이도 3점↑ | `grep -m1 "난이도:" "{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md"` 의 점수 ≥ 3 |
| 기존 SP 재사용 | `grep -lE "신규 생성 금지\|기존.*SP.*호출\|이미 DB에 존재" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md"` 매칭 |
| 확인 필요 잔존 | `grep -lE "확인 필요\|추정 금지\|재확인" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md"` 매칭 |

```bash
DIFF=$(grep -m1 "난이도:" "{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md" | grep -oE "[0-9]+" | head -1)
TRIG_SP=$(grep -lE "신규 생성 금지|기존.*SP.*호출|이미 DB에 존재" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" 2>/dev/null)
TRIG_CHK=$(grep -lE "확인 필요|추정 금지|재확인" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" 2>/dev/null)
if [ "${DIFF:-0}" -ge 3 ] || [ -n "$TRIG_SP" ] || [ -n "$TRIG_CHK" ]; then echo "GATE_RUN"; else echo "GATE_SKIP"; fi
```

- `GATE_SKIP` → 로그에 `## SPEC 게이트: ⏭ 건너뜀 (트리거 미해당)` 기록 후 Phase 2로 진행.
- `GATE_RUN` → 아래 2)로.

**2) 게이트 에이전트 디스패치 (foreground, 읽기 전용)**

`spec-verifier` 에이전트를 foreground로 실행한다. (`subagent_type`으로 인식되지 않으면 — 새 정의는 다음 세션부터 로드됨 — `general-purpose` + `model=opus`로 대체하고 `.claude/agents/spec-verifier.md` 본문(시스템 프롬프트)을 Task 프롬프트 앞에 붙여 실행한다.)

Task 프롬프트 (`{...}` 치환):
```
SPEC 사전 게이트 검증이다. 생성(Phase 2) 전에 SPEC이 ASIS를 충실·정확히 반영했는지 점검하라.
TOBE_ID: {TOBE_ID}
SUBPAGE: {SUBPAGE}
ASIS 원본: {ASIS_FILE}.aspx / {ASIS_FILE}.aspx.cs / .designer.cs
  (SUBPAGE=_NN이면 {ASIS_BASE_ID}_NN 상세 + 부모 {ASIS_BASE_ID}.aspx.cs 컨텍스트)
SPEC: {SPECS_ROOT}/{TOBE_ID}_SPEC.md
확정 TOBE SP명: {SPEC ### SP 목록 / 확정 TOBE SP명 전체 목록}
known-issues: {COMMANDS_ROOT}/refs/known-issues.md
  ⚠️ 126KB 대용량 — **통독(전체 Read) 금지.** 의심 항목의 키워드로 Grep 하거나
  sqlite3 "{DB_PATH}" "SELECT ki_no,title,prevention_rule FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'" 로만 조회한다.
DB_PATH(sqlite): {DB_PATH}

축 A(ASIS↔SPEC 누락·오단정)와 축 B(확정 TOBE SP 본문 의미 동치 사전점검)에 집중하라.
또한 SPEC `## 레이아웃 정답지` 표가 있으면 축 C(ASIS 마크업 순서·rowspan 충실성, 사용자정의 컨트롤 위치 포함)도 점검하라.
SPEC이 "없음/미사용"이라 단정한 조건·필터·파라미터를 ASIS 원본과 교차하고,
확정 TOBE SP 본문을 mssql로 조회해 @str 필드수·파라미터·필터·원천(헤더 이전프로시저명)이 이 화면용인지 확인하라.
SPEC·코드·SP를 수정하지 마라. 결함 표 + PASS/FAIL + 항목별 SPEC 수정 권고만 출력하라.
```

**3) 판정별 처리**

| 판정 | 처리 |
|---|---|
| `PASS` 또는 `Low만` | 게이트 결과를 SPEC 끝에 `## SPEC 게이트 결과 (Phase 1.5)` 섹션으로 첨부 후 Phase 2 진행 |
| `High만 FAIL` (Critical 0) | 게이트 결과를 SPEC에 `## SPEC 게이트 결과 (Phase 1.5) — ⚠️ High N건` 섹션으로 첨부. **Phase 2 생성 에이전트가 이 섹션을 읽고 반영하도록** 진행하되, tracker/log에 `⚠️ SPEC게이트 High N` 표시 |
| `Critical ≥ 1` | **자동 수정 → 재검증 1회 → 진행** (아래 4) 절차). 게이트 결과는 항상 `{FIX_LOGS_ROOT}/{TOBE_ID}_SPECGATE.md`에 저장 |

**4) Critical 자동 수정 루프 (author → review 분리, 최대 1회)**

게이트가 `Critical ≥ 1`로 FAIL하면 중단하지 않고 아래를 자동 수행한다 (사용자 개입 없음):

1. **author 패스** — `general-purpose`(`model=opus`) 에이전트를 foreground로 디스패치해 게이트 권고대로 `{SPECS_ROOT}/{TOBE_ID}_SPEC.md`를 수정한다. 게이트 에이전트가 아닌 **별도 에이전트**가 고친다(생성=검증 분리). 수정 방향 기본 원칙:
   - SP 오지목·@str 필드수 등 **프론트/백엔드가 SP에 맞춰야 하는 항목**: 이미 DB에 존재하는 **확정 TOBE SP 시그니처에 SPEC을 정합**시킨다.
   - 운영 TOBE SP가 ASIS와 다른 항목(권한코드·검증·INSERT 누락 등): **SP를 고치지 말고** SPEC에 제약/차이로 **문서화**한다.
2. **review 패스** — `spec-verifier`(없으면 `general-purpose`+`model=opus`) 게이트를 **1회 재실행**한다.
3. 판정 분기:
   - 재검증 `Critical = 0` → 게이트 결과를 SPEC에 첨부하고 **Phase 2 진행** (tracker/log에 `⚠️ SPEC게이트 자동수정 N` 표시).
   - 재검증에도 `Critical ≥ 1` → **그때만 즉시 중단** (무한루프 방지). 아래 메시지 출력.

Critical(재검증 후 잔존) 중단 메시지:
```
⛔ SPEC 게이트 FAIL — 자동 수정 후에도 Critical {C}건 잔존: {TOBE_ID}

자동 수정 1회로 해소되지 않는 결함입니다 (업무 판단 필요).
잘못된 6개 파일·SP 호출을 만들기 전에 SPEC을 수동으로 바로잡아야 합니다.

핵심 결함(요약):
{Critical 항목 1~2줄씩}

조치:
1. 위 권고대로 {SPECS_ROOT}/{TOBE_ID}_SPEC.md 를 수정하거나, SP 지목/프론트 @str 방향을 확정
2. /migrate-asis 재실행 (또는 SPEC 수정 후 Phase 2부터 수동 진행)
상세: {FIX_LOGS_ROOT}/{TOBE_ID}_SPECGATE.md
```

> **author≠review**: 자동 수정은 게이트(검증)와 **다른 에이전트**가 수행하고, 같은 흐름에서 재검증으로 확인한다.
> 자동 수정은 **1회만** — 재검증에서도 Critical이면 사람이 판단해야 하는 결함이므로 중단한다.

---

## Phase 2 실행 — 병렬 생성 (백엔드 + 프론트엔드)

Phase 1이 완료되고 **SPEC 파일 존재가 확인된 후** 세 에이전트를 동시에 background로 실행한다.
두 Agent tool 호출을 **단일 메시지**에 포함해 병렬로 시작한다.

> **출력 전용 페이지 예외**: SPEC에 `## 백엔드 생성 여부: 생략 (출력전용)` 이 있으면 (`phase1/quick-ref.md` "출력 전용 페이지 감지" 참조) **Phase 2a·2c는 디스패치하지 않는다** — Phase 2b(프론트엔드)만 실행한다. `BuildReportPayload 경량 패턴`이면 Phase 2a는 통상대로 실행하되 Repository가 SP 없이 파라미터만 조립한다(Phase 2c는 생략 — 신규 SP 없음). 이 예외는 `.claude/workflows/migrate-asis-core.js`(`EXEC_HARNESS=true` 경로)에 `backendSkip` 분기로 이미 구현되어 있다 — 산문 경로를 직접 실행할 때만 아래 순서에서 수동으로 반영한다.

### Phase 2a — 백엔드 생성 에이전트 (background)

**Task tool로 general-purpose 에이전트를 `model=opus`, `run_in_background=true`로 실행한다.** (생성은 ASIS→TOBE 의미 번역이라 첫 통과 충실도가 재작업 루프 수를 좌우 — opus 고정)

Task 프롬프트:
```
백엔드 파일 생성 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref **단독 우선** — 토큰 절약 원칙):
   {COMMANDS_ROOT}\phase2a\quick-ref.md        ← 핵심 규칙 요약 (반드시 먼저 읽기)
   {COMMANDS_ROOT}\phase2a\instructions.md    ← 흐름 지시 (필요 시 읽기)

   **규칙 파일 조건부 로드** (rules.md 전체 로드 금지):
   - `{COMMANDS_ROOT}\phase2a\rules\core.md` — **항상** 로드 (DTO 규칙)
   - `{COMMANDS_ROOT}\phase2a\rules\sp-naming.md` — Repository 구현 시 로드
   - `{COMMANDS_ROOT}\phase2a\rules\popup.md` — 팝업 "생성 필요" 항목 있을 때만 로드

2. 위 지시에 따라 백엔드 파일 4개를 생성한다:
   TOBE_ID: {TOBE_ID}
   SUBPAGE: {SUBPAGE}
   NOTES: {NOTES 또는 "없음"}  ← 특이사항. "없음"이 아니면 SPEC.md의 "## 특이사항" 섹션을 먼저 읽고 반영한다.
   COMMANDS_ROOT: {COMMANDS_ROOT}

SPEC 파일 경로: {SPECS_ROOT}\{TOBE_ID}_SPEC.md

Zero-Gap 원칙: TODO, 미구현, placeholder 없이 완성된 코드만 작성한다.
백엔드만 원칙: DTO·Repository·Service·Controller 4개 파일만 생성한다.
Repository의 `GetProc` 등에 넣는 **SP 문자열은 SPEC `### SP 목록`에 이미 적힌 TOBE SP 전체 이름과 문자 단위로 일치**시킨다. `## DB 메타 — SP 명명 고정`만 보고 SP명을 **재조합·축약·치환하지 않는다**.
**Repository(`*Repository.cs`)에는 `using Acme.App.Dac;` 필수** — `IDapperRepository` 네임스페이스. 누락 시 CS0246 (`phase2a/quick-ref.md` 참조).
TypeScript interface, TSX 페이지는 절대 생성하지 않는다.
마이그레이션 로그 업데이트 금지: Phase 3 갭스캔 에이전트가 전담한다.
다른 서브페이지 파일은 절대 생성하지 않는다.
```

→ 반환된 task_id를 `TASK_2A`로 기억한다.

### Phase 2b — 프론트엔드 생성 에이전트 (background)

**같은 메시지에서 두 번째 Task tool로 general-purpose 에이전트를 `model=opus`, `run_in_background=true`로 실행한다.** (DevExtreme 패턴·정답지 조합 — opus 고정)

Task 프롬프트:
```
프론트엔드 파일 생성 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref **단독 우선** + 조건부 rules 로딩 — 토큰 절약 원칙):
   {COMMANDS_ROOT}\phase2b\quick-ref.md        ← 핵심 규칙 요약 (반드시 먼저 읽기)
   {COMMANDS_ROOT}\phase2b\instructions.md    ← 로딩 순서 및 흐름 지시

   **rules 구조는 분할되었다** (과거 단일 80KB → 5개 주제별 파일):
   - {COMMANDS_ROOT}\phase2b\rules.md            ← 인덱스 (SPEC 특성 → 서브 파일 매핑표)
   - {COMMANDS_ROOT}\phase2b\rules\core.md       ← 항상 로드 (TOP 규칙·파일 경로·Interface·PageHeader·lint·공통 컨트롤)
   - {COMMANDS_ROOT}\phase2b\rules\forms.md      ← 조건부 (조회카드·입력폼·학년도-학기·복합 입력)
   - {COMMANDS_ROOT}\phase2b\rules\controls.md   ← 조건부 (getMsg·GridCtrl 정렬·Checkbox·DDLCommCdCtrl·로그인 사용자·TextCtrl type·DxDateCtrl)
   - {COMMANDS_ROOT}\phase2b\rules\validation.md ← 조건부 (조회·저장·그리드 저장 Validation)
   - {COMMANDS_ROOT}\phase2b\rules\actions.md    ← 조건부 (버튼 위치·상태훅·그리드 액션·keepPaging·아이콘·출력)

   **SPEC을 먼저 읽고** 필요한 서브 파일만 로드한다. SPEC에 해당 요소가 없으면 로드 금지.

2. 위 지시에 따라 프론트엔드 파일 2개를 생성한다:
   TOBE_ID: {TOBE_ID}
   SUBPAGE: {SUBPAGE}
   NOTES: {NOTES 또는 "없음"}  ← 특이사항. "없음"이 아니면 SPEC.md의 "## 특이사항" 섹션을 먼저 읽고 반영한다.
   COMMANDS_ROOT: {COMMANDS_ROOT}

SPEC 파일 경로: {SPECS_ROOT}\{TOBE_ID}_SPEC.md

Zero-Gap 원칙: TODO, 미구현, placeholder 없이 완성된 코드만 작성한다.
프론트엔드만 원칙: TypeScript interface·TSX 페이지 2개 파일만 생성한다.
백엔드 파일(DTO, Repository, Service, Controller)은 절대 생성하지 않는다.
마이그레이션 로그 업데이트 금지: Phase 3 갭스캔 에이전트가 전담한다.
다른 서브페이지 파일은 절대 생성하지 않는다.
```

→ 반환된 task_id를 `TASK_2B`로 기억한다.

### Phase 2c — SP 생성 에이전트 (background)

**같은 메시지에서 세 번째 Task tool로 general-purpose 에이전트를 `model=opus`, `run_in_background=true`로 실행한다.** (sp-equivalence-verifier(opus)가 줄단위 의미 동치를 적대 검증 — 생성기도 동급 opus 필요)

Task 프롬프트:
```
SP 생성 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다:
   {COMMANDS_ROOT}\phase2c\instructions.md

2. 위 지시에 따라 SPEC의 SP 목록에 있는 모든 SP를 DB에 생성한다.
   TOBE_ID: {TOBE_ID}
   SUBPAGE: {SUBPAGE}
   SPEC 파일 경로: {SPECS_ROOT}\{TOBE_ID}_SPEC.md
   COMMANDS_ROOT: {COMMANDS_ROOT}

마이그레이션 로그 업데이트 금지: Phase 3 갭스캔 에이전트가 전담한다.
```

→ 반환된 task_id를 `TASK_2C`로 기억한다.

### Phase 2 완료 대기

세 에이전트가 모두 완료될 때까지 대기한다.

```
TaskOutput tool: task_id=TASK_2A, block=true
TaskOutput tool: task_id=TASK_2B, block=true
TaskOutput tool: task_id=TASK_2C, block=true
```

세 결과 모두 수신 후 Phase 3으로 진행한다.

---

## Phase 3 실행 — 갭 스캔

Phase 2 에이전트가 완료되면:

**Task tool로 general-purpose 에이전트를 foreground로 실행한다.**

Task 프롬프트:
```
마이그레이션 갭 스캔 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 체크리스트를 확인한다 (Quick-Ref **단독 우선** — 토큰 절약 원칙):
   {COMMANDS_ROOT}\phase3\quick-ref.md      ← 🔴 Critical → 🟡 High → 🟢 Low 순서로 검증 (반드시 먼저 읽기)

   **checklist.md 전체 로드 금지.** quick-ref로 검증해서 **의심스럽거나 판단이 갈리는 항목만**
   `Grep/Read`로 {COMMANDS_ROOT}\phase3\checklist.md 의 해당 섹션만 조회한다
   (예: 항목 키워드로 Grep → 매칭 라인 주변만 Read offset/limit으로 확인).

2. SPEC 파일을 읽는다:
   {SPECS_ROOT}\{TOBE_ID}_SPEC.md

3. 이번에 생성된 6개 파일을 읽어 SPEC과 대조한다. (SP는 5단계에서 별도 검증)
   TOBE_ID: {TOBE_ID}
   SUBPAGE: {SUBPAGE}
   NOTES: {NOTES 또는 "없음"}  ← 특이사항. "없음"이 아니면 SPEC.md의 "## 특이사항" 섹션과 생성된 파일이 일치하는지 추가 검증한다.
   (다른 서브페이지 파일은 검증 범위에 포함하지 않는다)
   - **SPEC `## DB 메타 — SP 명명 고정` 존재 및 채움 여부** 확인. Repository·Phase 2c가 사용한 TOBE SP명이 SPEC 목록과 일치하는지 검증한다.
   - **Repository(`*Repository.cs`)에 `using Acme.App.Dac;` 존재** 확인 — 누락 시 즉시 추가 (CS0246 방지).

4. 갭이 발견되면:
   - 해당 파일을 즉시 수정한다 (별도 에이전트 없이 직접 수정)
   - 마이그레이션 로그에 기록한다

5. **SP 생성 검증** — Phase 2c가 생성한 SP가 실제로 DB에 존재하는지 확인한다:
   ```sql
   exec appdb1.차세대_공통_프로시져함수명검색_조회 '{TOBE_ID}_키워드'
   ```
   - SPEC의 SP 목록과 DB 조회 결과를 대조
   - 누락된 SP가 있으면 mcp__mssql__execute_sql로 직접 생성

5-1. **SP 내용 검증** — 생성된 SP 본문에 반복 오류 패턴이 없는지 확인한다 (scan.sh로 잡히지 않는 DB 내부 검증):

   **① ASIS SF 잔존 확인 (KI-010)**:
   ```sql
   SELECT p.name, SUBSTRING(sm.definition, PATINDEX('%sf_공통관리%', sm.definition), 40) AS asis_sf_sample
   FROM appdb1.sys.sql_modules sm
   JOIN appdb1.sys.procedures p ON p.object_id = sm.object_id
   WHERE p.name LIKE N'차세대_%'
     AND p.name LIKE N'%{TOBE_ID_키워드}%'
     AND (   sm.definition LIKE N'%sf_공통관리%'
          OR sm.definition LIKE N'%SF_NS_COMM%'
          OR sm.definition LIKE N'%sf_일반_%'
          OR sm.definition LIKE N'%sf_공통_%')
   ```
   → 결과 있으면 해당 SF를 TOBE SF(`sf_차세대_...`)로 교체 후 `ALTER PROCEDURE`

   **② _조회 SP의 @rowstate 확인 (KI-007 · sp-creation-rules §3 전략 A · GC-050)** — 아래로 찾은 SP 의 분기 수를 센다:
   ```sql
   SELECT p.name
   FROM appdb1.sys.sql_modules sm
   JOIN appdb1.sys.procedures p ON p.object_id = sm.object_id
   WHERE p.name LIKE N'차세대_%'
     AND p.name LIKE N'%{TOBE_ID_키워드}%'
     AND p.name LIKE N'%조회%'
     AND sm.definition LIKE N'%@rowstate%'
     AND sm.definition NOT LIKE N'%@rowstate%=%'
   ```
   → 의미 있는 분기 2개 이상: **기본값을 붙이지 않는다**(필수 유지). Repository 의 모든 호출이 rowstate 를 넘기는지 확인하고 빠졌으면 Repository 를 고친다.
   → 단일 분기(또는 가드 1개): `@rowstate` 를 제거하고 해당 분기만 남긴다. 기본값 `'A'` 로 500 을 회피하지 않는다.

   **③ 임시 테이블 패턴 확인 (KI-043)**:
   ```sql
   SELECT p.name
   FROM appdb1.sys.sql_modules sm
   JOIN appdb1.sys.procedures p ON p.object_id = sm.object_id
   WHERE p.name LIKE N'차세대_%'
     AND p.name LIKE N'%{TOBE_ID_키워드}%'
     AND (sm.definition LIKE N'%INTO #%' OR sm.definition LIKE N'%SELECT%INTO @tb%')
   ```
   → 결과 있으면 인라인 서브쿼리 또는 CTE로 교체 (`ALTER PROCEDURE`)

6. 마이그레이션 로그({TOBE_ID}_MIGRATE_LOG.md)에 6개 파일 + SP 전체 변경 이력을 업데이트한다.
   (Phase 2a·2b·2c 에이전트는 로그를 업데이트하지 않으므로 이 에이전트가 전담한다)
   - 파일 구조 변경 테이블에 백엔드·프론트엔드 행 추가
   - SP 변경 테이블: SPEC의 SP 목록과 DB 생성 결과 기록
   - 컬럼명 변경 테이블 업데이트

7. 갭이 0이 되면 로그 마지막에 추가한다:
   ## 갭 스캔 결과
   - 대상 서브페이지: {SUBPAGE}
   - 갭 항목 수: 0

   ⚠️ 완료 일시 / 소요 시간은 이 에이전트가 기록하지 않는다.
   오케스트레이터(Step 4)가 Bash로 정확한 시각을 캡처해 직접 기록한다.
```

→ Phase 3 에이전트가 완료될 때까지 기다린다.

---

# [LEGACY-B] Step 3.4 ~ Step 3.5 (EXEC_VERIFY_FIX = false 전용)

### Step 3.4 — `phase3/scan.sh` 자동 실행 (오케스트레이터 직접, 불변 요구)

> **목적**: AI 에이전트의 grep 점검만으로는 누락되는 정규식 기반 위반(분리 라벨·DDL 학기 등)을 정적 분석으로 강제 검출.
> **누락 사례**: SIB012 (학년도-학기 분리 라벨로 생성됨에도 Phase 3 통과)
> (EXEC_VERIFY_FIX = true 면 위 "수정 루프 하네스 경로"가 이 Step 3.4 와 Step 3.5 를 대체한다.)

Phase 3 에이전트가 완료되면 **에이전트 없이** 직접 다음을 실행한다.

**1) scan.sh 실행 (Bash)**

```bash
bash "{COMMANDS_ROOT}/phase3/scan.sh" {TOBE_ID} 2>&1 | tee "{LOGS_ROOT}/{TOBE_ID}_SCAN.log"
SCAN_EXIT=${PIPESTATUS[0]}
```

- `tee`로 결과 로그를 `{LOGS_ROOT}/{TOBE_ID}_SCAN.log`에 기록 (사후 감사 가능)
- exit 0 = 모든 PASS, exit 1 = FAIL ≥ 1건

**2) PASS/FAIL 카운트 추출 — `SCAN_SUMMARY` 줄만 파싱**

scan.sh 말미의 **기계용 요약줄**(무색·1줄 고정)만 파싱한다.
로그의 개별 `PASS`/`FAIL` 라인은 ANSI 색코드가 섞여 있어 `grep -cE '^\s*PASS\s'` 류 카운트가 **항상 0**이 된다 — 절대 사용 금지.

```bash
SCAN_LINE=$(grep -m1 '^SCAN_SUMMARY ' "{LOGS_ROOT}/{TOBE_ID}_SCAN.log")
SCAN_PASS=$(echo "$SCAN_LINE" | grep -oP 'pass=\K\d+')
SCAN_FAIL=$(echo "$SCAN_LINE" | grep -oP ' fail=\K\d+')
SCAN_SKIP=$(echo "$SCAN_LINE" | grep -oP 'skip=\K\d+')
SCAN_CH=$(echo "$SCAN_LINE" | grep -oP 'critical_high=\K\d+')
SCAN_TOTAL=$((SCAN_PASS + SCAN_FAIL + SCAN_SKIP))
```

→ `SCAN_PASS`/`SCAN_FAIL`/`SCAN_TOTAL`은 Step 4.5 tracker 행 작성 시 사용한다.

**3) FAIL 잔존 시 처리 (`SCAN_CH`로 결정론 판단 — 심각도 재해석 금지)**

| 조건 | 처리 |
|---|---|
| `SCAN_FAIL == 0` | 그대로 Step 3.5 (LSP) → Step 4 진행 |
| `SCAN_CH > 0` (Critical/High 잔존) | Phase 3 에이전트 재호출 (1회) — 로그를 컨텍스트로 전달해 강제 수정. 재실행 후에도 잔존 시 Step 4 진행하되 `progress-tracker`에 `⚠️ FAIL N`으로 표시 |
| `SCAN_FAIL > 0` 이고 `SCAN_CH == 0` (Low만) | 진행 가능. tracker에 FAIL 수 그대로 기록 |

**예시 — 학년도-학기 위반 자동 검출 (방금 추가됨)**

```
🟡 High
  FAIL [High] 학년도-학기: '학년도'·'학기' 분리 라벨 사용 (단일 '학년도-학기' 라벨 필수)
  FAIL [High] 학기 입력: DDLCommCdCtrl 금지 (TextCtrl type='number' 사용)
```

이 두 항목은 Phase 3 에이전트의 grep 점검에서 누락되는 패턴이므로 scan.sh 강제 실행으로 차단한다.

---

### Step 3.4-bis — 레이아웃 적합성 게이트 (layout-conformance-checker)

scan.sh 처리 후 실행한다. SPEC에 `## 레이아웃 정답지`가 없으면 건너뛴다.

**Task tool로 `layout-conformance-checker` 를 foreground 실행** (`subagent_type` 미인식 시 general-purpose 폴백 + `.claude/agents/layout-conformance-checker.md` 본문을 프롬프트 앞에 첨부).

Task 프롬프트(`{...}` 치환):
```
레이아웃 적합성 검증이다. SPEC({SPECS_ROOT}/{TOBE_ID}_SPEC.md)의 `## 레이아웃 정답지` TOBE 칸과
생성된 TSX({TSX_PATH})의 컴포넌트 순서를 1:1 대조해 PASS/FAIL을 판정하라.
```

| 결과 | 처리 |
|---|---|
| PASS / ⏭ 정답지 없음 | Step 3.5 진행 |
| FAIL (🔴 순서 위반) | 직접 TSX 순서 1회 교정 후 재검증. 잔존 시 tracker에 `⚠️ 레이아웃 FAIL N` 표기 후 진행 |

---

## Step 3.5 — C# 컴파일 검사 (오케스트레이터 직접 실행) — GC-031

Phase 3 완료 후 Step 4 전에 생성된 C# 파일을 **실제로 컴파일**한다. (정본: `verify-fix-core.js` CSCompile 페이즈)

**목적**: 솔루션 빌드(Step 5) 없이 타입·네임스페이스 오류를 감지 (KI-004 CS0246, KI-006 CS1061 등 예방). `STEP5_BUILD_ENABLED=false`여도 항상 실행.

> ⛔ `lsp_diagnostics_directory` 사용 금지 — 확장자 기본값이 .ts/.tsx/.js/.jsx 라 `.cs` 를 한 파일도 검사하지 않는다("오류 0"은 검사 0건의 착시). 종전 대상 경로 `10.Server` 도 저장소에 없다.

**1) 컴파일 검사 실행 (Bash 1회 — 시간상자 300s 내장)**

```bash
bash "{WORKSPACE_ROOT}/tools/cs-compile-check.sh" "{TOBE_ROOT}" {TOBE_ID} 300 2>&1 | tee "{LOGS_ROOT}/{TOBE_ID}_CSCOMPILE.log"
```

마지막 줄 `CS_COMPILE_SUMMARY ran= own_errors= other_errors= projects= elapsed= reason=` 만 파싱한다.
- `OWN_ERROR` 라인 = 이 화면 파일 오류(수정 대상) / `OTHER_ERROR` = 기존 다른 파일 오류(손대지 않음)

**2) 판정·오류 처리**

| 결과 | 처리 |
|---|---|
| `ran=1 own=0 other=0 reason=ok` | ✅ 오류 0 → Step 4 (✅ 는 이 조합뿐) |
| `own_errors>0` | 아래 수정 에이전트 1회 → 1)을 1회 재실행 → 잔존 시 `❌ 오류 N` 기록 후 진행. 재실행이 미검사로 끝나면 **수정 전 오류 수를 잔존으로 유지** |
| `reason=masked-by-other` | ⚠️ 판정불가 — 기존 파일 선행 단계 오류가 본문 진단을 막음. 기록 후 진행 |
| `reason=orphan-file` / `no-csproj` | ❌ 컴파일 제외 파일 — `ORPHAN_FILE` 파일이 어떤 csproj 에도 안 들어감(중단 안 함, 보고) |
| `reason=nonstandard-names` | ❌ 비표준 파일명 — `NONSTANDARD` 라인 보고 |
| `reason=no-cs-files` | SPEC `## 백엔드 생성 여부: 생략`(backendSkip)일 때만 ⏭ 백엔드 없음, 아니면 ❌ 백엔드 파일 누락 |
| `timeout`/`restore-needed`/`dotnet-missing`/`bad-root`/`ambiguous-csproj` | ⚠️ 미검사 — 사유 기록 후 진행 (재시도 금지) |

```
C# 컴파일 오류 수정 에이전트다. 아래 오류는 모두 {TOBE_ID} 화면 파일에서 난 것이다:
{OWN_ERROR 목록}
{TOBE_ID}Controller/Service/Repository/Dto.cs 만 수정한다. 다른 화면·공통 파일, SP 본문은 수정하지 않는다.
재검사하지 않는다 (오케스트레이터가 재실행).
```

**3) 로그 기록 (Edit tool)**

`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`에 추가:
```markdown
## C# 컴파일 검사 (Step 3.5)
- 결과: ✅ 오류 0 / ✅ 자동 수정 완료 / ⚠️ 잔여 오류 {N}건 / ⚠️ 판정불가 / ⚠️ 미검사({reason}) / ⏭ 백엔드 없음
- 프로젝트: {csproj} · 소요 {elapsed}
- 수정 파일·오류 내용: (있으면 요약, 없으면 "없음")
```

---

