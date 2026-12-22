# migrate-asis-verifier — ASIS↔TOBE 적대적 검증

마이그레이션 산출물(`$ARGUMENTS` = TOBE_ID)을 **fresh-context 적대적 검증자**로 ASIS 원본과 1:1 대조해 결함을 찾아낸다.

> **존재 이유**: 기존 파이프라인(scan.sh·빌드·Playwright)은 모두 **TOBE 내부 일관성**만 본다.
> ASIS와의 **의미 동치**(누락·오변환)는 누구도 검사하지 않아 완성도 저하의 구조적 원인이 된다.
> 이 커맨드는 *생성에 참여하지 않은* 독립 검증자를 띄워 "통과시키지 말고 결함을 찾아라"는 적대적 임무를 준다.
>
> **생성 ≠ 검증 원칙**: 검증자는 산출물을 만든 컨텍스트와 분리된 별도 에이전트여야 한다.
> 자기 검토(self-approve)는 거의 항상 통과시키므로 의미가 없다.

---

## 인자 파싱

`$ARGUMENTS` 형식: `<TOBE_ID>` (필수)

```
/migrate-asis-verifier SIB016
```

- 첫 번째 인자 = TOBE_ID (예: `SIB016`, `SIB003_05`). 서브페이지 접미사(`_NN`) 포함 가능.
- 인자가 없으면 **오류** — "검증할 TOBE_ID를 지정하세요"를 안내하고 중단한다.

---

## Step 0 — 설정 읽기 + 도구 로드 (오케스트레이터 직접 실행)

**1) 필수 도구 사전 로드 (ToolSearch)**

`mcp__mssql__execute_sql`은 deferred 도구이므로 사용 전 스키마를 로드한다:

```
ToolSearch: query="select:mcp__mssql__execute_sql", max_results=1
```

**2) 설정 파일 읽기 (Read tool)**

`.claude/commands/migrate-asis/config.md` 를 읽어 아래 변수에 저장한다:
- `WORKSPACE_ROOT`        ← 하네스 경로의 `scriptPath` 기준
- `COMMANDS_ROOT`
- `TOBE_ROOT`
- `ASIS_2024_ROOT`
- `ASIS_2015_ROOT`
- `SPECS_ROOT`
- `LOGS_ROOT`             ← scan 로그(`{TOBE_ID}_SCAN.log`) 위치
- `FIX_LOGS_ROOT`
- `DB_PATH`
- `USE_VERIFIER_HARNESS`  ← `true` 면 아래 "하네스 경로" 섹션으로 분기 (값 없으면 `false`)
- `VERIFIER_ADVERSARIAL`  ← `true` 면 결함 적대적 2차검증 활성 (값 없으면 `false`)

> `USE_VERIFIER_HARNESS = true` 이면 Step 1 경로해석 이후의 산문 절차(공통 출력 계약~Step 3) 대신
> **"하네스 경로" 섹션**을 따른다. `false` 면 기존 산문 경로 그대로.

**3) SPEC 파일 존재 확인 (Bash)**

```bash
test -f "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" && echo "SPEC_OK" || echo "SPEC_MISSING"
```

- **`SPEC_OK`** → Step 1로 진행.
- **`SPEC_MISSING`** → SPEC 없이도 ASIS↔TOBE 직접 대조는 가능하므로 **경고만 출력하고 진행**한다.
  단, SPEC 기반 "의도된 매핑" 대조는 생략되고 검증 깊이가 얕아진다는 점을 사용자에게 알린다.
  (ASIS_ID·SubModule·SP명을 SPEC에서 못 얻으므로, 이 경우 `tracker`에서 ASIS_ID를 보충 조회한다 — 아래 Step 1-B)

**4) DB 연결 확인 (mcp__mssql__execute_sql)**

```sql
SELECT 1 AS db_ok
```

- 실패 시 SP 본문 검증(#1/#2 류)이 불가하므로 **경고만 출력하고 진행**한다 (코드 레벨 대조는 계속 가능).

---

## Step 1 — 검증 대상 경로 해석 (오케스트레이터 직접 실행)

### Step 1-A — SPEC에서 메타 추출 (SPEC_OK인 경우)

`{SPECS_ROOT}/{TOBE_ID}_SPEC.md`의 `## 글로벌 설정` 표에서 아래를 읽는다:

| 추출 항목 | SPEC 표 키 | 예시 |
|---|---|---|
| `ASIS_ID` | `ASIS_ID` | `BEO59S` |
| `ASIS_FILE` | `ASIS 파일 위치` | `C:\...\LegacySolution2015\SCFF\LESN\O\BEO59S.aspx` |
| `SUBMODULE` | `SubModule 폴더` | `B` |
| `TOBE_BACKEND_ROOT` | `TOBE 백엔드 루트` | `C:\...\SCFF\INTN\Acme.App.SCFF.INTN` |
| `TOBE_FRONT_ROOT` | `TOBE 프론트 루트` | `C:\...\apps\SCFF\INTN\src` |

`### SP 목록` / `### 확정 TOBE SP명 전체 목록` 에서 **TOBE SP명**들도 수집한다 (SP 본문 검증용).

### Step 1-B — SPEC 부재 시 폴백

SPEC이 없으면 `tracker`에서 ASIS_ID를 조회한다:

```bash
sqlite3 "{DB_PATH}" "SELECT asis_id, submodule FROM tracker WHERE tobe_id='{TOBE_ID}';"
```

ASIS 파일 경로는 `ASIS_2024_ROOT` → 없으면 `ASIS_2015_ROOT` 순으로 Glob 검색:

```bash
find "{ASIS_2024_ROOT}" -iname "{ASIS_ID}.aspx" 2>/dev/null
find "{ASIS_2015_ROOT}" -iname "{ASIS_ID}.aspx" 2>/dev/null   # 위가 비면 fallback
```

### Step 1-C — TOBE 6개 파일 경로 확정 (Bash로 존재 확인)

```bash
# 백엔드 4종
find "{TOBE_BACKEND_ROOT}" -ipath "*{SUBMODULE}*{TOBE_ID}*.cs" 2>/dev/null
# 프론트 2종
find "{TOBE_FRONT_ROOT}" -ipath "*{SUBMODULE}*{TOBE_ID}*" \( -iname "*.tsx" -o -iname "*.ts" \) 2>/dev/null
```

> **출력전용 페이지 예외**: SPEC에 `## 백엔드 생성 여부: 생략 (출력전용)`이 있으면(`backendSkip=true`) 백엔드 4종(Dto/Repository/Service/Controller)은 **원래 생성 대상이 아니므로** 부재가 정상이다.
> 이 경우 판정 임계값은 6개가 아니라 **프론트 2종(.ts interface + .tsx)** 기준으로 낮춘다 — **TS interface는 backendSkip 여부와 무관하게 항상 생성 대상**이므로 "백엔드 생략이니 프론트도 안 찾아도 된다"고 넘겨짚어 tsx만 세고 TS interface를 누락 처리하지 않는다(둘 다 개별적으로 find/Glob 확인).

- **(backendSkip=false 기준) 6개 파일 중 다수가 없으면 / (backendSkip=true 기준) 프론트 2종 중 다수가 없으면** (예: 이 PC에 TOBE 산출물 미존재 — 다른 담당자가 작업한 건):
  중단하고 사용자에게 알린다. 검증은 **TOBE 산출물이 이 PC에 있을 때만** 의미가 있다.

  ```
  ❌ TOBE 산출물을 찾을 수 없습니다 — {TOBE_ID}

  이 PC의 TOBE 저장소에 해당 파일이 없습니다.
  다른 담당자 PC에서 작업된 페이지일 수 있습니다.
  (tracker는 DB로 공유되지만 TOBE 소스는 PC별 로컬입니다.)
  ```

---

## 하네스 경로 (USE_VERIFIER_HARNESS = true 인 경우 — Step 1~3 대체)

> `config.md` 의 `USE_VERIFIER_HARNESS` 가 `false`(기본)면 이 섹션 전체를 건너뛰고 아래 산문 경로(공통 출력 계약~Step 3)를 그대로 따른다.
> `true`면 이 섹션을 실행하고, 완료 후 **Step 4(사용자 보고)로 바로 진행**한다 (Step 1 경로해석 / Step 2~2.6 병렬 디스패치 / Step 3 저장은 코어가 전부 수행).
> 이 커맨드가 Workflow 도구 호출을 명시하므로 별도 opt-in 확인은 불필요하다.
>
> **왜 하네스인가**: 산문 경로의 Step 2~2.6 은 ① 5개 검증 에이전트 병렬을 "권장" 경고문에 의존하고(직렬화 사고 가능),
> ② "공통 출력 계약" 블록 수작업 주입 + 파일 이중화로 "Done 한 줄 종료"(SIB018)를 막으며, ③ 판정 종합을 LLM 이 손으로 한다.
> 코어는 이를 각각 `parallel()` 문법 · `schema` 강제 · 코드 판정으로 고정한다 — **이 경우 아래 "공통 출력 계약" 블록은 불필요**(schema 가 본문 회수를 보장).

**1) Workflow 코어 호출**

Step 0 에서 읽은 변수로 Workflow tool 을 아래로 호출한다 (args 키 이름·철자 엄수):

```
Workflow:
  scriptPath: "{WORKSPACE_ROOT}/.claude/workflows/verifier-core.js"
  args: {
    tobeId: "{TOBE_ID}", asisId: "{ASIS_ID}", subpage: "{SUBPAGE}",
    adversarialVerify: {VERIFIER_ADVERSARIAL 값, 없으면 false}, dryRun: false,
    verifyTime: "{VERIFY_TIME — Bash date \"+%Y-%m-%d %H:%M\"}",
    commandsRoot: "{COMMANDS_ROOT}", tobeRoot: "{TOBE_ROOT}",
    asis2024Root: "{ASIS_2024_ROOT}", asis2015Root: "{ASIS_2015_ROOT}",
    specsRoot: "{SPECS_ROOT}", logsRoot: "{LOGS_ROOT}", fixLogsRoot: "{FIX_LOGS_ROOT}",
    dbPath: "{DB_PATH}"
  }
```

> SUBPAGE / ASIS_ID 는 SPEC `## 글로벌 설정` 에서 미리 못 읽었으면 임시값으로 두어도 된다 — 코어의 resolve 단계가 SPEC·tracker 로 보충한다.
> background 로 실행되므로 완료 notification 을 기다린 후 반환 객체를 읽는다.

**2) 반환 status 분기**

| status / reason | 처리 |
|---|---|
| blocked / ARGS_INVALID | args 키 누락(missingArgs 목록) — 호출 블록 키 확인 후 재호출 |
| blocked / RESOLVE_FAILED | 경로해석 에이전트 死 — 재실행 |
| blocked / TOBE_MISSING | "이 PC 에 TOBE 산출물 없음(다른 담당자 작업분)" 안내 후 중단 (Step 1-C 의 ❌ 메시지와 동일) |
| ok | 3)으로 진행 |

**3) ok 후처리 — VERIFY.md 작성 (Step 3 대체)**

코어가 반환한 JSON(`dimensions[]`·`confirmedFindings[]`·`counts`·`verdict`·`skippedDimensions`·`deadDimensions`)으로
`{FIX_LOGS_ROOT}/{TOBE_ID}_VERIFY.md` 를 Write 한다. 머리말은 산문 Step 3 형식 그대로:

```markdown
# {TOBE_ID} 적대적 검증 리포트 (하네스)

- 검증 일시: {verifyTime}
- ASIS: {asisId}
- 판정: {verdict}
- 결함: 총 {critical+high+low}건 (Critical {critical} / High {high} / Low {low}){adversarialUsed 면 ", 허위양성 {droppedFalsePositives}건 제거"}
- 건너뛴 차원: {skippedDimensions 또는 "없음"}
{deadDimensions 비어있지 않으면 "- ⚠️ 검증 死 차원: {deadDimensions} — 재실행 권장"}

---

(각 dimensions[] 항목을 차원별 섹션으로: dim · verdict · summary · findings 표
 | # | 분류 | 심각도 | 위치(ASIS) | 위치(TOBE) | 결함 내용 | 근거 |
 adversarialUsed 면 real=false 결함은 "허위양성(제거)" 섹션에 분리)
```

그 다음 Step 4(사용자 보고)로 진행한다. `verdict=FAIL` 이고 Critical/High 가 있으면 수정 후 재검증을 권고한다(자동 수정 금지 — 산문 Step 4 원칙 동일).

> 🚫 **High 이상 결함의 `ambiguous`/`business` 유보 = 인계 차단 (GC-006 프로세스)** — 검증이 High 이상으로 탐지한 결함을 "지침 충돌 판단 선행 필요"·"업무 미확정"으로 분류해 미수정 상태로 두는 것은 **해소가 아니다** (SRI020_01에서 탐지된 SP 불일치·죽은 버튼 2건이 유보 분류로 방치된 채 인계된 실사고). 유보가 필요하면 ① GC/업무 확인을 즉시 요청하고 ② 해소 전까지 해당 페이지를 "인계 가능"으로 보고하지 않는다. 미확정 대상으로 이동하는 버튼은 죽은 링크로 두지 말고 `disabled` 처리 + SPEC 기록이 기본.

> ⚠️ 동기화 주의: 코어 스크립트의 검증 프롬프트는 이 파일의 산문 Task 프롬프트·에이전트 정의의 사본이다.
> 산문/에이전트 프롬프트를 수정하면 `.claude/workflows/verifier-core.js` 도 함께 수정한다 (병행 기간 한정).

---

## 공통 출력 계약 (Step 2~2.6 모든 디스패치에 필수 주입)

> 회고(2026-06-09 SIB018): 검증 에이전트들이 작업은 수행하고도 **최종 메시지를 "Done"/"PASS"/"대기 중"으로
> 압축**해 리포트 본문이 회수되지 않는 사고가 반복됐다. 원인 — 서브에이전트는 "최종 메시지 = return value"로
> 학습돼 요약 종료 경향이 있고, 한번 종료한 에이전트를 SendMessage로 재개하면 `tool_uses=0`으로 재분석 없이
> 같은 요약만 반복한다(본문 재출력 거부). 또 일부 에이전트(layout-conformance-checker)는 정상 프롬프트를
> "입력 대기"로 오해했다. 이를 막기 위해 **모든 Task 프롬프트 말미에 아래 블록을 그대로 주입**한다. 빠뜨리지 마라.

```
## 출력 계약 (필수 — 위반 시 검증 실패로 간주)
1. 너의 최종 메시지(return value)는 반드시 **리포트 본문 전체**(첫 줄 요약 + 결함표 + 판정)여야 한다.
   "Done"·"PASS"·"대기 중"·"완료" 같은 한 줄 요약 단독 종료는 **실패**로 간주한다.
2. 동시에 같은 본문을 파일로도 저장하라(회수 이중화 — SendMessage 재요청 없이 오케스트레이터가 Read로 수합):
   Write → {FIX_LOGS_ROOT}/{TOBE_ID}_{축}.md   (축 = ADV / COMP / LAYOUT / SPEQUIV / SPRULES 중 네 담당)
3. 입력이 부족해도 "대기"하지 마라. 주어진 경로로 즉시 검증을 시작하고, 못 읽은 파일은 "확인 필요"로
   분리 보고하라. 빈 응답·대기 응답으로 끝내지 마라.
```

→ 오케스트레이터는 Step 2~2.6의 각 Task 프롬프트 끝에 위 블록을 `{축}`만 바꿔 붙인다.
  (ADV=적대적 검증 / COMP=컴포넌트 표준 / LAYOUT=레이아웃 / SPEQUIV=SP 의미동치 / SPRULES=SP 규칙)
  Step 3은 각 에이전트 최종 메시지를 우선 사용하되, 본문이 비면 `{FIX_LOGS_ROOT}/{TOBE_ID}_{축}.md`를 Read해 채운다.

---

## Step 2 — 적대적 검증자 디스패치 (Agent tool)

**Task tool로 `oh-my-claudecode:verifier` 에이전트를 foreground로 실행한다.** (없으면 general-purpose, `model=opus`)

> 검증자는 **읽기만** 한다. 이 단계에서 파일을 수정하지 않는다 (생성≠검증 분리). 수정은 Step 4에서 사용자 승인 후 별도 처리.

Task 프롬프트 (아래 `{...}` 를 Step 1에서 확정한 실제 값으로 치환):

```
너는 ASIS(ASP.NET WebForms) → TOBE(React + .NET Core SP) 마이그레이션 산출물의 적대적 검증자다.
임무는 "통과시키는 것"이 아니라 결함을 찾아내는 것이다. 이미 "완료" 처리된 산출물이므로
표면적으로는 멀쩡해 보일 것이다. 의심하라.

## 검증 대상: {TOBE_ID} (ASIS {ASIS_ID})

### 1. ASIS 원본 (정답·비교 기준)
- {ASIS_FILE}            (.aspx)
- {ASIS_FILE}.cs         (.aspx.cs — 코드비하인드, SP 호출·검증·이벤트의 정답)
- {ASIS_FILE}.designer.cs

### 2. TOBE 산출물 (검증 대상) — Step 1-C에서 확정한 실제 경로
- 프론트: {TOBE_TSX}, {TOBE_TS_INTERFACE}
- 백엔드: {TOBE_DTO}, {TOBE_REPOSITORY}, {TOBE_SERVICE}, {TOBE_CONTROLLER}

### 3. SPEC (의도된 매핑 — SPEC 자체도 틀릴 수 있으니 ASIS 원본을 최종 기준으로 삼아라)
- {SPECS_ROOT}/{TOBE_ID}_SPEC.md
  (SPEC이 없으면 "SPEC 없음 — ASIS 원본만 기준" 으로 진행)

### 4. 마이그레이션 규칙 (규칙 위반 검사 기준)
- {COMMANDS_ROOT}/refs/known-issues.md      (KI-XXX 반복 오류 패턴 — ⚠️ 126KB 통독 금지. 키워드 Grep 또는 `sqlite3 {DB_PATH} "SELECT ki_no,title,prevention_rule FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'"` 조회만)
- {COMMANDS_ROOT}/refs/sp-creation-rules.md
- {COMMANDS_ROOT}/refs/sp-content-rules.md
- {COMMANDS_ROOT}/refs/column-naming-map.md
  ※ KI 키워드 검색은 SQL도 가능:
    sqlite3 "{DB_PATH}" "SELECT ki_no,title,fix_summary FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'"

### 5. SP 본문 (DB) — mcp__mssql__execute_sql 로 직접 조회 (필수)
ASIS SP 와 TOBE SP 의 본문을 모두 가져와 rowstate 분기·가드(RAISERROR)·파라미터·CSV 파싱을 대조하라.
TOBE SP명 목록: {TOBE_SP_NAMES}

  -- TOBE SP 본문
  SELECT OBJECT_DEFINITION(OBJECT_ID('appdb1.appdb1.{TOBE_SP명}')) AS def
  -- ASIS SP 본문 (SPEC SP 목록의 ASIS SP명)
  SELECT OBJECT_DEFINITION(OBJECT_ID('appdb1.appdb1.{ASIS_SP명}')) AS def

## 검증 절차 (반드시 순서대로)

1. ASIS 전체 기능 인벤토리 작성: .aspx(컨트롤·그리드·버튼·폼 필드) + .aspx.cs(SP 호출·파라미터·
   rowstate 분기·valCheck 검증 항목·이벤트 핸들러)를 읽고 "이 화면이 하는 일"을 빠짐없이 목록화.
2. TOBE 산출물 정독 (tsx + 인터페이스 + 백엔드 4종).
3. SP 본문 대조 (ASIS SP ↔ TOBE SP 의미 동치).
4. ASIS 인벤토리의 각 항목이 TOBE에 존재하는지·정확히 변환됐는지 1:1 대조.
5. 아래 "공통 수정사항 점검"의 5개 항목을 화면 종류와 무관하게 매번 확인.

## 공통 수정사항 점검 (전 페이지 공통 — 반복 지적된 결함, 매 검증 필수)

ASIS 인벤토리 대조와 별개로, 아래 5항목을 TOBE 산출물에서 직접 확인하고 위반 시 결함표에 올려라.

1. **학기 컨트롤 = 드롭다운** — `학기(haggi)` 입력은 반드시 `DDLCommCdCtrl`(selectType=p, P3=E82, 값=app_cd1). `TextCtrl`/`SelectCtrl`/숫자입력이면 [규칙위반] High. (생성·scan.sh에서 1차 강제되나 검증에서도 재확인)
2. **소속검색 = 공통 SosogSearch** — ASIS가 소속검색 팝업(AAA16U·CPopSosogSearch 등)을 쓰면 TOBE는 자체구현 말고 popup-registry 매핑의 공통 `SosogSearch`를 배선해야 한다 (AAA16U는 `payloadBuilder`에 `type:'aaa16u'` + `Keyword` 대문자 필수 — controls.md 참조). **`CommonSosogSearch`는 AAA16U 대체 금지** — 파라미터가 `{dtGb, searchNm}` 2개뿐인 다른 팝업이라 기준일·소속레벨 필터가 유실된다 (KI-081, SIB006~009 실사고). 자체구현·다른 팝업이면 [오변환] High. 가능하면 팝업이 **ASIS와 동일하게 소속 데이터를 반환**하는지(소속목록 SP·파라미터) 대조 — 다르면 [오변환].
3. **그리드 입력폼 상단 서브 타이틀** — ASIS 입력폼/그리드 상단의 영역 제목(서브 타이틀)이 TOBE에 누락되지 않았는지 확인. ASIS에 제목이 있는데 TOBE에 없으면 [누락](영역 식별 저해 정도에 따라 Low~High).
4. **상세→목록 복귀 시 검색조건 유지+조회** — 상세페이지에서 목록으로 돌아올 때 직전 검색조건이 보존되고 그 조건으로 재조회되는지 확인. `replaceWith` params로 분기값(term_gb 등)만 넘기고 사용자 검색조건을 잃거나 빈 목록으로 돌아오면 [누락] High.
5. **학년도 컨트롤 = 년도선택(일자 아님)** — `학년도(yy)`는 풀 날짜 선택기가 아니라 `DxDateCtrl` displayFormat="yyyy" + calendarOptions decade(`zoomLevel/min/maxZoomLevel='decade'`). 풀 캘린더·TextCtrl이면 [규칙위반] High, decade 옵션 누락은 Critical(KI-042).

## 4대 결함 카테고리 (각 항목 분류)

- [누락]     ASIS의 컬럼/컨트롤/버튼/검증/이벤트/SP파라미터/조건분기가 TOBE에 없음
- [오변환]   SP 로직·파라미터 매핑·rowstate 분기·조건문이 ASIS와 다르게 구현됨 (의미 변질)
- [검증부재] ASIS valCheck()의 필수입력 검증이 TOBE 프론트/백엔드에 누락·약화됨
- [규칙위반] known-issues KI-XXX / sp-creation·content-rules / column-naming-map 위반

## 심각도 (phase3 어휘와 통일)

- 🔴 Critical : 기능 동작 안 함 / 데이터 손실 / crash
- 🟡 High     : 일부 기능 누락·오작동
- 🟢 Low      : 스타일·관행

## 출력 형식 (엄수)

첫 줄 요약: `총 N건 (누락 N / 오변환 N / 검증부재 N / 규칙위반 N) — Critical N / High N / Low N`

결함 표:
| # | 분류 | 심각도 | 위치(ASIS) | 위치(TOBE) | 결함 내용 | 근거 |

- 근거: ASIS 코드의 어느 줄이 TOBE 어느 줄과 어떻게 불일치하는지 **코드 인용**으로. "느낌" 금지.
- 추측성 지적 금지. 확신 없으면 별도 "확인 필요" 섹션에 분리하고 무엇을 확인해야 하는지 명시.

마지막에 검증자 총평: 이 산출물을 "완료"로 인정할 수 있는가? 막아야 할 Critical/High 결함이 있는가?
(PASS / FAIL 명시)

지금 시작하라. 모든 파일을 직접 Read 하고 SP는 mssql로 조회해 대조하라.
```

→ 검증자 에이전트가 완료될 때까지 기다린다.

---

## Step 2.5 — 컴포넌트 표준 점검 (Agent tool)

**Task tool로 `component-standard-checker` 에이전트를 실행한다.**
(에이전트 정의를 방금 추가했거나 `subagent_type`으로 인식되지 않으면 — 새 정의는 다음 세션부터 로드됨 —
 `general-purpose`로 대체하고 `.claude/agents/component-standard-checker.md` 의 본문(시스템 프롬프트)을
 Task 프롬프트 앞에 붙여 실행한다.)
(Step 2 적대적 검증자와 **동시 디스패치 권장** — 단일 메시지에 두 Task를 함께 넣어 병렬 실행하면 빠르다.
 관심사가 독립적이라 충돌하지 않는다: Step 2 = ASIS 의미 동치 / Step 2.5 = TOBE 내부 컴포넌트 표준.)

> 이 단계는 `scan.sh`(정적 정규식)가 **구조적으로 못 잡는 맥락적 표준 위반**을 잡는다:
> 컨트롤 크기(width) 불균형(flex 컨테이너에서 늘어남), 같은 모듈 관행 이탈, 컨트롤 종류 오선택,
> import 경로 비정식(Vite 동적 import 실패). 같은 모듈 페이지 2~3개를 참조 표준으로 대조한다.
> 프론트(TSX) 산출물이 이 PC에 없으면(다른 담당자 작업분) 이 단계를 건너뛴다.

Task 프롬프트 (아래 `{...}` 를 Step 1에서 확정한 실제 값으로 치환):

```
TOBE_ID: {TOBE_ID}
대상 TSX (이번 산출물):
- {TOBE_TSX}
- {TOBE_TS_INTERFACE}
같은 모듈/폴더 (참조 표준 추출용): {TOBE_FRONT_ROOT}/pages/{SUBMODULE}
scan.sh 결과 로그(있으면 — 이미 PASS한 항목은 중복 생략): {LOGS_ROOT}/{TOBE_ID}_SCAN.log

위 대상 TSX의 코드베이스 컴포넌트 표준 준수를 점검하라.
같은 폴더의 동작 중인 페이지 2~3개를 Glob/Read로 찾아 참조 표준으로 삼고,
검색박스/폼 컨트롤의 종류·크기(width)·레이아웃·import 경로를 1:1 코드 인용으로 대조하라.
표준과 다르더라도 맥락상 정당한 예외(예: term_gb 분기 동적 목록)는 분리해 보고하라.
파일을 수정하지 마라(읽기 전용 — 결함 후보 생성기).
```

→ `component-standard-checker` 에이전트가 완료될 때까지 기다린다.
   결과(컴포넌트 표준 위반 표 + 판정)는 Step 3에서 적대적 검증 리포트와 함께 저장한다.

---

## Step 2.5-bis — 레이아웃 적합성 점검 (layout-conformance-checker)

**Task tool로 `layout-conformance-checker` 실행** (`subagent_type` 미인식 시 general-purpose 폴백 + `.claude/agents/layout-conformance-checker.md` 본문을 프롬프트 앞에 첨부).
Step 2·2.5·2.6과 **단일 메시지에 함께 넣어 병렬 실행**한다(관심사 독립 — 순서 검증 전담).

Task 프롬프트(`{...}` 치환):
```
레이아웃 적합성 검증이다. SPEC({SPEC_PATH})의 `## 레이아웃 정답지` TOBE 칸과
TOBE TSX({TSX_PATH}) 컴포넌트 순서를 1:1 대조해 위반표 + PASS/FAIL을 출력하라. 수정 금지.
```
→ 결과(레이아웃 위반표·판정)는 Step 3에서 다른 점검 결과와 함께 저장한다.

---

## Step 2.6 — SP 점검 (Agent tool, 2-에이전트 병렬)

SP 점검은 관심사가 다른 **두 에이전트로 분리**한다 — 둘을 함께 디스패치한다:
- **`sp-equivalence-verifier`** (opus) — "ASIS와 *같은 일*을 하는가" (본문 의미 동치 + 시그니처 + DB 존재)
- **`sp-rules-checker`** (sonnet) — "코드베이스 *규칙*을 따르는가" (scan.sh가 못 잡는 맥락 규칙만)

(`subagent_type`으로 인식되지 않으면 — 새 정의는 다음 세션부터 로드됨 — `general-purpose`로 대체하고
 각각 `.claude/agents/sp-equivalence-verifier.md` / `.claude/agents/sp-rules-checker.md` 의 본문을
 Task 프롬프트 앞에 붙여 실행한다. equivalence는 model=opus, rules는 model=sonnet.)
(Step 2 적대적 검증·Step 2.5 컴포넌트 점검과 함께 **단일 메시지에 모두 넣어 병렬 실행** 권장 — 최대 4 Task.)

> DB에서 ASIS·TOBE SP 본문을 직접 조회한다. `scan.sh`(🔵 SP 원문 검증)가 동적 SP명(term_gb 세그먼트
> 치환)을 리터럴로 읽어 놓치는 부분을 사람처럼 메운다. **SP 없는 페이지(SPEC `### SP 목록`이 "없음")·
> DB 미연결이면 두 에이전트 모두 건너뛴다.**

### 2.6-A — sp-equivalence-verifier (Task 프롬프트, `{...}` 치환)

```
TOBE_ID: {TOBE_ID}
SUBPAGE: {SUBPAGE}
SPEC 경로: {SPECS_ROOT}/{TOBE_ID}_SPEC.md
Repository 경로: {TOBE_REPOSITORY}
ASIS 코드비하인드: {ASIS_FILE}.cs
TOBE SP명(동적 세그먼트는 실제 치환 전체로 전개): {TOBE_SP_NAMES}

위 SP 본문을 mcp__mssql__execute_sql로 직접 조회해 ASIS SP(또는 ASIS 인라인 SQL)와 의미 동치를
줄 단위로 대조하고, Repository 파라미터 시그니처 일치·DB 존재를 검증하라. 규칙 준수는 보지 마라
(sp-rules-checker 담당). 기존 운영 SP는 보호 대상. SP를 수정하지 마라(읽기 전용).
```

### 2.6-B — sp-rules-checker (Task 프롬프트, `{...}` 치환)

```
TOBE_ID: {TOBE_ID}
SUBPAGE: {SUBPAGE}
SPEC 경로: {SPECS_ROOT}/{TOBE_ID}_SPEC.md
Repository 경로: {TOBE_REPOSITORY}
규칙 파일: {COMMANDS_ROOT}/refs/sp-creation-rules.md, {COMMANDS_ROOT}/refs/sp-content-rules.md
DB_PATH(sqlite): {DB_PATH}
scan.sh 결과 로그(있으면 — 이미 PASS/FAIL한 항목은 신뢰·중복 생략): {LOGS_ROOT}/{TOBE_ID}_SCAN.log
TOBE SP명(동적 세그먼트는 실제 치환 전체로 전개): {TOBE_SP_NAMES}

위 SP가 sp-creation-rules·sp-content-rules를 따르는지 점검하라. scan.sh가 정규식으로 1차 차단하는
항목(임시테이블·SF잔존·alias한글·스키마누락·키워드)은 scan 로그를 신뢰하고, 정규식으로 못 잡는 맥락
규칙(명명 6세그먼트 적정성·기능어·@rowstate 분기 수 판단·인덱싱·조회삭제분리/저장유지·JOIN·CASE)에
집중하라. 의미 동치는 보지 마라(sp-equivalence-verifier 담당). 기존 운영 SP는 보호 대상. SP 수정 금지.
```

→ 두 에이전트가 완료될 때까지 기다린다.
   결과(의미동치 결함 표·시그니처 대조표 / 규칙 위반 표)는 Step 3에서 함께 저장한다.

---

## Step 3 — 결과 저장 (오케스트레이터 직접 실행)

검증자 리포트를 **그대로** 파일로 저장한다 (사후 감사·재검증 추적용):

```
Write: {FIX_LOGS_ROOT}/{TOBE_ID}_VERIFY.md
```

파일 머리말:
```markdown
# {TOBE_ID} 적대적 검증 리포트

- 검증 일시: {VERIFY_TIME}   ← Bash: date "+%Y-%m-%d %H:%M"
- ASIS: {ASIS_ID}
- 판정: {PASS|FAIL}
- 결함: 총 {N}건 (Critical {C} / High {H} / Low {L})

---

(적대적 검증자 리포트 본문 그대로)

---

## 컴포넌트 표준 점검 (Step 2.5 — component-standard-checker)

(컴포넌트 표준 점검 리포트 본문 그대로 — 위반 표 + 정당한 예외 + 수정 제안 + PASS/FAIL.
 프론트 미존재로 Step 2.5를 건너뛰었으면 "⏭ 건너뜀 (TOBE 프론트 없음)" 으로 기재)

---

## 레이아웃 적합성 점검 (Step 2.5-bis — layout-conformance-checker)
(여기에 layout-conformance-checker의 위반표·판정을 저장. 정답지 없으면 "⏭ 정답지 없음".)

---

## SP 의미동치 점검 (Step 2.6-A — sp-equivalence-verifier)

(의미동치 결함 표 + 시그니처 대조표 + PASS/FAIL.
 SP 없는 페이지/DB 미연결로 건너뛰었으면 "⏭ 건너뜀 (SP 없음 또는 DB 미연결)" 으로 기재)

## SP 규칙 점검 (Step 2.6-B — sp-rules-checker)

(규칙 위반 표 + PASS/FAIL. scan.sh 담당 항목은 "중복 생략" 표시.
 SP 없는 페이지/DB 미연결로 건너뛰었으면 "⏭ 건너뜀" 으로 기재)
```

> `VERIFY_TIME`은 에이전트가 모르므로 오케스트레이터가 Bash `date`로 캡처한다.
> 머리말 `판정`은 **모든 점검을 종합**한다 — 적대적 검증·컴포넌트 표준·SP 의미동치·SP 규칙 중 하나라도 FAIL이면 전체 FAIL.

---

## Step 4 — 사용자 보고 + 다음 행동 (오케스트레이터 직접 실행)

검증자 리포트 요약을 사용자에게 출력하고, **자동 수정은 하지 않는다.** 아래를 안내한다:

- Critical/High 결함이 있으면 → 수정 후 재검증 권장. 수정을 원하면 사용자가 명시 요청.
- "확인 필요" 항목(SP 본문 미확보 등)은 사용자 판단/추가 조회가 필요함을 명시.
- 결과 리포트 경로: `{FIX_LOGS_ROOT}/{TOBE_ID}_VERIFY.md`

> **단독 호출에서 자동 수정을 금지하는 이유**: 검증은 결함 후보 생성기다. 일부는 허위양성이거나 SPEC↔ASIS↔구현
> 3자 불일치처럼 사람 판단이 필요하다. 사용자가 **검증만** 요청했는데 코드를 고치는 것은 요청 범위를 넘는다.
> 수정은 사용자 승인 후 별도 패스로 진행한다.
>
> ⚠️ **본류(Step 4.7)와 다르다**: `migrate-asis` 본류는 `config.md` 의 `VERIFY_AUTOFIX = true` 로
> **Triage → Fix → 독립 재검증**을 같은 실행에서 수행한다(2026-08-04 정책). 사용자가 매 페이지마다
> "수정해줘"를 반복 요청해야 했고, 그 요청이 없으면 결함이 방치됐기 때문이다.
> 단독 호출은 `autoFix` 를 전달하지 않으므로 코어 기본값 `false` 가 적용돼 종전대로 보고만 한다.

---

## 메인 흐름 연계

`migrate-asis` 본류에 **Step 4.7 — 본류 적대적 검증(자동)** 으로 배선돼 있다.
`config.md` 의 `VERIFY_AFTER_MIGRATE = true` 이면 매 마이그레이션 종료 후(Step 4.5 tracker 기록 직후)
이 verifier-core 가 1회 자동 실행되어 ASIS↔생성코드 동치를 본 실행 경로에서 검증한다.
본류는 추가로 `VERIFY_AUTOFIX = true` 면 **확정 결함을 자동 수정**한다(Triage 로 안전한 것만 선별 →
수정 → 독립 재검증자가 코드로 확인한 것만 해소 인정). 미수정 잔존분은 사유(`reasonCode`)와 함께
`{TOBE_ID}_VERIFY.md` 의 `## 미수정 잔존` 절에 남아 사람이 판단한다.
배선 근거: Phase 3 갭스캔은 SPEC 상대 채점이라 ASIS 누락·오변환·SP규칙 위반을 못 잡는 사각이 실증됨
(SIC009 §7-4 right join·컨트롤 오변환, SIB008 sosogCd↔sosog2 KI-040 — 둘 다 ✅ 완료 상태에서 confirmed High).

> 토큰 비용(페이지당 ~600k)이 부담되면 `VERIFY_AFTER_MIGRATE = false` 로 끄고
> 필요한 페이지만 **수동 호출**(`/migrate-asis-verifier {TOBE_ID}`)로 운영한다.
> 이 커맨드(수동)와 Step 4.7(자동)은 동일한 `verifier-core.js` 를 쓴다.

---

## 설계 근거 (요약)

- **fresh context 분리** — 생성자가 자기 결과를 자기가 승인하는 편향 제거 (OMC: never self-approve in same context).
- **ASIS 원본이 최종 기준** — SPEC도 ASIS를 오독할 수 있다(시범 SIB016 #1 사례). 비교 기준은 항상 ASIS 코드.
- **SP 본문까지 대조** — scan.sh·빌드·Playwright가 못 보는 DB 내부 로직(rowstate 분기·가드)을 mssql로 확인.
- **4대 결함 분류** — 누락/오변환/검증부재/규칙위반은 각각 다른 시점에 새므로 한 번에 점검.
