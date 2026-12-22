# frontend_start — 프론트엔드 종료 후 재시작

실행 중인 프론트엔드 프로세스(포트 5370)를 종료하고, `pnpm run start`로 재시작한다.

---

## STEP 0: 경로 설정 로드

`.claude/commands/migrate-asis/config.md`를 Read 도구로 읽어 `FRONTEND_CLIENT_ROOT` 값을 추출한다.

```
경로 로드: FRONTEND_CLIENT_ROOT={값}
```

---

## STEP 1: 기존 프로세스 종료

포트 5370을 점유한 프로세스를 찾아 강제 종료한다.

```powershell
$pids = (netstat -ano | Select-String ":5370\s" | ForEach-Object { ($_ -split '\s+')[-1] } | Sort-Object -Unique)
if ($pids) {
    $pids | ForEach-Object { taskkill /PID $_ /F 2>$null }
    Write-Host "종료된 PID: $($pids -join ', ')"
} else {
    Write-Host "포트 5370: 실행 중인 프로세스 없음"
}
```

종료 후 1~2초 대기한다.

---

## STEP 2: 프론트엔드 실행

`run_in_background: true`로 Bash 도구를 사용해 백그라운드에서 실행한다.

```bash
cd "{FRONTEND_CLIENT_ROOT}" && pnpm run start 2>&1
```

---

## STEP 3: 결과 출력

```
## frontend_start 결과

URL: http://localhost:5370
상태: 백그라운드 실행 중 (완료 시 알림)
```
