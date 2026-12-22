-- Migration 001: guideline_conflicts + sp_migration_patterns 추가
-- 실행: sqlite3 state/migration.db < tools/db-migrate-001-conflicts-patterns.sql
-- 의존성: schema_meta 테이블이 이미 존재해야 함 (state/migration.db 기존 스키마)
-- 주의: 빈 DB(sqlite3 :memory:)에서는 schema_meta 테이블이 없어 마지막 INSERT 실패함

CREATE TABLE IF NOT EXISTS guideline_conflicts (
    conflict_id   TEXT PRIMARY KEY,   -- C1 ~ C15
    severity      TEXT NOT NULL CHECK(severity IN ('CRITICAL','MAJOR','MINOR')),
    title         TEXT NOT NULL,
    area          TEXT,               -- sp / frontend / spec
    file_a        TEXT,               -- 첫번째 충돌 파일 (경로)
    location_a    TEXT,               -- 라인 정보
    rule_a        TEXT,               -- 첫번째 규칙 내용
    file_b        TEXT,
    location_b    TEXT,
    rule_b        TEXT,
    evidence      TEXT,               -- TOBE 코드 분석 근거 (자유 텍스트)
    recommended   TEXT,               -- 권장 정답
    resolution    TEXT CHECK(resolution IN ('immediate','policy_needed','db_needed','pending')),
    status        TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','resolved','wont_fix')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_gc_severity   ON guideline_conflicts(severity);
CREATE INDEX IF NOT EXISTS idx_gc_resolution ON guideline_conflicts(resolution);
CREATE INDEX IF NOT EXISTS idx_gc_status     ON guideline_conflicts(status);

CREATE TRIGGER IF NOT EXISTS tr_gc_updated_at
AFTER UPDATE ON guideline_conflicts
FOR EACH ROW
BEGIN
    UPDATE guideline_conflicts SET updated_at = datetime('now') WHERE conflict_id = NEW.conflict_id;
END;

CREATE TABLE IF NOT EXISTS sp_migration_patterns (
    pattern_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    category      TEXT NOT NULL CHECK(category IN ('naming','parameter','case_format')),
    subcategory   TEXT,               -- prefix / verb / separation / ...
    pattern_name  TEXT NOT NULL,
    asis_pattern  TEXT,
    tobe_pattern  TEXT,
    example_asis  TEXT,
    example_tobe  TEXT,
    priority      INTEGER NOT NULL DEFAULT 0,
    notes         TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_smp_category ON sp_migration_patterns(category);

-- schema_meta 버전 갱신
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_001', datetime('now'));
