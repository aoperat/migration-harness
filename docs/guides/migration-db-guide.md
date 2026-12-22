# state/migration.db 가이드 보고서

> 작성일: 2026-05-18
> 작성자: user07
> 대상 DB: `state/migration.db` (SQLite 3.x, WAL 모드)
> 스키마 버전: 1.0.0 (initialized_at: 2026-05-15 12:56:44)
> 관련 문서: `docs/archive/sqlite-migration/sqlite-migration-plan.md`, `docs/archive/sqlite-migration/sqlite-migration-rollback.md`, `.claude/commands/migrate-asis/refs/db-access.md`

---

## 1. 한눈에 보는 요약

| 항목 | 값 |
|---|---|
| 파일 경로 | `state/migration.db` (gitignore — 바이너리 미추적) |
| git 추적 텍스트 | `state/migration.dump.sql` (`.dump` 결과) |
| 스키마 정의 | `state/migration.schema.sql` |
| DB 엔진 | SQLite 3.x (단일 파일, 의존성 0) |
| 접근 방식 | `sqlite3` CLI 또는 Python `sqlite3` 모듈 |
| 동시성 | `PRAGMA journal_mode = WAL` |
| 운용 테이블 | 6종 (tracker / known_issues / column_map / popup_registry / popup_asis_mapping / view_templates) |
| 예약 테이블 | 3종 (metrics / fix_logs / playwright_runs — 후속 확장용, 현재 비어 있음) |
| 무결성 검사 | `PRAGMA integrity_check` → `ok` |

---

## 2. 도입 배경과 목적

마이그레이션 워크플로의 **반복 참조 데이터를 SQLite 단일 DB로 통합**해 다음을 달성한다:

1. **토큰 절감** — 매 마이그레이션마다 progress-tracker.md (수 KB) 전체를 Read/Edit 하던 비용을 SQL UPDATE 한 줄로 대체.
2. **컬럼 추가·통계의 유연성** — `ALTER TABLE` 한 줄로 신규 컬럼 추가, 서브모듈별 진행률 등 통계 쿼리 즉시 가능.
3. **동시 작업 안정성** — 병렬 마이그레이션 시 Markdown 행 충돌 없이 WAL 모드로 안전한 INSERT/UPDATE.
4. **사람 가독성 유지** — Markdown view 4종을 `tools/db-render-views.sh`로 자동 생성. GitHub·git diff·PR 리뷰 호환성 보존.

설계 원칙은 **"DB = 진실의 원천 / Markdown = 자동 생성 view"** — 사람은 Markdown만 보고, AI 에이전트는 SQL로 데이터 조작.

---

## 3. 테이블 카탈로그

### 3.1 운용 테이블 (6종)

| 테이블 | 행 수(2026-05-18) | 용도 | 대체된 Markdown |
|---|---:|---|---|
| `tracker` | 68 | TOBE_ID별 Phase·빌드·Playwright·등록 진행 추적 | `specs/progress-tracker.md` |
| `known_issues` | 65 | 반복 오류 패턴 (KI-001 ~) | `refs/known-issues.md` |
| `column_map` | 63 | 한글↔영문 컬럼명 매핑 | `refs/column-naming-map.md` |
| `popup_registry` | 55 | TOBE 팝업 컴포넌트 카탈로그 | `refs/popup-registry.md` (§3~§5) |
| `popup_asis_mapping` | 19 | ASIS `.aspx` → TOBE 컴포넌트 매핑 | `refs/popup-registry.md` (§6) |
| `view_templates` | 5 | view의 정적 설명문 섹션 (자유형식 markdown) | `refs/popup-registry.md` (§1, §2, §7~§9) |

### 3.2 예약 테이블 (3종, 후속 확장)

| 테이블 | 용도 | 상태 |
|---|---|---|
| `metrics` | 마이그레이션 토큰·시간 측정 | 스키마만 정의, 데이터 없음 |
| `fix_logs` | 에러 패턴 + 수정 이력 누적 | 스키마만 정의, 데이터 없음 |
| `playwright_runs` | Step 7 결과 누적 (회귀 자동 감지) | 스키마만 정의, 데이터 없음 |

### 3.3 메타 테이블

| 테이블 | 용도 |
|---|---|
| `schema_meta` | 스키마 버전, 초기화 시각, 참고 문서 경로 |

---

## 4. 핵심 스키마 요약

### 4.1 `tracker` — 진행 현황

```sql
CREATE TABLE tracker (
    tobe_id           TEXT PRIMARY KEY,         -- SIB010, VJD034_01
    asis_id           TEXT NOT NULL,            -- BEO114U
    menu_name         TEXT,                     -- Phase 1이 채움
    completed_at      TEXT,                     -- Phase 3 종료 ISO 8601
    phase1, phase2a, phase2b, phase2c, phase3   TEXT DEFAULT '⏭',
    scan_pass, scan_fail, scan_total            INTEGER,
    build, playwright, register                 TEXT DEFAULT '⏭',
    notes             TEXT,
    submodule         TEXT GENERATED ALWAYS AS (SUBSTR(tobe_id, 1, 3)) VIRTUAL,
    created_at, updated_at  TEXT DEFAULT (datetime('now'))
);
```

- **상태 코드**: `✅ done` / `⚠️ warn` / `❌ fail` / `⏭ skip` / `❓ unknown`
- **인덱스**: `submodule`, `completed_at DESC`
- **트리거**: `updated_at` 자동 갱신
- **`submodule`**: VIRTUAL generated column — `tobe_id` 앞 3글자로 자동 계산

### 4.2 `known_issues` — 반복 오류 패턴

```sql
CREATE TABLE known_issues (
    ki_no             TEXT PRIMARY KEY,         -- KI-001, KI-045
    title             TEXT NOT NULL,
    category          TEXT,                     -- build / runtime / sp / ui / spec
    severity          TEXT,                     -- critical / high / low
    keywords          TEXT,                     -- 검색용 (공백 구분)
    symptom, root_cause, fix_summary, prevention_rule  TEXT,
    related_files     TEXT,                     -- JSON 배열
    examples          TEXT,                     -- JSON 배열 [{tobe_id, date}]
    status            TEXT DEFAULT 'active',
    created_at, updated_at  TEXT
);
```

- **검색 패턴**: `keywords LIKE '%DDLCommCdCtrl%'`
- **인덱스**: `category`, `severity`, `status`

### 4.3 `popup_registry` — 팝업 컴포넌트 (복합 PK)

```sql
CREATE TABLE popup_registry (
    tobe_component    TEXT NOT NULL,            -- SosogSearch
    tobe_app_code     TEXT NOT NULL,            -- system / GEFF/BUDG / SCFF/INTN / ECFF/CORP
    description, tobe_path, control_type        TEXT,
    search_params, return_fields                TEXT,  -- JSON 배열
    note              TEXT,
    PRIMARY KEY (tobe_component, tobe_app_code)
);
```

- **복합 PK 이유**: 동일 `tobe_component`가 서로 다른 `app_code`에 존재 가능 (`PopSearch`가 `system` / `GEFF/BUDG` 양쪽 존재).
- **`popup_asis_mapping`이 FK 참조**: ASIS .aspx 1건 → TOBE component 1건 (N:1).

### 4.4 `view_templates` — 자동생성 view 정적 섹션

```sql
CREATE TABLE view_templates (
    view_name         TEXT NOT NULL,   -- 'popup-registry' 등
    section_key       TEXT NOT NULL,   -- 'intro', '01_controls_overview' 등
    sort_order        INTEGER NOT NULL DEFAULT 0,
    content           TEXT NOT NULL,   -- markdown 원문
    PRIMARY KEY (view_name, section_key)
);
```

- popup-registry view 의 §1 컨트롤 설명, §2 선택 기준, §7 판단 절차, §8 코드 템플릿 등 표가 아닌 자유형식 섹션 저장.
- `render_view_template_section()` 함수가 `sort_order` 범위로 끼워 넣음.

---

## 5. 도구 카탈로그 (`tools/`)

### 5.1 초기화·복원

| 도구 | 용도 | 핵심 동작 |
|---|---|---|
| `db-init.sh` | 신규 DB 생성 | `sqlite3 migration.db < schema.sql`. `--force`/`--from-dump` 옵션 |
| `db-restore.sh` | dump.sql에서 복원 | 신규 PC clone 후 즉시 사용 가능 |
| `db-dump.sh` | DB → 텍스트 dump | `.dump` + 라운드트립 검증 (테이블 수 일치) |
| `db-backup.sh` | 시점별 백업 | `state/backups/migration-YYYYMMDD_HHMMSS.db`, 기본 7일 보관 |
| `db-verify.sh` | 무결성·동기화 검사 | `PRAGMA integrity_check` + view ↔ DB 차이 |

### 5.2 view 생성

| 도구 | 용도 |
|---|---|
| `db-render-views.sh` | DB → 4개 Markdown view 생성 |
| `db-render-views.sh --in-place` | 원본 위치에 덮어쓰기 (Step 7 종료 시) |
| `db-render-views.sh --diff` | `state/views/` 에 생성 후 원본과 diff |

### 5.3 데이터 이전 (Phase 2 완료, 1회용)

| 도구 | 용도 |
|---|---|
| `db-import-tracker.py` | progress-tracker.md → tracker |
| `db-import-known-issues.py` | known-issues.md → known_issues |
| `db-import-column-map.py` | column-naming-map.md → column_map |
| `db-import-popup-registry.py` | popup-registry.md → popup_registry + popup_asis_mapping |
| `db-import-view-templates.py` | popup-registry.md 의 정적 섹션 → view_templates |

> Python `sqlite3` 모듈 사용 — sqlite3 CLI 부재 시 폴백 가능.

---

## 6. 마이그레이션 워크플로 연계 (Phase 4)

| 시점 | 동작 | SQL 패턴 |
|---|---|---|
| Step 4.5 (Phase 3 종료) | tracker 행 추가 | `INSERT INTO tracker(...) ON CONFLICT(tobe_id) DO UPDATE SET ...` |
| Step 5 (빌드 완료) | 빌드 결과 기록 | `UPDATE tracker SET build='✅' WHERE tobe_id=?` |
| Step 6 (프로그램 등록) | 등록 결과 기록 | `UPDATE tracker SET register='✅ (기존+EE001U)' WHERE tobe_id=?` |
| Step 7 (Playwright 종료) | 검증 결과 + view 재생성 + dump 갱신 | `UPDATE ... && db-render-views.sh --in-place && db-dump.sh` |

**Phase 1·2·3 에이전트의 참조 패턴**:

| 이전 (Markdown Read) | 변경 (SQL SELECT) |
|---|---|
| `Read column-naming-map.md` | `SELECT english FROM column_map WHERE korean=?` |
| `Read popup-registry.md` + grep | `SELECT tobe_component FROM popup_asis_mapping WHERE asis_file=?` |
| `Read known-issues.md` + grep | `SELECT * FROM known_issues WHERE keywords LIKE ?` |

---

## 7. 사용 패턴 (자주 쓰는 쿼리)

### 7.1 조회

```bash
# 한글 컬럼 → 영문
sqlite3 state/migration.db \
  "SELECT english, dto_name, ts_name FROM column_map WHERE korean='학년도';"

# ASIS 팝업 → TOBE 컴포넌트
sqlite3 -separator '|' state/migration.db \
  "SELECT tobe_component, tobe_app_code, control_type
     FROM popup_asis_mapping
    WHERE asis_file='CPopSosogSearch.aspx';"

# KI 키워드 검색
sqlite3 -separator $'\t' state/migration.db \
  "SELECT ki_no, title FROM known_issues
    WHERE keywords LIKE '%DDLCommCdCtrl%' AND status='active'
    ORDER BY ki_no;"

# 서브모듈별 진행률 통계
sqlite3 -column -header state/migration.db "
  SELECT submodule,
         COUNT(*) AS total,
         SUM(CASE WHEN build='✅' THEN 1 ELSE 0 END) AS built,
         SUM(CASE WHEN playwright='✅' THEN 1 ELSE 0 END) AS verified
    FROM tracker
   GROUP BY submodule ORDER BY total DESC;"
```

### 7.2 갱신

```bash
# tracker UPSERT
sqlite3 state/migration.db <<SQL
INSERT INTO tracker (tobe_id, asis_id, menu_name, completed_at,
                     phase1, phase2a, phase2b, phase2c, phase3,
                     scan_pass, scan_fail, scan_total)
VALUES ('SIB010', 'BEO114U', '메뉴명', '2026-05-18T12:00:00',
        '✅', '✅', '✅', '✅', '✅', 34, 0, 34)
ON CONFLICT(tobe_id) DO UPDATE SET
    phase3       = excluded.phase3,
    scan_pass    = excluded.scan_pass,
    completed_at = excluded.completed_at;
SQL
```

### 7.3 신규 항목 추가 워크플로

```bash
# 1) DB INSERT
sqlite3 state/migration.db \
  "INSERT INTO known_issues(ki_no, title, fix_summary, keywords)
   VALUES('KI-067', '제목', '수정 요약', '검색 키워드');"

# 2) view 재생성
bash tools/db-render-views.sh --in-place

# 3) dump 갱신 + 커밋
bash tools/db-dump.sh
git add state/migration.dump.sql .claude/commands/migrate-asis/refs/known-issues.md
git commit -m "feat: KI-067 추가"
```

---

## 8. 사람·git 호환성 전략

```
┌───────────────────────────────────────────────────┐
│ 실시간 작업: AI 에이전트가 SQL INSERT/UPDATE     │
│                ↓                                   │
│ state/migration.db (gitignore, 바이너리)          │
│                ↓ Step 7 종료 시                    │
│ tools/db-render-views.sh --in-place               │
│                ↓                                   │
│   specs/progress-tracker.md                       │
│   refs/known-issues.md         (자동생성, git)   │
│   refs/column-naming-map.md    (자동생성, git)   │
│   refs/popup-registry.md       (자동생성, git)   │
│                ↓ 커밋 직전                         │
│ tools/db-dump.sh                                  │
│                ↓                                   │
│ state/migration.dump.sql (텍스트 diff, git)       │
└───────────────────────────────────────────────────┘
```

- **GitHub UI**: 사람은 Markdown view 4종을 그대로 본다 (UX 변화 없음)
- **git diff**: dump.sql + view Markdown 모두 텍스트 diff 가능
- **PR 리뷰**: dump.sql 변경을 SQL INSERT/UPDATE 라인으로 검토
- **DB 직접 편집 금지**: 항상 SQL 또는 도구 경유. Markdown view 직접 Edit 금지 (다음 재생성 시 덮어쓰임)

---

## 9. 안전망

### 9.1 다층 백업

| 계층 | 위치 | 갱신 주기 | 보관 |
|---|---|---|---|
| DB 본체 | `state/migration.db` | 실시간 | — (gitignore) |
| 시점 백업 | `state/backups/migration-*.db` | `db-backup.sh` 호출 시 | 기본 7일 |
| 텍스트 dump | `state/migration.dump.sql` | `db-dump.sh` 호출 시 | git 영구 |
| git 이력 | dump.sql 의 git log | 커밋마다 | 영구 |

### 9.2 무결성 검증

```bash
bash tools/db-verify.sh           # 전체 검사
bash tools/db-verify.sh --quick   # PRAGMA integrity_check 만
```

- `PRAGMA integrity_check` → `ok` 확인
- dump 라운드트립: dump → 임시 DB → 테이블 수 일치 확인
- view ↔ DB 동기화: `db-render-views.sh --diff` 로 차이 확인

### 9.3 롤백 시나리오 (`docs/archive/sqlite-migration/sqlite-migration-rollback.md` 참조)

| 증상 | 조치 |
|---|---|
| DB 손상 (integrity_check FAIL) | `db-restore.sh` (dump.sql 에서 복원) |
| 잘못된 UPDATE/DELETE | `state/backups/` 에서 시점 복원, 또는 git 이력에서 dump 복원 |
| view 깨짐 | `db-render-views.sh --in-place` |
| 스키마 변형 후 import 깨짐 | git checkout schema.sql + `db-init.sh --from-dump` |
| sqlite3 CLI 부재 | Python sqlite3 모듈 폴백, 또는 view Markdown 직접 참조 |
| 전면 롤백 | git revert (Phase 1~5 순서 역으로) |

---

## 10. 운영 시 주의사항

### 10.1 PRAGMA foreign_keys 동작

```bash
$ sqlite3 state/migration.db "PRAGMA foreign_keys;"
0
```

- 스키마 파일에는 `PRAGMA foreign_keys = ON` 이 있지만, SQLite의 PRAGMA는 **per-connection** — 매 연결마다 다시 설정해야 한다.
- `popup_asis_mapping` 의 FK 제약을 강제하려면 INSERT/UPDATE 직전 명시 필요:
  ```bash
  sqlite3 state/migration.db "PRAGMA foreign_keys=ON; INSERT INTO popup_asis_mapping ..."
  ```
- 현재 워크플로는 FK 위반이 발생할 만한 패턴이 없어 실질적 영향 없음. 단, 향후 스키마 확장 시 유의.

### 10.2 WAL 모드 파생 파일

- `state/migration.db-wal`, `state/migration.db-shm` 파일이 생성된다 (모두 gitignore).
- 복원·교체 시 WAL/SHM 파일도 함께 정리해야 일관성 유지:
  ```bash
  rm -f state/migration.db state/migration.db-wal state/migration.db-shm
  ```

### 10.3 Windows + Git Bash 환경 특이점

- `sqlite3 .backup` 명령은 Git Bash 경로 변환 문제로 실패할 수 있어 `db-backup.sh` 는 `cp` 사용.
- 한글 처리 시 stdout 인코딩(cp949 ↔ UTF-8) 충돌 가능 — heredoc 입력은 UTF-8 안정.
- Python sqlite3 모듈은 항상 동작 — CLI 문제 시 폴백.

### 10.4 정적 view 섹션 갱신

- `popup-registry.md` 의 §1, §2, §7, §8, §9 같은 표 외 자유형식 섹션은 `view_templates` 테이블에 저장됨.
- 해당 섹션 수정 시 Markdown 직접 Edit 금지 — `UPDATE view_templates SET content=...` 후 view 재생성.

---

## 11. 신규 PC 셋업 절차

```bash
# 1) repo clone 후
git clone <repo>
cd ACME.AI2026

# 2) DB 복원 (dump.sql 에서)
bash tools/db-init.sh --from-dump

# 3) 검증
bash tools/db-verify.sh

# 4) (선택) view 동기화 확인
bash tools/db-render-views.sh --diff
```

- `state/migration.db` 는 gitignore 되어 있어 clone 직후엔 존재하지 않는다.
- `state/migration.dump.sql` 만 git에 있으므로 `--from-dump` 로 재구성.

---

## 12. 향후 확장 로드맵

| 우선순위 | 항목 | 효과 |
|---|---|---|
| 1 | `metrics` 활성화 — Step 시작/종료 시 토큰·시간 자동 기록 | 워크플로 최적화 근거 |
| 2 | `fix_logs` 통합 — Step 5/6/7 에러 발생 시 자동 기록 + 관련 KI 링크 | 동일 오류 재발 시 즉시 답 |
| 3 | `playwright_runs` — Step 7 결과 누적 | 회귀 자동 감지 |
| 4 | FTS5 가상 테이블 — known-issues 전문 검색 | 키워드 검색 정확도↑ |
| 5 | SQLite MCP 서버 도입 | 명령 빈도 ↑ 시 검토 |
| 6 | `spec_meta` 추출 — SPEC 핵심 메타 구조화 | Phase 2 자연어 파싱 부담 감소 |

---

## 13. 참고 문서

| 문서 | 내용 |
|---|---|
| `docs/archive/sqlite-migration/sqlite-migration-plan.md` | 도입 계획 전문 (Phase 1~6 일정·위험·성공 기준) |
| `docs/archive/sqlite-migration/sqlite-migration-rollback.md` | 롤백·복구 절차 상세 |
| `docs/archive/sqlite-migration/sqlite-migration-test-plan.md` | 통합 테스트 계획 |
| `docs/archive/sqlite-migration/progress-tracker-sqlite-migration-proposal.md` | 도입 제안 보고서 (토큰 비용 분석) |
| `.claude/commands/migrate-asis/refs/db-access.md` | AI 에이전트용 SQL 쿼리 패턴 모음 |
| `state/migration.schema.sql` | 스키마 정의 (단일 소스) |

---

## 14. 결론

`state/migration.db` 는 ACME.AI2026 마이그레이션 워크플로의 **참조 데이터 통합 백본**이다.

- **AI 에이전트**: SQL INSERT/UPDATE/SELECT 로 직접 조작
- **사람**: 자동 생성 Markdown view 4종을 그대로 사용 (GitHub UI 변화 없음)
- **git**: dump.sql 텍스트 형태로 PR 리뷰·이력 추적
- **안전망**: dump.sql + 시점 백업 + view 자동 재생성 + 롤백 절차 문서화

토큰 절감 -94% (tracker 기준), 컬럼 추가 시간 -97% 의 효과를 목표로 도입되었으며, Phase 1~5 완료 상태로 master 머지 대기 중이다.
