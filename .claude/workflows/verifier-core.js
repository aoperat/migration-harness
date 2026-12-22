export const meta = {
  name: 'verifier-core',
  description: 'migrate-asis 적대적 검증 코어 — 경로해석→5차원 병렬검증(schema강제)→결함 적대적 2차검증→코드 판정종합',
  phases: [
    { title: 'Resolve', detail: 'ASIS·TOBE 6파일·SP명 경로 해석 + DB 연결확인' },
    { title: 'Verify', detail: '적대적·컴포넌트·레이아웃·SP의미동치·SP규칙 병렬 검증' },
    { title: 'Confirm', detail: 'Critical/High 결함 적대적 2차검증 (허위양성 필터)' },
    { title: 'Triage', detail: '확정 결함을 자동수정 가능/불가로 분류 (autoFix 시)' },
    { title: 'Fix', detail: '자동수정 가능 결함 수정 → 해소·회귀 재검증 (autoFix 시, 1회)' },
  ],
}

// ⚠️ 동기화 주의: 이 스크립트는 .claude/commands/migrate-asis-verifier.md 의 산문 Step 1~3을
//    결정론적 코드로 옮긴 것이다. 산문 프롬프트가 갱신되면 이 파일도 함께 갱신한다 (병행 운영 기간 한정).
//
// args (메인 루프가 전달):
//   tobeId, asisId, subpage('MAIN'|'_NN'),
//   commandsRoot, tobeRoot, asis2024Root, asis2015Root, specsRoot, logsRoot, fixLogsRoot, dbPath,
//   adversarialVerify(boolean, 기본 false — 결함 적대적 2차검증 on/off), dryRun(boolean), verifyTime(선택),
//   skipLayout(boolean, 기본 false — 본류 Step 4.7처럼 코어가 이미 레이아웃 게이트(Step 3.4-bis)를
//              수행한 직후라면 true 로 전달해 layout 차원 중복 실행을 생략. 단독 /migrate-asis-verifier 는 미전달=실행)
//   autoFix(boolean, 기본 false — 확정 결함의 자동수정(Triage→Fix→Recheck) on/off.
//           **기본 false 유지 필수**: 단독 /migrate-asis-verifier 는 "검증은 결함 후보 생성기, 자동수정 금지" 원칙이다.
//           본류 Step 4.7 만 config VERIFY_AUTOFIX=true 를 받아 전달한다)
//   autoFixLow(boolean, 기본 true — Triage 가 'mechanical'(기계적·저위험)로 판정한 Low 도 수정 대상에 포함.
//              false 면 Critical/High 만 수정)

// args는 호출 방식에 따라 JSON 문자열로 도달할 수 있다 — 방어 파싱 (core.js 와 동일 원칙)
const A = typeof args === 'string' ? JSON.parse(args) : (args ?? {})
if (A.dryRun) return { status: 'dryrun', argsSeen: Object.keys(A).sort() }

const REQUIRED_ARGS = ['tobeId', 'asisId', 'subpage', 'commandsRoot', 'tobeRoot',
  'asis2024Root', 'asis2015Root', 'specsRoot', 'logsRoot', 'fixLogsRoot', 'dbPath']
const missingArgs = REQUIRED_ARGS.filter((k) => A[k] === undefined || A[k] === '')
if (missingArgs.length > 0) return { status: 'blocked', reason: 'ARGS_INVALID', missingArgs }

const adversarial = A.adversarialVerify === true
const autoFix = A.autoFix === true
const autoFixLow = A.autoFixLow !== false   // 기본 true — Triage 가 'mechanical' 로 판정한 Low 포함
const FIX_RETRIES = 1                       // 수정 루프 횟수 (코드 상수 — LLM 재해석 불가)
const SPEC_PATH = `${A.specsRoot}/${A.tobeId}_SPEC.md`
const SCAN_LOG = `${A.logsRoot}/${A.tobeId}_SCAN.log`

// ── 진행 표시 유틸 (core.js 와 동일 패턴 — 모든 label 에 페이지ID 접두) ──
const PG = A.tobeId
const L = (s) => `${PG}·${s}`

// ── 실시간 진행상황 파일 (GC-021) — migrate-asis-core.js 와 동일 규약 ──
const STATUS_PATH = `${A.logsRoot}/${A.tobeId}_STATUS.md`.replace(/\\/g, '/')
const prog = (name) => `

[진행기록 — 필수] 이 작업의 시작·완료를 진행상황 파일에 남긴다 (타임라인 append 전용 — 다른 내용 작성 금지.
진행기록 echo 는 "파일 수정 금지" 제약의 예외다 — 소스/산출물 수정이 아니다):
· 첫 행동으로 Bash 1회:   echo "- [$(date '+%H:%M')] ▶ ${name} 시작" >> "${STATUS_PATH}"
· 최종 보고 직전 Bash 1회: echo "- [$(date '+%H:%M')] ✔ ${name} 완료" >> "${STATUS_PATH}"`
log(`■ ${PG} ← ASIS ${A.asisId} 적대적 검증 시작 (resolve→verify→${adversarial ? 'confirm' : 'verdict'}${autoFix ? '→triage→fix' : ''})`)

// ───────────────────────── 출력 schema ─────────────────────────

// 경로 해석 결과 — 검증 대상의 ASIS·TOBE 6파일·SP명·DB상태
const RESOLVE = {
  type: 'object',
  required: ['specFound', 'asisFile', 'submodule', 'tobeFilesFound', 'spNames', 'dbOk',
    'tsxPath', 'tsInterfacePath', 'dtoPath', 'repositoryPath', 'servicePath', 'controllerPath', 'note', 'backendSkip',
    'reusedSpNames', 'spSnapshot'],
  properties: {
    specFound: { type: 'boolean', description: 'SPEC 파일 존재 여부' },
    backendSkip: { type: 'boolean', description: "SPEC에 '## 백엔드 생성 여부: 생략 (출력전용)' 이 있으면 true (grep -q). SPEC 없거나 해당 문구 없으면 false. true인 경우 생략 대상은 Dto/Repository/Service/Controller **4파일뿐**이다 — TS interface(.ts)와 TSX 페이지는 backendSkip 여부와 무관하게 항상 생성 대상이므로 반드시 둘 다 찾아 tobeFilesFound에 반영한다. false인 경우 6파일 전부(TS interface·TSX·Dto·Repository·Service·Controller)가 생성 대상이며 부재는 TOBE_MISSING(미보유) 판정 대상" },
    asisFile: { type: 'string', description: 'ASIS .aspx 전체 경로 (.aspx 포함). 못 찾으면 빈 문자열' },
    submodule: { type: 'string', description: 'SubModule 폴더(A/B/C/F 등). 추출 실패 시 빈 문자열' },
    tsxPath: { type: 'string', description: 'TOBE TSX 페이지 경로. 없으면 빈 문자열' },
    tsInterfacePath: { type: 'string', description: 'TOBE TS interface 경로. 없으면 빈 문자열' },
    dtoPath: { type: 'string', description: 'TOBE DTO 경로. 없으면 빈 문자열' },
    repositoryPath: { type: 'string', description: 'TOBE Repository 경로. 없으면 빈 문자열' },
    servicePath: { type: 'string', description: 'TOBE Service 경로. 없으면 빈 문자열' },
    controllerPath: { type: 'string', description: 'TOBE Controller 경로. 없으면 빈 문자열' },
    tobeFilesFound: { type: 'integer', description: '실제 존재가 확인된 TOBE 6파일 중 개수 (0~6)' },
    spNames: { type: 'array', items: { type: 'string' }, description: 'SPEC 확정 TOBE SP명 전체 목록 (동적세그먼트 전개). 없으면 빈 배열' },
    dbOk: { type: 'boolean', description: 'mssql DB 연결 확인 성공 여부' },
    // GC-026 — 재사용 SP 불가침: 보호 대상을 에이전트 추정이 아니라 Resolve 단계에서 한 번만 확정한다
    reusedSpNames: {
      type: 'array', items: { type: 'string' },
      description: 'spNames 중 **재사용 SP**(이번 마이그레이션 소유가 아님 → ALTER 절대 금지). 판정은 절차 7 의 (a)(b)(c) 중 하나라도 해당하면 재사용. 판정 불가·DB 미연결이면 보수적으로 **전부** 재사용으로 넣는다',
    },
    spSnapshot: {
      type: 'array',
      description: 'spNames 전체의 sys.procedures modify_date 스냅샷 (사후 보호 게이트 비교용). DB 미연결이면 빈 배열',
      items: { type: 'object', required: ['name', 'modifyDate'], properties: { name: { type: 'string' }, modifyDate: { type: 'string', description: 'CONVERT(varchar(23), modify_date, 121)' } } },
    },
    note: { type: 'string', description: '특이사항/폴백 경로/못 찾은 파일. 없으면 빈 문자열' },
  },
}

// 차원별 검증 결과 — core.js GATE schema 를 일반화 (모든 검증자가 이 구조로 회수됨 → M2 출력계약 schema 강제)
const FINDINGS = {
  type: 'object',
  required: ['verdict', 'critical', 'high', 'low', 'summary', 'findings'],
  properties: {
    verdict: { type: 'string', enum: ['PASS', 'FAIL'] },
    critical: { type: 'integer' },
    high: { type: 'integer' },
    low: { type: 'integer' },
    summary: { type: 'string', description: '첫 줄 요약 (총 N건 / Critical·High·Low 분포)' },
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['category', 'severity', 'title', 'detail', 'evidence'],
        properties: {
          category: { type: 'string', description: '누락/오변환/검증부재/규칙위반/순서위반/표준위반/SP오지목 등' },
          severity: { type: 'string', enum: ['Critical', 'High', 'Low'] },
          title: { type: 'string' },
          asisLoc: { type: 'string', description: 'ASIS 위치(파일·줄·SP). 해당없으면 빈 문자열' },
          tobeLoc: { type: 'string', description: 'TOBE 위치(파일·줄·SP). 해당없으면 빈 문자열' },
          detail: { type: 'string', description: '결함 내용' },
          evidence: { type: 'string', description: 'ASIS↔TOBE 코드/SQL 인용 근거. "느낌" 금지' },
        },
      },
    },
  },
}

// 적대적 2차검증 판정 — 결함이 진짜인지 반증
const VERDICT = {
  type: 'object',
  required: ['real', 'reason'],
  properties: {
    real: { type: 'boolean', description: '결함이 진짜면 true, 허위양성이면 false' },
    confidence: { type: 'string', enum: ['low', 'medium', 'high'] },
    reason: { type: 'string', description: '판단 근거 (반증 시도 결과)' },
  },
}

// ───────────────────────── Phase 1 — 경로 해석 ─────────────────────────

phase('Resolve')
log(`▶ [1/3] Resolve · ${PG} — ASIS·TOBE 6파일·SP명 경로 해석`)

const resolvePrompt = `검증 대상 경로 해석 에이전트다. 읽기 전용 — 파일을 수정하지 마라.

목표: 아래 입력으로 ASIS 원본·TOBE 6파일·확정 SP명·DB연결을 해석해 StructuredOutput 으로 보고한다.

입력:
  TOBE_ID: ${A.tobeId}
  ASIS_ID: ${A.asisId}
  SUBPAGE: ${A.subpage}
  SPEC: ${SPEC_PATH}
  TOBE_ROOT: ${A.tobeRoot}
  ASIS_2024_ROOT: ${A.asis2024Root}   (우선 탐색)
  ASIS_2015_ROOT: ${A.asis2015Root}   (2024에 없으면 fallback)
  DB_PATH(sqlite tracker): ${A.dbPath}

절차:
1. SPEC 존재 확인. 있으면 \`## 글로벌 설정\`에서 ASIS 파일 위치·SubModule·TOBE 백엔드/프론트 루트를 읽고,
   \`### SP 목록\`/\`### 확정 TOBE SP명 전체 목록\`에서 TOBE SP명을 수집한다(term_gb 등 동적세그먼트는 실제 이름 전체로 전개).
   SPEC이 없으면 specFound=false 로 두고, tracker(sqlite3 ${A.dbPath} "SELECT asis_id,submodule FROM tracker WHERE tobe_id='${A.tobeId}'")로 보충한다.
2. ASIS .aspx 를 ASIS_2024_ROOT → ASIS_2015_ROOT 순으로 Glob/find 해 전체 경로를 확정한다(asisFile, .aspx 포함).
3. TOBE 6파일을 find/Glob 으로 찾아 각 경로를 채운다(tsx·ts interface·dto·repository·service·controller). **TS interface(.ts)와 TSX 페이지는 backendSkip 여부와 무관하게 반드시 개별적으로 찾는다** — backendSkip=true라도 프론트엔드 2파일은 항상 생성 대상이므로 "백엔드 생략 페이지니 프론트도 안 찾아도 된다"고 넘겨짚지 않는다. 존재 확인된 개수를 tobeFilesFound 로(0~6, TS interface·TSX 각각 1개씩 카운트).
4. mssql 로 'SELECT 1' 을 시도해 dbOk 를 판정한다(deferred 도구면 ToolSearch select:mcp__mssql__execute_sql 로 먼저 로드).
5. SPEC이 있으면 \`grep -q "^## 백엔드 생성 여부: 생략" ${SPEC_PATH}\` 로 backendSkip 을 판정한다(출력전용 페이지 — **백엔드 Dto/Repository/Service/Controller 4파일만** 원래 없는 것이 정상이며, TS interface·TSX는 여전히 존재해야 함). SPEC 없거나 매칭 없으면 backendSkip=false.
6. 못 찾은 파일·폴백·특이사항은 note 에 적는다.
7. **재사용 SP 판정 (GC-026 — 이 단계에서 한 번만 확정, 이후 에이전트는 추정하지 않는다)**
   spNames 각각에 대해 아래 중 하나라도 해당하면 reusedSpNames 에 넣는다:
   (a) 다른 화면이 호출 — Grep -l "SP명" ${A.tobeRoot} --glob "**/*Repository*.cs" 결과에 ${A.tobeId}* 가 아닌 파일이 있음
   (b) SPEC 이 재사용으로 명시 — SPEC 의 그 SP 행/절에 "재사용|기존 SP|신규 생성 금지|이미 DB에 존재|호출만" 이 있음
   (c) 이번 마이그레이션 이전 생성 — sys.procedures.create_date 가 tracker 의 이 페이지 created_at
       (sqlite3 ${A.dbPath} "SELECT created_at FROM tracker WHERE tobe_id='${A.tobeId}'") 보다 **1일 이상 이전**
   dbOk 면 SELECT name, CONVERT(varchar(23), create_date, 121) AS create_date, CONVERT(varchar(23), modify_date, 121) AS modify_date
   FROM sys.procedures WHERE name IN (N'...') 한 번으로 (c) 판정과 spSnapshot 을 함께 채운다.
   DB 미연결·판정 불가면 **보수적으로 spNames 전부**를 reusedSpNames 에 넣는다(보호가 기본).

StructuredOutput 으로만 보고한다(설명 산문 불필요).${prog('Step4.7 — 검증 경로해석')}`

const r = await agent(resolvePrompt, { label: L('resolve'), phase: 'Resolve', agentType: 'general-purpose', model: 'sonnet', schema: RESOLVE })
if (r === null) {
  return { status: 'blocked', reason: 'RESOLVE_FAILED' }
}
// TOBE 산출물이 이 PC에 거의 없으면 검증 의미 없음 (verifier.md:109 동치 — 다른 담당자 작업분).
// backendSkip(출력전용, phase1/quick-ref.md 참조) 페이지는 원래 프론트 2개뿐이 정상이므로 임계값을 낮춘다.
const MIN_FILES = r.backendSkip ? 2 : 3
if (r.tobeFilesFound < MIN_FILES) {
  return { status: 'blocked', reason: 'TOBE_MISSING', tobeFilesFound: r.tobeFilesFound, note: r.note }
}
const hasFront = r.tsxPath !== ''
const hasSP = Array.isArray(r.spNames) && r.spNames.length > 0 && r.dbOk
// GC-026 — 재사용 SP 보호 목록 (Resolve 가 확정). 이후 Triage/Fix 는 이 목록을 추정 없이 그대로 쓴다.
const reusedSpNames = Array.isArray(r.reusedSpNames) ? r.reusedSpNames : []
const spSnapshot = Array.isArray(r.spSnapshot) ? r.spSnapshot : []
const isReusedSp = (text) => reusedSpNames.some((n) => n && String(text || '').includes(n))
log(`· 해석 완료 — TOBE ${r.tobeFilesFound}/6파일${hasFront ? ', 프론트있음' : ', 프론트없음'}, SP ${r.spNames.length}건${reusedSpNames.length ? ` (재사용 보호 ${reusedSpNames.length}건)` : ''}${r.dbOk ? '' : ', DB미연결'}${r.specFound ? '' : ', SPEC없음'}`)

// ───────────────────────── Phase 2 — 5차원 병렬 검증 ─────────────────────────

phase('Verify')

// 공통 ASIS/TOBE 경로 블록 (프롬프트 주입용)
const ctx = `검증 대상: ${A.tobeId} (ASIS ${A.asisId}, SUBPAGE ${A.subpage})
ASIS 원본(정답 기준): ${r.asisFile} / ${r.asisFile}.cs / ${r.asisFile}.designer.cs
TOBE 프론트: ${r.tsxPath || '(없음)'} , ${r.tsInterfacePath || '(없음)'}
TOBE 백엔드: ${r.dtoPath || '(없음)'} , ${r.repositoryPath || '(없음)'} , ${r.servicePath || '(없음)'} , ${r.controllerPath || '(없음)'}
SPEC: ${r.specFound ? SPEC_PATH : '(없음 — ASIS 원본만 기준)'}
규칙: ${A.commandsRoot}/refs/known-issues.md , sp-creation-rules.md , sp-content-rules.md , column-naming-map.md
  ⚠️ known-issues.md 는 126KB 대용량 — 통독(전체 Read) 금지. 의심 항목의 키워드로 Grep 하거나
  sqlite3 "${A.dbPath}" "SELECT ki_no,title,prevention_rule FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'" 로만 조회한다.
DB_PATH(sqlite): ${A.dbPath}
TOBE SP명: ${r.spNames.join(', ') || '(없음)'}
재사용 SP(GC-026 보호 — 어떤 이유로도 ALTER 금지, 헤더·주석·포맷·set nocount on 등 "로직 변경 없음" 정비 포함): ${reusedSpNames.join(', ') || '(없음)'}`

// ── 차원 정의 (조건부 활성) ──
// adv: 적대적 ASIS 동치 — 전용 에이전트 없음 → general-purpose+opus 에 풀 프롬프트 (verifier.md:148 폴백 규칙)
const advPrompt = `너는 ASIS(ASP.NET WebForms) → TOBE(React + .NET Core SP) 마이그레이션 산출물의 적대적 검증자다.
임무는 "통과시키는 것"이 아니라 결함을 찾아내는 것이다. 이미 "완료"된 산출물이므로 표면은 멀쩡하다 — 의심하라.

${ctx}

mcp__mssql__execute_sql 는 deferred 도구다. 필요 시 ToolSearch select:mcp__mssql__execute_sql 로 먼저 로드한다.

절차: ① ASIS .aspx + .aspx.cs 전체 기능 인벤토리(컨트롤·그리드·버튼·폼·SP호출·파라미터·rowstate분기·valCheck·이벤트·초기자동조회) 작성
② TOBE 6파일 정독 ③ ASIS SP↔TOBE SP 본문 의미 동치 대조(mssql 직접 조회) ④ ASIS 인벤토리 각 항목이 TOBE에 존재·정확변환됐는지 1:1 대조.
⑤ 공통 수정사항 점검(전 페이지 공통 — 화면 종류 무관 매번 확인):
   (a) 학기(haggi)=DDLCommCdCtrl(P3=E82) 드롭다운인가(TextCtrl/SelectCtrl이면 위반)
   (b) 소속검색은 공통 SosogSearch 컴포넌트 배선 + ASIS와 소속 데이터 동치인가(자체구현·다른팝업이면 오변환)
   (c) 그리드/입력폼 상단 서브 타이틀(영역 제목)이 ASIS에 있는데 TOBE에 누락됐나
   (d) 상세→목록 복귀 시 직전 검색조건 유지+자동 재조회되나(빈 목록 복귀·조건 소실이면 누락)
   (e) 학년도(yy)=DxDateCtrl displayFormat="yyyy"+calendarOptions decade 인가(풀 캘린더/TextCtrl이면 위반, decade 누락은 Critical KI-042)
   (f) 권한·사용자조건 분기(GC-033): ASIS .aspx.cs 의 COMMCookies.APP_*·IsAdmin·IsYesanAdmin 분기마다 TOBE 가 같은 조건으로
       같은 컨트롤을 숨김/비활성/범위제한하는가. 필드 세그먼트 대조 필수 — APP_EobmuBuCd→user.hagbu2, APP_EobmuSosogCd→user.sosog2,
       APP_EobmuCheoCd→user.daehag2. user.eobmuSosog(합본 문자열)를 코드와 비교하면 조건이 항상 false → Critical.
       세그먼트 오선택(예: ASIS EobmuBuCd 인데 TOBE sosog2)·분기 누락(권한 버튼이 전원 노출)은 High 이상.
       (taa005m 미등록·taa151m 버튼권한 미부여는 위 "검증 범위" 규정대로 보고하지 않는다 — 이 항목은 코드 안의 조건 분기만 본다)
4대 분류: [누락]/[오변환]/[검증부재]/[규칙위반]. 심각도: Critical(동작불가·데이터손실·crash)/High(일부누락·오작동)/Low(스타일·관행).
근거는 ASIS 코드 ↔ TOBE 코드 인용으로. 추측 금지 — 확신 없으면 detail 에 "확인 필요"로 표시.
ASIS 가 최종 기준 — SPEC 도 ASIS 를 오독할 수 있다.

⚠️ **검증 범위 — 파이프라인 미수행 단계는 결함이 아니다(필수 준수)**
이 검증은 **산출물(코드·SP·SPEC) 자체의 결함**만 대상으로 한다. 너는 파이프라인 **중간**에서 호출됐고,
빌드(Step 5)·프로그램 등록(Step 6)·Playwright(Step 7)는 **아직 실행되지 않았거나 설정상 꺼져 있다.**
따라서 아래는 **findings 로 보고하지 마라** — 보고하면 허위 Critical 이 되어 자동수정 루프를 오염시킨다:
  · tracker 의 build/playwright/register 컬럼이 '⏭' 인 것
  · taa005m 에 ${A.tobeId} 행이 없는 것(= 프로그램 미등록), 메뉴 도달 불가, 버튼권한 미부여
  · dotnet build 미수행 / Playwright 미검증 / 화면 실동작 미확인
단, **후속 Step 이 잘못 실행되는 것을 막는 사실**은 반드시 보고하되 category 를 정확히 \`후속입력\` 으로,
severity 를 **Low** 로 두고 detail 에 **권고값을 명시**한다(자동수정 대상이 아니라 후속 Step 의 입력으로 전달됨):
  예) "Step 6 등록 코드체계: 형제 페이지 실등록값이 S/O/A 이므로 SPEC 이 유보한 B/I/A 대신 S/O/A 사용 권고"
  예) "Step 6 url: 형제 행이 '/SCFF/TPRO/A/' 이므로 동일 패턴 사용(프로그램ID 미포함 — KI-003)"
  ※ 출력 ReportName 이 ASIS 리포트명(TOBE_ID 형식 \`{TOBE_ID}P\`/\`P_NN\` 아님, 예 \`KEF04S_\${printGb}\`)이면 "Step 7 확인"·후속입력으로 넘기지 말고 [규칙위반] High 로 보고한다(GC-065 — 리포트 서버에 없어 출력이 열리지 않음).

StructuredOutput(FINDINGS)으로만 보고한다.${prog('Step4.7 — 적대검증(ASIS 동치)')}`

const compPrompt = `${ctx}

대상 TSX 의 코드베이스 컴포넌트 표준 준수를 점검하라(scan.sh 가 못 잡는 맥락 위반: 컨트롤 종류·크기(width)·레이아웃·import 경로·prop 타입정합).
같은 폴더(${r.tsxPath ? r.tsxPath.replace(/[^/\\]+$/, '') : ''})의 동작 중인 페이지 2~3개를 참조 표준으로 1:1 코드 인용 대조하라.
정당한 예외(term_gb 분기 동적목록 등)는 findings 에서 제외하거나 Low 로. scan 로그: ${SCAN_LOG}. ASIS 동치는 보지 마라. StructuredOutput(FINDINGS).${prog('Step4.7 — 컴포넌트 표준검증')}`

const layoutPrompt = `${r.specFound ? `SPEC(${SPEC_PATH})의 \`## 레이아웃 정답지\` TOBE 칸과 TOBE TSX(${r.tsxPath})의 컴포넌트 순서를 1:1 대조해
순서 위반(순서뒤바뀜·누락·영역간이동)만 findings 로 보고하라. 정답지 없으면 verdict=PASS, summary="정답지 없음".` : `SPEC 이 없어 레이아웃 정답지 대조 불가 — verdict=PASS, summary="SPEC/정답지 없음".`}
이름 철자·dataField·prop 세부값은 보지 마라(순서·위치 전담). StructuredOutput(FINDINGS).${prog('Step4.7 — 레이아웃 검증')}`

const spequivPrompt = `${ctx}

위 TOBE SP 본문을 mcp__mssql__execute_sql 로 직접 조회해 ASIS SP(또는 ASIS .aspx.cs 인라인 SQL)와 의미 동치를 줄 단위 대조하라:
@rowstate 분기·가드(EXISTS/RAISERROR)·파라미터 매핑·WHERE/ORDER BY·CSV파싱·INSERT컬럼셋·결과컬럼셋·표시CASE.
Repository(${r.repositoryPath}) ParamVal 키 ↔ SP 파라미터 이름·개수 일치, DB 존재도 검증. 규칙 준수는 보지 마라(sp-rules 담당).
기존 운영 SP 는 보호 대상 — 의도적 차이 가능성은 detail 에 명시하고 확신 없으면 Low. StructuredOutput(FINDINGS).${prog('Step4.7 — SP 의미동치 검증')}`

const sprulesPrompt = `${ctx}

위 TOBE SP 가 sp-creation-rules·sp-content-rules 를 따르는지 점검하라. scan.sh(${SCAN_LOG})가 정규식으로 1차 차단하는 항목
(임시테이블·SF잔존·alias한글·스키마누락·키워드)은 scan 로그 신뢰하고 중복 생략. 정규식으로 못 잡는 맥락 규칙에 집중:
명명 6세그먼트 적정성·기능어·@rowstate 분기수 판단·인덱싱·조회삭제분리/저장유지·JOIN·CASE 포맷·페이징·@id/@ip 자동주입.
의미 동치는 보지 마라(sp-equivalence 담당). 기존 운영 SP 는 심각도 낮춰 권고. StructuredOutput(FINDINGS).${prog('Step4.7 — SP 규칙검증')}`

const DIMS = [
  { key: 'adv', label: 'verify-adversarial', prompt: advPrompt, agentType: 'general-purpose', model: 'opus', active: true },
  { key: 'comp', label: 'verify-component', prompt: compPrompt, agentType: 'component-standard-checker', active: hasFront },
  // skipLayout=true(본류 Step 4.7)면 비활성 — 코어 Step 3.4-bis(layout-check→fix→recheck)가 방금 수행한 검증의 중복
  { key: 'layout', label: 'verify-layout', prompt: layoutPrompt, agentType: 'layout-conformance-checker', active: hasFront && A.skipLayout !== true },
  { key: 'spequiv', label: 'verify-sp-equivalence', prompt: spequivPrompt, agentType: 'sp-equivalence-verifier', active: hasSP },
  { key: 'sprules', label: 'verify-sp-rules', prompt: sprulesPrompt, agentType: 'sp-rules-checker', active: hasSP },
]
const activeDims = DIMS.filter((d) => d.active)
const skipped = DIMS.filter((d) => !d.active).map((d) => d.key)
log(`▶ [2/3] Verify · ${PG} — ${activeDims.length}차원 병렬 (${activeDims.map((d) => d.key).join('·')})${skipped.length ? ` · 건너뜀 ${skipped.join('·')}` : ''}`)

// 결함 적대적 2차검증 (Critical/High 한정 — 허위양성 필터). adversarial=false 면 그대로 통과.
const refutePrompt = (f, dimKey) => `너는 마이그레이션 검증 결함의 적대적 재검증자다. 아래 결함을 **반증하라**.
기본값은 의심 — 기존 운영 SP 의도된 차이·SPEC↔ASIS↔구현 3자 불일치·기준 오지목 등 허위양성 가능성을 우선 검토한다.
ASIS 원본·SP 본문(mssql)을 직접 확인해 결함이 실제로 기능에 영향을 주는지 검증한다. 확신 없으면 real=true(보수적으로 살림).

검증 대상: ${A.tobeId} / ASIS ${A.asisId}
ASIS: ${r.asisFile}(.cs) / DB_PATH: ${A.dbPath} / 차원: ${dimKey}
결함: [${f.severity}] ${f.title}
내용: ${f.detail}
근거: ${f.evidence}

StructuredOutput(VERDICT: real·confidence·reason)으로만 보고한다.`

const runDim = (d) => agent(d.prompt, { label: L(d.label), phase: 'Verify', agentType: d.agentType, model: d.model, schema: FINDINGS })

const confirmFindings = async (res, dim) => {
  if (res === null) return { dim: dim.key, verdict: 'ERROR', summary: '에이전트 응답 없음(死)', findings: [] }
  const fs = Array.isArray(res.findings) ? res.findings : []
  if (!adversarial) {
    return { dim: dim.key, verdict: res.verdict, summary: res.summary, findings: fs.map((f) => ({ ...f, real: true })) }
  }
  // 진행 그룹은 각 agent 의 opts.phase:'Confirm' 으로 지정한다 (pipeline 스테이지 내부 전역 phase() 는 경합 위험 — 호출 안 함)
  const hi = fs.filter((f) => f.severity !== 'Low')
  const lows = fs.filter((f) => f.severity === 'Low').map((f) => ({ ...f, real: true }))
  const checked = await parallel(hi.map((f) => () =>
    agent(refutePrompt(f, dim.key), { label: L(`refute-${dim.key}`), phase: 'Confirm', schema: VERDICT })
      .then((v) => ({ ...f, real: v ? v.real : true, refuteReason: v ? v.reason : '재검증 死 — 보수적 유지' }))
  ))
  return { dim: dim.key, verdict: res.verdict, summary: res.summary, findings: [...checked.filter(Boolean), ...lows] }
}

// pipeline: 차원별로 검증→2차검증을 독립 진행 (배리어 없음 — 한 차원 끝나는 즉시 확정 단계로)
const dimResults = (await pipeline(activeDims, runDim, (res, dim) => confirmFindings(res, dim))).filter(Boolean)

// ───────────────────────── 판정 종합 (코드 — 사람/LLM 합산 제거) ─────────────────────────

const confirmedFindings = dimResults.flatMap((dr) => (dr.findings || []).map((f) => ({ ...f, dim: dr.dim })).filter((f) => f.real !== false))
const dropped = dimResults.flatMap((dr) => (dr.findings || []).filter((f) => f.real === false)).length
const deadDims = dimResults.filter((dr) => dr.verdict === 'ERROR').map((dr) => dr.dim)

// 판정은 "미해소(outcome!=='fixed') 결함"만으로 계산한다 — Fix 페이즈 후 재호출해 갱신
const tally = (list) => {
  const live = list.filter((f) => f.outcome !== 'fixed')
  const c = live.filter((f) => f.severity === 'Critical').length
  const h = live.filter((f) => f.severity === 'High').length
  const l = live.filter((f) => f.severity === 'Low').length
  return { critical: c, high: h, low: l, verdict: (c + h > 0 || deadDims.length > 0) ? 'FAIL' : 'PASS' }
}
let t = tally(confirmedFindings)

log(`✅ [3/3] 검증 완료 · ${PG} — 판정 ${t.verdict} (Critical ${t.critical} / High ${t.high} / Low ${t.low})${dropped ? `, 허위양성 ${dropped}건 제거` : ''}${deadDims.length ? `, 死차원 ${deadDims.join('·')}` : ''}`)

// ───────────────────────── Phase 3 — Triage → Fix → Recheck (autoFix 시만) ─────────────────────────
//
// 왜 검증 코어 안에 두는가: 수정도 재검증도 **fresh subagent** 라 "생성=검증" 함정이 아니다.
// 오히려 여기 두어야 "수정 후 재검증 1회"가 코드 상수로 고정되어 LLM 재해석이 불가능해진다
// (verify-fix-core.js 의 scan/LSP 루프와 동일 원칙). autoFix=false 면 이 블록 전체가 no-op.

const TRIAGE = {
  type: 'object',
  required: ['items'],
  properties: {
    items: {
      type: 'array',
      description: '입력 결함 목록과 **같은 개수·같은 index** 로 1:1 대응해야 한다',
      items: {
        type: 'object',
        required: ['index', 'fixable', 'reasonCode', 'reason'],
        properties: {
          index: { type: 'integer', description: '입력 결함의 0-기반 index' },
          fixable: { type: 'boolean', description: '이 실행에서 자동 수정해도 안전하면 true' },
          reasonCode: {
            type: 'string',
            enum: ['artifact', 'mechanical', 'business', 'protected', 'pipeline', 'not-a-defect', 'ambiguous'],
            description: 'artifact=산출물 코드 결함(수정 대상) / mechanical=기계적·저위험 Low(문자열·상수·표기) / business=업무 판단 필요 / protected=기배포 운영 SP 본문·공유 부모 파일 등 보호 대상 / pipeline=후속 Step 입력(빌드·등록·PW) / not-a-defect=차이 기록용·규칙 준수 결과 / ambiguous=근거 불충분',
          },
          reason: { type: 'string', description: '판정 근거 한두 줄' },
          targetFiles: { type: 'array', items: { type: 'string' }, description: '수정해야 할 파일 전체경로. fixable=false 면 빈 배열' },
          fixHint: { type: 'string', description: 'fixable=true 일 때 구체적 수정 지시(무엇을 무엇으로). 아니면 빈 문자열' },
        },
      },
    },
  },
}

const FIXRES = {
  type: 'object',
  required: ['fixedTitles', 'failedTitles', 'filesChanged', 'summary'],
  properties: {
    fixedTitles: { type: 'array', items: { type: 'string' }, description: '실제로 수정을 적용한 결함 title' },
    failedTitles: { type: 'array', items: { type: 'string' }, description: '손대지 못한 결함 title(사유는 summary 에)' },
    filesChanged: { type: 'array', items: { type: 'string' }, description: '변경한 파일 전체경로' },
    summary: { type: 'string', description: '무엇을 어떻게 고쳤는지 요약 + 못 고친 사유' },
  },
}

const RECHECK = {
  type: 'object',
  required: ['resolvedTitles', 'unresolvedTitles', 'regressions', 'summary'],
  properties: {
    resolvedTitles: { type: 'array', items: { type: 'string' }, description: '코드 확인 결과 실제로 해소된 결함 title' },
    unresolvedTitles: { type: 'array', items: { type: 'string' }, description: '여전히 남아 있는 결함 title' },
    regressions: { type: 'array', items: { type: 'string' }, description: '수정이 새로 만든 문제(회귀). 없으면 빈 배열' },
    summary: { type: 'string' },
  },
}

const FIXABLE_CODES = new Set(['artifact', 'mechanical'])   // 이 reasonCode 만 실제 수정 대상
let triaged = []          // [{finding, fixable, reasonCode, reason, ...}]
let fixRounds = []        // [{fixed[], failed[], filesChanged[], resolved[], unresolved[], regressions[]}]

if (autoFix && confirmedFindings.length > 0) {
  phase('Triage')
  log(`▶ [4/5] Triage · ${PG} — 확정 결함 ${confirmedFindings.length}건 자동수정 가능여부 분류`)

  const listForTriage = confirmedFindings.map((f, i) =>
    `[${i}] (${f.severity}/${f.category}/${f.dim}) ${f.title}\n    detail: ${f.detail}\n    근거: ${f.evidence}\n    위치: ASIS ${f.asisLoc || '-'} → TOBE ${f.tobeLoc || '-'}`
  ).join('\n')

  const triagePrompt = `너는 마이그레이션 검증 결함의 **수정 가능성 분류자**다. 읽기 전용 — 파일을 수정하지 마라.
아래 확정 결함들을 "이번 자동수정 패스에서 손대도 안전한가"로 분류한다.

${ctx}

결함 목록 (총 ${confirmedFindings.length}건):
${listForTriage}

판정 기준:
· **fixable=true** — 수정 범위가 ${A.tobeId} 산출물에 한정되고, ASIS 원본이라는 명확한 정답이 있어 업무 판단이 필요 없는 것.
    - reasonCode='artifact' : Critical/High 산출물 결함(누락 기능·오변환·잘못된 파라미터·규칙 위반).
      대상 범위 = TSX/TS/Dto/Repository/Service/Controller **+ 아래 두 가지도 포함한다**:
        · **이번 마이그레이션이 신규 생성한 SP** — 위 "재사용 SP" 목록에 **없는** SP 본문은 수정 대상이다.
          판별은 Resolve 가 이미 끝냈다(GC-026) — 다시 추정하지 말고 목록만 본다.
          **목록에 없는 신규 SP 를 'protected' 로 밀어내지 마라** — 그러면 SP 결함이 영원히 방치된다.
          반대로 **목록에 있는 재사용 SP 본문은 severity·내용 무관 무조건 fixable=false, reasonCode='protected'** 다.
          헤더 주석 정비·set nocount on·포맷 정리처럼 "로직 변경 없음"이라도 예외 없다(수령팀 요청 2026-08-25).
          재사용 SP 의 ASIS 동치 결함은 business 로 두고 reason 에 "{원본}_수정본 신규 생성 또는 사람 수정" 을 적는다(GC-063 — 새 _NN 번호 금지).
        · **SPEC 문서의 stale·자기모순 문구** — 이미 해소된 유보("Step 6에서 재확인 필요" 등), 실제 적용 내역과 어긋난
          금지 문구 등. SPEC 은 다음 실행·후속 verifier 의 입력이라 stale 하면 허위양성을 재생산한다.
          단 **업무 내용·설계 판단을 바꾸는 SPEC 수정은 business** 로 분류한다(문구 정합화만 artifact).
    - reasonCode='mechanical': Low 중 **기계적·저위험**인 것 — 문자열/표기 통일, 상수값 정정, 오타 등.
      "고쳐도 다른 동작에 영향이 없음"이 자명한 것만.
      ⚠️ **ASIS 에 없다는 이유만으로 제거 대상이라 판단하지 마라.** 코드베이스 규칙이 요구해서 추가된 항목
      (예: TextCtrl maxLength — controls.md 가 필수 지정, scan.sh 가 누락을 FAIL 처리)은 규칙 준수의 결과이므로
      'not-a-defect' 다. 제거하면 scan 이 다시 FAIL 난다. 판단 전 ${A.commandsRoot}/phase2b/rules/ 와 scan 규칙을 확인하라.
· **fixable=false** — 아래 중 하나라도 해당하면 반드시 false:
    - reasonCode='business'    : 업무 확인이 필요한 것(감사 컬럼 값 소스 변경, 데이터 소급 영향, ASIS 자체 버그 추정 등)
    - reasonCode='protected'   : **재사용 SP 본문**(위 목록 — Resolve 확정, 추정 금지),
                                 공유 부모/탭 호스트 파일, 공통 컴포넌트(packages/ui), 다른 화면 파일
                                 — 이 페이지 밖으로 파급되는 모든 것. 파급 여부는 Grep 으로 **확인**하고 적어라(추정 금지).
    - reasonCode='pipeline'    : 빌드·프로그램 등록·Playwright 등 **후속 Step 의 입력**(코드 수정 대상 아님)
    - reasonCode='not-a-defect': "결함 아님, 차이 기록용" / 규칙 준수의 결과 / 가드 강화 방향
    - reasonCode='ambiguous'   : 근거가 불충분해 무엇으로 고쳐야 할지 확정할 수 없는 것
${autoFixLow ? '' : '\n· 이번 실행은 autoFixLow=false 다 — severity=Low 는 무조건 fixable=false 로 두고 reasonCode 는 실제 성격대로 채운다.\n'}
· 애매하면 **false**(보수적). 자동수정은 되돌리기 비용이 있고, 놓친 건은 사람이 보고서로 본다.
· fixable=true 면 targetFiles(전체경로)와 fixHint("X를 Y로")를 반드시 채운다. ASIS 원본을 직접 열어 정답값을 확인하고 적어라.

입력 결함 **${confirmedFindings.length}건 전부**에 대해 index 0..${confirmedFindings.length - 1} 를 빠짐없이 판정해 StructuredOutput(TRIAGE)으로만 보고한다.${prog('Step4.7 — 결함 Triage')}`

  const tr = await agent(triagePrompt, { label: L('triage'), phase: 'Triage', agentType: 'general-purpose', model: 'opus', schema: TRIAGE })
  if (tr === null) {
    log(`⚠ Triage 에이전트 응답 없음 — 자동수정 건너뜀(검증 결과는 그대로 보고)`)
  } else {
    const byIdx = new Map((tr.items || []).map((it) => [it.index, it]))
    triaged = confirmedFindings.map((f, i) => {
      const it = byIdx.get(i)
      // 분류 누락분은 보수적으로 수정 대상에서 제외
      if (!it) return { ...f, fixable: false, reasonCode: 'ambiguous', reason: 'Triage 미분류 — 보수적 제외', targetFiles: [], fixHint: '' }
      // 수정 허용 = Triage 가 fixable 로 판정 + reasonCode 가 **수정가능군**(artifact|mechanical) + Low 게이트 통과.
      // reasonCode 를 함께 보는 이유: business/protected/pipeline/not-a-defect 를 fixable=true 로 잘못 낸 경우의 이중 안전장치.
      // Low 를 'mechanical' 로만 좁히면 Low 로 보고된 artifact(예: SPEC stale 정합화)가 영원히 수정되지 않는다.
      let allowed = it.fixable === true && FIXABLE_CODES.has(it.reasonCode) && (f.severity !== 'Low' || autoFixLow)
      let reasonCode = it.reasonCode, reason = it.reason
      // GC-026 하드 가드 — 결함이 재사용 SP 를 가리키는데 수정 대상이 코드/문서 파일(.cs/.ts/.tsx/.md)이 아니면
      // (= SP 본문 ALTER 가 유일한 수정 수단) Triage 판정과 무관하게 protected 로 강제한다
      // (에이전트가 "헤더 정비 — 로직 변경 없음"을 mechanical 로 통과시킨 실사례 차단). Repository 쪽을 SP 에 맞추는 수정은 허용.
      const codeTarget = (it.targetFiles || []).some((p) => /\.(cs|tsx?|md)$/i.test(p))
      if (allowed && !codeTarget && isReusedSp(`${f.title} ${f.tobeLoc} ${(it.targetFiles || []).join(' ')}`)) {
        allowed = false; reasonCode = 'protected'
        reason = `[GC-026 코어 강제] 재사용 SP 대상 — 자동수정 금지 (Triage 원판정: ${it.reasonCode}/${it.reason})`
      }
      return {
        ...f, fixable: allowed, reasonCode, reason,
        targetFiles: it.targetFiles || [], fixHint: it.fixHint || '',
      }
    })

    let toFix = triaged.filter((f) => f.fixable)
    const byCode = (code) => triaged.filter((f) => f.reasonCode === code).length
    log(`· 분류 완료 — 수정대상 ${toFix.length}건 / 보류 ${triaged.length - toFix.length}건 (업무판단 ${byCode('business')} · 보호대상 ${byCode('protected')} · 후속입력 ${byCode('pipeline')} · 결함아님 ${byCode('not-a-defect')} · 근거불충분 ${byCode('ambiguous')})`)

    if (toFix.length > 0) {
      phase('Fix')
      for (let round = 0; round < FIX_RETRIES && toFix.length > 0; round++) {
        log(`▶ [5/5] Fix · ${PG} — ${toFix.length}건 수정 ${round + 1}/${FIX_RETRIES}회 → 해소·회귀 재검증`)

        const fixList = toFix.map((f, i) =>
          `[${i + 1}] (${f.severity}) ${f.title}\n    무엇이 문제인가: ${f.detail}\n    근거: ${f.evidence}\n    수정 대상 파일: ${(f.targetFiles || []).join(', ') || '(Triage 미기재 — 직접 판단)'}\n    수정 지시: ${f.fixHint || '(직접 판단)'}`
        ).join('\n\n')

        const fixPrompt = `너는 마이그레이션 산출물의 결함 수정 에이전트다. 아래 확정 결함을 **실제로 고친다**.

${ctx}

수정 대상 결함 (${toFix.length}건):
${fixList}

절차: 각 결함마다 ① ASIS 원본을 직접 열어 정답을 확인 ② TOBE 파일을 Edit 로 수정 ③ 다음 건으로.

SP 결함이 목록에 있으면 mcp__mssql__execute_sql 로 \`create or alter procedure\` 를 실행해 고친다(deferred 도구 — ToolSearch select:mcp__mssql__execute_sql 로 먼저 로드). SSMS 안내 금지.
**단, 재사용 SP(위 ctx 목록)는 어떤 이유로도 \`create or alter\` 하지 마라(GC-026)** — 헤더 주석 정비·수정이력 기재·set nocount on·
포맷 정리 등 "로직 변경 없음"도 금지다. 목록에 그런 SP 가 섞여 있으면 failedTitles 에 넣고 summary 에 "재사용 SP 보호" 라고 적어라.
SPEC 문구 정합화가 목록에 있으면 ${SPEC_PATH} 를 Edit 한다(문구만 — 업무 내용·설계 판단은 바꾸지 마라).

**금지(위반 시 되돌리기 비용이 크다)**:
· 위 목록에 없는 것을 "겸사겸사" 고치지 마라. 리팩터링·정리·주석 추가 금지.
· **Triage 가 목록에 넣지 않은 SP 는 건드리지 마라.** 목록의 SP 라도 파라미터 시그니처·결과 컬럼셋을 바꾸는 수정이라면
  Repository 호출부까지 함께 맞춰야 하며, 그럴 자신이 없으면 손대지 말고 failedTitles 에 넣어라.
· 다른 화면 파일·공유 부모·공통 컴포넌트(packages/ui)·서브페이지 파일 수정 금지.
· taa005m 등록·tracker·빌드·Playwright 는 이 에이전트의 일이 아니다(후속 Step 담당).
· 재검증하지 마라 — 코어가 별도 에이전트로 재검증한다.

수정 후 ${A.logsRoot}/${A.tobeId}_MIGRATE_LOG.md 의 맨 끝에 \`## 검증 결함 자동수정 (Step 4.7)\` 섹션으로 건별 한 줄씩 남긴다.
StructuredOutput(FIXRES)으로 보고한다 — 실제로 Edit 를 적용한 것만 fixedTitles 에 넣어라(적용 안 했으면 failedTitles).${prog('Step4.7 — 결함 자동수정')}`

        const fr = await agent(fixPrompt, { label: L(`fix-${round + 1}`), phase: 'Fix', model: 'opus', schema: FIXRES })
        if (fr === null) {
          log(`⚠ 수정 에이전트 응답 없음 — 이번 라운드 중단(결함은 미해소로 보고)`)
          break
        }
        log(`· 수정 적용 — ${fr.fixedTitles.length}건 / 미적용 ${fr.failedTitles.length}건, 파일 ${fr.filesChanged.length}개`)

        // 재검증: 수정 주장을 그대로 믿지 않는다 (fresh context 로 코드 직접 확인 + 회귀 점검)
        const recheckPrompt = `너는 수정 결과의 **독립 재검증자**다. 읽기 전용 — 파일을 수정하지 마라.
수정 에이전트가 아래를 고쳤다고 **주장**한다. 주장을 믿지 말고 코드를 직접 열어 확인하라.

${ctx}

수정했다고 주장한 결함:
${toFix.map((f) => `· ${f.title}\n    기대 상태: ${f.fixHint || f.detail}`).join('\n')}

수정 에이전트 보고: ${fr.summary}
변경했다는 파일: ${fr.filesChanged.join(', ') || '(없음)'}

절차: ① 각 결함에 대해 해당 TOBE 파일(및 필요 시 ASIS 원본)을 열어 **실제로 해소됐는지** 확인
② 변경 파일 전체를 훑어 **회귀**(문법 깨짐·미사용 변수·prop 타입 불일치·다른 기능 파괴·목록에 없는 임의 변경)를 찾는다.
③ 해소되지 않았거나 어중간하면 unresolvedTitles 에 넣는다(너그럽게 봐주지 마라).
StructuredOutput(RECHECK)으로만 보고한다.${prog('Step4.7 — 수정 독립재검증')}`

        const rc = await agent(recheckPrompt, { label: L(`fix-recheck-${round + 1}`), phase: 'Fix', agentType: 'general-purpose', model: 'opus', schema: RECHECK })
        const resolved = rc ? rc.resolvedTitles : []
        if (rc === null) log(`⚠ 재검증 에이전트 死 — 수정건을 미해소로 보수 처리`)
        else log(`· 재검증 — 해소 ${rc.resolvedTitles.length}건 / 미해소 ${rc.unresolvedTitles.length}건${rc.regressions.length ? ` / ⚠ 회귀 ${rc.regressions.length}건` : ''}`)

        // 재검증이 "해소"라고 확인한 것만 fixed 로 인정 (수정 에이전트의 자기보고 신뢰 금지)
        const resolvedSet = new Set(resolved)
        for (const f of triaged) if (resolvedSet.has(f.title)) f.outcome = 'fixed'
        for (const f of confirmedFindings) if (resolvedSet.has(f.title)) f.outcome = 'fixed'

        fixRounds.push({
          round: round + 1,
          claimedFixed: fr.fixedTitles, claimedFailed: fr.failedTitles, filesChanged: fr.filesChanged,
          resolved, unresolved: rc ? rc.unresolvedTitles : toFix.map((f) => f.title),
          regressions: rc ? rc.regressions : [], fixSummary: fr.summary, recheckSummary: rc ? rc.summary : '재검증 死',
        })

        toFix = toFix.filter((f) => f.outcome !== 'fixed')
      }
      // ── 회귀 정정 (자동수정이 **새로 만든** 문제만 대상, 정확히 1회 — 정정이 또 회귀를 낳는 재귀 방지) ──
      // 실증(SOA004, 2026-08-04): SPEC 문단을 "등록 완료"로 고치면서 위쪽 표(구 상태)와 새 모순이 생겼고
      // Recheck 가 이를 잡았다. 보고만 하면 산출물에 결함이 남으므로 같은 실행에서 되돌리거나 마저 고친다.
      const pendingRegressions = fixRounds.flatMap((r) => r.regressions || [])
      if (pendingRegressions.length > 0) {
        log(`▶ 회귀 ${pendingRegressions.length}건 정정 1회 시도`)
        const regFixPrompt = `너는 자동수정이 **새로 만든 문제(회귀)** 를 정정하는 에이전트다.

${ctx}

직전 수정이 변경한 파일: ${fixRounds.flatMap((r) => r.filesChanged || []).join(', ') || '(없음)'}
독립 재검증자가 지적한 회귀:
${pendingRegressions.map((g, i) => `[${i + 1}] ${g}`).join('\n')}

각 회귀를 **그 지적대로** 정정한다. 지적에 구체적 해법이 적혀 있으면 그대로 따른다.
정정이 어렵거나 되돌리는 편이 안전하면 **직전 수정을 되돌려라**(원래 결함이 되살아나는 편이 새 결함을 남기는 것보다 낫다).

**금지**: 위 회귀 목록 밖의 수정, 리팩터링, SP 본문 변경, 다른 화면 파일 수정.
재검증하지 마라(코어가 별도 에이전트로 확인한다).
StructuredOutput(FIXRES)으로 보고한다 — fixedTitles 에는 정정한 회귀 번호를 \`회귀[N]\` 형식으로 넣어라.`

        const rgf = await agent(regFixPrompt, { label: L('regression-fix'), phase: 'Fix', model: 'opus', schema: FIXRES })
        if (rgf === null) {
          log(`⚠ 회귀 정정 에이전트 응답 없음 — 회귀 ${pendingRegressions.length}건 그대로 보고`)
        } else {
          const regCheckPrompt = `너는 회귀 정정 결과의 **독립 재검증자**다. 읽기 전용 — 파일을 수정하지 마라.

${ctx}

정정 대상이었던 회귀:
${pendingRegressions.map((g, i) => `[${i + 1}] ${g}`).join('\n')}

정정 에이전트 보고: ${rgf.summary}
변경 파일: ${rgf.filesChanged.join(', ') || '(없음)'}

각 회귀가 실제로 해소됐는지 해당 파일을 직접 열어 확인하고, **새로운 회귀가 또 생기지 않았는지**도 본다.
resolvedTitles 에는 해소된 회귀를 \`회귀[N]\` 형식으로, 남은 것은 unresolvedTitles 에, 새로 생긴 것은 regressions 에 넣는다.
StructuredOutput(RECHECK)으로만 보고한다.`

          const rgc = await agent(regCheckPrompt, { label: L('regression-recheck'), phase: 'Fix', agentType: 'general-purpose', model: 'opus', schema: RECHECK })
          const stillOpen = rgc
            ? pendingRegressions.filter((_, i) => !rgc.resolvedTitles.some((s) => s.includes(`회귀[${i + 1}]`)))
            : pendingRegressions
          const newlyMade = rgc ? rgc.regressions : []
          log(`· 회귀 정정 — 해소 ${pendingRegressions.length - stillOpen.length}건 / 잔존 ${stillOpen.length}건${newlyMade.length ? ` / ⚠ 새 회귀 ${newlyMade.length}건(추가 정정 안 함 — 보고)` : ''}`)
          fixRounds.push({
            round: 'regression', claimedFixed: rgf.fixedTitles, claimedFailed: rgf.failedTitles,
            filesChanged: rgf.filesChanged, resolved: rgc ? rgc.resolvedTitles : [], unresolved: stillOpen,
            regressions: [...stillOpen, ...newlyMade],   // 최종 잔존 회귀 = 못 고친 것 + 새로 생긴 것
            fixSummary: rgf.summary, recheckSummary: rgc ? rgc.summary : '회귀 재검증 死',
            supersedesEarlierRegressions: true,          // 앞 라운드 regressions 는 이 결과로 대체
          })
        }
      }

      t = tally(confirmedFindings)   // 판정 재계산 — 해소분 제외
      log(`✅ 자동수정 완료 · ${PG} — 판정 ${t.verdict} (잔존 Critical ${t.critical} / High ${t.high} / Low ${t.low})`)
    }
  }
}

// ───────────────────────── 재사용 SP 보호 게이트 (GC-026 사후 실측) ─────────────────────────
// 자동수정이 보호 목록을 지켰는지 modify_date 스냅샷과 재조회로 확인한다. 위반은 회귀로 취급해 사람 확인 대상에 올린다.
let spProtect = { reused: reusedSpNames, altered: [], checked: false }
const protectedSnap = spSnapshot.filter((s) => reusedSpNames.includes(s.name))
if (autoFix && fixRounds.length > 0 && protectedSnap.length > 0) {
  const SPGUARD = {
    type: 'object', required: ['dbOk', 'altered'],
    properties: {
      dbOk: { type: 'boolean' },
      altered: { type: 'array', items: { type: 'object', required: ['name', 'before', 'after'],
        properties: { name: { type: 'string' }, before: { type: 'string' }, after: { type: 'string', description: '현재 modify_date, DROP 이면 "(DROP됨)"' } } } },
    },
  }
  const guardPrompt = `재사용 SP 보호 게이트(GC-026 사후 실측) 에이전트다. **읽기 전용 — 어떤 SP도 수정하지 마라.**
아래는 검증 시작 시점의 보호 SP modify_date 스냅샷이다. 지금 다시 조회해 달라진 SP 를 보고한다.
${protectedSnap.map((s) => `- ${s.name} | modify ${s.modifyDate}`).join('\n')}

ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드한 뒤
SELECT name, CONVERT(varchar(23), modify_date, 121) AS modify_date FROM sys.procedures
 WHERE name IN (${protectedSnap.map((s) => `N'${String(s.name).replace(/'/g, "''")}'`).join(', ')})
스냅샷과 문자열이 다르면 altered 에 {name, before, after}, 행이 없으면 after="(DROP됨)". 연결 실패면 dbOk=false, altered=[].
StructuredOutput(SPGUARD)으로만 보고한다.${prog('Step4.7 — 재사용 SP 보호 게이트')}`
  const g = await agent(guardPrompt, { label: L('sp-guard'), phase: 'Fix', agentType: 'general-purpose', model: 'sonnet', schema: SPGUARD })
  if (g) spProtect = { ...spProtect, altered: g.altered || [], checked: g.dbOk }
  if (spProtect.altered.length > 0) {
    const msg = spProtect.altered.map((a) => `[GC-026 위반] 재사용 SP ${a.name} 이 자동수정 중 변경됨 (modify_date ${a.before} → ${a.after}) — 원복 필요`)
    log(`⚠ 재사용 SP 보호 위반 · ${PG} — ${spProtect.altered.map((a) => a.name).join(', ')} (회귀로 보고)`)
    fixRounds.push({ round: 'sp-guard', claimedFixed: [], claimedFailed: [], filesChanged: [], resolved: [], unresolved: [],
      regressions: msg, fixSummary: '재사용 SP 보호 게이트', recheckSummary: msg.join(' / '), supersedesEarlierRegressions: false })
  } else {
    log(`· 재사용 SP 보호 — ${protectedSnap.length}건 무변경 확인${spProtect.checked ? '' : ' (DB 미연결 — 미확인)'}`)
  }
}

// 후속 Step(빌드·등록·Playwright)이 입력으로 써야 할 항목 — 코드 수정 대상이 아니다
const pipelineInputs = (triaged.length ? triaged : confirmedFindings)
  .filter((f) => f.reasonCode === 'pipeline' || f.category === '후속입력')
  .map((f) => ({ title: f.title, detail: f.detail, evidence: f.evidence }))
if (pipelineInputs.length > 0) log(`ℹ 후속 Step 입력 ${pipelineInputs.length}건 — Step 5·6·7 수행 전 반드시 반영할 것`)

// ───────────────────────── 반환 ─────────────────────────

const finalFindings = triaged.length ? triaged : confirmedFindings
const fixedFindings = finalFindings.filter((f) => f.outcome === 'fixed')
const residualFindings = finalFindings.filter((f) => f.outcome !== 'fixed')

return {
  status: 'ok',
  verdict: t.verdict,
  verifyTime: A.verifyTime || '',
  asisId: A.asisId,
  resolved: {
    specFound: r.specFound, asisFile: r.asisFile, submodule: r.submodule,
    tobeFilesFound: r.tobeFilesFound, hasFront, hasSP, dbOk: r.dbOk, spNames: r.spNames,
    tsxPath: r.tsxPath, repositoryPath: r.repositoryPath, note: r.note, backendSkip: r.backendSkip,
  },
  // counts 는 **자동수정 후 잔존** 기준 (해소분 제외) — 상태표·tracker 에 그대로 사용
  counts: { critical: t.critical, high: t.high, low: t.low, droppedFalsePositives: dropped },
  skippedDimensions: skipped,        // 비어있지 않으면 VERIFY.md 에 "⏭ 건너뜀" 표기 필요
  deadDimensions: deadDims,          // 비어있지 않으면 재실행 권장 (검증 死)
  adversarialUsed: adversarial,
  dimensions: dimResults,            // 차원별 {dim, verdict, summary, findings[]} — 메인 루프가 VERIFY.md 작성
  confirmedFindings: finalFindings,  // 살아남은 결함 전체 (real!==false) + triage/outcome 필드 부착
  // ── 자동수정 결과 (autoFix=true 일 때만 의미 있음) ──
  autoFixUsed: autoFix,
  autoFixCounts: { fixed: fixedFindings.length, residual: residualFindings.length },
  fixedFindings: fixedFindings.map((f) => ({ severity: f.severity, title: f.title, fixHint: f.fixHint || '' })),
  residualFindings: residualFindings.map((f) => ({
    severity: f.severity, title: f.title, reasonCode: f.reasonCode || '', reason: f.reason || '',
  })),
  fixRounds,                         // 라운드별 {claimedFixed, resolved, unresolved, regressions, ...} — VERIFY.md 근거
  filesChanged: [...new Set(fixRounds.flatMap((r) => r.filesChanged || []))],
  // 회귀 정정 라운드가 돌았으면 그 결과가 최종 — 앞 라운드의 (이미 정정된) 회귀를 중복 보고하지 않는다
  regressions: (() => {
    const reg = fixRounds.find((r) => r.supersedesEarlierRegressions)
    const guard = fixRounds.filter((r) => r.round === 'sp-guard').flatMap((r) => r.regressions || [])
    return reg ? [...reg.regressions, ...guard] : fixRounds.flatMap((r) => r.regressions || [])
  })(),                              // 비어있지 않으면 ⚠️ 사람이 확인 필요
  spProtect,                         // GC-026 — {reused[], altered[], checked}: altered 비어있지 않으면 재사용 SP 보호 위반
  pipelineInputs,                    // Step 5·6·7 이 반드시 입력으로 반영해야 할 항목
}
