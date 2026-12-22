# ast-grep 룰 스토리지

> `docs/migration-improvement/01-step1-ast-grep-rules.md` 1단계 PoC 자산.
> 텍스트 룰(`.claude/commands/migrate-asis/**/*.md`) 중 결정론적 패턴을 AST 단위로 자동 검출·치환한다.

## 구조

```
tools/ast-grep-rules/
├── README.md                         ← 이 문서
├── rule-01-render-buttons-array.yml  ← renderBeforeButtons/AfterButtons 함수 호출 검출
├── rule-02-checkboxctrl-props.yml    ← CheckboxCtrl native props → TOBE props 변환
├── rule-03-repository-using.yml      ← Repository.cs using Acme.App.Dac; 누락 (KI-004)
├── rule-04-excuteproc-typo.yml       ← ExcuteProc 오타 검출 (인터페이스 리팩터링 선행 필요)
├── rule-05-hardcoded-alert.yml       ← alert('한글') 하드코드 검출 → getMsg 대체
├── rule-06-window-confirm.yml        ← window.confirm('한글') 검출 → useConfirm 훅
└── rule-07-nonstandard-rowstate.yml  ← rowstate "C/U/D/I/M" 외 값 검출
```

## 우선순위 표

| # | 룰 ID | 언어 | Priority | Auto Fix | 실증 건수 |
|---|-----|------|---------|---------|---------|
| 01 | render-buttons-must-be-array | tsx | P1 | ❌ | 0 |
| 02 | checkboxctrl-wrong-props | tsx | P1 | ✅ | 0 |
| 03 | repository-missing-using | csharp | P1 | ❌ | 0 (FP 제외) |
| 04 | excuteproc-typo | csharp | P2 | ❌ | 321 |
| 05 | hardcoded-alert-korean | tsx | P2 | ❌ | 9 |
| 06 | window-confirm-hardcoded | tsx | P3 | ❌ | 1 |
| 07 | nonstandard-rowstate-value | csharp | P2 | ❌ | 30 |

> 전체 카탈로그는 `docs/migration-improvement/03-rule-catalog.md` 를 참조.

## 룰 YAML 규격

```yaml
id: <rule-id>           # kebab-case 고유 ID
language: tsx|csharp|typescript   # ast-grep 지원 언어
rule:
  pattern: <AST 패턴>    # 메타변수 $NAME, $$$ARGS 사용
  # 또는 any/all/not/inside/has 조합
fix: <치환 템플릿>        # 선택 — 자동 fix 제공 시
note: |
  룰 설명 및 근거. Phase/룰 파일 경로와 연결.
severity: error|warning  # 선택
```

## MCP 적용 방법

본 저장소는 `mcp__plugin_oh-my-claudecode_t__ast_grep_search` / `ast_grep_replace` MCP를 이미 사용할 수 있다.
MCP 도구는 인라인 패턴을 받으므로, 본 YAML 파일은 **룰 스펙/문서** 역할을 하고 실행 시 동등한 패턴을 MCP 호출 인자로 변환한다.

### 검색 예시

```
mcp__plugin_oh-my-claudecode_t__ast_grep_search(
  pattern: "renderBeforeButtons={$FN($$$)}",
  language: "tsx",
  path: "C:/AIWorkSpaces/Acme/LegacySolution2026/LegacySolution2026/80.Client"
)
```

### 치환 예시 (dryRun)

```
mcp__plugin_oh-my-claudecode_t__ast_grep_replace(
  pattern: "var $NAME = $VALUE",
  replacement: "const $NAME = $VALUE",
  language: "typescript",
  path: "<target>",
  dryRun: true
)
```

## Grep Fallback 실행법

MCP `ast_grep_search` 가 사용 불가한 세션에서는 각 YAML 의 `grepFallback` 블록을 참고하여 Grep 으로 직접 실행.

```bash
# 룰 #04 ExcuteProc 오타 검출
grep -rln "_dapRepo\.ExcuteProc" \
  "C:/AIWorkSpaces/Acme/LegacySolution2026/LegacySolution2026" \
  --include="*.cs"

# 룰 #05 하드코드 alert 한글
grep -rn "alert(['\"][가-힣]" \
  "C:/AIWorkSpaces/Acme/LegacySolution2026/LegacySolution2026/80.Client" \
  --include="*.tsx"

# 룰 #07 비표준 rowstate (대문자 기준)
grep -rn 'rowstate\s*=\s*"[^CUDIM]"' \
  "C:/AIWorkSpaces/Acme/LegacySolution2026/LegacySolution2026" \
  --include="*.cs"
```

## 적용 범위

- 현재 7개 룰 (P1×3 + P2×3 + P3×1) 모두 실증 증거 기반
- 미구현 룰(원본 10-룰 중 #4~#10, 신규 발굴 11개)은 `03-rule-catalog.md` 의 "차회 사이클 후보" 참조
- 검증 리포트: `docs/migration-improvement/02-poc-result.md`
- 실증 로그: `artifacts/poc-run-01.md` (룰 01~03), `artifacts/poc-run-02.md` (룰 04~07)
