# migrate-asis 스킬 외부 분리 가이드

기존에 프로젝트 내부(`.claude/commands/`)에 있던 migrate-asis 커맨드를  
**공용 프롬프트 저장소(ACME.AI2026)** 로 분리하는 방법을 설명합니다.

---

## 왜 분리하나요?

| 항목 | 프로젝트 내부 | 외부 분리 (현재) |
|------|--------------|-----------------|
| 관리 위치 | 각 프로젝트마다 중복 존재 | 한 곳에서 통합 관리 |
| 버전 관리 | 프로젝트 커밋과 섞임 | 프롬프트만 독립적으로 이력 관리 |
| 팀 공유 | 프로젝트 접근 권한 필요 | 프롬프트 저장소만 clone |
| 경로 설정 | 불필요 | config.md로 PC별 경로 설정 |

---

## 구조 비교

### 이전 (프로젝트 내부)
```
LegacySolution2026/
  └─ .claude/
       └─ commands/
            ├─ migrate-asis.md
            └─ migrate-asis/
                 ├─ config.md       ← 경로 하드코딩, git에 올라감
                 ├─ phase1/
                 ├─ phase2a/
                 └─ ...
```

### 이후 (외부 분리)
```
ACME.AI2026/                       ← 프롬프트 전용 저장소 (이 저장소)
  └─ .claude/
       └─ commands/
            ├─ migrate-asis.md
            └─ migrate-asis/
                 ├─ config.md        ← gitignore (PC별 로컬 설정)
                 ├─ config.md.example ← git 관리 (템플릿)
                 ├─ phase1/
                 ├─ phase2a/
                 └─ ...
```

---

## 분리 절차

### STEP 1. 이 저장소 Clone

```bash
git clone <저장소 주소>
cd ACME.AI2026
```

---

### STEP 2. config.md 설정

```bash
copy .claude\commands\migrate-asis\config.md.example .claude\commands\migrate-asis\config.md
```

`config.md`를 열어 본인 PC 경로로 수정:

```markdown
| COMMANDS_ROOT | C:\AIWorkSpaces\Acme\AIPrompt\ACME.AI2026\.claude\commands\migrate-asis |
| TOBE_ROOT     | C:\(본인 경로)\LegacySolution2026                                           |
| ASIS_2024_ROOT| C:\(본인 경로)\LegacySolution2024                                           |
| ASIS_2015_ROOT| C:\(본인 경로)\LegacySolution2015                                           |
```

> `config.md`는 `.gitignore` 처리되어 있어 git에 올라가지 않습니다.

---

### STEP 3. 기존 프로젝트에서 migrate-asis 파일 제거

기존 프로젝트(예: LegacySolution2026) 안에 migrate-asis 커맨드가 있다면 삭제합니다.

```bash
cd C:\(경로)\LegacySolution2026

# 파일 삭제
rm -rf .claude/commands/migrate-asis
rm .claude/commands/migrate-asis.md
```

> 삭제 전 ACME.AI2026 저장소에 동일한 파일이 있는지 반드시 확인하세요.

---

### STEP 4. Claude Code 실행 위치 변경

migrate-asis 커맨드는 **ACME.AI2026 저장소를 열었을 때** 사용 가능합니다.

Claude Code는 현재 열린 프로젝트의 `.claude/commands/` 를 읽기 때문에,  
마이그레이션 작업 시에는 **ACME.AI2026 디렉토리에서 Claude Code를 실행**합니다.

```
VS Code에서 ACME.AI2026 폴더 열기
→ Claude Code 실행
→ /migrate-asis 커맨드 사용 가능
```

---

### STEP 5. 작업 흐름 (분리 후)

```
┌─────────────────────────────────────────────────┐
│  VS Code                                         │
│                                                  │
│  [ACME.AI2026]  ←── Claude Code 실행 위치      │
│    .claude/commands/migrate-asis/ (프롬프트)     │
│    config.md (로컬 경로 설정)                    │
│                                                  │
│  ↓ config.md의 경로를 참조하여                   │
│                                                  │
│  [LegacySolution2026]  ←── 실제 작업 대상 프로젝트│
│  [LegacySolution2024]  ←── ASIS 소스              │
│  [LegacySolution2015]  ←── ASIS 소스 (fallback)   │
└─────────────────────────────────────────────────┘
```

---

## 프롬프트 업데이트 방법

프롬프트를 수정할 때는 GIT_GUIDE.md의 작업 흐름을 따릅니다.

```bash
# ACME.AI2026 저장소에서
git switch -c feature/이름-수정내용
# 파일 수정
git add .claude/commands/migrate-asis/...
git commit -m "feat: 규칙 강화 내용"
git push origin feature/이름-수정내용
# Azure DevOps에서 PR → 리뷰 → master 머지
```

팀원들은 머지 후 `git pull origin master` 로 최신 프롬프트를 받습니다.

---

## 주의사항

- `config.md`는 절대 git에 올리지 않습니다 (PC마다 경로가 다름)
- 프롬프트 수정은 반드시 브랜치를 만들어 PR로 진행합니다
- `master`에 직접 push 금지
