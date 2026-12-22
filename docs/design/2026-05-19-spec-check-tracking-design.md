# Spec 체크 추적 — 설계 문서

**작성일**: 2026-05-19  
**작성자**: user07  
**상태**: 설계 완료, 구현 대기

---

## 목적

migrate-asis Phase 2 spec 작성 시 필수 검토 항목(지침 충돌·KI·SP 명명·컬럼명)의 검토 여부를 SQLite `tracker` 테이블에 기록해 누락 방지 및 현황 조회를 가능하게 한다.

---

## 섹션 1 — DB 스키마 변경

### tracker 테이블에 컬럼 4개 추가

```sql
-- migration SQL (tools/db-migrate-002-spec-checks.sql)
ALTER TABLE tracker ADD COLUMN spec_conflicts_checked TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_ki_checked        TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_sp_checked        TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_column_checked    TEXT NOT NULL DEFAULT '❓';

INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_002', datetime('now'));
```

### 코드값 (기존 tracker 방식과 동일)

| 코드 | 의미 |
|------|------|
| `✅` | 검토 완료 (해당 항목 없음 포함) |
| `⚠️` | 해당 항목 있음 — 조치 필요 또는 완료, notes에 항목 번호 기록 |
| `⏭` | 해당 없음 (예: SP 없는 화면 → spec_sp_checked = ⏭) |
| `❓` | 미검토 (기본값) — 기존 행도 모두 이 값으로 초기화 |

---

## 섹션 2 — 워크플로 연동

### 적용 위치: Phase 2c 완료 조건 블록 내 추가

`phase2c/instructions.md`의 **완료 조건** 섹션 끝에 Spec 체크 스텝을 추가한다.

> **주의**: phase2c의 "마이그레이션 로그 업데이트 금지" 조항은 `tracker.phase*` / `completed_at` 컬럼(Phase 3 갭스캔 에이전트 전담)을 가리킨다. `spec_*_checked` 컬럼은 **spec 품질 체크**이므로 해당 금지 조항에서 제외된다.

### 체크 항목별 판단 기준

| 컬럼 | 체크 대상 | ⏭ 조건 |
|------|----------|---------|
| `spec_conflicts_checked` | guideline_conflicts C1~C15 — 이 화면 영역(SP/frontend/spec)에 해당하는 충돌 항목 검토 | 해당 area 충돌이 0건 |
| `spec_ki_checked` | known_issues — 관련 KI-XXX 항목 확인 및 적용 | KI 관련 없음이 명확한 경우 |
| `spec_sp_checked` | sp_migration_patterns — SP 명명·파라미터·CASE 포매팅 규칙 준수 | SP가 없는 화면 |
| `spec_column_checked` | column_map — 한글 컬럼명의 영문 표기 column_map 기준 사용 | 신규 컬럼 없음 |

### DB 기록 쿼리 (Phase 2c 완료 시)

```sql
UPDATE tracker SET
  spec_conflicts_checked = '✅',   -- 또는 ⚠️ / ⏭
  spec_ki_checked        = '✅',
  spec_sp_checked        = '⏭',   -- SP 없는 화면 예시
  spec_column_checked    = '✅'
WHERE tobe_id = 'XXXNNN';
```

### ⚠️ 체크 시 notes 기록 규칙

`spec_*_checked = '⚠️'`인 경우, tracker.notes에 항목 번호를 추가한다:

```
[spec-conflicts] C3, C7 해당 — headerAlign 필수 적용, calendarOptions 추가
[spec-ki] KI-034 적용 — etcId="search" 제거
```

---

## 섹션 3 — progress-tracker.md 뷰 반영

### 기존 테이블 변경 없음 — 별도 섹션 추가

`tools/db-render-views.sh`의 `render_progress_tracker()` 함수에서 기존 Phase 진행 테이블 **아래**에 Spec 체크 현황 섹션을 추가한다.

```markdown
## Spec 체크 현황

| TOBE_ID | 메뉴명 | 충돌(C*) | KI | SP규칙 | 컬럼명 |
|---------|--------|----------|----|--------|--------|
| SIB006  | ...    | ✅       | ✅ | ⏭     | ✅     |
| ...     |        |          |    |        |        |

> ❓ = 미검토 (Phase2c 완료 후 체크 필요)
```

**집계 요약도 포함:**

```markdown
### 집계
- 미검토(❓): N건 / Phase2c 완료 M건
- 경고(⚠️): K건 — 해당 항목 있음
```

---

## 섹션 4 — CLAUDE.md 업데이트

`CLAUDE.md`의 `### 핵심 테이블 (요약)` 섹션에서 `tracker` 행 설명 업데이트:

> tracker 테이블: `spec_conflicts_checked`, `spec_ki_checked`, `spec_sp_checked`, `spec_column_checked` 컬럼 추가 (Phase 2 완료 시 기록)

---

## 파일 맵

| 액션 | 경로 |
|------|------|
| Create | `tools/db-migrate-002-spec-checks.sql` |
| Modify | `.claude/commands/migrate-asis/phase2c/instructions.md` (완료 조건에 spec 체크 스텝 추가) |
| Modify | `tools/db-render-views.sh` (progress-tracker.md에 Spec 체크 섹션 추가) |
| Modify | `CLAUDE.md` (tracker 설명 업데이트) |
| Regen  | `state/migration.dump.sql` |

---

## 활용 쿼리

```sql
-- Phase2c 완료했지만 spec 체크 미완료 목록
SELECT tobe_id, menu_name
FROM tracker
WHERE phase2c = '✅'
  AND (spec_conflicts_checked = '❓'
    OR spec_ki_checked        = '❓'
    OR spec_sp_checked        = '❓'
    OR spec_column_checked    = '❓')
ORDER BY completed_at DESC;

-- 전체 spec 체크 현황 집계
SELECT
  COUNT(*) FILTER (WHERE phase2c = '✅')                     AS phase2c_done,
  COUNT(*) FILTER (WHERE spec_conflicts_checked = '✅')      AS conflicts_ok,
  COUNT(*) FILTER (WHERE spec_conflicts_checked = '⚠️')     AS conflicts_warn,
  COUNT(*) FILTER (WHERE spec_conflicts_checked = '❓')      AS conflicts_unchecked,
  COUNT(*) FILTER (WHERE spec_ki_checked = '⚠️')            AS ki_warn,
  COUNT(*) FILTER (WHERE spec_sp_checked = '⏭')             AS sp_skip
FROM tracker;
```

---

## 검증 체크리스트

- [ ] `tracker` 테이블에 컬럼 4개 추가 확인 (`.schema tracker`)
- [ ] 기존 행 `❓` 기본값 확인
- [ ] `progress-tracker.md` Spec 체크 섹션 렌더링 확인
- [ ] `state/migration.dump.sql` 갱신 확인
