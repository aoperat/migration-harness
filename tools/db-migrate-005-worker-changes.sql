-- Migration 005: 생성 원본(baseline) ↔ 작업자 최종본 대조 기록
-- 실행: sqlite3 state/migration.db < tools/db-migrate-005-worker-changes.sql
-- 재실행: IF NOT EXISTS 사용 — 안전하게 재실행 가능
--
-- 목적:
--   migrate-asis 가 만든 산출물(코드 6파일·SP·참조 테이블 구조)을 생성 직후 스냅샷(state/baselines/)으로 남기고,
--   작업자가 손으로 고쳐 TOBE 저장소에 push 한 최종본·DB 의 현재 SP/테이블과 대조해
--   "무엇을 어떻게 고쳤는지" 를 기록한다 → 반복 수정 유형을 KI/GC 후보로 올려 마이그레이션 지침을 개선.
--
-- 도구: tools/baseline-capture.py (스냅샷) · tools/worker-diff.py (대조) · tools/tobe-sync.ps1 (받기 전용 동기화)

-- 생성 원본 목록 (내용은 state/baselines/{tobe_id}/ 파일, git 추적)
CREATE TABLE IF NOT EXISTS gen_baselines (
    tobe_id       TEXT NOT NULL,            -- VFE003_01 (서브페이지는 각자)
    obj_type      TEXT NOT NULL,            -- file / sp / table
    obj_name      TEXT NOT NULL,            -- file: TOBE 상대경로 / sp: SP 이름 / table: 테이블 이름
    source        TEXT NOT NULL,            -- generated(생성 직후) / zip(익스포트 ZIP, TS 헤더 상세부 제거됨) / first-commit(작업자 첫 커밋 — 하한값)
    source_ref    TEXT,                     -- zip 경로 / 커밋 sha / 캡처 당시 DB modify_date
    sha1          TEXT,                     -- 정규화(LF) 내용 sha1
    captured_at   TEXT NOT NULL,
    PRIMARY KEY (tobe_id, obj_type, obj_name)
);
CREATE INDEX IF NOT EXISTS idx_gen_baselines_tobe ON gen_baselines(tobe_id);

-- 대조 결과 (worker-diff.py 가 실행마다 UPSERT)
CREATE TABLE IF NOT EXISTS worker_changes (
    tobe_id         TEXT NOT NULL,
    obj_type        TEXT NOT NULL,          -- file / sp / table
    obj_name        TEXT NOT NULL,
    change_kind     TEXT NOT NULL,          -- unchanged / whitespace / modified / moved / deleted / not-pushed / added-ref
    added_lines     INTEGER,                -- 원본 → 최종 (공백 무시)
    removed_lines   INTEGER,
    pre_added       INTEGER,                -- 원본 → 작업자 첫 커밋 (커밋 전 손수정) — file 만
    pre_removed     INTEGER,
    detail          TEXT,                   -- table: 컬럼 변경 요약 / moved: 새 경로 / sp: 헤더 수정이력
    baseline_source TEXT,                   -- gen_baselines.source 복사 (first-commit 이면 하한값)
    current_ref     TEXT,                   -- file: 비교한 커밋 sha / sp·table: DB modify_date
    authors         TEXT,                   -- JSON 배열 (git 작성자 / SP 헤더 수정자)
    commits         TEXT,                   -- JSON 배열 ["sha|작성자|날짜|제목"]
    diff_path       TEXT,                   -- state/worker-diffs/{tobe_id}/... (gitignore, 재생성 가능)
    category        TEXT,                   -- 수정 유형 (분류 단계에서 채움 — JSON 배열)
    category_note   TEXT,
    analyzed_at     TEXT NOT NULL,
    PRIMARY KEY (tobe_id, obj_type, obj_name)
);
CREATE INDEX IF NOT EXISTS idx_worker_changes_kind ON worker_changes(change_kind);

INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_005', datetime('now'));
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('schema_version', '1.5.0');
