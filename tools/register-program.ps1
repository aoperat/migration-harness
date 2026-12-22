<#
.SYNOPSIS
    마이그레이션 후 프로그램 등록 + EE001U 권한 일괄 등록 헬퍼

.DESCRIPTION
    새 페이지 추가 시 아래 두 단계를 한 번에 처리합니다.
      1) 프로그램 등록  (차세대_부속_시스템관리_프로그램등록_프로그램등록_저장)
      2) EE001U 롤 버튼 권한 등록  (차세대_공통_권한관리_롤별버튼권한관리_입력)

    연결 문자열 우선순위:
      1. -ConnectionString 파라미터
      2. tools/.db-config.json  { "ConnectionString": "..." }

.PARAMETER ProgramId
    프로그램 ID  예) VJC003

.PARAMETER ProgramNm
    프로그램 명  예) 학사일정관리

.PARAMETER Url
    페이지 URL (taa005m.url → LEFT메뉴 program_url 생성에 사용).
    **ECFF/CORP 등 `apps/.../pages/{한글자폴더}/` 구조**인 경우: 동일 모듈 기존 행처럼 **`/ECFF/CORP/A/`** 처럼
    **시스템/서브시스템/페이지폴더/** 만 넣고 **프로그램 ID(예: vja006)는 url에 넣지 않는다.**
    메뉴 SP가 `url` 뒤에 `program_id`를 이어붙일 때 슬래시 없이 붙으면 `/ecff/corp/vja006` + `VJA006` → **`vja006VJA006`** 깨짐이 난다.

.PARAMETER PageFolder
    (선택) TSX가 위치한 **pages 하위 폴더 한 글자** (예: `A`, `C`, `F`). 지정 시 `-Url`을 무시하고
    `/{SystemCd}/{SubsystemCd}/{PageFolder}/` 형태로 저장 URL을 만든다 (대문자, 끝 슬래시).
    예: `-SystemCd ECFF -SubsystemCd CORP -PageFolder A` → `/ECFF/CORP/A/`

.PARAMETER AppCd
    APP 코드 (기본값: H)

.PARAMETER SystemCd
    시스템 코드  예) ECFF

.PARAMETER SubsystemCd
    부시스템 코드  예) CORP

.PARAMETER EobmuCd
    단위업무 코드  예) VJC

.PARAMETER Seq
    순번 (기본값: 1)

.PARAMETER SortSeq
    정렬 순서 (기본값: 999)

.PARAMETER UserId
    등록자 사번 (기본값: SYSTEM)

.PARAMETER UserIp
    등록자 IP (기본값: 127.0.0.1)

.PARAMETER ConnectionString
    SQL Server 연결 문자열 (생략 시 tools/.db-config.json 에서 읽음)

.PARAMETER DryRun
    실제 DB 저장 없이 생성될 JSON 만 출력

.EXAMPLE
    # ECFF/CORP + pages/A/*.tsx 구조 — Url 대신 PageFolder 권장 (→ /ECFF/CORP/A/)
    .\register-program.ps1 `
        -ProgramId  "VJA006" `
        -ProgramNm  "연구비현황(총괄·내역)" `
        -PageFolder "A" `
        -SystemCd   "ECFF" `
        -SubsystemCd "CORP" `
        -EobmuCd    "VJA"

.EXAMPLE
    # 최소 파라미터 (연결 문자열은 .db-config.json 에서 읽음)
    .\register-program.ps1 `
        -ProgramId  "VJC003" `
        -ProgramNm  "학사일정관리" `
        -Url        "/ECFF/CORP/C/" `
        -SystemCd   "ECFF" `
        -SubsystemCd "CORP" `
        -EobmuCd    "VJC"

    # 연결 문자열 직접 지정
    .\register-program.ps1 `
        -ConnectionString "Server=<DB_SERVER>;Database=appdb1;User Id=...;Password=...;" `
        -ProgramId  "VJC003" `
        -ProgramNm  "학사일정관리" `
        -Url        "/ECFF/CORP/C/" `
        -SystemCd   "ECFF" `
        -SubsystemCd "CORP" `
        -EobmuCd    "VJC"

    # JSON 만 확인 (DB 저장 안 함)
    .\register-program.ps1 -DryRun -ProgramId "VJC003" ...
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ProgramId,

    [Parameter(Mandatory = $true)]
    [string]$ProgramNm,

    [Parameter(Mandatory = $false)]
    [string]$Url = "",

    [Parameter(Mandatory = $false)]
    [string]$PageFolder = "",

    [Parameter(Mandatory = $true)]
    [string]$SystemCd,

    [Parameter(Mandatory = $true)]
    [string]$SubsystemCd,

    [Parameter(Mandatory = $true)]
    [string]$EobmuCd,

    [string]$AppCd      = "H",
    [int]   $Seq         = 1,
    [int]   $SortSeq     = 999,
    [string]$UserId      = "SYSTEM",
    [string]$UserIp      = "127.0.0.1",

    [string]$ConnectionString = "",

    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# UTF-8 출력 설정 (한글 깨짐 방지)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

# ──────────────────────────────────────────────
# 연결 문자열 로드
# ──────────────────────────────────────────────
function Get-ConnectionString {
    param([string]$Param)

    if ($Param -and $Param.Trim() -ne "") { return $Param }

    # tools/.db-config.json 먼저 시도, 없으면 ACME.AI2026 루트(상위 디렉토리) 탐색
    $configPath = Join-Path $PSScriptRoot ".db-config.json"
    if (-not (Test-Path $configPath)) {
        $configPath = Join-Path (Split-Path $PSScriptRoot -Parent) ".db-config.json"
    }
    if (Test-Path $configPath) {
        $cfg = Get-Content $configPath -Raw | ConvertFrom-Json
        if ($cfg.ConnectionString) { return $cfg.ConnectionString }
    }

    throw @"
연결 문자열이 없습니다.
  방법 1) -ConnectionString "Server=...;Database=appdb1;..." 파라미터 사용
  방법 2) tools/.db-config.json 파일 생성 (gitignore 적용됨)
           { "ConnectionString": "Server=...;Database=appdb1;..." }
"@
}

# ──────────────────────────────────────────────
# SP 호출
# ──────────────────────────────────────────────
function Invoke-SP {
    param(
        [System.Data.SqlClient.SqlConnection]$Conn,
        [string]$SpName,
        [hashtable]$Params
    )

    $cmd = $Conn.CreateCommand()
    $cmd.CommandType = [System.Data.CommandType]::StoredProcedure
    $cmd.CommandText  = $SpName
    $cmd.CommandTimeout = 60

    foreach ($kv in $Params.GetEnumerator()) {
        $p = $cmd.Parameters.AddWithValue($kv.Key, $kv.Value)
    }

    return $cmd.ExecuteNonQuery()
}

# ──────────────────────────────────────────────
# Url 결정 및 안전 검증 (taa005m.url → LEFT메뉴 program_url)
# ──────────────────────────────────────────────
$pf = if ([string]::IsNullOrWhiteSpace($PageFolder)) { "" } else { $PageFolder.Trim().Trim('/') }
if ($pf -ne "") {
    $Url = "/{0}/{1}/{2}/" -f $SystemCd.Trim().ToUpperInvariant(), $SubsystemCd.Trim().ToUpperInvariant(), $pf.ToUpperInvariant()
}
else {
    $Url = if ($null -eq $Url) { "" } else { $Url.Trim() }
    if ([string]::IsNullOrWhiteSpace($Url)) {
        throw "Url 이 비어 있습니다. -Url '...' 을 지정하거나 -PageFolder (예: A) 를 사용하세요."
    }
}

$pathNoQuery = ($Url -split '\?')[0].Trim()
$segs = $pathNoQuery.Trim('/').Split('/', [System.StringSplitOptions]::RemoveEmptyEntries)
if ($segs.Count -gt 0) {
    $lastSeg = $segs[$segs.Count - 1]
    if ($lastSeg.Equals($ProgramId, [System.StringComparison]::OrdinalIgnoreCase)) {
        Write-Warning @"
Url 마지막 세그먼트가 ProgramId('$ProgramId')와 같습니다. 메뉴 SP가 url 뒤에 program_id를 슬래시 없이 붙이면 '...vja006VJA006' 처럼 깨질 수 있습니다.
권장: '/ECFF/CORP/A/' 형태(페이지 폴더 + 끝 슬래시) 또는 -PageFolder A 사용.
"@
    }
}

# ──────────────────────────────────────────────
# JSON 빌드
# ──────────────────────────────────────────────
$today    = (Get-Date).ToString("yyyy-MM-ddT00:00:00")
$farFuture = "2099-12-31T00:00:00"

# 1) 프로그램 등록 JSON  (UAC001Dto 구조)
$programDto = [ordered]@{
    AppCd       = $AppCd
    SystemCd     = $SystemCd
    SubsystemCd  = $SubsystemCd
    EobmuCd      = $EobmuCd
    ProgramId    = $ProgramId
    ProgramNm    = $ProgramNm
    Url          = $Url
    Seq          = $Seq
    SortSeq      = $SortSeq
    DispYn       = $true
    SayongYn     = $true
    MobileYn     = $true      # 모바일 (필수 체크)
    KorYn        = $false
    Bigo1Yn      = $true      # 신규 (필수 체크)
    Bigo2Yn      = $true      # 외부 → oebu_yn (필수 체크)
    GaeinPrintYn = $false
    GaeinExcelYn = $false
    LogYeoeYn    = $false
    GroupwareYn  = $false
    ProgramFrDt  = $today
    ProgramToDt  = $farFuture
    Id           = $UserId
    Ip           = $UserIp
}
$programJson = ConvertTo-Json @($programDto) -Compress

# 2) EE001U Role별프로그램등록 — taa009m (UI 페이지와 동일한 SP 사용)
#    차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장
#    파라미터: @role_id, @program_id, @app_cd, @seq, @ip, @id

# ──────────────────────────────────────────────
# DryRun: JSON 출력 후 종료
# ──────────────────────────────────────────────
if ($DryRun) {
    Write-Host "`n[DryRun] ▶ 프로그램 등록 JSON:" -ForegroundColor Cyan
    Write-Host $programJson
    Write-Host "`n[DryRun] ▶ EE001U Role별프로그램등록 파라미터:" -ForegroundColor Cyan
    Write-Host "  role_id=$("EE001U")  program_id=$ProgramId  app_cd=$AppCd  seq=$Seq"
    Write-Host "`n[DryRun] DB 저장 없이 종료합니다." -ForegroundColor Yellow
    exit 0
}

# ──────────────────────────────────────────────
# DB 실행
# ──────────────────────────────────────────────
$connStr = Get-ConnectionString -Param $ConnectionString
$conn    = New-Object System.Data.SqlClient.SqlConnection($connStr)

$r1 = -1
$r2 = -1

try {
    $conn.Open()
    Write-Host "DB 연결 성공" -ForegroundColor Green

    # ── Step 1: 프로그램 등록 ──
    Write-Host "`n[1/2] 프로그램 등록 중..." -ForegroundColor Cyan
    Write-Host "  ProgramId : $ProgramId"
    Write-Host "  ProgramNm : $ProgramNm"
    Write-Host "  Url       : $Url"

    $r1 = Invoke-SP -Conn $conn `
        -SpName "appdb1.차세대_부속_시스템관리_프로그램등록_프로그램등록_저장" `
        -Params @{
            json      = $programJson
            rowstate  = "C"
            id        = $UserId
            ip        = $UserIp
        }
    Write-Host "  결과: $r1 행 처리됨" -ForegroundColor Green

    # ── Step 2: EE001U Role별프로그램등록 (taa009m) ──
    Write-Host "`n[2/2] EE001U Role별프로그램등록 중..." -ForegroundColor Cyan
    Write-Host "  RoleId    : EE001U"
    Write-Host "  ProgramId : $ProgramId"

    $r2 = Invoke-SP -Conn $conn `
        -SpName "appdb1.차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장" `
        -Params @{
            role_id    = "EE001U"
            program_id = $ProgramId
            app_cd    = $AppCd
            seq        = $Seq
            ip         = $UserIp
            id         = $UserId
        }
    Write-Host "  결과: $r2 행 처리됨" -ForegroundColor Green

    Write-Host "`n완료: [$ProgramId] 프로그램 등록 + EE001U Role 등록 성공`n" -ForegroundColor Green
}
catch {
    Write-Host "`n오류 발생: $_" -ForegroundColor Red
    exit 1
}
finally {
    if ($conn.State -eq [System.Data.ConnectionState]::Open) {
        $conn.Close()
    }
}
