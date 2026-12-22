# `/migrate-asis-lg` — LangGraph Plan 2(core·verify_fix·verifier·마감) 설계

- 작성일: 2026-11-04
- 상태: 설계 승인(설계 1·2 구두 승인 2026-11-04) → 스펙 리뷰 대기
- 전제 문서: `docs/superpowers/specs/2026-10-02-langgraph-migrate-asis-design.md`(이하 **10-02**). 이 문서는 10-02 의 §2(결정)·§3(아키텍처·실행기)·§5(State·오류·checkpoint·잠금)를 **그대로 전제**하고, 바뀌는 것만 적는다. 충돌하면 이 문서가 우선한다.
- 근거 자료: `docs/superpowers/notes/2026-11-04-langgraph-method-changes.md`(방법 변경 분석), `docs/reports/2026-11-04_pl-sp-mismatch-audit.md`(완료 449페이지 정답지 감사), `docs/superpowers/notes/2026-11-04-langgraph-port-gc054.md`(GC-054 포팅 메모)
- 범위: 10-02 의 Plan 2(core) + Plan 3(verify_fix·reachability·record) + Plan 4(verifier) + Plan 5 중 build·finalize 를 **한 계획**으로 합친다. 등록·Playwright 는 다음 계획.

---

## 1. 배경과 결정 (2026-11-04)

### 1.1 왜 1:1 이식이 아닌가

작업자 수정 대조 파일럿(128 diff / 50페이지)에서 **SP↔코드 불일치**(SP명·파라미터·rowstate·반환 컬럼·타입)가 69건에 걸쳐 있었다. 이것은 LLM 판단 오류가 아니라 2a·2b·2c 가 SPEC 산문만 보고 **동시에** 생성돼 서로의 결과를 못 보는 구조 문제다. 또 "AI 가 없다고 판단해 새로 만든다" 유형(KI-073 "(신)" 병존, 차세대_ 접두사 오판, 엑셀 정답지 미참조 → GC-054)은 결정론 조회를 LLM 에 맡겨서 생긴다. 완료 449페이지 정답지 감사: 비교 가능 266 중 High 28(SP `_NN` 차이 17·다른 가족 24).

### 1.2 결정 5가지

| # | 결정 | 내용 |
|---|---|---|
| D1 | **방법 변경 ② ① ③ ④ ⑧ 채택** | ② facts pack(결정론 조회를 Phase1 앞 코드로) · ① SP(2c) 먼저 → 실측 시그니처 → 2a/2b · ③ 산출물별 즉시 검증 루프 · ④ interrupt 4지점 + 재개 코어 통합 · ⑧ 마감(tracker·baseline·export)·빌드 코드화 |
| D2 | **Step 4.7 verifier 포함** | 10-02 §4.4 그대로 이식. 등록(Step 6)·Playwright(Step 7)만 제외 |
| D3 | **시그니처 주입 방식 A** | 시그니처 JSON 을 2a/2b 프롬프트에 주입 + 생성 후 코드 노드가 기계 대조 → 불일치만 LLM 수정. 템플릿 골격 생성(방식 B)은 범위 밖 |
| D4 | **커맨드 분리** | `/migrate-asis-lg` 신설. 10-02 §6 의 `USE_LANGGRAPH` 토글(Step 0 분기)은 **쓰지 않는다** — 토글은 혼용의 씨앗 |
| D5 | **JS 코어 선반영 후 이식** | ②·① 은 JS 코어(`migrate-asis-core.js`, 현재 정본)에 먼저 반영한다(2026-11-04 착수). LangGraph 는 그때 만든 **도구(파이썬 스크립트)를 코드 노드가 그대로 호출**해 검증된 방법을 옮긴다(§4) |

### 1.3 경로 정리 (혼용 상태)

| 경로 | 상태 | 완료 페이지 |
|---|---|---|
| 산문(`legacy-prose.md`, `USE_HARNESS=false`) | 폴백 — 2026-11-04 결정: 당분간 유지 | 216 (07-28 이전) |
| JS 코어(`USE_HARNESS=true`) | 현재 정본 | 233 |
| LangGraph(`orchestrator/`) | Plan 1 골격(preflight·finalize) — 실행 이력 0 | 0 |

---

## 2. 커맨드 `/migrate-asis-lg` 경계

### 2.1 파일·인자

- `.claude/commands/migrate-asis-lg.md`. 인자는 `/migrate-asis` 와 동일(형식 A `-AS-IS: … -TO-BE: … [특이사항]`, 형식 B). 파싱은 `orchestrator/args.py` 가 한다 — 커맨드는 `$ARGUMENTS` 를 **그대로** 넘긴다.
- 하위 동작(첫 토큰으로 판별, 없으면 `run`):

| 호출 | 실행 | 보고 |
|---|---|---|
| `/migrate-asis-lg -AS-IS: … -TO-BE: …` | `python -m orchestrator run -- {ARGS}` (background) | 완료 후 `{LOGS_ROOT}/{TOBE_ID}_RESULT.json` + `{TOBE_ID}_STATUSTABLE.md` 를 읽어 그대로 출력 |
| `/migrate-asis-lg resume {TOBE_ID} [--action recheck\|proceed\|abort]` | `python -m orchestrator resume …` | 동일 |
| `/migrate-asis-lg status {TOBE_ID}` | `python -m orchestrator status {TOBE_ID}` | stdout 그대로 |
| `/migrate-asis-lg graph` | `python -m orchestrator graph` | mermaid 그대로 |

### 2.2 커맨드(LLM)가 하지 않는 일

커맨드는 **프로세스 실행과 결과 파일 낭독**만 한다. Phase 판단·파일 수정·DB 조회·tracker 갱신을 커맨드가 직접 하지 않는다(전부 그래프 노드). 산문 경로의 "오케스트레이터 LLM 이 단계를 건너뜀/오해석" 자체를 없애는 것이 목적이다. 예외: exit 3(paused) 이면 RESULT.json 의 `interrupt` payload 를 표로 보여 주고 `resume --action` 세 가지의 뜻(§6)을 안내한다.

**VPN 은 예외로 커맨드가 쥔다**: run/resume 전에 `tools/vpn/vpn-guard.ps1 acquire -Owner lg-{TOBE_ID}`, 끝나면(성공·중단 무관) `release`. 그래프는 VPN 을 다루지 않고, preflight 가 MSSQL `SELECT 1` 실패를 `DB_FAIL`(exit 2)로 즉시 막는다(hang 없음). 이유: VPN 은 사람 PC 환경(클라이언트·자격증명·창 상태)에 의존하므로, 그래프 밖 프로세스 수명 단위로 획득·해제해야 interrupt·크래시·resume 사이에서 lease 가 새지 않는다.

### 2.3 혼용 금지 장치 3개

| 장치 | 내용 |
|---|---|
| 폴백 금지 | 노드가 없는 단계(등록·Playwright)는 상태표에 `미구현(Plan 3)` 으로 표기하고 끝낸다. JS 코어(`Workflow`)·산문 절을 호출하지 않는다. 커맨드 파일에 "`/migrate-asis` 의 Step 을 대신 실행하지 마라" 를 명문화 |
| `tracker.exec_path` | `tools/db-migrate-006-exec-path.sql`: `ALTER TABLE tracker ADD COLUMN exec_path TEXT NOT NULL DEFAULT 'core'` + `CHECK (exec_path IN ('prose','core','langgraph'))` 는 SQLite ALTER 제약이라 **트리거로 검증**. 기존 행은 `core`(산문 216건을 `prose` 로 나눌 근거가 `completed_at < '2026-07-28'` 뿐이라 UPDATE 1회로 보정). finalize 가 `langgraph` 로 UPSERT. preflight 는 같은 TOBE_ID 가 `exec_path='core'` 로 이미 완료돼 있으면 `warnings` 에 "경로 전환(core→langgraph) — 재생성 주의" 를 남기고 진행(차단 아님) |
| 잠금 공유 | `state/locks/{BASE_ID}.lock` 을 두 경로가 공유한다. JS 경로(`migrate-asis.md` Step 0)에도 같은 잠금 획득/해제 Bash 1줄을 추가한다(`python -m orchestrator.locks acquire\|release {BASE_ID} {TOBE_ID}` CLI 노출). 획득 실패면 양쪽 다 중단 |

### 2.4 상태표

`migrate-asis.md` "최종 상태 표" 형식(Phase1~3·scan·빌드·등록·Playwright·난이도·소요시간)을 **코드가** `{TOBE_ID}_STATUSTABLE.md` 로 쓴다. 추가 규칙: 노드 없는 단계는 `미구현(Plan 3)`, 플래그로 꺼진 단계는 `⏭ (플래그)`, 노드가 실패해 보고만 한 단계는 `❌ (사유)`. 맨 위 줄에 `경로: langgraph · thread={thread_id}`.

---

## 3. 그래프 (정본)

표기: **[C]** 코드 노드 · **[L]** LLM 노드(`claude -p`) · ⏸ interrupt · ⟲N 재시도 상한(코드 상수) · ∥ 병렬 슈퍼스텝.

```
preflight[C] → facts[C] → phase1[L] → spec_check[C] → answer_key[L]
  → pl_compare[C] → equiv[C] → missing_obj_pre[C→L] ──⏸ MISSING_OBJECTS
  → gate_route[C] ─┬ gate_lite[C] ─┬ 통과 → sp_ownership
                   │               └ escalate → spec_gate
                   └ spec_gate[L] → (critical>0) spec_autofix[L] → gate_confirm[L] ──⏸ GATE_CRITICAL
  → sp_ownership[C]
  → phase2c[L] → sp_check[C] → (fail) phase2c_fix[L] → sp_check[C]   ⟲1      ※ 신규 SP 없으면 건너뜀
  → sp_signature[C]
  → ∥ { lane_a: phase2a[L] → check_a[C] → (fail) phase2a_fix[L] → check_a[C] ⟲1
        lane_b: phase2b[L] → check_b[C+L] → (fail) phase2b_fix[L] → check_b[C+L] ⟲1 }
  → phase3[L] → scan[C] → (CH>0) scan_fix[L] → scan[C] ⟲1
  → sp_guard[C] → missing_obj_post[C→L]
  → reachability[C] ──⏸ ORPHAN (ORPHAN_INTERRUPT=true 일 때만; 기본은 경고)
  → record[C]
  → verifier: dims ∥{spec·comp·layout·spequiv·sprules}[L] → refute[L, Send] → tally[C]
              → triage[L] → fix[L] → recheck[L] ⟲1 → regression_fix[L] → regression_recheck[L] ⟲1
              → sp_guard2[C] → verify_md[C]
  → cs_recompile[C] → build[C] → (fail) build_fix[L] → build[C] ⟲2
  → finalize[C]
```

### 3.1 노드 표

| 노드 | 종류 | 모델/agent | 입력 (state) | 출력 (state) | 실패 정책 |
|---|---|---|---|---|---|
| preflight | C | — | args, config | start_time, flags, status=running, exec_path='langgraph', warnings(경로 전환·잠금) | DB ping 실패 → `DB_FAIL` blocked (Plan 1 그대로) |
| **facts** | C | — | args, config | `facts`(§3.2), `pl_sp`(정답지), warnings(엑셀·TOBE 신선도) | `tools/facts-pack.py` exit≠0 → facts={} + warning "facts 미확보" 후 진행(차단 아님). 인덱스 없음은 warning |
| phase1 | L | opus, schema PHASE1 | args, facts, pl_sp | `p1` | ⟲1 후 실패 → `PHASE1_FAILED` blocked |
| spec_check | C | — | p1, SPEC 파일 | p1.reuseSP·needsConfirm(정규식 재산출), p1.menuName | SPEC 없음 → `SPEC_MISSING` blocked |
| answer_key | L | layout-sample-producer | p1.asisFile, SPEC | (SPEC 에 표 추가) | 실패 → warning, layout 축 N/A |
| **pl_compare** | C | — | p1.spNames, pl_sp | `pl_sp.notInList`, `pl_sp.unused` (차세대_공통_* 제외, bareSp 소문자 비교) | — |
| **equiv** | C | — | p1.asisSpNames, p1.spNames, facts.family_sps | `equiv{same,cross}` (GC-053 판정을 코드로: 헤더 `이전 프로시저명` 은 facts 가 이미 조회) | DB 실패 → dbOk=false, warning |
| missing_obj_pre | C→L | 후보 SQL [C] / 별칭·CTE 판정 sonnet | p1.asisSpNames | `missing_pre` | external-db 는 보고만. 미존재>0 && !ack → ⏸ MISSING_OBJECTS |
| gate_route / gate_lite | C | — | p1, equiv, pl_sp, userCondGap | `gate_lite`, gateRun | 10-02 §4.2 조건 + `equiv.same>0 \|\| pl_sp.notInList>0` |
| spec_gate / spec_autofix / gate_confirm | L | spec-verifier(GATE) / opus(AUTOFIX) / spec-verifier(GATE) | SPEC, p1, equiv, pl_sp, missing_pre | `gate`, gate_auto_fixed | confirm 후 critical>0 → ⏸ GATE_CRITICAL |
| sp_ownership | C | — | p1.spNames | `sp_own{existing[]}` | DB 실패 → existing=[] + warning |
| phase2c | L | opus | SPEC, gate, sp_own, missing_pre, equiv, pl_sp, spStyle(GC-036~043·052) | `phase2.c` | ⟲1 후 실패 → `PHASE2_FAILED` blocked |
| **sp_check** | C | — | 신규 SP 목록 | `sp_check{pass,fail,ch,hits[]}` — `tools/sp-checker.py` Rule 1~33 (`SP_RESULT:` 파싱) | CH>0 → phase2c_fix ⟲1, 잔존은 warning |
| phase2c_fix | L | opus | sp_check.hits, 보호 목록 | — | 실패 → warning 후 진행 |
| **sp_signature** | C | — | p1.spNames(신규+재사용) | `sp_sig`(§3.3) + `{LOGS_ROOT}/{TOBE_ID}_SPSIG.json` | describe 실패 SP 는 `uncertain=true` + 본문 alias 폴백. DB 실패 → sp_sig={} + warning, lane 의 sig 대조는 `미검사` |
| phase2a | L | opus | SPEC, gate, sp_sig, missing_pre | `phase2.a` | ⟲1 후 실패 → `PHASE2_FAILED` |
| **check_a** | C | — | TOBE 백엔드 파일, sp_sig | `cs_compile`(`cs-compile-check.sh`), `catch`(`cs-catch-checker.py`), `sig_backend`(`tools/sig-compare.py --side backend`) | 셋 중 하나라도 fail → phase2a_fix ⟲1. 재검 후 잔존은 `warnings` + 상태표 `⚠️` |
| phase2a_fix | L | opus | check_a 결함 목록(파일·줄·기대값) | — | — |
| phase2b | L | opus | SPEC, gate, sp_sig | `phase2.b` | ⟲1 후 실패 → `PHASE2_FAILED` |
| **check_b** | C+L | layout-conformance-checker(LAYOUT) | TSX·TS, SPEC 정답지, sp_sig | `tsx_style`(`tsx-style-checker.py`), `layout`, `sig_front`(`sig-compare.py --side front`) | 코드 둘 중 fail 또는 layout !pass → phase2b_fix ⟲1 |
| phase2b_fix | L | opus | check_b 결함 목록 | — | — |
| phase3 | L | opus, PHASE3 | 전체 | `p3` | ⟲1 후 실패 → `PHASE3_FAILED` |
| scan / scan_fix | C / L | — / opus | TOBE 파일 | `scan`(SCAN_SUMMARY), `scan_residual` | CH>0 → scan_fix ⟲1 (verify-fix-core 동치) |
| sp_guard | C | — | sp_own | `sp_protect{altered[]}` | altered>0 → warning(사람 확인) |
| missing_obj_post | C→L | sonnet | 신규 SP | `missing_post{introduced,substituted}` | 보고만 |
| reachability | C | — | taa005m count, TSX 참조 grep | `reach` + `fix-logs/{TOBE_ID}_ORPHAN.md` | orphan && ORPHAN_INTERRUPT → ⏸ ORPHAN; 아니면 warning. 형식 A+MAIN 은 `등록 대기` |
| record | C | — | phase3_end_time, p3, scan | tracker UPSERT(exec_path='langgraph'), MIGRATE_LOG 자리표시 | DB 잠금 30s 초과 → warning, finalize 재시도 |
| verifier(…) | L/C | 10-02 §4.4 | core state 인계(resolve 생략) | `verifier` | 차원 실패 → deadDimensions |
| cs_recompile | C | — | verifier.filesChanged | `cs_recompile` | 보고만 |
| build / build_fix | C / L | — / opus | sln | `build` | STEP5_BUILD_ENABLED=false → `⏭ (플래그)`. ⟲2 후 실패 → ❌ 기록 후 진행 |
| finalize | C | — | 전체 | end_time, status=ok, tracker(build), MIGRATE_LOG 최종, `baseline-capture.py {TOBE_ID}`, `db-render-views.sh --in-place`, `db-dump.sh`, RESULT.json, STATUSTABLE.md, 잠금 해제 | 각 단계 실패는 `warnings` 에 남기고 계속(마감은 멈추지 않는다) |

### 3.2 facts pack (facts[C])

`tools/facts-pack.py {TOBE_ID} {ASIS_ID} --json` 출력을 그대로 `state.facts` 에 넣고, Phase1 프롬프트에 `## 사실 묶음(facts — 조회하지 말고 이 값을 쓴다)` 블록으로 주입한다.

| 키 | 원천 | 쓰임 |
|---|---|---|
| `program_row` | 프로그램 목록(`pl.py`): 메뉴 경로·담당자·ASIS/TOBE SP·테이블·파라메터·확인사항 | SPEC 머리·SP 작성자(GC-036) |
| `pl_sp` | 엑셀 `TO-BE프로시저명`(`pl.py sp --json`) + `excel_modified`·`synced_at` | SP 정답지(GC-054) |
| `taa005m` | `appdb1.taa005m WHERE program_id=?` (convert nvarchar — KI-090) | 메뉴 등록 여부·system/subsystem/eobmu 코드 |
| `family_sps` | `sys.procedures LIKE N'차세대[_]%{program_nm}%'` + 각 헤더 `이전 프로시저명`·`작 성 자`·create/modify_date | 형제 실측 접두사(GC-025)·등가 탐지(GC-053) 입력 |
| `column_map_hits` | ASIS .aspx/.cs 에서 한글 컬럼명 grep → `column_map` 적중 | 컬럼 영문명 고정 |
| `popup_candidates` | ASIS 가 여는 팝업 파일명 → `popup_asis_mapping`/`popup_registry` | 팝업 재사용 |
| `getmsg_codes` | `refs/getmsg-map.json` 전체 키 목록(크기 작음) | 메시지 코드 실재(GC-025) |
| `freshness` | 엑셀 `synced_at` 경과일, TOBE `git rev-list --count HEAD..@{u}`(fetch 실패 시 `null`) | warnings |

Phase1 프롬프트에는 "facts 에 있는 값은 다시 조회하지 말고 그대로 쓴다. facts 와 ASIS 원문이 다르면 원문을 '확인 필요' 로 표시한다" 를 박는다.

### 3.3 SP 시그니처 (sp_signature[C])

`tools/sp-signature.py --names {SP…} --out {LOGS_ROOT}/{TOBE_ID}_SPSIG.json`. SP 마다:

```json
{ "name": "...", "exists": true, "reused": false,
  "params": [{"name":"rowstate","type":"varchar","max_len":1,"has_default":false,"order":1}, …],
  "result_sets": [{"columns":[{"name":"hagbeon","type":"varchar","nullable":true}, …], "source":"describe|alias-fallback"}],
  "multi_result": false, "rowstate_literals": ["S","C","D"], "uncertain": false, "uncertain_reason": "" }
```

- 파라미터: `sys.parameters` + `sys.types`. 결과 컬럼: `sys.dm_exec_describe_first_result_set_for_object(OBJECT_ID, 0)`; 오류(임시테이블·동적 SQL·조건부 SELECT)면 본문 마지막 SELECT 의 alias 를 정규식으로 뽑고 `source=alias-fallback`, `uncertain=true`. 최상위 SELECT 가 2개 이상이면 `multi_result=true`(→ 2a 는 `GetProcMultiTable`). `@rowstate` 가 있으면 본문의 `@rowstate = 'X'` 리터럴을 모은다.
- 2a/2b 프롬프트 주입 형식: SP 별로 "Repository 익명객체 키는 이 params 와 **이름·개수 1:1**, DTO/TS 속성은 이 columns 에서 snake→Pascal/camel 로 **기계 변환**, 타입은 type 기준(varchar→string, int/decimal→number/int?, date→string)". `uncertain=true` SP 는 "결과 컬럼은 SPEC 과 교차 확인" 문구.

### 3.4 시그니처 대조 (check_a / check_b 의 sig-compare)

`tools/sig-compare.py {TOBE_ID} {TOBE_ROOT} {SPSIG.json} --side backend|front --json`. 규칙(scan 라벨 `SIG-MISMATCH`):

| 검사 | 대상 | 판정 |
|---|---|---|
| 파라미터 키 | Repository 의 SP 호출 익명객체 키 집합 ↔ `params[].name` | 누락·여분·철자 → High. `id`·`ip`·`isadmin` 도 포함(SP 에 있으면 키 필수) |
| rowstate 상수 | `rowstate_literals` 비어 있지 않고 Repository 메서드가 단일 역할(조회/삭제)인데 `dto.Rowstate` 전달 | High "상수 고정" |
| DTO 속성 | `{TOBE_ID}*Dto.cs` 속성명(Pascal) ↔ `columns[].name`(snake→Pascal) — 결과 DTO 만(검색 DTO 제외: 파라미터 키와 매칭되는 클래스는 입력 DTO 로 분류) | 누락 컬럼 High, 여분 속성 Low, 타입 불일치(varchar↔int 등) High |
| TS interface | `I{TOBE_ID}*Dto` 속성(camel) ↔ columns(snake→camel) | 동일 |
| 다중 결과셋 | `multi_result=true` 인데 Repository 가 `GetProc<` 단일 호출 | High |
| uncertain | `uncertain=true` SP 의 컬럼 불일치 | Low 로 강등(사람 확인) |

출력 `{"pass":n,"fail":n,"ch":n,"hits":[{"file","line","sp","kind","expected","actual","severity"}]}` + 요약줄 `SIG_RESULT: PASS=n FAIL=n CH=n`. fix 프롬프트에는 `hits` 를 그대로 넣는다 — 수정자는 파일 전체를 재해석하지 않고 지목된 줄만 고친다.

### 3.5 산출물별 루프 (③) 수렴 규칙

- lane 별 `fix_rounds[lane]` 카운트, 상한 1(코드 상수). 상한 뒤 잔존 결함은 `warnings` + 상태표 `⚠️ 잔존 N`. Phase3 는 잔존이 있어도 돈다(갭 스캔이 또 잡을 수 있음).
- lane_a 와 lane_b 는 서로 파일을 건드리지 않는다(백엔드 ↔ 프론트). 2c_fix 는 SP 만 ALTER(신규 SP 한정 — GC-026 보호 목록은 절대 제외).
- 수정 프롬프트 공통 머리: "지목된 결함만 고친다. 다른 파일·다른 줄·SP 보호 목록은 손대지 않는다. 고친 파일 목록을 보고한다(schema FIXRES 재사용)".

---

## 4. JS 코어 선반영물 → LangGraph 이식 표 (D5)

JS 코어(`migrate-asis-core.js` + `migrate-asis.md` Step 0)에 먼저 넣는 도구를 LangGraph 코드 노드가 **같은 CLI 인터페이스로** 호출한다. 둘 다 파이썬 도구를 공유하므로 로직 이중화가 없다.

| 도구 (저장소 `tools/`) | JS 코어에서 | LangGraph 노드 | 인터페이스(가정) |
|---|---|---|---|
| `program-list/pl.py sp {TOBE_ID} --json` | Step 0 2-1b → args `plSpNames` (GC-054, 완료) | facts[C] 내부 호출 | JSON 1줄, exit 0 / 3(인덱스 없음) |
| `facts-pack.py {TOBE_ID} {ASIS_ID} --out {LOGS_ROOT}/{TOBE_ID}_FACTS.json [--json]` | Step 0 2-1d → args `factsPath` → Phase1 프롬프트가 파일을 Read (완료 2026-11-04) | facts[C] | 파일 JSON 키: `program_list, owner, taa005m, naming, naming_source, family_sps, equiv, pl_sp_exists, warnings, db_ok`. 요약줄 `FACTS_RESULT: pl=exact\|none taa005m=n family=n equiv=n pl_sp_exists=a/b OUT=path`, exit 0/1 |
| `sp-signature.py --names {SP…} --out {LOGS_ROOT}/{TOBE_ID}_SPSIG.json [--json]` | 코어 2c 뒤 **에이전트(sonnet)가 Bash 로 실행**, 2a/2b 프롬프트가 파일 경로 참조 (완료) | sp_signature[C] | 파일 출력 + 요약줄 `SPSIG_RESULT: SP=n OK=n MISSING=n UNCERTAIN=n MULTI=n OUT=path`, exit 0/1 |
| `sig-compare.py {TOBE_ID} {TOBE_ROOT} {SPSIG.json} [--json] [--out]` — **`--side` 없음, 백엔드·프론트를 한 번에 대조** | scan.sh 규칙 `SIG-MISMATCH` (완료) + 코어 2a∥2b 뒤 수정 1회 | check_a / check_b 가 **같은 실행 결과를 공유**하고 hits 를 파일 확장자(.cs / .ts·.tsx)로 나눠 쓴다 | `--json` 은 stdout 첫 줄 JSON + 둘째 줄 요약 `SIG_RESULT: PASS=n FAIL=n CH=n LOW=n`. hits 종류: `param-missing/param-extra/rowstate-const/dto-prop-missing/dto-prop-extra/dto-type/ts-prop-missing/ts-prop-extra/multi-result/sig-missing`, 심각도 FAIL(=High)·LOW. exit 0/1 |
| `sp-checker.py` Rule 33 `SP-PL-MISMATCH` | scan.sh 경유(완료) | sp_check[C] | `SP_RESULT: PASS= FAIL= SKIP= CH=` |
| `baseline-capture.py {TOBE_ID} --with-subpages` | Step 8 산문(GC-048) | finalize[C] | exit 0/1 |

> **메모(2026-11-04 갱신)**: 세 도구는 GC-055 로 JS 코어에 선반영 완료됐고 위 표는 **실제 CLI 로 맞춘 것**이다(TEC003 실데이터 스모크: facts 가족 SP 37·등가 4, 시그니처 2/2, sig-compare FAIL 3·LOW 8 — `gyeyag_dt` 철자 실결함 검출). sig-compare 심각도 기준은 `DapperRepository.GetFilteredParametersAsync` 실측(초과 키는 무시 → LOW, 미전달은 NULL 주입 → 가드 없으면 FAIL). 병행 기간 중 JS 코어에서 이 도구들의 인터페이스를 바꾸면 GC 기록에 "LangGraph 포팅 메모"(`docs/superpowers/notes/2026-11-04-langgraph-port-gc054.md` 형식)를 남긴다.

JS 코어에서 ① 의 순서 역전(2c → 시그니처 → 2a∥2b)은 Workflow 의 `parallel` 을 2단계로 나눠 구현한다. LangGraph 는 같은 순서를 그래프 엣지로 표현할 뿐 로직을 다시 쓰지 않는다.

---

## 5. State 변경 (`orchestrator/state.py`)

기존 키는 유지하고 추가한다. 모든 값은 JSON 직렬화 가능.

| 키 | 타입 | reducer | 쓰는 노드 |
|---|---|---|---|
| `exec_path` | str (`'langgraph'`) | 없음 | preflight → record/finalize |
| `facts` | dict (§3.2) | 없음 | facts → phase1·equiv·pl_compare |
| `pl_sp` | dict `{given, listed, names[], meta, notInList[], unused[]}` | 없음 | facts(초기) → pl_compare(갱신) |
| `equiv` | dict `{dbOk, same[], cross}` | 없음 | equiv |
| `missing_pre` / `missing_post` | dict | 없음 | missing_obj_pre/post |
| `sp_sig` | dict `{path, sps{name→§3.3}, uncertain_count}` | 없음 | sp_signature |
| `sp_check` | dict `{pass,fail,ch,hits[]}` | 없음 | sp_check |
| `check_a` / `check_b` | dict `{cs_compile, catch, sig, tsx_style, layout, pass}` | **merge_dict**(lane 병렬 쓰기 — 서로 다른 키라 충돌 없음이지만 안전하게) | check_a / check_b |
| `fix_rounds` | dict `{c:0,a:0,b:0,scan:0,build:0}` | merge_dict | 각 *_fix |
| `reach` | dict | 없음 | reachability |
| `verifier` | dict (10-02 §4.4 키) | 없음 | verifier |
| `verifier_dims` | list | operator.add | verifier 차원 병렬 |
| `build` / `cs_recompile` | dict | 없음 | build / cs_recompile |

`phase2`(merge_dict)·`metrics`(add)·`warnings`(add) 는 Plan 1 그대로. `gate_overridden`·`gate_auto_fixed` 그대로.

---

## 6. interrupt · resume

payload 공통: `{"point": "<이름>", "tobe_id", "summary": "<한 줄>", "detail_path": "<파일>", "actions": {"recheck": "...", "proceed": "...", "abort": "..."}}`. interrupt 노드는 순수 노드(10-02 §9) — 앞 노드가 파일을 쓰고, interrupt 노드는 `decision = interrupt(payload)` + 라우팅만.

| 지점 | 발생 조건 | detail 파일 | recheck | proceed | abort |
|---|---|---|---|---|---|
| **MISSING_OBJECTS** | missing_obj_pre: external-db 제외 미존재 ≥1, `missingObjAck` 없음 | `fix-logs/{ID}_MISSINGOBJ.md`(객체·종류·참조 SP·쓰임 표) | 미존재 검사 재실행(사람이 DB 에 객체를 만든 경우) | `missing_ack=true`, decision 문자열은 `--note` 로 받아 `missingObjDecision` 에 저장 → 2c·phase3 프롬프트 주입 | blocked `MISSING_OBJECTS` |
| **GATE_CRITICAL** | gate_confirm 후 critical>0 | `fix-logs/{ID}_SPECGATE.md` | 전수 spec_gate 재실행(사람이 SPEC 수정 후) | `gate_overridden=true`, tracker notes `⚠️ 게이트 수동통과` | blocked `GATE_CRITICAL` |
| **PL_CONFLICT** | gate_confirm 결과 `critical == 0` 이지만 `findings[]` 에 `title` 이 `PL_CONFLICT:` 로 시작하는 항목(심각도 High — 게이트 축 F 가 "엑셀 쪽 오타·오매핑 의심이라 SPEC 을 정정하지 않음" 으로 판정한 경우)이 ≥1. `critical > 0` 이면 GATE_CRITICAL 이 우선 | `fix-logs/{ID}_PLCONFLICT.md`(SPEC 계획 ↔ 엑셀 이름 쌍) | 엑셀 재동기화(`pl.py download`) 후 facts·pl_compare 재실행 | SPEC 이름대로 진행 + tracker notes `⚠️ 정답지 불일치 수동승인` | blocked `PL_CONFLICT` |
| **ORPHAN** | reachability: 메뉴 미등록 && TSX 참조 0, `flags.orphan_interrupt=true` | `fix-logs/{ID}_ORPHAN.md`(기존 형식) | 참조 grep 재실행 | 경고로 강등하고 진행 | blocked `ORPHAN` |

- CLI: `resume {TOBE_ID} --action … [--note "<사람 결정 원문>"]`. `--note` 는 MISSING_OBJECTS 의 proceed 에서만 의미가 있고 나머지는 tracker notes 에 그대로 붙인다.
- 플래그 추가(`config.py Flags`): `orphan_interrupt`(`ORPHAN_INTERRUPT`, 기본 false).
- JS 의 `core-continue.js`·`resume-from-gate.js` 는 LangGraph 전환 시 퇴역(지금은 유지).

---

## 7. 프롬프트 원천 · 동등성

- `orchestrator/prompts/*.md.j2` 는 `migrate-asis-core.js`·`verify-fix-core.js`·`verifier-core.js` 의 템플릿 리터럴을 **출발점**으로 이관한다. 방법이 달라진 노드(phase1: facts 주입 / phase2a·2b: sp_sig 주입 / *_fix: hits 주입)는 새 블록을 추가하고, 10-02 의 `prog()` 진행기록 지시는 제거한다(STATUS 는 [C] 가 쓴다).
- **10-02 §7.1 의 Node 드리프트 검사는 폐기**한다 — 호출 순서·프롬프트가 의도적으로 달라 동치가 아니다. `tools/prompt_drift.py` 는 만들지 않는다.
- 동등성은 §8 의 FakeRunner 시나리오(그래프 라우팅)와 실 E2E 3페이지(품질 지표)로 본다.
- schema 는 `orchestrator/schemas/*.json` 단일 원천(10-02 §3). JS 의 PHASE1·GATE·GATE_LITE·AUTOFIX·PHASE3·LAYOUT·SPOWN·SPGUARD·FINDINGS·VERDICT·TRIAGE·FIXRES·RECHECK 를 옮기고, 새로 `EQUIV`·`MISSINGOBJ` 는 코드 노드가 되므로 LLM 판정 부분(별칭·CTE)만 축소 schema `MISSING_JUDGE` 로 둔다.

---

## 8. 테스트

### 8.1 단위 (pytest, `orchestrator/tests/`)

| 대상 | 케이스 |
|---|---|
| `adapters/tools.py`(도구 호출 래퍼) | 각 도구의 요약줄 파싱(`FACTS_RESULT`·`SPSIG_RESULT`·`SIG_RESULT`·`SP_RESULT`), ANSI 섞인 출력, 요약줄 부재 → `ran=false` |
| facts | pl.py 인덱스 없음(exit 3) → warning, 엑셀 7일 초과 → warning, TOBE fetch 실패 → `null` |
| sp_signature 결과 해석 | describe 성공 / alias-fallback / multi_result / rowstate_literals / 존재하지 않는 SP(`exists=false`) — 실제 `sp-signature.py` 는 live 마커, 노드는 JSON fixture 로 |
| pl_compare·equiv | GC-054·GC-053 판정 4사례(같은 가족 같은 기능어 / 같은 가족 기능어 없음 / 다른 가족 / 공통 SP 제외) |
| sig-compare 결과 → fix 프롬프트 | hits 가 그대로 들어가는지, uncertain 강등 |
| 상태표 작성 | 미구현(Plan 3)·⏭ (플래그)·❌ (사유)·⚠️ 잔존 N 표기 |
| tracker exec_path | migrate-006 적용 후 UPSERT 가 `langgraph` 기록, 기존 행 기본 `core` |
| locks CLI | acquire/release 왕복, 죽은 pid 자동 해제 |

### 8.2 그래프 (FakeRunner)

| # | 시나리오 | 기대 |
|---|---|---|
| G1 | 정상 — 난이도 2, 게이트 lite 통과, 신규 SP 2, sig 일치 | ok, 호출 순서 = §3 그래프, fix 노드 0회 |
| G2 | backendSkip | phase2c·sp_signature·lane_a 미호출, lane_b 만, tracker phase2a/2c `⏭` |
| G3 | 재사용 SP 만 | phase2c·sp_check 건너뜀, sp_signature 는 실행(재사용 SP 시그니처 필요) |
| G4 | sp_check CH>0 → phase2c_fix 1회 → 통과 | fix_rounds.c=1 |
| G5 | check_a sig 불일치 → phase2a_fix → 재검 통과; lane_b 는 영향 없음 | fix_rounds.a=1, b=0 |
| G6 | 게이트 Critical 잔존 → ⏸ GATE_CRITICAL → recheck / proceed / abort 3갈래 | exit 3 → resume 각 분기 |
| G7 | MISSING_OBJECTS ⏸ → proceed `--note` | missingObjDecision 이 2c 프롬프트에 포함 |
| G8 | PL_CONFLICT ⏸ → recheck 가 facts·pl_compare 재실행 | facts 노드 2회 호출 |
| G9 | verifier 결함 → fix → recheck 통과, 회귀 1건 → regression_fix | verifier.fixedFindings·regressions |
| G10 | build 실패 ⟲2 후 ❌ | status ok, build `❌ (사유)`, finalize 수행 |
| G11 | ORPHAN: 플래그 off → warning, on → ⏸ | 두 경우 라우팅 |
| G12 | 재개 — lane_a 실패 crash → resume 시 lane_a 만 재실행 | FakeRunner 호출 기록 |

### 8.3 실 E2E (10-02 §7.3 유지)

신규 페이지 2(난이도 1~2 / 3~4) + 통제 비교 1(JS 코어 → 원복·SP DROP(승인) → LangGraph). 비교 지표에 추가: `sig-compare` 최종 불일치 수, `SP-PL-MISMATCH` 결과, 작업자 수정 대조(⑧ 이 만든 baseline) — 2~3주 뒤 `worker-diff.py` 로 재측정.

---

## 9. 전환 조건 · 리스크

전환 조건은 10-02 §7.4 를 따른다(드리프트 0 항목은 삭제). 추가 리스크:

| 리스크 | 대응 |
|---|---|
| 2c → 2a∥2b 순차화로 +10~15분 | 재사용 SP 만인 페이지는 2c 생략으로 상쇄. metrics 로 실측 후 상한 조정 |
| `dm_exec_describe_first_result_set_for_object` 실패율(임시테이블·동적 SQL) | alias 폴백 + `uncertain` 강등. 실패율은 E2E 에서 실측해 §3.3 에 기록 |
| JS 코어 선반영물 인터페이스 변경 | §4 갱신 의무 + GC 포팅 메모. Plan 2 Task 0 에서 실제 인터페이스 대조 |
| `claude -p` 동시 opus 2개(lane) + verifier 차원 5개 | 10-02 §8 그대로 — `max_concurrency` 상수 |
| 잠금 공유를 JS 경로가 안 지킴 | `migrate-asis.md` Step 0 에 acquire 1줄 필수 — GC 기록으로 강제(doc-only 이지만 lock 파일 자체가 차단) |
| 산문 경로(216페이지)와 exec_path 표기 | `completed_at < 2026-07-28` → `prose` 로 1회 UPDATE. 경계일 전후 혼재 가능성은 notes 로만 |

---

## 10. 범위 밖

등록(Step 6)·Playwright(Step 7)·다중 페이지 배치(⑦ Send 팬아웃)·ASIS 파서(⑤)·조건부 규칙 주입(⑥)·템플릿 골격 생성(주입 방식 B)·산문 폴백 폐기·JS 재개 코어 퇴역. 각각 Plan 3 이후.

## 11. 가정

- `tools/facts-pack.py`·`sp-signature.py`·`sig-compare.py` 는 JS 코어 선반영 작업이 만든다. 이 스펙은 §4 의 인터페이스를 가정하며, 실제와 다르면 §4 를 고친다(코드 노드는 래퍼 한 층이라 영향이 작다).
- `sp-checker.py` 는 `SP_RESULT:` 요약줄과 exit 1(FAIL>0) 을 유지한다.
- verifier 하위 그래프는 10-02 §4.4 와 동일하며 이 문서는 입력(core state 인계)만 바꾼다.
- 상태표 파일명 `{TOBE_ID}_STATUSTABLE.md` 는 신규(JS 경로는 응답 본문에만 출력).
