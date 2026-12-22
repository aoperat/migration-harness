# migrate-asis LangGraph 오케스트레이션 — 설계

- 작성일: 2026-10-02
- 상태: 설계 승인(섹션 1~4) → 문서 리뷰 대기
- 범위: 하위 프로젝트 ①+② — 코어(Phase 1~3) + Step 3.4~7 전체를 LangGraph(Python)로 구현
- 범위 밖: ④ 다중 페이지 배치(Send 팬아웃·부모 단위 직렬화), ⑤ 관측 연동(Langfuse/LangSmith/Studio)

---

## 1. 배경과 목표

현재 `/migrate-asis`는 두 층이다.

| 구간 | 현재 구현 | 문제 |
|---|---|---|
| Phase 1→게이트→Phase 2→Phase 3 | `.claude/workflows/migrate-asis-core.js` | 재개가 `-core-continue.js`·`-resume-from-gate.js`로 분화, 스크립트가 파일 쓰기·시계 불가 |
| Step 3.4·3.5 | `verify-fix-core.js` | 셸 실행·집계를 haiku 에이전트가 대행 (ANSI 집계 오판·no-summary 오판 실사고) |
| Step 3.6~7 | `migrate-asis.md` 산문(메인 LLM 해석 실행) | 단계 누락·오해석 위험, 토큰 소모 |
| Step 4.7 | `verifier-core.js` | VERIFY.md를 오케스트레이터 LLM이 작성 |

목표:
1. 실행 순서·재시도·상태를 **코드(그래프)** 가, 판단을 **LLM 노드**가, 지식을 **DB/문서**가 갖는다.
2. 단일 checkpoint 기반 재개(어느 노드든), 게이트 Critical 잔존 시 interrupt→사람 판단→같은 실행 재개.
3. 판단이 필요 없는 LLM 호출(9종)을 코드 노드로 대체.
4. 기존 Workflow 경로와 **병행** 운영 후 동등성 확인 시 정본 전환.

## 2. 결정 사항

| 항목 | 결정 | 근거 |
|---|---|---|
| LLM 실행 | `claude -p` 서브프로세스 | API 키 없음 — 로그인된 CLI 사용. `--json-schema`·`--mcp-config`·`--session-id` 지원 확인(CLI 2.1.286). **`--agent`는 쓰지 않는다** — `--json-schema`와 함께 쓰면 structured_output이 비므로(실측) 에이전트 본문을 `--append-system-prompt`, 내장 도구를 `--tools`로 주입 |
| 언어 | Python (LangGraph) | checkpoint/interrupt 성숙, `tools/`가 Python |
| 구조 | 단일 StateGraph + 하위 그래프 **빌더 함수** 4개 (B안 수정) | 기존 JS 5개와 경계 1:1 유지. compiled subgraph로 넣으면 병렬 부분실패 resume 시 성공 형제까지 재실행됨(LangGraph 1.2.12 실측) → `add_core(g, deps, entry, exit_)`처럼 노드를 메인 그래프 하나에 등록. verifier 단독 실행은 같은 빌더로 별도 그래프 구성 |
| 전환 | 병행 후 전환 (`USE_LANGGRAPH` 토글) | 병행 기간 정본=JS, 드리프트 검사로 동기화 |
| DB 읽기 | pyodbc + 기존 `tools/.db-config.json` (ConnectionString) | `sp-viewer.py`와 동일 패턴, gitignore 기존 |
| DB 쓰기 | LLM 노드 경유 mssql MCP 유지 | MCP 서버의 `backup_before_modify` 보존 |
| checkpoint | `state/orchestrator.db` (SqliteSaver) | `migration.db` 잠금 경합·dump 오염 회피 |

기각: A안(단일 평면 그래프 — 테스트·재사용 불리), C안(노드가 Workflow 호출 — 셸에서 Workflow 직접 호출 불가, LLM 재오케스트레이션이 되어 이득 없음).

## 3. 아키텍처

```
orchestrator/
├─ __main__.py              CLI: run | resume | status | graph
├─ config.py                config.md 파싱 (경로·EXEC 플래그) + tools/.db-config.json
├─ state.py                 MigrationState(TypedDict + reducer), 노드 출력 Pydantic 모델
├─ runner/claude_cli.py     LLM 노드 실행기 (+ FakeRunner: 테스트용)
├─ prompts/*.md.j2          JS 템플릿 리터럴 → Jinja2 (병행 기간 정본은 JS)
├─ schemas/*.json           PHASE1·GATE·GATE_LITE·AUTOFIX·PHASE3·LAYOUT·SPOWN·SPGUARD·
│                           FINDINGS·VERDICT·TRIAGE·FIXRES·RECHECK·RESOLVE·BUILD (JS 정의 이관)
├─ adapters/
│   ├─ mssql.py             읽기 전용: SELECT 1 / sys.procedures 스냅샷·modify_date / taa005m count
│   ├─ shell.py             scan.sh · cs-compile-check.sh · dotnet build · grep (ANSI 제거 후 요약줄 파싱)
│   ├─ tracker.py           migration.db UPSERT/UPDATE (busy_timeout 30s), db-render-views, db-dump
│   └─ logs.py              STATUS 타임라인, MIGRATE_LOG 자리표시 치환, VERIFY/ORPHAN/SPECGATE.md, 최종 상태표
├─ graphs/ core.py · verify_fix.py · verifier.py · post.py · main.py
├─ tools/prompt_drift.py    JS↔템플릿 드리프트 검사 (Node 하네스)
├─ tests/                   pytest (단위·그래프·드리프트)
└─ requirements.txt         langgraph, langgraph-checkpoint-sqlite, pydantic>=2, jinja2, jsonschema, pyodbc, pytest
```

가상환경 `orchestrator/.venv` (gitignore). Python 3.14에서 의존성 휠 설치 실패 시 3.12 venv로 대체.

### 3.1 LLM 노드 실행기 (`runner/claude_cli.py`)

```
claude -p <렌더링 프롬프트> --output-format json --json-schema <schemas/X.json 내용>
  --model opus|sonnet|haiku  [--append-system-prompt <agent 본문> --tools <frontmatter 내장도구>]
  [--mcp-config orchestrator/mcp.json] --strict-mcp-config(항상) --setting-sources project,local
  --permission-mode bypassPermissions --session-id <uuid4>
```

- cwd = 워크스페이스 루트. `orchestrator/mcp.json`은 mssql(`app_sql_server.py`)·playwright 서버를 명시 — mssql MCP가 `ACME.AI2026` 경로에만 등록된 문제 회피. 파일은 PC별 경로라 gitignore + `mcp.json.example` 추적.
- 결과 JSON의 `structured_output`을 Pydantic 검증 후 반환. `total_cost_usd`·`duration_ms`·`usage`·`session_id`를 `metrics`에 기록.
- **실패 판정**: 타임아웃 / exit≠0 / `structured_output` 부재(schema 지정 노드) / 검증 실패 → 같은 노드 **1회 재시도**(코드 상수), 그래도 실패면 `NodeFailed` 결과 객체 반환(예외 아님 — 라우팅이 처리).
- schema 없는 노드(생성·수정류)는 exit 0 + 비어있지 않은 result면 성공.
- 타임아웃 상수: opus 생성·분석 40분 / 검증 agentType 25분 / 기타 sonnet·haiku 15분.

## 4. 그래프

표기: **[C]** 코드 노드, **[L]** LLM 노드, ⟲N 재시도 상한(코드 상수).

### 4.1 메인

```
preflight[C] → core ─┬ blocked/paused → finalize[C]
                     └ ok → verify_fix → reachability[C] → record[C]
                            → verifier(VERIFY_AFTER) → cs_recompile[C](filesChanged에 .cs 시, 보고만)
                            → build(STEP5) → register(형식A+MAIN) → playwright(STEP7) → finalize[C]
```

- **preflight[C]**: 인자 파싱(형식 A/B — `migrate-asis.md` 인자 규칙 동일), 필수값 검증(`ARGS_INVALID`), `SELECT 1`(실패 `DB_FAIL`), START_TIME, STATUS 초기화, 잠금 획득(§5.5).
- **reachability[C]** (Step 3.6): `taa005m` count + `apps/**/*.tsx` 참조 grep(자기 파일 제외). 미연결이면 `fix-logs/{TOBE_ID}_ORPHAN.md` 작성 — 탐지 전용. 형식 A + MAIN(이후 register가 taa005m 행을 만들 예정)은 이 시점 판정을 `등록 대기`로 두고 **finalize가 register 후 taa005m count를 재조회해 확정**한다(산문 "Step 6 등록 시 자동 ✅" 동치 — 순서상 3.6이 6보다 앞서 생기는 오판 방지).
- **record[C]** (Step 4·4.5): PHASE3_END_TIME, MIGRATE_LOG 자리표시(생성 완료 일시·파일 크기·토큰 추정·검증 완료 일시) 치환, tracker UPSERT(backendSkip이면 phase2a/2c='⏭', scan 수치는 verify_fix 결과).
- **finalize[C]**: ok면 tracker 갱신(build/register/playwright), MIGRATE_LOG 최종 완료·소요 시간, `db-render-views.sh --in-place`, `db-dump.sh`. 공통으로 최종 상태표(`migrate-asis.md` "최종 상태 표" 형식) 파일·`{TOBE_ID}_RESULT.json` 작성, STATUS 종료 줄, 잠금 해제. blocked·paused는 그래프 밖 CLI가 같은 결과 파일 작성기(`adapters/logs.py`)로 처리하며 tracker·view는 갱신하지 않는다(현행 동일, §5.3).

### 4.2 core (Phase 1~3)

```
phase1[L opus,PHASE1] → spec_check[C] → answer_key[L layout-sample-producer] → gate_route[C]
  gate_route: specVerify && (difficulty>=3 || reuseSP || needsConfirm) → spec_gate
              specVerify && 미해당 → gate_lite[C] → (escalate → spec_gate | 통과 → sp_ownership)
              !specVerify → sp_ownership
  spec_gate[L spec-verifier,GATE] → critical>0 → spec_autofix[L opus,AUTOFIX]
     → gate_confirm[L spec-verifier,GATE] (수정확인형, autofix 보고 회수 실패 시 전수 프롬프트)
     → critical>0 → ⏸ interrupt (§5.4)
  → sp_ownership[C] (backendSkip 또는 spNames 비면 건너뜀)
  → phase2 병렬{2a[L opus] · 2b[L opus] · 2c[L opus]} (backendSkip면 2b만) — 각 ⟲1
  → phase3[L opus,PHASE3] → layout_check[L layout-conformance-checker,LAYOUT]
     → !pass → layout_fix[L opus] → layout_recheck[L] (⟲1)
  → sp_guard[C] (재사용 SP 있을 때)
```

- **spec_check[C]**: SPEC 파일 존재 확인(`SPEC_MISSING`), `reuseSP`=`신규 생성 금지|기존.*SP.*호출|이미 DB에 존재`, `needsConfirm`=`확인 필요|추정 금지|재확인` 정규식 재산출(LLM 보고값 덮어씀), 화면명 추출.
- **gate_lite[C]**: 단정어 카운트(`없음|미사용|불필요|해당없음|해당 없음`), `## DB 메타 — SP 명명 고정` 채움 여부, 요청 SUBPAGE 상세 섹션 바이트. escalate 조건은 JS 프롬프트와 동일(dbMeta 미충족 / 바이트<600 / 단정≥8 && 바이트 작음).
- **gate 결과 병합**: 수정확인 재검증 통과 시 1차 High/Low를 findings에 병합(JS GC-024 동치) → Phase2 프롬프트 `gateNote`로 주입.
- **sp_ownership[C]/sp_guard[C]**: `sys.procedures` name·create_date·modify_date(`CONVERT(varchar(23),…,121)`) 스냅샷 → 종료 후 modify_date 비교, 변경·DROP을 `sp_protect.altered`로. 보호 목록은 2c·phase3·verifier fix 프롬프트에 주입(GC-026).

### 4.3 verify_fix (Step 3.4·3.5)

```
scan[C] → criticalHigh>0 → scan_fix[L opus] → scan[C]   (⟲1)
→ cs_compile[C] → 자기 오류>0 → cs_fix[L opus] → cs_compile[C]   (⟲1)
```

- scan: `bash {COMMANDS_ROOT}/phase3/scan.sh {TOBE_ID}` → `{LOGS_ROOT}/{TOBE_ID}_SCAN.log`, ANSI 제거 후 `SCAN_SUMMARY` 줄만 파싱. 줄 부재 시 `ran=false`.
- cs_compile: `bash tools/cs-compile-check.sh {TOBE_ROOT} {TOBE_ID} 300` → `{TOBE_ID}_CSCOMPILE{tag}.log`, `CS_COMPILE_SUMMARY` 파싱. 상태 문자열(`✅ 오류 0` / `❌ 오류 N` / `❌ 컴파일 제외 파일` / `❌ 비표준 파일명` / `⚠️ 판정불가` / `⚠️ 미검사(사유)` / `⏭ 백엔드 없음`)은 verify-fix-core.js 규칙 그대로. `⚠️ 백엔드 C# 파일 없음`은 backendSkip=true일 때만 `⏭`, 아니면 `❌ 백엔드 파일 누락`.
- **빌드는 여기서 하지 않는다** — §4.5 단일 위치.

### 4.4 verifier (Step 4.7)

```
(메인: core state 인계 → resolve 생략 | 단독: resolve[L sonnet,RESOLVE] → TOBE_MISSING/RESOLVE_FAILED 분기)
→ 차원 병렬{spec·comp·spequiv·sprules[·layout(skipLayout=false 시)]}[L 각 agentType,FINDINGS]
→ refute[L,VERDICT] (adversarial=true 시 Critical/High 결함별 Send) → tally[C]
→ autoFix: triage[L opus,TRIAGE] → fix[L opus,FIXRES] → recheck[L opus,RECHECK] (⟲1)
          → regressions → regression_fix[L opus] → regression_recheck[L opus] (⟲1)
→ sp_guard[C] → verify_md[C]
```

- 반환 형태는 verifier-core.js와 동일 키(`verdict, counts, dimensions, confirmedFindings, fixedFindings, residualFindings, filesChanged, regressions, spProtect, pipelineInputs, skippedDimensions, deadDimensions …`).
- verify_md[C]: `fix-logs/{TOBE_ID}_VERIFY.md` 작성(머리말 "— 본류 자동검증(Step 4.7)", 자동수정 완료/미수정 잔존 절, 회귀·GC-026 위반 최상단 강조), MIGRATE_LOG `## 본류 적대적 검증 결과 (Step 4.7)` 추가.
- 단독 실행 진입점: `python -m orchestrator verify {TOBE_ID}` (`/migrate-asis-verifier` 대체 경로, 병행 기간엔 선택).

### 4.5 post (Step 5~7)

- **build** (`STEP5_BUILD_ENABLED`): `dotnet build LEGACYSOLUTION2026.sln --no-restore`[C] → 실패 시 build_fix[L opus] → 재빌드 (⟲2). 결과 '✅'/'⚠️'. verifier 자동수정 **뒤** 단일 위치.
- **register** (형식 A + MAIN): register[L sonnet + mssql MCP] — `step6-register.md` 절차, `pipelineInputs`의 코드체계·url 권고를 SPEC보다 우선 주입. 결과 문자열(`✅ (신규+EE001U)` 등) schema로 회수 → tracker[C].
- **playwright** (`STEP7_PLAYWRIGHT_ENABLED`): 서버 재시작[C](`STEP7_SERVER_RESTART_ENABLED`, 90초 대기 — 타임아웃 시만 건너뜀) → playwright[L + playwright MCP] — `step7-playwright.md` 절차 → 실패 시 fix[L opus] → 재검증 (⟲1). '✅'/'❌' → tracker[C].

## 5. State · 오류 처리

### 5.1 State

| 그룹 | 키 |
|---|---|
| 입력(불변) | `tobe_id, asis_id, asis_base_id, subpage, tobe_path, notes, form, flags, paths` |
| 시간·계측 | `start_time, phase3_end_time, end_time`, `metrics: Annotated[list, add]` |
| core | `p1, gate, gate_lite, gate_auto_fixed, gate_overridden, sp_own, phase2(병합 reducer), p3, layout, sp_protect` |
| verify_fix | `scan, cs_compile, scan_residual, cs_residual` |
| 후속 | `reach, verifier, cs_recompile, build, register, playwright` |
| 진행 | `status(running/ok/blocked/paused), block_reason, warnings: Annotated[list, add]` |

schema(JSON) → Pydantic 모델은 `schemas/*.json`에서 생성(단일 원천).

### 5.2 checkpoint·재개

- `thread_id = {TOBE_ID}:{YYYYmmdd-HHMMSS}-{4hex}` (같은 초 충돌 방지). `orchestrator.db.runs(tobe_id, thread_id, started_at, status)`가 최신 thread 추적 → `resume {TOBE_ID}`.
- 재개 시 실패/중단 노드부터 재실행, 완료 노드 결과는 checkpoint에서 복원. 병렬 슈퍼스텝 일부 실패 시 성공 형제의 쓰기는 보존되어 실패분만 재실행.
- `sp_ownership` 스냅샷은 checkpoint에 고정 — 재개 시 재실측하지 않음(2c가 일부 만든 SP의 보호 목록 오편입 방지).
- 코드 노드 멱등성: tracker UPSERT, MIGRATE_LOG는 자리표시 잔존 시만 치환, STATUS는 재개 시 `↻ 재개` 줄 추가.

### 5.3 실패 정책

| 노드 | 재시도 후 실패 시 |
|---|---|
| preflight(DB) / phase1 / spec_gate·gate_confirm / phase2 / phase3 | **blocked** — `DB_FAIL·SPEC_MISSING·GATE_FAILED·PHASE2_FAILED·PHASE3_FAILED` |
| answer_key, layout_check, gate_lite | 경고(N/A) 후 진행 |
| verifier 차원 | `deadDimensions` 후 진행 |
| scan / cs_compile 실행 | `⚠️ 미검사(사유)` 후 진행 |
| build / register / playwright | ❌ 기록 후 진행 |

**blocked 구현 방식 (2026-10-02 실측 반영)**: 치명 실패는 노드가 재시도 후 `FatalNodeError(reason)`를 **raise**해 그래프를 멈춘다(finalize로 라우팅하지 않음). CLI가 예외를 받아 `{TOBE_ID}_RESULT.json`(status=blocked, reason)·STATUS `❌` 줄을 쓰고 잠금을 해제한 뒤 exit 2. checkpoint에는 같은 슈퍼스텝의 성공 형제 출력이 보존되므로 `resume`은 **실패 노드만** 재실행한다(LangGraph 1.2.12 실측: 병렬 a·b·c 중 c 실패 → resume 시 c만 호출). 단 게이트 `abort`는 정상 경로로 END(blocked `GATE_CRITICAL`).

종료 코드: 0 ok / 2 blocked / 3 paused / 1 크래시(checkpoint 보존 → `resume` 가능).

### 5.4 interrupt (게이트 Critical 잔존)

- payload: Critical 결함 요약, `fix-logs/{TOBE_ID}_SPECGATE.md` 경로(interrupt 직전 [C]가 작성). status=paused, exit 3.
- `python -m orchestrator resume {TOBE_ID} --action recheck|proceed|abort`
  - `recheck`: 전수 게이트 재실행(수정 범위 불명 — JS 재개 경로와 동일 정책)
  - `proceed`: `gate_overridden=true`, tracker notes `⚠️ 게이트 수동통과`
  - `abort`: blocked `GATE_CRITICAL`

### 5.5 동시 실행

- `state/locks/{BASE_ID}.lock` (pid·시작시각): 같은 부모 서브페이지 동시 실행 차단(TJA011 SP 명명 충돌). 죽은 pid면 자동 해제.
- `migration.db` 접근 `busy_timeout=30000`.

## 6. 진입 경로 · 설정

- `config.md`/`config.md.example`에 `USE_LANGGRAPH` (기본 `false`) 추가.
- `migrate-asis.md` Step 0에 분기 추가: `USE_LANGGRAPH=true`면 인자 그대로 `python -m orchestrator run -- "$ARGUMENTS"`를 background 실행 → 완료 후 `{TOBE_ID}_RESULT.json`·상태표 파일을 읽어 출력. exit 3이면 interrupt payload를 보여주고 `resume` 명령을 안내.
- `.gitignore` 추가: `state/orchestrator.db*`, `state/locks/`, `orchestrator/.venv/`, `orchestrator/mcp.json`, `orchestrator/**/__pycache__/`.

## 7. 프롬프트 이관 · 동등성

### 7.1 이관

- JS 템플릿 리터럴을 수작업으로 `prompts/*.md.j2`에 이관(`${cond ? a : b}` → `{% if %}`). 진행기록(`prog()`) 지시는 제거 — STATUS는 [C]가 기록.
- **드리프트 검사** `python -m orchestrator.tools.prompt_drift`:
  - Node로 기존 JS 코어를 실행(`export const meta` 제거 후 async 함수로 감싸 `args/agent/parallel/pipeline/phase/log` 주입). mock `agent()`가 fixture 출력을 반환하며 **프롬프트·label·model·agentType·schema 호출 순서**를 기록.
  - 같은 fixture로 그래프를 FakeRunner로 실행해 기록 → 정규화(공백·`prog()` 블록 제거) diff = 0이어야 통과.
  - [C] 대체 9종(spec_check·gate_lite·sp_ownership·sp_guard×2·scan·cs_compile·build 실행·VERIFY.md)은 매핑표로 연결하고 **출력 동치**를 비교.
- 병행 기간 규칙: JS 프롬프트 수정 시 드리프트 검사 실행 + 템플릿 반영 필수.

### 7.2 테스트

| 계층 | 내용 |
|---|---|
| 단위 | ANSI 섞인 scan/CS 요약 파싱(실로그 fixture, no-summary 포함), tracker UPSERT(임시 DB 사본), MIGRATE_LOG 치환 멱등, spec_check 정규식 = JS, gate_lite 카운트, 인자 파싱(형식 A/B 예시 전부) |
| 그래프(FakeRunner) | ① 정상 ② backendSkip ③ 게이트 자동수정 통과 ④ 게이트 잔존→interrupt→recheck/proceed/abort ⑤ 2c 실패→재시도 ⑥ 레이아웃 FAIL→교정 ⑦ verifier 결함→수정·회귀. 재시도 횟수, 병렬 부분실패 재개, 잠금 |
| 드리프트 | 위 시나리오 전부 diff 0 |

### 7.3 실 E2E 비교

- 같은 TOBE_ID 연속 실행은 2번째 실행의 sp_ownership이 1번째가 만든 SP를 "기존"으로 보호해 무효 → 다음으로 구성:
  1. **신규 페이지 2개**: 그래프 단독 실행 → 같은 난이도대 기존 실행 기준선(tracker·로그의 소요시간·scan·verifier 결과)과 비교. 난이도 1~2 하나, 3~4(게이트 발동) 하나.
  2. **통제 비교 1개**: 기존 경로 → TOBE 파일 원복 + 이번 실행이 만든 SP DROP(**매번 사용자 승인**) → 그래프 경로.
- 비교 지표: status·사유, 6파일 존재, SP명 집합, scan 잔존, C# 컴파일, verifier 판정 수, tracker 행, 소요시간, 비용.
- **재개 실측 1회**: Phase2 중 프로세스 kill → `resume` → 2c(또는 미완료분)만 재실행 확인.

### 7.4 전환 조건

1. 드리프트 0 · pytest 통과 · 실 E2E 3페이지에서 오케스트레이션 원인 blocked 0, 품질 지표 기준선 이상 · 재개 실측 통과
2. 전환 절차: GC 기록(전환 시점의 다음 GC 번호, 정본 `.claude/workflows/*.js` → `orchestrator/prompts`, enforcement=`doc-only`, retrofit_needed=0) → view 재생성·dump → `USE_LANGGRAPH` 기본 `true` → JS 코어 폴백 강등 표기 → 메모리 갱신.

## 8. 리스크

| 리스크 | 대응 |
|---|---|
| `claude -p` 동시 3개(opus) 실행 시 사용량 한도 | metrics로 실측, 필요 시 phase2 동시성 상한 상수화 |
| ~~`--agent` 로드 문제~~ **확정(2026-10-02)** | `--agent`+`--json-schema` → structured_output 없음. 본문 주입 방식 채택, 스모크 5/5 통과 (`docs/superpowers/notes/2026-10-02-structured-output-diagnosis.md`) |
| `--json-schema` 출력이 큰 findings에서 잘림 | 스모크 테스트에 대용량 FINDINGS 포함, 실패 시 결과 파일 이중화(에이전트가 JSON 파일 Write) 폴백 |
| Python 3.14 휠 부재 | 3.12 venv 대체 |
| 병행 기간 JS↔템플릿 드리프트 | 드리프트 검사 필수화(§7.1) |

## 9. Plan 1 구현 후 확정 사항 (2026-10-02)

- RESULT.json은 드라이버(`driver.drive`)가 모든 종료 경로(ok/paused/blocked/crashed/interrupted)에서 단일 지점으로 작성한다. STATUS `init`은 새 `run`에서만, resume은 append만.
- **interrupt 노드는 순수 노드**로 둔다 — 재개 시 interrupt 노드가 처음부터 재실행되므로(실측) LLM 호출·파일 작성([C] SPECGATE.md)은 앞 노드로 분리하고 interrupt 노드는 `decision = interrupt(payload)` + 라우팅만 한다.
- 병렬 노드는 reducer 있는 키(`phase2`·`metrics`·`warnings`, verifier용 `verifier_dims`)에만 쓴다.
- 노드는 플래그를 `state["flags"]`(실행 시점 스냅샷)에서 읽는다.
- FINDINGS/TRIAGE/RECHECK 등 대용량 구조화 출력 노드는 sonnet 이상(haiku 40건 실패 실측).
- Plan 2 착수 작업(최종 리뷰 I-B·I-C·I-D): 러너 metrics sink(`orchestrator.db.node_metrics` — 실패 시도 비용 보존), Windows Job Object(`KILL_ON_JOB_CLOSE` — 강제종료 시 자식 트리 회수), 그래프 빌드 시 에이전트 사전 로드 + 요구 MCP 서버 ↔ mcp.json 대조(누락 시 설정 오류 exit 2), `drive` cfg에 `max_concurrency`·`durability="sync"`.
