# migration-harness

[![CI](https://github.com/aoperat/migration-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/aoperat/migration-harness/actions/workflows/ci.yml)

오래된 ASP.NET WebForms 화면을 **React + .NET API + SQL Server 저장 프로시저(SP)** 구조로 옮기는 일을 AI 에이전트에게 맡기고, 그 결과를 코드로 검사해서 통과한 것만 내보내는 하네스입니다.

> **English summary** — A harness that migrates legacy ASP.NET WebForms screens to React / .NET / SQL Server stored procedures using Claude Code agents, orchestrated as a LangGraph state machine. The agents write the code; deterministic gates (static scanners, SP signature comparison, spec checks, adversarial verifier agents) decide whether it ships, and failed checks loop back into bounded auto-repair. Every run is checkpointed in SQLite so it can pause for a human decision and resume from the failed node. The repository includes the orchestrator (≈11k lines of Python), the checking tools, the Claude Code prompts, 493 tests, and a demo that runs a made-up screen through the whole graph without any database or LLM. Client code and data are not included.

---

## 1. 무슨 문제를 풀었나

화면이 수백 개인 업무 시스템을 새 구조로 옮기는 일이었습니다. 화면 하나를 옮기려면 사람이 이런 일을 합니다.

1. 옛 화면(`.aspx`, `.aspx.cs`)과 그 화면이 부르는 SP 를 읽고 무엇을 하는 화면인지 파악한다.
2. 새 SP, 백엔드 4개 파일(Controller · Service · Repository · DTO), 프론트 2개 파일(TS 인터페이스 · TSX)을 만든다.
3. 명명 규칙·코딩 표준을 지켰는지, 옛 화면의 동작을 빠뜨리지 않았는지 확인한다.

AI 에게 "이 화면 옮겨 줘"라고만 하면 그럴듯한 코드는 나옵니다. 하지만 다음 문제가 반복됐습니다.

- **빠뜨림** — 옛 화면에 있던 조건·버튼·자동 조회가 조용히 사라진다.
- **규칙 위반** — SP 이름, 파라미터, 컬럼 이름이 표준과 다르다. 받는 팀이 손으로 고친다.
- **자기 채점** — 만든 에이전트에게 "잘 됐어?"라고 물으면 늘 잘 됐다고 한다.
- **중간에 끊김** — 긴 작업이 중간에 실패하면 처음부터 다시 한다.

## 2. 왜 이렇게 만들었나

핵심 생각은 하나입니다. **만드는 일은 AI 가, 합격 판정은 코드가 한다.**

| 문제 | 하네스의 답 |
|---|---|
| 빠뜨림 | 옛 화면을 정규식으로 먼저 분석해 **체크리스트**를 뽑고(`asis_model`), 스펙이 그 항목을 다 다뤘는지 코드로 확인합니다. |
| 규칙 위반 | SP 규칙 검사(`tools/sp-checker.py`), TSX 스타일 검사, 정적 스캔(`scan.sh`), SP 시그니처 ↔ DTO 비교(`sig-compare.py`)를 **게이트**로 둡니다. 실패하면 수정 에이전트가 고치고 다시 검사합니다(횟수 제한). |
| 자기 채점 | 만든 에이전트와 **다른 에이전트**가 검증합니다. 지적 사항은 반박 전담 에이전트가 한 번 더 걸러 오탐을 줄입니다. |
| 중간에 끊김 | LangGraph 체크포인트를 SQLite 에 저장합니다. 사람 판단이 필요한 곳에서 **멈추고**, `resume` 하면 실패한 노드부터 이어 갑니다. |
| 같은 실수 반복 | 반복 오류 패턴과 지침 변경 이력을 추적 DB 에 쌓고, 새 규칙은 가능하면 **스캔 규칙(코드)** 으로 만듭니다. |

처음에는 Claude Code 슬래시 커맨드(프롬프트)만으로 돌렸습니다. 단계가 늘면서 "다음에 무엇을 할지"까지 프롬프트가 정하게 두면 순서가 흔들린다는 것을 알게 됐고, 그래서 **순서와 분기는 LangGraph 그래프(코드)로, 각 단계의 내용만 에이전트(프롬프트)로** 나눴습니다. 두 경로가 모두 이 저장소에 있습니다.

## 3. 구조

```mermaid
flowchart TD
    A([인자: AS-IS 화면 → TO-BE 화면]) --> PF[preflight<br/>DB 확인 · 잠금 · 묶음 판정]
    PF --> F[facts<br/>사전 실측: SP 정답지 · 명명 정보]
    F --> AM[asis_model<br/>옛 화면 분석 → 체크리스트]
    AM --> P1[Phase 1 에이전트<br/>SPEC 작성]
    P1 --> G{게이트<br/>스펙 검사 · 정답지 대조}
    G -- 치명적 문제 --> H1[/사람 판단 대기 ⏸/]
    G -- 통과 --> P2C[Phase 2c 에이전트<br/>SP 생성]
    P2C --> SC{SP 규칙 검사}
    SC -- 위반 --> FX1[수정 에이전트] --> SC
    SC -- 통과 --> SIG[SP 시그니처 추출]
    SIG --> P2A[Phase 2a 에이전트<br/>백엔드 4파일]
    SIG --> P2B[Phase 2b 에이전트<br/>프론트 2파일]
    P2A --> CA{시그니처 비교<br/>C# 컴파일}
    P2B --> CB{타입 검사 · 스타일<br/>레이아웃 대조}
    CA -- 실패 --> FXA[수정] --> CA
    CB -- 실패 --> FXB[수정] --> CB
    CA --> J((합류))
    CB --> J
    J --> P3[Phase 3 에이전트<br/>스펙 ↔ 산출물 갭 스캔]
    P3 --> SCAN{정적 스캔}
    SCAN -- 실패 --> FX3[수정] --> SCAN
    SCAN -- 통과 --> EQ[SP 실행 비교<br/>옛 SP ↔ 새 SP 결과]
    EQ --> V[검증 에이전트 N개 병렬<br/>→ 반박 → 분류 → 수정 → 재검사]
    V --> B[빌드 · 프로그램 등록]
    B --> FIN([RESULT.json · 상태 표 · 추적 DB 기록])
```

- 네모는 노드, 마름모는 **코드가 판정하는 게이트**입니다. 에이전트가 "통과했다"고 말해도 게이트가 다시 확인합니다.
- 백엔드와 프론트는 병렬 레인으로 돌고, 각 레인이 자기 검사와 수정 루프를 가진 뒤 합류합니다.
- 사람 판단 대기(⏸)는 LangGraph `interrupt` 입니다. `python -m orchestrator resume <ID> --action recheck|proceed|abort` 로 이어 갑니다.

### 폴더

| 경로 | 내용 |
|---|---|
| `orchestrator/` | LangGraph 오케스트레이터. `graphs/`(배선) · `nodes/`(노드) · `prompts/`(Jinja 템플릿 32개) · `schemas/`(에이전트 출력 JSON 스키마) · `runner/`(Claude CLI 실행기와 테스트용 대역) · `adapters/`(DB · 도구 · 로그) |
| `tools/` | 정적 검사·대조 도구. SP 규칙 검사, TSX 스타일 검사, SP 시그니처 비교, SP 실행 비교, 추적 DB 스크립트 |
| `.claude/` | Claude Code 커맨드(`commands/`) · 검증 에이전트(`agents/`) · 워크플로 스크립트(`workflows/`) |
| `examples/demo/` | 가짜 예제 화면·SP 와 데모 실행 스크립트 |
| `docs/guides/` | 흐름 설명, 추적 DB 안내 |
| `docs/design/` | 기능별 설계 기록 (날짜순) |

## 4. 실행 방법

Python 3.13 기준입니다. **모든 명령은 저장소 루트에서** 실행합니다.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r orchestrator/requirements.txt
```

### 데모 — DB 도 LLM 도 없이 끝까지

```bash
python examples/demo/run_demo.py            # 정상 경로
python examples/demo/run_demo.py --repair   # SP 규칙 위반 1건 → 자동 수정 → 재검사 통과
python examples/demo/run_demo.py --keep out # 작업 폴더(로그 · 추적 DB · 만든 파일)를 out/ 에 남김
```

꾸며 낸 "도서 대출 내역 조회" 화면(`examples/demo/asis/`) 하나를 메인 그래프 처음부터 끝까지 돌립니다.

- **실제로 도는 것**: 그래프 배선, 옛 화면 분석과 체크리스트, 게이트 판정, 수정 루프, 체크포인트, 진행 기록, 상태 표, 추적 DB.
- **대역으로 바꾼 것**: Claude 에이전트(정해 둔 답과 `examples/demo/canned/` 의 파일을 돌려줌), MSSQL, 빌드·스캔 도구.

출력 예 (`--repair`):

```text
■ 데모 시작 — ASIS LNB01S → TOBE LNB001 (자동 수정 시나리오)
  ASIS 체크리스트 9건: btn-unwired-btnSearch, pageload-auto-retrieve, grid-no-paging, ...
  [에이전트] phase1         model=opus
  [에이전트] answer_key     model=-
  [에이전트] phase2c        model=opus    → 차세대_샘플_도서관리_대출내역_조회.sql
  [에이전트] phase2c_fix    model=opus
  [에이전트] phase2a        model=opus    → LNB001Controller.cs
  [에이전트] phase2b        model=opus    → LNB001.tsx
  [에이전트] layout_check   model=-
  [에이전트] phase3         model=opus
...
■ 도구 호출: facts-pack.py×1, sp-checker.py×2, sp-signature.py×1, ...
■ 결과: status=ok exit=0 경로=langgraph
```

`sp-checker.py×2` 가 "검사 실패 → 수정 → 재검사" 루프가 한 번 돈 흔적입니다.

### 테스트

```bash
python -m pytest orchestrator/tests -q -c orchestrator/pytest.ini --rootdir=.
python -m pytest tools/tests -q
```

### 실제 프로젝트에 붙이기

이 저장소는 특정 프로젝트의 화면 틀·코딩 표준에 맞춰 만든 것이라, 다른 프로젝트에 쓰려면 프롬프트와 스캔 규칙을 그 프로젝트 표준으로 바꿔야 합니다. 붙이는 자리는 다음과 같습니다.

```bash
copy .claude\commands\migrate-asis\config.md.example .claude\commands\migrate-asis\config.md   # 소스 경로
copy tools\.db-config.example.json tools\.db-config.json                                       # MSSQL 접속
copy orchestrator\mcp.json.example orchestrator\mcp.json                                       # 에이전트용 MCP

python -m orchestrator run -- "-AS-IS: /모듈/경로/옛화면ID -TO-BE: /모듈/경로/새화면ID"
python -m orchestrator status 새화면ID
python -m orchestrator resume 새화면ID --action recheck
```

Claude Code CLI 가 설치돼 있어야 합니다. Claude Code 안에서는 `/migrate-asis-lg` (LangGraph 경로) 또는 `/migrate-asis` (프롬프트 경로) 커맨드로 같은 일을 합니다.

## 5. 결과와 수치

| 항목 | 값 |
|---|---|
| 적용 | 오래된 WebForms 시스템 2개를 .NET + React 구조로 이관 |
| 속도 | 수작업 대비 5~10배 (사내 보고 기준) |
| 오케스트레이터 | Python 약 11,000줄, 그래프 노드 58개, 프롬프트 템플릿 32개, 출력 스키마 15개 |
| 검사·대조 도구 | Python 약 9,400줄 |
| 테스트 | 오케스트레이터 383개 통과(실제 DB·CLI 가 필요한 4개는 건너뜀), 도구 110개 통과 — 합계 493개 |
| CI | GitHub Actions (Windows) — 테스트 두 묶음과 데모 두 시나리오 |

테스트는 에이전트·DB·도구를 대역으로 바꿔 그래프 전 구간을 실제 LLM 없이 돌립니다. 그래서 "게이트가 실패하면 수정 루프로 가는가", "사람 판단 대기 후 이어 가는가", "수정 횟수 상한에서 멈추는가" 같은 흐름을 빠르게 검증할 수 있습니다.

## 6. 공개판에서 뺀 것

실제 프로젝트에서 쓰던 저장소를 정리한 공개판입니다. 다음은 넣지 않았습니다.

- 대상 시스템의 소스 코드·SP·테이블 정의, 진행 현황 데이터, 화면별 스펙과 작업 로그
- 프로젝트 전용 참조 자료(개발 가이드, 컬럼·메시지·팝업 목록, 반복 오류 목록)
- 현장 전용 연동 도구: VPN 자동 연결, 메신저 전송, 프로그램 목록 엑셀 조회, 서버 설치 스크립트

그래서 프롬프트와 일부 도구에는 이 저장소에 없는 파일을 가리키는 문장이 남아 있습니다(예: `refs/…`, `tools/program-list/pl.py`). 엔진은 이런 연동이 없으면 건너뛰도록 되어 있고, 테스트와 데모는 그것 없이 통과합니다. 화면 ID·SP 이름·사람 이름은 예시이거나 가명입니다.

## 라이선스

[MIT](LICENSE)
