# Step 5 — 빌드 검증 (오케스트레이터 직접 실행)

> **실행 조건**: `SUBPAGE = MAIN`이고, `config.md`의 `STEP5_BUILD_ENABLED = true`인 경우만 실행한다.  
> 빌드 실패는 마이그레이션 중단 조건이 아니다. 자동 수정 2회 후에도 실패하면 결과를 기록하고 Step 6으로 진행한다.

**0) 실행 여부 확인**

Step 0에서 결정된 `EXEC_STEP5` 값을 확인한다.

- `true` → 아래 단계 진행
- `false` → 아래 안내를 출력하고 Step 6으로 건너뜀:

```
⏭️  Step 5 건너뜀 (STEP5_BUILD_ENABLED = false)
    빌드 검증이 비활성화되어 있습니다. config.md에서 활성화할 수 있습니다.
```

로그에 다음을 기록한다 (Edit tool):
```markdown
## 빌드 검증 결과
- 빌드 일시: —
- 결과: ⏭️ 건너뜀 (STEP5_BUILD_ENABLED = false)
- 수정 파일: 없음
- 오류 내용: 없음
```

**1) 백엔드 빌드 실행 (Bash)**

```bash
cd "{TOBE_ROOT}" && dotnet build LEGACYSOLUTION2026.sln 2>&1 | tail -50
```

출력 판단:
- `Build succeeded` 포함 → **빌드 성공** → 4단계(로그 기록)로 건너뜀
- `Error(s)` 또는 `Build FAILED` 포함 → **빌드 실패** → 2단계로 진행

**2) 빌드 오류 자동 수정 (실패 시, 최대 2회)**

빌드 오류 발견 시 general-purpose 에이전트(foreground)를 실행해 오류를 수정한다:

```
빌드 오류 수정 에이전트다.

dotnet build 출력에서 발견된 오류를 분석하고 수정한다:
{빌드_오류_출력}

수정 대상: TOBE_ID={TOBE_ID} 관련 파일 ({TOBE_ROOT} 내)
- Controller, Service, Repository, DTO (.cs 파일)
- 네임스페이스 오류, using 누락, 타입 불일치, 문법 오류 등을 수정한다
- 다른 화면의 기존 파일은 수정하지 않는다
- 수정 후 재빌드하지 않는다 (오케스트레이터가 재빌드 실행)
```

수정 완료 후 재빌드 (1단계 명령어 동일):
- 성공 → 4단계로 진행
- 재빌드 후에도 실패 → 아래 안내 출력 후 4단계로 진행:

```
⚠️  빌드 오류 자동 수정 실패 (2회 시도) — Step 6으로 계속 진행합니다.
    Playwright 검증은 서버를 직접 재시작한 뒤 실행됩니다.
    빌드 오류를 수동으로 확인하세요:
    {빌드_오류_출력_요약}
```

**3) 재시도 횟수 관리**

| 시도 | 조건 | 다음 행동 |
|------|------|-----------|
| 1차 빌드 | 실패 | 오류 수정 에이전트 실행 |
| 1차 재빌드 | 실패 | 오류 수정 에이전트 재실행 |
| 2차 재빌드 | 실패 | 결과 기록 후 Step 6으로 진행 |
| 어느 빌드든 | 성공 | 즉시 4단계로 진행 |

**3.5) 빌드 완료 시각 캡처 (Bash)**
```bash
date "+%Y-%m-%d %H:%M"
```
→ 출력값을 `BUILD_END_TIME`으로 기억한다.

**4) 빌드 결과 로그 기록 (Edit tool)**

마이그레이션 로그(`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`)에 아래 섹션을 추가한다:

```markdown
## 빌드 검증 결과
- 빌드 일시: {BUILD_END_TIME}
- 결과: ✅ 성공 / ❌ 실패 후 자동 수정 성공 / ⚠️ 자동 수정 후에도 실패
- 수정 파일: (있는 경우 목록, 없으면 "없음")
- 오류 내용: (실패 시 요약, 성공 시 "없음")
```

**5) 마이그레이션 시간 업데이트 (Edit tool)**

`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`에서 아래 줄을 찾아 업데이트한다:
```
- 빌드 검증 완료 일시: (Step 5에서 기록, MAIN만)  →  - 빌드 검증 완료 일시: {BUILD_END_TIME}
```

**5.5) tracker 빌드 컬럼 갱신 (Bash + sqlite3)**

```bash
# BUILD_RESULT: '✅' (성공) / '⚠️' (자동수정 후에도 실패)
sqlite3 "{WORKSPACE_ROOT}/state/migration.db" \
  "UPDATE tracker SET build = '${BUILD_RESULT}' WHERE tobe_id = '{TOBE_ID}';"
```

- 빌드 성공: `build = '✅'`
- 빌드 자동 수정 후 성공: `build = '✅'`
- 빌드 자동 수정 후에도 실패: `build = '⚠️'`

> ⚠️ `EXEC_STEP5=false`로 건너뜀 시 이 단계를 실행하지 않는다. Step 4.5에서 이미 `⏭`로 설정된 상태로 유지된다.
> Markdown view(`specs/progress-tracker.md`)는 Step 7 종료 시 `tools/db-render-views.sh`가 일괄 갱신한다.
