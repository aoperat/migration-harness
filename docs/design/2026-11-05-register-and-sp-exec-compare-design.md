# LangGraph 후속 노드 2종 설계 — 프로그램 등록(register) · SP 실행 동치 비교(sp_exec_compare)

2026-11-05 · 승인: 사용자(채팅) · 적용: `/migrate-asis-lg` (orchestrator) + 단독 도구

## 배경

- LangGraph 경로는 Step 6 프로그램 등록이 없어 상태표에 `미구현(Plan 3)` 으로만 보고됐다. 2026-11-04 7건은 PL 이 미리 등록해 둔 상태였지만 그래프가 그 사실조차 확인하지 않았다.
- SP 검증은 verifier 의 sp 차원(본문 대조)뿐이라 "ASIS 와 같은 데이터가 나오는가" 를 보장하지 못했다. 수령팀(개발자A)이 "이미 해둔 프로시저도 asis 랑 같은 데이터가 나오는지 검증하는 데 시간이 걸린다" 고 했고, 사용자가 그 검증을 자동화해 전달하기로 했다.
- ASIS SP(2015 `산학_`·`일반_`·`부속_` 계열)와 TOBE SP(`차세대_`)는 같은 개발 DB `appdb1`(<DB_SERVER>)에 공존한다 → 같은 데이터 위에서 둘을 실행해 비교할 수 있다.

## 결정 사항 (사용자 답변)

| 항목 | 결정 |
|---|---|
| 변경 SP(저장·삭제·처리) | 트랜잭션 안에서 실행하고 영향 테이블의 사후 상태를 비교한 뒤 ROLLBACK |
| 테스트 케이스 출처 | 코드가 SP 본문에서 파라미터↔컬럼 짝을 뽑아 실데이터를 샘플링 + 경계값 (LLM 생성 없음) |
| 배치 | LangGraph 노드 + 단독 도구 `tools/sp-exec-compare.py` 둘 다 (같은 코드) |
| 이미 있는 SP | 비교는 신규·재사용 구분 없이 수행. 재사용 SP 의 DIFF 는 `재사용 SP 차이 — PL 확인 필요` 로 분류(GC-026, 수정 안 함) |
| 이미 등록된 프로그램 | 등록 SP 재호출 없이 `✅ 기등록`, url 불일치는 경고, EE001U 권한 행만 없으면 추가 |

## 1. register 노드

### 위치·조건

- post 구간: `cs_recompile → build ⟲ build_fix → register → finalize`.
- 실행 조건: `args.form == "A"` 이고 `args.subpage == "MAIN"` 이고 플래그 `STEP6_REGISTER_ENABLED`(기본 true). 아니면 `register = {"status": "⏭ (형식B|서브페이지|플래그)"}`.
- LLM 없음. 실패는 `warnings` 로만 남기고 finalize 로 진행한다(등록 실패가 생성 결과를 지우지 않는다).

### 절차

1. **기등록 확인**: `SELECT program_id, url, convert(nvarchar(200), program_nm) ... FROM appdb1.taa005m WHERE program_id = ?`.
   - 있으면 `created = False`. 저장 url 이 `/{REG_SYSTEM_CD}/{REG_SUBSYSTEM_CD}/{REG_PAGE_FOLDER}/`(대문자, 끝 슬래시)와 다르면 경고 `등록 url 불일치: DB {x} ↔ 생성 {y}`.
2. **단글자 코드**: 없을 때만. `SELECT TOP 1 system_cd, subsystem_cd, eobmu_cd FROM appdb1.taa005m WHERE program_id LIKE '{REG_EOBMU_CD}%' ORDER BY program_id`. 형제가 없으면 TOBE_ID 머리 3글자(V/J/D)로 추정하고 경고.
3. **프로그램명**: SPEC 의 `**화면명**: …` 줄. 없으면 첫 `#` 제목. 둘 다 없으면 중단(경고).
4. **개인정보**: `tools/pii-check.py {TOBE_ID} {TOBE_ROOT}` 의 `PII_RESULT excel=? print=?`. `Y`→true, `W`→true + 경고(보수적), `N`→false, `?`→false + 경고.
5. **등록**: `EXEC appdb1.차세대_부속_시스템관리_프로그램등록_프로그램등록_저장 @json=…, @rowstate='C', @id='SYSTEM', @ip='127.0.0.1'` (step6-register.md 의 JSON 그대로, `ProgramFrDt` 는 실행일).
6. **권한**: 기등록 여부와 무관하게 EE001U 행이 없으면 `EXEC appdb1.차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장 @role_id='EE001U', @program_id=?, @app_cd='H', @seq=1, @ip, @id`. 존재 확인 SELECT 는 구현 시 권한 테이블을 실측해 고정한다.
7. **확인**: 1 의 SELECT 재실행 → `register = {"status": "✅ 신규+EE001U" | "✅ 기등록" | "✅ 기등록+EE001U", "codes": {...}, "url": ..., "pii": {...}}`.
8. verifier `pipelineInputs` 에 `등록|url|taa005m|코드체계` 가 들어간 항목이 있으면 **자동 적용하지 않고** 경고 `등록 전 확인: {title}` 로만 띄운다.

### DB 쓰기 어댑터

- 기존 `MssqlReader` 는 SELECT 전용 그대로 둔다.
- `orchestrator/adapters/mssql.py` 에 `MssqlWriter` 추가: `exec_proc(name, params)` 만 제공하고 `name` 이 허용 목록(위 SP 2개)에 없으면 `WriteNotAllowed`. autocommit=False, 성공 시 commit, 예외 시 rollback.
- 테스트는 호출 기록형 대역(`FakeWriter`)으로. 실제 DB 는 수동 1회 실측.

### 산출

- `tracker.register` 갱신(UPDATABLE_COLUMNS 에 이미 있음), STATUS 줄 `✔ 등록 — {status}`, 상태표 `등록` 행이 `UNIMPLEMENTED` 대신 `register.status`.
- `{ID}_MIGRATE_LOG.md` 끝에 "## 프로그램 등록" 섹션(step6-register.md 형식).

## 2. sp_exec_compare 노드 + tools/sp-exec-compare.py

### 위치·조건

- 메인 그래프: `verifier_entry` 앞에 `sp_exec_compare` 삽입 (`core.exit → sp_exec_compare → verifier_entry`). Phase 3 가 SP 를 추가 생성할 수 있어(WAB001_01 `_조회_05`) 그 뒤여야 한다.
- 플래그 `SP_EXEC_COMPARE_ENABLED`(기본 true). `p1.backendSkip` 이면 ⏭.
- 노드는 `tools/sp-exec-compare.py {TOBE_ID} --pairs {json} --out {LOGS}/{ID}_SPEXEC.json` 을 `run_tool` 로 부르고 요약줄 `SPEXEC_RESULT: pairs=N pass=N diff=N diff_reuse=N skip=N error=N` 을 읽는다. 단독 실행은 `--pairs` 없이 SPEC 에서 쌍을 읽는다.

### 쌍(pair) 출처

1. 새 실행: Phase 1 출력 스키마에 `spPairs: [{asis, tobe, role, reuse}]` 추가(프롬프트·schema 수정). `reuse` 는 sp_ownership 결과(`sp_own.reused`)로 코드가 덧씌운다.
2. 기완료 페이지(단독 도구): `specs/{ID}_SPEC.md` 의 "SP 목록" 표에서 한 행에 백틱 SP 이름이 2개 이상이고 그중 하나가 `차세대_` 로 시작하면 (ASIS=차세대_ 아닌 첫 이름, TOBE=첫 차세대_ 이름). `appdb1.` 접두와 `(…)` 주석은 벗긴다. 행에 `미사용`·`미연결` 이 있으면 제외.
3. ASIS 이름이 DB(`sys.procedures`)에 없으면(인라인 SQL 등) `skip: ASIS SP 없음`.

### 파라미터 매핑

- 양쪽 `sys.parameters` 를 `@` 제거·소문자로 이름 매칭.
- ASIS 전용: `pageindex→1`, `pagesize→100000`, 그 외 → NULL + 보고.
- TOBE 전용: bit→0, 숫자→0, 문자→NULL, `isadmin→1`(관리 화면 ASIS 와 동등), `ip→'127.0.0.1'`, `id→'SYSTEM'` + 보고.
- 빈 문자열은 넣지 않는다 — "비움" 은 양쪽 모두 NULL (ASIS 프레임워크 SetParam 이 '' 를 DBNull 로 보내는 실동작, KI-091).

### 케이스 생성 (코드, 결정론)

- ASIS SP 본문(`OBJECT_DEFINITION`)에서 `alias.col (=|like|>=|<=|between) @p` 패턴을 뽑고 FROM/JOIN 의 alias→table 로 해석한다. 해석 못 한 파라미터는 "와일드카드만".
- 샘플: `SELECT TOP 3 col FROM tbl GROUP BY col ORDER BY COUNT(*) DESC` (NULL 제외). `_dt`·char(8) 날짜형은 `MIN`·`MAX` 와 중간 1개로 `[fr,to]` 구간 3종(전체·앞 절반·단일 월).
- 와일드카드 값: 본문에 `if @p is null set @p = '%'` 류가 있으면 NULL, `like @p + '%'` 만 있으면 `''` 대신 NULL(=치환 경로), 둘 다 없으면 NULL.
- 조합: ① 전부 와일드카드 1건 ② 파라미터 하나씩 샘플값으로 바꾼 케이스(≤3×p) ③ 모든 파라미터에 첫 샘플값 1건 ④ 전부 NULL 1건. 쌍당 최대 30건, 초과 시 ②에서 뒤쪽을 자른다.
- 변경 SP(이름 기능어 `저장|삭제|처리|등록|입력|수정`): `@rowstate` 가 있으면 `C`·`U`·`D` 각각, 키 파라미터는 ①의 조회 결과 첫 행에서 채운다(채우지 못하면 `skip: 키 값 없음`).

### 실행

- 연결은 `tools/.db-config.json` (pymssql, 기존 도구와 동일). 케이스마다 ASIS → TOBE 순서, 각자 새 연결·`BEGIN TRAN` → `EXEC` → 캡처 → (변경 SP 면 영향 테이블 사후 상태) → `ROLLBACK`. `COMMIT` 은 코드 어디에도 없다.
- 캡처: 모든 결과셋(`nextset`), 반환값(`SELECT @r = …` 래핑), 오류 메시지.
- 영향 테이블: 본문의 `INSERT INTO|UPDATE|DELETE (FROM)? tbl`. 사후 상태 = `SELECT COUNT(*), CHECKSUM_AGG(CHECKSUM({감사 제외 컬럼}))`. 감사 제외 = datetime 계열 형 전부 + 이름이 `ip|id|…_ip|…_id` 인 컬럼(변경자). 제외 목록을 보고서에 적는다.
- 안전장치: 본문에 `xp_cmdshell|sp_send_dbmail|OPENQUERY|OPENROWSET|BACKUP|RESTORE|\w+\.\w+\.\w+\.\w+`(4-part)가 있으면 실행하지 않고 `skip: 위험 구문`. 케이스 타임아웃 30s, 결과 5,000 행 상한(넘으면 앞 5,000 + `truncated`). SP 내부 ROLLBACK 으로 3903 이 나면 그 케이스는 `error`.

### 비교·판정

- 컬럼: 소문자 이름 교집합. 한쪽 전용 컬럼은 `asis_only`/`tobe_only` 로 보고(값 비교 안 함).
- 정규화: 문자열 rstrip, Decimal/float 는 `Decimal` 로, date/datetime 은 ISO 문자열, bytes 는 hex. NULL 과 '' 는 **다르게** 본다(차이로 보고하되 `low`).
- 순서: 양쪽 본문에 `ORDER BY` 가 있으면 순서 유지 비교, 아니면 정렬 후 비교.
- 케이스 판정: `PASS` / `DIFF`(행 수·값) / `ERROR`(한쪽 오류) / `SKIP`.
- 쌍 판정: 모든 케이스 PASS → PASS; DIFF 가 있으면 `DIFF`, 그 쌍의 TOBE 가 재사용이면 `DIFF_REUSE`.
- 요약줄: `SPEXEC_RESULT: pairs=N pass=N diff=N diff_reuse=N skip=N error=N`.

### 산출·연계

- `migrate-logs/{ID}_SPEXEC.json`(케이스·값 diff 전부), `{ID}_SPEXEC.md`(쌍별 표 + DIFF 케이스의 행/값 diff 최대 20행).
- 상태표 행 `SP 실행동치`: `쌍 N · PASS n · DIFF n(재사용 m) · 미검사 k` / `⏭`.
- `warnings`: DIFF 쌍마다 1줄(`재사용 SP 차이 — PL 확인 필요` 구분).
- verifier sp 차원 프롬프트에 `{ID}_SPEXEC.md` 경로를 "실행 비교 결과(근거)" 로 넘긴다. DIFF 의 자동 수정은 하지 않는다(범위 밖).
- 담당자 전달 메시지 틀(`tools/teams/send-file.py` 사용 시)에 "SP 실행 비교: PASS n / 확인 필요 n" 한 줄을 넣을 수 있게 요약 JSON 을 남긴다.

## 범위 밖

Playwright 화면 비교(Plan 3), DIFF 자동 수정, 운영 DB 실행, LLM 케이스 생성.

## 검증 계획

- 단위: 쌍 파서(SPEC 표 3종 형태), 파라미터 매핑, 케이스 조합 상한, 정규화·비교(순서/비순서), 위험 구문 스킵, 요약줄 파서, register 분기(기등록·형식B·서브페이지·플래그·pii W).
- 실측: VFF003(변경 SP 1쌍, 롤백), WAB004(재사용 조회 4쌍), WAB001_01(복호화 사본·@isadmin) 으로 단독 도구 실행 → 보고서 확인. register 는 기등록 7건으로 "✅ 기등록" 경로와 EE001U 보강 경로 실측.
- GC-061(register)·GC-062(sp_exec_compare) 기록 + view·dump.
