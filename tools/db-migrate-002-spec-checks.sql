-- Migration 002: tracker spec 체크 컬럼 추가
-- 실행: sqlite3 state/migration.db < tools/db-migrate-002-spec-checks.sql
-- 의존성: tracker 테이블이 이미 존재해야 함 (db-init.sh로 초기화된 state/migration.db)
-- 주의: 일회성 마이그레이션 — 컬럼이 이미 존재하는 DB에는 재실행 불가
-- Fresh install: state/migration.schema.sql의 CREATE TABLE에 이미 포함됨

ALTER TABLE tracker ADD COLUMN spec_conflicts_checked TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_ki_checked        TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_sp_checked        TEXT NOT NULL DEFAULT '❓';
ALTER TABLE tracker ADD COLUMN spec_column_checked    TEXT NOT NULL DEFAULT '❓';

-- schema_meta 버전 갱신
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_002', datetime('now'));
