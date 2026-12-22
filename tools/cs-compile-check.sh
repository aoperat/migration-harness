#!/usr/bin/env bash
# cs-compile-check.sh — 화면(TOBE_ID) 백엔드 C# 실컴파일 검사 (GC-031, migrate-asis Step 3.5)
#
# 사용법: bash tools/cs-compile-check.sh <TOBE_ROOT> <TOBE_ID> [TIMEOUT_SEC=300]
#
# 왜 LSP 가 아니라 컴파일인가:
#   OMC lsp_diagnostics_directory 는 확장자 기본값이 .ts/.tsx/.js/.jsx 뿐이라 .cs 를 한 파일도 검사하지 않는다
#   (lsp-aggregator.ts). omnisharp 를 설치해도 마찬가지 — "C# 오류 0건"은 검사 0건의 착시였다.
#   화면이 속한 업무 프로젝트(.csproj) 하나만 빌드하면 수~수십 초에 실제 CS 오류를 얻는다.
#
# 동작:
#   0) TOBE_ROOT 존재·TOBE_ID 형식 검사
#   1) {TOBE_ID}Controller|Service|Repository|Dto.cs 를 정확한 파일명으로 찾는다 (SRK005 가 SRK005_01 을 잡지 않음)
#      0건이면 {TOBE_ID}*.cs 느슨 재탐색 → 있으면 nonstandard-names (이름 오타 = 백엔드 없음으로 뭉개지 않음)
#   2) 각 파일에서 상위로 올라가며 가장 가까운 *.csproj(파일)를 찾는다 (중첩 구조 처리, 같은 폴더 2개면 ambiguous)
#      csproj 조상이 없거나, csproj 의 실제 Compile 항목(msbuild -getItem)에 없는 파일 → orphan-file
#   3) 직접 ProjectReference 의 소스가 그 obj DLL 보다 새로우면(stale) 참조 프로젝트를 먼저 증분 빌드
#   4) dotnet build <csproj> --no-restore --no-dependencies --no-incremental
#      (--no-incremental 필수: 입력 mtime 이 obj dll 보다 이르면 CoreCompile 을 건너뛰어 오류가 가려진다 — 리뷰 재현)
#      참조 산출물이 없으면(CS0006) 1회만 의존 포함 재시도
#   5) error 라인을 이 화면 파일(OWN) / 그 외(OTHER) 로 분류 — 수정 대상은 OWN 만
#
# 출력 마지막 줄(파싱용, 색코드 없음):
#   CS_COMPILE_SUMMARY ran=0|1 own_errors=N other_errors=N projects=N elapsed=Ns reason=<REASON>
#   REASON: ok | masked-by-other | orphan-file | nonstandard-names | no-cs-files | no-csproj | ambiguous-csproj
#           | timeout | restore-needed | dotnet-missing | bad-root | bad-args
#   · ✅ 통과는 ran=1 own=0 other=0 reason=ok 뿐이다.
#   · masked-by-other : 다른 파일 오류만 있고 이 화면 오류 0 — 선행 단계 오류가 본문 진단을 막아 이 화면 오류가 가려졌을 수 있음(판정 불가)
#   · orphan-file     : 이 화면 .cs 가 어떤 csproj 에도 컴파일되지 않음 — 솔루션 빌드에서도 빠져 런타임 404
# 시간상자(GC-023 계승): 빌드 명령마다 timeout 1회, 무응답이면 재시도 없이 ran=0.

set -u
TOBE_ROOT_IN="${1:-}"
TOBE_ID="${2:-}"
TIMEOUT_SEC="${3:-300}"

summary() {  # ran own other projects elapsed reason
  echo "CS_COMPILE_SUMMARY ran=$1 own_errors=$2 other_errors=$3 projects=$4 elapsed=$5s reason=$6"
  exit 0
}

START=$(date +%s)
el() { echo $(( $(date +%s) - START )); }

if [ -z "$TOBE_ROOT_IN" ] || [ -z "$TOBE_ID" ]; then
  echo "사용법: bash tools/cs-compile-check.sh <TOBE_ROOT> <TOBE_ID> [TIMEOUT_SEC]"
  summary 0 0 0 0 0 bad-args
fi
if ! printf '%s' "$TOBE_ID" | grep -qE '^[A-Za-z0-9_]+$'; then
  echo "TOBE_ID 형식 오류: '$TOBE_ID' (영숫자·밑줄만 허용)"
  summary 0 0 0 0 0 bad-args
fi
if ! command -v dotnet >/dev/null 2>&1; then
  echo "dotnet CLI 없음"
  summary 0 0 0 0 0 dotnet-missing
fi

# Windows 경로(C:\...) → 슬래시 경로
if command -v cygpath >/dev/null 2>&1; then
  TOBE_ROOT=$(cygpath -m "$TOBE_ROOT_IN")
else
  TOBE_ROOT=$(printf '%s' "$TOBE_ROOT_IN" | sed 's#\\#/#g')
fi
TOBE_ROOT="${TOBE_ROOT%/}"
if [ ! -d "$TOBE_ROOT" ]; then
  echo "TOBE_ROOT 디렉터리 없음: $TOBE_ROOT"
  summary 0 0 0 0 0 bad-root
fi
export DOTNET_CLI_UI_LANGUAGE=en
export DOTNET_NOLOGO=1
BUILD_FLAGS=(--no-restore -v q -clp:NoSummary -nodeReuse:false -tl:off)
lc() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

PRUNE=( \( -path '*/80.Client' -o -path '*/node_modules' -o -path '*/bin' -o -path '*/obj' -o -path '*/.git' -o -path '*/.vs' -o -path '*/.vshistory' \) -prune -o )

# 1) 이 화면의 C# 파일 (정확한 파일명)
mapfile -t CS_FILES < <(find "$TOBE_ROOT" "${PRUNE[@]}" \
  -type f \( -name "${TOBE_ID}Controller.cs" -o -name "${TOBE_ID}Service.cs" -o -name "${TOBE_ID}Repository.cs" -o -name "${TOBE_ID}Dto.cs" \) \
  -print 2>/dev/null)

if [ "${#CS_FILES[@]}" -eq 0 ]; then
  # 느슨 재탐색 — 이름 오타(Dtos.cs / .Service.cs / 'Dto .cs' / Cotnroller)를 "백엔드 없음"으로 뭉개지 않는다
  mapfile -t LOOSE < <(find "$TOBE_ROOT" "${PRUNE[@]}" -type f -iname "${TOBE_ID}*.cs" -print 2>/dev/null \
    | grep -viE "/${TOBE_ID}_[0-9]" || true)
  if [ "${#LOOSE[@]}" -gt 0 ]; then
    echo "표준 파일명(${TOBE_ID}Controller/Service/Repository/Dto.cs) 없음 — 비표준 이름 파일 존재:"
    printf '  NONSTANDARD %s\n' "${LOOSE[@]}"
    summary 0 0 0 0 "$(el)" nonstandard-names
  fi
  echo "대상 C# 파일 없음 (${TOBE_ID}Controller/Service/Repository/Dto.cs) — 출력전용(backendSkip) 페이지이거나 미생성"
  summary 0 0 0 0 "$(el)" no-cs-files
fi
echo "대상 파일 ${#CS_FILES[@]}개:"
printf '  %s\n' "${CS_FILES[@]}"

# 2) 가장 가까운 csproj (파일만, 같은 폴더 2개 이상이면 모호)
declare -A PROJ_SET=()
declare -A FILE_PROJ=()
ORPHANS=()
for f in "${CS_FILES[@]}"; do
  d=$(dirname "$f"); found=""
  while [ -n "$d" ] && [ "${#d}" -ge "${#TOBE_ROOT}" ]; do
    mapfile -t ps < <(find "$d" -maxdepth 1 -type f -name '*.csproj' -print 2>/dev/null)
    if [ "${#ps[@]}" -gt 1 ]; then
      echo "같은 폴더에 csproj ${#ps[@]}개 — 판정 불가: $d"
      summary 0 0 0 0 "$(el)" ambiguous-csproj
    fi
    if [ "${#ps[@]}" -eq 1 ]; then found="${ps[0]}"; break; fi
    [ "$d" = "$TOBE_ROOT" ] && break
    d=$(dirname "$d")
  done
  if [ -z "$found" ]; then ORPHANS+=("$f"); else PROJ_SET["$found"]=1; FILE_PROJ["$f"]="$found"; fi
done
if [ "${#PROJ_SET[@]}" -eq 0 ]; then
  printf '  ORPHAN_FILE %s (csproj 조상 없음)\n' "${ORPHANS[@]}"
  summary 0 0 0 0 "$(el)" no-csproj
fi

# 2-b) 실제 Compile 포함 여부 — csproj 조상이 있어도 <Compile Remove> 등으로 빠질 수 있다
for proj in "${!PROJ_SET[@]}"; do
  ITEMS=$(timeout -k 10 120 dotnet msbuild "$proj" -getItem:Compile -nologo 2>/dev/null | sed 's#\\\\#/#g' | tr '[:upper:]' '[:lower:]')
  if [ -z "$ITEMS" ]; then echo "  (Compile 항목 조회 실패 — 포함 검사 생략: $proj)"; continue; fi
  for f in "${!FILE_PROJ[@]}"; do
    [ "${FILE_PROJ[$f]}" = "$proj" ] || continue
    printf '%s' "$ITEMS" | grep -qF "\"$(lc "$f")\"" || ORPHANS+=("$f")
  done
done
if [ "${#ORPHANS[@]}" -gt 0 ]; then
  printf '  ORPHAN_FILE %s\n' "${ORPHANS[@]}"
  echo "이 화면 파일이 어떤 csproj 에도 컴파일되지 않는다 — 폴더 위치 확인 (중첩 모듈은 {모듈}/{Acme.App.X.Y}/Controllers/...)"
  summary 0 0 0 "${#PROJ_SET[@]}" "$(el)" orphan-file
fi

OWN_RE="[\\\\/]${TOBE_ID}(Controller|Service|Repository|Dto)\\.cs\\("
OWN=0; OTHER=0; RAN=1; REASON=ok
for proj in "${!PROJ_SET[@]}"; do
  pdir=$(dirname "$proj")

  # 3) 직접 참조 프로젝트 stale 검사 → 참조만 먼저 증분 빌드
  while IFS= read -r inc; do
    [ -z "$inc" ] && continue
    ref=$(realpath -m "$pdir/$(printf '%s' "$inc" | sed 's#\\#/#g')" 2>/dev/null)
    [ -n "$ref" ] && [ -f "$ref" ] || continue
    rdir=$(dirname "$ref"); rname=$(basename "$ref" .csproj)
    rdll=$(find "$rdir/obj" -type f -name "${rname}.dll" -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    if [ -z "$rdll" ] || [ -n "$(find "$rdir" "${PRUNE[@]}" -type f \( -name '*.cs' -o -name '*.csproj' \) -newer "$rdll" -print -quit 2>/dev/null)" ]; then
      echo "  참조 stale → 먼저 빌드: $ref"
      timeout -k 10 "$TIMEOUT_SEC" dotnet build "$ref" "${BUILD_FLAGS[@]}" >/dev/null 2>&1
      [ $? -eq 124 ] && { echo "  ⏱ 참조 빌드 timeout"; RAN=0; REASON=timeout; }
    fi
  done < <(grep -oE '<ProjectReference[^>]*Include="[^"]+"' "$proj" | sed -E 's/.*Include="([^"]+)"/\1/')
  [ "$RAN" -eq 0 ] && continue

  # 4) 이 프로젝트만 전체 재컴파일
  echo "▶ 컴파일: $proj (timeout ${TIMEOUT_SEC}s)"
  OUT=$(timeout -k 10 "$TIMEOUT_SEC" dotnet build "$proj" "${BUILD_FLAGS[@]}" --no-dependencies --no-incremental 2>&1); RC=$?
  if [ $RC -eq 124 ]; then echo "  ⏱ timeout"; RAN=0; REASON=timeout; continue; fi
  if printf '%s' "$OUT" | grep -qE 'error CS0006|error MSB3202'; then
    echo "  참조 산출물 없음 → 의존 포함 1회 재시도"
    OUT=$(timeout -k 10 "$TIMEOUT_SEC" dotnet build "$proj" "${BUILD_FLAGS[@]}" --no-incremental 2>&1); RC=$?
    if [ $RC -eq 124 ]; then echo "  ⏱ timeout"; RAN=0; REASON=timeout; continue; fi
  fi
  if printf '%s' "$OUT" | grep -qE 'NETSDK1004|project\.assets\.json'; then
    echo "  restore 필요 (project.assets.json 없음) — dotnet restore 후 재실행"
    RAN=0; REASON=restore-needed; continue
  fi
  # error 라인 중복 제거(MSBuild 는 같은 오류를 두 번 찍을 수 있음), 프로젝트 태그 [..csproj] 제거
  ERRS=$(printf '%s\n' "$OUT" | grep -E ': error [A-Za-z]+[0-9]+:' | sed -E 's/ \[[^]]*\.csproj\]$//' | sort -u)
  if [ -n "$ERRS" ]; then
    O=$(printf '%s\n' "$ERRS" | grep -cE "$OWN_RE" || true)
    T=$(printf '%s\n' "$ERRS" | grep -c . || true)
    OWN=$((OWN + O)); OTHER=$((OTHER + T - O))
    printf '%s\n' "$ERRS" | grep -E "$OWN_RE" | sed 's/^/OWN_ERROR /'
    printf '%s\n' "$ERRS" | grep -vE "$OWN_RE" | head -20 | sed 's/^/OTHER_ERROR /'
  elif [ $RC -ne 0 ]; then
    # 오류 라인 없이 실패 — 원인 파악용 꼬리 출력, other 로 1건 계상(→ masked-by-other, 통과 아님)
    echo "  빌드 실패(오류 라인 없음, rc=$RC) — 출력 꼬리:"; printf '%s\n' "$OUT" | tail -10 | sed 's/^/    /'
    OTHER=$((OTHER + 1))
  else
    echo "  ✔ 오류 0"
  fi
done

# 다른 파일 오류가 있고 이 화면 오류가 0이면 "통과"가 아니다 — Roslyn 은 선행 단계(문법·선언) 오류가 있으면
# 메서드 본문 진단을 생략하므로 이 화면의 의미 오류가 가려질 수 있다 (합성 테스트로 실측).
if [ "$REASON" = ok ] && [ "$OWN" -eq 0 ] && [ "$OTHER" -gt 0 ]; then REASON=masked-by-other; fi

summary "$RAN" "$OWN" "$OTHER" "${#PROJ_SET[@]}" "$(el)" "$REASON"
