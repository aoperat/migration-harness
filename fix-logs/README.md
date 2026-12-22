# Fix Logs — 마이그레이션 수정 이력

마이그레이션 완료 후 발생하는 수정 요청을 파일별로 기록합니다.

## 디렉토리 구조

```
fix-logs/
  README.md              ← 이 파일 (운영 가이드)
  _TEMPLATE.md           ← 새 로그 파일 생성 시 복사해서 사용
  {TOBE_ID}_FIX_LOG.md  ← 파일별 수정 이력 (예: UI_LOGIN_FIX_LOG.md)
```

## 로그 파일 생성 방법

1. `_TEMPLATE.md`를 복사해 `{TOBE_ID}_FIX_LOG.md`로 저장
2. 파일 상단 메타 정보 기입 (TOBE ID, 파일 경로)
3. 수정 요청마다 `## FIX-N` 섹션을 추가

## 오류 유형 태그

| 태그 | 설명 |
|---|---|
| `UI` | 화면 레이아웃·스타일 |
| `BINDING` | 데이터 바인딩·표시 오류 |
| `API` | API 연동·파라미터 오류 |
| `LOGIC` | 비즈니스 로직 오류 |
| `QUERY` | 쿼리·SP 오류 |
| `TYPE` | 타입·인터페이스 오류 |
| `ETC` | 기타 |

## 커밋 규칙

```
docs: {TOBE_ID} FIX-N 수정 이력 추가
```
