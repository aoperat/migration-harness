export const meta = {
  name: 'verify-fix-core',
  description: 'migrate-asis 수정 루프 코어 — scan.sh(검출→수정→재검출) + C# 컴파일 검사(검사→수정→재검사) 결정론 고정',
  phases: [
    { title: 'Scan', detail: 'phase3/scan.sh 실행 → Critical/High 잔존 시 1회 수정 → 재실행' },
    { title: 'CSCompile', detail: 'tools/cs-compile-check.sh 업무 프로젝트 단독 컴파일 → 이 화면 오류 시 1회 수정 → 재검사' },
    { title: 'Build', detail: 'dotnet build → 오류 시 수정 → 재빌드 (MAIN·활성 시만, 최대 2회)' },
  ],
}

// ⚠️ 정본 규칙: Step 3.4(scan.sh)·3.5(C# 컴파일 — GC-031) "검사→실패시 수정→재검사 N회" 루프의 정본은
//    이 파일이다 (2026-07-28 정본 역전). 폴백 산문은 legacy-prose.md [LEGACY-B] — back-port는 선택.
//    부수효과가 큰 Step 5(빌드)·Step 7(Playwright)은 의도적으로 제외 — 롤백 난이도 때문(강화보고서 #4 주석).
//
// 위치: 코어(migrate-asis-core.js)가 Phase 1~3.4-bis 까지 끝낸 직후의 tail 워크플로.
//       산문 경로 그대로(Step 3.4 → 3.5 → [선택]Step 5 빌드)를 코드 루프로 대체하되, 재시도 횟수를 코드 상수로 고정한다.
//       Build 페이즈는 buildEnabled=true 이고 subpage=MAIN 일 때만 — 산문 Step 5(STEP5_BUILD_ENABLED·MAIN 한정)와 동일 게이트.
//       buildEnabled 전달 시 메인 루프는 산문 Step 5 를 건너뛴다(이중 빌드 방지).
//
// args (메인 루프가 전달):
//   tobeId, subpage('MAIN'|'_NN'), submodule(선택 — GC-031 이후 미사용, 하위호환으로 수용만),
//   commandsRoot, tobeRoot, logsRoot, dryRun(boolean),
//   buildEnabled(boolean, 기본 false — Build 페이즈 on/off = EXEC_STEP5 전달),
//   solutionName(선택, 기본 'LEGACYSOLUTION2026.sln')

// args 방어 파싱 (core.js / verifier-core.js 와 동일 원칙 — JSON 문자열 도달 가능)
const A = typeof args === 'string' ? JSON.parse(args) : (args ?? {})
if (A.dryRun) return { status: 'dryrun', argsSeen: Object.keys(A).sort() }

const REQUIRED_ARGS = ['tobeId', 'subpage', 'commandsRoot', 'tobeRoot', 'logsRoot']
const missingArgs = REQUIRED_ARGS.filter((k) => A[k] === undefined || A[k] === '')
if (missingArgs.length > 0) return { status: 'blocked', reason: 'ARGS_INVALID', missingArgs }

// 재시도 횟수 — 산문과 동일하게 코드 상수로 고정 (LLM이 "한 번 더 돌릴까" 재해석 불가)
const SCAN_FIX_RETRIES = 1
const LSP_FIX_RETRIES = 1
const BUILD_FIX_RETRIES = 2   // 산문 Step 5 "최대 2회"와 동일

// Build 페이즈는 MAIN + 활성 시만 (산문 Step 5 = STEP5_BUILD_ENABLED + MAIN 한정). 서브페이지는 솔루션 단위 빌드 대상 아님.
const buildEnabled = A.buildEnabled === true && A.subpage === 'MAIN'
const TOBE_SLN = A.solutionName || 'LEGACYSOLUTION2026.sln'

const PG = A.tobeId
const L = (s) => `${PG}·${s}`
const SCAN_LOG = `${A.logsRoot}/${A.tobeId}_SCAN.log`
const LOG_PATH = `${A.logsRoot}/${A.tobeId}_MIGRATE_LOG.md`

// ── 실시간 진행상황 파일 (GC-021) — migrate-asis-core.js 와 동일 규약 ──
const STATUS_PATH = `${A.logsRoot}/${A.tobeId}_STATUS.md`.replace(/\\/g, '/')
const prog = (name) => `

[진행기록 — 필수] 이 작업의 시작·완료를 진행상황 파일에 남긴다 (타임라인 append 전용 — 다른 내용 작성 금지):
· 첫 행동으로 Bash 1회:   echo "- [$(date '+%H:%M')] ▶ ${name} 시작" >> "${STATUS_PATH}"
· 최종 보고 직전 Bash 1회: echo "- [$(date '+%H:%M')] ✔ ${name} 완료" >> "${STATUS_PATH}"`
log(`■ ${PG} 수정 루프 코어 시작 (scan ${SCAN_FIX_RETRIES}회 + C# 컴파일 ${LSP_FIX_RETRIES}회 결정론 고정)`)

// ───────────────────────── 출력 schema ─────────────────────────

// scan.sh 실행 결과 — 에이전트가 Bash 로 scan.sh 를 돌리고 PASS/FAIL·심각도를 파싱해 보고
const SCAN = {
  type: 'object',
  required: ['ran', 'pass', 'fail', 'criticalHigh', 'low', 'summary'],
  properties: {
    ran: { type: 'boolean', description: 'scan.sh 가 실제로 실행됐으면 true. 스크립트 부재·실행불가면 false' },
    pass: { type: 'integer', description: 'SCAN_SUMMARY 줄의 pass= 값' },
    fail: { type: 'integer', description: 'SCAN_SUMMARY 줄의 fail= 값' },
    criticalHigh: { type: 'integer', description: 'SCAN_SUMMARY 줄의 critical_high= 값' },
    low: { type: 'integer', description: 'SCAN_SUMMARY 줄의 low= 값' },
    summary: { type: 'string', description: '잔존 FAIL 핵심 한 줄 (없으면 "전부 PASS")' },
    failTitles: { type: 'array', items: { type: 'string' }, description: 'Critical/High FAIL 항목 제목들 (수정 대상). 없으면 빈 배열' },
  },
}

// C# 컴파일 검사 결과 (GC-031) — 에이전트는 tools/cs-compile-check.sh 를 실행해 **요약줄 원문**과 OWN_ERROR 라인만 넘긴다.
// 판정(ran/own/other/reason)은 JS 가 요약줄을 정규식으로 직접 파싱한다 — LLM 파싱 오류로 ✅ 가 나오는 경로 차단(리뷰 M1).
// 반환 키는 하위호환을 위해 `lsp` 를 유지한다(메인 루프 migrate-asis.md 가 lsp/lspResidual 을 읽음).
// ⚠️ 종전 lsp_diagnostics_directory 는 확장자 기본값이 .ts/.tsx/.js/.jsx 라 .cs 를 한 파일도 검사하지 않았다 —
//    "C# 오류 0건"은 검사 0건의 착시였고, 대상 경로(10.Server)도 저장소에 존재하지 않았다.
const LSP = {
  type: 'object',
  required: ['summaryLine', 'errors'],
  properties: {
    summaryLine: { type: 'string', description: '로그의 "CS_COMPILE_SUMMARY " 로 시작하는 줄 원문 그대로(가공 금지). 없으면 빈 문자열' },
    errors: { type: 'array', items: { type: 'string' }, description: '"OWN_ERROR " 로 시작하는 라인에서 접두어를 뗀 원문들. 없으면 빈 배열' },
    note: { type: 'string', description: '▶ 컴파일 라인의 프로젝트 경로 · ORPHAN_FILE/NONSTANDARD 라인 요약 한 줄. 없으면 빈 문자열' },
  },
}

// 요약줄 → 판정 (JS 결정론). 요약줄이 없거나 형식이 틀리면 미검사.
const parseCsSummary = (res) => {
  const line = (res && res.summaryLine) || ''
  const m = line.match(/CS_COMPILE_SUMMARY\s+ran=(\d)\s+own_errors=(\d+)\s+other_errors=(\d+)\s+projects=(\d+)\s+elapsed=(\d+)s\s+reason=([\w-]+)/)
  if (!m) return { ran: false, errorCount: 0, otherErrors: 0, reason: res === null ? 'agent-dead' : 'no-summary', errors: [], note: (res && res.note) || '' }
  const [, ran, own, other, , elapsed, reason] = m
  const r = { ran: ran === '1', errorCount: Number(own), otherErrors: Number(other), reason, errors: (res.errors || []), note: `${(res.note || '').trim()} (${elapsed}s)`.trim() }
  if (!r.ran) { r.errorCount = 0 }
  return r
}

// dotnet build 결과 — 에이전트가 빌드를 돌리고 성공/오류를 집계해 보고 (산문 Step 5 판단 규칙 동일)
const BUILD = {
  type: 'object',
  required: ['ran', 'succeeded', 'errorCount', 'errors'],
  properties: {
    ran: { type: 'boolean', description: 'dotnet build 가 실제 실행됐으면 true. 실행불가면 false' },
    succeeded: { type: 'boolean', description: "출력에 'Build succeeded' 포함이면 true. 'Error(s)'/'Build FAILED'면 false" },
    errorCount: { type: 'integer', description: 'CS 오류(Error) 개수. 성공이면 0' },
    errors: { type: 'array', items: { type: 'string' }, description: '오류 요약(CS코드·파일·메시지). 없으면 빈 배열' },
    summary: { type: 'string', description: '빌드 결과 한 줄. 없으면 빈 문자열' },
  },
}

// ───────────────────────── Phase 1 — scan.sh 검출→수정→재검출 ─────────────────────────

phase('Scan')

const scanRunPrompt = `scan.sh 실행·집계 에이전트다. 읽기 전용 집계 — 소스 파일을 수정하지 마라.
다음 Bash 를 그대로 실행하고 결과를 파싱해 StructuredOutput(SCAN)으로 보고한다:

  bash "${A.commandsRoot}/phase3/scan.sh" ${A.tobeId} 2>&1 | tee "${SCAN_LOG}"

집계 — scan.sh 말미의 기계용 요약줄 **SCAN_SUMMARY 1줄만** 파싱한다
(개별 PASS/FAIL 라인은 ANSI 색코드 포함이라 grep 카운트 불가 — 사용 금지):
  SCAN_LINE=$(grep -m1 '^SCAN_SUMMARY ' "${SCAN_LOG}")
  pass         = pass= 값
  fail         = fail= 값
  criticalHigh = critical_high= 값
  low          = low= 값
  failTitles   = 로그에서 FAIL [Critical] / FAIL [High] 라인의 제목 텍스트만 추출
                 (예: sed 's/\\x1b\\[[0-9;]*m//g' "${SCAN_LOG}" | grep -E '^\\s*FAIL \\[(Critical|High)\\]')
scan.sh 가 없거나 실행 불가(SCAN_SUMMARY 줄 부재)면 ran=false 로 보고(다른 수치는 0). 추정 금지 — 실제 로그 기준.
(진행기록 echo 는 소스 수정이 아니다 — 허용) ${prog('Step3.4 — scan.sh 검사')}`

const scanFixPrompt = (scan) => `마이그레이션 갭 수정 에이전트다(scan.sh Critical/High 재수정 1회). 아래 scan 위반만 고친다.
대상: ${A.tobeId} / SUBPAGE: ${A.subpage}
COMMANDS_ROOT: ${A.commandsRoot}
scan 로그: ${SCAN_LOG}
Critical/High 위반(${scan.criticalHigh}건):
${JSON.stringify(scan.failTitles)}

규칙: ① ${A.commandsRoot}/phase3/quick-ref.md 의 해당 규칙으로 ${A.tobeId} 생성 파일만 수정한다.
② Low 는 건드리지 않는다(Critical/High 우선). ③ 다른 화면 파일·서브페이지 수정 금지.
④ 재검사하지 마라(코어가 재실행). ⑤ 수정 내역을 ${LOG_PATH} 에 한 줄 남긴다.

## ⛔ 재사용 SP 불가침 (GC-026 / GC-029 — 이 루프의 최우선 금지)
scan FAIL 중 **SP 본문 규칙**(SQL 키워드 대소문자·한글 alias·기능어·임시테이블·스키마 누락·CASE 포맷 등)은
DB의 기존 SP를 고치고 싶게 만든다. **그 유혹이 정확히 이 루프의 사고 경로다** — 실제로 2026-08-28 VED001_01 에서
재사용 SP \`차세대_산학_..._공사및용역요구등록_저장\` 이 이 단계에서 ALTER 재배포되어 GC-026 을 위반했다.

절차(SP 관련 FAIL 을 하나라도 고치기 전에 **반드시** 수행):
1. ToolSearch select:mcp__mssql__execute_sql 로 도구를 로드하고, 대상 SP의 생성일을 조회한다:
   SELECT name, CONVERT(varchar(23), create_date, 121) AS create_date FROM sys.procedures WHERE name = N'{SP명}'
2. **create_date 가 오늘(이 실행일)보다 이전이면 → 재사용 SP다. ALTER·DROP·\`create or alter\` 재실행을
   포함해 어떤 배포도 절대 금지한다.** "로직 변경 없음", "포맷만 정리", "헤더 주석만" 도 전부 금지.
   → 고치지 말고 ${LOG_PATH} 에 \`- [보호 SP 결함(보고만)] {SP명} — {위반 내용} (GC-026 재사용 SP, 미수정)\` 한 줄만 남긴다.
3. create_date 가 오늘이면(이번 Phase 2c 가 만든 신규 SP) 수정해도 된다.
4. DB 조회가 실패해 판별할 수 없으면 **수정하지 않는다**(안전측). 같은 형식으로 보고만 남긴다.

정말 SP 로직을 바꿔야 하면 원본을 건드리지 말고 \`_NN\` 인덱스 사본을 신규 생성한 뒤 Repository 호출을
그쪽으로 돌린다(sp-creation-rules.md §8). 프론트/백엔드 파일(.tsx/.ts/.cs) 수정에는 이 제약이 없다.${prog('Step3.4 — scan 결함 수정')}`

let scan = await agent(scanRunPrompt, { label: L('scan-run'), phase: 'Scan', agentType: 'general-purpose', model: 'haiku', schema: SCAN })
if (scan === null) {
  return { status: 'blocked', reason: 'SCAN_AGENT_DEAD' }
}
if (!scan.ran) {
  log(`· scan.sh 미실행(스크립트 부재/실행불가) — 건너뜀`)
} else {
  log(`· scan 1차 — PASS ${scan.pass} / FAIL ${scan.fail} (Critical·High ${scan.criticalHigh} / Low ${scan.low})`)
  for (let i = 0; i < SCAN_FIX_RETRIES && scan.criticalHigh > 0; i++) {
    log(`· scan Critical/High ${scan.criticalHigh}건 → 수정 ${i + 1}/${SCAN_FIX_RETRIES}회 후 재실행`)
    await agent(scanFixPrompt(scan), { label: L(`scan-fix-${i + 1}`), phase: 'Scan', model: 'opus' })
    scan = await agent(scanRunPrompt, { label: L(`scan-rescan-${i + 1}`), phase: 'Scan', agentType: 'general-purpose', model: 'haiku', schema: SCAN })
    if (scan === null) return { status: 'blocked', reason: 'SCAN_RESCAN_DEAD' }
    log(`· scan 재실행 — PASS ${scan.pass} / FAIL ${scan.fail} (Critical·High ${scan.criticalHigh} / Low ${scan.low})`)
  }
  if (scan.criticalHigh > 0) log(`⚠ scan Critical/High ${scan.criticalHigh}건 잔존 — tracker 에 "⚠️ FAIL" 표기 필요(중단 안 함)`)
}

// ───────────────────────── Phase 2 — C# 컴파일 검사→수정→재검사 (GC-031) ─────────────────────────

phase('CSCompile')

// commandsRoot = {WORKSPACE}/.claude/commands/migrate-asis → tools 는 3단계 위
const slash = (p) => String(p).replace(/\\/g, '/').replace(/\/+$/, '')   // 끝 역슬래시가 bash 닫는 따옴표를 먹는 문제 방지(리뷰 L4)
const CS_CHECK = `${slash(A.commandsRoot)}/../../../tools/cs-compile-check.sh`
const CS_TOBE_ROOT = slash(A.tobeRoot)
const csLog = (tag) => `${slash(A.logsRoot)}/${A.tobeId}_CSCOMPILE${tag}.log`

const lspRunPrompt = (tag) => `C# 컴파일 검사 실행 에이전트다. 읽기 전용 — 소스를 수정하지 마라.
다음 Bash 를 **그대로 1회** 실행한다:

  bash "${CS_CHECK}" "${CS_TOBE_ROOT}" ${A.tobeId} 300 2>&1 | tee "${csLog(tag)}"

(이 스크립트는 ${A.tobeId} 백엔드 .cs 가 속한 업무 .csproj 하나만 재컴파일한다 — 솔루션 빌드 아님, 보통 수~수십 초.
 LSP·lsp_diagnostics 도구는 쓰지 마라 — .cs 를 검사하지 못한다.)

보고(StructuredOutput) — **해석·판정하지 말고 원문만** 옮긴다:
  summaryLine = 로그의 "CS_COMPILE_SUMMARY " 로 시작하는 줄 **원문 그대로** (없으면 빈 문자열)
  errors      = "OWN_ERROR " 로 시작하는 라인들에서 접두어만 뗀 원문 (없으면 빈 배열)
  note        = "▶ 컴파일:" 라인의 프로젝트 경로, ORPHAN_FILE / NONSTANDARD 라인이 있으면 그 파일명 — 한 줄
⏱ 시간상자(GC-023 계승): 스크립트 실행은 1회만. 재시도·대기 금지(스크립트 내부 timeout).
(진행기록 echo 는 소스 수정이 아니다 — 허용) ${prog('Step3.5 — C# 컴파일 검사')}`

const lspFixPrompt = (lsp) => `C# 컴파일 오류 수정 에이전트다. 아래 컴파일 오류는 모두 ${A.tobeId} 화면 파일에서 난 것이다:
${JSON.stringify(lsp.errors)}
원문 로그: ${csLog('')} — "OWN_ERROR " 라인이 수정 대상 전부다(위 목록이 비었거나 잘렸으면 로그를 직접 읽어라).
${A.tobeId}Controller/Service/Repository/Dto.cs 만 수정한다. 네임스페이스·using 누락·타입 불일치·문법 오류 등.
다른 화면·공통 파일은 수정하지 않는다(다른 파일 오류 ${lsp.otherErrors ?? 0}건은 기존 결함 — 손대지 마라).
⚠️ 참조 프로젝트(공통·Systems)의 API 가 없다는 오류(CS0246/CS1061/CS0117)는 참조 DLL 이 낡아서일 수 있다 — 해당 API 가
참조 프로젝트 **소스**에 실재하면 화면 코드를 바꾸지 말고 로그에 "참조 DLL stale 의심"으로만 남겨라(정상 코드 훼손 금지).
SP 본문은 수정 대상이 아니다. 재검사하지 마라(코어가 재실행). 수정 내역을 ${LOG_PATH} 에 한 줄 남긴다.${prog('Step3.5 — C# 컴파일 오류 수정')}`

let lsp = parseCsSummary(await agent(lspRunPrompt(''), { label: L('cs-compile'), phase: 'CSCompile', agentType: 'general-purpose', model: 'haiku', schema: LSP }))
let csRecheckFailed = null   // 수정 후 재검사가 미검사로 끝나면 수정 전 1차 결과를 보존(리뷰 M4)
if (!lsp.ran) {
  log(`· C# 컴파일 미검사 — ${lsp.reason} ${lsp.note}`)
} else {
  log(`· C# 컴파일 1차 — 이 화면 오류 ${lsp.errorCount}건 / 기존 파일 오류 ${lsp.otherErrors}건 (${lsp.reason})`)
  for (let i = 0; i < LSP_FIX_RETRIES && lsp.errorCount > 0; i++) {
    log(`· C# 컴파일 오류 ${lsp.errorCount}건 → 수정 ${i + 1}/${LSP_FIX_RETRIES}회 후 재검사`)
    await agent(lspFixPrompt(lsp), { label: L(`cs-fix-${i + 1}`), phase: 'CSCompile', model: 'opus' })
    const re = parseCsSummary(await agent(lspRunPrompt(`_recheck${i + 1}`), { label: L(`cs-recheck-${i + 1}`), phase: 'CSCompile', agentType: 'general-purpose', model: 'haiku', schema: LSP }))
    if (!re.ran) {
      csRecheckFailed = { before: lsp.errorCount, reason: re.reason }
      log(`⚠ 수정 후 재검사 미검사(${re.reason}) — 수정 전 오류 ${lsp.errorCount}건을 잔존으로 유지`)
      break
    }
    lsp = re
    log(`· C# 컴파일 재검사 — 이 화면 오류 ${lsp.errorCount}건 (${lsp.reason})`)
  }
  if (lsp.errorCount > 0) log(`⚠ C# 컴파일 오류 ${lsp.errorCount}건 잔존 — 로그에 "⚠️ 잔여 오류" 기록 필요(중단 안 함)`)
  if (lsp.reason === 'masked-by-other') log(`⚠ 기존 파일 오류 ${lsp.otherErrors}건이 본문 진단을 막음 — 이 화면 컴파일 판정 불가(⚠️ 표기)`)
}

// ───────────────────────── Phase 3 — dotnet build 검증→수정→재빌드 (MAIN·활성 시만) ─────────────────────────

phase('Build')

const buildRunPrompt = `dotnet 빌드 집계 에이전트다. 읽기 전용 집계 — 소스를 수정하지 마라.
다음 Bash 를 그대로 실행하고 결과를 파싱해 StructuredOutput(BUILD)으로 보고한다:

  cd "${A.tobeRoot}" && dotnet build ${TOBE_SLN} --no-restore 2>&1 | tail -80

판단(산문 Step 5 규칙):
  'Build succeeded' 포함 → succeeded=true, errorCount=0
  'Error(s)' 또는 'Build FAILED' 포함 → succeeded=false, CS 오류를 errors 로 집계(errorCount)
빌드 실행 자체가 불가(명령 오류·솔루션 부재)면 ran=false. 추정 금지 — 실제 출력 기준.
(진행기록 echo 는 소스 수정이 아니다 — 허용) ${prog('Step5 — dotnet build')}`

const buildFixPrompt = (build) => `빌드 오류 수정 에이전트다. 아래 dotnet build 오류를 분석하고 ${A.tobeId} 관련 .cs 파일만 수정한다:
${JSON.stringify(build.errors)}
대상: Controller·Service·Repository·DTO (${A.tobeRoot} 내 ${A.tobeId} 관련). 네임스페이스·using 누락·타입 불일치·문법 오류 등.
다른 화면의 기존 파일은 수정하지 않는다. 재빌드하지 마라(코어가 재실행). 수정 내역을 ${LOG_PATH} 에 한 줄 남긴다.${prog('Step5 — 빌드 오류 수정')}`

let build = null
if (!buildEnabled) {
  log(`· Build 건너뜀 (${A.subpage !== 'MAIN' ? '서브페이지 — 솔루션 빌드 대상 아님' : 'buildEnabled=false'})`)
} else {
  build = await agent(buildRunPrompt, { label: L('build-run'), phase: 'Build', agentType: 'general-purpose', model: 'haiku', schema: BUILD })
  if (build === null) {
    // 빌드 집계 死 — 산문도 빌드 실패를 중단 조건으로 보지 않음. 차단하지 않고 미상으로 진행.
    log(`· Build 집계 에이전트 응답 없음 — 미상 처리(중단 안 함)`)
    build = { ran: false, succeeded: false, errorCount: 0, errors: [], summary: '집계 에이전트 死' }
  } else if (!build.ran) {
    log(`· Build 미실행(명령 오류/솔루션 부재) — ${build.summary || '사유 없음'}`)
  } else {
    log(`· Build 1차 — ${build.succeeded ? '성공' : `실패(오류 ${build.errorCount})`}`)
    for (let i = 0; i < BUILD_FIX_RETRIES && !build.succeeded; i++) {
      log(`· Build 오류 ${build.errorCount}건 → 수정 ${i + 1}/${BUILD_FIX_RETRIES}회 후 재빌드`)
      await agent(buildFixPrompt(build), { label: L(`build-fix-${i + 1}`), phase: 'Build', model: 'opus' })
      const re = await agent(buildRunPrompt, { label: L(`build-rebuild-${i + 1}`), phase: 'Build', agentType: 'general-purpose', model: 'haiku', schema: BUILD })
      if (re !== null) build = re   // 재빌드 死면 직전 결과 유지(보수적)
      log(`· Build 재빌드 — ${build.succeeded ? '성공' : `실패(오류 ${build.errorCount})`}`)
    }
    if (!build.succeeded) log(`⚠ Build 자동수정 후에도 실패 — tracker build='⚠️' 표기 필요(중단 안 함)`)
  }
}

// ───────────────────────── 반환 ─────────────────────────

const scanResidual = scan && scan.ran ? scan.criticalHigh : 0
// 수정 후 재검사가 미검사로 끝났으면 수정 전 오류 수를 잔존으로 유지(리뷰 M4)
const lspResidual = csRecheckFailed ? csRecheckFailed.before : (lsp.ran ? lsp.errorCount : 0)
// 컴파일 판정 한 칸 — 메인 루프 상태표 "C# 컴파일 (Step 3.5)" 행 값.
// ✅ 는 ran=1·own=0·other=0·reason=ok 일 때만 (리뷰 M1). 그 외는 전부 ❌/⚠️ 로 드러낸다.
const csCompile = csRecheckFailed ? `⚠️ 수정 후 재검사 실패 (${csRecheckFailed.reason}, 수정 전 오류 ${csRecheckFailed.before})`
  : lsp.reason === 'orphan-file' || lsp.reason === 'no-csproj' ? '❌ 컴파일 제외 파일 (csproj 미포함)'
  : lsp.reason === 'nonstandard-names' ? '❌ 비표준 파일명'
  : lsp.reason === 'no-cs-files' ? '⚠️ 백엔드 C# 파일 없음'   // 메인 루프: backendSkip=true 면 ⏭ 로 치환
  : !lsp.ran ? `⚠️ 미검사 (${lsp.reason})`
  : lsp.errorCount > 0 ? `❌ 오류 ${lsp.errorCount}`
  : lsp.reason === 'masked-by-other' || lsp.otherErrors > 0 ? `⚠️ 판정불가 (기존 오류 ${lsp.otherErrors})`
  : lsp.reason === 'ok' ? '✅ 오류 0'
  : `⚠️ 미검사 (${lsp.reason})`
// 산문 Step 5.5 동치 — 성공/자동수정성공='✅', 자동수정후에도실패='⚠️'. 미실행(스킵·死)이면 null(메인 루프가 산문 Step 5 수행)
const buildResult = !buildEnabled || !build || !build.ran ? null : (build.succeeded ? '✅' : '⚠️')
log(`✅ 수정 루프 완료 · ${PG} — scan 잔존 ${scanResidual} / C# 컴파일 ${csCompile}${buildResult ? ` / build ${buildResult}` : ''}`)

return {
  status: 'ok',
  scan: scan ? { ran: scan.ran, pass: scan.pass, fail: scan.fail, criticalHigh: scan.criticalHigh, low: scan.low, summary: scan.summary } : null,
  // 키 이름 lsp 는 하위호환 유지 — 내용은 C# 컴파일 검사(GC-031)
  lsp: { ran: lsp.ran, errorCount: lsp.errorCount, otherErrors: lsp.otherErrors ?? 0, reason: lsp.reason || '', note: lsp.note || '', recheckFailed: !!csRecheckFailed },
  csCompile,      // 상태표 "C# 컴파일 (Step 3.5)" 행 값 그대로
  csCompileLog: csLog(''),
  build: build ? { ran: build.ran, succeeded: build.succeeded, errorCount: build.errorCount, summary: build.summary || '' } : null,
  scanResidual,   // >0 이면 tracker 에 "⚠️ FAIL N" 표기 필요
  lspResidual,    // >0 이면 로그에 "⚠️ 잔여 오류 N" 표기 필요
  buildResult,    // '✅'/'⚠️' = tracker build 컬럼 값. null = 빌드 미수행(메인 루프가 산문 Step 5 수행)
  scanLog: SCAN_LOG,
}
