CREATE TABLE tracker (
    tobe_id           TEXT PRIMARY KEY,         -- SIB010, VJD034_01
    asis_id           TEXT NOT NULL,            -- BEO114U
    menu_name         TEXT,                     -- 메뉴명 (Phase 1이 채움)
    completed_at      TEXT,                     -- Phase 3 종료 ISO 8601

    -- Phase 진행 (코드: ✅ done / ⚠️ warn / ❌ fail / ⏭ skip / ❓ unknown)
    phase1            TEXT NOT NULL DEFAULT '⏭',
    phase2a           TEXT NOT NULL DEFAULT '⏭',
    phase2b           TEXT NOT NULL DEFAULT '⏭',
    phase2c           TEXT NOT NULL DEFAULT '⏭',
    phase3            TEXT NOT NULL DEFAULT '⏭',

    -- Scan (Step 3.4 결과 — phase3/scan.sh)
    scan_pass         INTEGER,
    scan_fail         INTEGER,
    scan_total        INTEGER,

    -- 후속 단계
    build             TEXT NOT NULL DEFAULT '⏭',
    playwright        TEXT NOT NULL DEFAULT '⏭',
    register          TEXT NOT NULL DEFAULT '⏭',

    -- 부가
    notes             TEXT,
    submodule         TEXT GENERATED ALWAYS AS (SUBSTR(tobe_id, 1, 3)) VIRTUAL,

    -- 감사
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
, spec_conflicts_checked TEXT NOT NULL DEFAULT '❓', spec_ki_checked        TEXT NOT NULL DEFAULT '❓', spec_sp_checked        TEXT NOT NULL DEFAULT '❓', spec_column_checked    TEXT NOT NULL DEFAULT '❓', exec_path TEXT NOT NULL DEFAULT 'core');
CREATE INDEX idx_tracker_submodule ON tracker(submodule);
CREATE INDEX idx_tracker_completed ON tracker(completed_at DESC);
CREATE TRIGGER tr_tracker_updated_at
AFTER UPDATE ON tracker
FOR EACH ROW
BEGIN
    UPDATE tracker SET updated_at = datetime('now') WHERE tobe_id = NEW.tobe_id;
END;
CREATE TABLE known_issues (
    ki_no             TEXT PRIMARY KEY,         -- KI-001, KI-045
    title             TEXT NOT NULL,            -- 짧은 제목
    category          TEXT,                     -- build / runtime / sp / ui / spec
    severity          TEXT,                     -- critical / high / low
    keywords          TEXT,                     -- 검색용 (공백 구분 키워드)
    symptom           TEXT,                     -- 증상 (자연어)
    root_cause        TEXT,                     -- 원인 분석
    fix_summary       TEXT,                     -- 수정 요약
    prevention_rule   TEXT,                     -- 예방 규칙
    related_files     TEXT,                     -- 관련 파일/규칙 (JSON 배열)
    examples          TEXT,                     -- 발견 사례 (JSON 배열)
    status            TEXT NOT NULL DEFAULT 'active',  -- active / deprecated
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_ki_category ON known_issues(category);
CREATE INDEX idx_ki_severity ON known_issues(severity);
CREATE INDEX idx_ki_status    ON known_issues(status);
CREATE TRIGGER tr_ki_updated_at
AFTER UPDATE ON known_issues
FOR EACH ROW
BEGIN
    UPDATE known_issues SET updated_at = datetime('now') WHERE ki_no = NEW.ki_no;
END;
CREATE TABLE column_map (
    korean            TEXT PRIMARY KEY,         -- 학년도
    english           TEXT NOT NULL,            -- yy
    dto_name          TEXT,                     -- Yy (PascalCase)
    ts_name           TEXT,                     -- yy (camelCase)
    category          TEXT,                     -- common / scff / geff / ecff / etc
    note              TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_colmap_english  ON column_map(english);
CREATE INDEX idx_colmap_category ON column_map(category);
CREATE TABLE popup_registry (
    tobe_component    TEXT NOT NULL,            -- SosogSearch
    tobe_app_code     TEXT NOT NULL,            -- system / GEFF/BUDG / SCFF/INTN / ECFF/CORP
    description       TEXT,                     -- 화면명 (소속/부서 검색)
    tobe_path         TEXT,                     -- apps/system/src/pages/common/pop/
    control_type      TEXT,                     -- CommPopCtrl / ButtonModal / DynamicModal
    search_params     TEXT,                     -- JSON 배열 (수신 키 목록)
    return_fields     TEXT,                     -- JSON 배열 (반환 필드)
    note              TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (tobe_component, tobe_app_code)
);
CREATE INDEX idx_popup_tobe_app_code  ON popup_registry(tobe_app_code);
CREATE TRIGGER tr_popup_updated_at
AFTER UPDATE ON popup_registry
FOR EACH ROW
BEGIN
    UPDATE popup_registry SET updated_at = datetime('now')
    WHERE tobe_component = NEW.tobe_component AND tobe_app_code = NEW.tobe_app_code;
END;
CREATE TABLE popup_asis_mapping (
    asis_file         TEXT PRIMARY KEY,         -- CPopSosogSearch.aspx
    asis_path         TEXT,                     -- COFF/CCOMM/
    tobe_component    TEXT NOT NULL,            -- SosogSearch
    tobe_app_code     TEXT NOT NULL,            -- system / GEFF/BUDG / ...
    control_type      TEXT,                     -- CommPopCtrl / ButtonModal / DynamicModal
    note              TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (tobe_component, tobe_app_code)
        REFERENCES popup_registry(tobe_component, tobe_app_code)
        ON UPDATE CASCADE
        ON DELETE SET NULL
);
CREATE INDEX idx_asis_map_tobe ON popup_asis_mapping(tobe_component, tobe_app_code);
CREATE TABLE metrics (
    metric_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tobe_id           TEXT,
    phase             TEXT,                     -- phase1 / 2a / 2b / 2c / 3 / step5 / 6 / 7
    started_at        TEXT,
    ended_at          TEXT,
    duration_seconds  INTEGER,
    tokens_input      INTEGER,
    tokens_output     INTEGER,
    retry_count       INTEGER NOT NULL DEFAULT 0,
    error_log         TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_metrics_tobe  ON metrics(tobe_id);
CREATE INDEX idx_metrics_phase ON metrics(phase);
CREATE TABLE fix_logs (
    fix_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tobe_id           TEXT,
    phase             TEXT,
    error_message     TEXT,
    fix_summary       TEXT,
    related_ki        TEXT,                     -- KI-XXX
    fixed_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_fix_tobe       ON fix_logs(tobe_id);
CREATE INDEX idx_fix_related_ki ON fix_logs(related_ki);
CREATE TABLE playwright_runs (
    run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tobe_id           TEXT,
    test_name         TEXT,
    result            TEXT,                     -- pass / fail / skip
    screenshot_path   TEXT,
    error_log         TEXT,
    run_at            TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_pw_tobe   ON playwright_runs(tobe_id);
CREATE INDEX idx_pw_result ON playwright_runs(result);
CREATE TABLE view_templates (
    view_name         TEXT NOT NULL,            -- 'popup-registry', 'column-naming-map', 'progress-tracker'
    section_key       TEXT NOT NULL,            -- 'intro', '01_controls_overview' 등
    sort_order        INTEGER NOT NULL DEFAULT 0,
    content           TEXT NOT NULL,            -- markdown 원문
    note              TEXT,                     -- 운영용 메모
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (view_name, section_key)
);
CREATE INDEX idx_view_tpl_order ON view_templates(view_name, sort_order);
CREATE TRIGGER tr_view_tpl_updated_at
AFTER UPDATE ON view_templates
FOR EACH ROW
BEGIN
    UPDATE view_templates SET updated_at = datetime('now')
    WHERE view_name = NEW.view_name AND section_key = NEW.section_key;
END;
CREATE TABLE schema_meta (
    key               TEXT PRIMARY KEY,
    value             TEXT NOT NULL
);
CREATE TABLE page_sp_mapping (
    tobe_id           TEXT NOT NULL,
    sp_role           TEXT NOT NULL,
    sp_name           TEXT NOT NULL,
    db_name           TEXT NOT NULL DEFAULT 'appdb1',
    call_type         TEXT,
    repository_file   TEXT,
    method_name       TEXT,
    cache_file        TEXT,
    last_cached_at    TEXT,
    note              TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (tobe_id, sp_role),
    FOREIGN KEY (tobe_id) REFERENCES tracker(tobe_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
);
CREATE INDEX idx_page_sp_tobe ON page_sp_mapping(tobe_id);
CREATE INDEX idx_page_sp_name ON page_sp_mapping(sp_name);
CREATE TRIGGER tr_page_sp_updated_at
AFTER UPDATE ON page_sp_mapping
FOR EACH ROW
BEGIN
    UPDATE page_sp_mapping SET updated_at = datetime('now')
    WHERE tobe_id = NEW.tobe_id AND sp_role = NEW.sp_role;
END;
CREATE TABLE page_table_mapping (
    tobe_id           TEXT NOT NULL,
    table_name        TEXT NOT NULL,
    access_type       TEXT,
    via_sp_roles      TEXT,
    note              TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (tobe_id, table_name),
    FOREIGN KEY (tobe_id) REFERENCES tracker(tobe_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
);
CREATE INDEX idx_page_table_tobe ON page_table_mapping(tobe_id);
CREATE TABLE guideline_conflicts (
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
CREATE INDEX idx_gc_severity   ON guideline_conflicts(severity);
CREATE INDEX idx_gc_resolution ON guideline_conflicts(resolution);
CREATE INDEX idx_gc_status     ON guideline_conflicts(status);
CREATE TRIGGER tr_gc_updated_at
AFTER UPDATE ON guideline_conflicts
FOR EACH ROW
BEGIN
    UPDATE guideline_conflicts SET updated_at = datetime('now') WHERE conflict_id = NEW.conflict_id;
END;
CREATE TABLE sp_migration_patterns (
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
CREATE INDEX idx_smp_category ON sp_migration_patterns(category);
CREATE TABLE guideline_changes (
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
CREATE INDEX idx_gc_category ON guideline_changes(category);
CREATE INDEX idx_gc_applied  ON guideline_changes(applied_from DESC);
CREATE INDEX idx_gc_retrofit ON guideline_changes(retrofit_needed);
CREATE TABLE gen_baselines (
    tobe_id       TEXT NOT NULL,            -- VFE003_01 (서브페이지는 각자)
    obj_type      TEXT NOT NULL,            -- file / sp / table
    obj_name      TEXT NOT NULL,            -- file: TOBE 상대경로 / sp: SP 이름 / table: 테이블 이름
    source        TEXT NOT NULL,            -- generated(생성 직후) / zip(익스포트 ZIP, TS 헤더 상세부 제거됨) / first-commit(작업자 첫 커밋 — 하한값)
    source_ref    TEXT,                     -- zip 경로 / 커밋 sha / 캡처 당시 DB modify_date
    sha1          TEXT,                     -- 정규화(LF) 내용 sha1
    captured_at   TEXT NOT NULL,
    PRIMARY KEY (tobe_id, obj_type, obj_name)
);
CREATE INDEX idx_gen_baselines_tobe ON gen_baselines(tobe_id);
CREATE TABLE worker_changes (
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
CREATE INDEX idx_worker_changes_kind ON worker_changes(change_kind);
CREATE TRIGGER tr_tracker_exec_path_chk
BEFORE UPDATE OF exec_path ON tracker
WHEN NEW.exec_path NOT IN ('prose','core','langgraph')
BEGIN SELECT RAISE(ABORT, 'exec_path must be prose|core|langgraph'); END;
CREATE TRIGGER tr_tracker_exec_path_chk_ins
BEFORE INSERT ON tracker
WHEN NEW.exec_path NOT IN ('prose','core','langgraph')
BEGIN SELECT RAISE(ABORT, 'exec_path must be prose|core|langgraph'); END;
