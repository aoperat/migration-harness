<#
.SYNOPSIS
    마이그레이션 생성 파일을 경로 구조 유지한 채 ZIP으로 패키징

.DESCRIPTION
    지정한 ProgramId에 해당하는 6개 파일을 TOBE_ROOT 기준 상대경로를 유지하며
    임시 폴더에 복사 후 ZIP으로 압축합니다.
    TOBE_ROOT는 .claude/commands/migrate-asis/config.md 에서 자동으로 읽습니다.

    압축 전, 임시 복사본의 .ts/.tsx 파일 최상단 헤더 블록 주석에서
    상세 설명부(첫 빈 주석줄 ~ 닫는 */ 직전)를 제거합니다.
    남는 것은 파일명·설명 줄과 ASIS 경로 줄 뿐입니다. 원본 파일은 수정하지 않습니다.

.PARAMETER ProgramId
    마이그레이션 프로그램 ID  예) VJD017

.PARAMETER OutputDir
    ZIP 파일 저장 경로 (기본값: 저장소 루트의 exports 폴더 — 없으면 생성. tools 폴더에는 더 이상 쓰지 않음)

.EXAMPLE
    .\export-migration.ps1 -ProgramId VJD017
    .\export-migration.ps1 -ProgramId VJD017 -OutputDir "C:\Temp\exports"   # 기본값: {저장소}\exports
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ProgramId,

    [string]$OutputDir = "",

    # 서브페이지(_01, _02 ...)를 제외하고 지정 ProgramId 본체 파일만 담는다
    [switch]$ExcludeSubpages,

    # 특정 서브페이지만 뺀다(수령팀 결정으로 생략한 페이지 등). 예: -ExcludeIds WAB012_03
    [string[]]$ExcludeIds = @(),

    # 체크리스트(GC-071) 미완료여도 내보낸다 — 사람 판단일 때만. -Reason 필수, 사유는 OVERRIDE 로 남아
    # Teams 전송 시 '확인 필요' 로 본문에 자동으로 붙는다.
    [switch]$Force,
    [string]$Reason = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ── 헤더 주석 상세부 제거 함수 ────────────────────────
# .ts/.tsx 최상단 헤더 블록 주석에서 "첫 빈 주석줄(` *`) ~ 닫는 `*/` 직전"을 삭제한다.
#   유지:  /*
#          * SVC002_01 — 교과목평가보고서 등록(팝업)
#          * ASIS: SCFF/GHIB/F/LBF58U_02 (...)
#          */
# 안전장치 — 블록 첫 줄이 `* {파일명}` 으로 시작할 때만 헤더로 인정한다
# (본문 중간의 일반 블록 주석을 잘못 자르지 않도록).
function Remove-TsHeaderDetail {
    param([string]$Path, [string]$BaseName)

    $utf8    = New-Object System.Text.UTF8Encoding($false)
    $raw     = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
    $newline = if ($raw -match "`r`n") { "`r`n" } else { "`n" }
    $lines   = $raw -split "`r?`n"

    # 1) 헤더 블록 시작 `/*` 찾기 (파일 앞부분 한정)
    $start = -1
    $limit = [Math]::Min($lines.Count, 200)
    for ($i = 0; $i -lt $limit; $i++) {
        if ($lines[$i] -match '^\s*/\*') { $start = $i; break }
    }
    if ($start -lt 0 -or ($start + 1) -ge $lines.Count) { return $false }

    # 2) 헤더 식별 — 다음 줄이 `* {파일명}` 인가
    $idPattern = '^\s*\*\s*' + [regex]::Escape($BaseName) + '\b'
    if ($lines[$start + 1] -notmatch $idPattern) { return $false }

    # 3) 블록 끝 `*/` 찾기
    $end = -1
    for ($j = $start + 1; $j -lt $lines.Count; $j++) {
        if ($lines[$j] -match '\*/') { $end = $j; break }
    }
    if ($end -lt 0) { return $false }

    # 4) 첫 빈 주석줄 = 상세부 시작
    $cut = -1
    for ($j = $start + 2; $j -lt $end; $j++) {
        if ($lines[$j] -match '^\s*\*\s*$') { $cut = $j; break }
    }
    if ($cut -lt 0) { return $false }   # 상세부 없음 → 그대로 둔다

    $kept = @()
    $kept += $lines[0..($cut - 1)]
    $kept += $lines[$end..($lines.Count - 1)]

    [System.IO.File]::WriteAllText($Path, ($kept -join $newline), $utf8)
    return $true
}

# ── 스크립트 디렉토리 결정 ────────────────────────────
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path $MyInvocation.MyCommand.Path -Parent }
if (-not $ScriptDir) { $ScriptDir = (Get-Location).Path }

if (-not $OutputDir) { $OutputDir = Join-Path (Split-Path $ScriptDir -Parent) "exports" }
if (-not (Test-Path $OutputDir)) { New-Item $OutputDir -ItemType Directory | Out-Null }

# ── config.md 에서 TOBE_ROOT 읽기 ───────────────────
$ConfigPath = Join-Path $ScriptDir "..\\.claude\\commands\\migrate-asis\\config.md"
if (-not (Test-Path $ConfigPath)) {
    Write-Host "  ❌ config.md 를 찾을 수 없습니다: $ConfigPath" -ForegroundColor Red
    exit 1
}

$ConfigContent = Get-Content $ConfigPath -Raw
$Match = [regex]::Match($ConfigContent, '\|\s*TOBE_ROOT\s*\|\s*(.+?)\s*\|')
if (-not $Match.Success) {
    Write-Host "  ❌ config.md 에서 TOBE_ROOT 를 찾을 수 없습니다." -ForegroundColor Red
    exit 1
}
$TobeRoot = $Match.Groups[1].Value.Trim()

# ── 변수 설정 ────────────────────────────────────────
$Date    = (Get-Date).ToString("yyyyMMdd_HHmm")
$ZipName = "${ProgramId}_export_${Date}.zip"
$ZipPath = Join-Path $OutputDir $ZipName
$TempDir = Join-Path $env:TEMP "migration_export_$ProgramId"

Write-Host "`n  TOBE_ROOT : $TobeRoot" -ForegroundColor DarkGray

# ── 임시 폴더 초기화 ──────────────────────────────────
if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force }
New-Item $TempDir -ItemType Directory | Out-Null

# ── 파일 탐색 ────────────────────────────────────────
Write-Host "`n[1/4] $ProgramId 파일 탐색 중..." -ForegroundColor Cyan

$subPat = if ($ExcludeSubpages) { "" } else { "(_\d+)?" }
# @() 필수 — 출력전용 페이지(WAB003 등)처럼 파일이 1개면 스칼라가 되어 StrictMode 에서 .Count 가 없다
$files = @(Get-ChildItem -Path $TobeRoot -Recurse -File |
         Where-Object { $_.BaseName -match "^${ProgramId}${subPat}(Controller|Service|Repository|Dto)?$" -or
                        $_.Name     -match "^${ProgramId}${subPat}\." })

if ($ExcludeIds.Count -gt 0) {
    $files = @($files | Where-Object {
        $id = ($_.Name.Split('.')[0]) -replace '(Controller|Service|Repository|Dto)$', ''
        $ExcludeIds -notcontains $id
    })
    Write-Host "  제외: $($ExcludeIds -join ', ')" -ForegroundColor Yellow
}

if ($files.Count -eq 0) {
    Write-Host "  ❌ 파일을 찾을 수 없습니다: $ProgramId" -ForegroundColor Red
    exit 1
}

Write-Host "  발견된 파일 $($files.Count)개:" -ForegroundColor Green

# ── 익스포트 체크리스트 게이트 (GC-071) ───────────────
# 페이지별 점검(생성 단계·scan·C# 컴파일·TS 타입검사·화면 연결·수정본 메모·원본 스냅샷)이 도구 실행 결과로
# 모두 통과해야 ZIP 을 만든다. 결과가 없거나 점검 뒤 파일이 바뀐 항목만 다시 돌린다.
$pageIds = @($files | ForEach-Object { ($_.Name.Split('.')[0]) -replace '(Controller|Service|Repository|Dto)$', '' } |
             Sort-Object -Unique)
Write-Host "`n[체크리스트] $($pageIds -join ', ')" -ForegroundColor Cyan
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Checker = Join-Path $ScriptDir "export-checklist.py"
& python $Checker gate --run @pageIds
if ($LASTEXITCODE -ne 0) {
    if (-not $Force) {
        Write-Host "`n  ❌ 체크리스트 미완료 — ZIP 을 만들지 않습니다. 실패 항목을 고친 뒤 다시 실행하세요." -ForegroundColor Red
        Write-Host "     사람이 판단해 그대로 보낼 때만: -Force -Reason `"사유`"" -ForegroundColor DarkGray
        exit 1
    }
    if (-not $Reason.Trim()) {
        Write-Host "  ❌ -Force 에는 -Reason 이 필수입니다." -ForegroundColor Red
        exit 1
    }
    & python $Checker override-failing @pageIds --reason $Reason
    Write-Host "  ⚠ 미통과 항목을 사유와 함께 OVERRIDE 로 기록하고 진행합니다." -ForegroundColor Yellow
}

# ── 상대경로 유지하며 복사 ───────────────────────────
Write-Host "`n[2/4] 파일 복사 중..." -ForegroundColor Cyan

foreach ($file in $files) {
    $relativePath = $file.FullName.Substring($TobeRoot.Length).TrimStart('\')
    $destPath     = Join-Path $TempDir $relativePath
    $destDir      = Split-Path $destPath -Parent

    if (-not (Test-Path $destDir)) {
        New-Item $destDir -ItemType Directory | Out-Null
    }

    Copy-Item $file.FullName -Destination $destPath
    Write-Host "  ✔ $relativePath" -ForegroundColor Gray
}

# ── 헤더 주석 상세부 제거 (임시 복사본 대상, 원본 무영향) ──
Write-Host "`n[3/4] TS 헤더 주석 정리 중..." -ForegroundColor Cyan

$trimmed = 0
Get-ChildItem -Path $TempDir -Recurse -File -Include *.ts, *.tsx | ForEach-Object {
    if (Remove-TsHeaderDetail -Path $_.FullName -BaseName $_.BaseName) {
        $trimmed++
        Write-Host "  ✂ $($_.Name)" -ForegroundColor Gray
    }
}
if ($trimmed -eq 0) {
    Write-Host "  정리 대상 없음 (헤더 상세부 미검출)" -ForegroundColor DarkGray
} else {
    Write-Host "  $trimmed 개 파일 헤더 정리 완료" -ForegroundColor Green
}

# ── ZIP 압축 ─────────────────────────────────────────
Write-Host "`n[4/4] ZIP 압축 중..." -ForegroundColor Cyan

if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }

# Compress-Archive 대신 .NET ZipFile 사용 — Windows PowerShell 5.1의 Compress-Archive 는
# 파일 수·크기와 무관하게 OutOfMemoryException 을 던지는 경우가 있다 (SVG001 export 실패 실측).
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($TempDir, $ZipPath)

# ── 임시 폴더 정리 ────────────────────────────────────
Remove-Item $TempDir -Recurse -Force

Write-Host "`n완료: $ZipPath`n" -ForegroundColor Green
