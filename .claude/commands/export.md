# 마이그레이션 파일 Export (ZIP 패키징)

생성된 6개 파일을 경로 구조 유지한 채 ZIP으로 압축합니다.

압축 직전, ZIP에 담길 복사본의 `.ts`/`.tsx` 최상단 헤더 블록 주석에서 **상세 설명부**(첫 빈 주석줄 `*` ~ 닫는 `*/` 직전)를 제거합니다. 남는 건 파일명·설명 줄과 ASIS 경로 줄뿐입니다.

```
/*                                          /*
 * SVC002_01 — 교과목평가보고서 등록(팝업)     * SVC002_01 — 교과목평가보고서 등록(팝업)
 * ASIS: SCFF/GHIB/F/LBF58U_02 (...)   →     * ASIS: SCFF/GHIB/F/LBF58U_02 (...)
 *                                          */
 * 부모 SVC002 그리드의 [등록] 버튼...
 * 조회 : 차세대_학사_... / 특이사항 ...
 */
```

**원본 소스는 수정하지 않습니다** (임시 복사본에만 적용). `.cs` 파일과 `.ts` 내부 인라인 주석은 그대로 둡니다.

## 사용법

```
/export VJD017
/export VJC003
```

## 실행

1. `$ARGUMENTS`를 ProgramId로 파싱한다. 값이 없으면 "ProgramId를 입력하세요. 예: /export VJD017" 안내 후 중단.

2. `.claude/commands/migrate-asis/config.md`를 읽어 `TOBE_ROOT` 경로를 확인한다.

3. 아래 Bash 명령을 실행한다 (스크립트는 **현재 저장소**의 `tools`, 출력은 저장소 루트의 **`exports/`** 폴더 — 다른 저장소 경로를 하드코딩하지 않는다. `exports/` 는 gitignore 대상이며 없으면 스크립트가 만든다):

```bash
powershell -ExecutionPolicy Bypass -File "tools\export-migration.ps1" -ProgramId {ProgramId} -OutputDir "exports"
```

   **체크리스트 게이트 (GC-071)** — 스크립트가 ZIP 을 만들기 전에 `tools/export-checklist.py gate --run {ID…}` 를 돌린다(서브페이지 포함).
   항목: 생성 단계 · scan · C# 컴파일 · TS 타입검사 · 화면 연결 · 수정본 SP 메모 · 원본 스냅샷 일치 · 사람 확인(`ask`로 추가한 것).
   체크는 **도구 실행 결과로만** 찍히고, 점검 뒤 파일이 바뀌면 STALE 로 다시 막힌다. 결과가 없거나 STALE 인 항목만 다시 돌린다(scan 은 페이지당 약 2분).
   - `CHECKLIST_GATE FAIL` → ZIP 없음. **실패 항목을 고치는 것이 기본**이다. 고친 뒤 스냅샷이 어긋나면 `python tools/baseline-capture.py {ID} --force` 후 재실행.
   - 화면 연결 FAIL(서브페이지를 아무 화면도 열지 않음)은 부모 연결을 고친다. 자동 연결 금지 원칙(Step 3.6)은 그대로라 사용자에게 보고 후 고친다.
   - 사람이 판단해 그대로 보내야 할 때만 `-Force -Reason "사유"` (사용자 승인 필수). 사유는 OVERRIDE 로 남고 Teams 전송 시 본문 `[확인 필요]` 로 자동 첨부된다.
   - 현황만 볼 때: `python tools/export-checklist.py status {ID} {ID}_01 …`

4. 실행 결과에서 ZIP 파일 경로를 추출해 사용자에게 출력하고, `exports/` 폴더를 탐색기로 연다:

```powershell
Invoke-Item "exports"
```

5. **보호 SP 수정본 메모 확인 (GC-063)** — 익스포트한 ID(서브페이지 포함)에 미보고 수정본이 있으면 최종 보고에 문안을 그대로 싣고, 수령팀 메시지에 포함하라고 알린다:

```bash
python tools/sp_revision_note.py pending {ProgramId} {ProgramId}_01 …
```


6. **전달** — 결과물 전달은 사용자가 지시한 채널로 한다. **사용자가 "보내"라고 지시하기 전에는 절대 전송하지 않는다.** (현장 전용 메신저 전송 도구는 공개 저장소에 포함하지 않았다.)

> 마이그레이션 마감 시 자동 익스포트 규칙: 요청한 /migrate-asis 건이 **모두** 끝난 뒤 한 번만 실행한다(서브페이지는 부모 ID 로 묶여 함께 담긴다). 건별 중간 익스포트는 하지 않는다.
> 익스포트 **전에** 생성 원본 스냅샷을 먼저 뜬다: `python tools/baseline-capture.py {ID} --with-subpages` (migrate-asis Step 8 — 작업자 수정 대조의 기준. 단독 /export 호출이라도 스냅샷이 없으면 먼저 실행).
