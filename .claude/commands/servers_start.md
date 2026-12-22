# servers_start — 프론트엔드 + 백엔드 한 번에 재시작

프론트엔드(포트 5370)와 백엔드(포트 38091)를 **모두 종료 후 재시작**한다.
`frontend_start` + `backend_start` 를 한 커맨드로 묶은 것이다.

## 입력

`$ARGUMENTS` — (선택) 백엔드 실행 프로파일명. 기본값: `http`
- `http` — 로컬 개발 (localhost:38091)
- `dev` — 개발 환경

> 프론트엔드는 인자가 없다. 인자는 백엔드 프로파일로만 사용한다.

---

## STEP 0: 경로 설정 로드

`.claude/commands/migrate-asis/config.md`를 Read 도구로 읽어 아래 값을 추출한다:
- `FRONTEND_CLIENT_ROOT` (프론트 `pnpm run start` 실행 위치)
- `TOBE_ROOT` (백엔드 웹 프로젝트 = `{TOBE_ROOT}/90.Web/acme.app.web`)

백엔드 프로파일: `$ARGUMENTS`가 있으면 그 값, 없으면 `http`.

```
경로 로드: FRONTEND_CLIENT_ROOT={값}
경로 로드: TOBE_ROOT={값}
프로파일: {프로파일}
```

---

## STEP 1: 기존 프로세스 종료 (프론트 5370 + 백엔드 38091 동시)

PowerShell 도구로 두 포트를 함께 정리한다.

```powershell
foreach ($port in 5370, 38091) {
    $pids = (netstat -ano | Select-String ":$port\s" | ForEach-Object { ($_ -split '\s+')[-1] } | Sort-Object -Unique)
    if ($pids) {
        $pids | ForEach-Object { taskkill /PID $_ /F 2>$null }
        Write-Host "포트 $port 종료된 PID: $($pids -join ', ')"
    } else {
        Write-Host "포트 ${port}: 실행 중인 프로세스 없음"
    }
}
```

종료 후 1~2초 대기한다.

---

## STEP 2: 두 서버 백그라운드 실행 (병렬)

`run_in_background: true`로 Bash 도구를 **단일 메시지에서 두 번 호출**해 동시에 띄운다.

**2a. 프론트엔드**
```bash
cd "{FRONTEND_CLIENT_ROOT}" && pnpm run start 2>&1
```

**2b. 백엔드**
```bash
cd "{TOBE_ROOT}/90.Web/acme.app.web" && dotnet run --launch-profile {프로파일} --no-build 2>&1
```

> `--no-build`: 빌드 없이 바로 실행. 백엔드 소스(예: DTO)를 방금 수정했다면 `--no-build`를 빼서 새 빌드를 반영한다.

→ 두 백그라운드 task_id를 기억한다.

---

## STEP 3: 기동 확인

약 20초 대기 후 포트 바인딩을 확인한다.

```bash
sleep 20; netstat -ano | grep -E ":(5370|38091)\s" | grep LISTENING
```

- 두 포트 모두 `LISTENING` → 정상. 백엔드 출력 tail로 `Now listening on: http://localhost:38091` 확인.
- 한쪽이라도 미바인딩 → 해당 백그라운드 task 출력을 확인해 오류 보고.

---

## STEP 4: 결과 출력

```
## servers_start 결과

| 서비스 | URL | 상태 |
|---|---|---|
| 프론트엔드 | http://localhost:5370 | {LISTENING / 오류} |
| 백엔드 | http://localhost:38091 | {LISTENING / 오류} |

프로파일: {프로파일}
```
