-- Migration 004: 마이그레이션 지침 개선이력 테이블 (GC-XXX)
-- 실행: sqlite3 state/migration.db < tools/db-migrate-004-guideline-changes.sql
-- 의존성: schema_meta 테이블 존재 (db-init.sh로 초기화된 state/migration.db)
-- 재실행: IF NOT EXISTS 사용 — 안전하게 재실행 가능
--
-- 목적:
--   migrate-asis 지침(refs/*.md, phase*/, scan.sh)을 개선할 때마다
--   "무엇을 왜 어떻게 고쳤는지" + "언제부터 적용" + "기존 페이지 소급 필요 여부"를 기록.
--   → view: .claude/commands/migrate-asis/CHANGELOG.md (db-render-views.sh가 자동 생성)
--
-- known_issues(KI-XXX)와의 차이:
--   KI  = 반복되는 "오류 패턴" 자체 (증상·원인·예방규칙)
--   GC  = 그 오류를 막기 위해 "지침을 어떻게 바꿨는지" (변경 이력·적용 시점·강제 수단)
--   하나의 KI가 여러 GC를 낳을 수 있고, related_ki로 연결한다.

CREATE TABLE IF NOT EXISTS guideline_changes (
    chg_no            TEXT PRIMARY KEY,         -- GC-001, GC-002
    title             TEXT NOT NULL,            -- 짧은 제목 (예: SP 기능어 5종 강제)
    category          TEXT,                     -- sp / ui / spec / backend / process
    trigger_src       TEXT,                     -- 계기 (예: 수령팀 피드백 2026-08-07, KI-078, 내부발견)

    problem           TEXT,                     -- 개선 전 무엇이 문제였나 (실제 위반 사례 포함)
    change_summary    TEXT,                     -- 어떻게 고쳤나 (규칙 문장·조항 번호)
    files_changed     TEXT,                     -- 수정한 지침 파일 (JSON 배열)

    -- 강제 수단: 이 규칙이 실제로 지켜지도록 하는 장치
    --   auto-scan    = phase3/scan.sh가 정적 검출 (사람 개입 불필요)
    --   agent-check  = 검증 에이전트가 맥락 판단 (component-standard-checker 등)
    --   doc-only     = 문서 규칙만 (강제 수단 없음 — 재발 가능)
    enforcement       TEXT NOT NULL DEFAULT 'doc-only',
    scan_rule         TEXT,                     -- scan.sh에 추가한 검사 라벨 (enforcement=auto-scan일 때)
    verification      TEXT,                     -- 규칙 검증 방법·결과 (합성 파일 양성/음성 테스트)

    -- 소급(retrofit) 추적 — 대상 페이지 목록은 저장하지 않는다.
    -- tracker.completed_at < applied_from 조건으로 그때그때 추출 (view가 자동 계산)
    retrofit_needed   INTEGER NOT NULL DEFAULT 0,   -- 0=신규만 적용 / 1=기존 완료 페이지도 재점검 필요
    retrofit_scope    TEXT,                     -- 소급 범위 한정 조건 (예: 출력 버튼이 있는 페이지만)

    applied_from      TEXT NOT NULL,            -- YYYY-MM-DD — 이 날짜 이후 신규부터 적용
    related_ki        TEXT,                     -- 연관 KI-XXX (쉼표 구분)
    status            TEXT NOT NULL DEFAULT 'active',  -- active / superseded
    superseded_by     TEXT,                     -- 이 규칙을 대체한 GC-XXX

    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_gc_category ON guideline_changes(category);
CREATE INDEX IF NOT EXISTS idx_gc_applied  ON guideline_changes(applied_from DESC);
CREATE INDEX IF NOT EXISTS idx_gc_retrofit ON guideline_changes(retrofit_needed);
CREATE INDEX IF NOT EXISTS idx_gc_status   ON guideline_changes(status);

CREATE TRIGGER IF NOT EXISTS tr_gc_updated_at
AFTER UPDATE ON guideline_changes
FOR EACH ROW
BEGIN
    UPDATE guideline_changes SET updated_at = datetime('now') WHERE chg_no = NEW.chg_no;
END;

-- schema_meta 버전 갱신
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_004', datetime('now'));
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('schema_version', '1.4.0');
