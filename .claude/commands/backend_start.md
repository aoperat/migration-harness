# backend_start — 백엔드 종료 후 재시작

실행 중인 백엔드 프로세스(포트 38091)를 종료하고, `dotnet run`으로 재시작한다.

## 입력

`$ARGUMENTS` — (선택) 실행 프로파일명. 기본값: `http`
- `http` — 로컬 개발 (localhost:38091)
- `dev` — 개발 환경

---

## STEP 0: 경로 설정 로드

`.claude/commands/migrate-asis/config.md`를 Read 도구로 읽어 `TOBE_ROOT` 값을 추출한다.

웹 프로젝트 경로: `{TOBE_ROOT}/90.Web/acme.app.web`
실행 프로파일: `$ARGUMENTS`가 있으면 그 값, 없으면 `http`

```
경로 로드: TOBE_ROOT={값}
프로파일: {프로파일}
```

---

## STEP 1: 기존 프로세스 종료

포트 38091을 점유한 프로세스를 찾아 강제 종료한다.

```powershell
$pids = (netstat -ano | Select-String ":38091\s" | ForEach-Object { ($_ -split '\s+')[-1] } | Sort-Object -Unique)
if ($pids) {
    $pids | ForEach-Object { taskkill /PID $_ /F 2>$null }
    Write-Host "종료된 PID: $($pids -join ', ')"
} else {
    Write-Host "포트 38091: 실행 중인 프로세스 없음"
}
```

종료 후 1~2초 대기한다.

---

## STEP 2: 백엔드 실행

`run_in_background: true`로 Bash 도구를 사용해 백그라운드에서 실행한다.

```bash
cd "{TOBE_ROOT}/90.Web/acme.app.web" && dotnet run --launch-profile {프로파일} --no-build 2>&1
```

> `--no-build`: 빌드 없이 바로 실행. 빌드가 필요하면 `--no-build` 제거.

---

## STEP 3: 결과 출력

```
## backend_start 결과

프로파일: {프로파일}
URL: http://localhost:38091
상태: 백그라운드 실행 중 (완료 시 알림)
```
