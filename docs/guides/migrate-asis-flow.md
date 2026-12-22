# `/migrate-asis` 스킬 동작 흐름 상세 정리

> 본 문서는 `.claude/commands/migrate-asis.md` 와 그 하위 phase/step 파일을 근거로
> `/migrate-asis` 슬래시 커맨드 1회 실행이 내부적으로 어떤 단계를 거치는지 정리한다.
>
> 한 번 실행 = **요청된 페이지 6개 파일 + 모든 SP** 생성 + 추적/등록/검증 까지 자동 연속 실행.

---

## 1. 전체 파이프라인 한눈에 보기 (Mermaid)

```mermaid
flowchart TD
    U([사용자: /migrate-asis -AS-IS:... -TO-BE:...]) --> S0

    subgraph S0_block["Step 0 — 오케스트레이터 직접"]
        S0[ToolSearch: mssql/lsp 도구 로드<br/>config.md 읽기<br/>EXEC_STEP5/SERVER_RESTART/PLAYWRIGHT 결정<br/>START_TIME 캡처<br/>DB 연결 확인 SELECT 1]
    end

    S0 --> P1
    subgraph P1_block["Phase 1 — 분석 에이전트 (foreground)"]
        P1[ASIS .aspx/.aspx.cs 분석<br/>SPEC.md 생성<br/>DB 메타 SP명 고정<br/>난이도 채점<br/>MIGRATE_LOG.md 초기 생성]
    end

    P1 --> V1{SPEC 파일<br/>존재?}
    V1 -- 없음 --> STOP1([❌ Phase 2 중단])
    V1 -- 있음 --> P2

    subgraph P2_block["Phase 2 — 병렬 background 3개 동시 실행"]
        direction LR
        P2A[Phase 2a<br/>백엔드 4파일<br/>Controller/Service<br/>Repository/DTO]
        P2B[Phase 2b<br/>프론트엔드 2파일<br/>TS interface/TSX]
        P2C[Phase 2c<br/>SP DB 직접 생성<br/>mcp__mssql__execute_sql]
    end
    P2 --> P2A & P2B & P2C
    P2A & P2B & P2C --> J((TaskOutput<br/>block=true 대기))

    J --> P3
    subgraph P3_block["Phase 3 — 갭 스캔 (foreground)"]
        P3[6파일 ↔ SPEC 대조<br/>Critical→High→Low 순<br/>SP DB 잔존 패턴 검증<br/>MIGRATE_LOG 업데이트]
    end

    P3 --> S34[Step 3.4<br/>scan.sh 정적 검사<br/>SCAN_PASS/FAIL 카운트]
    S34 --> S35[Step 3.5<br/>LSP C# 진단]
    S35 --> S4[Step 4<br/>PHASE3_END_TIME 캡처<br/>토큰/파일크기 기록]
    S4 --> S45[Step 4.5<br/>tracker INSERT/UPSERT<br/>SQLite migration.db]

    S45 --> Q5{EXEC_STEP5?}
    Q5 -- false --> S6Q
    Q5 -- true --> S5[Step 5<br/>dotnet build<br/>실패 시 자동수정 2회]
    S5 --> S6Q

    S6Q{형식 A<br/>+ SUBPAGE=MAIN?}
    S6Q -- No --> S7Q
    S6Q -- Yes --> S6[Step 6<br/>taa005m 프로그램 등록<br/>EE001U 권한 부여]
    S6 --> S7Q

    S7Q{EXEC_PLAYWRIGHT?}
    S7Q -- false --> END
    S7Q -- true --> S7[Step 7<br/>서버 재시작 → 재로그인<br/>페이지 렌더/콘솔/API 검증]
    S7 --> RV[view 재생성<br/>db-render-views.sh] --> DUMP[db-dump.sh<br/>migration.dump.sql 갱신] --> END

    END([✅ 최종 요약 1회 출력])
```

---

## 2. 인자 파싱과 변수 추출

| 형식 | 입력 예시 | 추출 결과 |
|---|---|---|
| **A — 경로 명시형 (권장)** | `-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003` | ASIS_ID=EDC26U, TOBE_ID=VJC003, TOBE_PATH=ECFF/CORP/C, SUBPAGE=MAIN, REG_SYSTEM_CD=ECFF, REG_SUBSYSTEM_CD=CORP, REG_EOBMU_CD=VJC, REG_SORT_SEQ=3 |
| **B — 단순형** | `CCB190 /system/testpages/TEST44` | ASIS_BASE_ID=CCB190, TOBE_ID=TEST44, SUBPAGE=MAIN, NOTES=없음 → ⚠️ Step 6 자동 등록 **건너뜀** |

서브페이지 규칙:
- `_NN` 접미사 없음 → SUBPAGE=`MAIN`
- `_NN` 접미사 있음 → SUBPAGE=`_01`/`_02`/... + ASIS_BASE_ID는 접미사 앞부분

---

## 3. Phase 1 — 분석 에이전트 동작 시퀀스

```mermaid
sequenceDiagram
    autonumber
    participant Orch as 오케스트레이터
    participant P1 as Phase1 에이전트 (general-purpose)
    participant FS as 파일시스템
    participant DB as appdb1 (MSSQL)

    Orch->>P1: Task tool (foreground)<br/>ASIS_ID/TOBE_ID/SUBPAGE/NOTES 전달
    P1->>FS: phase1/quick-ref.md 읽기 (토큰 절약)
    P1->>FS: refs/column-naming-map.md 읽기
    P1->>FS: Glob ASIS_2024_ROOT/**/{ASIS_ID}.aspx
    alt 2024 미존재
        P1->>FS: ASIS_2015_ROOT에서 재탐색
    end
    P1->>FS: 같은 디렉토리 _NN.aspx 서브페이지 목록 Glob
    P1->>FS: 해당 .aspx + .aspx.cs 상세 분석
    P1->>DB: taa005m → program_nm 조회
    P1->>DB: taa003m → subsystem_nm 조회
    P1->>DB: taa004m / taa002m → 소분류·시스템명 약칭 확정
    P1->>FS: SPECS_ROOT/{TOBE_ID}_SPEC.md 작성<br/>(DB 메타 SP명 고정 + SUBPAGE 상세 + 버튼 매핑)
    P1->>FS: LOGS_ROOT/{TOBE_ID}_MIGRATE_LOG.md 작성<br/>(시작시각, 난이도 1~5점, 토큰 추정)
    P1-->>Orch: 완료 보고
    Orch->>FS: test -f SPEC.md → SPEC_OK / SPEC_MISSING
```

### SPEC.md 필수 섹션 체크리스트
- 글로벌 설정 (모듈, SubModule, 백엔드/프론트 루트)
- **DB 메타 — SP 명명 고정** (없으면 Phase 2c 중단)
- 서브페이지 목록 (참조용)
- [SUBPAGE: MAIN/_NN] 상세
  - DTO 클래스 (허용 suffix: `SearchDto`, `Grid01Dto`, `ExcelGrid01Dto`)
  - SP 목록 (ASIS↔TOBE + 파라미터 변환표 + 반환 타입)
  - 그리드 컬럼 + 이벤트
  - 툴바 버튼 (Search 유무)
  - 페이지 초기 로드 동작
  - DDL 공통코드 (selectType p/c)
  - 한글→영문 컬럼 변환표

---

## 4. Phase 2 — 병렬 생성 (a/b/c 동시 background 실행)

세 에이전트를 **단일 메시지에서 동시 시작** → 각자 SPEC만 보고 자기 담당 산출물 생성 → `TaskOutput(block=true)`로 셋 다 끝날 때까지 대기.

```mermaid
flowchart LR
    SPEC[(SPECS_ROOT/<br/>{TOBE_ID}_SPEC.md)]

    subgraph A["Phase 2a — 백엔드 (background)"]
        A1[phase2a/quick-ref.md]
        A2[rules/core.md 항상<br/>+ sp-naming.md Repository 시<br/>+ popup.md 팝업 시]
        AOUT[Controllers/{Sub}/{TOBE}Controller.cs<br/>Services/{Sub}/{TOBE}Service.cs<br/>Repositories/{Sub}/{TOBE}Repository.cs<br/>Dtos/{Sub}/{TOBE}Dto.cs]
    end

    subgraph B["Phase 2b — 프론트엔드 (background)"]
        B1[phase2b/quick-ref.md]
        B2[rules/core.md 항상<br/>+ forms/controls/<br/>validation/actions.md<br/>SPEC 특성 조건부]
        BOUT[interfaces/{Sub}/{TOBE}.ts<br/>pages/{Sub}/{TOBE}.tsx]
    end

    subgraph C["Phase 2c — SP 생성 (background)"]
        C1[phase2c/instructions.md]
        C2[refs/sp-creation-rules.md<br/>refs/sp-content-rules.md]
        C3[mcp__mssql__execute_sql<br/>CREATE OR ALTER PROCEDURE<br/>각 SP 개별 실행]
        COUT[(appdb1 DB<br/>차세대_..._조회<br/>차세대_..._저장<br/>차세대_..._삭제)]
    end

    SPEC --> A1 --> A2 --> AOUT
    SPEC --> B1 --> B2 --> BOUT
    SPEC --> C1 --> C2 --> C3 --> COUT

    AOUT & BOUT & COUT --> WAIT((TaskOutput<br/>block=true × 3))
```

### 각 에이전트의 핵심 제약
| 에이전트 | 절대 하지 말 것 | 절대 해야 할 것 |
|---|---|---|
| 2a | TS interface/TSX 생성, 마이그레이션 로그 업데이트, SP명 재조합 | `using Acme.App.Dac;` 포함, SPEC SP명 문자 단위 일치 |
| 2b | DTO/Repository 생성, 마이그레이션 로그 업데이트, `query` prop 사용 | `getMsg()` 인라인, `<ModalContainer />` JSX 형태, 전체 API 경로 |
| 2c | SQL 파일 생성, 헤더 주석 생략, 마이그레이션 로그 업데이트 | DB에 직접 CREATE OR ALTER, 중복 검사 후 신규만 생성 |

> 셋 모두 **마이그레이션 로그 업데이트를 하지 않는다** — Phase 3이 단일 작성자 (동시 쓰기 충돌 방지).

---

## 5. Phase 3 + Step 3.4 + 3.5 — 다중 검증 레이어

```mermaid
flowchart TD
    START([Phase 2 완료]) --> P3
    P3[Phase 3 갭 스캔 에이전트<br/>foreground]
    P3 --> P3A[6파일 ↔ SPEC 대조<br/>🔴 Critical → 🟡 High → 🟢 Low]
    P3A --> P3B[SP DB 잔존 패턴 SQL 검증<br/>① ASIS SF 잔존<br/>② @rowstate 기본값<br/>③ 임시테이블 패턴]
    P3B --> P3C[MIGRATE_LOG 업데이트<br/>파일/컬럼/SP 변경 테이블]
    P3C --> S34

    S34[Step 3.4 — scan.sh<br/>오케스트레이터 직접]
    S34 --> S34A[bash scan.sh {TOBE_ID}<br/>tee → LOGS_ROOT/{TOBE_ID}_SCAN.log]
    S34A --> S34B[SCAN_PASS / SCAN_FAIL / SCAN_TOTAL 계산]
    S34B --> S34C{FAIL ≥ 1?}
    S34C -- "Critical/High" --> S34D[Phase 3 에이전트<br/>1회 재호출]
    S34C -- "Low만" --> S35
    S34D --> S35

    S35[Step 3.5 — LSP 진단<br/>오케스트레이터 직접]
    S35 --> S35A[lsp_diagnostics_directory<br/>Controllers/Services/<br/>Repositories/Dtos 각각]
    S35A --> S35B{LSP 오류?}
    S35B -- 있음 --> S35C[foreground 수정 에이전트<br/>→ 1회 재진단]
    S35B -- 없음/통과 --> S4
    S35C --> S4
    S4([Step 4로])
```

### scan.sh 자동 검증 항목 (~27건, Quick-Ref 발췌)

| 등급 | 대표 항목 | 트리거 KI |
|---|---|---|
| 🔴 Critical | Repository `using Acme.App.Dac` 누락 | KI-004 |
| 🔴 Critical | DTO SF 함수 결과 컬럼을 `int?` 사용 | KI-041 |
| 🔴 Critical | DxDateCtrl `displayFormat="yyyy"` 시 `calendarOptions zoomLevel='decade'` 누락 | KI-042 |
| 🔴 Critical | SP `INTO #tmp` / `INTO @tmp` 패턴 | KI-043 |
| 🔴 Critical | 자식 모달 stub `viewAlert('xxx 별도 마이그레이션...')` | KI-044 |
| 🔴 Critical | `{ModalContainer}` 변수 형태 (JSX 아님) | KI-045 |
| 🔴 Critical | DDL `'%'` / `'000000'` 무변환 SP 호출 | KI-017 |
| 🟡 High | 학년도-학기 분리 라벨 사용 | (Phase3 grep 누락 보강) |
| 🟢 Low | `@ts-ignore`/`eslint-disable`, 한글 dataField, 하드코딩 한국어 alert | — |

---

## 6. Step 4 / 4.5 — 시간 기록 + tracker DB 적재

```mermaid
sequenceDiagram
    participant Orch as 오케스트레이터
    participant Bash
    participant Log as MIGRATE_LOG.md
    participant DB as SQLite migration.db

    Orch->>Bash: date "+%Y-%m-%d %H:%M"
    Bash-->>Orch: PHASE3_END_TIME
    Orch->>Log: Edit — 생성 완료 일시 = PHASE3_END_TIME
    Orch->>Bash: find {TOBE_ROOT} -name "{TOBE_ID}*" → 바이트 합산
    Bash-->>Orch: OUTPUT_BYTES / SPEC_BYTES / 추정 토큰
    Orch->>Log: Edit — 토큰 추정 4줄 갱신
    Orch->>Log: 갭 스캔 검증 완료 일시 추가

    Note over Orch,DB: Step 4.5 — MAIN/서브페이지 모두 실행
    Orch->>Bash: grep 화면명 SPEC.md → MENU_NAME (MAIN만)
    Orch->>DB: INSERT INTO tracker (...)<br/>ON CONFLICT(tobe_id) DO UPDATE<br/>phase1~3='✅', scan_*, build/playwright/register='⏭'
    alt DB 파일 없음
        Orch->>Bash: tools/db-init.sh --from-dump → 재시도
    end
```

---

## 7. Step 5 / 6 / 7 — 조건부 실행 분기

```mermaid
flowchart TD
    AFT45[Step 4.5 완료] --> Q5{EXEC_STEP5?}
    Q5 -- false --> SKIP5[로그: ⏭ 건너뜀]
    Q5 -- true --> B1[dotnet build LEGACYSOLUTION2026.sln]
    B1 --> B2{성공?}
    B2 -- 예 --> B3[BUILD_END_TIME 캡처<br/>tracker.build = '✅']
    B2 -- 아니오 --> B4[빌드 수정 에이전트 1차]
    B4 --> B5{재빌드?}
    B5 -- 성공 --> B3
    B5 -- 실패 --> B6[수정 에이전트 2차]
    B6 --> B7{재빌드?}
    B7 -- 성공 --> B3
    B7 -- 실패 --> B8[tracker.build = '⚠️'<br/>Step 6 진행]

    SKIP5 --> Q6
    B3 --> Q6
    B8 --> Q6

    Q6{형식 A<br/>+ SUBPAGE=MAIN?}
    Q6 -- 아니오 --> Q7
    Q6 -- 예 --> R1[taa005m 단글자 코드 확인<br/>SELECT TOP 1 ... LIKE 'VJD%']
    R1 --> R2[차세대_..._프로그램등록_저장<br/>EXEC mcp__mssql__execute_sql]
    R2 --> R3[차세대_..._Role별프로그램등록_저장<br/>EE001U 권한]
    R3 --> R4[등록 확인 SELECT<br/>tracker.register = '✅ (신규+EE001U)']
    R4 --> Q7

    Q7{EXEC_PLAYWRIGHT?}
    Q7 -- false --> SKIP7[건너뜀 로그 + 최종시각 기록]
    Q7 -- true --> SR{EXEC_SERVER_RESTART?}
    SR -- false --> PW1
    SR -- true --> SR1[38091 포트 종료 → dotnet run<br/>5370 포트 종료 → pnpm run start<br/>최대 90~120초 대기]
    SR1 --> SR2{타임아웃?}
    SR2 -- 예 --> SKIP7
    SR2 -- 아니오 --> PW1

    PW1[ToolSearch playwright 도구 로드]
    PW1 --> PW2[browser_navigate localhost:5370/napp/]
    PW2 --> PW3[로그아웃 → 재로그인 yaint/1<br/>메뉴검색 → listitem 클릭]
    PW3 --> PW4[① 페이지 렌더링 snapshot<br/>② 콘솔 에러<br/>③ 조회 버튼 클릭<br/>④ API 4xx/5xx 확인<br/>⑤ 스크린샷 저장]
    PW4 --> PW5[tracker.playwright = '✅' or '❌']

    PW5 --> VIEW[db-render-views.sh --in-place<br/>4개 Markdown view 일괄 재생성]
    SKIP7 --> VIEW
    VIEW --> DUMP[db-dump.sh<br/>state/migration.dump.sql 갱신]
    DUMP --> FINAL([최종 요약 1회 출력])
```

### Step 6 단글자 코드 매핑 (FK_TAA005M_TAA004M 예방)

| TOBE_PATH | system_cd | subsystem_cd | eobmu_cd |
|---|---|---|---|
| ECFF/CORP/A | V | J | A |
| ECFF/CORP/C | V | J | C |
| ECFF/CORP/D | V | J | D |
| ECFF/CORP/F | V | J | F |

> TOBE_ID 첫 글자(`VJD025` → V/J/D)로 추정 가능하나, 실제 SP 호출 전 `SELECT TOP 1 ... WHERE program_id LIKE 'VJD%'`로 확인 필수.

---

## 8. 데이터 흐름 — 어디서 무엇이 만들어지나

```mermaid
flowchart LR
    subgraph IN["입력"]
        ASIS[ASIS 2024/2015<br/>.aspx + .aspx.cs]
        CFG[config.md<br/>경로/스위치]
        TAA[appdb1.taa00*m<br/>프로그램·시스템 메타]
    end

    subgraph MID["중간 산출물"]
        SPEC[SPECS_ROOT/<br/>{TOBE_ID}_SPEC.md]
        LOG[LOGS_ROOT/<br/>{TOBE_ID}_MIGRATE_LOG.md]
        SCAN[LOGS_ROOT/<br/>{TOBE_ID}_SCAN.log]
    end

    subgraph OUT_BE["TOBE 백엔드 (.NET)"]
        BE1[Controllers/{Sub}/{TOBE}Controller.cs]
        BE2[Services/{Sub}/{TOBE}Service.cs]
        BE3[Repositories/{Sub}/{TOBE}Repository.cs]
        BE4[Dtos/{Sub}/{TOBE}Dto.cs]
    end

    subgraph OUT_FE["TOBE 프론트 (React/TS)"]
        FE1[interfaces/{Sub}/{TOBE}.ts]
        FE2[pages/{Sub}/{TOBE}.tsx]
    end

    subgraph OUT_DB["DB 산출물"]
        DBSP[(appdb1<br/>차세대_..._조회/저장/삭제)]
        DBREG[(taa005m 등록<br/>+ EE001U 권한)]
        DBTRK[(state/migration.db<br/>tracker 행)]
    end

    subgraph OUT_GIT["git 추적 자동 산출물"]
        DUMP2[state/migration.dump.sql]
        VIEW1[specs/progress-tracker.md]
        VIEW2[refs/column-naming-map.md]
        VIEW3[refs/popup-registry.md]
        VIEW4[refs/known-issues.md]
    end

    ASIS --> SPEC
    CFG --> SPEC
    TAA --> SPEC
    SPEC --> BE1 & BE2 & BE3 & BE4
    SPEC --> FE1 & FE2
    SPEC --> DBSP
    BE1 & BE2 & BE3 & BE4 & FE1 & FE2 --> LOG
    BE1 & BE2 & BE3 & BE4 & FE1 & FE2 --> SCAN
    LOG & SCAN --> DBTRK
    CFG --> DBREG
    DBTRK --> VIEW1
    DBTRK --> DUMP2
```

---

## 9. 토큰 절약 — Quick-Ref 우선 로딩 전략

각 phase 에이전트는 무조건 **quick-ref.md만 먼저** 읽고, 필요할 때만 상세 파일을 부분 로드한다.

| 단계 | 항상 로드 | 조건부 로드 | 의도 |
|---|---|---|---|
| Phase 1 | `phase1/quick-ref.md` + `refs/column-naming-map.md` | `phase1/analyze.md` 의 특정 섹션 (Grep + offset/limit) | 분석 컨텍스트 최소화 |
| Phase 2a | `phase2a/quick-ref.md` + `rules/core.md` | `rules/sp-naming.md` (Repository), `rules/popup.md` (팝업 있음) | 백엔드 토큰 절감 |
| Phase 2b | `phase2b/quick-ref.md` + `rules/core.md` | `rules/forms.md` / `controls.md` / `validation.md` / `actions.md` 중 SPEC 특성에 매칭되는 것만 | 80KB 단일 rules 분할 |
| Phase 2c | `phase2c/instructions.md` + `refs/sp-creation-rules.md` + `refs/sp-content-rules.md` | — | SP 규범 단일 원천 |
| Phase 3 | `phase3/quick-ref.md` | `phase3/checklist.md` 의심 항목만 부분 로드 | 27건 검증 후 필요 시 정밀 확인 |

---

## 10. 중단 조건 한눈에 보기

| 조건 | 단계 | 처리 |
|---|---|---|
| `SELECT 1` 실패 | Step 0 | 즉시 중단 — Phase 1/2/3 어떤 것도 실행하지 않음 |
| `SPEC.md` 미생성 | Phase 1 직후 | 즉시 중단 — Phase 2a/2b/2c 실행하지 않음 |
| SPEC `## DB 메타 — SP 명명 고정` 비어 있음 | Phase 2c | 해당 에이전트만 중단 (추정으로 SP명 생성 금지) |
| 이미 같은 이름 SP가 DB에 존재 | Phase 2c | 해당 SP만 보호 (덮어쓰기 금지) |
| 빌드 자동수정 2회 후 실패 | Step 5 | tracker.build='⚠️' 기록 후 Step 6 계속 진행 |
| 서버 재시작 90초 타임아웃 | Step 7 | Playwright만 건너뜀, 최종 요약은 출력 |

---

## 11. 형식 A vs B 실행 범위 비교

| 단계 | 형식 A (`-AS-IS:/.. -TO-BE:/..`) | 형식 B (`ASIS_ID TOBE_PATH/TOBE_ID`) |
|---|---|---|
| Step 0~Phase 3 | 동일 | 동일 |
| Step 4 / 4.5 | tracker INSERT | tracker INSERT |
| Step 5 빌드 | EXEC_STEP5에 따름 | EXEC_STEP5에 따름 |
| **Step 6 등록** | ✅ MAIN인 경우 실행 | ❌ 자동 등록 **건너뜀** (TOBE_PATH 자동감지 불가) |
| Step 7 Playwright | EXEC_PLAYWRIGHT에 따름 | EXEC_PLAYWRIGHT에 따름 |

> 프로그램 등록이 필요하면 **형식 A 권장**.

---

## 12. 핵심 아키텍처 설계 의도 (요약)

1. **시간 정확성** — 에이전트는 "현재 시각"을 모르므로 오케스트레이터가 Bash `date`로 직접 캡처해 주입.
2. **병렬 속도** — Phase 2a/2b/2c 동시 background 실행으로 Phase 2 단축.
3. **컨텍스트 집중** — Quick-Ref 단독 우선 + 조건부 rules 로딩.
4. **SP 명명 단일 원천** — DB 조회 결과를 Phase 1이 SPEC에 박제하고, Phase 2a·2c는 그것만 따른다. ID/URL로 재추정 금지.
5. **충돌 방지** — 로그·tracker 쓰기는 Phase 3 + 오케스트레이터만 수행. 2a·2b·2c 동시 쓰기 충돌 차단.
6. **사람·git 호환성** — tracker 등 가변 데이터는 SQLite, dump.sql + 자동 view Markdown만 git 추적.

---

## 13. 참조 파일 한눈 목록

| 단계 | Quick-Ref | 상세 |
|---|---|---|
| 진입점 | `.claude/commands/migrate-asis.md` | — |
| 설정 | `.claude/commands/migrate-asis/config.md` (로컬, gitignore) | `.config.md.example` |
| Phase 1 | `phase1/quick-ref.md` | `phase1/analyze.md` |
| Phase 2a | `phase2a/quick-ref.md` | `phase2a/instructions.md` + `rules/{core,sp-naming,popup}.md` |
| Phase 2b | `phase2b/quick-ref.md` | `phase2b/instructions.md` + `rules/{core,forms,controls,validation,actions}.md` |
| Phase 2c | `phase2c/instructions.md` | `refs/sp-creation-rules.md`, `refs/sp-content-rules.md` |
| Phase 3 | `phase3/quick-ref.md` | `phase3/checklist.md` + `phase3/scan.sh` |
| Step 5 | `step5-build.md` | — |
| Step 6 | `step6-register.md` | — |
| Step 7 | `step7-playwright.md` + `.claude/playwright-tobe.md` | — |
| DB 접근 | `refs/db-access.md` | `state/migration.db` 스키마 |

---
*문서 생성: `/migrate-asis` 스킬 동작 분석 (2026-05-26)*
