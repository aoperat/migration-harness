-- 006: 실행 경로 구분 (스펙 §2.3). 기존 행은 core, 산문 기간(07-28 이전 완료)은 prose.
ALTER TABLE tracker ADD COLUMN exec_path TEXT NOT NULL DEFAULT 'core';
UPDATE tracker SET exec_path = 'prose' WHERE completed_at IS NOT NULL AND completed_at < '2026-07-28';
CREATE TRIGGER IF NOT EXISTS tr_tracker_exec_path_chk
BEFORE UPDATE OF exec_path ON tracker
WHEN NEW.exec_path NOT IN ('prose','core','langgraph')
BEGIN SELECT RAISE(ABORT, 'exec_path must be prose|core|langgraph'); END;
CREATE TRIGGER IF NOT EXISTS tr_tracker_exec_path_chk_ins
BEFORE INSERT ON tracker
WHEN NEW.exec_path NOT IN ('prose','core','langgraph')
BEGIN SELECT RAISE(ABORT, 'exec_path must be prose|core|langgraph'); END;
