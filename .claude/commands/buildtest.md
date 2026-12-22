# buildtest — 백엔드 빌드 실행 및 결과 보고

백엔드 솔루션을 빌드하고 결과를 요약하여 출력한다.

## 입력
`$ARGUMENTS` — (선택) 참고용 메모 (예: 작업 중인 TOBE_ID). 빌드 명령에 영향 없음.

---

## STEP 0: 경로 설정 로드

`.claude/commands/migrate-asis/config.md` 파일을 Read 도구로 읽어 아래 값을 추출한다.

| 변수 | 설명 |
|---|---|
| TOBE_ROOT | 백엔드 솔루션 루트 경로 |

추출 후 출력:
```
경로 로드: TOBE_ROOT={값}
```

---

## STEP 1: 백엔드 빌드 실행

```bash
cd "{TOBE_ROOT}" && dotnet build LEGACYSOLUTION2026.sln 2>&1 | tail -80
```

출력을 분석한다:

| 조건 | BUILD_RESULT |
|---|---|
| `Build succeeded` 포함 | ✅ 성공 |
| `Error(s)` 또는 `Build FAILED` 포함 | ❌ 실패 |

빌드 실패 시 오류 목록을 수집한다:
- `error CS` 패턴의 줄을 모두 추출하여 `BUILD_ERRORS` 목록으로 기록

---

## STEP 2: 빌드 결과 요약 출력

아래 형식으로 결과를 출력한다.

### 빌드 성공 시

```
## buildtest 결과

빌드 결과: ✅ 성공
빌드 경로: {TOBE_ROOT}
참고: {$ARGUMENTS 또는 "(없음)"}
```

### 빌드 실패 시

```
## buildtest 결과

빌드 결과: ❌ 실패
빌드 경로: {TOBE_ROOT}
참고: {$ARGUMENTS 또는 "(없음)"}

### 오류 목록

{BUILD_ERRORS — 각 줄마다 "- " 접두어}
```

---

## 제약사항

- 빌드만 실행하며 소스 파일을 수정하지 않는다.
- 빌드 결과 외 다른 작업(Playwright 테스트 등)은 실행하지 않는다.
