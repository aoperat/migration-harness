# 병렬 마이그레이션 설계 (migrate-asis-parallel)

**작성일**: 2026-04-28  
**대상**: ASIS → TOBE 마이그레이션 병렬 처리 커맨드  
**범위**: 4~8개 페이지 동시 마이그레이션 시 충돌 방지 아키텍처

---

## 1. 배경 및 문제 정의

현재 `migrate-asis` 커맨드는 페이지 1개를 순차 처리한다. 여러 페이지를 단순 병렬 실행하면 다음 충돌이 발생한다:

| 충돌 지점 | 원인 |
|-----------|------|
| `dotnet build LEGACYSOLUTION2026.sln` | 동일 솔루션 파일 동시 빌드 → 파일 잠금 |
| 서버 재시작 (포트 38091, 5370) | 두 에이전트가 동시에 프로세스 kill/start 시 경쟁 상태 |
| `progress-tracker.md` | 여러 에이전트 동시 Edit → 내용 덮어쓰기 |
| Playwright 테스트 | 서버 재시작 중 다른 에이전트가 테스트 실행 시 실패 |

---

## 2. 아키텍처 개요: Coordinator + Worker 패턴

```
사용자: /migrate-asis-parallel VJD001 VJD002 VJD003 VJD004

[Coordinator Agent]
  ├─ Worker-1 (VJD001) ──→ Phase1~3 (병렬)
  ├─ Worker-2 (VJD002) ──→ Phase1~3 (병렬)
  ├─ Worker-3 (VJD003) ──→ Phase1~3 (병렬)
  └─ Worker-4 (VJD004) ──→ Phase1~3 (병렬)
                │
                ↓ 완료 신호: .omc/state/migration-done/{TOBE_ID}.done
  
  [Step5/7 Queue] ← Coordinator 단독 처리 (선착순)
    ① 먼저 완료된 페이지 → dotnet build → Step6 등록 → 서버재시작 → Playwright
    ② 다음 완료된 페이지 → 동일 처리
    ...
```

**핵심 원칙:**
- Phase 1~3: Worker가 완전 병렬 실행 (각 페이지 독립 파일 경로)
- Step 5/7, `progress-tracker.md` 쓰기: **Coordinator 단독** → 충돌 구조적 불가

---

## 3. 진입점 및 설정

### 새 커맨드

`.claude/commands/migrate-asis-parallel.md`

```
사용법: /migrate-asis-parallel TOBE_ID1 TOBE_ID2 ... (최대 8개)
```

### config.md 추가 항목

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `PARALLEL_MAX_WORKERS` | `4` | 동시 실행 Worker 수 상한 |

- 입력 TOBE_ID가 `PARALLEL_MAX_WORKERS` 초과 시 배치 분할
- 1차 배치의 Step5/7 큐가 완전히 소진된 후 2차 배치 시작
- 기존 `STEP5_BUILD_ENABLED`, `STEP7_PLAYWRIGHT_ENABLED`, `STEP7_SERVER_RESTART_ENABLED` 그대로 적용

---

## 4. Coordinator 에이전트 설계

### 실행 흐름

```
1. 입력 TOBE_ID 목록 수신 및 배치 분할
2. .omc/state/migration-done/ 디렉토리 초기화
3. Worker N개 background spawn (Agent tool, run_in_background=true)
4. 감시 루프 (5초 간격, Glob 사용):
   ├─ {TOBE_ID}.done 발견 → Step5/7 큐에 추가
   ├─ {TOBE_ID}.fail 발견 → 에러 기록, 건너뜀
   └─ 큐에 항목 있고 Step5/7 미실행 중 → 즉시 처리 시작
5. Step5/7 처리 (순차, 기존 step5/6/7 스킬 로직 그대로):
   ├─ dotnet build (step5-build.md)
   ├─ 프로그램 등록 (step6-register.md)
   ├─ 서버 재시작 + Playwright (step7-playwright.md)
   └─ progress-tracker.md 갱신 (Coordinator만 수행)
6. 전체 Worker 완료 + 큐 소진 → 최종 요약 출력
```

### 책임 범위

| 작업 | Coordinator | Worker |
|------|:-----------:|:------:|
| Phase 1~3 실행 | — | ✅ |
| dotnet build | ✅ | ❌ |
| Step 6 등록 | ✅ | ❌ |
| 서버 재시작 | ✅ | ❌ |
| Playwright 테스트 | ✅ | ❌ |
| progress-tracker.md 쓰기 | ✅ | ❌ |
| 마이그레이션 로그 쓰기 | ✅ (Step5/7 결과) | ✅ (Phase1~3 결과) |

---

## 5. Worker 에이전트 설계

### 실행 흐름

```
1. Phase 1 (analyze)    — migrate-asis:phase1:analyze 스킬 호출
2. Phase 2a (frontend)  — migrate-asis:phase2a 스킬 호출
3. Phase 2b (backend)   — migrate-asis:phase2b 스킬 호출
4. Phase 2c             — migrate-asis:phase2c 스킬 호출
5. Phase 3 (체크리스트) — migrate-asis:phase3 스킬 호출
6. 완료:
   └─ .omc/state/migration-done/{TOBE_ID}.done 생성
      (내용: ASIS_ID, SUBPAGE, 완료 시각)
7. 실패:
   └─ .omc/state/migration-done/{TOBE_ID}.fail 생성
      (내용: 실패 단계, 오류 메시지)
```

### Worker 간 파일 충돌 방지

- 각 TOBE_ID는 독립된 소스 경로에 파일 생성 → 구조적 충돌 없음
- `migrate-logs/{TOBE_ID}_MIGRATE_LOG.md` — 페이지마다 별도 파일
- `.cs` / `.tsx` 파일 — 페이지마다 별도 디렉토리 경로

### Worker 호출 금지 항목

- `dotnet build` 실행 금지
- 서버 재시작 (포트 38091, 5370) 금지
- `progress-tracker.md` 수정 금지
- Step 6 프로그램 등록 금지

---

## 6. 완료 신호 파일 스펙

**경로**: `.omc/state/migration-done/`

| 파일명 | 생성 시점 | 내용 |
|--------|-----------|------|
| `{TOBE_ID}.done` | Phase 3 정상 완료 | `ASIS_ID`, `SUBPAGE`, `completed_at` |
| `{TOBE_ID}.fail` | 어느 Phase에서든 실패 | `failed_at_phase`, `error_message` |

**감시 방법**: Coordinator가 `Glob(".omc/state/migration-done/*.done")` + `Glob(".omc/state/migration-done/*.fail")`로 5초 간격 폴링

---

## 7. 에러 처리

| 시나리오 | 처리 |
|----------|------|
| Worker Phase 실패 | `.fail` 파일 생성 → Coordinator 건너뜀, 최종 요약에 기록 |
| dotnet build 실패 | 기존 2회 자동 수정 후 실패 시 Step 6으로 계속 진행 |
| 서버 재시작 90초 타임아웃 | Playwright 건너뜀, 다음 큐 항목 처리 |
| Worker 완료 순서 역전 | 선착순 큐 — 완료 시각 기준으로 처리, 순서 무관 |
| `.done` 파일 잔존 (재실행 시) | 커맨드 시작 시 `.omc/state/migration-done/` 전체 초기화 |

---

## 8. 최종 요약 출력 형식

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
병렬 마이그레이션 완료 요약
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ VJD001 — Phase3✅ → 빌드✅ → 등록✅ → Playwright✅
✅ VJD002 — Phase3✅ → 빌드✅ → 등록✅ → Playwright⏭
⚠️ VJD003 — Phase3✅ → 빌드⚠️ → 등록✅ → Playwright✅
❌ VJD004 — Phase2b 실패 (오류: ...) → 건너뜀

총 4개 중 3개 완료, 1개 실패
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

---

## 9. 기존 커맨드와의 관계

- `migrate-asis` (단일 페이지) — 변경 없이 유지
- `migrate-asis-parallel` — 새 진입점, 내부적으로 기존 phase 스킬 재사용
- Worker는 기존 Phase 스킬을 그대로 호출하므로 중복 구현 없음
- config.md에 `PARALLEL_MAX_WORKERS` 1개 변수만 추가
