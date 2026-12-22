export const meta = {
  name: 'migrate-asis-core',
  description: 'migrate-asis 코어(Phase 1→1.4→1.5게이트→2병렬→3→레이아웃) 결정론적 오케스트레이션',
  phases: [
    { title: 'Phase1', detail: 'ASIS 분석 → SPEC 생성' },
    { title: 'Gate', detail: '레이아웃 정답지 + SPEC 적대적 게이트' },
    { title: 'Phase2', detail: '백엔드·프론트·SP 병렬 생성' },
    { title: 'Phase3', detail: '갭 스캔 + 레이아웃 적합성' },
  ],
}

// ⚠️ 정본 규칙: Phase 1~3 에이전트 프롬프트의 정본은 이 파일이다 (2026-07-28 정본 역전).
//    폴백 산문은 .claude/commands/migrate-asis/legacy-prose.md [LEGACY-A] — back-port는 선택.
//    코어와 legacy 산문이 다르면 이 파일을 따른다.
//
// args (메인 루프 Step 0이 전달):
//   tobeId, asisId, asisBaseId, subpage('MAIN'|'_NN'), tobePathOverride('없음' 가능),
//   notes('없음' 가능), startTime('YYYY-MM-DD HH:MM'), specVerify(boolean), dryRun(boolean),
//   commandsRoot, tobeRoot, asis2024Root, asis2015Root, specsRoot, logsRoot,
//   fixLogsRoot(메인 루프 전용 — 코어 미사용, 선택), dbPath
//   spAuthor(선택, string) — GC-036: 신규 SP 헤더 '작 성 자'. Step 0이 pl.py owner 로 조회. ""=담당자 없음(공란),
//     미전달=Phase2c 에이전트가 pl.py owner 를 직접 실행
//   plSpNames(선택, string[]) — GC-054: 프로그램 목록 엑셀 'TO-BE프로시저명' 정답지. Step 0이 pl.py sp --json 으로 조회.
//     []=엑셀에 비어 있음(정답지 없음) · 미전달=Phase1 에이전트가 pl.py sp 를 직접 실행. plSpMeta(선택, string)=엑셀 수정일·동기화 시각
//   factsPath(선택, string) — GC-055: Step 0 이 tools/facts-pack.py 로 만든 {LOGS_ROOT}/{TOBE_ID}_FACTS.json 경로.
//     미전달=Phase1 에이전트가 facts-pack.py 를 직접 실행. (Phase2 의 sp-signature/sig-compare 는 코어가 에이전트로 실행 — 인자 없음)
//   missingObjAck(선택, boolean) / missingObjDecision(선택, string) — GC-034: 직전 실행이 blocked/MISSING_OBJECTS 로
//     멈춘 뒤 사람(PL)이 판단했을 때만 전달. decision 예: "원문 이름 유지" / "tke217h로 대체(PL 확인 2026-10-26)" / "Etc3 기능 제외"

// args는 호출 방식에 따라 JSON 문자열로 도달할 수 있다 — 방어 파싱 (dry-run 사고 2026-06-10)
const A = typeof args === 'string' ? JSON.parse(args) : (args ?? {})
if (A.dryRun) return { status: 'dryrun', argsSeen: Object.keys(A).sort() }

// 필수 인자 검증 — 누락/빈 값이면 에이전트를 한 개도 띄우지 않고 즉시 반환 (토큰 낭비 차단)
const REQUIRED_ARGS = ['tobeId', 'asisId', 'asisBaseId', 'subpage', 'tobePathOverride', 'notes',
  'startTime', 'commandsRoot', 'tobeRoot', 'asis2024Root', 'asis2015Root',
  'specsRoot', 'logsRoot', 'dbPath']
const missingArgs = REQUIRED_ARGS.filter((k) => A[k] === undefined || A[k] === '')
if (missingArgs.length > 0) return { status: 'blocked', reason: 'ARGS_INVALID', missingArgs }

const SPEC_PATH = `${A.specsRoot}/${A.tobeId}_SPEC.md`
const LOG_PATH = `${A.logsRoot}/${A.tobeId}_MIGRATE_LOG.md`

// ── 실시간 진행상황 파일 (GC-021) ──
// Workflow 스크립트 본문은 파일 쓰기 불가 → 각 에이전트가 시작/완료 시점에 타임라인 1줄씩 append 한다.
// 오케스트레이터(migrate-asis.md Step 0)가 헤더를 초기화하며, 사용자는 이 파일 또는
// tools/migrate-status.sh 로 실행 중 어느 단계인지 실시간 확인한다. 파일이 없어도 >> 가 자동 생성한다.
const STATUS_PATH = `${A.logsRoot}/${A.tobeId}_STATUS.md`.replace(/\\/g, '/')
const prog = (name) => `

[진행기록 — 필수] 이 작업의 시작·완료를 진행상황 파일에 남긴다 (타임라인 append 전용 — 다른 내용 작성 금지):
· 첫 행동으로 Bash 1회:   echo "- [$(date '+%H:%M')] ▶ ${name} 시작" >> "${STATUS_PATH}"
· 최종 보고 직전 Bash 1회: echo "- [$(date '+%H:%M')] ✔ ${name} 완료" >> "${STATUS_PATH}"`

// ── 진행 표시 유틸 ──
// 표시줄(컴팩트 HUD)은 정적 meta.description만 보여줄 수 있어 페이지명을 못 넣는다(meta는 순수 리터럴).
// 대신 모든 agent label에 페이지ID를 접두해 /workflows 진행 트리·에이전트 목록에서 어떤 페이지인지 보이게 한다.
const PG = A.tobeId
const L = (s) => `${PG}·${s}`
// 난이도→예상 코어 소요(분) 휴리스틱. 스크립트는 시계(Date.now)가 없어 정확 ETA 산정 불가 — 대략치만 로그.
const ETA_BY_DIFF = { 1: '~15분', 2: '15~30분', 3: '25~40분', 4: '35~55분', 5: '45분~' }
log(`■ ${PG} ← ASIS ${A.asisId} 마이그레이션 시작 (코어 4단계: 분석→게이트→생성→갭스캔)`)

// ───────────────────── 프로그램 목록 SP 정답지 (GC-054) ─────────────────────
// PL 이 미리 변환해 엑셀 'TO-BE프로시저명' 에 적어 둔 SP 가 정답이다(미이관 페이지 기준 1,788건 중 987건이 이미 DB 에 존재).
// AI 가 이름을 스스로 조합하면 차세대_일반행정_… / "(신)" 유무 / _NN 사본으로 어긋나 작업자가 SP명을 되돌린다
// (작업자 수정 1위, 파일럿 34건). GC-026(이름 실재)·GC-053(헤더 등가)은 간접 탐지라 이름이 다르면 못 잡는다.
const TOOLS_DIR = String(A.commandsRoot || '').replace(/\\/g, '/').split('/.claude/')[0] + '/tools'
const LOGS_DIR = String(A.logsRoot || '').replace(/\\/g, '/')
const PL_PY = `${TOOLS_DIR}/program-list/pl.py`
const PL_SP_GIVEN = Array.isArray(A.plSpNames)
const PL_SP = PL_SP_GIVEN ? [...new Set(A.plSpNames.map((n) => String(n).trim()).filter(Boolean))] : []
const PL_SP_META = String(A.plSpMeta || '').trim()
const isCommonSp = (n) => /^차세대_공통_/i.test(String(n))
const plSpNote = PL_SP.length > 0 ? `
## 프로그램 목록 SP 정답지 (GC-054 — 엑셀 'TO-BE프로시저명'${PL_SP_META ? `, ${PL_SP_META}` : ''})
PL 이 이 화면용으로 확정해 둔 TOBE SP명이다. SPEC "### SP 목록"·"## DB 메타 — SP 명명 고정" 의 확정 TOBE SP명은
**이 이름을 그대로** 쓴다 (형제 실측 접두사·6세그먼트 조합보다 우선). DB 에 이미 있으면 재사용(생성 금지), 없으면 이 이름으로 생성.
접두(일반↔일반행정)·"(신)"·괄호·_NN 을 임의로 바꾸지 마라. 목록에 없는 SP 가 꼭 필요하면 같은 가족 규칙으로 짓되
SPEC SP 목록에 "목록 외 추가: {사유}" 한 줄을 반드시 적고, 목록에 있는데 이번 화면이 안 쓰는 SP 는 "목록 미사용: {사유}" 로 남긴다.
${PL_SP.map((n) => `- ${n}`).join('\n')}` : PL_SP_GIVEN ? `
## 프로그램 목록 SP 정답지 (GC-054)
엑셀 'TO-BE프로시저명' 이 비어 있다 — 정답지 없음. SP명은 기존 규칙(형제 실측)대로 정하고 SPEC SP 목록에 "프로그램 목록 SP 미기재" 를 남긴다.` : `
## 프로그램 목록 SP 정답지 (GC-054)
먼저 Bash \`python "${PL_PY}" sp ${A.tobeId} --plain\` 을 실행한다. 출력된 이름이 있으면 그것이 이 화면의 확정 TOBE SP명이다 —
SPEC 확정 TOBE SP명은 그대로 쓰고(DB 에 있으면 재사용, 없으면 그 이름으로 생성), 목록 외 SP 는 "목록 외 추가: {사유}" 를 적는다. 빈 출력이면 기존 규칙대로.`
const plSpGenNote = PL_SP.length === 0 ? '' : `

## 프로그램 목록 SP 정답지 (GC-054 — 이름 변형 금지)
SPEC 확정 SP명(게이트 정정 반영본)을 그대로 쓴다. 아래 목록의 이름은 DB 에 있으면 재사용(생성·ALTER 금지), 없으면 **정확히 그 이름**으로 생성한다.
접두(일반↔일반행정)·"(신)"·괄호·_NN 을 바꾼 사본을 만들지 마라.
${PL_SP.map((n) => `- ${n}`).join('\n')}`

// ───────────────────── 사전 실측 facts (GC-055 "정답지 선입력") ─────────────────────
// Phase1 LLM 이 MCP 로 하던 결정론 조회(taa005m 명명 메타·가족 SP·등가 헤더·엑셀 행·담당자)를 tools/facts-pack.py 가
// 한 번에 JSON 으로 만든다. "AI 가 없다고 판단"류(KI-073 "(신)" 병존·차세대_ 접두 오판·KI-090 모지바케) 원천 제거 + MCP 직렬 정체 회피.
const FACTS_PATH = String(A.factsPath || '').trim()
const factsNote = FACTS_PATH ? `

## 사전 실측 facts (GC-055 — Step 0 이 tools/facts-pack.py 로 만든 JSON, **먼저 Read**)
${FACTS_PATH}
- naming = taa005m→taa003m→taa004m→taa002m 조회 결과 + 6세그먼트 접두(이미 조회됨 — MCP 재조회 불필요). "## DB 메타 — SP 명명 고정" 표에 이 값을 그대로 붙인다.
  단 program_list.tobe_sp(정답지, GC-054) 가 있으면 확정 SP명은 그것이 우선이다.
- family_sps = 같은 프로그램명의 차세대_ SP 실측(형제·_NN 현황 — 번호를 올려 사본 만들기 전에 본다) · equiv = 엑셀 ASIS SP 를 이미 이관한 SP(헤더 이전 프로시저명)
- pl_sp_exists = 정답지 SP 의 DB 실재 (exists=true 면 재사용, false 면 그 이름으로 생성)
- warnings 가 있으면 SPEC "## 특이사항" 에 옮긴다. facts 와 ASIS 원문이 다르면 ASIS 원문이 기준이되 차이를 SPEC 에 적는다.` : `

## 사전 실측 facts (GC-055)
factsPath 미전달 — 먼저 Bash \`python "${TOOLS_DIR}/facts-pack.py" ${A.tobeId} ${A.asisId} --out "${LOGS_DIR}/${A.tobeId}_FACTS.json"\` 을 실행하고
그 파일을 Read 한 뒤 naming(DB 메타 표)·family_sps·equiv·pl_sp_exists·warnings 를 위 규칙대로 쓴다. 실행 실패면 기존 MCP 절차로.`

// ───────────────────────── 출력 schema ─────────────────────────

const PHASE1 = {
  type: 'object',
  required: ['specCreated', 'difficulty', 'reuseSP', 'needsConfirm', 'menuName', 'spNames', 'asisFile', 'tsxPath', 'backendSkip', 'backendSkipReason', 'userCondCount', 'userCondRows', 'asisSpNames'],
  properties: {
    specCreated: { type: 'boolean', description: 'SPEC 파일을 실제로 생성·저장 완료했으면 true' },
    difficulty: { type: 'integer', description: 'MIGRATE_LOG에 기록한 페이지 난이도(1~5)와 동일한 값' },
    reuseSP: { type: 'boolean', description: "인상/판단이 아니라 **실제 grep 결과**로 보고: 생성한 SPEC 파일에 grep -lE \"신규 생성 금지|기존.*SP.*호출|이미 DB에 존재\" 를 실행해 매칭되면 true (산문 게이트 트리거와 동일 정규식)" },
    needsConfirm: { type: 'boolean', description: "인상/판단이 아니라 **실제 grep 결과**로 보고: 생성한 SPEC 파일에 grep -lE \"확인 필요|추정 금지|재확인\" 를 실행해 매칭되면 true (산문 게이트 트리거와 동일 정규식)" },
    menuName: { type: 'string', description: 'SPEC의 화면명. 추출 실패 시 빈 문자열' },
    spNames: { type: 'array', items: { type: 'string' }, description: 'SPEC 확정 TOBE SP명 전체 목록 (없으면 빈 배열)' },
    asisFile: { type: 'string', description: '상세 분석한 ASIS .aspx 파일의 전체 경로 (.aspx 포함)' },
    tsxPath: { type: 'string', description: 'Phase 2b가 생성할 TSX 페이지 전체 경로 (SPEC TOBE 프론트 루트 + pages/{SubModule}/{TOBE_ID}.tsx)' },
    backendSkip: { type: 'boolean', description: "SPEC에 '## 백엔드 생성 여부: 생략 (출력전용)' 을 기재했으면 true — 그리드/저장/삭제가 전혀 없는 출력전용 페이지이고 리포트 파라미터가 전부 클라이언트에서 안전하게 조합 가능한 경우만. 일반 페이지 및 BuildReportPayload 경량 패턴은 false (경량 패턴은 백엔드 4파일을 생성하되 SP만 없음 — Phase2a가 그대로 처리)" },
    backendSkipReason: { type: 'string', description: 'backendSkip 판단 근거 한 줄 (SPEC 기재 내용과 동일). backendSkip=false면 빈 문자열' },
    userCondCount: { type: 'integer', description: '인상/판단이 아니라 **실제 grep 결과**로 보고: phase1/quick-ref.md "권한·사용자조건 분기표 형식"의 수집 grep을 상세 분석한 ASIS .aspx.cs·.aspx 에 실행해 나온 줄 수 (주석 줄 제외). 0이면 0' },
    userCondRows: { type: 'integer', description: 'SPEC `### 권한·사용자조건 분기표` 표의 데이터 행 수 (헤더·구분선 제외). 섹션이 "없음 (grep 0건)"이면 0, 섹션 자체가 없으면 -1' },
    asisSpNames: { type: 'array', items: { type: 'string' }, description: '요청 SUBPAGE의 ASIS가 호출하는 ASIS SP명 전체 (SPEC `### SP 목록`의 ASIS 칸, 스키마 접두 없이 이름만). 인라인 SQL만 있으면 빈 배열' },
  },
}

// GC-034 — 참조 객체 존재 검사. SQL Server는 지연 이름 확인(deferred name resolution)이라 없는 테이블을 참조해도
// CREATE PROCEDURE 가 성공한다 → 빌드·배포 통과 후 실행 시 "Invalid object name". 생성 전(ASIS SP)·생성 후(TOBE SP) 두 번 실측한다.
const MISSINGOBJ = {
  type: 'object',
  required: ['dbOk', 'checkedSps', 'missing', 'dynamicSqlSps'],
  properties: {
    dbOk: { type: 'boolean', description: 'mssql 연결·조회 성공 여부' },
    checkedSps: { type: 'array', items: { type: 'string' }, description: 'DB에 실제 존재해 검사한 SP명 (존재하지 않는 SP는 missing 에 kind=proc 로)' },
    missing: {
      type: 'array',
      description: '본문 확인까지 마친 진짜 미존재 객체만 (별칭·CTE·테이블변수·다른 스키마에 실재하는 것은 제외). 없으면 빈 배열',
      items: {
        type: 'object', required: ['object', 'kind', 'referencedBy', 'usage'],
        properties: {
          object: { type: 'string', description: '참조 이름 그대로 (db.schema 접두가 있으면 포함, 예: appdb0.tga202m)' },
          kind: { type: 'string', enum: ['table', 'proc', 'function', 'external-db', 'unknown'], description: "external-db = 다른 DB/스키마(inhousebank·ekpApproval*·appsms 등)가 이 DB 서버에 없어 확인 불가 — 운영엔 있을 수 있으므로 차단하지 않고 보고만" },
          referencedBy: { type: 'string', description: '이 객체를 참조하는 SP명' },
          usage: { type: 'string', description: '본문에서의 쓰임 한 줄 (예: "FROM tke217d a join … — Etc3 변경내역 엑셀")' },
        },
      },
    },
    dynamicSqlSps: { type: 'array', items: { type: 'string' }, description: 'exec(@sql)/sp_executesql 동적 SQL이 있어 의존성 뷰로 검사되지 않는 부분이 있는 SP명' },
  },
}

const GATE = {
  type: 'object',
  required: ['verdict', 'critical', 'high', 'low', 'findings'],
  properties: {
    verdict: { type: 'string', enum: ['PASS', 'FAIL'] },
    critical: { type: 'integer' },
    high: { type: 'integer' },
    low: { type: 'integer' },
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['severity', 'title', 'detail', 'recommendation'],
        properties: {
          severity: { type: 'string', enum: ['Critical', 'High', 'Low'] },
          title: { type: 'string' },
          detail: { type: 'string', description: 'ASIS↔SPEC 불일치 근거 (코드 인용 포함)' },
          recommendation: { type: 'string', description: 'SPEC 수정 권고 (항목별)' },
        },
      },
    },
  },
}

// GC-024 — autofix 출력계약: 수정확인형 재검증이 전수 재검증 없이 "지적 항목이 권고대로
// 반영됐는지"만 대조할 수 있도록, 자동수정이 수정 내역을 구조화해 넘긴다.
const AUTOFIX = {
  type: 'object',
  required: ['fixes', 'notFixed'],
  properties: {
    fixes: {
      type: 'array',
      items: {
        type: 'object',
        required: ['findingTitle', 'specSection', 'action'],
        properties: {
          findingTitle: { type: 'string', description: '대응한 게이트 결함 title (원문 그대로)' },
          specSection: { type: 'string', description: '수정한 SPEC 섹션 제목/위치' },
          action: { type: 'string', description: '무엇을 어떻게 바꿨는지 한두 줄 (수정 전→후 요지)' },
        },
      },
    },
    notFixed: {
      type: 'array',
      items: {
        type: 'object',
        required: ['findingTitle', 'reason'],
        properties: {
          findingTitle: { type: 'string' },
          reason: { type: 'string', description: '수정하지 않은 사유 (예: SPEC이 정답 — 운영 SP 차이는 문서화로 대체)' },
        },
      },
    },
  },
}

const PHASE3 = {
  type: 'object',
  required: ['gapCount', 'fixedFiles'],
  properties: {
    gapCount: { type: 'integer', description: '발견·수정한 갭 항목 수 (최종 잔존은 0이어야 함)' },
    fixedFiles: { type: 'array', items: { type: 'string' }, description: '갭 수정한 파일 경로 목록' },
  },
}

// GC-053 — 같은 ASIS SP 를 이미 이관한 TOBE 등가 SP 탐지 (작업자 수정 대조 2026-11-03: VED007·VCB005 등 중복 생성)
const EQUIV = {
  type: 'object',
  required: ['dbOk', 'found'],
  properties: {
    dbOk: { type: 'boolean', description: 'mssql 연결·조회 성공 여부' },
    found: {
      type: 'array',
      description: '헤더 `이전 프로시저명` 에 ASIS SP 가 적힌 기존 차세대_ SP. 없으면 빈 배열',
      items: {
        type: 'object', required: ['asisSp', 'tobeSp', 'createDate'],
        properties: {
          asisSp: { type: 'string', description: '조회에 쓴 ASIS SP명 (입력 목록 그대로)' },
          tobeSp: { type: 'string', description: 'sys.procedures.name 그대로' },
          createDate: { type: 'string', description: 'CONVERT(varchar(10), create_date, 23)' },
        },
      },
    },
  },
}

// GC-026 — 재사용 SP 불가침: Phase2c 직전 DB 실측으로 "이미 존재하는 SP"를 결정론적으로 고정하고,
// Phase3 종료 후 modify_date 재조회로 지켜졌는지 실측한다 (지침 문구가 아닌 코어 강제).
const SPOWN = {
  type: 'object',
  required: ['dbOk', 'existing'],
  properties: {
    dbOk: { type: 'boolean', description: 'mssql 연결·조회 성공 여부' },
    existing: {
      type: 'array',
      description: '조회 시점에 sys.procedures 에 이미 존재하는 SP (= 재사용 SP, 보호 대상). 없으면 빈 배열',
      items: {
        type: 'object', required: ['name', 'createDate', 'modifyDate'],
        properties: {
          name: { type: 'string', description: 'sys.procedures.name 그대로' },
          createDate: { type: 'string', description: 'CONVERT(varchar(23), create_date, 121)' },
          modifyDate: { type: 'string', description: 'CONVERT(varchar(23), modify_date, 121)' },
        },
      },
    },
  },
}

const SPGUARD = {
  type: 'object',
  required: ['dbOk', 'altered'],
  properties: {
    dbOk: { type: 'boolean' },
    altered: {
      type: 'array',
      description: '보호 SP 중 modify_date 가 스냅샷과 달라졌거나 DROP 된 것. 없으면 빈 배열',
      items: {
        type: 'object', required: ['name', 'before', 'after'],
        properties: { name: { type: 'string' }, before: { type: 'string' }, after: { type: 'string', description: '현재 modify_date, DROP 이면 "(DROP됨)"' } },
      },
    },
  },
}

const LAYOUT = {
  type: 'object',
  required: ['pass', 'violations', 'note'],
  properties: {
    pass: { type: 'boolean', description: '정답지 없음(검증 불가)도 true + note에 사유' },
    violations: { type: 'array', items: { type: 'string' }, description: '순서 위반 항목 (정답지 칸 ↔ TSX 실제 순서)' },
    note: { type: 'string', description: '정답지 없음 / 특이사항. 없으면 빈 문자열' },
  },
}

// 강화 #6 — 게이트 초경량 상시 체크. 무거운 opus 게이트(spec-verifier)가 트리거 미해당으로
// 건너뛰는 저난이도 페이지에서도, SPEC이 텅 비었는데 PASS 되는 사각을 결정론 grep으로 차단한다.
// 비용 거의 0(haiku, SPEC 파일만 읽음). 위험신호 시 무거운 게이트로 승격만 시키고 직접 판정하지 않는다.
const GATE_LITE = {
  type: 'object',
  required: ['escalate', 'reason', 'emptyAssertions', 'dbMetaFilled', 'specByteLen'],
  properties: {
    escalate: { type: 'boolean', description: 'SPEC이 의심스럽게 비었거나(상세 섹션 빈약) "없음/미사용/불필요" 단정이 과도하거나 DB 메타 미충족이면 true — 무거운 게이트로 승격' },
    reason: { type: 'string', description: 'escalate 판단 근거 한 줄. escalate=false면 빈 문자열' },
    emptyAssertions: { type: 'integer', description: 'SPEC 내 "없음/미사용/불필요/해당없음" 단정 등장 횟수 (grep -oE 카운트)' },
    dbMetaFilled: { type: 'boolean', description: '"## DB 메타 — SP 명명 고정" 섹션이 존재하고 SP 6세그먼트/확정 SP명이 실제로 채워졌으면 true' },
    specByteLen: { type: 'integer', description: '요청 SUBPAGE 상세 섹션 본문 바이트 수 (텅 빈 SPEC 탐지용 대략치)' },
  },
}

// ───────────────────────── Phase 1 — 분석 ─────────────────────────

phase('Phase1')
log(`▶ [1/4] Phase1 · ${PG} ← ASIS ${A.asisId} 분석 → SPEC 생성`)

const phase1Prompt = `ASIS 분석 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref 단독 우선 — 토큰 절약 원칙):
   ${A.commandsRoot}\\phase1\\quick-ref.md        ← 핵심 규칙 요약 (반드시 먼저 읽기)
   ${A.commandsRoot}\\refs\\column-naming-map.md  ← 한글→영문 컬럼명 고정 매핑 (필수)

   analyze.md 전체 로드 금지. quick-ref로 불확실한 항목이 있을 때만
   Grep/Read로 ${A.commandsRoot}\\phase1\\analyze.md 의 해당 섹션만 조회한다.

2. 위 지시에 따라 분석을 수행한다:
   ASIS_BASE_ID: ${A.asisBaseId}
   ASIS_ID: ${A.asisId}  (서브페이지 접미사 포함, SUBPAGE=MAIN이면 ASIS_BASE_ID와 동일)
   TOBE_ID: ${A.tobeId}
   SUBPAGE: ${A.subpage}
   TOBE_PATH_OVERRIDE: ${A.tobePathOverride}
   NOTES: ${A.notes}  ← 특이사항. "없음"이 아니면 SPEC.md의 "## 특이사항" 섹션에 반드시 기재한다.
   COMMANDS_ROOT: ${A.commandsRoot}
   TOBE_ROOT: ${A.tobeRoot}
   ASIS_2024_ROOT: ${A.asis2024Root}
   ASIS_2015_ROOT: ${A.asis2015Root}

   TOBE_PATH_OVERRIDE가 "없음"이 아니면 → phase1/analyze.md의 3단계·4단계를 건너뛰고
   그 경로 값으로 SPEC 글로벌 설정(모듈·SubModule 폴더·TOBE 백엔드/프론트 루트·참조 Glob)을 직접 구성한다.

   분석 범위 (SUBPAGE에 따라):
   - MAIN: ${A.asisBaseId}.aspx + .aspx.cs 만 상세 분석 (서브페이지 Glob은 참조용 목록만)
   - _NN: 부모 .aspx.cs(컨텍스트) + ${A.asisId}.aspx/.aspx.cs 상세 분석

3. ${SPEC_PATH} 파일을 생성한다.
   요청된 SUBPAGE 섹션만 상세 작성. 다른 서브페이지는 "화면 구성 목록"에 이름만.
   필수 — "## DB 메타 — SP 명명 고정" 섹션: phase1/analyze.md 절차대로 DB 조회 결과를 그대로
   표에 붙이고, SP 6세그먼트 최종 문자열과 확정 TOBE SP명 전체를 명시한다.
   taa005m에 ${A.tobeId} 행이 없으면 추정 금지 — 미등록·확인 필요를 SPEC에 명시한다.
   선제 기계검증(GC-025 — quick-ref 해당 절 그대로 필수 수행): ① SPEC에 기재하는 모든 getMsg
   코드는 refs/getmsg-map.json grep 실재 확인(부재 코드 기재 금지), ② 확정 TOBE SP명은
   sys.procedures 형제(같은 업무 계열 차세대_*) 검색으로 접두사를 실측한 뒤 기재(형제 실측 우선).
${plSpNote}${factsNote}

   **출력 전용 페이지 판별 (phase1/quick-ref.md "출력 전용 페이지 감지" 절차 그대로 수행)**:
   그리드 바인딩·SaveCmd·DeleteCmd가 전혀 없고 오직 조회조건폼 + PrintCmd(리포트 팝업)만 있으면,
   리포트 파라미터가 전부 조회조건 폼 필드 + /auth/user 정보만으로 클라이언트에서 안전하게 조합
   가능한지 확인한다. 가능하면 SPEC에 "## 백엔드 생성 여부: 생략 (출력전용)" 섹션(근거 1줄 +
   리포트 params 조합식)을 추가하고 backendSkip=true로 보고한다. 서버 전용 값(관리자 여부 등)이
   필요하면 "## 백엔드 생성 여부: BuildReportPayload 경량 패턴"으로 명시하고 backendSkip=false로
   보고한다(이 경우도 백엔드 4파일은 생성 — Phase2a가 SP 없이 경량으로 만든다). 해당 없는 일반
   페이지는 이 섹션 자체를 생략하고 backendSkip=false, backendSkipReason=""으로 보고한다.

4. ${LOG_PATH} 파일을 생성한다. 맨 첫 섹션으로:
   ## 마이그레이션 시간
   - 시작 일시: ${A.startTime}
   - 생성 완료 일시: (Step 4에서 기록)
   - 빌드 검증 완료 일시: (Step 5에서 기록)
   - 프로그램 등록 완료 일시: (Step 6에서 기록, 형식A+MAIN만)
   - Playwright 검증 완료 일시: (Step 7에서 기록)
   - 최종 완료 일시: (Step 7 완료 후 기록)
   - 소요 시간: (최종 완료 일시 − 시작 일시)

   ## 페이지 난이도
   - 난이도: {N}점 / 5점
   - 근거: {채점 근거 한 줄}
   채점 기준: 1점=그리드1·SP1 조회만 / 2점=그리드1~2·SP1~2·단순팝업≤1 /
   3점=그리드2+ 또는 CRUD·SP3~5·신규팝업1 또는 특수컨트롤1·연계드롭다운 /
   4점=다중탭+그리드+폼·SP6~8·팝업2+·특수컨트롤2+·복잡계산·Excel출력 /
   5점=복합+SP9+ 또는 Excel업로드·트리+그리드연동·인라인편집+트랜잭션·비표준UI.
   경계에 걸리면 높은 점수.

   ## 토큰 사용량 (추정)
   - 생성 파일 크기: (Step 4에서 기록)
   - SPEC 파일 크기: (Step 4에서 기록)
   - 출력 토큰 추정: (Step 4에서 기록)
   - 입력 토큰 추정: (Step 4에서 기록)

   ⚠️ 시작 일시는 반드시 전달받은 ${A.startTime} 값 그대로. 현재 시각 추정 금지.

완료 조건: SPEC에 요청 SUBPAGE 상세 섹션 존재, "## DB 메타 — SP 명명 고정" 채움,
MIGRATE_LOG "## 페이지 난이도" 점수·근거 기록.

5. 게이트 트리거 신호(reuseSP·needsConfirm)는 **반드시 grep으로 기계적으로 산출**한다 (인상·판단 금지):
   grep -lE "신규 생성 금지|기존.*SP.*호출|이미 DB에 존재" ${SPEC_PATH}   → 매칭이면 reuseSP=true
   grep -lE "확인 필요|추정 금지|재확인" ${SPEC_PATH}                      → 매칭이면 needsConfirm=true
   (이 둘이 게이트 발동을 좌우하므로, 누락하면 잘못된 SPEC이 검증 없이 생성으로 넘어간다.)

6. 권한·사용자조건 분기표 (GC-033 — phase1/quick-ref.md "권한·사용자조건 분기표 형식" 그대로):
   ASIS는 버튼·패널·탭 노출과 조회 범위를 COMMCookies.APP_*·IsAdmin·IsYesanAdmin 등으로 페이지에 하드코딩한다.
   quick-ref의 수집 grep을 상세 분석한 ASIS .aspx.cs·.aspx 에 실행하고, 나온 각 줄을 SPEC
   "### 권한·사용자조건 분기표"에 한 행씩 기록한다 (0건이면 섹션에 "없음 (grep 0건)").
   TOBE 조건은 phase2b/rules/controls.md 매핑표대로 — APP_EobmuBuCd→hagbu2, APP_EobmuSosogCd→sosog2,
   APP_EobmuCheoCd→daehag2. user.eobmuSosog(합본 문자열)는 코드 비교에 쓰지 않는다.
   grep 줄 수 → userCondCount, 표 데이터 행 수 → userCondRows 로 보고한다 (행 수가 모자라면 무거운 게이트가 강제 발동).

7. ASIS SP명 목록(asisSpNames): SPEC "### SP 목록"의 ASIS SP명을 스키마 접두 없이 모두 보고한다.
   다음 단계에서 이 SP들이 참조하는 테이블·SP가 DB에 실재하는지 실측한다 (GC-034). ASIS SP 원문에서 DB에 없는
   테이블을 발견해도 비슷한 이름의 테이블로 바꿔 적지 마라 — 원문 이름 그대로 SPEC에 두고 "확인 필요"로 표시한다.

완료 후 StructuredOutput으로 신호를 보고한다 (이 보고는 SPEC 본문을 대체하지 않는다 —
SPEC·LOG 파일이 정본이고 보고는 오케스트레이션 신호다).${prog('Phase1 — ASIS 분석·SPEC 생성')}`

// Phase1·Phase3·layout-fix는 opus 명시 고정 — model 미지정 시 오케스트레이터 세션 모델을
// 상속해 세션에 따라 품질·비용이 달라지는 비결정성을 제거한다 (GC-022, 파이프라인 설계 기준=opus)
const p1 = await agent(phase1Prompt, { label: L('phase1-analyze'), phase: 'Phase1', model: 'opus', schema: PHASE1 })
if (p1 === null || !p1.specCreated) {
  return { status: 'blocked', reason: 'SPEC_MISSING', p1 }
}
log(`✔ [1/4] Phase1 완료 · ${PG} — 난이도 ${p1.difficulty}/5, SP ${p1.spNames.length}건${p1.reuseSP ? ', 기존SP재사용' : ''}${p1.needsConfirm ? ', 확인필요 잔존' : ''}${p1.backendSkip ? `, 백엔드생성 생략(${p1.backendSkipReason})` : ''}`)
log(`· ${PG} 예상 코어 소요 ${ETA_BY_DIFF[p1.difficulty] || '산정불가'} (난이도 ${p1.difficulty} 기준, 대략치)`)
// GC-033 — 권한·사용자조건 분기표 누락은 결정론으로 판정한다 (ASIS grep 건수 > SPEC 표 행 수).
// 행 수 부족(섹션 없음 -1 포함)이면 무거운 게이트를 트리거 무관하게 강제 발동해 축 D로 대조시킨다.
const userCondGap = (p1.userCondCount ?? 0) > 0 && (p1.userCondRows ?? -1) < p1.userCondCount
if ((p1.userCondCount ?? 0) > 0) {
  log(`· 권한·사용자조건 분기 — ASIS ${p1.userCondCount}건 / SPEC 표 ${p1.userCondRows < 0 ? '섹션 없음' : `${p1.userCondRows}행`}${userCondGap ? ` → 누락 의심${A.specVerify ? ', 게이트 강제' : ''}` : ''}`)
}

// ───────────────────── Phase 1.4 + 1.5 — 게이트 ─────────────────────

phase('Gate')
log(`▶ [2/4] Gate · ${PG} — 레이아웃 정답지 + SPEC 적대적 게이트`)

// ───────────── GC-034 — 참조 객체 존재 검사 (생성 전: ASIS SP) ─────────────
// 수령팀 피드백(2026-10-26): "프로시저에는 적혀있는데 테이블 조회하면 없다… 이런 경우 PL님께 여쭤보면서 작업".
// 실사례 VFC001 — ASIS tke217d(미존재)를 Phase2c가 tke217h로 임의 치환해 배포. 미존재면 자동 생성·치환하지 않고
// 여기서 멈춰 사람(PL) 판단을 받는다. 판단 후 재실행 시 args.missingObjAck=true + missingObjDecision(결정 내용)을 넘긴다.
const missingObjPrompt = (spNames, stage) => `참조 객체 존재 검사 에이전트다 (GC-034 — ${stage}). **읽기 전용 — 어떤 객체도 생성·수정하지 마라.**
목적: 아래 SP들이 참조하는 테이블·SP·함수가 DB에 실재하는지 실측한다. SQL Server는 없는 객체를 참조해도 SP 생성이 성공하므로
(지연 이름 확인) 실행 전에는 드러나지 않는다.

대상 SP (${spNames.length}건):
${spNames.map((n) => `- ${n}`).join('\n')}

절차:
1. ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드한다.
2. 대상 SP 실재 확인: SELECT name FROM sys.procedures WHERE name IN (${spNames.map((n) => `N'${n.replace(/'/g, "''")}'`).join(', ')})
   → 나온 이름은 checkedSps 에. 안 나온 대상 SP 자체는 missing 에 {kind:'proc', referencedBy:'(호출 대상 — 화면에서 직접 호출)'} 로.
3. 미해결 참조 후보 조회 (한 문장):
   SELECT o.name AS sp, d.referenced_database_name AS db, d.referenced_schema_name AS sch, d.referenced_entity_name AS obj
     FROM sys.sql_expression_dependencies d JOIN sys.objects o ON o.object_id = d.referencing_id
    WHERE o.name IN (위 목록) AND d.referenced_id IS NULL AND d.referenced_server_name IS NULL
      AND d.referenced_entity_name NOT LIKE '#%'
4. 후보마다 진짜 미존재인지 확정한다 (오탐 제거가 핵심):
   · SELECT SCHEMA_NAME(schema_id), type_desc FROM sys.objects WHERE name = N'{obj}' → 어느 스키마에든 있으면 미존재 아님(제외)
   · db 가 있으면 SELECT DB_ID(N'{db}') — NULL(이 서버에 DB 없음)이면 kind='external-db'. DB가 있으면 OBJECT_ID(N'{db}.{sch 또는 dbo}.{obj}') 가 NULL일 때만 미존재
   · sch 가 appdb1/dbo 가 아니고 SCHEMA_ID(N'{sch}') 가 NULL 이면(예: appsms.prcsendsms_yj) kind='external-db'
   · TYPE_ID(N'{obj}') 가 NULL 이 아니면 사용자 정의 테이블 타입 → 제외
   · OBJECT_DEFINITION(OBJECT_ID(N'appdb1.{sp}')) 본문을 읽어, 그 이름이 UPDATE/DELETE 별칭(예: update a set … from appdb1.t a),
     MERGE 별칭(merge … as target), CTE(with X as), 테이블 변수(@X), SP 안에서 직접 만드는 작업 테이블(select … into tmp_x)이면 제외.
     FROM/JOIN/INTO/UPDATE/DELETE/EXEC/함수호출로 실제 객체로 쓰인 경우만 missing 에 넣는다.
   · kind: 본문에서 FROM/JOIN/INTO/UPDATE 대상이면 table, EXEC 대상이면 proc, 함수 호출 형태(sf_…(…))면 function.
5. 본문에 exec(@ / exec (@ / sp_executesql 이 있는 SP는 dynamicSqlSps 에 넣는다 (동적 SQL 안의 참조는 이 검사로 못 본다).
연결 실패면 dbOk=false 로 나머지는 빈 배열. StructuredOutput(MISSINGOBJ)으로만 보고한다.`

let missingPre = { dbOk: false, checkedSps: [], missing: [], dynamicSqlSps: [] }
// "[appdb1].[이름]" / "appdb1.이름" / "appdb1.dbo.이름" / "dbo.이름" → "이름" (sys.procedures.name 비교용)
const bareSp = (n) => String(n).trim()
  .replace(/^\[?appdb1\]?\.(\[?(appdb1|dbo)\]?\.)?/i, '')
  .replace(/^\[?dbo\]?\./i, '')
  .replace(/^\[(.*)\]$/, '$1')
const asisSps = [...new Set((p1.asisSpNames || []).filter((n) => n && n.trim()).map(bareSp))]

// ── GC-054 — SPEC 확정 SP ↔ 프로그램 목록 정답지 결정론 대조 (차세대_공통_* 제외) ──
const plSp = { given: PL_SP_GIVEN, listed: PL_SP.length, notInList: [], unused: [] }
if (!p1.backendSkip && PL_SP.length > 0) {
  const listed = new Set(PL_SP.map((n) => bareSp(n).toLowerCase()))
  const planned = [...new Set((p1.spNames || []).map(bareSp).filter((n) => n && !isCommonSp(n)))]
  plSp.notInList = planned.filter((n) => !listed.has(n.toLowerCase()))
  const plannedSet = new Set(planned.map((n) => n.toLowerCase()))
  plSp.unused = PL_SP.filter((n) => !isCommonSp(n) && !plannedSet.has(bareSp(n).toLowerCase()))
  log(plSp.notInList.length === 0
    ? `· 프로그램 목록 SP 정답지 (GC-054) — 확정 SP ${planned.length}건 전부 목록과 일치${plSp.unused.length ? ` (목록 미사용 ${plSp.unused.length}건)` : ''}`
    : `⚠ ${PG} SPEC 확정 SP ${plSp.notInList.length}건이 프로그램 목록에 없음 — 게이트 축 F 강제: ${plSp.notInList.join(', ')}`)
} else if (!p1.backendSkip && !PL_SP_GIVEN) {
  log(`· 프로그램 목록 SP 정답지 (GC-054) — Step 0 미조회(plSpNames 미전달), Phase1 에이전트 자체 조회에 의존`)
}
const plGateNote = plSp.notInList.length === 0 ? '' : `

축 F(GC-054 — 프로그램 목록 SP 정답지): PL 이 엑셀 'TO-BE프로시저명' 에 이 화면의 SP명을 확정해 두었는데 SPEC 이 다른 이름을 계획했다.
목록(정답): ${PL_SP.join(' · ')}
목록에 없는 SPEC 계획 SP: ${plSp.notInList.join(' · ')}
각 SP 에 대해 — 목록에 같은 기능어(조회/저장/삭제/엑셀/출력)의 SP 가 있으면 **Critical** "프로그램 목록 SP명으로 정정 — {목록 이름}"
(접두 일반행정→일반, "(신)" 유무, _NN 사본, 괄호 원문 등 이름 변형은 전부 이 경우 — 작업자가 되돌리는 수정 1위).
목록에 대응 기능어가 없고 SPEC 에 "목록 외 추가: 사유" 가 있으면 통과, 사유가 없으면 High.`
if (!p1.backendSkip && asisSps.length > 0) {
  const r = await agent(missingObjPrompt(asisSps, '생성 전 · ASIS SP'), { label: L('missing-obj-pre'), phase: 'Gate', agentType: 'general-purpose', model: 'sonnet', schema: MISSINGOBJ })
  if (r) missingPre = r
  // external-db(이 서버에 없는 외부 DB·스키마)는 개발/운영 환경 차이일 수 있어 차단하지 않고 보고만 한다
  const extPre = missingPre.missing.filter((m) => m.kind === 'external-db')
  if (extPre.length > 0) log(`· 외부 DB 참조 ${extPre.length}건 — 이 서버에서 확인 불가(차단 안 함): ${extPre.map((m) => m.object).join(', ')}`)
  missingPre = { ...missingPre, external: extPre, missing: missingPre.missing.filter((m) => m.kind !== 'external-db') }
  if (!missingPre.dbOk) {
    log(`⚠ ${PG} 참조 객체 존재 검사 실패(DB 미연결) — 미검사로 진행 (GC-034)`)
  } else if (missingPre.missing.length === 0) {
    log(`· 참조 객체 존재 검사 — ASIS SP ${missingPre.checkedSps.length}건, 미존재 0${missingPre.dynamicSqlSps.length ? ` (동적SQL ${missingPre.dynamicSqlSps.length}건은 미검사)` : ''}`)
  } else if (!A.missingObjAck) {
    log(`⛔ ${PG} ASIS가 참조하는 객체 ${missingPre.missing.length}건이 DB에 없음 — 자동 생성·치환 금지, PL 확인 필요 (GC-034)`)
    return { status: 'blocked', reason: 'MISSING_OBJECTS', missing: missingPre.missing, dynamicSqlSps: missingPre.dynamicSqlSps, specPath: SPEC_PATH }
  } else {
    log(`· 참조 객체 미존재 ${missingPre.missing.length}건 — 사람 판단 수신(missingObjAck)으로 진행: ${A.missingObjDecision || '(결정 내용 미기재 — 원문 이름 유지)'}`)
  }
}
const missingNote = missingPre.missing.length === 0 ? '' : `

## 미존재 참조 객체 (GC-034 — 생성·치환 금지)
ASIS SP가 참조하지만 DB에 없는 객체다. **CREATE TABLE 등으로 새로 만들거나, 이름이 비슷한 다른 테이블로 바꿔 쓰지 마라.**
사람(PL) 결정: ${A.missingObjDecision || '(미기재) → 원문 이름 그대로 유지'}
이 결정대로만 처리하고, 처리 내용을 마이그레이션 로그 "미존재 참조 객체" 절에 남긴다(Phase 3 전담).
${missingPre.missing.map((m) => `- ${m.object} (${m.kind}) ← ${m.referencedBy}: ${m.usage}`).join('\n')}`

// ───────────────────── 등가 SP 탐지 (GC-053) ─────────────────────
// TOBE SP 머리 주석 `-- 이전 프로시저명 : [appdb1].[ASIS SP]` 로 "같은 ASIS SP 를 이미 이관한 SP" 를 찾는다.
// 판정은 결정론: ① 기능어(조회/저장/삭제/엑셀/출력)가 같아야 등가 ② 이번 SPEC 이 만들 SP 와 같은 가족(_NN 만 다름)이면
// "같은 프로그램 안 중복 사본" → 게이트 Critical(재사용 또는 사유 기재) ③ 다른 프로그램 가족이면 참고(Low) —
// SP명에 program_nm 을 넣는 명명 규칙상 프로그램별 사본이 관례다(실측: 10월 이후 등가물 94건 중 83건이 다른 가족).
const ROLE_RE = /_(조회|저장|삭제|엑셀|출력)(?:_\d+)?$/
const famOf = (n) => bareSp(n).replace(/_(조회|저장|삭제|엑셀|출력)(?:_\d+)?$/, '')
const roleOf = (n) => { const m = bareSp(n).match(ROLE_RE); return m ? m[1] : '' }
let equiv = { dbOk: false, found: [], same: [], cross: [] }
if (!p1.backendSkip && asisSps.length > 0) {
  const esc = (n) => n.replace(/'/g, "''").replace(/_/g, '[_]').replace(/%/g, '[%]')
  const r = await agent(`등가 SP 조회 에이전트다. **읽기 전용 — 어떤 SP도 생성·수정하지 마라.**
목적(GC-053): 아래 ASIS SP 를 이미 TOBE 로 옮긴 차세대_ SP 가 있는지, 머리 주석의 \`이전 프로시저명\` 으로 찾는다.
1. ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드한다.
2. ASIS SP 마다 아래 한 문장을 실행한다 ({ASIS} 자리에 이름을 넣되 \`_\` 는 \`[_]\` 로 이미 이스케이프된 값을 그대로 쓴다):
   SELECT p.name, CONVERT(varchar(10), p.create_date, 23) AS create_date FROM sys.procedures p
     JOIN sys.sql_modules m ON m.object_id = p.object_id
    WHERE p.name LIKE N'차세대[_]%' AND CHARINDEX(N'이전 프로시저명', m.definition) > 0
      AND SUBSTRING(m.definition, CHARINDEX(N'이전 프로시저명', m.definition), 400) LIKE N'%{ASIS}%'
${asisSps.map((n) => `   - ${n}  →  {ASIS} = ${esc(n)}`).join('\n')}
3. 반환 행마다 found 에 {asisSp(위 목록의 원래 이름), tobeSp, createDate} 로 넣는다. 0행이면 넣지 않는다.
   연결 실패면 dbOk=false, found=[]. StructuredOutput(EQUIV)으로만 보고한다.${prog('Phase1.5 — 등가 SP 조회 (GC-053)')}`,
    { label: L('asis-equivalent'), phase: 'Gate', agentType: 'general-purpose', model: 'sonnet', schema: EQUIV })
  if (r) equiv = { ...r, same: [], cross: [] }
  const planned = new Set(p1.spNames.map(bareSp))
  const plannedFam = new Map(p1.spNames.map((n) => [famOf(n) + '|' + roleOf(n), bareSp(n)]))
  const plannedRoles = new Set([...plannedFam.keys()].map((k) => k.split("|")[1]))
  for (const f of equiv.found || []) {
    const t = bareSp(f.tobeSp)
    if (planned.has(t) || !roleOf(t)) continue            // 이미 SPEC 이 재사용하기로 한 SP · 기능어 없는 SP 제외
    const key = famOf(t) + '|' + roleOf(t)
    if (plannedFam.has(key)) equiv.same.push({ ...f, plannedSp: plannedFam.get(key) })
    else if (plannedRoles.has(roleOf(t))) equiv.cross.push(f)   // 기능어가 다른 SP(조회↔저장 분리)는 등가 아님
  }
  log(equiv.dbOk
    ? `· 등가 SP (GC-053) — ASIS ${asisSps.length}건 조회, 같은 가족 중복 의심 ${equiv.same.length} · 다른 프로그램 등가물 ${equiv.cross.length}(참고)`
    : `⚠ 등가 SP 조회 실패(DB 미연결) — 미검사로 진행 (GC-053, scan SP-DUP-EQUIV 가 사후 확인)`)
}
const equivGateNote = (equiv.same.length + equiv.cross.length) === 0 ? '' : `

축 E(GC-053 — 등가 SP): 같은 ASIS SP 를 이미 TOBE 로 옮긴 SP 가 DB 에 있다 (헤더 \`이전 프로시저명\` 실측).
${equiv.same.length ? `[같은 가족 — SPEC 이 같은 이름 가족의 SP 를 또 만들려 함]
${equiv.same.map((x) => `- ASIS ${x.asisSp} → 기존 ${x.tobeSp} (${x.createDate}) / SPEC 계획 ${x.plannedSp}`).join('\n')}
각 쌍마다 기존 SP 본문을 mssql 로 조회해 이번 화면이 쓰는 ASIS 분기·파라미터·결과 컬럼과 같은지 본다.
같으면 **Critical** "기존 SP 재사용 — 같은 목적의 _NN 사본 생성 금지(VCB005 실증)" 로 보고하고 권고에 재사용할 SP명을 적는다.
다른 분기(같은 ASIS SP 의 다른 rowstate 분기 등)면 결함이 아니다 — 단 SPEC SP 목록에 "기존 X 와 다른 분기: 사유" 한 줄이 없으면 Low.
SPEC 에 이미 사유가 적혀 있으면 통과.` : ''}
${equiv.cross.length ? `[다른 프로그램 — 참고]
${equiv.cross.slice(0, 15).map((x) => `- ASIS ${x.asisSp} → ${x.tobeSp} (${x.createDate})`).join('\n')}${equiv.cross.length > 15 ? `\n- … 외 ${equiv.cross.length - 15}건` : ''}
SP명에 프로그램명을 넣는 명명 규칙상 프로그램별 사본이 관례다 — 결함으로 보지 않는다. 다만 이번 화면이 위 SP 의
프로그램에 딸린 팝업·서브 화면이거나 본문이 그대로 같아 보이면 Low 로 "재사용 검토" 를 남긴다.` : ''}`
const equivGenNote = equiv.same.length === 0 ? '' : `

## 등가 SP (GC-053 — 같은 목적의 _NN 사본 금지)
게이트 판정과 SPEC 을 따른다. SPEC 이 재사용으로 정정했으면 신규 생성하지 말고 그 SP 를 호출한다.
SPEC 에 "다른 분기" 사유가 있는 SP 만 신규로 만든다. 신규로 만들 때는 헤더 \`이전 프로시저명\` 을 반드시 적는다.
${equiv.same.map((x) => `- 기존 ${x.tobeSp} ↔ SPEC ${x.plannedSp} (ASIS ${x.asisSp})`).join('\n')}`

await agent(
  `레이아웃 정답지 생성이다. ${A.commandsRoot}/refs/layout-answer-key.md 를 읽고,
ASIS 원본(${p1.asisFile})의 검색/입력폼/그리드/버튼 컨트롤을 마크업 등장 순서대로 추출해
${SPEC_PATH} 에 \`## 레이아웃 정답지\` 표를 작성하라.
COMMANDS_ROOT: ${A.commandsRoot}${prog('Phase1.4 — 레이아웃 정답지 생성')}`,
  { label: L('layout-answer-key'), phase: 'Gate', agentType: 'layout-sample-producer' }
)

const specVerifierPrompt = `SPEC 사전 게이트 검증이다. 생성(Phase 2) 전에 SPEC이 ASIS를 충실·정확히 반영했는지 점검하라.
TOBE_ID: ${A.tobeId}
SUBPAGE: ${A.subpage}
ASIS 원본: ${p1.asisFile} / ${p1.asisFile}.cs / .designer.cs
SPEC: ${SPEC_PATH}
확정 TOBE SP명: ${p1.spNames.join(', ') || '없음'}
known-issues: ${A.commandsRoot}/refs/known-issues.md
  ⚠️ 126KB 대용량 — 통독(전체 Read) 금지. 의심 항목의 키워드로 Grep 하거나
  sqlite3 "${A.dbPath}" "SELECT ki_no,title,prevention_rule FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'" 로만 조회한다.
DB_PATH(sqlite): ${A.dbPath}

축 A(ASIS↔SPEC 누락·오단정)와 축 B(확정 TOBE SP 본문 의미 동치 사전점검)에 집중하라.
SPEC \`## 레이아웃 정답지\` 표가 있으면 축 C(ASIS 마크업 순서·rowspan 충실성)도 점검하라.
축 D(GC-033 — 권한·사용자조건 분기): ASIS의 COMMCookies.APP_*·IsAdmin·IsYesanAdmin 분기가 SPEC
\`### 권한·사용자조건 분기표\`에 빠짐없이 한 행씩 있는지(Phase1 보고: ASIS ${p1.userCondCount ?? '?'}건 / SPEC ${p1.userCondRows ?? '?'}행),
각 행의 TOBE 조건이 올바른 세그먼트인지(APP_EobmuBuCd→hagbu2, APP_EobmuSosogCd→sosog2, APP_EobmuCheoCd→daehag2 —
user.eobmuSosog 합본 문자열 비교는 Critical), Visible/Enabled·else 분기·코드 목록이 원문과 같은지 대조하라.
누락 행은 Critical(권한 버튼이 전원 노출 또는 전원 미노출이 됨)로 보고하라.
SPEC이 "없음/미사용"이라 단정한 조건·필터·파라미터를 ASIS 원본과 교차하고,
확정 TOBE SP 본문을 mssql로 조회해 @str 필드수·파라미터·필터·원천이 이 화면용인지 확인하라.
SPEC·코드·SP를 수정하지 마라. 결함별 severity·근거·SPEC 수정 권고를 StructuredOutput으로 보고하라.${equivGateNote}${plGateNote}${prog('Phase1.5 — SPEC 게이트 검증')}`

// GC-024 — 수정확인형 재검증: 1차 게이트가 이미 전수 검증했으므로, autofix 후 재검증은
// "지적 반영 + 주변 훼손 없음"만 확인한다 (7~13분 → 2~4분). 수동 정정 후 재개 경로
// (core-continue/resume-from-gate)는 수정 범위를 특정할 수 없어 전수 재검증을 유지한다.
const gateConfirmPrompt = (findings, fixReport) => `SPEC 게이트 수정확인 재검증이다 (스코프 한정 — GC-024).
1차 게이트가 이미 전수 검증을 마쳤다 — **전수 재검증을 반복하지 마라.** 아래 두 가지만 점검한다:
① 1차 Critical/High 결함 각각이 권고대로 SPEC에 반영됐는가 — 자동수정 보고의 해당 섹션을 읽고,
   의미 판단이 필요한 항목(SP명 실재·메시지코드 실재·컨트롤 계약 등)은 **그 항목에 한해서만**
   DB/ASIS 실측으로 확인한다. notFixed 항목은 사유가 타당한지(예: SPEC이 정답)만 판단한다.
② 수정 과정에서 지적 범위 밖 SPEC 섹션이 훼손되지 않았는가 — 수정 보고에 없는 섹션이 바뀐
   정황(어긋난 표·끊긴 문장·사라진 항목)이 보이면 결함으로 보고한다.
TOBE_ID: ${A.tobeId} / SUBPAGE: ${A.subpage}
SPEC: ${SPEC_PATH}
ASIS 원본: ${p1.asisFile} / ${p1.asisFile}.cs
DB_PATH(sqlite): ${A.dbPath}
1차 게이트 결함(JSON):
${JSON.stringify(findings)}
자동수정 보고(JSON):
${JSON.stringify(fixReport)}
판정: 미반영·오반영 Critical/High가 남았으면 그 항목만 findings로 보고(verdict·critical 집계),
전부 반영됐으면 PASS. 신규 전수 탐색 금지. SPEC·코드·SP 수정 금지. StructuredOutput(GATE)으로 보고.${prog('Phase1.5 — SPEC 게이트 수정확인 재검증')}`

let gateRun = A.specVerify && (p1.difficulty >= 3 || p1.reuseSP || p1.needsConfirm || userCondGap || equiv.same.length > 0 || plSp.notInList.length > 0)
let gate = null
let gateLite = null
let gateAutoFixed = false

// 강화 #6 — 무거운 게이트가 트리거 미해당으로 스킵될 때만 초경량 결정론 체크를 돌린다.
// 위험신호(텅 빈/단정과다/DB메타 미충족)면 gateRun=true 로 승격해 아래 무거운 게이트 블록이 그대로 실행된다.
if (A.specVerify && !gateRun) {
  gateLite = await agent(
    `SPEC 초경량 사전 체크다. 읽기 전용 — SPEC 파일만 보고 grep 으로 기계적으로 카운트하라. 의미 분석·추정 금지.
대상 SPEC: ${SPEC_PATH}
요청 SUBPAGE: ${A.subpage}
1. grep -oiE "없음|미사용|불필요|해당없음|해당 없음" ${SPEC_PATH} | wc -l → emptyAssertions
2. "## DB 메타 — SP 명명 고정" 섹션 존재 + 그 표/확정 SP명이 실제 채워졌는지(빈칸·TODO·미정 아님) → dbMetaFilled
3. 요청 SUBPAGE 상세 섹션 본문 길이(대략 바이트) → specByteLen
판단(escalate): 다음 중 하나라도면 true —
  · dbMetaFilled=false (SP 명명 고정 섹션이 비었거나 없음)
  · specByteLen 이 비정상적으로 작음(상세가 거의 없음, 대략 600 미만)
  · emptyAssertions 가 과도(대략 8 이상) 하면서 specByteLen 도 작음(단정만 있고 알맹이 없음)
escalate=true 면 reason 에 어떤 조건인지 한 줄. StructuredOutput 으로만 보고.`,
    { label: L('spec-gate-lite'), phase: 'Gate', model: 'haiku', schema: GATE_LITE }
  )
  if (gateLite && gateLite.escalate) {
    log(`· 초경량 게이트 위험신호 → 무거운 SPEC 게이트로 승격 (${gateLite.reason})`)
    gateRun = true
  } else {
    log(`· 초경량 게이트 통과 — 빈약 신호 없음 (단정 ${gateLite ? gateLite.emptyAssertions : '?'}건, DB메타 ${gateLite && gateLite.dbMetaFilled ? '채움' : '?'})`)
  }
}

if (!gateRun) log(`· SPEC 게이트 건너뜀 (트리거 미해당${A.specVerify ? '' : ' / specVerify=off'})`)
if (!gateRun && userCondGap) log(`⚠ ${PG} 권한·사용자조건 분기표 누락 의심(ASIS ${p1.userCondCount} > SPEC ${p1.userCondRows}) — specVerify=off라 게이트 미실행. Step 4.7 검증 필수 (GC-033)`)
if (gateRun) {
  gate = await agent(specVerifierPrompt, { label: L('spec-gate'), phase: 'Gate', agentType: 'spec-verifier', schema: GATE })
  if (gate === null) {
    return { status: 'blocked', reason: 'GATE_FAILED' }
  }
  log(`· 게이트 1차 — Critical ${gate.critical} / High ${gate.high} / Low ${gate.low}`)
  if (gate.critical > 0) {
    // author 패스 — 게이트와 다른 에이전트가 수정 (생성≠검증 분리)
    const firstFindings = gate.findings
    const fixReport = await agent(
      `SPEC 자동 수정(author 패스)이다. 아래 게이트 Critical 권고대로 ${SPEC_PATH} 를 수정하라.
원칙: ① SP 오지목·@str 필드수 등 프론트/백엔드가 SP에 맞춰야 하는 항목은 DB에 존재하는
확정 TOBE SP 시그니처에 SPEC을 정합시킨다. ② 운영 TOBE SP가 ASIS와 다른 항목은 SP를 고치지
말고 SPEC에 제약/차이로 문서화한다. SP·코드 수정 금지, SPEC만 수정.

게이트 결함(JSON):
${JSON.stringify(gate.findings)}

수정 완료 후 StructuredOutput(AUTOFIX)으로 수정 내역을 보고한다 — 결함 title별로 어느 SPEC
섹션을 어떻게 바꿨는지. 판단상 수정하지 않은 항목은 notFixed에 사유를 남긴다. 이 보고가
수정확인 재검증의 대조 기준이다 — 빈약하면 재검증이 전수로 돌아가 시간을 낭비한다.`,
      { label: L('spec-autofix'), phase: 'Gate', model: 'opus', schema: AUTOFIX }
    )
    gateAutoFixed = true
    log(`· Critical ${gate.critical}건 자동수정(author) → ${fixReport ? '수정확인 재검증(스코프 한정)' : '전수 재검증(수정보고 회수 실패 폴백)'}`)
    // review 패스 — 1회만 재검증 (무한루프 방지). 수정보고 회수 실패 시 보수적으로 전수 재검증.
    gate = await agent(
      fixReport ? gateConfirmPrompt(firstFindings, fixReport) : specVerifierPrompt,
      { label: L('spec-gate-recheck'), phase: 'Gate', agentType: 'spec-verifier', schema: GATE }
    )
    if (gate === null || gate.critical > 0) {
      return { status: 'blocked', reason: 'GATE_CRITICAL', gate, gateAutoFixed }
    }
    // GC-024 — 스코프 한정 재검증은 반영 확인만 하므로 findings가 비기 쉽다. Phase2 gateNote로
    // 전달되던 1차 High/Low(생성 시 반영 참고)가 유실되지 않게 병합한다 (Critical은 수정 완료로 제외).
    if (fixReport) {
      const titles = new Set(gate.findings.map((f) => f.title))
      gate = { ...gate, findings: [...gate.findings, ...firstFindings.filter((f) => f.severity !== 'Critical' && !titles.has(f.title))] }
    }
    log(`✔ 게이트 재검증 통과 — Critical ${gate.critical}`)
  }
}

// ───────────────────── Phase 2 — 병렬 생성 ─────────────────────

phase('Phase2')
log(p1.backendSkip
  ? `▶ [3/4] Phase2 · ${PG} — 프론트만 생성 (백엔드 생략: ${p1.backendSkipReason})`
  : `▶ [3/4] Phase2 · ${PG} — SP → 실측 시그니처 → 백엔드∥프론트 → 기계 대조 (GC-055 역전 생성)`)

// 게이트 결과는 SPEC 파일 첨부 대신 프롬프트 직접 주입 (Workflow 본문은 파일 쓰기 불가 —
// 또한 주입이 "생성자가 안 읽을 수 없는" 더 강한 전달이다)
const gateNote = gate && gate.findings.length > 0
  ? `\n\n## SPEC 게이트 결과 (Phase 1.5 — 생성 시 반드시 반영)\n${JSON.stringify(gate.findings)}`
  : ''

// 2a/2b 프롬프트는 함수 — Phase2 에서 SP 실측 시그니처(spSigNote, GC-055)를 뒤에 붙여 호출한다.
const phase2aPromptOf = (extra = '') => `백엔드 파일 생성 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref 단독 우선 — 토큰 절약 원칙):
   ${A.commandsRoot}\\phase2a\\quick-ref.md     ← 핵심 규칙 요약 (반드시 먼저 읽기)
   ${A.commandsRoot}\\phase2a\\instructions.md  ← 흐름 지시 (필요 시)
   규칙 조건부 로드: rules\\core.md 항상 / rules\\sp-naming.md Repository 시 /
   rules\\popup.md 팝업 "생성 필요" 있을 때만. rules.md 전체 로드 금지.

2. 백엔드 4개 파일(DTO·Repository·Service·Controller)을 생성한다:
   TOBE_ID: ${A.tobeId} / SUBPAGE: ${A.subpage} / NOTES: ${A.notes}
   COMMANDS_ROOT: ${A.commandsRoot}
   SPEC: ${SPEC_PATH}

Zero-Gap 원칙: TODO·미구현·placeholder 금지. 백엔드 4개 파일만 생성.
Repository의 SP 문자열은 SPEC \`### SP 목록\`의 TOBE SP 전체 이름과 문자 단위 일치 —
재조합·축약·치환 금지. Repository에 \`using Acme.App.Dac;\` 필수 (CS0246 방지).
TS interface·TSX 생성 금지. 마이그레이션 로그 업데이트 금지(Phase 3 전담).
다른 서브페이지 파일 생성 금지.${gateNote}${extra}${prog('Phase2a — 백엔드 4파일 생성')}`

const phase2bPromptOf = (extra = '') => `프론트엔드 파일 생성 에이전트다. 아래 지시를 따른다.

1. 다음 파일을 읽어 지시를 확인한다 (Quick-Ref 단독 우선 + 조건부 rules 로딩):
   ${A.commandsRoot}\\phase2b\\quick-ref.md     ← 핵심 규칙 요약 (반드시 먼저 읽기)
   ${A.commandsRoot}\\phase2b\\instructions.md  ← 로딩 순서·흐름 지시
   rules\\core.md 항상 / forms·controls·validation·actions.md 는 SPEC을 먼저 읽고
   해당 요소가 있을 때만 로드 (rules.md 인덱스의 매핑표 참조). 없으면 로드 금지.

2. 프론트엔드 2개 파일(TS interface·TSX 페이지)을 생성한다:
   TOBE_ID: ${A.tobeId} / SUBPAGE: ${A.subpage} / NOTES: ${A.notes}
   COMMANDS_ROOT: ${A.commandsRoot}
   SPEC: ${SPEC_PATH}

Zero-Gap 원칙: TODO·미구현·placeholder 금지. 프론트 2개 파일만 생성.
백엔드 파일 생성 금지. 마이그레이션 로그 업데이트 금지(Phase 3 전담).
다른 서브페이지 파일 생성 금지.${gateNote}${extra}${prog('Phase2b — 프론트 2파일 생성')}`

// ───────────────────── 재사용 SP 소유권 고정 (GC-026) ─────────────────────
// 수령팀 요청(2026-08-25): "기존 프로시저를 재사용할 때는 수정하지 말아 달라". 실사례 — SOA003_01(갭 스캔이
// 공용 SP에 set nocount on+헤더 추가), SOD009_01(헤더 주석 추가), "헤더 주석 블록형식 정비(로직 변경 없음)" ALTER.
// 원인은 "이 SP가 이번 마이그레이션 소유인가"를 에이전트마다 추정한 것 → 여기서 DB 실측으로 한 번만 확정해
// 2c·Phase3(·Step 4.7) 프롬프트에 "ALTER 금지 목록"으로 주입한다.
const _prog = (typeof prog === 'function') ? prog : () => ''
let spOwn = { dbOk: false, existing: [] }
if (!p1.backendSkip && p1.spNames.length > 0) {
  const spOwnPrompt = `재사용 SP 소유권 실측 에이전트다. **읽기 전용 — 어떤 SP도 생성·수정하지 마라.**
목적(GC-026): 아래 SP 중 **지금 시점에 DB에 이미 존재하는 것**을 확정한다. 존재하는 SP는 사람 또는 다른 화면
소유(재사용 SP)이므로 이후 Phase2c/Phase3/자동수정이 절대 ALTER 하지 않는다.

대상 SP (${p1.spNames.length}건):
${p1.spNames.map((n) => `- ${n}`).join('\n')}

절차:
1. ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드한다.
2. 아래 한 문장을 실행한다 (이름은 위 목록 그대로, N'' 로 감싼다):
   SELECT name, CONVERT(varchar(23), create_date, 121) AS create_date, CONVERT(varchar(23), modify_date, 121) AS modify_date
     FROM sys.procedures WHERE name IN (${p1.spNames.map((n) => `N'${n.replace(/'/g, "''")}'`).join(', ')})
3. 반환된 행을 existing 에 그대로 넣는다(name 은 DB 값 그대로). 반환 0행이면 existing=[] (전부 신규 생성 대상).
   연결 실패·오류면 dbOk=false, existing=[].
StructuredOutput(SPOWN)으로만 보고한다.${_prog('Phase2 — 재사용 SP 소유권 실측')}`
  const own = await agent(spOwnPrompt, { label: L('sp-ownership'), phase: 'Phase2', agentType: 'general-purpose', model: 'sonnet', schema: SPOWN })
  if (own) spOwn = own
  log(spOwn.dbOk
    ? `· 재사용 SP 소유권 — 기존 ${spOwn.existing.length}건 보호 / 신규 ${p1.spNames.length - spOwn.existing.length}건 생성 대상`
    : `⚠ 재사용 SP 소유권 실측 실패(DB 미연결) — 보호 목록 없이 진행 (Phase2c 자체 중복확인에 의존)`)
}
const reusedNames = spOwn.existing.map((e) => e.name)
const spProtectNote = reusedNames.length === 0 ? '' : `

## 재사용 SP 보호 (GC-026 — 어떤 이유로도 ALTER 금지)
다음 SP는 이 실행 시작 시점에 DB에 **이미 존재**했다(= 사람 또는 다른 화면 소유). \`create or alter\`·헤더 주석 정비·
\`set nocount on\` 추가·포맷/키워드 정리·수정이력 기재 등 **"로직 변경 없음" 수정을 포함해 일체 금지**한다.
결함이 보이면 수정하지 말고 마이그레이션 로그에 "보호 SP 결함(보고만)"으로 남긴다. 정말 바꿔야 한다면
\`_NN\` 인덱스 사본을 신규 생성하고 Repository 호출을 그쪽으로 바꾼다(sp-creation-rules.md §8).
${reusedNames.map((n) => `- ${n}`).join('\n')}`

const spGuardPrompt = `재사용 SP 보호 게이트(GC-026 사후 실측) 에이전트다. **읽기 전용 — 어떤 SP도 수정하지 마라.**
아래는 이 실행 시작 시점의 보호 SP 스냅샷이다. 지금 다시 조회해 modify_date 가 달라졌거나 사라진 SP를 보고한다.

스냅샷:
${spOwn.existing.map((e) => `- ${e.name} | create ${e.createDate} | modify ${e.modifyDate}`).join('\n')}

절차:
1. ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드한다.
2. SELECT name, CONVERT(varchar(23), modify_date, 121) AS modify_date FROM sys.procedures
     WHERE name IN (${reusedNames.map((n) => `N'${n.replace(/'/g, "''")}'`).join(', ')})
3. 스냅샷과 비교: modify_date 문자열이 다르면 altered 에 {name, before=스냅샷, after=현재}. 행이 없으면 after="(DROP됨)".
   연결 실패면 dbOk=false, altered=[].
StructuredOutput(SPGUARD)으로만 보고한다.${_prog('Phase3 — 재사용 SP 보호 게이트')}`

// ───────────────────── 신규 SP 표기 규칙 (GC-036·037·038 — 수령팀 요청 2026-10-29) ─────────────────────
// 작성자 = 프로그램 목록 엑셀 '담당자'(오케스트레이터 Step 0가 pl.py owner 로 조회해 spAuthor 로 전달, 없으면 공란).
// 에이전트가 추정하지 않도록 값을 코어에서 박아 준다. 재사용 SP(GC-026 보호)에는 적용하지 않는다.
const SP_AUTHOR = String(A.spAuthor ?? '').trim()
// spAuthor 미전달(이어하기·재개 등 수동 호출) → 에이전트가 pl.py owner 로 직접 조회. '' 전달 = 조회했으나 담당자 없음.
const SP_AUTHOR_GIVEN = A.spAuthor !== undefined && A.spAuthor !== null
// PL_PY 는 상단 "프로그램 목록 SP 정답지 (GC-054)" 블록에서 정의 (Phase1 프롬프트도 사용)
const spStyleNote = `

## 신규 SP 표기 규칙 (GC-036~043 — 이번 실행에서 새로 만드는 SP에만 적용, 재사용 SP는 손대지 않음)
- 헤더 \`-- 작 성 자 : ${SP_AUTHOR || ''}\` — ${SP_AUTHOR ? `값 "${SP_AUTHOR}" 를 그대로 기입한다 (프로그램 목록 담당자)` : SP_AUTHOR_GIVEN ? '담당자 미확인 → 공란으로 둔다 (이름 추정·임의 기입 금지)' : `Bash \`python "${PL_PY}" owner ${A.tobeId} --plain\` 출력(프로그램 목록 담당자)을 기입한다. 빈 줄이면 공란 (이름 추정·임의 기입 금지)`}
- 스키마는 \`appdb1.\` 한 번만: \`appdb1.appdb1.tbl\` / \`[appdb1].[appdb1].tbl\` 금지 → \`appdb1.tbl\`. ASIS 원문을 복사할 때도 바꾼다 (appdb2 등 타 DB 표기는 원문 유지)
- 컬럼 alias 주석은 alias(와 쉼표) 뒤 **한 칸** 띄우고 바로 \`--\`: \`... as bipum_no, -- 비품번호\`. 주석 줄맞춤용 공백 패딩 금지
- 메타 조회 한글은 \`convert(nvarchar(200), program_nm|subsystem_nm|eobmu_nm)\` 로 받는다 — 그냥 SELECT 하면 깨진다(KI-090). SP명 프로그램명 세그먼트는 괄호 포함 원문 그대로 (\`교직신청접수(관리자)\`, GC-040)
- ASIS \`sf_X(\` 호출은 \`sf_차세대_X\` 가 있으면 그것으로 (GC-039) · 단순 CASE \`case @x when\` 금지 → \`case when\` (GC-042) · 문자열에 HTML 태그(\`<br>\` 등) 금지, 특히 raiserror 메시지 (GC-041) · 조건 조립 동적 SQL 은 정적 쿼리로, pivot 만 예외 (GC-043)
- 파라미터 이름 (GC-052): 저장·삭제 SP 의 감사 파라미터는 \`@id\`·\`@ip\` 2개만 — ASIS 의 \`@iblyeog_id/@iblyeog_ip/@sujeong_id/@sujeong_ip\` 를 그대로 받지 않는다 (본문에서 \`iblyeog_id = @id, sujeong_id = @id\`). 관리자 여부는 \`@isadmin\` (\`@is_admin\` 금지, Repository 키 \`isadmin = dto.CurrentPageIsAdmin\`). 비표준 이름은 작업자가 표준으로 고치는 순간 같은 SP 를 부르는 다른 화면을 깨뜨린다`
const phase2cPrompt = `SP 생성 에이전트다. 아래 지시를 따른다.

1. ${A.commandsRoot}\\phase2c\\instructions.md 를 읽어 지시를 확인한다.
2. SPEC의 SP 목록에 있는 모든 SP를 mcp__mssql__execute_sql(ToolSearch로 먼저 로드)로
   DB에 직접 생성한다:
   TOBE_ID: ${A.tobeId} / SUBPAGE: ${A.subpage}
   SPEC: ${SPEC_PATH}
   COMMANDS_ROOT: ${A.commandsRoot}

마이그레이션 로그 업데이트 금지(Phase 3 전담).${gateNote}${spProtectNote}${missingNote}${equivGenNote}${plSpGenNote}${prog('Phase2c — SP 생성')}${spStyleNote}`

// backendSkip=true(출력전용, 파라미터 전부 클라이언트 도출 가능)면 2a(백엔드)·2c(SP) 디스패치 자체를
// 생략한다 — Phase1이 SPEC에 "## 백엔드 생성 여부: 생략"을 이미 못박았으므로 opus 에이전트를 낭비하지 않는다.
// BuildReportPayload 경량 패턴(backendSkip=false)은 통상대로 2a를 돌리되 phase2a 쪽이 SP 없이 생성한다.
// ── GC-055 역전 생성: 2c(SP) → sp-signature[실측] → 2a ∥ 2b (시그니처 주입) → sig-compare[기계 대조] → 수정 ⟲1 ──
// 2a·2b·2c 를 SPEC 산문만 보고 동시에 만들면 서로의 결과를 못 봐 SP↔코드 불일치가 난다(작업자 수정 1~4위, 파일럿 128 diff 중 69).
// SP 를 먼저 확정하고 DB 에서 파라미터·결과 컬럼·타입·rowstate 분기를 실측해 2a/2b 에 넣고, 생성물을 같은 실측값과 대조한다.
// Workflow 본문은 셸·DB 를 못 쓰므로 도구 실행은 sonnet 에이전트가 대행하고 stdout 을 schema 로 회수한다.
const SPSIG_PATH = `${LOGS_DIR}/${A.tobeId}_SPSIG.json`
const SIGCMP_PATH = `${LOGS_DIR}/${A.tobeId}_SIGCMP.json`
const reusedSetP2 = new Set(reusedNames.map(bareSp))
const needs2c = !p1.backendSkip && (p1.spNames || []).some((n) => bareSp(n) && !reusedSetP2.has(bareSp(n)))
// 생성은 ASIS→TOBE 의미 번역 — 첫 통과 충실도가 재작업 루프 수를 좌우하므로 opus 고정
// (검증자 spec/sp-equivalence가 opus라 생성기가 더 약하면 verify→fix 루프가 늘어 총비용 증가)
// parallel()/agent() 는 실패를 null 로 resolve — 실패분만 1회 재시도. 재시도는 label 을 바꿔 호출한다
// (동일 prompt+opts 는 resume 캐시가 실패 결과를 그대로 반환).
const genWithRetry = async (key, label, prompt) => {
  let r = await agent(prompt, { label: L(label), phase: 'Phase2', model: 'opus' })
  if (r === null) {
    log(`Phase ${key} 실패 — 1회 재시도 (${PG})`)
    r = await agent(prompt, { label: L(`${label}-retry`), phase: 'Phase2', model: 'opus' })
  }
  return r
}

// 1) 2c — 신규 SP 가 하나라도 있을 때만 (전부 재사용·보호면 건너뜀)
if (needs2c) {
  const r2c = await genWithRetry('2c', 'phase2c-sp', phase2cPrompt)
  if (r2c === null) return { status: 'blocked', reason: 'PHASE2_FAILED', failed: ['2c'], gate, gateAutoFixed }
} else if (!p1.backendSkip) {
  log(`· Phase2c 건너뜀 — SPEC SP ${(p1.spNames || []).length}건 전부 재사용(GC-026 보호)`)
}

// 2) SP 실측 시그니처 (tools/sp-signature.py)
const SPSIG = {
  type: 'object', required: ['ran', 'spCount', 'missing', 'uncertain', 'compact'],
  properties: {
    ran: { type: 'boolean', description: '도구가 SPSIG_RESULT 줄을 출력했고 SKIP=1 이 아니면 true' },
    spCount: { type: 'integer', description: 'SPSIG_RESULT 의 SP= 값' },
    missing: { type: 'array', items: { type: 'string' }, description: 'MISSING: 줄의 SP 이름들 (없으면 빈 배열)' },
    uncertain: { type: 'array', items: { type: 'string' }, description: '"컬럼 타입 불명" note 가 붙은 SP 이름들' },
    compact: { type: 'string', description: 'SPSIG_RESULT 줄과 MISSING: 줄을 제외한 stdout 전문 — 한 글자도 바꾸지 말고 복사' },
  },
}
let spSig = { ran: false, spCount: 0, missing: [], uncertain: [], compact: '' }
if (!p1.backendSkip && (p1.spNames || []).length > 0) {
  const names = [...new Set((p1.spNames || []).map(bareSp).filter(Boolean))]
  const r = await agent(`SP 실측 시그니처 수집이다. **읽기 전용 — 어떤 파일·SP 도 만들거나 고치지 마라.**
Bash 로 아래 한 줄을 실행하고 stdout 을 그대로 StructuredOutput(SPSIG) 에 옮긴다 (요약·의역·재정렬 금지):
python "${TOOLS_DIR}/sp-signature.py" --names ${names.map((n) => `"${n}"`).join(' ')} --out "${SPSIG_PATH}"
- compact = SPSIG_RESULT 줄·MISSING: 줄을 제외한 출력 전문 · ran = SPSIG_RESULT 줄이 있고 SKIP=1 이 아니면 true
- spCount = SP= 값 · missing = MISSING: 줄의 이름들 · uncertain = "컬럼 타입 불명" note 가 붙은 SP${prog('Phase2 — SP 실측 시그니처')}`,
    { label: L('sp-signature'), phase: 'Phase2', agentType: 'general-purpose', model: 'sonnet', schema: SPSIG })
  if (r) spSig = r
  log(spSig.ran
    ? `· SP 실측 시그니처 — ${spSig.spCount}건${spSig.missing.length ? ` (DB 에 없음 ${spSig.missing.length}: ${spSig.missing.join(', ')})` : ''}${spSig.uncertain.length ? ` · 타입 불명 ${spSig.uncertain.length}` : ''}`
    : `⚠ ${PG} SP 실측 시그니처 실패(DB/pymssql) — SPEC 산문 기준으로 생성 (scan SIG-MISMATCH 가 사후 확인)`)
}
const spSigNote = !spSig.ran || !spSig.compact ? '' : `

## SP 실측 시그니처 (GC-055 — DB 에서 방금 읽은 값, SPEC 산문보다 우선)
- Repository 익명객체 키는 아래 params 와 **이름·개수 1:1** (=def 표시된 기본값 파라미터만 생략 가능). 없는 키 추가 금지.
- DTO 속성은 columns 를 **전부** snake→Pascal 로(chamyeo_yeobu→ChamyeoYeobu), TS interface 는 camelCase 로 전부. 철자 임의 변경 금지(gyeyag≠gyeyak).
- 타입은 columns 의 SQL 타입을 따른다: varchar/char→string, decimal/money→decimal(TS number), int→int(TS number), datetime→string.
- rowstate 분기가 있는 SP 는 호출 메서드 역할에 맞는 **상수** 를 넘긴다(분기 목록 밖 값 금지). "다중 결과셋" 표시는 GetProcMultiTable.
- 전체 JSON: ${SPSIG_PATH}
${spSig.compact}`

// 3) 2a ∥ 2b — 시그니처 주입
const gen = []
if (!p1.backendSkip) gen.push({ key: '2a', label: 'phase2a-backend', prompt: phase2aPromptOf(spSigNote) })
gen.push({ key: '2b', label: 'phase2b-frontend', prompt: phase2bPromptOf(spSigNote) })
const genResults = await parallel(gen.map((p) => () => genWithRetry(p.key, p.label, p.prompt)))
const failed = gen.filter((p, i) => genResults[i] === null).map((p) => p.key)
if (failed.length > 0) {
  return { status: 'blocked', reason: 'PHASE2_FAILED', failed, gate, gateAutoFixed }
}

// 4) 기계 대조 (tools/sig-compare.py) → High 가 있으면 산출물별 수정 1회 → 재대조
const SIGCMP = {
  type: 'object', required: ['ran', 'high', 'low', 'findings'],
  properties: {
    ran: { type: 'boolean', description: 'SIG_RESULT 줄이 있고 SKIP=1 이 아니면 true' },
    high: { type: 'integer', description: 'SIG_RESULT 의 CH= 값' },
    low: { type: 'integer', description: 'SIG_RESULT 의 LOW= 값' },
    findings: { type: 'array', items: { type: 'string' }, description: 'FAIL / LOW 로 시작하는 줄 전부, 원문 그대로' },
  },
}
const sigCmpPrompt = (tag) => `SP 시그니처 ↔ 생성 코드 기계 대조다. **읽기 전용 — 파일·SP 수정 금지.**
Bash 로 아래 한 줄을 실행하고 stdout 을 그대로 StructuredOutput(SIGCMP) 에 옮긴다:
python "${TOOLS_DIR}/sig-compare.py" ${A.tobeId} "${A.tobeRoot}" "${SPSIG_PATH}" --out "${SIGCMP_PATH}"
ran = SIG_RESULT 줄 존재(SKIP=1 이면 false) · high = CH= · low = LOW= · findings = FAIL/LOW 줄 전부 원문.${prog(`Phase2 — 시그니처 대조${tag}`)}`
let sigCmp = { ran: false, high: 0, low: 0, findings: [], rounds: 0 }
if (spSig.ran && !p1.backendSkip) {
  const c = await agent(sigCmpPrompt(''), { label: L('sig-compare'), phase: 'Phase2', agentType: 'general-purpose', model: 'sonnet', schema: SIGCMP })
  if (c) sigCmp = { ...c, rounds: 0 }
  if (sigCmp.ran && sigCmp.high > 0) {
    log(`· 시그니처 불일치 High ${sigCmp.high} / Low ${sigCmp.low} — 산출물별 수정 1회 (${PG})`)
    const front = sigCmp.findings.filter((f) => /\.ts:/.test(f))
    const back = sigCmp.findings.filter((f) => !/\.ts:/.test(f))
    const fixPrompt = (side, items) => `SP 시그니처 불일치 수정이다 (GC-055). 아래 결함을 **${side} 파일에서만** 고친다 — SP·SPEC 은 손대지 않는다(재사용 SP ALTER 금지 GC-026).
실측 시그니처(정답): ${SPSIG_PATH}   /   TOBE_ID: ${A.tobeId}   /   TOBE_ROOT: ${A.tobeRoot}
결함:
${items.map((f) => `- ${f}`).join('\n')}
원칙: FAIL 은 반드시 수정(속성 추가·철자 교정·타입 교정·익명객체 키 정정·rowstate 상수·GetProcMultiTable). LOW 중 "입력 겸용" 속성은 그대로 두고,
타입 LOW(숫자 컬럼→string)는 SP 타입에 맞춘다. 다른 파일·다른 서브페이지 수정 금지.${prog(`Phase2 — ${side} 시그니처 수정`)}`
    const fixes = []
    if (back.length) fixes.push(() => agent(fixPrompt('백엔드(Repository·DTO)', back), { label: L('2a-sig-fix'), phase: 'Phase2', model: 'opus' }))
    if (front.length) fixes.push(() => agent(fixPrompt('프론트(TS interface·TSX)', front), { label: L('2b-sig-fix'), phase: 'Phase2', model: 'opus' }))
    if (fixes.length) await parallel(fixes)
    const c2 = await agent(sigCmpPrompt(' 재검'), { label: L('sig-recompare'), phase: 'Phase2', agentType: 'general-purpose', model: 'sonnet', schema: SIGCMP })
    if (c2) sigCmp = { ...c2, rounds: 1 }
    log(sigCmp.high === 0
      ? `✔ 시그니처 재대조 통과 — Low ${sigCmp.low}`
      : `⚠ ${PG} 시그니처 불일치 잔존 High ${sigCmp.high} — Phase3·scan SIG-MISMATCH 로 인계`)
  } else if (sigCmp.ran) {
    log(`· 시그니처 대조 — High 0 (Low ${sigCmp.low})`)
  } else {
    log(`⚠ ${PG} 시그니처 대조 실패 — scan SIG-MISMATCH 가 사후 확인`)
  }
}
log(`✔ [3/4] Phase2 완료 · ${PG} — ${p1.backendSkip ? '프론트 2 (백엔드 생략)' : `${needs2c ? 'SP + ' : ''}백엔드 4 + 프론트 2${spSig.ran ? ` · 시그니처 ${spSig.spCount}건 대조(High ${sigCmp.high})` : ''}`}`)

// ───────────────────── Phase 3 — 갭 스캔 + 레이아웃 ─────────────────────

phase('Phase3')
log(`▶ [4/4] Phase3 · ${PG} — 갭 스캔 + SP 내용검증 + 레이아웃 적합성`)

const phase3Prompt = `마이그레이션 갭 스캔 에이전트다. 아래 지시를 따른다.

1. ${A.commandsRoot}\\phase3\\quick-ref.md 를 읽는다 (🔴 Critical → 🟡 High → 🟢 Low 순 검증).
   checklist.md 전체 로드 금지 — 판단이 갈리는 항목만 Grep/Read로 해당 섹션 조회.

2. SPEC을 읽는다: ${SPEC_PATH}

3. 이번에 생성된 ${p1.backendSkip ? '2개 파일(TS interface + TSX)' : '6개 파일'}을 읽어 SPEC과 대조한다:
   TOBE_ID: ${A.tobeId} / SUBPAGE: ${A.subpage} / NOTES: ${A.notes}
${p1.backendSkip ? `   - SPEC에 "## 백엔드 생성 여부: 생략 (출력전용)" 이 있으므로 Repository/Controller/Service/DTO·SP
     존재를 요구하지 않는다 — 없는 것이 정상이다. 대신 TSX의 ButtonModal params가 SPEC에 고정된
     조합식(ASIS ShowReport 인자 순서) 그대로 프론트에서 join되는지만 확인한다.
   - 5·5-1단계(SP 생성/내용 검증)는 건너뛴다 (SP 없음).` : `   - SPEC "## DB 메타 — SP 명명 고정" 존재·채움 확인. Repository·Phase 2c가 쓴 TOBE SP명이
     SPEC 목록과 일치하는지 검증.
   - Repository에 \`using Acme.App.Dac;\` 존재 확인 — 누락 시 즉시 추가.`}

4. 갭 발견 시 해당 파일을 즉시 직접 수정하고 마이그레이션 로그에 기록한다.
   ⚠️ 예외 — 아래 "재사용 SP 보호" 목록의 SP는 결함이 보여도 **ALTER 하지 않는다**(로그에 "보호 SP 결함(보고만)").
${p1.backendSkip ? '' : `
5. SP 생성 검증 — mcp__mssql__execute_sql(ToolSearch로 먼저 로드)로:
   exec appdb1.차세대_공통_프로시져함수명검색_조회 '{TOBE_ID 키워드}'
   SPEC SP 목록과 대조, 누락 SP는 직접 생성.
   ⚠️ Repository/SPEC이 호출하는 모든 TOBE SP명이 '차세대_' 접두사인지 확인 — '대학행정_'/'USP_'/'SF_NS_' 등
      비-차세대_ SP는 ASIS 시스템 잔재(1,206건 등)이지 TOBE SP가 아니다. "이미 존재/재사용"으로 호출돼 있으면
      즉시 결함 — 차세대_{program_nm} 가족을 프로시져함수명검색으로 뒤져 인덱싱(_조회_NN 등)에 이어붙여
      신규 생성하거나 기존 차세대_ SP로 교체한다 (sp-creation-rules §1-1, SID005_03 실증).

5-1. SP 내용 검증 (DB 내부 — scan.sh가 못 잡는 항목) — **이번 실행이 신규 생성한 SP에만 적용, 보호 SP 제외**:
   ① ASIS SF 잔존(KI-010): sys.sql_modules에서 sf_공통관리/SF_NS_COMM/sf_일반_/sf_공통_ 검색
      → 있으면 TOBE SF(sf_차세대_...)로 교체 후 ALTER PROCEDURE
   ② _조회 SP @rowstate 처리(KI-007 · sp-creation-rules §3 전략 A · GC-050): definition에 @rowstate 가 있으면 분기 수를 센다
      → 의미 있는 분기 2개 이상: **기본값을 붙이지 않는다**(필수 파라미터 유지 — sp-checker Rule 14 가 기본값을 High FAIL 로 본다).
        대신 Repository 의 모든 호출이 rowstate 를 명시 전달하는지 확인하고, 빠졌으면 Repository 를 고친다.
      → 단일 분기(또는 가드 1개): @rowstate 를 제거하고 해당 분기 본문만 남긴다. 기본값 'A' 로 500 을 회피하지 않는다.
   ③ 임시 테이블(KI-043): INTO # / SELECT INTO @tb 패턴 → 인라인 서브쿼리/CTE로 교체
`}
6. ${LOG_PATH} 에 ${p1.backendSkip ? '2개 파일' : '6개 파일 + SP'} 전체 변경 이력 업데이트 (이 에이전트 전담):
   파일 구조 변경 테이블${p1.backendSkip ? '' : '·SP 변경 테이블'}·컬럼명 변경 테이블.

7. 갭 0이 되면 로그 마지막에:
   ## 갭 스캔 결과
   - 대상 서브페이지: ${A.subpage}
   - 갭 항목 수: 0
   ⚠️ 완료 일시/소요 시간은 기록하지 않는다 (오케스트레이터 Step 4 담당).${prog('Phase3 — 갭 스캔·SP 검증')}${spProtectNote}${missingNote}${spStyleNote}`

const p3 = await agent(phase3Prompt, { label: L('phase3-gapscan'), phase: 'Phase3', model: 'opus', schema: PHASE3 })
if (p3 === null) {
  return { status: 'blocked', reason: 'PHASE3_FAILED', gate, gateAutoFixed }
}
log(`· 갭 스캔 — 갭 ${p3.gapCount}건${p3.fixedFiles.length ? `, ${p3.fixedFiles.length}파일 수정` : ''}`)

const layoutConfPrompt = `레이아웃 적합성 검증이다. SPEC(${SPEC_PATH})의 \`## 레이아웃 정답지\` TOBE 칸과
생성된 TSX(${p1.tsxPath})의 컴포넌트 순서를 1:1 대조해 위반 목록과 PASS/FAIL을 보고하라.
정답지 섹션이 없으면 pass=true + note="정답지 없음"으로 보고하라. 파일 수정 금지.${prog('Phase3 — 레이아웃 적합성 검증')}`

let layout = await agent(layoutConfPrompt, { label: L('layout-check'), phase: 'Phase3', agentType: 'layout-conformance-checker', schema: LAYOUT })

if (layout !== null && !layout.pass) {
  // 산문 Step 3.4-bis 동치: 1회 교정 → 재검증 (Workflow 본문은 직접 Edit 불가 — 교정 agent 사용)
  await agent(
    `TSX 레이아웃 순서 교정이다. ${p1.tsxPath} 의 컴포넌트 순서를
SPEC(${SPEC_PATH})의 \`## 레이아웃 정답지\` TOBE 칸 순서에 맞게 1회 교정하라.
위반 목록:
${JSON.stringify(layout.violations)}
순서 외 로직·props는 변경 금지.`,
    { label: L('layout-fix'), phase: 'Phase3', model: 'opus' }
  )
  layout = await agent(layoutConfPrompt, { label: L('layout-recheck'), phase: 'Phase3', agentType: 'layout-conformance-checker', schema: LAYOUT })
}

log(`✅ [4/4] 코어 완료 · ${PG} — 레이아웃 ${layout ? (layout.pass ? 'PASS' : `FAIL ${layout.violations.length}`) : 'N/A'}, SPEC ${A.tobeId}`)

// ───────────────────── 반환 ─────────────────────

// ───────────────────── 재사용 SP 보호 게이트 (GC-026 사후 실측) ─────────────────────
// Phase2c/Phase3 가 보호 목록을 지켰는지 modify_date 로 확인 — doc-only 규칙이 아니라 코어가 실측 강제한다.
let spProtect = { reused: reusedNames, altered: [], dbOk: spOwn.dbOk, checked: false }
if (reusedNames.length > 0) {
  const g = await agent(spGuardPrompt, { label: L('sp-guard'), phase: 'Phase3', agentType: 'general-purpose', model: 'sonnet', schema: SPGUARD })
  if (g) spProtect = { ...spProtect, altered: g.altered || [], dbOk: g.dbOk, checked: g.dbOk }
  if (spProtect.altered.length > 0) {
    log(`⚠ 재사용 SP 보호 위반 · ${PG} — ${spProtect.altered.map((a) => a.name).join(', ')} 의 modify_date 가 실행 중 변경됨 (GC-026). 사람 확인·원복 필요`)
  } else {
    log(`· 재사용 SP 보호 — ${reusedNames.length}건 무변경 확인${spProtect.checked ? '' : ' (DB 미연결 — 미확인)'}`)
  }
}

// ───────────── GC-034 — 참조 객체 존재 검사 (생성 후: 이번 실행이 만든 TOBE SP) ─────────────
// ① introduced: TOBE SP가 DB에 없는 테이블·SP를 참조(오타·추측 테이블·미생성 SP 호출) — ASIS 미존재 목록에 없던 것
// ② substituted: 사람 결정이 "원문 유지"인데 ASIS 미존재 객체 이름이 TOBE SP 본문에서 사라짐 → 다른 테이블로 치환 의심(VFC001형)
let missingPost = { checked: false, introduced: [], substituted: [], dynamicSqlSps: [] }
const reusedBare = new Set(reusedNames.map(bareSp))
const newSps = p1.backendSkip ? [] : [...new Set(p1.spNames.map(bareSp))].filter((n) => n && !reusedBare.has(n))
if (newSps.length > 0) {
  const MISSINGOBJ_POST = {
    ...MISSINGOBJ,
    required: [...MISSINGOBJ.required, 'stillReferenced'],
    properties: { ...MISSINGOBJ.properties, stillReferenced: { type: 'array', items: { type: 'string' }, description: '아래 "ASIS 미존재 객체" 중 대상 TOBE SP 본문에 이름이 그대로 남아 있는 것 (목록이 없으면 빈 배열)' } },
  }
  const asisMissingNames = missingPre.missing.map((m) => m.object)
  const postPrompt = missingObjPrompt(newSps, '생성 후 · TOBE SP') + (asisMissingNames.length === 0 ? `
stillReferenced 는 빈 배열로 보고한다.` : `
추가 절차 — ASIS 미존재 객체가 TOBE SP 본문에 그대로 남아 있는지:
  각 이름에 대해 SELECT COUNT(*) FROM sys.sql_modules WHERE object_id IN (대상 TOBE SP 의 OBJECT_ID들) AND definition LIKE N'%{이름의 마지막 세그먼트}%'
  → 1 이상이면 stillReferenced 에 넣는다.
ASIS 미존재 객체: ${asisMissingNames.join(', ')}`)
  const r = await agent(postPrompt, { label: L('missing-obj-post'), phase: 'Phase3', agentType: 'general-purpose', model: 'sonnet', schema: MISSINGOBJ_POST })
  if (r && r.dbOk) {
    const known = new Set(asisMissingNames.map((n) => n.split('.').pop().toLowerCase()))
    // 한계: 결정 문장 하나로 전체 판정 — "A는 대체, B는 유지"처럼 섞이면 A도 치환 의심으로 뜬다(경고일 뿐, 사람 확인으로 해소)
    const keep = !A.missingObjDecision || /유지|그대로|keep/i.test(A.missingObjDecision)
    missingPost = {
      checked: true,
      introduced: r.missing.filter((m) => m.kind !== 'external-db' && !known.has(m.object.split('.').pop().toLowerCase())),
      substituted: keep ? asisMissingNames.filter((n) => !(r.stillReferenced || []).some((s) => s.split('.').pop().toLowerCase() === n.split('.').pop().toLowerCase())) : [],
      dynamicSqlSps: r.dynamicSqlSps || [],
    }
    if (missingPost.introduced.length > 0) log(`⚠ ${PG} 생성 SP가 DB에 없는 객체 참조 — ${missingPost.introduced.map((m) => `${m.object}←${m.referencedBy}`).join(', ')} (실행 시 Invalid object name, GC-034)`)
    if (missingPost.substituted.length > 0) log(`⚠ ${PG} ASIS 미존재 객체가 TOBE SP에서 사라짐 — ${missingPost.substituted.join(', ')} (다른 테이블로 치환 의심, 사람 확인 필요 — GC-034)`)
    if (missingPost.introduced.length === 0 && missingPost.substituted.length === 0) log(`· 참조 객체 존재 검사(생성 후) — TOBE SP ${newSps.length}건 이상 없음`)
  } else {
    log(`⚠ ${PG} 참조 객체 존재 검사(생성 후) 실패 — 미검사`)
  }
}

return {
  status: 'ok',
  specPath: SPEC_PATH,
  missingObj: { asis: missingPre.missing, external: missingPre.external || [], ack: !!A.missingObjAck, decision: A.missingObjDecision || '', ...missingPost },  // GC-034 — introduced/substituted 비어있지 않으면 ⚠️ 사람 확인
  equiv: { dbOk: equiv.dbOk, same: equiv.same, cross: equiv.cross.length },  // GC-053 — same 이 남으면 로그에 "등가 SP" 절
  plSp,            // GC-054 — {given, listed, notInList[], unused[]}: notInList 가 있으면 게이트 축 F 가 정정했는지 확인, given=false 면 Step 0 미조회
  facts: { given: !!FACTS_PATH, path: FACTS_PATH },   // GC-055 — Step 0 facts-pack 전달 여부
  spSig: { ran: spSig.ran, spCount: spSig.spCount, missing: spSig.missing, uncertain: spSig.uncertain, path: SPSIG_PATH },   // GC-055 — 실측 시그니처
  sigCmp: { ran: sigCmp.ran, high: sigCmp.high, low: sigCmp.low, rounds: sigCmp.rounds, path: SIGCMP_PATH },   // GC-055 — high>0 잔존이면 ⚠ 로그·tracker notes
  spProtect,       // GC-026 — {reused[], altered[], dbOk, checked}: altered 비어있지 않으면 ⚠ 재사용 SP 보호 위반(사람 확인)
  menuName: p1.menuName,
  spNames: p1.spNames,
  asisFile: p1.asisFile,
  tsxPath: p1.tsxPath,
  difficulty: p1.difficulty,
  backendSkip: p1.backendSkip,       // true면 tracker Phase2a/2c를 "⏭ 생략(출력전용)"으로 표기
  backendSkipReason: p1.backendSkipReason,
  userCond: { asis: p1.userCondCount, specRows: p1.userCondRows, gap: userCondGap },  // GC-033 — gap=true면 tracker notes에 "⚠️ 권한분기 누락의심" 표기
  gate,           // null이면 게이트 미실행(트리거 미해당 또는 specVerify=false)
  gateLite,        // 강화#6 — 무거운 게이트 스킵 시 돈 초경량 체크 결과(null=미실행). escalate=true면 무거운 게이트로 승격됨
  gateAutoFixed,   // true면 tracker/log에 "⚠️ SPEC게이트 자동수정" 표시 필요
  p3,
  layout,          // 재검증 후에도 !pass면 tracker에 "⚠️ 레이아웃 FAIL N" 표기 필요
}
