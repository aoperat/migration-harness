-- 009: 익스포트 체크리스트 (GC-071). 페이지별 점검 결과를 "도구가 실행해서" 기록하고,
--      export-migration.ps1 이 이 표를 읽어 미완료가 있으면 ZIP 을 만들지 않는다.
--      자동 항목은 점검 당시 파일 해시를 함께 남겨, 이후 파일이 바뀌면 STALE(재점검 필요)로 본다.
CREATE TABLE IF NOT EXISTS export_checks (
    tobe_id      TEXT NOT NULL,
    check_id     TEXT NOT NULL,                      -- pipeline / scan / cs_compile / tsc / reach / sp_notes / baseline / human:*
    kind         TEXT NOT NULL,                      -- auto(도구 실행 결과) / human(사람 승인)
    status       TEXT NOT NULL,                      -- PASS / WARN / NA / FAIL / PENDING / OVERRIDE / APPROVED
    detail       TEXT,                               -- 도구 요약줄·실패 사유
    files_hash   TEXT,                               -- 점검 당시 페이지 파일 해시 (NULL = 파일과 무관한 항목)
    label        TEXT,                               -- human 항목 설명
    reason       TEXT,                               -- OVERRIDE/APPROVED 사유 (누가 왜 통과시켰나)
    checked_at   TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reported_at  TEXT,                               -- OVERRIDE 사유를 수령팀 메시지에 알린 시각
    PRIMARY KEY (tobe_id, check_id)
);
