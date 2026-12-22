-- 007: 보호 SP 수정본 메모 (GC-063). 정답지·재사용 SP 에 결함이 있어 `{원본}_수정본` 을 만들었을 때
--      원본↔수정본↔사유를 남기고, 수령팀 메시지 전송 시 알린 뒤 reported_at 을 채운다.
CREATE TABLE IF NOT EXISTS sp_revisions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tobe_id      TEXT NOT NULL,                      -- 수정본을 호출하는 페이지
    original_sp  TEXT NOT NULL,                      -- 보호 SP (정답지·재사용) 이름
    revised_sp   TEXT NOT NULL,                      -- 신규 생성한 수정본 이름 ({원본}_수정본 권장; 구 _NN 사본도 기록)
    reason       TEXT,                               -- 원본 결함·수정 사유 (한 줄)
    created_at   TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reported_at  TEXT,                               -- 수령팀에 알린 시각 (NULL = 미보고)
    reported_via TEXT,                               -- teams / manual / …
    UNIQUE (tobe_id, revised_sp)
);
CREATE INDEX IF NOT EXISTS idx_sp_rev_pending ON sp_revisions(reported_at);
