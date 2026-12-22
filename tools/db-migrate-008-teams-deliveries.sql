-- 008: Teams 요청·회신 장부. 마이그레이션 요청 메시지(남이 보낸, 페이지 ID 포함)와
--      내가 보낸 산출물 회신(첨부 ZIP)을 남겨, 이미 보낸 페이지를 다시 보내는 실수를 막는다(2026-11-10).
--      Teams 채팅 이력이 정본이다 — tools/teams/deliveries.py sync 가 이력을 읽어 채우고,
--      send-file.py 는 전송 전에 sync + 중복 검사, 전송 후 기록한다.
CREATE TABLE IF NOT EXISTS teams_requests (
    chat_id       TEXT NOT NULL,
    message_id    TEXT NOT NULL,                    -- 요청 메시지 id
    tobe_id       TEXT NOT NULL,                    -- 본문에 든 페이지 ID (한 메시지에 여러 개면 여러 행)
    requester     TEXT,
    requested_at  TEXT,                             -- 메시지 createdDateTime (UTC ISO)
    preview       TEXT,
    status        TEXT NOT NULL DEFAULT 'open',     -- open / ignored (요청이 아닌 언급) / cancelled
    note          TEXT,
    synced_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (chat_id, message_id, tobe_id)
);
CREATE INDEX IF NOT EXISTS idx_treq_id ON teams_requests(tobe_id);

CREATE TABLE IF NOT EXISTS teams_deliveries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id          TEXT NOT NULL,
    sent_message_id  TEXT NOT NULL,                 -- 내가 보낸 메시지 id (수동 기록은 'manual:…')
    tobe_id          TEXT NOT NULL,                 -- 보낸 페이지 ID
    exact            INTEGER NOT NULL DEFAULT 1,    -- 1 = ZIP 안 파일로 확인한 ID, 0 = ZIP 이름만 보고 기록(서브페이지 포함 여부 모름)
    file_name        TEXT,                          -- 첨부 ZIP 이름
    reply_to_id      TEXT,                          -- 답장한 요청 메시지 id
    sent_at          TEXT,                          -- UTC ISO
    source           TEXT NOT NULL,                 -- send-file / sync / manual
    note             TEXT,
    recorded_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (chat_id, sent_message_id, tobe_id)
);
CREATE INDEX IF NOT EXISTS idx_tdel_id ON teams_deliveries(tobe_id);
