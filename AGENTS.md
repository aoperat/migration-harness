# migration-harness

레거시 화면(ASP.NET WebForms + 저장 프로시저)을 새 구조(React + .NET API + 저장 프로시저)로 옮기는 마이그레이션 하네스.

## 디렉터리

| 경로 | 내용 |
|---|---|
| `orchestrator/` | LangGraph 오케스트레이터 — 그래프(`graphs/`), 노드(`nodes/`), 프롬프트 템플릿(`prompts/`), 출력 스키마(`schemas/`), 테스트(`tests/`) |
| `tools/` | 정적 검사·대조 도구 (SP 규칙 검사, TSX 스타일 검사, SP 시그니처 비교, 추적 DB 스크립트) |
| `.claude/` | Claude Code 커맨드·에이전트·워크플로 (프롬프트 기반 경로) |
| `examples/demo/` | 가짜 예제 화면·SP 와 끝까지 돌려 보는 데모 |
| `docs/` | 흐름 설명(`guides/`)과 설계 기록(`design/`) |
| `state/` | 추적 DB 스키마 |

## 에이전트가 지킬 것

- 커밋·push 는 사용자 요청이 있을 때만.
- 테스트는 저장소 루트에서 실행. 변경 후 `orchestrator/tests` 와 `tools/tests` 를 모두 돌린다.
- 로컬 설정 파일(`config.md`, `.db-config.json`, `mcp.json`)과 실행 산출물(`specs/`, `migrate-logs/`)은 커밋하지 않는다.
- 자세한 규칙은 `CLAUDE.md`.
