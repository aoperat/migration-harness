# getmsg — DB 메시지 맵 업데이트

`appdb1.appdb1.차세대_부속_시스템관리_기타관리_메세지언어관리_조회` 프로시저를 실행해
`migrate-asis/refs/getmsg-map.json`을 최신 DB 상태로 갱신한다.

---

## 실행 순서

### 1단계 — DB 조회 (MCP appdb)

MCP 도구(appdb)를 사용해 아래 프로시저를 실행한다.

- 프로시저: `appdb1.appdb1.차세대_부속_시스템관리_기타관리_메세지언어관리_조회`
  - **스키마 주의**: DB명(`appdb1`) + 스키마명(`appdb1`) 모두 명시해야 한다 (3-part name)
- SQL:
  ```sql
  EXEC appdb1.appdb1.차세대_부속_시스템관리_기타관리_메세지언어관리_조회
    @app_cd = 'H', @search_msg_id = '', @search_msg = '', @search_lang_cd = ''
  ```
- 파라미터:
  - `app_cd`: `H`
  - `search_msg_id`: `` (빈문자열)
  - `search_msg`: `` (빈문자열)
  - `search_lang_cd`: `` (빈문자열)

결과를 `msg_id` 오름차순으로 수집한다.

**프로시저가 0건을 반환하면** — 프로시저 오류 가능성이 있으므로 아래 테이블 직접 조회로 대체한다:

```sql
SELECT msg_id, msg
FROM appdb1.appdb1.taa096m
WHERE app_cd = 'H' AND lang_cd = 'ko'
ORDER BY msg_id
```

### 2단계 — 기존 파일 읽기

`Read` tool로 현재 `getmsg-map.json`을 읽어 `_meta` 정보를 확인한다.

경로: `{WORKSPACE_ROOT}\.claude\commands\migrate-asis\refs\getmsg-map.json`

### 3단계 — 변경 감지

DB 결과와 기존 JSON의 `messages` 를 비교한다.

| 상태 | 처리 |
|------|------|
| 신규 msg_id | `messages`에 추가, 변경 목록에 기록 |
| 텍스트 변경된 msg_id | `messages` 값 업데이트, 변경 목록에 기록 |
| 삭제된 msg_id (DB에 없음) | `messages`에서 제거, 변경 목록에 기록 |
| 변경 없음 | 그대로 유지 |

### 4단계 — getmsg-map.json 저장

`Write` tool로 파일을 갱신한다.

```json
{
  "_meta": {
    "source": "appdb1.차세대_부속_시스템관리_기타관리_메세지언어관리_조회",
    "table": "appdb1.appdb1.taa096m",
    "app_cd": "H",
    "lang_cd": "ko",
    "total": {DB 결과 행 수},
    "last_updated": "{오늘 날짜 YYYY-MM-DD}"
  },
  "messages": {
    "{msg_id}": "{msg}",
    ...
  }
}
```

- `messages` 키는 **문자열** (숫자 아님) — `"1"`, `"2"`, ...
- `msg_id` 오름차순 정렬

### 5단계 — 결과 보고

```
## getmsg 업데이트 결과

- 조회 행 수: N개
- 신규 추가: N개 (msg_id 목록)
- 텍스트 변경: N개 (msg_id 목록)
- 삭제: N개 (msg_id 목록)
- 변경 없음: N개
- last_updated: YYYY-MM-DD
```

변경 사항이 없으면: `변경 없음 — getmsg-map.json은 이미 최신 상태입니다.`

---

## 주의사항

- DB 조회 결과가 0건이면 실행을 중단하고 사용자에게 알린다 (연결 문제 가능성)
- `_meta` 외 다른 필드는 추가하지 않는다
