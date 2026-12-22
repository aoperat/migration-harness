# 병렬 마이그레이션 — 제거 결정 기록

- 작성일: 2026-06-16
- 결정: **병렬 마이그레이션(`/migrate-asis-parallel`, worker) 경로를 제거한다.**
- 대상: `migrate-asis-parallel.md`, `migrate-asis-worker.md`, config `PARALLEL_MAX_WORKERS`

---

## 1. 배경 — 병렬 경로가 하네스와 갈라져 있었다

품질 게이트가 **어느 경로에 구현돼 있느냐**가 문제였다. 같은 로직이 세 곳에 흩어져 있었다.

| 파일 | 역할 | 게이트 포함 |
|---|---|---|
| `migrate-asis.md` | 단일 커맨드 산문 (사람 원본) | ✅ (산문) |
| `migrate-asis-core.js` | 하네스 Workflow 코어 | ✅ (코드) |
| `migrate-asis-worker.md` | 병렬 worker | ❌ **누락** |

`migrate-asis.md`와 `migrate-asis-core.js`는 동기화 의무가 명시돼 있으나(`core.js` 12~13행), `worker.md`는 그 대상에서 빠져 구버전(게이트 없는 스킬 순차 호출)으로 남았다.

### 병렬 vs 순차 점검 결과 (제거 전 현재 상태)

🔴 치명적 — 잘못된 산출물
- **서브페이지 분석**: worker 프롬프트에 `SUBPAGE: MAIN` 하드코딩(`parallel.md` 82행) → SID005_01을 넣어도 MAIN 기준 분석 → 잘못된 SPEC
- **입력 파싱**: `TOBE_ID:ASIS_ID` 형식이라 서브페이지 세트 표현 불가

🟡 품질 — 검증 누락
- SPEC 적대적 게이트(1.5) / 레이아웃 정답지·적합성 / LSP 진단(3.5) / 도달성 게이트(3.6) 전부 없음
- Phase2 모델 등급: worker를 모델 지정 없이 spawn → opus 보장 안 됨
- Phase2 실행: 한 worker가 phase2a→2b→2c를 단일 컨텍스트 순차 호출 → 하네스의 fresh-context 병렬보다 품질 낮음

🟢 추적·운영
- tracker UPSERT(4.5) 없음 → coordinator가 없는 행을 갱신하려다 실패
- `worker.md` 라벨 주석 오류(2a/2b 뒤바뀜)

---

## 2. 왜 "통일"이 아니라 "제거"인가

두 선택지를 검토했다.

- **A. 통일** — 코어를 멀티페이지로 확장(함수 추출 + `parallel(pages)`), worker 폐기. 게이트 단일 원천 공유.
- **B. 제거** — 병렬 경로 자체를 삭제, 단일 `/migrate-asis`(하네스) 순차만 유지.

**판단 근거**: 남은 마이그레이션 작업량이 적고 병렬을 거의 쓰지 않는다. 병렬을 망가진 채 방치하면 오용(잘못된 산출물) 위험이 상존한다. 통일의 구현 비용은 낮으나, **쓰지 않을 기능을 유지보수하는 비용 + 오용 위험**보다 **제거가 단순하고 안전**하다.

→ **제거 채택.** 단일 하네스 경로가 모든 게이트를 갖추고 있어 품질·기능에 손실이 없다.

---

## 3. 제거 범위

| # | 대상 | 조치 | 비고 |
|---|---|---|---|
| 1 | `.claude/commands/migrate-asis-parallel.md` | 삭제 | coordinator 본체 (= 스킬 제거) |
| 2 | `.claude/commands/migrate-asis-worker.md` | 삭제 | worker 본체 (= 스킬 제거) |
| 3 | `.claude/commands/migrate-asis/config.md.example` | `PARALLEL_MAX_WORKERS` 줄 제거 | git 추적 |
| 4 | `config.md` (로컬) | `PARALLEL_MAX_WORKERS` 줄 제거 | gitignore — 본인 PC |
| 5 | `.omc/state/migration-done/` | 코드 없음, 런타임 생성물 | 정리 불필요 |
| 6 | 과거 설계/계획/리포트 (2026-04-28 등) | 보존 | 역사 기록, 손대지 않음 |

**비영향 보증**: 단일 `/migrate-asis`(하네스 단일 경로)는 병렬과 무관하게 그대로 동작한다. 메인 경로(`migrate-asis.md`·`CLAUDE.md`·`core.js`)는 병렬/worker를 참조하지 않음(grep 확인).

---

## 4. 제거 후 운영 방침

- 마이그레이션은 **단일 `/migrate-asis`** 로만 수행한다 (하네스 단일 경로, USE_HARNESS=true).
- 여러 페이지는 **순차로** 한 건씩 실행한다.
- 서브페이지 세트(MAIN/_01/_02)도 단일 커맨드로 순서대로 처리하며, 연결(도달성)은 Step 3.6 게이트가 탐지 후 별도 1회 작업으로 수행한다.
- 향후 병렬이 다시 필요해지면 — 본 문서 2절의 **A안(코어 멀티페이지 통일)** 을 재검토한다. worker 계층 부활이 아니라 코어 단일 원천 확장이 정석이다.
