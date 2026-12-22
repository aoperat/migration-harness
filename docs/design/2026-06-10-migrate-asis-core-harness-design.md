# migrate-asis 코어 하네스 설계 (병행 도입)

- 작성일: 2026-06-10
- 작성자: user07
- 상태: 설계 승인 대기 → 구현 계획(writing-plans) 예정
- 관련: `.claude/commands/migrate-asis.md`, `.claude/commands/migrate-asis-verifier.md`

---

## 1. 배경 / 문제

`migrate-asis` 본체는 이미 멀티에이전트지만, **오케스트레이션이 markdown 산문으로 기술되고 메인 루프 LLM이 매번 해석·실행**한다. 즉 오케스트레이션 자체가 비결정론적이며, 그 취약점을 사람이 방어 문구로 패치해 왔다:

- "두 Task 호출을 **단일 메시지**에 포함해 병렬로 시작한다" — 직렬화 방지 반복 경고
- "출력 계약 블록을 **그대로 주입**하라. 빠뜨리지 마라" — verifier가 "Done"만 반환해 리포트 회수 실패한 사고(`feedback_verifier_agent_output_contract`)
- "각 단계 완료 후 멈추지 않는다", "개별 단계 내 재확인 금지" — 단계 누락·중도 정지 방지

이 방어 문구들은 산문 오케스트레이션의 구조적 약점을 드러낸다. 본 설계는 **신뢰성**을 목적으로, 비결정론 오케스트레이션을 `Workflow` 도구의 코드 제어흐름으로 고정한다.

## 2. 목표 / 비목표

**목표**
- 오케스트레이션 신뢰성: 병렬 직렬화·게이트 누락·출력계약 누락·단계 누락을 코드로 제거.
- 회귀 위험 격리: 기존 산문 경로를 보존한 채 플래그로 병행.

**비목표**
- 속도/병렬 극대화(부수 효과로만 취함).
- 다중 페이지 fan-out(후속 과제 — 동일 코어 재사용 가능).
- 지식 자산(규칙/KI) 변경.

## 3. 범위 — 코어만 하네스

| 메인 루프 (산문 유지) | Workflow 코어 (신규, 결정론) |
|---|---|
| Step 0 설정·DB확인·START_TIME | Phase 1 분석→SPEC 생성 |
| (코어 호출) | Phase 1.4 layout-sample-producer |
| | Phase 1.5 spec-verifier 게이트 (author→review 1회) |
| | Phase 2 2a·2b·2c `parallel()` |
| | Phase 3 갭스캔 |
| | 3.4-bis layout-conformance |
| Step 3.4 scan.sh | (결과 객체 반환) |
| Step 3.5 LSP | |
| Step 4/4.5 date·tracker(sqlite) | |
| Step 5~7 빌드·등록·Playwright | |

### 핵심 트릭 — 코어는 `agent()`만, Bash 0건
Workflow 스크립트 본문은 Bash를 직접 실행하지 못한다. 따라서 **코어 경계를 "에이전트 디스패치 단계"에만 긋는다.**
- 산문에서 Bash로 하던 **SPEC 존재확인·게이트 트리거(난이도 grep)** 는 **Phase 1 agent의 schema 반환**으로 대체한다.
- scan.sh와 layout-conformance는 산문상 인접하나 **상호 독립**(정규식 vs 컴포넌트 순서)이므로, layout-conformance를 코어 끝에 두고 scan.sh를 메인이 그 뒤에 실행해도 결과가 동일하다.
- 결과: 코어 Workflow는 100% `agent()` 호출로 구성되어 Bash 제약과 충돌하지 않는다.

## 4. 코어 제어흐름 (의사코드)

```js
// args = 메인 루프가 Step 0에서 넘긴 config + 파싱 인자 전부
//   (TOBE_ID, ASIS_ID, ASIS_BASE_ID, SUBPAGE, TOBE_PATH, NOTES, START_TIME,
//    *_ROOT 경로들, ASIS_FILE, specVerify 플래그 등)
const p1 = await agent(phase1Prompt, {schema: PHASE1})
if (!p1.specCreated) return {status:'blocked', reason:'SPEC_MISSING'}

await agent(layoutSampleProducerPrompt)                       // 1.4

const gateRun = args.specVerify && (p1.difficulty>=3 || p1.reuseSP || p1.needsConfirm)
let gate = null
if (gateRun) {
  gate = await agent(specVerifierPrompt, {schema: GATE})      // 1.5 검증
  if (gate.critical > 0) {
    await agent(specFixPrompt, {model:'opus'})                // author (별도 에이전트)
    gate = await agent(specVerifierPrompt, {schema: GATE})    // review 1회
    if (gate.critical > 0) return {status:'blocked', reason:'GATE_CRITICAL', gate}
  }
}

// 게이트 findings(High 잔존 등)는 SPEC 파일 첨부 대신 Phase 2 프롬프트에 직접 주입
// (Workflow 본문은 파일 쓰기 불가 — 또한 프롬프트 주입이 "생성자가 안 읽을 수 없는" 더 강한 전달)
const gateNote = gate ? JSON.stringify(gate.findings) : '없음'
let [r2a, r2b, r2c] = await parallel([                        // 병렬 구조적 보장
  () => agent(phase2aPrompt(gateNote)),
  () => agent(phase2bPrompt(gateNote)),
  () => agent(phase2cPrompt(gateNote))
])
// parallel()은 실패 agent를 null로 resolve — 실패분만 1회 재시도, 잔존 시 중단
const retry = [[r2a,'2a'],[r2b,'2b'],[r2c,'2c']].filter(([r]) => r === null)
for (const [, key] of retry) { /* 해당 phase2 agent 재디스패치 1회 */ }
if (/* 재시도 후에도 null 잔존 */) return {status:'blocked', reason:'PHASE2_FAILED', failed:[...]}

const p3 = await agent(phase3Prompt, {schema: PHASE3})        // 갭스캔

let layout = await agent(layoutConfPrompt, {schema: LAYOUT})  // 3.4-bis
if (!layout.pass) {                                           // 산문 동치: 1회 교정 → 재검증
  await agent(layoutFixPrompt(layout.violations))
  layout = await agent(layoutConfPrompt, {schema: LAYOUT})    // 잔존 FAIL은 결과에 그대로 실어 반환
}

return {status:'ok', specPath, menuName:p1.menuName, spNames:p1.spNames, gate, p3, layout}
```

산문이 "잊지 말라"고 반복하던 분기/병렬/재시도가 `if`·`parallel`·루프로 고정되어 누락이 불가능해진다.

**재검토(2026-06-10)에서 보강된 3가지**
1. **게이트 결과 전달**: Workflow 본문은 파일 쓰기 불가 → 산문의 "SPEC에 게이트 섹션 Edit 첨부"를 **Phase 2 프롬프트 직접 주입**으로 대체. `{TOBE_ID}_SPECGATE.md` 저장은 반환된 gate 객체로 메인 루프가 수행.
2. **Phase 2 실패 처리**: `parallel()`은 실패를 null로 resolve(예외 아님) → null 검사 + 실패분 1회 재시도 + 잔존 시 `blocked` 반환을 명시.
3. **layout FAIL 교정 루프**: 산문 Step 3.4-bis의 "1회 교정 후 재검증"을 교정 agent로 코어에 포함 (Workflow 본문이 직접 Edit 불가하므로).

## 5. 에이전트 출력 계약 (schema)

산문 verifier의 "출력계약 블록 주입"을 `schema`로 대체한다. 본문 반환 누락 자체가 불가능.

- `PHASE1`: `{ specCreated, difficulty, reuseSP, needsConfirm, menuName, spNames[], asisFile, tsxPath }` — Bash grep 트리거 대체. asisFile·tsxPath는 후속 에이전트(1.4 정답지·3.4-bis 레이아웃)의 경로 입력
- `GATE`: `{ critical, high, low, findings[] }`
- `PHASE3`: `{ gapCount, fixedFiles[] }`
- `LAYOUT`: `{ pass, violations[] }`

(생성 단계 2a/2b/2c는 산출물이 파일이므로 schema 불필요 — 완료/실패만 확인.)

**알려진 약점 — 게이트 트리거의 자기보고 의존**: 산문은 SPEC 텍스트를 grep("신규 생성 금지|기존.*SP.*호출", "확인 필요|추정 금지" 등)으로 검사하지만, 본 설계는 Phase 1 에이전트의 자기보고로 대체한다. 누락 위험을 줄이기 위해 `reuseSP`/`needsConfirm` schema 필드 description에 산문의 grep 판정 기준 문구를 그대로 명시한다(예: "SPEC에 '기존 SP 호출/신규 생성 금지/이미 DB에 존재' 취지를 적었으면 true"). A/B 검증 시 산문 grep 결과와 자기보고 일치 여부를 비교 항목에 포함한다.

## 6. 진입점 — 병행 (Strangler Fig)

- `config.md`에 `USE_HARNESS` 플래그 추가(`config.md.example` 동기화). 기본 `false`.
- `/migrate-asis` 본체는 Step 0에서 플래그를 읽어 분기:
  - `true` → Workflow 코어 호출
  - `false` → 기존 산문 Phase 1~3 (현행 그대로)
- 산문 경로는 **한 줄도 삭제하지 않는다.** 검증 누적 후 기본값을 `true`로 전환, 문제 시 플래그만 내려 즉시 롤백.
- Workflow 도구 opt-in 정당성: 커맨드 본문이 "USE_HARNESS=true면 Workflow 호출"을 명시하므로 "slash command instructions tell you to call Workflow" 조건을 만족.

## 7. 중단 신호 / 사용자 게이트

코어는 중단을 **throw가 아닌 `return {status:'blocked', reason}`** 로 표현하고, 메인 루프가 status를 보고 산문의 기존 중단 메시지(ARGS_INVALID / SPEC_MISSING / GATE_FAILED / GATE_CRITICAL / PHASE2_FAILED / PHASE3_FAILED)를 출력한다. DB 연결 실패는 코어 호출 전 Step 0(메인)에서 차단되므로 코어 진입 자체가 없다.

코어가 파일로 남기지 못하는 기록(`{TOBE_ID}_SPECGATE.md`, 게이트/레이아웃 요약의 로그 반영)은 **반환 객체를 받은 메인 루프가** 기존 산문 절차대로 Write/Edit 한다.

## 8. 지식 자산 불변

`phase1/quick-ref.md`·`phase2*/rules/*`·`phase3/checklist.md`·`refs/*`·`agents/*.md` 는 수정하지 않는다. 각 `agent()` 프롬프트가 기존 산문이 쓰던 프롬프트 텍스트를 거의 그대로 담아 그 파일들을 읽게 한다.

부수 개선: 커스텀 에이전트(layout-sample-producer·spec-verifier·layout-conformance-checker)는 `agent(..., {agentType})` 옵션으로 직접 지정한다. 산문의 "`subagent_type` 미인식 시 general-purpose 폴백 + 정의 본문 프롬프트 앞 첨부" 우회가 코어 경로에서는 불필요해진다.

## 9. 비기능 요건 — 토큰 영향

토큰의 대부분은 서브에이전트의 생성 작업(ASIS 읽기 + 규칙 로드 + 6파일 + SP)이며 두 방식이 동일하다. 변하는 건 오케스트레이션 층뿐이다.

| 항목 | 방향 |
|---|---|
| 서브에이전트 생성 작업 | 변화 없음 (전체의 대부분) |
| 메인 루프 오케스트레이션 판단 | 감소 (LLM 판단 → 코드 분기) |
| 메인 루프 컨텍스트 누적(Phase 1~3 중간 결과) | 확실히 감소 (작은 결과 JSON만 수신) |
| 출력계약 | schema가 주입 블록 대체, 드문 재시도와 거의 상쇄 |
| 실패→재실행 | 크게 감소 (`resume` 캐시 히트) |
| 다중 페이지 | 감소 (`pipeline()`로 메인 컨텍스트 비부풀) |

- 단건 1회 성공: 거의 동일~소폭 감소(약 −5~10%).
- 실패/재작업·대량 처리: 더 큰 감소. 단 **resume 캐시는 같은 세션 내에서만 유효** — 세션을 새로 열어 재실행하면 캐시 이득은 없다(그래도 산문 대비 손해는 아님).
- 손해 시나리오 사실상 없음(schema 재시도 정도, 미미).

## 10. 검증 / 롤백 전략

- A/B: 동일 페이지를 산문/하네스 양쪽으로 실행해 6파일·SP·게이트 결과 동치 확인.
- 롤백: `USE_HARNESS=false` 한 줄.
- 전환 기준: N건(예: 5~10건) 무회귀 확인 후 기본값 `true`.

## 11. 미해결 / 후속

- 다중 페이지 fan-out(`migrate-asis-parallel`의 하네스화) — 동일 코어를 `pipeline()`으로 감싸는 후속 과제.
- Workflow 서브에이전트에서 `mcp__mssql` 가용성 PoC 확인(헤드리스 인증 경고 대응) — 구현 1단계에서 검증.
