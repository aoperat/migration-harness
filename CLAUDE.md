# migration-harness 작업 규칙

이 저장소는 레거시(ASIS) 화면을 새 구조(TOBE)로 옮기는 마이그레이션 하네스다.
Claude Code 커맨드(`.claude/`)와 LangGraph 오케스트레이터(`orchestrator/`), 정적 검사 도구(`tools/`)로 이루어진다.

## 작업 규칙

- 커밋과 push 는 사용자가 명시적으로 요청하기 전까지 실행하지 않는다. 수정 후 변경 내용을 보고하고 확인을 받는다.
- 이 저장소의 소스제어는 이 저장소 안의 파일만 다룬다. 마이그레이션 대상 프로젝트(TOBE·ASIS 소스)의 커밋·브랜치 작업에는 관여하지 않는다.
- 비밀값(DB 접속 문자열, API 키)은 커밋하지 않는다. 로컬 전용 파일은 `.gitignore` 에 있다.

## 로컬 설정 (PC 당 1회)

```bash
copy .claude\commands\migrate-asis\config.md.example .claude\commands\migrate-asis\config.md   # 경로 설정
copy tools\.db-config.example.json tools\.db-config.json                                       # DB 접속 (선택)
copy orchestrator\mcp.json.example orchestrator\mcp.json                                       # MCP (선택)
```

## 진입점

| 무엇 | 어디 |
|---|---|
| 슬래시 커맨드 (Claude Code 경로) | `.claude/commands/migrate-asis.md` |
| LangGraph 경로 | `.claude/commands/migrate-asis-lg.md` → `python -m orchestrator run -- <인자>` |
| 단계별 지침 | `.claude/commands/migrate-asis/phase1 · phase2a · phase2b · phase2c · phase3` |
| 검증 에이전트 | `.claude/agents/` |
| 정적 검사 | `.claude/commands/migrate-asis/phase3/scan.sh`, `tools/sp-checker.py`, `tools/tsx-style-checker.py` |

## 테스트

모든 명령은 **저장소 루트**에서 실행한다 (픽스처가 루트 기준 상대 경로).

```bash
python -m pytest orchestrator/tests -q -c orchestrator/pytest.ini --rootdir=.
python -m pytest tools/tests -q
python examples/demo/run_demo.py
```

실제 MSSQL·Claude CLI 가 필요한 테스트는 `ORCH_LIVE=1` 일 때만 돈다.

## 추적 DB

진행 현황·반복 오류 패턴·지침 변경 이력은 SQLite `state/migration.db` 에 쌓인다 (본체는 추적하지 않고 `state/migration.schema.sql` 만 추적).
스키마와 사용법은 `docs/guides/migration-db-guide.md` 참고.
