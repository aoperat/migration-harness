export const meta = {
  name: 'migrate-asis-core-continue',
  description: 'migrate-asis 코어 이어서 실행 (Phase1 캐시/수동SPEC정정 이후 Gate재검증→Phase2→Phase3)',
  phases: [
    { title: 'GateRecheck', detail: '수동 정정한 SPEC 재검증' },
    { title: 'Phase2', detail: '백엔드·프론트·SP 병렬 생성' },
    { title: 'Phase3', detail: '갭 스캔 + 레이아웃 적합성' },
  ],
}

// migrate-asis-core.js의 Gate 게이트 CRITICAL 잔존으로 오케스트레이터가 SPEC을 수동 정정한 뒤
// 이어서 실행하는 1회용 연속 스크립트다. Phase1(SPEC 생성)은 이미 완료·정정되었으므로 건너뛰고
// p1 결과값(args.p1)을 그대로 받아 Gate 재검증부터 재개한다.
const A = typeof args === 'string' ? JSON.parse(args) : (args ?? {})
if (A.dryRun) return { status: 'dryrun', argsSeen: Object.keys(A).sort() }

const REQUIRED_ARGS = ['tobeId', 'subpage', 'notes', 'commandsRoot', 'tobeRoot', 'specsRoot', 'logsRoot', 'dbPath', 'p1']
const missingArgs = REQUIRED_ARGS.filter((k) => A[k] === undefined || A[k] === '')
if (missingArgs.length > 0) return { status: 'blocked', reason: 'ARGS_INVALID', missingArgs }

const p1 = A.p1
const SPEC_PATH = `${A.specsRoot}/${A.tobeId}_SPEC.md`
const LOG_PATH = `${A.logsRoot}/${A.tobeId}_MIGRATE_LOG.md`
const PG = A.tobeId
const L = (s) => `${PG}·${s}`

log(`■ ${PG} 이어서 실행 — Phase1 캐시(난이도 ${p1.difficulty}, SP ${p1.spNames.length}건) + 수동 SPEC 정정 반영`)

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
          detail: { type: 'string' },
          recommendation: { type: 'string' },
        },
      },
    },
  },
}
const PHASE3 = {
  type: 'object',
  required: ['gapCount', 'fixedFiles'],
  properties: {
    gapCount: { type: 'integer' },
    fixedFiles: { type: 'array', items: { type: 'string' } },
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
    pass: { type: 'boolean' },
    violations: { type: 'array', items: { type: 'string' } },
    note: { type: 'string' },
  },
}

// ───────────────────── Gate 재검증 (오케스트레이터 수동 정정 결과 확인) ─────────────────────

phase('GateRecheck')
log(`▶ GateRecheck · ${PG} — 오케스트레이터가 수동 정정한 SPEC 재검증`)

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
축 D(GC-033 — 권한·사용자조건 분기): ASIS의 COMMCookies.APP_*·IsAdmin·IsYesanAdmin 분기(phase1/quick-ref.md 수집 grep)가
SPEC \`### 권한·사용자조건 분기표\`에 빠짐없이 한 행씩 있는지, 각 행의 TOBE 조건이 올바른 세그먼트인지
(APP_EobmuBuCd→hagbu2, APP_EobmuSosogCd→sosog2, APP_EobmuCheoCd→daehag2 — user.eobmuSosog 합본 문자열 비교는 Critical),
Visible/Enabled·else 분기·코드 목록이 원문과 같은지 대조하라. 누락 행은 Critical로 보고하라.
SPEC이 "없음/미사용"이라 단정한 조건·필터·파라미터를 ASIS 원본과 교차하고,
확정 TOBE SP 본문을 mssql로 조회해 @str 필드수·파라미터·필터·원천이 이 화면용인지 확인하라.
SPEC·코드·SP를 수정하지 마라. 결함별 severity·근거·SPEC 수정 권고를 StructuredOutput으로 보고하라.`

let gate = await agent(specVerifierPrompt, { label: L('spec-gate-recheck2'), phase: 'GateRecheck', agentType: 'spec-verifier', schema: GATE })
if (gate === null) {
  return { status: 'blocked', reason: 'GATE_FAILED' }
}
log(`· Gate 재검증 — Critical ${gate.critical} / High ${gate.high} / Low ${gate.low}`)
if (gate.critical > 0) {
  return { status: 'blocked', reason: 'GATE_CRITICAL', gate, gateAutoFixed: false }
}
log(`✔ Gate 통과 — Critical 0`)

// ───────────────────── Phase 2 — 병렬 생성 ─────────────────────

phase('Phase2')
log(p1.backendSkip
  ? `▶ Phase2 · ${PG} — 프론트만 생성 (백엔드 생략: ${p1.backendSkipReason})`
  : `▶ Phase2 · ${PG} — 백엔드·프론트·SP 병렬 생성 (opus ×3)`)

const gateNote = gate && gate.findings.length > 0
  ? `\n\n## SPEC 게이트 결과 (Gate — 생성 시 반드시 반영)\n${JSON.stringify(gate.findings)}`
  : ''

const phase2aPrompt = `백엔드 파일 생성 에이전트다. 아래 지시를 따른다.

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
다른 서브페이지 파일 생성 금지.${gateNote}`

const phase2bPrompt = `프론트엔드 파일 생성 에이전트다. 아래 지시를 따른다.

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
다른 서브페이지 파일 생성 금지.${gateNote}`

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
const PL_PY = String(A.commandsRoot || '').replace(/\\/g, '/').split('/.claude/')[0] + '/tools/program-list/pl.py'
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

마이그레이션 로그 업데이트 금지(Phase 3 전담).${gateNote}${spProtectNote}${spStyleNote}`

const P2 = []
if (!p1.backendSkip) P2.push({ key: '2a', label: 'phase2a-backend', prompt: phase2aPrompt })
P2.push({ key: '2b', label: 'phase2b-frontend', prompt: phase2bPrompt })
if (!p1.backendSkip) P2.push({ key: '2c', label: 'phase2c-sp', prompt: phase2cPrompt })

let results = await parallel(P2.map((p) => () => agent(p.prompt, { label: L(p.label), phase: 'Phase2', model: 'opus' })))

for (let i = 0; i < P2.length; i++) {
  if (results[i] === null) {
    log(`Phase ${P2[i].key} 실패 — 1회 재시도 (${PG})`)
    results[i] = await agent(P2[i].prompt, { label: L(`${P2[i].label}-retry`), phase: 'Phase2', model: 'opus' })
  }
}
const failed = P2.filter((p, i) => results[i] === null).map((p) => p.key)
if (failed.length > 0) {
  return { status: 'blocked', reason: 'PHASE2_FAILED', failed, gate, gateAutoFixed: false }
}
log(`✔ Phase2 완료 · ${PG} — ${p1.backendSkip ? '프론트 2 (백엔드 생략)' : '백엔드 4 + 프론트 2 + SP'}`)

// ───────────────────── Phase 3 — 갭 스캔 + 레이아웃 ─────────────────────

phase('Phase3')
log(`▶ Phase3 · ${PG} — 갭 스캔 + SP 내용검증 + 레이아웃 적합성`)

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
   ⚠️ 완료 일시/소요 시간은 기록하지 않는다 (오케스트레이터 Step 4 담당).${spProtectNote}${spStyleNote}`

const p3 = await agent(phase3Prompt, { label: L('phase3-gapscan'), phase: 'Phase3', model: 'opus', schema: PHASE3 })
if (p3 === null) {
  return { status: 'blocked', reason: 'PHASE3_FAILED', gate, gateAutoFixed: false }
}
log(`· 갭 스캔 — 갭 ${p3.gapCount}건${p3.fixedFiles.length ? `, ${p3.fixedFiles.length}파일 수정` : ''}`)

const layoutConfPrompt = `레이아웃 적합성 검증이다. SPEC(${SPEC_PATH})의 \`## 레이아웃 정답지\` TOBE 칸과
생성된 TSX(${p1.tsxPath})의 컴포넌트 순서를 1:1 대조해 위반 목록과 PASS/FAIL을 보고하라.
정답지 섹션이 없으면 pass=true + note="정답지 없음"으로 보고하라. 파일 수정 금지.`

let layout = await agent(layoutConfPrompt, { label: L('layout-check'), phase: 'Phase3', agentType: 'layout-conformance-checker', schema: LAYOUT })

if (layout !== null && !layout.pass) {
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

log(`✅ 코어 완료 · ${PG} — 레이아웃 ${layout ? (layout.pass ? 'PASS' : `FAIL ${layout.violations.length}`) : 'N/A'}, SPEC ${A.tobeId}`)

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

return {
  status: 'ok',
  specPath: SPEC_PATH,
  spProtect,       // GC-026 — {reused[], altered[], dbOk, checked}: altered 비어있지 않으면 ⚠ 재사용 SP 보호 위반(사람 확인)
  menuName: p1.menuName,
  spNames: p1.spNames,
  asisFile: p1.asisFile,
  tsxPath: p1.tsxPath,
  difficulty: p1.difficulty,
  backendSkip: p1.backendSkip,
  backendSkipReason: p1.backendSkipReason,
  gate,
  gateLite: null,
  gateAutoFixed: false,
  p3,
  layout,
}
