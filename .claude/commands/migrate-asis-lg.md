# ASIS → TOBE 마이그레이션 — LangGraph 경로 (`/migrate-asis-lg`)

`$ARGUMENTS` 를 **그대로** `python -m orchestrator` 에 넘기고 결과 파일을 낭독한다. 이 커맨드는 판단·수정·조회를 직접 하지 않는다.

> **혼용 금지**: 이 커맨드는 `/migrate-asis`(JS 코어·산문)의 어떤 Step 도 대신 실행하지 않는다. 노드가 없는 단계(Playwright)는 상태표의 `미구현(Plan 3)` 그대로 보고하고 끝낸다. Workflow 도구·legacy-prose 호출 금지.

## 경로 설정

`{WORKSPACE_ROOT}`·`{LOGS_ROOT}` 는 `.claude/commands/migrate-asis/config.md` 에서 읽는다 (`migrate-asis.md` Step 0 의 "1) 설정 파일 읽기" 와 같은 방식). 아래 `python` 은 `{WORKSPACE_ROOT}/orchestrator/.venv/Scripts/python.exe` 를 뜻한다 (워크스페이스 루트에서 실행).

## VPN (run / resume 전후)

> DB 접근에 VPN 이 필요한 환경이면 실행 전에 직접 연결해 둔다. (현장 전용 VPN 자동화 스크립트는 공개 저장소에 포함하지 않았다.)

## 진행 현황 트레이·여러 건 레인 (2026-11-12)

- `run`/`resume` 시작 시 트레이 아이콘(`tools/migrate-tray.pyw`)이 자동으로 뜬다(한 개만). 클릭 → 진행 현황 창: 위는 **페이지 × 9단계 네모칸 표**(완료=초록·진행=파랑·판단대기=주황·중단=빨강·미진행=빈칸, 진행·대기·최근 12시간 완료), 아래는 선택 페이지 단계별 타임라인. 아이콘 색·숫자 = 전체 상태·진행+대기 건수, 완료/중단/판단대기 시 윈도우 알림. 할 일 없고 창 닫힌 채 10분이면 자동 종료. 끄기: `MIGRATE_TRAY=0`. 수동: `tools/migrate-status-gui.cmd` 또는 `bash tools/migrate-status.sh --gui`.
- 여러 건은 `bash tools/lane.sh <레인> <인자파일> [먼저 끝날 TOBE_ID]` (`run_in_background`) — 인자파일 한 줄에 run 인자 하나. 대기열이 `state/lanes/<레인>.json` 에 남아 창에 "대기" 로 보인다. **같은 부모의 서브페이지는 한 레인에서 순서대로**(SP 명명 충돌), 서로 다른 부모는 레인을 나눠 병렬 가능.

## 묶음 실행 — 부모+자식 페이지 (GC-079)

같은 부모의 페이지가 2개 이상이거나(부모+서브, 서브 여러 개) 이미 전달한 부모의 서브페이지 요청이면 **페이지별 run 대신 묶음으로** 돌린다.

```bash
MSYS_NO_PATHCONV=1 PYTHONIOENCODING=utf-8 python -m orchestrator family run <인자파일> [--parallel 2]   # run_in_background
python -m orchestrator family continue <BASE_ID>        # 중단·사람 판단 처리 뒤 남은 단계만
```

인자파일은 한 줄에 run 인자 하나(같은 BASE_ID 만). 단계: **0 조사**(프로그램 목록·ASIS 소스에서 요청에 없는 형제·TOBE ID 없는 이동 대상을 찾아 `❓` 로 출력 — 부모는 멈추지 않고 진행) → **1 계획**(순차: 구성원마다 SPEC·게이트까지, 앞 구성원의 신규 SP 이름을 다음 구성원에 "사용 금지" 로 전달. 끝에 연결 약속 `migrate-logs/{BASE}_FAMILY.md` 작성) → **2 생성**(병렬 기본 2: SP·백엔드·프론트·스캔·검증) → **3 연결**(연결 약속 범위 안에서 호스트↔자식 배선, 프론트만) → **4 마무리**(순차: 빌드·등록·기록 + 연결 여부 재확인).

보고: 구성원별 상태표는 기존과 같고, 묶음 결과는 `migrate-logs/{BASE}_FAMILY_RESULT.json` — `discovery.questions`(수령팀에 물을 것 → Teams 로 문의), `collisions`(SP 이름 충돌 — 생성 전 중단), `held`(보류 구성원), `unconnected`(연결 안 된 페이지), `host_resend`(이미 전달한 부모를 고쳤으면 true → `baseline-capture.py {부모} --force` 후 **함께 재전송**). 구성원이 사람 판단 대기(paused)면 기존 `resume {ID} --action …` 으로 풀고 `family continue`.

**묶음 판정은 그래프가 한다** — preflight 가 인자 파싱 직후 요청 장부(`teams_requests`)·전달 장부·tracker 로 "부모와 함께 요청됐는지"를 재서 STATUS `묶음 판정` 줄과 `warnings[]` 에 남긴다(`nodes/kin.py`, 읽기 전용·실행은 막지 않음). `묶음 대상 — … family run 권장` = 같은 요청에 같은 부모 페이지가 더 있는데 단독으로 돌고 있음 / `부모 … 이미 전달됨` = 연결 뒤 부모 함께 재전송 / `부모 … 기록 없음` = 여는 화면 확인 필요. 장부는 마지막 `deliveries.py sync` 시점 기준이므로 run 전에 sync 를 돌려 둔다.

탭 구조 기본값은 "부모가 목록+탭바 호스트, 자식은 별도 컴포넌트 import"(VFB004 방식). 빌드·C# 컴파일 검사는 실행 간 뮤텍스(`state/locks/dotnet-build.mutex`)로 한 번에 하나만 돈다.

## TOBE 최신화 (GC-060)

preflight 가 `tools/tobe-sync.py` 를 자동 실행한다(받기 전용 — 로컬 커밋·추적 파일 수정이 있으면 도구가 중단하고 경고로 남김). 받은 커밋이 있으면 `dotnet restore` 1회. 상태표 첫 행 `TOBE 동기화` 와 `warnings[]` 로 보고한다. 끄려면 config.md `TOBE_AUTO_SYNC=false`.

## SP 실행 동치 비교 (GC-062)

core(Phase 3·scan·record) 뒤, verifier 앞의 `sp_exec_compare` 코드 노드가 `tools/sp-exec-compare.py` 를 실행한다. 같은 DB 의 ASIS SP 와 TOBE SP 를 같은 입력(본문의 파라미터↔컬럼 짝에서 실데이터 샘플링 + 와일드카드·NULL 경계, 쌍당 ≤30 케이스)으로 `BEGIN TRAN … ROLLBACK` 안에서 실행해 결과셋과 변경 효과(영향 테이블 건수+체크섬, 감사 컬럼 제외)를 비교한다. 커밋은 없다. 쌍은 Phase 1 의 `spPairs`(새 실행) 또는 SPEC 의 "SP 목록" 표(단독 실행)에서 온다. 상태표 `SP 실행동치` 행, 보고서 `migrate-logs/{ID}_SPEXEC.md`, DIFF 는 `warnings[]`(재사용 SP 는 `PL 확인 필요` 로 구분 — 이 페이지에서 고치지 않음). 단독: `python tools/sp-exec-compare.py {TOBE_ID}`. 끄려면 `SP_EXEC_COMPARE_ENABLED=false`.

## 프로그램 등록 (GC-061)

post 구간 `build → register → finalize` 의 코드 노드가 Step 6 을 수행한다(형식 A·MAIN 만). taa005m 에 이미 있으면 등록 SP 를 다시 부르지 않고 `✅ 기등록`(url 이 생성 경로와 다르면 경고), EE001U 권한 행(taa009m)만 없으면 추가한다. 신규는 형제 행의 단글자 코드·SPEC 화면명·`tools/pii-check.py`(W 는 보수적으로 Y) 로 등록한다. 쓰기는 허용 목록 2개 SP 전용 `MssqlWriter`. 끄려면 `STEP6_REGISTER_ENABLED=false`. Playwright(Step 7) 는 아직 미구현.

## 분기 (첫 토큰)

| `$ARGUMENTS` | 실행(Bash, 워크스페이스 루트) |
|---|---|
| `-AS-IS: … -TO-BE: … [특이사항]` 또는 형식 B | `MSYS_NO_PATHCONV=1 PYTHONIOENCODING=utf-8 python -m orchestrator run -- $ARGUMENTS` (`run_in_background`) — ⚠ Git Bash 는 `/GEFF/…` 같은 인자를 `C:/Program Files/Git/GEFF/…` 로 바꿔 파싱을 깨뜨린다(VCJ003 실측). `MSYS_NO_PATHCONV=1` 필수 |
| `resume {TOBE_ID} [--action recheck\|proceed\|abort] [--note "…"]` | `python -m orchestrator resume …` (background) |
| `status {TOBE_ID}` | `python -m orchestrator status {TOBE_ID}` → stdout 그대로 |
| `graph` | `python -m orchestrator graph` → mermaid 그대로 |

## 완료 후 보고 (run / resume)

1. `{LOGS_ROOT}/{TOBE_ID}_RESULT.json` 을 Read. `status` 별:
   - `ok` → `{TOBE_ID}_STATUSTABLE.md` 를 그대로 출력 + `warnings[]` 를 "⚠ 경고" 목록으로.
   - `paused`(exit 3) → `interrupt[0]` 의 `point`·`summary`·`detail_path` 를 표로 보여주고, `actions` 세 가지 뜻을 안내: recheck(사람이 고친 뒤 재검사) / proceed(사유를 `--note` 로 남기고 진행) / abort(중단). 다음 명령 예: `/migrate-asis-lg resume {TOBE_ID} --action proceed --note "원문 이름 유지"`.
   - `blocked`(exit 2) → `reason`·`detail` 출력 + "`/migrate-asis-lg resume {TOBE_ID}` 로 실패 노드부터 재실행".
     단, interrupt abort 로 끝난 실행(`block_reason` 이 GATE_CRITICAL·PL_CONFLICT·MISSING_OBJECTS·ORPHAN)은 resume 불가 — 원인 정리 후 새 run.
   - `crashed`(exit 1) → `error` 출력 + resume 안내.
2. STATUS 실시간 확인 안내: `bash tools/migrate-status.sh {TOBE_ID} -f`.
3. **보호 SP 수정본 메모 (GC-063)**: `python tools/sp_revision_note.py pending {TOBE_ID}` — 미보고 건이 있으면 출력 문안을 보고에 그대로 싣고 "수령팀 메시지에 포함" 을 알린다(익스포트·Teams 전송 시 `send-file.py --notes-for {TOBE_ID}` 가 자동 첨부. Teams 전송은 **항상 요청 메시지에 답장** — `export.md` 6단계). record 노드가 `sp_revisions` 에 자동 메모하므로 Repository 가 `*_수정본` 을 부르는데 메모가 없으면 scan High(SP-REVISION-NOTE) 로 드러난다.

## 하지 않는 일
- SPEC·코드·SP 수정, DB 조회, tracker 갱신, 익스포트, 커밋. (전부 그래프 노드 또는 사용자 명시 요청)
