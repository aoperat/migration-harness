# ASIS → TOBE 마이그레이션 (단일 세트 생성)

ASIS 화면(`$ARGUMENTS`)을 TOBE로 마이그레이션합니다.

> **Zero-Gap 원칙**: 단 한 번의 실행으로 모든 기능이 동작하는 완성된 페이지를 생성한다.
> "다음 단계", "추후 구현", "TODO", `alert('미구현')`, `throw new NotImplementedException()` 은 **실패 조건**이다.

> **단일 세트 원칙**: 한 번 실행 = 요청된 페이지 6개 파일만 생성.
> 다른 서브페이지(_01, _02 등)는 생성하지 않는다. 별도로 명령해야 생성한다.

---

## 인자 파싱

### 형식 A — 경로 명시형 (신규 권장)

`$ARGUMENTS` 형식: `-AS-IS: /ASIS_PATH/ASIS_ID -TO-BE: /TOBE_PATH/TOBE_ID [특이사항...]`

```
-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003
```

파싱 규칙:
- `-AS-IS:` 다음 경로의 **마지막 세그먼트** = ASIS_ID (예: EDC26U)
  - `_NN` 접미사 없으면 SUBPAGE = `MAIN`, 있으면 SUBPAGE = `_NN`
  - `_NN` 접미사 있으면 ASIS_BASE_ID = 접미사 앞부분
- `-TO-BE:` 다음 경로의 **마지막 세그먼트** = TOBE_ID (예: VJC003)
  - 나머지 세그먼트들 = TOBE_PATH (예: ECFF/CORP/C)
- 두 플래그 뒤의 나머지 텍스트 = NOTES (없으면 `"없음"`)

경로에서 자동 추출 (Step 6 프로그램 등록용):
| 변수 | 추출 방법 | 예시 |
|------|----------|------|
| `REG_SYSTEM_CD` | TOBE_PATH 1번째 세그먼트 | ECFF |
| `REG_SUBSYSTEM_CD` | TOBE_PATH 2번째 세그먼트 | CORP |
| `REG_EOBMU_CD` | TOBE_ID에서 끝 숫자 제거 | VJC003 → VJC |
| `REG_SORT_SEQ` | TOBE_ID 끝 숫자의 정수값 | VJC003 → 3 |
| `REG_URL` | 아래 **REG_URL 규칙** 참조 (`-Url` 직접 지정 시) | `/ECFF/CORP/C/` 등 |
| `REG_PAGE_FOLDER` | `TOBE_PATH`를 `/`로 split했을 때 **3번째 세그먼트** (pages 하위 `A`/`C`/`F`). 2단만 있으면 비움 | `ECFF/CORP/A` → `A` |
| `REG_PROGRAM_NM` | Phase 1 완료 후 SPEC에서 추출 (아래 참조) | 샘플센터 호실관리 |

**REG_URL 규칙 (필수 — 잘못 넣으면 탭 경로가 `…/vja006VJA006` 처럼 붙거나 페이지 없음)**

- 클라이언트 `getPageLoaderByTabPath`는 **`ECFF/CORP/A/VJA006`** 같이 `시스템/서브시스템/SubModule폴더/프로그램ID` 형태를 기대한다 (`80.Client/.../pages/{SubModule}/{TOBE_ID}.tsx`).
- `TOBE_PATH`가 **세 그룹**이면(예: `ECFF/CORP/A`) `taa005m.url`에는 **그 중 “페이지 TSX가 있는 폴더”까지** 반영한다. 단순 공식 `/{system}/{subsystem}/{tobe_id_lower}`만 쓰면 **SubModule(`A`/`C`/`F` 등)이 빠져** 로더가 TSX를 못 찾는다.
- **절대 금지**: `url`에 이미 `…/vja006`(프로그램 ID 소문자)까지 넣은 뒤, LEFT메뉴 SP가 뒤에 `program_id`(`VJA006`)를 **슬래시 없이** 이어붙이는 패턴 — 결과가 **`…/vja006VJA006`** 이 되어 “페이지를 찾을 수 없습니다”가 난다. 이 경우 DB에서 `url`을 **베이스만**(예: `/ecff/corp/a/` 끝 슬래시, 또는 기존 동작 중인 동일 모듈 행과 동일 패턴)으로 수정한다.
- 서브모듈 없이 2단만 있으면(예: `ECFF/CORP` + 파일이 바로 `pages/VJC003`) → `/ecff/corp/` (끝 슬래시, program ID 미포함 — KI-003)

> `REG_PROGRAM_NM` 추출: Phase 1 완료 후 Bash로  
> `grep -m1 "화면명" {SPECS_ROOT}/{TOBE_ID}_SPEC.md | sed 's/.*화면명\*\*: //'`

형식 A 예시:
- `-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003`  
  → ASIS_ID=EDC26U, TOBE_ID=VJC003, TOBE_PATH=ECFF/CORP/C, SUBPAGE=MAIN  
  → REG_SYSTEM_CD=ECFF, REG_SUBSYSTEM_CD=CORP, REG_EOBMU_CD=VJC, REG_SORT_SEQ=3

---

### 형식 B — 기존 단순형

`$ARGUMENTS` 형식: `<ASIS_ID> <TOBE_ID | FULL_PATH/TOBE_ID> [특이사항...]`

- 첫 번째 인자 = ASIS_ID (필수). 서브페이지 접미사 포함 가능.
  - `_NN` 접미사 없으면 → ASIS_BASE_ID = ASIS_ID, SUBPAGE = `MAIN`
  - `_NN` 접미사 있으면 → ASIS_BASE_ID = 접미사 앞부분, SUBPAGE = `_NN`
- 두 번째 인자 = TOBE_ID (필수). **자동 변환 없음 — 반드시 직접 지정해야 한다.**
  - `/` **미포함** → TOBE_ID 직접 지정, TOBE_PATH 자동 감지
  - `/` **포함** → 마지막 세그먼트 = TOBE_ID, 나머지 = TOBE_PATH
  - TOBE_ID에 `_NN` 접미사가 있으면 SUBPAGE 재확인 (ASIS_ID에서 추출한 값과 일치해야 함)
- 두 번째 인자가 없으면 → **오류. TOBE_ID를 반드시 지정하라고 사용자에게 안내하고 중단한다.**
- **세 번째 인자 이후** = NOTES (특이사항, 선택). 공백으로 구분된 나머지 전체를 하나의 문자열로 합친다.
  - NOTES가 없으면 `"없음"`으로 처리한다.
  - 예: `CIA02U GEFF/GENA/A/TIA02U 그리드 없이 폼 입력만 사용` → NOTES=`"그리드 없이 폼 입력만 사용"`

> ⚠️ 형식 B는 TOBE_PATH를 자동 감지할 수 없어 **Step 6 프로그램 자동 등록이 실행되지 않는다.**  
> 프로그램 등록이 필요하면 형식 A 사용을 권장한다.

형식 B 예시:
- `/migrate-asis CCB190 /system/testpages/TEST44` → ASIS_BASE_ID=CCB190, TOBE_ID=TEST44, SUBPAGE=MAIN, NOTES=없음
- `/migrate-asis CCB190_01 /system/testpages/TEST44_01` → ASIS_BASE_ID=CCB190, TOBE_ID=TEST44_01, SUBPAGE=_01, NOTES=없음
- `/migrate-asis CIA02U GEFF/GENA/A/TIA02U` → ASIS_BASE_ID=CIA02U, TOBE_ID=TIA02U, SUBPAGE=MAIN, NOTES=없음
- `/migrate-asis CIA02U_02 GEFF/GENA/A/TIA02U_02` → ASIS_BASE_ID=CIA02U, TOBE_ID=TIA02U_02, SUBPAGE=_02, NOTES=없음
- `/migrate-asis CIA02U GEFF/GENA/A/TIA02U 저장 버튼 없이 조회만` → ASIS_BASE_ID=CIA02U, TOBE_ID=TIA02U, SUBPAGE=MAIN, NOTES=`"저장 버튼 없이 조회만"`

**한 번 실행에 생성되는 파일: 6개**
- Controller, Service, Repository, DTO (백엔드 4개)
- TypeScript interface, TSX 페이지 (프론트엔드 2개)

---

## 오케스트레이션 아키텍처

```
Step 0 (오케스트레이터 직접) — 시작 시각 캡처
   Bash: date "+%Y-%m-%d %H:%M" → START_TIME 변수에 저장
   ↓
Phase 1 (foreground) — 분석 에이전트 1개
   요청된 ASIS 파일 읽기 → {SPECS_ROOT}/{TOBE_ID}_SPEC.md 생성
   로그 파일 생성 (시작 일시에 START_TIME 기록)
   ↓ 완료 후
Phase 2a (background) — 백엔드 생성 에이전트 ──┐
   SPEC 읽기 → 백엔드 4개 파일 생성            │
Phase 2b (background) — 프론트엔드 생성 에이전트 │  병렬 실행 (단일 메시지에서 동시 시작)
   SPEC 읽기 → 프론트엔드 2개 파일 생성        │
Phase 2c (background) — SP 생성 에이전트 ───────┘
   SPEC의 SP 목록 읽기 → mcp__mssql__execute_sql로 DB에 직접 SP 생성
   ↓ 2a + 2b + 2c 셋 다 완료 후 (TaskOutput으로 대기)
Phase 3 (foreground) — 갭 스캔 에이전트 1개
   생성된 6개 파일 검증 → 갭 발견 시 즉시 수정
   마이그레이션 로그 업데이트 (백엔드·프론트엔드·SP 모두 포함)
   ↓ 완료 후
Step 4 (오케스트레이터 직접) — 완료 시각 기록
   Bash: date "+%Y-%m-%d %H:%M" → END_TIME 변수에 저장
   Edit tool로 로그 파일의 "완료 일시" / "소요 시간" 직접 수정
   ↓
Step 4.5 (오케스트레이터 직접) — progress-tracker.md 행 추가 [항상]
   Phase1~3=✅, 빌드·Playwright·등록=⏭ 초기값으로 행 추가 (Step 5~7과 무관)
   ↓
Step 4.7 (오케스트레이터 직접) — 본류 적대적 검증 + 자동수정 [EXEC_VERIFY_AFTER=true]
   verifier-core.js 호출 → ASIS↔생성코드 5차원 적대 검증
     → [EXEC_VERIFY_AUTOFIX=true] Triage(수정가능 분류) → Fix → 독립 재검증 1회
     → VERIFY.md 기록 (해소분 / 미수정 잔존 사유별 / 후속 Step 입력)
   FAIL이어도 중단 안 함 — 잔존 결함 보고 후 Step 5로 진행
   pipelineInputs 는 Step 6 등록 등에 반드시 반영
   ↓
Step 5 (오케스트레이터 직접) — 빌드 검증 [선택]
   dotnet build LEGACYSOLUTION2026.sln → 오류 시 자동 수정 에이전트 → 재빌드
   최대 2회 재시도 후 실패 시 결과 기록 후 Step 6으로 진행
   ↓
Step 6 (오케스트레이터 직접) — 프로그램 등록 + EE001U 권한 등록 [형식 A + MAIN만]
   taa005m 미등록 → mcp__mssql__execute_sql로 직접 등록 (단글자 코드 사용)
   등록 완료 → Step 7으로 진행
   ↓
Step 7 (오케스트레이터 직접) — Playwright 기능 검증 [선택]
   0-0) 서버 자동 재시작 (EXEC_SERVER_RESTART=true인 경우만) → 90초 대기
   EXEC_SERVER_RESTART=false면 건너뜀 / true면 90초 타임아웃 시에만 건너뜀
   재로그인 → 메뉴검색 → 페이지 접근 → 렌더링·콘솔·API 검증
   오류 발견 시 → 자동 수정 에이전트 → 재검증 (최대 1회)
```

**왜 이 구조인가:**
- **시간 정확성**: 에이전트는 현재 시각을 모름 → 오케스트레이터가 Bash로 직접 캡처
- **병렬 생성 속도**: Phase 2a(백엔드)·2b(프론트엔드)·2c(SP) 동시 실행 → Phase 2 시간 단축
- **컨텍스트 집중**: 각 에이전트는 quick-ref만 먼저 로드하고 rules는 SPEC 특성에 맞는 서브 파일만 조건부 로드 (토큰 절약 최적화)
- **SP DB 직접 생성**: Phase 2c는 SQL 파일을 생성하지 않고 mcp__mssql__execute_sql로 DB에 직접 SP를 생성함
- **SP 명명 단일 원천**: 시스템명·분류명·프로그램명 등은 **DB에서 조회한 값을 Phase 1이 SPEC `## DB 메타 — SP 명명 고정`에 표로 저장**한 뒤, Phase 2a·2c는 그 SPEC만 따른다. program_id·ASIS SP명·URL 등으로 **재추정해 프로시저 이름을 바꾸지 않는다** (오류 방지).
- **충돌 방지**: 로그 업데이트는 Phase 3이 전담 → 2a·2b·2c 동시 쓰기 충돌 없음
- 한 번 실행 = 한 세트 → 다른 서브페이지가 필요하면 별도 명령으로 실행

---

## 자동 연속 실행 원칙 (오케스트레이터 필수 준수)

**이 커맨드는 Step 0 → Phase 1 → SPEC 검증 → Phase 2(병렬) → Phase 3 → Step 4 → Step 4.7(본류 적대적 검증) → Step 5 → Step 6(프로그램 등록) → Step 7(Playwright 검증) → Step 8(원본 스냅샷·익스포트 — 요청 건 전부 완료 후 1회) 순서로 사용자 개입 없이 자동으로 연속 실행한다.**

- 각 단계 완료 후 사용자에게 확인을 요청하거나 중간 보고 후 대기하지 않는다.
- 단계 사이에 "완료됐습니다" 등의 메시지를 출력하고 멈추지 않는다.
- 오류·중단 조건(DB 실패, SPEC 미생성 등)에 해당할 때만 사용자에게 알리고 멈춘다.
- 모든 Phase가 완료된 후 최종 요약 한 번만 출력한다.

### 최종 상태 표 (응답 종료 시 항상 출력)

모든 단계가 끝나 응답을 종료할 때(정상 완료·중단 무관) **반드시 아래 형식의 상태 표를 마지막에 출력한다.**
미실행 단계는 `⏭`(EXEC 플래그 off / 조건 미해당), 실패·중단은 `❌`, 경고 잔존은 `⚠️ N`으로 표기한다.

```
| 단계 | 상태 |
|---|---|
| ASIS → TOBE | {ASIS_ID} → {TOBE_ID} ({TOBE_PATH}) |
| Phase 1 (분석/SPEC) | ✅ / ❌ |
| Phase 1.5 SPEC 게이트 | ✅ PASS / ⚠️ 자동수정 N / ⏭ 건너뜀 / ❌ |
| Phase 2a 백엔드 (4파일) | ✅ / ❌ |
| Phase 2b 프론트 (2파일) | ✅ / ❌ |
| Phase 2c SP | ✅ N건 / ❌ |
| Phase 3 갭스캔 | ✅ 갭 0 / ⚠️ N |
| 재사용 SP 보호 (GC-026) | ✅ N건 무변경 / ⚠️ 위반 N건 (SP명) / ⏭ 재사용 없음 / ❓ DB 미연결 |
| scan.sh | PASS {SCAN_PASS} / FAIL {SCAN_FAIL} |
| C# 컴파일 (Step 3.5) | ✅ 오류 0 / ❌ 오류 N / ❌ 컴파일 제외 파일 / ❌ 비표준 파일명 / ⚠️ 판정불가 (기존 오류 N) / ⚠️ 미검사 (사유) / ⏭ 백엔드 없음 (backendSkip만) — 4.7 이 .cs 수정 시 `(4.7 수정 후 재검사)` |
| 도달성(연결) (Step 3.6) | ✅ 연결 / ⚠️ 미연결 |
| 본류 적대적 검증 (Step 4.7) | ✅ PASS / ✅ PASS (자동수정 {n}건) / ❌ FAIL C{n}·H{n} (자동수정 {n}건) / ⏭ 건너뜀 / ⏭ 미보유 / ⚠️ 검증 死 |
| 빌드 (Step 5) | ✅ / ❌ / ⏭ |
| 프로그램 등록 (Step 6) | ✅ / ⏭ |
| Playwright (Step 7) | ✅ / ❌ / ⏭ |
| 원본 스냅샷·익스포트 (Step 8) | ✅ 스냅샷 N페이지 · ZIP {경로} / ⏭ 다른 요청 건 진행 중 / ⚠️ SP 미캡처(DB) |
| 난이도 | {N}점 / 5점 |
| 소요 시간 | {시작}~{완료} ({분}분) |
```

---

## Step 0 — 설정 읽기 + 시작 시각 캡처 (오케스트레이터 직접 실행)

**Phase 1 에이전트를 실행하기 전에 반드시 아래 순서로 실행한다.**

**0) 필수 도구 사전 로드 (ToolSearch)**

mcp__mssql__execute_sql은 deferred 도구이므로 사용 전 반드시 스키마를 로드해야 한다.
아래 ToolSearch 호출을 Step 0 시작 시 즉시 실행한다:

```
ToolSearch: query="select:mcp__mssql__execute_sql", max_results=1
```

→ 로드 완료 후 곧바로 다음 단계로 진행한다. 사용자에게 별도 보고하지 않는다.

**1) 설정 파일 읽기 (Read tool)**

`.claude/commands/migrate-asis/config.md` 를 읽어 아래 변수에 저장한다:
- `WORKSPACE_ROOT`        ← 메타 저장소 루트 (`{DB_PATH}`, `tools/*` 기준)
- `COMMANDS_ROOT`
- `TOBE_ROOT`
- `ASIS_2024_ROOT`
- `ASIS_2015_ROOT`
- `SPECS_ROOT`
- `LOGS_ROOT`
- `FIX_LOGS_ROOT`
- `DB_PATH`               ← SQLite tracker/known_issues/column_map/popup_registry/view_templates 위치

경로 변경이 필요할 때는 해당 파일만 수정하면 된다.

**1.5) 실행 범위 확정**

config.md의 아래 세 변수를 읽어 실행 범위를 결정한다. 이후 각 Step은 이 결정을 따른다. **개별 단계 내 재확인 금지.**

| 변수 | 기본값 | 결정 |
|---|---|---|
| STEP5_BUILD_ENABLED | true | true → Step 5 빌드 검증 실행 / false → 건너뜀 |
| STEP7_SERVER_RESTART_ENABLED | true | true → 서버 재시작 실행 / false → 건너뜀 |
| STEP7_PLAYWRIGHT_ENABLED | true | true → Playwright 검증 실행 / false → 건너뜀 |
| SPEC_VERIFY_ENABLED | true | true → Phase 1.5 SPEC 게이트 (트리거 해당 시) / false → 건너뜀 |
| VERIFY_AFTER_MIGRATE | false | true → Step 4.7 본류 적대적 검증(verifier-core) 자동 실행 / false → 건너뜀 |
| VERIFY_AUTOFIX | true | true → Step 4.7 확정 결함을 같은 실행에서 자동 수정(Triage→Fix→재검증 1회) / false → 보고만 |
| VERIFY_AUTOFIX_LOW | true | true → 자동수정에 `mechanical` Low 포함 / false → Critical·High만 수정 |
| USE_HARNESS | false | true → Phase 1~3.4-bis를 Workflow 코어로 실행 / false → 산문 경로 |

각 변수 값을 아래 이름으로 기억한다 (값이 없으면 `false`로 처리):
- `EXEC_STEP5` = STEP5_BUILD_ENABLED 값
- `EXEC_SERVER_RESTART` = STEP7_SERVER_RESTART_ENABLED 값
- `EXEC_PLAYWRIGHT` = STEP7_PLAYWRIGHT_ENABLED 값
- `EXEC_SPEC_VERIFY` = SPEC_VERIFY_ENABLED 값 (단 이 변수만 **값이 없으면 `true`** — 게이트는 권장 기본 활성)
- `EXEC_VERIFY_AFTER` = VERIFY_AFTER_MIGRATE 값 (값이 없으면 `false`) — Step 4.7 본류 적대적 검증 자동 실행 여부
- `EXEC_VERIFIER_ADVERSARIAL` = VERIFIER_ADVERSARIAL 값 (값이 없으면 `false`) — Step 4.7 검증의 결함 적대적 2차검증 on/off
- `EXEC_VERIFY_AUTOFIX` = VERIFY_AUTOFIX 값 (값이 없으면 **`true`** — 결함 방치 방지가 기본) — Step 4.7 결함 자동수정 on/off
- `EXEC_VERIFY_AUTOFIX_LOW` = VERIFY_AUTOFIX_LOW 값 (값이 없으면 **`true`**) — 자동수정에 `mechanical` Low 포함 여부
- `EXEC_HARNESS` = USE_HARNESS 값 (값이 없으면 `false`)
- `EXEC_VERIFY_FIX` = USE_VERIFY_FIX_HARNESS 값 (값이 없으면 `false`) — Step 3.4(scan)·3.5(C# 컴파일) 수정 루프 하네스화 여부

**2) 시작 시각 캡처 (Bash tool)**

```bash
date "+%Y-%m-%d %H:%M"
```

→ 출력값을 `START_TIME`으로 기억한다. (예: `2026-03-03 14:35`)
→ 이 값을 Phase 1 에이전트 프롬프트의 `{START_TIME}` 자리에 그대로 삽입한다.

**2-1) SP 작성자(담당자) 조회 (Bash) — GC-036**

```bash
python "{WORKSPACE_ROOT}/tools/program-list/pl.py" owner {TOBE_ID} --plain
```

→ 출력 한 줄을 `SP_AUTHOR`로 기억한다 (프로그램 목록 엑셀 `담당자` 칸, 서브페이지는 부모 ID로 폴백). 빈 줄이면 `SP_AUTHOR = ""`.
→ 신규 SP 헤더 `-- 작 성 자 :` 에 들어간다. 추정·임의 기입 금지 — 빈 값이면 공란으로 생성된다.
→ **exit 3 (`PL_OWNER_WARN 인덱스 없음`)** 이면 `python "{WORKSPACE_ROOT}/tools/program-list/pl.py" download` 1회 후 재조회한다. 그래도 실패하면 `SP_AUTHOR = ""`로 진행하되 최종 보고에 "작성자 공란(프로그램 목록 인덱스 없음)"을 명시한다.
→ 인덱스가 오래돼 못 찾았다고 의심되면 `/findpage {TOBE_ID}` 동기화 후 다시 조회한다 (필수 아님).

**2-1b) 프로그램 목록 SP 정답지 조회 + 엑셀 신선도 (Bash) — GC-054**

```bash
python "{WORKSPACE_ROOT}/tools/program-list/pl.py" sp {TOBE_ID} --json
```

→ JSON 의 `names` 배열을 `PL_SP_NAMES`, `"엑셀 {excel_modified} · 동기화 {synced_at}"` 을 `PL_SP_META` 로 기억한다. `src=none`(엑셀에 행 없음) 또는 `names=[]` 면 `PL_SP_NAMES = []`, `PL_SP_META = ""`.
→ 엑셀 `TO-BE프로시저명` 은 PL 이 **미리 변환해 둔 SP 의 정답지**다 (미이관 페이지 기준 1,788건 중 987건이 이미 DB 에 존재 — 구매 84%). 코어가 SPEC 확정 SP명을 이 목록에 맞추고(게이트 축 F Critical → 자동 정정), 2c 는 이 이름으로만 재사용·생성한다. 구매·회계처럼 PL 이 먼저 변환한 업무에서 AI 가 "없다"고 보고 `차세대_일반행정_…`·`(신)`·`_NN` 사본을 만드는 사고 방지. scan `SP-PL-MISMATCH` 가 사후 확인.
→ **엑셀 신선도**: `synced_at` 이 **7일 이상** 지났거나 exit 3(인덱스 없음)이면 `python "{WORKSPACE_ROOT}/tools/program-list/pl.py" download` 1회 후 재조회한다. 실패하면 그대로 진행하되 최종 보고에 "프로그램 목록 {synced_at} 동기화본 사용" 을 명시한다.

**2-1c) TOBE 소스 신선도 확인 (Bash) — GC-054 (2-2 VPN 확보 뒤 실행해도 된다)**

```bash
git -C "{TOBE_ROOT}" fetch -q 2>/dev/null; git -C "{TOBE_ROOT}" rev-list --count HEAD..@{u} 2>/dev/null || echo "?"
```

→ 출력이 `0` 이 아니면 사용자에게 **"TOBE 가 원격보다 N 커밋 뒤처짐 — `python tools/tobe-sync.py` 로 최신 받기 권장"** 을 한 줄 알리고 그대로 진행한다 (자동 pull 금지 — tobe-sync 가 로컬 수정·미추적 산출물 보호를 전담). `?` 면 "원격 확인 불가(VPN/네트워크)" 로 표기. 뒤처진 상태로 생성하면 형제 페이지 참조가 낡은 코드가 되고 작업자가 이미 push 한 경로에 파일을 또 만들 수 있다.

**2-1d) 사전 실측 facts 생성 (Bash) — GC-055 "정답지 선입력" (2-2 VPN·3) DB 확인 뒤 실행)**

```bash
python "{WORKSPACE_ROOT}/tools/facts-pack.py" {TOBE_ID} {ASIS_ID} --out "{LOGS_ROOT}/{TOBE_ID}_FACTS.json"
```

→ 요약줄 `FACTS_RESULT: pl=… taa005m=n family=n equiv=n pl_sp_exists=a/b` 를 확인하고 출력 경로를 `FACTS_PATH` 로 기억한다. Phase 1 LLM 이 MCP 로 하던 결정론 조회(taa005m→taa003m→taa004m→taa002m 명명 메타·같은 프로그램명 차세대_ SP 실측·엑셀 ASIS SP 를 이미 이관한 SP 헤더·정답지 SP 실재·담당자)를 코드가 한 번에 만든 것이다 — Phase 1 은 이 파일을 먼저 Read 하고 재조회하지 않는다.
→ `⚠` 줄(동기화 7일 경과·taa005m 미등록·약칭 매핑 없음)은 사용자에게 한 줄로 알린다. 도구 실패(pymssql·DB)면 `FACTS_PATH = ""` 로 진행 — 코어가 Phase 1 에이전트에게 자체 실행을 지시한다.
→ Phase 2 의 **역전 생성**(2c → `tools/sp-signature.py` 실측 → 2a∥2b 시그니처 주입 → `tools/sig-compare.py` 기계 대조 → 산출물별 수정 1회)은 코어가 전담한다. 산출물: `{LOGS_ROOT}/{TOBE_ID}_SPSIG.json`(실측 시그니처)·`{TOBE_ID}_SIGCMP.json`(대조 결과).

**2.5) 진행상황 파일(STATUS) 초기화 + 상시 기록 규칙 (Bash) — GC-021**

실행 중(수십 분) 사용자가 어느 단계인지 실시간 확인할 수 있도록 `{LOGS_ROOT}/{TOBE_ID}_STATUS.md` 타임라인을 초기화한다:

```bash
STATUS="{LOGS_ROOT}/{TOBE_ID}_STATUS.md"
{
  echo "# {TOBE_ID} 진행상황 — 실시간 타임라인"
  echo ""
  echo "> 확인 방법: 이 파일을 에디터로 열어두거나(자동 새로고침) 터미널에서"
  echo "> \`bash tools/migrate-status.sh {TOBE_ID}\` (1회 출력) / \`bash tools/migrate-status.sh {TOBE_ID} -f\` (실시간 tail)"
  echo ""
  echo "- [$(date '+%H:%M')] ■ 시작 — ASIS {ASIS_ID} → {TOBE_ID}"
} > "$STATUS"
```

**상시 기록 규칙 (이후 전 단계 적용 — 재확인 없이 따른다)**:
- 오케스트레이터는 **자신이 직접 수행하는 각 단계의 경계**마다 같은 형식으로 1줄씩 append 한다:
  - Workflow 코어 호출 직전: `echo "- [$(date '+%H:%M')] ▶ 코어(Phase1~3) 실행 — 상세는 /workflows" >> "$STATUS"` (verify-fix / verifier 코어도 동일 요령)
  - 코어 완료 직후·Step 3.6·4·4.5·4.7·5·6·7 각 시작/완료 시 `▶`/`✔` 줄
  - 응답 종료 직전(최종 상태 표 출력 전): `✅ 전체 완료` 또는 `❌ 중단 — {사유}` 줄
  - 같은 시점에 **실행 잠금 해제**: `"{WORKSPACE_ROOT}/orchestrator/.venv/Scripts/python.exe" -m orchestrator lock release {ASIS_BASE_ID} {TOBE_ID}` (Step 0 2-3 과 짝)
- **코어(Workflow) 내부 단계는 각 에이전트가 스스로 이 파일에 기록한다** — 코어 JS 프롬프트에 `[진행기록]` 지시가 내장되어 있다(정본: `.claude/workflows/*-core.js`). 오케스트레이터가 대신 쓰지 않는다.
- STATUS 파일은 타임라인 append 전용이다 — 기존 줄 수정·삭제 금지, 다른 내용 작성 금지.

**2-2) VPN 연결 확인**

> DB 접근에 VPN 이 필요한 환경이면 실행 전에 직접 연결해 둔다. (현장 전용 VPN 자동화 스크립트는 공개 저장소에 포함하지 않았다.)

**2-3) 실행 잠금 (Bash) — LangGraph 경로와 공유, 같은 부모 동시 실행 차단**

```bash
"{WORKSPACE_ROOT}/orchestrator/.venv/Scripts/python.exe" -m orchestrator lock acquire {ASIS_BASE_ID} {TOBE_ID}   # exit 2 면 "같은 부모 실행 중" — 중단하고 사용자에게 알린다
```

→ 응답 종료 직전(VPN lease 해제와 같은 시점) `... -m orchestrator lock release {ASIS_BASE_ID} {TOBE_ID}`.
→ venv(`orchestrator/.venv`)가 없으면 잠금 단계를 건너뛰고 "⚠ 실행 잠금 미적용(venv 없음)" 경고만 출력한다. 잠금은 6시간 TTL 이라 해제를 빠뜨려도 만료된다.

**3) DB 연결 확인 (mcp__mssql__execute_sql) ← 반드시 Phase 1 전에 실행**

아래 쿼리를 실행해 DB 연결 상태를 확인한다:

```sql
SELECT 1 AS db_ok
```

- **성공(결과 반환)** → 계속 진행한다.
- **실패(오류 발생 또는 타임아웃)** → **즉시 중단**한다.
  - 아래 메시지를 출력하고 Phase 1·2·3 에이전트를 **일절 실행하지 않는다.**
  - 이후 어떤 파일도 생성하거나 수정하지 않는다.

  ```
  ❌ DB 연결 실패 — 마이그레이션을 중단합니다.

  Phase 1(분석), Phase 2(파일 생성), Phase 2c(SP 생성) 모두 DB를 사용하므로
  연결이 없는 상태에서 실행하면 잘못된 산출물이 생성됩니다.

  조치 후 다시 실행해 주세요:
  1. MCP MSSQL 서버가 실행 중인지 확인
  2. config.md의 DB 접속 정보(서버·DB명) 확인
  3. 네트워크/방화벽 상태 확인
  ```

---

## 하네스 경로 (EXEC_HARNESS = true 인 경우 — Phase 1~3.4-bis 대체)

> `EXEC_HARNESS = false`면 이 섹션 전체를 건너뛰고 `legacy-prose.md`의 `[LEGACY-A]` 산문 경로(Phase 1 실행~Step 3.4-bis)를 그대로 따른다 (아래 "Phase 1 ~ Phase 3 — 산문 폴백" 스텁 참조).
> `true`면 이 섹션을 실행하고, 완료 후 **Step 3.4(scan.sh)로 바로 진행**한다
> (legacy-prose.md의 Phase 1 실행 / Phase 1 완료 검증 / Phase 1.4 / Phase 1.5 / Phase 2 / Phase 3 / Step 3.4-bis는 실행하지 않는다 — 코어가 전부 수행함).
> 이 커맨드가 Workflow 도구 호출을 명시하므로 별도 opt-in 확인은 불필요하다.

**1) Workflow 코어 호출**

Workflow tool을 아래로 호출한다 (args의 키 이름·철자 엄수):

```
Workflow:
  scriptPath: "{WORKSPACE_ROOT}/.claude/workflows/migrate-asis-core.js"
  args: {
    tobeId: "{TOBE_ID}", asisId: "{ASIS_ID}", asisBaseId: "{ASIS_BASE_ID}",
    subpage: "{SUBPAGE}", tobePathOverride: "{TOBE_PATH 또는 '없음'}", notes: "{NOTES 또는 '없음'}",
    startTime: "{START_TIME}", specVerify: {EXEC_SPEC_VERIFY}, dryRun: false,
    commandsRoot: "{COMMANDS_ROOT}", tobeRoot: "{TOBE_ROOT}",
    asis2024Root: "{ASIS_2024_ROOT}", asis2015Root: "{ASIS_2015_ROOT}",
    specsRoot: "{SPECS_ROOT}", logsRoot: "{LOGS_ROOT}", fixLogsRoot: "{FIX_LOGS_ROOT}",
    dbPath: "{DB_PATH}", spAuthor: "{SP_AUTHOR}",   // GC-036 — 2-1) 조회값, 없으면 ""
    plSpNames: {PL_SP_NAMES}, plSpMeta: "{PL_SP_META}",   // GC-054 — 2-1b) 엑셀 'TO-BE프로시저명' 정답지(문자열 배열), 없으면 [] / ""
    factsPath: "{FACTS_PATH}"   // GC-055 — 2-1d) facts-pack.py 출력 경로, 실패 시 ""
    // 선택 (GC-034) — 직전 실행이 blocked/MISSING_OBJECTS 였고 사용자가 결정을 준 경우에만:
    // missingObjAck: true, missingObjDecision: "{사용자 결정 원문}"
  }
```

background로 실행되므로 완료 notification을 기다린 후 반환 객체를 읽는다.

**2) 반환 status 분기**

| status / reason | 처리 |
|---|---|
| blocked / ARGS_INVALID | args 키 누락(missingArgs 목록 출력) — 호출 블록의 키 이름·철자 확인 후 재호출 |
| blocked / SPEC_MISSING | 산문 "Phase 1 완료 검증"의 ❌ SPEC 생성 실패 메시지 출력 후 중단 |
| blocked / GATE_FAILED | SPEC 게이트 에이전트가 응답 없이 종료 — 재실행 또는 EXEC_SPEC_VERIFY 확인 후 재시도 |
| blocked / GATE_CRITICAL | ⛔ 메시지 출력 후 중단: "SPEC 게이트 FAIL — 자동 수정 후에도 Critical {C}건 잔존: {TOBE_ID}. 업무 판단 필요 — SPEC 수동 정정 후 /migrate-asis 재실행. 상세: {FIX_LOGS_ROOT}/{TOBE_ID}_SPECGATE.md" + gate.findings의 Critical 항목 1~2줄씩 요약. gate 객체를 `{FIX_LOGS_ROOT}/{TOBE_ID}_SPECGATE.md`에 Write 후 중단 (전체 템플릿: legacy-prose.md Phase 1.5) |
| blocked / MISSING_OBJECTS | ⛔ GC-034 — ASIS SP가 참조하는 테이블·SP가 DB에 없다. **자동 생성·치환하지 않고 중단**한다. 사용자에게 `missing[]`를 표(객체 · 종류 · 참조 SP · 쓰임)로 보여주고 "PL 확인 필요 — 안 쓰는 기능인지, 새로 만들 예정인지, 다른 테이블로 바뀌었는지" 를 묻는다. `dynamicSqlSps`가 있으면 "동적 SQL 부분은 미검사"도 함께 알린다. 사용자가 결정을 주면 같은 args에 `missingObjAck: true, missingObjDecision: "{결정 내용 그대로}"` 를 더해 코어를 재호출한다 (Phase 1부터 다시 돈다 — SPEC 덮어씀). 결정 예: "원문 이름 유지" / "tke217h로 대체(PL 확인)" / "Etc3 기능 제외" |
| blocked / PHASE2_FAILED | "Phase 2 {failed} 에이전트가 재시도 후에도 실패" 보고 후 중단 |
| blocked / PHASE3_FAILED | 갭 스캔 에이전트가 응답 없이 종료 — 갭 미검증 상태이므로 재실행 |
| ok | 3)으로 진행 |

**3) ok 후처리**

1. 가드: `test -f "{SPECS_ROOT}/{TOBE_ID}_SPEC.md"` → SPEC_MISSING이면 중단 (자기보고 이중 확인).
2. `gate`가 null이 아니면 `{FIX_LOGS_ROOT}/{TOBE_ID}_SPECGATE.md`에 findings를 Write (사후 감사).
3. `gateAutoFixed = true`면 Step 4.5 tracker / 로그에 `⚠️ SPEC게이트 자동수정` 표시.
4. `layout.pass = false`면 tracker에 `⚠️ 레이아웃 FAIL {violations 수}` 표기.
4-0. `spProtect.altered` 가 비어 있지 않으면 (GC-026 위반 — 재사용 SP가 실행 중 ALTER 됨) tracker notes 에 `⚠️ 재사용SP 변경: {names}` 를 남기고, 로그와 최종 상태표 "재사용 SP 보호" 행에 ⚠️ 로 표시하며, 사용자에게 **원복·소유자 확인 필요**를 명시한다. `spProtect.reused` 가 비어 있으면 상태표에 ⏭, `checked=false` 면 ❓.
4-1. `backendSkip = true`면 Step 4.5에서 `P2A='⏭'; P2C='⏭'` 로 설정 (Phase 2a·2c 미디스패치 — ✅ 오기록 금지).
4-2. `userCond.gap = true`면 (GC-033 — ASIS 권한·사용자조건 분기 건수 > SPEC 분기표 행 수) tracker notes 에 `⚠️ 권한분기 누락의심 {asis}/{specRows}` 를 남기고 Step 4.7 검증 결과에서 (f) 항목을 확인한다.
4-3. `missingObj` (GC-034): `asis` 가 비어 있지 않으면 로그에 "미존재 참조 객체" 절(객체·사람 결정 `decision`)을 남긴다. `introduced` 가 비어 있지 않으면 생성 SP가 DB에 없는 객체를 참조한다는 뜻 — tracker notes 에 `⚠️ 미존재객체 참조: {object←SP}` 를 남기고 Step 5 전에 사용자에게 알린다(실행 시 Invalid object name). `substituted` 가 비어 있지 않으면 "원문 유지" 결정인데 TOBE SP에서 그 이름이 사라졌다는 뜻 — 다른 테이블로 치환됐을 수 있으므로 `⚠️ 미존재객체 치환의심: {names}` 를 남기고 사람 확인을 요청한다. `checked=false` 면 상태표에 ❓.
4-4. `equiv` (GC-053 — 등가 SP): `equiv.same` 이 비어 있지 않으면 같은 ASIS SP 를 이미 이관한 **같은 가족 SP** 가 있었다는 뜻이다. 게이트가 재사용으로 정정했는지(SPECGATE.md 의 축 E finding) 로그 `## 등가 SP (GC-053)` 절에 `기존 SP ↔ SPEC 계획 SP · 처리(재사용/다른 분기 사유)` 로 남긴다. `equiv.cross` 는 다른 프로그램의 등가물 개수 — 명명 규칙상 프로그램별 사본이 관례라 보고만 한다. `dbOk=false` 면 상태 보고에 "등가 SP 미검사(scan SP-DUP-EQUIV 가 사후 확인)".
4-5. `plSp` (GC-054 — 프로그램 목록 SP 정답지): `plSp.notInList` 가 비어 있지 않으면 SPEC 이 엑셀 정답지와 다른 SP명을 계획했던 것이다 — 게이트 축 F 가 Critical 로 정정했는지(SPECGATE.md) 확인하고 로그 `## 프로그램 목록 SP 정답지 (GC-054)` 절에 `SPEC 계획 → 정정 후 이름 · 처리(재사용/목록 외 추가 사유)` 를 남긴다. `plSp.unused` 는 목록에 있으나 이번 화면이 안 쓰는 SP — 누락 기능 의심으로 상태 보고에 표기한다. `given=false` 면 Step 0 2-1b 미수행 — 상태 보고에 "프로그램 목록 정답지 미조회(에이전트 자체 조회)".
4-6. `spSig` · `sigCmp` (GC-055 — 역전 생성): `spSig.ran=false` 면 상태 보고에 "SP 시그니처 미실측(SPEC 산문 생성, scan SIG-MISMATCH 사후 확인)". `spSig.missing` 이 비어 있지 않으면 2c 가 만들지 못한 SP 가 있다는 뜻 — Phase2c 상태를 `⚠️` 로, 로그 `## SP 실측 시그니처 (GC-055)` 절에 목록. `sigCmp.high > 0`(수정 1회 뒤 잔존)이면 tracker notes 에 `⚠️ 시그니처 불일치 High N` 을 남기고 Step 4.7 verifier 에 `{TOBE_ID}_SIGCMP.json` 경로를 인계한다. `spSig.uncertain` 은 컬럼 타입을 본문 폴백으로 읽은 SP — 로그에 "타입 불명" 으로 표기. 두 JSON 은 `{LOGS_ROOT}` 에 남는다.
5. **Step 3.4(scan.sh)로 진행** — 이후 Step 3.5 → 3.6(도달성 게이트) → 4 → 4.5 → 5 → 6 → 7은 산문 그대로.

> ⚠️ 정본 규칙: Phase 1~3 에이전트 프롬프트의 **정본은 `.claude/workflows/migrate-asis-core.js`** 다.
> 프롬프트 개선은 코어에 먼저 반영하고, `legacy-prose.md`(폴백 산문)로의 back-port는 선택이다.
> 코어와 legacy가 다르면 코어를 따른다.

---

## Phase 1 ~ Phase 3 — 산문 폴백 (EXEC_HARNESS = false 전용)

> `EXEC_HARNESS = true`면 위 "하네스 경로" 섹션이 Phase 1~3.4-bis를 전담한다 — 이 스텁은 건너뛴다.
> `false`인 경우에만 `Read: .claude/commands/migrate-asis/legacy-prose.md` 의
> `[LEGACY-A] Phase 1 실행 ~ Phase 3 실행` 섹션을 로드해 그 지시를 그대로 수행한다
> (Phase 1 실행 → Phase 1 완료 검증 → Phase 1.4 정답지 → Phase 1.5 게이트 → Phase 2 병렬 → Phase 3 갭스캔).
> ⚠️ 정본은 `.claude/workflows/migrate-asis-core.js` — legacy 산문과 코어 프롬프트가 다르면 코어를 따른다.

---

### 수정 루프 하네스 경로 (EXEC_VERIFY_FIX = true 인 경우 — Step 3.4 + 3.5 대체)

> `EXEC_VERIFY_FIX = false`(기본)면 이 블록을 건너뛰고 `legacy-prose.md`의 `[LEGACY-B]` 산문 Step 3.4 → 3.4-bis → 3.5 를 그대로 따른다 (아래 "Step 3.4 ~ 3.5 — 산문 폴백" 스텁 참조).
> `true`면 scan.sh 검출→수정→재검출(1회)·C# 컴파일 검사→수정→재검사(1회)를 Workflow 코어가 코드로 고정 실행한다.
> Step 3.5 C# 컴파일 검사(GC-031)는 `tools/cs-compile-check.sh`가 화면이 속한 업무 `.csproj` 하나만 `--no-dependencies`로 빌드한다(수~수십 초, 솔루션 빌드 아님). **`STEP5_BUILD_ENABLED=false`여도 이 검사는 항상 돈다** — 종전 LSP 진단은 `.cs`를 한 파일도 검사하지 못해 빌드를 끈 환경에서 C# 검증이 전무했다.
> 재시도 횟수가 코드 상수라 LLM이 "한 번 더 돌릴까"를 재해석하지 않는다. **Step 3.4-bis(레이아웃)는 코어(migrate-asis-core.js)가 이미 수행했으므로 여기서 다시 하지 않는다.** 빌드(Step 5)·Playwright(Step 7)는 부수효과가 커서 산문 유지.

**1) Workflow 코어 호출**

```
Workflow:
  scriptPath: "{WORKSPACE_ROOT}/.claude/workflows/verify-fix-core.js"
  args: {
    tobeId: "{TOBE_ID}", subpage: "{SUBPAGE}", submodule: "{SubModule 또는 ''}",
    commandsRoot: "{COMMANDS_ROOT}", tobeRoot: "{TOBE_ROOT}", logsRoot: "{LOGS_ROOT}",
    buildEnabled: {EXEC_STEP5}, dryRun: false
  }
```

background 실행 — 완료 notification 후 반환 객체를 읽는다.

> `buildEnabled`(=`EXEC_STEP5`)가 `true`이고 `SUBPAGE=MAIN`이면 Build 페이즈까지 코어가 수행한다(dotnet build→수정→재빌드 최대 2회). 이 경우 **산문 Step 5는 건너뛴다**(아래 3) 처리). `false`거나 서브페이지면 Build 페이즈는 스킵되고 산문 Step 5가 그대로 수행된다.

**2) 반환 분기**

| status / reason | 처리 |
|---|---|
| blocked / ARGS_INVALID | args 키 누락(missingArgs) — 철자 확인 후 재호출 |
| blocked / SCAN_AGENT_DEAD·SCAN_RESCAN_DEAD | scan 집계 에이전트 死 — 재실행 |
| ok | 3)으로 진행 |

**3) ok 후처리**

1. `scanResidual > 0` → Step 4.5 tracker 의 scan 컬럼에 `⚠️ FAIL {scanResidual}` 표기(중단 안 함). `scan.pass`/`scan.fail` 은 tracker 카운트로 사용.
2. `csCompile`(문자열) → 로그 `## C# 컴파일 검사 (Step 3.5)` 와 최종 상태표 `C# 컴파일 (Step 3.5)` 행에 **그대로** 기록한다. `lspResidual > 0` 이면 `⚠️ 잔여 오류 {lspResidual}건` + `lsp.note` 도 함께 적는다. 상세 로그: `csCompileLog`.
   - `⚠️ 백엔드 C# 파일 없음` 은 코어(migrate-asis-core) 반환 **`backendSkip=true` 일 때만** `⏭ 백엔드 없음` 으로 바꾼다. `backendSkip=false` 인데 이 값이면 **❌ 백엔드 파일 누락**으로 보고한다(경로·이름 오류 은폐 방지).
   - `❌ 컴파일 제외 파일`(orphan-file) / `❌ 비표준 파일명`(nonstandard-names) 은 파일 위치·이름 결함이다 — 로그의 `ORPHAN_FILE`/`NONSTANDARD` 라인을 최종 보고에 그대로 적는다.
   - `⚠️ 미검사`·`⚠️ 판정불가`·`⚠️ 수정 후 재검사 실패` 는 **검증 공백**이다 — `EXEC_STEP5=false`면 최종 보고에서 "C# 컴파일 미확인"을 명시한다(✅로 뭉개지 말 것).
3. `buildResult`(`'✅'`/`'⚠️'`/`null`) 처리:
   - `null` → Build 페이즈 미수행. **산문 Step 5를 그대로 실행**한다.
   - `'✅'`/`'⚠️'` → Build 페이즈 수행됨. **산문 Step 5는 건너뛴다.** Step 5.5 동치로 `UPDATE tracker SET build='{buildResult}'` 실행하고, 로그 `## 빌드 검증 결과`에 `build.summary`·잔여오류 기록. 빌드 완료 일시는 Step 4의 시각 기록 절차로 채운다.
4. **Step 3.6(도달성 게이트)으로 진행** — 이후 4 → 4.5 →(5: buildResult=null일 때만)→ 6 → 7 은 산문 그대로.

> ⚠️ 정본 규칙: scan/C#컴파일/build 루프의 **정본은 `.claude/workflows/verify-fix-core.js`** 다. 개선은 코어에 먼저 반영하고, `legacy-prose.md`(폴백 산문)로의 back-port는 선택이다. 코어와 legacy가 다르면 코어를 따른다.

---

### Step 3.4 ~ 3.5 — 산문 폴백 (EXEC_VERIFY_FIX = false 전용)

> `EXEC_VERIFY_FIX = true`면 위 "수정 루프 하네스 경로"가 Step 3.4(scan)·3.5(C# 컴파일)를 전담한다(3.4-bis는 migrate-asis-core가 수행) — 이 스텁은 건너뛴다.
> `false`인 경우에만 `Read: .claude/commands/migrate-asis/legacy-prose.md` 의
> `[LEGACY-B] Step 3.4 ~ Step 3.5` 섹션을 로드해 그대로 수행한다 (Step 3.4 scan.sh → 3.4-bis 레이아웃 → 3.5 C# 컴파일).
> ⚠️ 정본은 `.claude/workflows/verify-fix-core.js` — 다르면 코어를 따른다.

---

## Step 3.6 — 서브페이지 도달성(연결) 게이트 (오케스트레이터 직접 실행, **탐지 전용·자동수정 금지**)

> **목적**: 서브페이지(SIB019_02 등)는 6개 파일이 만들어지고 lazyMap(`import.meta.glob`)으로 **로드 자체는 가능**하지만,
> **아무도 그 tabPath를 호출하지 않으면 화면에서 도달 불가능한 "고아(orphan)"** 가 된다.
> 연결 고리는 둘 중 하나다 — ① **taa005m 메뉴/프로그램 행**(메뉴 트리에서 진입), 또는 ② **탭 호스트 페이지**가 그 tabPath를 로드(부모가 TabArea로 렌더).
> 이 게이트는 둘 다 없는지를 **결정론적으로 탐지만** 하고 **고친다(자동 연결)는 하지 않는다.**
> 실제 연결(탭 호스트 개조·메뉴 등록)은 공유 부모 파일을 건드리는 파괴적·비멱등 작업이라, 모든 서브페이지가 존재한 뒤 **별도 1회 작업**으로 수행한다.
> **누락 사례**: SIB019_01~04 — 파일·SP 모두 완성됐으나 부모 SIB019.tsx가 탭 호스트가 아니고 taa005m 행도 없어 진입 경로 부재(2026-06-15 확인).

**실행 조건**: 항상 실행한다. 단 `SUBPAGE = MAIN`이고 Step 6(프로그램 등록)이 실행되어 taa005m 행이 생긴 경우는 자동으로 ✅ 처리된다(메뉴행 존재).

**1) 메뉴 등록 확인 (mcp__mssql__execute_sql)**

```sql
SELECT COUNT(*) AS cnt FROM appdb1.taa005m WHERE program_id = '{TOBE_ID}'
```
→ 결과 `cnt`를 `MENU_CNT`로 기억한다. (term_gb 분기는 같은 program_id의 parameter 행으로 들어가므로, **해당 program_id 행이 1건이라도 있으면 메뉴 연결됨**으로 본다.)

**2) 탭 호스트/참조 확인 (Bash grep — 자기 파일 제외)**

```bash
APPS="{TOBE_ROOT}/80.Client/acme.app.client/apps"
# 자기 자신({TOBE_ID}.tsx/.ts) 외의 .tsx가 {TOBE_ID} 또는 tabPath('{TOBE_PATH}/{TOBE_ID}')를 참조하는가
HOST_REFS=$(grep -rlE "{TOBE_ID}|{TOBE_PATH}/{TOBE_ID}" "$APPS" --include=*.tsx 2>/dev/null \
  | grep -vE "/{TOBE_ID}\.(tsx|ts)$" || true)
echo "HOST_REFS=${HOST_REFS:-<none>}"
```
→ `HOST_REFS`가 비어 있지 않으면 **탭 호스트 연결됨**으로 본다.

**3) 판정**

| 조건 | 처리 |
|---|---|
| `MENU_CNT ≥ 1` **또는** `HOST_REFS` 존재 | **✅ 연결됨** — 로그 `## 도달성 게이트 (Step 3.6)` 에 `✅ 연결 (메뉴 {MENU_CNT}건 / 호스트참조 {유무})` 기록 후 Step 4 진행 |
| `MENU_CNT = 0` **그리고** `HOST_REFS` 없음 | **⚠️ 미연결(orphan)** — 아래 4) 수행 후 Step 4 진행 (중단하지 않음, 자동수정 금지) |

**4) 미연결 시 — TODO 기록 (Write, 자동 연결 금지)**

`{FIX_LOGS_ROOT}/{TOBE_ID}_ORPHAN.md` 를 아래 내용으로 작성한다 (BASE = `{TOBE_ID}`에서 `_NN` 제거):

```markdown
# {TOBE_ID} 미연결(orphan) — 연결 작업 필요

- 상태: 파일 6종 생성 완료 + lazyMap(glob) 자동 포함 → 로드 가능하나 **진입 경로 없음**
- 메뉴(taa005m) 행: 없음 / 탭 호스트 참조: 없음
- tabPath: `{TOBE_PATH}/{TOBE_ID}`

## 필요한 연결 (둘 중 채택 — 별도 1회 작업)
1. **탭 호스트 연결**: 부모 `{BASE}.tsx`(또는 별도 컨테이너)가 TabArea/탭으로 tabPath `{TOBE_PATH}/{TOBE_ID}` 를 로드하도록 구현.
   - 부모 `{BASE}.tsx`가 현재 단일 콘텐츠 페이지이면 탭 호스트로 개조 필요(파괴적 변경 — 회귀 주의).
2. **메뉴 등록**: taa005m에 `{TOBE_ID}` 행 등록(또는 부모 메뉴 하위 탭/parameter 행).

## 기준
- ASIS 부모 `{BASE_ASIS}.aspx` 의 탭 구조(어떤 탭이 어떤 서브페이지를 호출하는지)를 분석해 동일 UX로 연결.
- 권장: 모든 서브페이지(`{BASE}_01`~)가 존재한 뒤 한 번에 연결하는 별도 작업으로 처리.
```

→ 로그 `## 도달성 게이트 (Step 3.6)` 에 `⚠️ 미연결 — 상세 fix-logs/{TOBE_ID}_ORPHAN.md` 기록.
→ 최종 상태 표의 `도달성(연결)` 행을 `⚠️ 미연결`로 표기.

> ⚠️ 이 게이트는 **탐지만** 한다. 부모 파일·메뉴를 자동으로 고치지 않는다(공유 파일 동시수정·파괴적 재구성 위험). 연결은 사람이 검토하는 별도 단계에서 수행한다.

---

## Step 4 — 생성 완료 기록 (오케스트레이터 직접 실행)

Phase 3 에이전트가 완료되면 **에이전트 없이** 아래 순서로 직접 실행한다.

**1) 생성 완료 시각 캡처 (Bash)**
```bash
date "+%Y-%m-%d %H:%M"
```
→ 출력값을 `PHASE3_END_TIME`으로 기억한다.

**2) 로그 파일 직접 수정 (Edit tool) — 생성 완료 일시**
`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`에서 아래 줄을 찾아 실제 값으로 교체한다:
```
- 생성 완료 일시: (Step 4에서 기록)  →  - 생성 완료 일시: {PHASE3_END_TIME}
```

**2.5) Step 6 미실행 시 주의**
Step 6(프로그램 등록)는 MAIN에만 실행된다. 최종 완료 일시와 소요 시간은 항상 **Step 7에서 기록**한다.

**3.5) 토큰 사용량 추정 및 기록 (Bash + Edit)**

아래 bash 명령으로 생성 파일 크기를 합산해 토큰을 추정한다:

```bash
# 생성된 파일 크기 합산 (TOBE_ROOT 내 TOBE_ID 관련 파일)
OUTPUT_BYTES=0
for f in $(find "{TOBE_ROOT}" -name "{TOBE_ID}*" -type f 2>/dev/null); do
  S=$(wc -c < "$f" 2>/dev/null || echo 0)
  OUTPUT_BYTES=$((OUTPUT_BYTES + S))
done
SPEC_BYTES=$(wc -c < "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" 2>/dev/null | tr -d ' ' || echo 0)
OUTPUT_TOKENS=$((OUTPUT_BYTES / 4))
INPUT_TOKENS=$((SPEC_BYTES / 4))
echo "output_bytes=${OUTPUT_BYTES} spec_bytes=${SPEC_BYTES} output_tokens=${OUTPUT_TOKENS} input_tokens=${INPUT_TOKENS}"
```

→ 결과값을 읽어 Edit tool로 로그 파일의 아래 네 줄을 실제 값으로 교체한다:
```
- 생성 파일 크기: (Step 4에서 기록)  →  - 생성 파일 크기: {OUTPUT_BYTES} bytes
- SPEC 파일 크기: (Step 4에서 기록)  →  - SPEC 파일 크기: {SPEC_BYTES} bytes
- 출력 토큰 추정: (Step 4에서 기록)  →  - 출력 토큰 추정: ~{OUTPUT_TOKENS} tokens
- 입력 토큰 추정: (Step 4에서 기록)  →  - 입력 토큰 추정: ~{INPUT_TOKENS} tokens
```

그리고 갭 스캔 결과 섹션에 검증 완료 일시를 추가한다:
```
## 갭 스캔 결과
- 대상 서브페이지: {SUBPAGE}
- 갭 항목 수: 0
- 검증 완료 일시: {PHASE3_END_TIME}     ← 이 줄을 Edit tool로 추가
```

---

## Step 4.5 — tracker 행 추가 (오케스트레이터 직접 실행)

> **실행 조건**: MAIN·서브페이지(`_NN`) **모두** 실행한다.  
> Step 5~7 실행 여부와 관계없이 항상 실행해 tracker 누락을 방지한다.
>
> **저장 방식**: SQLite `state/migration.db` 의 `tracker` 테이블에 직접 INSERT/UPSERT.
> Markdown은 자동 생성 view (Step 7 종료 시 `tools/db-render-views.sh` 가 갱신).

**1) 메뉴명(화면명) 추출 (Bash)**

MAIN 페이지(`SUBPAGE_SUFFIX`가 빈 문자열)일 때만 SPEC 파일에서 화면명을 읽는다:

```bash
MENU_NAME=$(grep -m1 "화면명" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" | sed 's/.*\*\*화면명\*\*: //' | tr -d '\r')
```

- MAIN이면: 위 명령 결과를 `{MENU_NAME}`으로 사용 (추출 실패 시 빈 문자열)
- 서브페이지(`_NN`)이면: `{MENU_NAME}` = 빈 문자열

**2) tracker 테이블에 행 INSERT/UPSERT (Bash + sqlite3)**

```bash
# Scan 컬럼 값은 Step 3.4 에서 산출한 SCAN_PASS / SCAN_FAIL / SCAN_TOTAL.
# scan.sh 미실행 시 셋 모두 NULL 로.
# backendSkip(출력전용 — 코어 반환값 backendSkip=true 또는 SPEC "## 백엔드 생성 여부: 생략")이면
# Phase 2a·2c는 디스패치되지 않았으므로 '⏭'로 기록한다:
#   일반 페이지:      P2A='✅'; P2C='✅'
#   backendSkip=true: P2A='⏭'; P2C='⏭'
sqlite3 "{WORKSPACE_ROOT}/state/migration.db" <<SQL
INSERT INTO tracker
    (tobe_id, asis_id, menu_name, completed_at,
     phase1, phase2a, phase2b, phase2c, phase3,
     scan_pass, scan_fail, scan_total,
     build, playwright, register)
VALUES
    ('{TOBE_ID}{SUBPAGE_SUFFIX}',
     '{ASIS_ID}{SUBPAGE_SUFFIX}',
     NULLIF('{MENU_NAME}', ''),
     '{PHASE3_END_TIME}',
     '✅', '${P2A}', '✅', '${P2C}', '✅',
     ${SCAN_PASS:-NULL}, ${SCAN_FAIL:-NULL}, ${SCAN_TOTAL:-NULL},
     '⏭', '⏭', '⏭')
ON CONFLICT(tobe_id) DO UPDATE SET
    asis_id       = excluded.asis_id,
    menu_name     = COALESCE(excluded.menu_name, menu_name),
    completed_at  = excluded.completed_at,
    phase1=excluded.phase1, phase2a=excluded.phase2a, phase2b=excluded.phase2b,
    phase2c=excluded.phase2c, phase3=excluded.phase3,
    scan_pass=excluded.scan_pass, scan_fail=excluded.scan_fail, scan_total=excluded.scan_total;
SQL
```

> SUBPAGE_SUFFIX: MAIN이면 빈 문자열, `_01`이면 `_01` (예: `SLD004_01`)
> ON CONFLICT 절로 같은 tobe_id 재실행 시 자동 UPSERT (이전 행 존재 검사 불필요).

**3) DB 미초기화 시 폴백**

`{WORKSPACE_ROOT}/state/migration.db` 가 없으면 (예: 신규 clone, 환경 미설정):

```bash
if [ ! -f "{WORKSPACE_ROOT}/state/migration.db" ]; then
    bash "{WORKSPACE_ROOT}/tools/db-init.sh" --from-dump || bash "{WORKSPACE_ROOT}/tools/db-init.sh"
fi
```

→ `state/migration.dump.sql` 에서 복원, 없으면 빈 DB 생성. 그 다음 위 INSERT 재실행.

> ⚠️ **레거시 Markdown 폴백 (DB CLI 부재 시)**:
> sqlite3 CLI가 없으면 `{SPECS_ROOT}/progress-tracker.md` 에 직접 Edit tool 로 행 추가:
>
> ```
> | {TOBE_ID}{SUBPAGE_SUFFIX} | {ASIS_ID}{SUBPAGE_SUFFIX} | {MENU_NAME} | {PHASE3_END_TIME} | ✅ | {P2A} | ✅ | {P2C} | ✅ | {SCAN_STATUS} | ⏭ | ⏭ | ⏭ |
> ```
> 다음 실행에서 view 자동 생성 시 충돌 가능 — 가능하면 SQL 경로 사용.

---

## Step 4.7 — 본류 적대적 검증 + 자동수정 (verifier-core)

> **목적**: Phase 3 갭스캔은 **SPEC 상대 채점**이라, SPEC이 ASIS를 오독하거나 정적 SP검증(sp-checker.py)이 pymssql 미설치로 SKIP되면 **ASIS 누락·오변환·SP규칙 위반이 ✅로 통과**한다(실증: SIC009 right join §7-4 위반·컨트롤 오변환, SIB008 user.sosogCd 대신 sosog2 — KI-040 — 둘 다 ✅ 완료 상태에서 confirmed High 잔존). 이 게이트는 산출물↔ASIS 코드 동치를 **본 실행 경로에서** 적대적으로 재검증하고, **확정된 결함을 같은 실행에서 수정까지 마친다.**
>
> **왜 자동수정을 허용하는가 (2026-08-04 정책 변경)**: 종전에는 "검증은 결함 후보 생성기 → 자동 수정 금지"였으나, 결과적으로 매 페이지마다 사람이 "수정해줘"를 반복 요청해야 했고 그 요청이 없으면 결함이 그대로 남았다. 함정의 본질은 "자동 수정" 자체가 아니라 **생성자가 자기 산출물을 자기 맥락에서 채점·수정하는 것**이다. 코어는 이를 세 겹으로 차단한다:
> 1. **Triage(fresh)** — 무엇을 고쳐도 안전한지 별도 에이전트가 분류. 업무판단·기배포 SP 본문·공유 부모 파일·후속 Step 입력·"결함 아님"은 자동 제외.
> 2. **Fix(fresh)** — 허용된 건만, 명시된 금지 목록 아래 수정.
> 3. **Recheck(fresh, 독립)** — 수정자의 자기보고를 믿지 않는다. **재검증자가 코드를 직접 열어 해소를 확인한 것만** `fixed`로 인정하고, 회귀도 함께 점검한다.
>
> 여전히 **손대지 않는 것**: 기배포 운영 SP 본문 로직, 공유 부모/탭 호스트, 공통 컴포넌트(`packages/ui`), 다른 화면 파일, 업무 판단이 필요한 값. 이들은 `residualFindings`로 보고만 한다.

**실행 조건**: `EXEC_VERIFY_AFTER = true` 인 경우 실행한다. `false` 면 로그/상태표에 `⏭ 건너뜀`으로 기록하고 Step 5로 진행한다. SUBPAGE 무관(서브페이지도 검증 대상).

**1) Workflow 코어 호출 (background)**

Step 0에서 읽은 값으로 호출한다 (args 키 이름·철자 엄수). `adversarialVerify` 는 `EXEC_VERIFIER_ADVERSARIAL` 값을 그대로 전달한다:

```
Workflow:
  scriptPath: "{WORKSPACE_ROOT}/.claude/workflows/verifier-core.js"
  args: {
    tobeId: "{TOBE_ID}", asisId: "{ASIS_ID}", subpage: "{SUBPAGE}",
    adversarialVerify: {EXEC_VERIFIER_ADVERSARIAL}, dryRun: false,
    autoFix: {EXEC_VERIFY_AUTOFIX}, autoFixLow: {EXEC_VERIFY_AUTOFIX_LOW},
    skipLayout: true,
    verifyTime: "{Bash: date \"+%Y-%m-%d %H:%M\"}",
    commandsRoot: "{COMMANDS_ROOT}", tobeRoot: "{TOBE_ROOT}",
    asis2024Root: "{ASIS_2024_ROOT}", asis2015Root: "{ASIS_2015_ROOT}",
    specsRoot: "{SPECS_ROOT}", logsRoot: "{LOGS_ROOT}", fixLogsRoot: "{FIX_LOGS_ROOT}",
    dbPath: "{DB_PATH}"
  }
```

background 실행 — 완료 notification 후 반환 객체를 읽는다.

**2) 반환 status 분기**

| status / reason | 처리 |
|---|---|
| blocked / ARGS_INVALID | args 키 누락(missingArgs) — 철자 확인 후 재호출 |
| blocked / RESOLVE_FAILED | 경로해석 에이전트 死 — 1회 재실행, 또 死면 상태표에 `⚠️ 검증 死` 기록 후 Step 5 진행 |
| blocked / TOBE_MISSING | 이 PC에 TOBE 산출물 부족(다른 담당자 작업분) — 상태표에 `⏭ 미보유`로 기록 후 Step 5 진행 (중단하지 않음) |
| ok | 3)으로 진행 |

**3) ok 후처리 — VERIFY.md 작성 + 상태 반영**

> 반환값의 `counts` 는 **자동수정 후 잔존 기준**이다(해소분 제외). 상태표·tracker 에 그대로 쓴다.

1. `{FIX_LOGS_ROOT}/{TOBE_ID}_VERIFY.md` 를 Write 한다. 형식은 `migrate-asis-verifier.md` 의 "하네스 경로 → ok 후처리 (3) — VERIFY.md 작성"과 동일(`verdict`·`counts`·`dimensions[]`·`confirmedFindings[]`·`skippedDimensions`·`deadDimensions` 사용). 머리말에 `— 본류 자동검증(Step 4.7)` 표시.
   `autoFixUsed = true` 면 아래 두 절을 **반드시** 포함한다:
   - `## 자동수정 완료 ({autoFixCounts.fixed}건)` — `fixedFindings[]` 를 `[severity] title — fixHint` 로 나열. 변경 파일은 `filesChanged`.
   - `## 미수정 잔존 ({autoFixCounts.residual}건)` — `residualFindings[]` 를 `[severity] title — ({reasonCode}) {reason}` 로 나열. 이게 **사람이 판단할 목록**이다.
   - `regressions` 가 비어 있지 않으면 최상단에 `> ⚠️ 자동수정 회귀 의심 N건 — 반드시 확인` 으로 강조한다.
   - `spProtect.altered` 가 비어 있지 않으면 `> ⛔ 재사용 SP 보호 위반(GC-026) — {name}: modify_date {before}→{after}, 원복 필요` 를 최상단에 추가한다 (`regressions` 에도 포함되어 있음).
2. 로그 `{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md` 에 추가:
   ```markdown
   ## 본류 적대적 검증 결과 (Step 4.7)
   - 판정: {verdict}  (자동수정 후 기준)
   - 자동수정: {autoFixUsed 면 "✅ {autoFixCounts.fixed}건 해소 / {autoFixCounts.residual}건 잔존" / 아니면 "⏭ 비활성"}
   - 잔존 결함: Critical {critical} / High {high} / Low {low}{adversarialUsed 면 ", 허위양성 {droppedFalsePositives}건 제거"}
   - 변경 파일: {filesChanged 또는 "없음"}
   - 건너뛴 차원: {skippedDimensions 또는 "없음"}{deadDimensions 비면 "" / 있으면 " · ⚠️ 死차원 "+deadDimensions}
   - 상세: fix-logs/{TOBE_ID}_VERIFY.md
   ```
3. **`pipelineInputs` 처리 (필수 — 건너뛰지 말 것)**: 비어 있지 않으면 각 항목을 읽고 **Step 5·6·7 수행 시 그대로 반영**한다.
   특히 Step 6 등록 직전에 `pipelineInputs` 의 코드체계·url 권고값이 있으면 **SPEC 값보다 우선**해 적용하고, 그 근거를 등록 로그에 남긴다.
   (실증: SOA004 — SPEC이 유보한 `B/I/A` 대신 형제 실등록값 `S/O/A` 를 써야 메뉴 트리가 맞았다.)
4. `verdict = FAIL`(잔존 Critical/High ≥ 1)이면 최종 보고에서 **residualFindings 의 Critical/High 를 사유(`reasonCode`)와 함께 요약 출력**하고, 왜 자동수정 대상이 아니었는지 밝힌다. **중단하지 않고** Step 5로 진행한다(빌드·등록·Playwright는 별개 게이트).
5. 상태표 `본류 적대적 검증` 행을 채운다: `✅ PASS` / `✅ PASS (자동수정 N건)` / `❌ FAIL C{critical}·H{high} (자동수정 N건)` / `⏭ 건너뜀` / `⏭ 미보유` / `⚠️ 검증 死`.

> ⚠️ 자동수정이 코드를 바꿨으므로 **Step 5 빌드가 켜져 있으면 반드시 그 뒤에 돈다**(현 순서 유지). 빌드가 꺼져 있으면 잔존 회귀를 잡을 그물이 없으니, `regressions` 가 보고된 경우 사용자에게 명시적으로 알린다.
>
> 🔁 **C# 재컴파일 (GC-031, 필수)**: `filesChanged` 에 `.cs` 가 하나라도 있으면 Step 3.5 결과(`csCompile`)는 **무효**다. 오케스트레이터가 직접 1회 실행한다:
> ```bash
> bash "{WORKSPACE_ROOT}/tools/cs-compile-check.sh" "{TOBE_ROOT}" {TOBE_ID} 300 2>&1 | tee "{LOGS_ROOT}/{TOBE_ID}_CSCOMPILE_after47.log" | tail -1
> ```
> 요약줄로 상태표 `C# 컴파일 (Step 3.5)` 행을 갱신하고 `(4.7 수정 후 재검사)` 를 덧붙인다. `own_errors>0` 이면 자동수정이 만든 회귀 → 상태표 `❌ 오류 N (4.7 회귀)` + 최종 보고 최상단 명시. (수정 루프는 돌리지 않는다 — 보고만)

> ⚠️ **유령 SP 통과 주의**: verifier-core 의 sprules·spequiv 차원은 Repository 가 **실제 호출하는** SP명을 MCP(mssql)로 DB 조회해 검증한다. `scan.sh`(sp-checker.py)가 pymssql 미설치로 SP 원문 검증을 SKIP했더라도 이 단계가 실 SP의 right join·키워드·명명 위반을 잡는다. 둘은 상호보완 — scan SKIP 을 본류 게이트가 메운다.

---

## Step 5 — 빌드 검증

> **실행 조건**: `EXEC_STEP5 = true`인 경우 실행한다. SUBPAGE 무관.

상세 절차 로드:
```
Read: .claude/commands/migrate-asis/step5-build.md
```

---

## Step 6 — 프로그램 등록 + EE001U 권한 등록

> **실행 조건**: 형식 A + **`SUBPAGE = MAIN`인 경우만** 실행한다. 형식 B이면 건너뜀.

상세 절차 로드:
```
Read: .claude/commands/migrate-asis/step6-register.md
```

---

## Step 7 — Playwright 기능 검증

> **실행 조건**: `EXEC_PLAYWRIGHT = true`인 경우 실행한다. SUBPAGE 무관.  
> **서버 재시작**: `EXEC_SERVER_RESTART = false`이면 서버 재시작 전체 건너뜀 — step7-playwright.md의 `0-0-A)` 가드가 결정한다.  
> **❌ 건너뜀 금지**: `curl` 첫 실패 즉시 건너뜀 금지 — 서버 재시작(`EXEC_SERVER_RESTART=true`) 후 90초 타임아웃 시에만 건너뜀.

상세 절차 로드:
```
Read: .claude/commands/migrate-asis/step7-playwright.md
```

---

## Step 8 — 마감: 생성 원본 스냅샷 + 익스포트 (요청한 건이 **모두** 끝난 뒤 1회) — GC-048

> 여러 건을 한 번에 요청받았으면 마지막 건까지 끝난 뒤 한 번만 실행한다 (건별 중간 실행 금지). 최종 상태 표 출력 직전, VPN lease 해제 전.
> **목적**: 작업자는 익스포트 ZIP 을 받아 손으로 고친 뒤 TOBE 에 push 한다. 생성 원본을 남겨 두어야
> `tools/worker-diff.py` 가 "작업자가 무엇을 고쳤는지"(코드·SP·테이블)를 대조해 지침 개선 근거로 쓸 수 있다.
> 원본은 익스포트 ZIP 이 아니라 **TOBE 작업 트리의 원문 + DB 의 SP 본문 + 참조 테이블 구조**다 (ZIP 은 TS 헤더 상세부가 지워진 사본).

1. 원본 스냅샷 (반드시 익스포트보다 먼저 — 이미 있는 페이지는 덮어쓰지 않는다):
   ```bash
   python "{WORKSPACE_ROOT}/tools/baseline-capture.py" {요청 TOBE_ID 들(부모 ID)} --with-subpages
   ```
   → `✅ {ID}: generated — 파일 N, SP n·테이블 m` 줄을 확인한다. `DB db-unreachable` 이면 VPN 확인 후 `--force` 로 재실행.
2. 익스포트 (부모 ID 별 1회 — 서브페이지는 함께 담긴다) 후 폴더 열기:
   ```bash
   powershell -ExecutionPolicy Bypass -File "tools\export-migration.ps1" -ProgramId {ID} -OutputDir "exports"
   ```
   ```powershell
   Invoke-Item "exports"
   ```
3. 보호 SP 수정본 메모 (GC-063): `python tools/sp_revision_note.py pending {ID} {ID}_01 …` — 미보고 건이 있으면 출력 문안을 최종 보고에 그대로 싣고 "수령팀 메시지에 포함" 을 알린다. Teams 전송은 `tools/teams/send-file.py --notes-for {ID}` 가 자동 첨부·보고 완료 표시. 전송은 **항상 요청 메시지에 답장**(자동 탐색, 못 찾으면 중단 — `export.md` 6단계).
4. 최종 보고에 ZIP 경로와 스냅샷 결과를 적는다. TOBE 저장소의 커밋·push 는 하지 않는다 (작업자 몫).

> 작업자 push 후 최신 받기는 `python tools/tobe-sync.py` (받기 전용 — 미추적 생성 파일 중 원격에 들어온 것만 지우고 ff 병합 → 대조 자동 실행).

---

## 핵심 불변 규칙 (Phase 1 에이전트에 전달)

### 규칙 1 — 서브페이지 목록은 참조용만
ASIS 디렉터리에서 `{ASIS_BASE_ID}_*.aspx` Glob을 실행해 전체 서브페이지 목록을 파악한다.
단, SPEC에는 이름 목록만 기재하고, **상세 분석은 요청된 SUBPAGE만 작성한다.**
다른 서브페이지의 DTO 설계, SP 목록, 그리드 컬럼 등은 작성하지 않는다.

### 규칙 2 — ASIS 서브페이지 → TOBE 파일 분리
각 ASIS `_NN.aspx`는 별도의 TOBE 파일 세트로 분리한다.
재사용 가능한 기존 TOBE 파일이 있으면 Glob으로 실제 경로를 확인 후 SPEC에 기재한다.
"비슷할 것 같다"는 추정으로 재사용 결정 금지.

### 규칙 3 — 한글 컬럼명 영문 변환
DTO 속성명, TS 필드명, GridCtrl dataField에 한글 사용 금지.
SPEC에 영문 변환 표를 기재하면 generate 에이전트가 이를 따른다.

### 규칙 4 — 입력폼 레이아웃 (rowspan 유무에 따라 결정)

ASIS `.aspx`의 폼 레이아웃은 **rowspan 존재 여부**가 유일한 판단 기준이다. 폼 용도(입력/상세/조회 등)는 기준이 아니다.

| 조건 | TOBE 변환 방식 |
|---|---|
| **조회 조건 영역** (search-box 내부) — rowspan 무관 | `<div className="form-table">` + `item-tit` / `item-cont` |
| **입력폼 — rowspan 없음** | `<div className="form-table">` + `item-tit` / `item-cont` |
| **입력폼 — rowspan 있음** | `<table className="table table-bordered">` + `<colgroup>` + `<th scope="row">` |

- **조회 조건 영역**은 rowspan 유무와 관계없이 항상 `div.form-table` 사용
- **입력폼**은 rowspan이 있을 때만 `<table>` 패턴 사용, 없으면 `div.form-table` 사용

각 단계별 역할:
- **Phase 1 (분석)**: `phase1/analyze.md` 2단계 — rowspan 존재 여부 확인 → SPEC에 `ROWSPAN 사용: YES/NO` 명시
- **Phase 2 (생성)**: `phase2b/rules/core.md` + `phase2b/rules/forms.md` — SPEC `ROWSPAN 사용` 값 기준으로 `<table>` 또는 `div.form-table` 선택
- **Phase 3 (갭 스캔)**: `phase3/checklist.md` — ROWSPAN YES이면 `<table>`, NO이면 `div.form-table` 확인

### 규칙 5 — 한 번 실행 = 한 세트 (6개 파일)

**Phase 2a·2b 생성 에이전트는 각자의 담당 파일 + 요청된 SUBPAGE에 해당하는 파일만 생성한다.**

| 파일 | 경로 패턴 |
|---|---|
| Controller | `{BACKEND_ROOT}/Controllers/{SubModule}/{TOBE_ID}Controller.cs` |
| Service | `{BACKEND_ROOT}/Services/{SubModule}/{TOBE_ID}Service.cs` |
| Repository | `{BACKEND_ROOT}/Repositories/{SubModule}/{TOBE_ID}Repository.cs` |
| DTO | `{BACKEND_ROOT}/Dtos/{SubModule}/{TOBE_ID}Dto.cs` |
| TS interface | `{FRONTEND_ROOT}/interfaces/{SubModule}/{TOBE_ID}.ts` |
| TSX page | `{FRONTEND_ROOT}/pages/{SubModule}/{TOBE_ID}.tsx` |

다른 서브페이지(_01, _02 등)의 파일은 이번 실행에서 생성 금지.
SPEC에 다른 서브페이지가 나열되어 있어도 생성하지 않는다.

---

## 빠른 참조 (단계별 지시 파일)

| 에이전트 | 먼저 읽기 (Quick-Ref) | 상세 규칙 (참조용) |
|---|---|---|
| Phase 1 (분석) | `migrate-asis/phase1/quick-ref.md` | `migrate-asis/phase1/analyze.md` |
| Phase 2a (백엔드 생성) | `migrate-asis/phase2a/quick-ref.md` | `migrate-asis/phase2a/instructions.md` |
| Phase 2b (프론트엔드 생성) | `migrate-asis/phase2b/quick-ref.md` | `migrate-asis/phase2b/instructions.md` |
| Phase 3 (갭 스캔) | `migrate-asis/phase3/quick-ref.md` | `migrate-asis/phase3/checklist.md` |
| 한글→영문 컬럼명 | `migrate-asis/refs/column-naming-map.md` | (Phase 1 분석 시 참조) |

**Quick-Ref를 나눠 두는 이유**: Phase 1·2a·2b·3 에이전트가 **자기 단계만** 빠르게 훑도록 **역할별 요약**을 둔 것이다. 한 파일로 합치면 컨텍스트가 커지고 병렬 에이전트가 불필요한 구간을 읽게 된다.

**정본(충돌 시 우선)**: SP 명명·분리·`@rowstate`·본문 패턴은 **`migrate-asis/refs/sp-creation-rules.md`**, **`migrate-asis/refs/sp-content-rules.md`** 가 규범이다. Quick-Ref·`analyze.md` 요약과 다르면 **refs**를 따른다.

| 구분 | 경로 |
|---|---|
| 생성 중 패턴 참조 | `migrate-asis/refs/patterns.md` — SPEC에 ASIS **테이블 행·열·`rowspan`/`colspan`** 을 정확히 남기려면 **`## SPEC 기록 — ASIS UI 테이블 행·열·셀 병합 (Phase 1 필수)`** 절을 따른다 |
| 생성 중 백엔드 규칙 | `migrate-asis/phase2a/rules.md` (인덱스) → `rules/core.md` 항상 + `rules/sp-naming.md` Repository 시 + `rules/popup.md` 팝업 시 조건부 |
| 생성 중 프론트 규칙 | `migrate-asis/phase2b/rules.md` (인덱스) → `rules/core.md` 항상 + `rules/{forms,controls,validation,actions}.md` 조건부 |
| **팝업 컴포넌트 매핑** | `migrate-asis/refs/popup-registry.md` |
| **파일 업로드 표준** | `migrate-asis/refs/file-upload-pattern.md` — ASIS 물리파일(file_nm/file_path) → TOBE 파일서비스(GUID) 변환 (KI-072). 봉합 실패 시 업로드·다운로드·삭제 전부 미동작 |
