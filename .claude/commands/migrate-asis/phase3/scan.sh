#!/usr/bin/env bash
# =============================================================
# phase3/scan.sh — Phase 3 프로그램 자동 검증 스캔
# 사용법: bash scan.sh <TOBE_ID> [--since] [--fail]
# 예시:   bash scan.sh VJC003
#         bash scan.sh VJC003 --since   (마지막 스캔 이후 변경 파일만)
#         bash scan.sh VJC003 --fail    (FAIL 항목만 출력)
# =============================================================

# grep -P 는 UTF-8 로케일이 아니면 "supports only unibyte and UTF-8 locales" 로 조용히 실패해
# '존재해야 하는' 규칙이 전부 FAIL(Critical) 오탐이 된다 (GC-086: THD019~022 실측, pass 61 vs 정상 130대).
# 호출자(그래프·익스포트 게이트·수동)의 환경과 무관하게 여기서 고정한다.
export LC_ALL=C.UTF-8 LANG=C.UTF-8

TOBE_ID="${1:-}"
INCREMENTAL=false
FAIL_ONLY=false
for _arg in "${@:2}"; do
    [ "$_arg" = "--since" ] && INCREMENTAL=true
    [ "$_arg" = "--fail"  ] && FAIL_ONLY=true
done

if [ -z "$TOBE_ID" ]; then
    echo "사용법: bash scan.sh <TOBE_ID> [--since] [--fail]"
    echo "예시:   bash scan.sh VJC003"
    echo "        bash scan.sh VJC003 --since  (마지막 스캔 이후 변경 파일만)"
    echo "        bash scan.sh VJC003 --fail   (FAIL 항목만 출력)"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG_FILE="${SCRIPT_DIR}/../config.md"

# ── 색상 ────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

# ── config.md 파싱 ──────────────────────────────────────────
if [ ! -f "$CONFIG_FILE" ]; then
    echo -e "${RED}오류:${NC} config.md 없음 — config.md.example 복사 후 경로 설정 필요"
    exit 1
fi

get_cfg() { grep "| $1 |" "$CONFIG_FILE" | head -1 | cut -d'|' -f3 | tr -d ' \r'; }

win_to_unix() {
    local p
    p=$(echo "$1" | tr '\\' '/')
    local drive
    drive=$(echo "${p:0:1}" | tr 'A-Z' 'a-z')
    echo "/${drive}${p:2}"
}

TOBE_ROOT_WIN=$(get_cfg "TOBE_ROOT")
TOBE_ROOT=$(win_to_unix "$TOBE_ROOT_WIN")

if [ -z "$TOBE_ROOT_WIN" ] || [ ! -d "$TOBE_ROOT" ]; then
    echo -e "${RED}오류:${NC} TOBE_ROOT 경로를 찾을 수 없습니다: ${TOBE_ROOT_WIN}"
    exit 1
fi

# ── DB 연계 초기화 (graceful degradation) ──────────────────
DB_WIN=$(get_cfg "DB_PATH")
DB=""
USE_DB=false
if [ -n "$DB_WIN" ]; then
    DB=$(win_to_unix "$DB_WIN")
    if command -v sqlite3 &>/dev/null && [ -f "$DB" ]; then
        USE_DB=true
    fi
fi

# ── --fail 모드: stdout 캡처 후 FAIL 항목만 필터링 ──────────
if [ "$FAIL_ONLY" = true ]; then
    _TMPOUT=$(mktemp)
    exec 3>&1 1>"$_TMPOUT"
    _filter_fail() {
        head -10 "$_TMPOUT" >&3
        awk '
            /FAIL/ { print; ctx=1; next }
            ctx && /^     /  { print; next }
            { ctx=0 }
        ' "$_TMPOUT" >&3
        echo "" >&3
        tail -7 "$_TMPOUT" >&3
        rm -f "$_TMPOUT"
    }
    trap '_filter_fail' EXIT
fi

# ── 파일 탐색 ───────────────────────────────────────────────
echo -e "${BOLD}${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${CYAN}  Phase 3 자동 스캔: ${TOBE_ID}${NC}"
echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════╝${NC}"
echo ""
echo -e "TOBE_ROOT: ${TOBE_ROOT_WIN}"
echo ""

# TSX 파일 (메인 + 서브페이지 전체)
mapfile -t TSX_FILES < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.tsx" 2>/dev/null)
# 팝업 TSX (onClose prop 선언 보유 — P suffix/pop/ 없이 같은 레벨에 배치)
# grep 패턴: onClose prop 선언(?: .:,)으로 한정 — 주석 내 onClose 오탐 방지
mapfile -t POP_FILES < <(
  for f in "${TSX_FILES[@]}"; do
    grep -qP '\bonClose\b\s*[?]?\s*[.:(,)\}]' "$f" 2>/dev/null && echo "$f"
  done
)
# 일반(비팝업) TSX
mapfile -t NORM_FILES < <(
  for f in "${TSX_FILES[@]}"; do
    grep -qP '\bonClose\b\s*[?]?\s*[.:(,)\}]' "$f" 2>/dev/null || echo "$f"
  done
)

# CS 파일들
mapfile -t CS_ALL   < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.cs" 2>/dev/null)
mapfile -t REPO_ARR < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}Repository.cs" 2>/dev/null)
mapfile -t DTO_ARR  < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*Dto.cs" 2>/dev/null)

# SP/SQL 파일 (파일명 기반)
mapfile -t SP_FILES < <(find "$TOBE_ROOT" -type f \( -iname "*${TOBE_ID}*.sql" \) 2>/dev/null)
# SP가 .sql이 아닌 경우: CS 파일에서 exec 구문이 있는 파일 전체 포함 (CS_ALL로 커버)

# ── 증분 스캔: --since 옵션 처리 ───────────────────────────
if [ "$INCREMENTAL" = true ] && [ "$USE_DB" = true ]; then
    LAST_SCAN=$(sqlite3 "$DB" \
      "SELECT updated_at FROM tracker WHERE tobe_id='${TOBE_ID}';" 2>/dev/null || true)
    if [ -n "$LAST_SCAN" ]; then
        echo -e "${YELLOW}증분 스캔:${NC} ${LAST_SCAN} 이후 변경 파일만 대상"
        REF_FILE=$(mktemp)
        touch -d "$LAST_SCAN" "$REF_FILE" 2>/dev/null || true
        mapfile -t TSX_FILES  < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.tsx" -newer "$REF_FILE" 2>/dev/null)
        mapfile -t POP_FILES  < <(
          for f in "${TSX_FILES[@]}"; do
            grep -ql "onClose" "$f" 2>/dev/null && echo "$f"
          done
        )
        mapfile -t NORM_FILES < <(
          for f in "${TSX_FILES[@]}"; do
            grep -ql "onClose" "$f" 2>/dev/null || echo "$f"
          done
        )
        mapfile -t CS_ALL     < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.cs" -newer "$REF_FILE" 2>/dev/null)
        mapfile -t REPO_ARR   < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}Repository.cs" -newer "$REF_FILE" 2>/dev/null)
        mapfile -t DTO_ARR    < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*Dto.cs" -newer "$REF_FILE" 2>/dev/null)
        mapfile -t SP_FILES   < <(find "$TOBE_ROOT" -type f \( -iname "*${TOBE_ID}*.sql" \) -newer "$REF_FILE" 2>/dev/null)
        rm -f "$REF_FILE"
    else
        echo -e "${YELLOW}증분 스캔:${NC} tracker에 이전 스캔 기록 없음 — 전체 스캔으로 진행"
    fi
fi

echo -e "TSX 파일: ${#TSX_FILES[@]}개 (팝업: ${#POP_FILES[@]}개)"
echo -e "CS 파일:  ${#CS_ALL[@]}개"
echo -e "SQL 파일: ${#SP_FILES[@]}개"
echo ""

# ── 카운터 ─────────────────────────────────────────────────
PASS=0; FAIL=0; SKIP=0; CRIT_HIGH=0

_pass() { echo -e "  ${GREEN}PASS${NC} $1"; ((PASS++)); }
_fail() {
    echo -e "  ${RED}FAIL${NC} [$1] $2"; ((FAIL++))
    case "$1" in Critical|High) ((CRIT_HIGH++));; esac
}
_skip() { echo -e "  ${YELLOW}SKIP${NC} $1 (파일 없음)"; ((SKIP++)); }

# DB 연계: FAIL 시 known_issues KI 자동 조회
_fail_ki() {
    local sev="$1" label="$2" keyword="$3"
    echo -e "  ${RED}FAIL${NC} [$sev] $label"
    ((FAIL++))
    case "$sev" in Critical|High) ((CRIT_HIGH++));; esac
    if [ "$USE_DB" = true ] && [ -n "$keyword" ]; then
        sqlite3 "$DB" \
          "SELECT '         → ' || ki_no || ': ' || title
             FROM known_issues
            WHERE keywords LIKE '%${keyword}%' AND status='active'
            ORDER BY ki_no LIMIT 3;" 2>/dev/null || true
    fi
}

# KI 키워드 포함 래퍼 — pattern이 없어야 PASS
check_absent_ki() {
    local sev="$1" label="$2" pattern="$3" keyword="$4"; shift 4
    if [ "$#" -eq 0 ] || [ -z "${1:-}" ]; then _skip "$label"; return; fi
    local hit
    hit=$(grep -rn -P "$pattern" "$@" 2>/dev/null || true)
    if [ -n "$hit" ]; then
        _fail_ki "$sev" "$label" "$keyword"
        echo "$hit" | head -3 | sed 's/^/         /'
    else
        _pass "$label"
    fi
}

# KI 키워드 포함 래퍼 — pattern이 있어야 PASS
check_present_ki() {
    local sev="$1" label="$2" pattern="$3" keyword="$4"; shift 4
    if [ "$#" -eq 0 ] || [ -z "${1:-}" ]; then _skip "$label"; return; fi
    local hit
    hit=$(grep -rn -P "$pattern" "$@" 2>/dev/null || true)
    if [ -z "$hit" ]; then
        _fail_ki "$sev" "$label" "$keyword"
    else
        _pass "$label"
    fi
}

# pattern이 없어야 PASS
check_absent() {
    local sev="$1" label="$2" pattern="$3"; shift 3
    if [ "$#" -eq 0 ] || [ -z "${1:-}" ]; then _skip "$label"; return; fi
    local hit
    hit=$(grep -rn -P "$pattern" "$@" 2>/dev/null || true)
    if [ -n "$hit" ]; then
        _fail "$sev" "$label"
        echo "$hit" | head -3 | sed 's/^/         /'
    else
        _pass "$label"
    fi
}

# pattern이 있어야 PASS
check_present() {
    local sev="$1" label="$2" pattern="$3"; shift 3
    if [ "$#" -eq 0 ] || [ -z "${1:-}" ]; then _skip "$label"; return; fi
    local hit
    hit=$(grep -rn -P "$pattern" "$@" 2>/dev/null || true)
    if [ -z "$hit" ]; then
        _fail "$sev" "$label"
    else
        _pass "$label"
    fi
}

# ============================================================
# 🔴 Critical — 빌드 오류 · 런타임 crash
# ============================================================
echo -e "${BOLD}${RED}🔴 Critical${NC}"

# Repository using Acme.App.Dac
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_present_ki "Critical" "Repository: using Acme.App.Dac 존재" \
        "using\s+Acme\.App\.Dac" "AppDac" "${REPO_ARR[@]}"
else
    _skip "Repository: using Acme.App.Dac (Repository.cs 없음)"
fi

# DTO nullable: public string 뒤에 ? 없는 것
if [ ${#DTO_ARR[@]} -gt 0 ]; then
    check_absent_ki "Critical" "DTO: 모든 프로퍼티 nullable (? 누락 없음)" \
        "public\s+(string|int|decimal|bool|DateTime|long|double|float)\s+\w+\s*\{" "DTO nullable" "${DTO_ARR[@]}"
    check_present_ki "Critical" "DTO: JsonIgnore(WhenWritingNull) 존재" \
        "JsonIgnoreCondition\.WhenWritingNull" "JsonIgnore" "${DTO_ARR[@]}"
fi

# GridCtrl 금지 props
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    # DevExtreme Chart 계열(<Chart/<PieChart 등)의 dataSource는 정당한 표준(testpages/Chart1.tsx 참조)
    # — GridCtrl 금지 규칙이 차트+그리드 혼합 페이지에서 오탐하지 않도록 Chart 줄은 제외 (2026-06-10 SIB013 오탐)
    check_absent_ki "Critical" "GridCtrl: dataSource prop 금지" \
        "^(?!.*<\w*Chart\b).*\bdataSource\s*=" "GridCtrl" "${TSX_FILES[@]}"
    check_absent "Critical" "GridCtrl: selection={{ 금지 (selectionType 사용)" \
        "selection\s*=\s*\{\{" "${TSX_FILES[@]}"
    # 함수(() =>·function)·JSX/Fragment(<)만 위반 — 배열을 담은 변수 참조 ={varName}는 정당 (2026-07-28 SOA005 오탐)
    check_absent "Critical" "GridCtrl: renderBeforeButtons에 함수·Fragment 전달 금지" \
        "renderBeforeButtons\s*=\s*\{\s*(\(|function\b|<)" "${TSX_FILES[@]}"
fi

# useNativeFormValidation 인자 없는 호출
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "useNativeFormValidation: 반드시 { onValid } 인자 포함" \
        "useNativeFormValidation\s*\(\s*\)" "${NORM_FILES[@]}"
fi

# TS 인터페이스 금지 suffix
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "TS 인터페이스: 금지 suffix 없음 (GenerateDto/SaveDto/DeleteDto/DetailDto/RequestDto)" \
        "interface\s+I\w+(GenerateDto|SaveDto|DeleteDto|DetailDto|RequestDto|FormDto|InputDto)" "${TSX_FILES[@]}"
fi

# DevExtreme DataGrid 직접 사용
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent_ki "Critical" "DevExtreme DataGrid 직접 사용 금지 (GridCtrl 사용)" \
        "from\s+['\"]devextreme-react/data-grid['\"]|<DataGrid\s" "DevExtreme" "${TSX_FILES[@]}"
fi

# KI-056: useLocation / useNavigate 직접 사용 금지 (query prop + replaceWith 패턴 사용)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent_ki "Critical" "useLocation / useNavigate 직접 사용 금지 (KI-056: query prop 사용)" \
        "useLocation\s*\(\)|useNavigate\s*\(\)" "useLocation" "${TSX_FILES[@]}"
fi

# KI-079/GC-003: replaceWith params·query prop 키 snake_case 금지 — camelCase 필수 (수령팀 피드백 2026-08-20 SRI020_04)
# 예외 화이트리스트: taa005m 메뉴 등록 파라미터에 이미 snake_case로 등록된 키 (등록된 그대로 읽어야 함)
# 신규 메뉴 파라미터는 camelCase로 등록하므로 이 목록은 늘리지 않는 것이 원칙 (2026-08-20 taa005m 실측 기준)
# (daehag_cd는 taa005m에 1건뿐인데 페이지 간 params로 흔히 오용되는 키라 화이트리스트에서 의도적으로 제외 — SRI020_04 사례)
MENU_PARAM_WL="term_gb|jageob_gb|board_gb|board_name|jiwon_gwanli_gb|gwanli_gb|gwanli_gubun|sigdang_gb|sabeon_gb|gyejeong_gb|gwisog_gb|gigwan_gb|hoegye_gb|saeob_cd|daehag_gb|mojib_cd|ifrm_height|damdang_yn|current_page|r_seq"
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent_ki "High" "TSX: replaceWith params·query 키 snake_case 금지 (KI-079: camelCase 필수)" \
        "query\?\.(?!(?:${MENU_PARAM_WL})\b)[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|(?:[{,(]\s*|^\s*)['\"]?(?!(?:${MENU_PARAM_WL})\b)[a-z][a-z0-9]*(?:_[a-z0-9]+)+['\"]?\s*:(?!:)" \
        "camelCase" "${TSX_FILES[@]}"
fi

# GC-004: IDataGridForwardRefProps 잘못된 import 경로 — '@shared/lib/types'에 미존재 → 빌드 실패
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "TSX: IDataGridForwardRefProps는 @shared/lib/interface/devextreme/grid에서 import (@shared/lib/types 금지)" \
        "IDataGridForwardRefProps[^\n]*@shared/lib/types" "${TSX_FILES[@]}"
fi

# GC-012/KI-081: 폐기 예정 AAA16U componentCode·타입 — SosogSearch(type:'aaa16u')로 변환
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent_ki "High" "TSX: componentCode=AAA16U·IAAA16UGrid01Dto 금지 (KI-081: SosogSearch + type:'aaa16u')" \
        "componentCode=[\"']AAA16U[\"']|IAAA16UGrid01Dto" "AAA16U" "${TSX_FILES[@]}"
fi

# GC-009: openTab/window.open/window.opener 금지 — replaceWith·DynamicModal 표준
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "High" "TSX: openTab/window.open/window.opener 금지 (replaceWith·openModalWithComponent 사용)" \
        "\bopenTab\s*\(|window\.open\s*\(|window\.opener" "${TSX_FILES[@]}"
fi

# GC-064 ISADMIN-HARDCODED-TSX: 출력물·요청 payload 의 isadmin 고정값 금지 — 페이지별 관리자권한은 시스템이 부여한다.
#   표준: const { globalSelectedMenu } = useGlobal(); const isAdmin = globalSelectedMenu.isAdmin ? '1' : '0';  (수령팀 2026-11-05, TOBE 269파일 관례)
#   백엔드 SP @isadmin 은 Repository 의 dto.CurrentPageIsAdmin (sp-checker Rule 35).
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "High" "TSX: isadmin 고정값 금지 — globalSelectedMenu.isAdmin ? '1' : '0' 사용 (GC-064 ISADMIN-HARDCODED-TSX)" \
        "(?i)^(?!\s*(//|\*)).*\bis_?admin\s*[:=]\s*(true|false|['\"]?[01]['\"]?)\s*(,|;|\}|$)" "${TSX_FILES[@]}"
fi

# GC-008: ButtonCtrl groupId+variant 병기 금지 — groupId가 있으면 variant는 무시되는 죽은 속성
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "TSX: ButtonCtrl groupId와 variant 병기 금지 (groupId 시 variant 무시됨)" \
        "groupId=[\"'][A-Z][A-Z0-9]*[\"'][^>\n]*\bvariant=|\bvariant=[\"'][a-z]+[\"'][^>\n]*groupId=" "${TSX_FILES[@]}"
fi

# GC-008: 인라인 flex 레이아웃 style 금지 — Bootstrap 유틸리티 클래스(d-flex 등) 사용
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "TSX: 인라인 flex style 금지 (style={{display:'flex'…}} → className=d-flex…)" \
        "style=\{\{[^}]*display:\s*['\"]flex['\"]" "${TSX_FILES[@]}"
fi

# GC-016: 인라인 날짜 점 제거 손코딩 금지 — util.removeDot 사용
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "TSX: .replace(/\\./g,'') 손코딩 금지 (util.removeDot 사용)" \
        "\.replace\(/\\\\\./g" "${TSX_FILES[@]}"
fi

# GC-019/KI-082: ASIS @str 구분자 인코딩·디코더 이관 금지 (TSX + C# + SQL)
_STR_ENC_TARGETS=("${TSX_FILES[@]}" "${CS_ALL[@]}" "${SP_FILES[@]}")
if [ ${#_STR_ENC_TARGETS[@]} -gt 0 ]; then
    check_absent_ki "High" "공통: <▤> 구분자 인코딩·str_decoder 이관 금지 (KI-082: 행 배열 + 행별 SP 호출)" \
        "<▤>|\bdiv_str\b|\bcr_str\b|str_decoder" "구분자" "${_STR_ENC_TARGETS[@]}"
fi

# GC-010: _NN 서브페이지는 naming-convention 억제 주석 필수 (lint 통과 불가 → 빌드 게이트)
if [[ "$TOBE_ID" == *_* ]] && [ ${#TSX_FILES[@]} -gt 0 ]; then
    _NN_MAIN_TSX=""
    for _f in "${TSX_FILES[@]}"; do
        [[ "$(basename "$_f")" == "${TOBE_ID}.tsx" ]] && _NN_MAIN_TSX="$_f"
    done
    if [ -n "$_NN_MAIN_TSX" ]; then
        check_present "Low" "TSX: _NN 서브페이지 naming-convention 억제 주석 존재 (GC-010)" \
            "eslint-disable-next-line @typescript-eslint/naming-convention" "$_NN_MAIN_TSX"
    fi
fi

# GC-011: 파일 헤더 AS-IS 주석 (첫 12줄) — 페이지 TSX마다 개별 확인
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    for _f in "${NORM_FILES[@]}"; do
        if head -12 "$_f" 2>/dev/null | grep -qi "AS-IS"; then
            _pass "TSX 헤더: AS-IS 출처 주석 존재 ($(basename "$_f"))"
        else
            _fail "Low" "TSX 헤더: AS-IS 출처 주석 누락 ($(basename "$_f")) — instructions.md 템플릿 (GC-011)"
        fi
    done
fi

# GC-015: Controller 응답 래핑 — ApiActionResultHelper.Ok 필수
mapfile -t _CTRL_ARR < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}Controller.cs" 2>/dev/null)
if [ ${#_CTRL_ARR[@]} -gt 0 ]; then
    check_present "Low" "Controller: ApiActionResultHelper.Ok(\"Success\", ...) 응답 래핑 사용 (GC-015)" \
        "ApiActionResultHelper\.Ok" "${_CTRL_ARR[@]}"
fi

# modal import 경로: @shared/ui/modal 금지 (정식 @shared/ui/pages/modal/DynamicModal)
# Vite 동적 import 실패 → "Failed to resolve import" → 페이지 자체가 안 뜸 (SIB012 사례)
# 직접('@shared/ui/modal') + 서브경로('@shared/ui/modal/DynamicModal', pages/ 누락) 모두 차단.
# 정식 경로 '@shared/ui/pages/modal/…'는 modal 앞이 pages/라 매칭 안 됨 (오탐 없음).
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "modal import 경로: @shared/ui/modal 금지 (정식 @shared/ui/pages/modal/DynamicModal)" \
        '@shared/ui/modal(?:[\x27"]|/)' "${TSX_FILES[@]}"
fi

# [비활성화] dto.Id / dto.Ip / dto.Userid / dto.Clientip 금지
# 전체 코드베이스 검증 결과: 74개 Repository에서 dto.Id를 정상 사용 중 (SMSRepository, JobCommonRepository,
# SAAD01Repository, StudInfoRepository 등). 검사 자체가 실제 표준과 어긋남.
# if [ ${#REPO_ARR[@]} -gt 0 ]; then
#     check_absent_ki "Critical" "Repository: dto.Id / dto.Ip / dto.Userid / dto.Clientip 금지" \
#         "\bdto\.(Id|Ip|Userid|Clientip)\b" "BaseDto" "${REPO_ARR[@]}"
# fi

# popup_registry 미등록 컴포넌트 검증 (DB 연계)
if [ ${#TSX_FILES[@]} -gt 0 ] && [ "$USE_DB" = true ]; then
    pop_imports=$(grep -hP "import\s+\w+Pop\w*\s+from" "${TSX_FILES[@]}" 2>/dev/null \
      | grep -oP "(?<=import\s)\w+Pop\w*" | sort -u || true)
    if [ -n "$pop_imports" ]; then
        pop_fail=0
        while IFS= read -r comp; do
            [ -z "$comp" ] && continue
            found=$(sqlite3 "$DB" \
              "SELECT COUNT(*) FROM popup_registry WHERE tobe_component='${comp}';" 2>/dev/null || echo 0)
            if [ "${found:-0}" -eq 0 ]; then
                _fail "Critical" "팝업 미등록: ${comp} — popup_registry에 없음"
                pop_fail=1
            fi
        done <<< "$pop_imports"
        [ "$pop_fail" -eq 0 ] && _pass "popup_registry: 모든 팝업 컴포넌트 등록 확인"
    else
        _skip "popup_registry 검증 (팝업 import 없음)"
    fi
fi

# §4: create or alter procedure 필수 (로컬 .sql 파일 — MSSQL 연결 없이 조기 검출)
if [ ${#SP_FILES[@]} -gt 0 ]; then
    check_present "Critical" "SP: 'create or alter procedure' 사용 (create procedure 단독 금지)" \
        "create\s+or\s+alter\s+procedure" "${SP_FILES[@]}"
fi

# §12-A: DTO 페이징 파라미터 int? 필수 (string? 금지) — sp-content-rules.md §12
if [ ${#DTO_ARR[@]} -gt 0 ]; then
    check_absent_ki "Critical" "DTO 페이징 파라미터: int? 필수 (string? 금지, §12)" \
        "public\s+string\??\s+(PageNo|PageSize|CurrentPage|CountPerpage)\s*\{" "페이징" "${DTO_ARR[@]}"
fi

# §16-A: Repository에서 BaseDto 미정의 필드 사용 금지 (KI-029) — sp-content-rules.md §16
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent_ki "Critical" "Repository: BaseDto 미정의 필드 (dto.CurrentDeptCd/CurrentDaehagCd 등) 사용 금지 (§16, KI-029)" \
        "\bdto\.(CurrentDeptCd|CurrentDaehagCd|CurrentHagbuCd|CurrentEobmuCd|CurrentEobmuBuCd|CurrentSosogCd)\b" "BaseDto" "${REPO_ARR[@]}"
fi

# §1-1: Repository는 차세대_ TOBE SP만 호출 — 대학행정_/USP_/SF_NS_ 등 ASIS 잔재 SP 직접 호출 금지
# (sp-creation-rules §1-1: TOBE SP는 '차세대_' 접두사 필수. '대학행정_' 1,206건 등은 ASIS 시스템 SP 잔재 —
#  Phase 1이 이를 "기존 TOBE SP 재사용"으로 오판하면 진짜 차세대_ SP가 비어 있는 채로 통과됨. SID005_03 실증.)
# 패턴은 SP 호출 문자열("appdb1.{접두사}")만 매칭 → 주석의 'ASIS USP_...' / '이전 프로시저명' 언급은 따옴표가 없어 오탐 안 됨.
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent_ki "Critical" "Repository: 비표준 SP 호출 금지 (대학행정_/신_대학행정_/USP_/SF_NS_ 등 ASIS 잔재 — 차세대_ TOBE SP만 호출, §1-1)" \
        '"appdb1\.(신_)?(대학행정_|USP_|SF_NS_)' "차세대" "${REPO_ARR[@]}"
fi

# §15: 페이징 SP에 total_count 컬럼 통합 필수 — sp-content-rules.md §15
# 페이징 패턴: OFFSET...FETCH 또는 ROW_NUMBER() BETWEEN
if [ ${#SP_FILES[@]} -gt 0 ]; then
    _pg_sp_fail=()
    for _sp in "${SP_FILES[@]}"; do
        if grep -qiP "(offset\s+.*\s+rows\s+fetch\s+next|row_number\s*\(\s*\)\s+over.*\bbetween\b|row_num\s+between)" "$_sp" 2>/dev/null; then
            if ! grep -qiP "total_count|count\s*\(\s*\*\s*\)\s*over\s*\(\)" "$_sp" 2>/dev/null; then
                _pg_sp_fail+=("$_sp")
            fi
        fi
    done
    if [ ${#_pg_sp_fail[@]} -gt 0 ]; then
        _fail "Critical" "페이징 SP: total_count 컬럼 누락 (§15)"
        printf '         %s\n' "${_pg_sp_fail[@]}" | head -3
    elif [ ${#SP_FILES[@]} -gt 0 ]; then
        _pass "페이징 SP: total_count 컬럼 통합 (§15)"
    fi
fi

# §18: 페이징 SP(OFFSET...FETCH 또는 ROW_NUMBER)에 ORDER BY 필수 — sp-content-rules.md §18
if [ ${#SP_FILES[@]} -gt 0 ]; then
    _order_fail=()
    for _sp in "${SP_FILES[@]}"; do
        if grep -qiP "(offset\s+.*\s+rows\s+fetch\s+next|row_number\s*\(\s*\)\s+over|row_num\s+between)" "$_sp" 2>/dev/null; then
            # 페이징 패턴 직전 10줄 또는 row_number() over(order by ...) 형식에 order by가 있어야 함
            if ! grep -iP "(order\s+by|row_number\s*\(\s*\)\s+over\s*\(\s*order\s+by)" "$_sp" 2>/dev/null | head -1 >/dev/null; then
                _order_fail+=("$_sp")
            fi
        fi
    done
    if [ ${#_order_fail[@]} -gt 0 ]; then
        _fail "Critical" "페이징 SP: ORDER BY 누락 (§18, OFFSET/ROW_NUMBER 페이징 시 정렬 기준 필수)"
        printf '         %s\n' "${_order_fail[@]}" | head -3
    elif [ ${#SP_FILES[@]} -gt 0 ]; then
        _pass "페이징 SP: ORDER BY 존재 (§18)"
    fi
fi

# §12-H: 신규 SP에 페이징 파라미터 선언 자체 금지 — sp-content-rules.md §12
# TOBE는 GridCtrl client-side 페이징 — 신규 SP는 전체 반환. ASIS SP 변환 시 @page_size/@page_no 등
# 페이징 파라미터·OFFSET 블록을 그대로 옮겨오면 안 됨 (수령팀 피드백 2026-07: "페이징 부분 삭제").
# (구 §12추가/@page_no 명명 검사 + §12-E/기본값 검사를 본 검사로 통합 — 선언 자체가 금지이므로 상위 규칙)
if [ ${#SP_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "SP: 페이징 파라미터 선언 금지 (@current_page/@page_size/@page_no/@count_perpage — §12, 신규 SP는 전체 반환)" \
        "@(current_page|page_size|page_no|count_perpage)\s+(int|bigint|smallint|nvarchar|varchar)" "${SP_FILES[@]}"
fi

# SP 명명: 폐기 접두사 생성 금지 — 2024 공식 매핑표 (sp-creation-rules.md §1-2 Step 4, 2026-07-06 정정)
# 일반_→차세대_일반_ / 연구_→차세대_산학_ / 학사행정_→차세대_학사_ / 학사_입시→차세대_입학_
# (신규 생성 .sql만 검사 — Repository의 기존 SP 재사용 호출은 대상 아님)
if [ ${#SP_FILES[@]} -gt 0 ]; then
    check_absent "Critical" "SP 명명: 폐기 접두사 금지 (차세대_일반행정_/차세대_연구_/차세대_학사행정_/차세대_공통행정_ — 공식 매핑표는 일반/산학/학사/공통)" \
        "차세대_(일반행정|연구|학사행정|공통행정)_" "${SP_FILES[@]}"
fi

echo ""

# ============================================================
# 🟡 High — 기능 누락 · 오동작
# ============================================================
echo -e "${BOLD}${YELLOW}🟡 High${NC}"

# sessionStorage 직접 참조
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent_ki "High" "sessionStorage.getItem 직접 참조 금지" \
        "sessionStorage\.getItem" "sessionStorage" "${TSX_FILES[@]}"
fi

# [GC-033] USERINFO-COMBINED-CMP — user.eobmuSosog 는 "11333 11335 11335 OO처 …" 합본 문자열이다.
# 5자리 코드와 비교하면 항상 false(권한 버튼 전원 미노출), API body 코드 필드에 넣으면 SP 매칭 실패.
# ASIS 쿠키 매핑: APP_EobmuCheoCd→daehag2 / APP_EobmuBuCd→hagbu2 / APP_EobmuSosogCd→sosog2 (controls.md 매핑표)
# 검출 3형태: ① 필드 직접 비교·includes  ② 코드 필드(…Cd/…Code:)에 직접 대입
#            ③ 합본을 받은 변수(setX(… .eobmuSosog) 상태 / const·let x = … .eobmuSosog)를 비교·includes·코드 필드 대입
#               (TJB001 setter형 · GeolaecheoAccountManage const형 · SVB001_02 상수비교형 · VHB002_04 코드필드 전달형 실측)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _uc_hits=""
    for _f in "${TSX_FILES[@]}"; do
        # 주석 줄(// · * 시작) 제외한 본문만 대상
        _body=$(grep -nvP '^\s*(//|\*|/\*)' "$_f" 2>/dev/null)
        _h=$(echo "$_body" | grep -P '\.eobmuSosog\b\s*(===|!==|==|!=)|(===|!==|==|!=)\s*[\w?.]*\.eobmuSosog\b|\.includes\(\s*[\w?.]*\.eobmuSosog\b|\b\w*(Cd|Code)\s*:\s*[\w?.]*\.eobmuSosog\b' || true)
        # ③ 합본을 받은 변수 목록: setter(setX → x) + const/let 선언
        _vars=$( { echo "$_body" | grep -oP '\bset[A-Z]\w*(?=\(\s*\(?\s*[\w?.]*\.eobmuSosog\b)' | while IFS= read -r _s; do echo "$(echo "${_s:3:1}" | tr 'A-Z' 'a-z')${_s:4}"; done
                   echo "$_body" | grep -oP '\b(const|let)\s+\K\w+(?=\s*=\s*\(?\s*[\w?.]*\.eobmuSosog\b)'; } | sort -u )
        while IFS= read -r _var; do
            [ -z "$_var" ] && continue
            # 빈 문자열 비교(=== '')는 존재 확인이라 허용
            _h2=$(echo "$_body" | grep -P "\\b${_var}\\s*+(?:===|!==|==|!=)(?!=)\\s*+(?!['\"]['\"])\\S|(?<!['\"]['\"]\\s)(?<!['\"]['\"])(?<![=!])(?:===|!==|==|!=)\\s*+${_var}\\b|\\.includes\\(\\s*${_var}\\b|\\b\\w*(Cd|Code)\\s*:\\s*${_var}\\b" || true)
            [ -n "$_h2" ] && _h="${_h}"$'\n'"${_h2}"
        done <<< "$_vars"
        _h=$(echo "$_h" | sed '/^$/d')
        [ -n "$_h" ] && _uc_hits="${_uc_hits}$(echo "$_h" | sed "s#^#$(basename "$_f"):#")"$'\n'
    done
    if [ -n "$(echo "$_uc_hits" | sed '/^$/d')" ]; then
        _fail_ki "High" "USERINFO-COMBINED-CMP: user.eobmuSosog(합본 문자열) 코드 비교·코드 필드 전달 금지 → sosog2/hagbu2/daehag2 (GC-033)" "eobmuSosog"
        echo "$_uc_hits" | sed '/^$/d' | head -5 | sed 's/^/         /'
    else
        _pass "USERINFO-COMBINED-CMP: user.eobmuSosog 합본 문자열 코드 비교 없음"
    fi
fi

# formData && ( 패턴으로 폼 전체를 숨김
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "High" "폼 전체를 formData && (...)로 조건부 렌더링 금지" \
        "formData\s*&&\s*\(" "${NORM_FILES[@]}"
fi

# 상태 관리: 개별 useState<string> 남발 여부 (경고 수준)
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    hit=$(grep -c "useState<string>" "${NORM_FILES[@]}" 2>/dev/null | awk -F: '{s+=$NF} END{print s}')
    if [ "${hit:-0}" -gt 5 ]; then
        _fail "High" "개별 useState<string> 과다 사용 (${hit}개) — 단일 SearchDto/Grid01Dto 객체 패턴 검토"
        echo "         (검색조건·폼 필드는 useState<IXxxSearchDto> 단일 객체로 관리)"
    else
        _pass "상태 관리: 개별 useState<string> 과다 사용 없음 (${hit:-0}개)"
    fi
fi

# PageHeader: 일반 페이지에 import + 사용
# ※ 자식 탭 컴포넌트 예외 (GC-002, 2026-08-18):
#    같은 디렉터리의 다른 TSX 가 `from './{basename}'` 로 import 하는 파일은
#    부모 페이지(라우팅 진입점) 안에서 렌더되는 자식 탭 컴포넌트다.
#    부모가 이미 PageHeader 를 렌더하므로 자식이 PageHeader 를 가지면 헤더가 2벌 생긴다
#    → 자식은 PageHeader 미보유가 정답 (SRI020_04 / TDG002_02·TDG002_03 선례).
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    _PH_PAGE_FILES=()
    _PH_CHILD_FILES=()
    for _phf in "${NORM_FILES[@]}"; do
        _ph_base=$(basename "$_phf" .tsx)
        _ph_dir=$(dirname "$_phf")
        _ph_importers=$(grep -rlP "from\s+['\"]\./${_ph_base}['\"]" "$_ph_dir" --include="*.tsx" 2>/dev/null \
                        | grep -v -F -x "$_phf" || true)
        if [ -n "$_ph_importers" ]; then
            _PH_CHILD_FILES+=("$_phf")
        else
            _PH_PAGE_FILES+=("$_phf")
        fi
    done
    if [ ${#_PH_CHILD_FILES[@]} -gt 0 ]; then
        _pass "PageHeader: 자식 탭 컴포넌트 예외 — 부모가 렌더 ($(printf '%s ' "${_PH_CHILD_FILES[@]##*/}"))"
    fi
    if [ ${#_PH_PAGE_FILES[@]} -gt 0 ]; then
        check_present "High" "PageHeader: import 존재" \
            "import.*PageHeader" "${_PH_PAGE_FILES[@]}"
    fi
fi

# 팝업 페이지에 PageHeader 없어야 함
if [ ${#POP_FILES[@]} -gt 0 ]; then
    check_absent "High" "팝업 페이지: PageHeader 미포함" \
        "import.*PageHeader" "${POP_FILES[@]}"
fi

# [팝업 명명 관례] *P.tsx suffix 사용 금지 (onClose prop 보유 파일은 P 없이 동일 디렉토리에 배치)
mapfile -t _PSUFFIX_VIOL < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*P.tsx" 2>/dev/null)
if [ ${#_PSUFFIX_VIOL[@]} -gt 0 ]; then
    _fail "High" "팝업 파일명 P suffix 사용 금지 — 파일명에서 P 제거 필요: $(printf '%s ' "${_PSUFFIX_VIOL[@]##*/}")"
    echo "         (팝업은 onClose prop으로 식별 — P suffix/pop/ 디렉토리 없이 같은 레벨에 배치)"
else
    _pass "팝업 파일명 P suffix 없음"
fi

# [팝업 명명 관례] pop/ 하위 디렉토리에 TSX 배치 금지
mapfile -t _POPDIR_VIOL < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.tsx" -path "*/pop/*" 2>/dev/null)
if [ ${#_POPDIR_VIOL[@]} -gt 0 ]; then
    _fail "High" "팝업 파일을 pop/ 하위에 배치 금지 — 부모 디렉토리로 이동 필요: $(printf '%s ' "${_POPDIR_VIOL[@]##*/}")"
    echo "         (팝업은 일반 페이지와 같은 pages/X/ 디렉토리에 배치)"
else
    _pass "팝업 파일 pop/ 디렉토리 없음"
fi

# search-box 중첩 구조: form > div.search-box > div.form-table
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "High" "search-box: <form> 대신 <section>/<div>에 직접 적용 금지" \
        "<(section|article)[^>]*search-box" "${NORM_FILES[@]}"
fi

# [GC-032 / KI-087] 컨트롤 id / htmlFor 명명 — {TOBE_ID}(_NN)?_{약어}{PascalName} (수령팀 통일 요청 2026-09-15)
#   약어: lbl btn file sbtn txt chk rbt img ddl dt pop — 유효성검증·접근성 검사가 htmlFor↔id 로 대상을 찾으므로 필수.
#   검사 범위: 리터럴 id="…"/id='…'/htmlFor="…" 및 템플릿 리터럴 id={`…`} 중 값이 {TOBE_ID} 로 시작하는 것만.
#   레이아웃 래퍼 id="content", groupId=/etcId=/keyExpr=/name= 은 대상 아님 (lookbehind 로 제외).
#   약어와 컨트롤 종류의 정합(DxDateCtrl 에 txt 등)은 정규식 범위 밖 → component-standard-checker(agent-check).
#   기존 완료 페이지는 수령팀 지침대로 소급하지 않는다(2026-09-17 이후 생성분부터) — 이 스캔은 해당 TOBE_ID 파일만 본다.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _ID_ABBR='lbl|btn|file|sbtn|txt|chk|rbt|img|ddl|dt|pop'
    mapfile -t _ID_VIOL < <(
        grep -HnoP "(?<![A-Za-z])(?:id|htmlFor)=(?:\"|'|\{\`)\K${TOBE_ID}(?:_\d{2})?_[A-Za-z0-9_\$\{\}\.]*" "${TSX_FILES[@]}" 2>/dev/null \
        | grep -vP ":\d+:${TOBE_ID}(?:_\d{2})?_(?:${_ID_ABBR})[A-Z0-9]" || true
    )
    if [ ${#_ID_VIOL[@]} -gt 0 ]; then
        _fail_ki "High" "컨트롤 id/htmlFor 명명 위반 ${#_ID_VIOL[@]}건 — {TOBE_ID}(_NN)?_{약어}{PascalName} 필수 (약어: lbl btn file sbtn txt chk rbt img ddl dt pop)" "htmlFor"
        for _v in "${_ID_VIOL[@]}"; do echo "         ${_v##*/}"; done
        echo "         (id·htmlFor 속성과 getElementById 참조만 변경 — 상태 필드명·dataField 는 불변. rules/core.md 규칙 F)"
    else
        _pass "컨트롤 id/htmlFor 명명 — {TOBE_ID}_{약어}{Name} 규칙 준수 (CTRL-ID-NAMING)"
    fi
fi

# 학년도-학기: TextCtrl로 yy 처리 금지 (멀티라인 대응 — id=와 <TextCtrl이 다른 줄에 있는 경우 포함)
# [yY][yY]: PascalCase id(예: SOE008_SYy)의 'Yy'도 매칭 — grep -P는 대소문자 구분이라 소문자 'yy'만 쓰면 놓침
# ※ readOnly 예외: ASIS ReadOnly(사용자 입력 불가·SP 고정값 표시 전용) TextCtrl은 입력 표준(DxDateCtrl) 적용 대상 아님 (SOB004 실증)
#   TextCtrl은 코드베이스 전체가 self-closing(/>) — 태그 전체를 잡아 readOnly 존재 여부를 판정한다.
# ※ 학사맥락 게이트 (GC-027): 이 규칙의 대상은 **학년도**(학사) 입력이다.
#   phase1/analyze.md "경우 3 — TextBox로 연도만 단독 입력(haggi 없음, 비학사)" 은 TextCtrl 유지가 정답이며
#   DxDateCtrl(날짜선택기) 변환을 명시적으로 금지한다. 게이트 없이는 회계연도·예산연도·생산연도 등
#   순수 연도 필드(실측 71개 페이지)가 전부 오탐이었다.
#   → 파일에 haggi(학사 맥락) 또는 '학년도' 라벨이 있을 때만 검사한다.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _yy_tc_hit=false
    for _f in "${TSX_FILES[@]}"; do
        # 비학사(순수 연도) 파일은 검사 대상 아님 — analyze.md 경우 3
        grep -q "haggi" "$_f" 2>/dev/null || grep -q "학년도" "$_f" 2>/dev/null || continue
        if perl -0777 -ne '
            while (/<TextCtrl\b((?:(?!\/>)[\s\S]){0,400}?)\/>/g) {
                my $tag = $1;
                next unless $tag =~ /id=["\x27][^"\x27]*[yY][yY][^"\x27]*["\x27]/;
                next if $tag =~ /\breadOnly\b/;
                exit 0;
            }
            exit 1;' "$_f" 2>/dev/null; then
            _yy_tc_hit=true
            break
        fi
    done
    if $_yy_tc_hit; then
        _fail "High" "학년도 입력: TextCtrl 금지 (DxDateCtrl yyyy 사용)"
    else
        _pass "학년도 입력: TextCtrl 금지 (DxDateCtrl yyyy 사용)"
    fi
fi

# getYyHaggi 초기값 (yy+haggi 있는 일반 페이지 — 팝업은 props로 수신하므로 제외)
has_haggi=$(grep -l "haggi" "${NORM_FILES[@]}" 2>/dev/null | head -1 || true)
if [ -n "$has_haggi" ]; then
    check_present "High" "학년도-학기: getYyHaggi 초기값 설정 존재" \
        "getYyHaggi" "${NORM_FILES[@]}"

    # [비활성화] getYyHaggi 결과 변수명 firstRow/yyHaggiList 강제
    # 전체 코드베이스 검증 결과: getYyHaggi 사용 261개 페이지 중 firstRow/yyHaggiList 사용은 11개(4.2%)뿐.
    # 96%가 list/row/data 등 일반 변수명 사용 → 강제 표준 아님.
    # bad_reflect=()
    # for _f in "${TSX_FILES[@]}"; do
    #     if grep -q "getYyHaggi" "$_f" 2>/dev/null; then
    #         has_extract=$(grep -P "\bfirstRow\b|\byyHaggiList\b" "$_f" 2>/dev/null || true)
    #         has_state_update=$(grep -qP "setSearchParams" "$_f" 2>/dev/null && echo "yes" || true)
    #         if [ -z "$has_extract" ] || [ -z "$has_state_update" ]; then
    #             bad_reflect+=("$_f")
    #         fi
    #     fi
    # done
    # if [ ${#bad_reflect[@]} -gt 0 ]; then
    #     _fail "High" "학년도-학기: getYyHaggi 결과를 searchParams(yy·haggi)에 반영하는 코드 누락 (빈 값 조회 유발)"
    #     for _f in "${bad_reflect[@]:0:3}"; do printf '         %s\n' "$_f"; done
    # else
    #     _pass "학년도-학기: getYyHaggi 결과 → searchParams(yy·haggi) 반영 존재"
    # fi

    # [비활성화] initialized gate 검증 (useState(false) + setInitialized(true) 변수명 강제)
    # 전체 코드베이스 검증 결과: setInitialized 사용은 261개 중 7개(2.7%)뿐. 97%가 다른 방식 또는 gate 없음.
    # bad_gate=()
    # for _f in "${TSX_FILES[@]}"; do
    #     if grep -q "getYyHaggi" "$_f" 2>/dev/null; then
    #         has_init_state=$(grep -P "useState\s*\(\s*false\s*\)" "$_f" 2>/dev/null || true)
    #         has_set_init=$(grep -P "setInitialized\s*\(\s*true\s*\)" "$_f" 2>/dev/null || true)
    #         if [ -z "$has_init_state" ] || [ -z "$has_set_init" ]; then
    #             bad_gate+=("$_f")
    #         fi
    #     fi
    # done
    # if [ ${#bad_gate[@]} -gt 0 ]; then
    #     _fail "High" "학년도-학기: initialized gate 누락 — getYyHaggi 완료 전 빈 값으로 자동 조회 방지 필수"
    #     for _f in "${bad_gate[@]:0:3}"; do printf '         %s\n' "$_f"; done
    # else
    #     _pass "학년도-학기: initialized gate 존재 (getYyHaggi 완료 후 자동 조회)"
    # fi
fi

# [비활성화] 학년도-학기 단일 라벨 강제
# 전체 코드베이스 검증 결과: yy/haggi 사용 378개 페이지 중 통합 "학년도-학기" 라벨은 43개(11%).
# 89%가 분리 라벨 또는 다른 표현 사용 → 강제 표준 아님.
# if [ ${#TSX_FILES[@]} -gt 0 ]; then
#     sep_label_files=()
#     for f in "${TSX_FILES[@]}"; do
#         has_combined=$(grep -lP '>\s*학년도-학기\s*<' "$f" 2>/dev/null || true)
#         if [ -n "$has_combined" ]; then continue; fi
#         has_yy_label=$(grep -lP '<label[^>]*>\s*학년도\s*</label>' "$f" 2>/dev/null || true)
#         has_haggi_label=$(grep -lP '<label[^>]*>\s*학기\s*</label>' "$f" 2>/dev/null || true)
#         if [ -n "$has_yy_label" ] && [ -n "$has_haggi_label" ]; then
#             sep_label_files+=("$f")
#         fi
#     done
#     if [ ${#sep_label_files[@]} -gt 0 ]; then
#         _fail "High" "학년도-학기: '학년도'·'학기' 분리 라벨 사용 (단일 '학년도-학기' 라벨 필수)"
#         printf '         %s\n' "${sep_label_files[@]}" | head -3
#     else
#         _pass "학년도-학기: 분리 라벨 없음 (단일 라벨 사용)"
#     fi
# fi

# 학기 입력: DDLCommCdCtrl(E82 공통코드 드롭다운) 표준 — TextCtrl/SelectCtrl 금지 (멀티라인 대응)
# ※ 2026-06 학교 요청으로 학기 입력이 텍스트박스/자유입력 → 공통코드 드롭다운으로 변경됨.
#   표준: <DDLCommCdCtrl selectType="p" P1="10" P3="E82" P6="{Y|N|%}" ... />
#     - 코드값 = comm_cd/sebu_cd 가 아닌 app_cd1 (1학기=1·2학기=2·하계=3·동계=4)
#     - P6: Y=1·2학기 / N=하계·동계 / %=전체 (ASIS 학기옵션 따라 SPEC이 명시)
#   적용 시점: 이전 완료 페이지는 유지, 이후 신규 작업분부터. → 학기를 TextCtrl/SelectCtrl 로 입력하면 FAIL.
#   (negative-lookahead로 다른 컨트롤 경계를 넘지 않게 해 학년도 DxDateCtrl 인접 오탐 방지)
#   ※ haggicha(학기차)는 학기와 다른 별개 필드(정적 %/1~6 옵션) — SelectCtrl 허용, 오탐 제외 (SOD003 실증)
#   ※ readOnly 예외: ASIS ReadOnly(사용자 입력 불가·SP 고정값 표시 전용)는 입력 표준 적용 대상 아님 (SOB004 실증)
#     TextCtrl/SelectCtrl은 코드베이스 전체가 self-closing(/>) — 태그 전체를 잡아 readOnly 존재 여부를 판정한다.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _haggi_tc_hit=$(perl -0777 -ne '
        while (/<(?:TextCtrl|SelectCtrl)\b((?:(?!\/>|<(?:DDLCommCdCtrl|DxDateCtrl|TextCtrl|SelectCtrl)\b)[\s\S]){0,400}?)\/>/g) {
            my $tag = $1;
            next unless $tag =~ /(?:id|name)=["\x27][^"\x27]*[Hh]aggi(?![Cc]ha)[^"\x27]*["\x27]/;
            next if $tag =~ /\breadOnly\b/;
            print "$ARGV\n";
            last;
        }' \
        "${TSX_FILES[@]}" 2>/dev/null || true)
    if [ -n "$_haggi_tc_hit" ]; then
        _fail "High" "학기 입력: TextCtrl/SelectCtrl 금지 — DDLCommCdCtrl(selectType=p P3=E82, 값=app_cd1) 사용 (2026-06 학교 요청 표준)"
        echo "$_haggi_tc_hit" | head -3 | sed 's/^/         /'
    else
        _pass "학기 입력: TextCtrl/SelectCtrl 미사용 (DDLCommCdCtrl E82 드롭다운 표준)"
    fi
fi

# TextCtrl: maxLength 필수 지정 (모든 입력 — readOnly 표시전용 예외)
# maxLength 누락 시 입력 길이 제한이 없어 DB 컬럼 길이 초과 저장 오류/데이터 잘림 유발
# (실 코드베이스 감사: TextCtrl 7,569건 중 maxLength 미지정 6,648건(88%) — 2026-07-01 지침강화)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _maxlen_fail=()
    for _f in "${TSX_FILES[@]}"; do
        _hit=$(perl -0777 -ne '
            my $bad = 0;
            while (/<TextCtrl\b((?:[^<]|<(?!\/?TextCtrl))*?)(?:\/>|(?<!=)>)/gs) {
                my $a = $1;
                next if $a =~ /\breadOnly\b/;
                if ($a !~ /\bmaxLength\s*=/) { $bad = 1; last; }
            }
            print "1" if $bad;
        ' "$_f" 2>/dev/null || true)
        [ "$_hit" = "1" ] && _maxlen_fail+=("$_f")
    done
    if [ ${#_maxlen_fail[@]} -gt 0 ]; then
        _fail "High" "TextCtrl: maxLength 미지정 존재 (readOnly 예외, 지침강화 2026-07-01)"
        printf '         %s\n' "${_maxlen_fail[@]}" | head -3
    else
        _pass "TextCtrl: maxLength 지정 (readOnly 제외 전체)"
    fi
fi

# ButtonCtrl: groupId 필수 지정 — 버튼 아이콘·기능 그룹 표준 (actions.md 버튼 groupId 규칙, 수령팀 피드백 2026-07)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _btnid_fail=()
    for _f in "${TSX_FILES[@]}"; do
        _hit=$(perl -0777 -ne '
            my $bad = 0;
            while (/<ButtonCtrl\b((?:[^<]|<(?!\/?ButtonCtrl))*?)(?:\/>|(?<!=)>)/gs) {
                my $a = $1;
                if ($a !~ /\bgroupId\s*=/) { $bad = 1; last; }
            }
            print "1" if $bad;
        ' "$_f" 2>/dev/null || true)
        [ "$_hit" = "1" ] && _btnid_fail+=("$_f")
    done
    if [ ${#_btnid_fail[@]} -gt 0 ]; then
        _fail "High" "ButtonCtrl: groupId 미지정 존재 (SEARCH/SAVE/INSERT/DELETE/PRINT/EXCEL/ETC 중 지정 필수)"
        printf '         %s\n' "${_btnid_fail[@]}" | head -3
    else
        _pass "ButtonCtrl: groupId 지정 (전체)"
    fi
fi

# 원시 <button>/<input type="button"> 사용 금지 — ButtonCtrl 표준 (core.md 공통 컨트롤 필수 사용 규칙,
# 배포 전 개발자가 raw button을 ButtonCtrl로 되돌려 고치는 반복 패턴 발견 — 2026-07-15 export diff 분석)
# 예외(GC-028): 탭 헤더 <button className="nav-link">. tabs-style01 표준이 <a class="nav-link"> 를 금지하고
#   <button class="nav-link"> 를 강제하므로(아래 "탭 버튼" 규칙) 이 형태는 위반이 아니다.
#   실측 2026-08-28 — apps/**/*.tsx 중 <button 보유 135개 파일의 110개(81%)가 nav-link 탭 버튼.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _rawbtn_fail=()
    for _f in "${TSX_FILES[@]}"; do
        _hit=$(perl -0777 -ne '
            my $bad = 0;
            # <input type="button"> 은 예외 없음
            $bad = 1 if /<input\b[^>]*\btype\s*=\s*["\x27]button["\x27]/s;
            # <button ...> 여는 태그를 통째로 잡아 nav-link 클래스면 건너뛴다
            # (?:[^>]|=>) — JSX 화살표 함수 onClick={() => ...} 의 > 에서 잘리지 않게 한다
            while (/<button\b((?:[^>]|=>)*?)>/gs) {
                my $a = $1;
                next if $a =~ /\bnav-link\b/;
                $bad = 1; last;
            }
            print "1" if $bad;
        ' "$_f" 2>/dev/null || true)
        [ "$_hit" = "1" ] && _rawbtn_fail+=("$_f")
    done
    if [ ${#_rawbtn_fail[@]} -gt 0 ]; then
        _fail "High" "raw <button>/<input type=\"button\"> 금지 (ButtonCtrl 사용 — nav-link 탭 버튼만 예외)"
        printf '         %s\n' "${_rawbtn_fail[@]}" | head -3
    else
        _pass "raw <button>/<input type=\"button\"> 없음 (nav-link 탭 버튼 예외)"
    fi
fi

# GridCtrl: pageSize={0} 금지 — 페이저 비정상 표시 (수령팀 피드백 2026-07, 표준은 20 또는 paging={false})
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "High" "GridCtrl: pageSize={0} 금지 (페이저 비정상 — 전체 표시는 paging={false}, 일반 목록은 20)" \
        "pageSize\s*=\s*\{\s*0\s*\}" "${TSX_FILES[@]}"
fi

# [비활성화] DDLCommCdCtrl selectType 강제
# 전체 코드베이스 검증 결과: DDLCommCdCtrl 인스턴스 2,354개 중 selectType 보유는 1,507개(64%).
# 36%가 selectType 없이 동작 — 강제 표준 아님. 또한 카운트 비교 방식이라 위반 페이지 식별도 불가능.
# if [ ${#TSX_FILES[@]} -gt 0 ]; then
#     has_ddl=$(grep -l "DDLCommCdCtrl" "${TSX_FILES[@]}" 2>/dev/null | head -1 || true)
#     if [ -n "$has_ddl" ]; then
#         ddl_count=$(grep -c "aSystemCd" "${TSX_FILES[@]}" 2>/dev/null | awk -F: '{s+=$NF} END{print s}')
#         st_count=$(grep -c 'selectType\s*=' "${TSX_FILES[@]}" 2>/dev/null | awk -F: '{s+=$NF} END{print s}')
#         if [ "${ddl_count:-0}" -gt "${st_count:-0}" ]; then
#             _fail_ki "High" "DDLCommCdCtrl selectType 누락 (DDL ${ddl_count}개 중 selectType ${st_count}개만 존재 — p 또는 c 명시 필요)" "DDLCommCdCtrl"
#         else
#             _pass "DDLCommCdCtrl: 모든 DDL에 selectType prop 존재 (${ddl_count}개)"
#         fi
#     fi
# fi

# §12-B: Repository에서 페이징 파라미터 문자열 분기 금지 — sp-content-rules.md §12
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent "High" "Repository: 페이징 파라미터 문자열 분기 금지 (§12)" \
        "string\.IsNullOrEmpty\s*\(\s*dto\.(PageNo|PageSize|CurrentPage|CountPerpage)" "${REPO_ARR[@]}"
fi

# §12-C: Repository에서 ?? 기본값으로 페이징 강제 금지 — sp-content-rules.md §12
# (NULL 전달이 표준 — 전체 반환 차단 금지)
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent "High" "Repository: 페이징 파라미터 ?? 기본값 강제 금지 (§12, NULL 전달이 표준)" \
        "dto\.(PageNo|PageSize|CurrentPage|CountPerpage)\s*\?\?\s*[0-9]+" "${REPO_ARR[@]}"
fi

# §12-D: 프론트 searchParams 초기값에 페이징 필드 사용 금지 — sp-content-rules.md §12
# (GridCtrl은 client-side 페이징 — 서버 페이징 호출은 1페이지만 보이는 결함 유발)
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "High" "TSX searchParams: 페이징 필드(currentPage/pageNo/pageSize) 초기값 설정 금지 (§12, GridCtrl client-side 페이징)" \
        "(currentPage|pageNo|countPerpage)\s*:\s*[0-9]" "${NORM_FILES[@]}"
fi

# §12-F: Repository 페이징 파라미터 비표준 명명 금지 (hdn_page_no 등) — sp-content-rules.md §12
# (SIB003 케이스: hdn_page_no = dto.HdnPageNo — 표준은 current_page / page_size)
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent "High" "Repository: 페이징 파라미터 비표준 명명 금지 (hdn_page_no/hdnPageNo 등, §12)" \
        "\b(hdn_page_no|hdnPageNo|page_num\b|page_number\b|pnum\b)\b" "${REPO_ARR[@]}"
fi

# §12-G: TSX API 호출 시 pageSize 명시적 전달 금지 — sp-content-rules.md §12
# (SIB006: pageSize: searchParams.pageSize 전달 → SP 10건만 반환)
# (SIB010: pageSize: 10 하드코딩 → 동일 결함)
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "High" "TSX API 호출: pageSize 명시적 전달 금지 (§12, GridCtrl client-side 페이징이 표준)" \
        "pageSize\s*:\s*(searchParams\b[^,}]*|[0-9]+)" "${NORM_FILES[@]}"
fi

# §17-A: Repository에서 catch (SqlException) 흡수 금지 — sp-content-rules.md §17
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent_ki "High" "Repository: catch (SqlException) 흡수 금지 (§17, SP 가드 무력화)" \
        "catch\s*\(\s*SqlException" "SqlException" "${REPO_ARR[@]}"
fi

# §파일: FileUploadCtrl(파일서비스 GUID) ↔ 백엔드 GUID 저장 모델 일치 (KI-072, refs/file-upload-pattern.md)
if [ ${#TSX_FILES[@]} -gt 0 ] && grep -lq "FileUploadCtrl" "${TSX_FILES[@]}" 2>/dev/null; then
    # FileUploadCtrl이 fileUid로 다운로드를 자체 제공 — 페이지가 ASIS식 자체 다운로드 링크를 만들면 404(봉합 실패)
    check_absent "High" "파일: FileUploadCtrl 페이지에 ASIS식 자체 다운로드 링크 금지 (/Download·formData.filePath)" \
        "href=[^>]*(/Download\?|formData\.file[Pp]ath)" "${TSX_FILES[@]}"
    # 프론트가 파일서비스 GUID를 쓰면 백엔드도 GUID 저장 파라미터가 있어야 함(없으면 업로드 메타 유실)
    # ※ §4-1 선택 B 예외: 기존 varchar 컬럼(예: geon_chumbu_fileN)을 GUID 저장 전용으로 재활용하면
    #   file_uid 류 이름의 파라미터가 존재하지 않는다. 이 경우 표준이 요구하는 전용 선언 주석
    #   ("파일서비스 GUID ... 전용")을 Repository에 두는 것으로 대체한다 (TEC017_02 실증)
    # ※ 짝 맞춤 (GC-077): TSX_FILES 는 접두매칭(부모 ID 스캔 시 _01·_02 tsx 포함)인데 REPO_ARR 는
    #   부모 Repository 하나뿐이라, 서브페이지 tsx 의 파일 컨트롤을 부모 Repository 로 판정하는 오탐이
    #   났다(VFI001 실증). FileUploadCtrl 이 든 tsx 마다 같은 이름의 {base}Repository.cs 와 짝지어 보고,
    #   짝이 없을 때(팝업 등 부모 백엔드 공유)만 부모 REPO_ARR 로 대체한다. 둘 다 없으면 그 tsx 는 검사 안 함.
    _ki072_label="파일: FileUploadCtrl 페이지는 Repository에 GUID 저장 파라미터 또는 §4-1 B 전용 선언 주석 필수 (KI-072)"
    _ki072_pat="[Ff]ile_?[Uu]id|[Ff]iles_?[Ii]d|[Ww]oonyoung|파일서비스 GUID[^\n]*전용"
    _ki072_checked=0; _ki072_bad=()
    for _f in "${TSX_FILES[@]}"; do
        grep -q "FileUploadCtrl" "$_f" 2>/dev/null || continue
        _base=$(basename "$_f" .tsx)
        mapfile -t _pair < <(find "$TOBE_ROOT" -type f -iname "${_base}Repository.cs" 2>/dev/null)
        [ ${#_pair[@]} -eq 0 ] && _pair=("${REPO_ARR[@]}")
        [ ${#_pair[@]} -eq 0 ] || [ -z "${_pair[0]:-}" ] && continue
        _ki072_checked=1
        grep -qP "$_ki072_pat" "${_pair[@]}" 2>/dev/null || _ki072_bad+=("$_f ↔ $(basename "${_pair[0]}")")
    done
    if [ "$_ki072_checked" = 1 ]; then
        if [ ${#_ki072_bad[@]} -gt 0 ]; then
            _fail "High" "$_ki072_label"
            printf '         %s\n' "${_ki072_bad[@]}" | head -3
        else
            _pass "$_ki072_label"
        fi
    fi
fi

echo ""

# ============================================================
# 🟢 Low — 스타일 · 코드 품질
# ============================================================
echo -e "${BOLD}${GREEN}🟢 Low${NC}"

# lint/타입 억제 주석 — GC-010 명시 예외 2종 제외:
#   ① @typescript-eslint/naming-convention (_NN 서브페이지 함수명, 필수)
#   ② react-hooks/exhaustive-deps (마운트 1회 useEffect, 허용)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "lint/타입 억제 주석 없음 (@ts-ignore 등 — naming-convention·exhaustive-deps 예외)" \
        "eslint-disable(?!-next-line (@typescript-eslint/naming-convention|react-hooks/exhaustive-deps))|@ts-ignore|@ts-nocheck|@ts-expect-error" "${TSX_FILES[@]}"
fi

# 컨트롤 임의 inline style 금지 — 표준 예외만 허용 (KI-062, controls.md, 수령팀 피드백 2026-07 "인라인스타일 빼기")
# 허용: width 60/80/140(px 표기 포함), display:'none'(숨김 DDL 로더). 컨테이너 div의 레이아웃 style은 검사 대상 아님.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _instyle_fail=()
    for _f in "${TSX_FILES[@]}"; do
        _hit=$(perl -0777 -ne '
            my $bad = 0;
            while (/<(?:TextCtrl|SelectCtrl|DDLCommCdCtrl|DxDateCtrl|CommPopCtrl|ButtonCtrl)\b((?:[^<]|<(?!\/))*?)(?:\/>|(?<!=)>)/gs) {
                my $a = $1;
                if ($a =~ /style\s*=\s*\{\{\s*([^}]*?)\s*\}\}/s) {
                    my $s = $1;
                    next if $s =~ /^width:\s*\x27?(?:60|80|140)(?:px)?\x27?\s*,?$/;
                    next if $s =~ /^display:\s*\x27none\x27\s*,?$/;
                    $bad = 1; last;
                }
            }
            print "1" if $bad;
        ' "$_f" 2>/dev/null || true)
        [ "$_hit" = "1" ] && _instyle_fail+=("$_f")
    done
    if [ ${#_instyle_fail[@]} -gt 0 ]; then
        _fail_ki "Low" "컨트롤 inline style: 표준 예외(width 60/80/140, display:none) 외 사용 — 컨테이너 폭 자동 조정이 표준 (KI-062)" "inline style"
        printf '         %s\n' "${_instyle_fail[@]}" | head -3
    else
        _pass "컨트롤 inline style: 표준 예외 외 없음 (KI-062)"
    fi
fi
if [ ${#CS_ALL[@]} -gt 0 ]; then
    check_absent "Low" "C# 억제 주석 없음 (#pragma warning disable)" \
        "#pragma\s+warning\s+disable" "${CS_ALL[@]}"
fi

# 한글 컬럼명 (DTO, 인터페이스, dataField) — column_map 즉시 제안
if [ ${#DTO_ARR[@]} -gt 0 ]; then
    _dto_hit=$(grep -rn -P "public\s+\S+\??\s+[가-힣]" "${DTO_ARR[@]}" 2>/dev/null || true)
    if [ -n "$_dto_hit" ]; then
        _fail "Low" "DTO 속성명에 한글 없음"
        echo "$_dto_hit" | head -3 | sed 's/^/         /'
        if [ "$USE_DB" = true ]; then
            echo "$_dto_hit" | grep -oP '[가-힣]+' | sort -u | head -5 | while IFS= read -r kor; do
                sqlite3 "$DB" \
                  "SELECT '         → ' || korean || ': TS=' || ts_name || ' / DTO=' || dto_name
                     FROM column_map WHERE korean = '${kor}';" 2>/dev/null || true
            done
        fi
    else
        _pass "DTO 속성명에 한글 없음"
    fi
fi
# 로마자 금지 표기 (GC-051 · ROMAJA-FORBIDDEN) — DB 실컬럼에 없는 오기. 작업자 수정 대조 2026-11-03:
#   7월 전 페이지 19% 가 이 오기를 손수정, column_map 에도 오기 5행이 남아 있었다(정정). hakgwa/hagwa 는 우세 표기 불분명해 제외.
mapfile -t _IF_ARR < <(find "$TOBE_ROOT" -type f -iname "${TOBE_ID}*.ts" ! -iname "*.d.ts" -not -path "*/node_modules/*" 2>/dev/null)
_ROMAJA_FILES=("${DTO_ARR[@]}" "${_IF_ARR[@]}" "${TSX_FILES[@]}")
if [ ${#_ROMAJA_FILES[@]} -gt 0 ]; then
    check_absent "Low" "로마자 금지 표기 없음 (jeonkong·sinjeong·hakbeon·haknyen·hagnyen·ibryeog → jeongong·sincheong·hagbeon·hagnyeon·iblyeog, GC-051 ROMAJA-FORBIDDEN)" \
        '(?i)(jeonkong|sinjeong|hakbeon|hakny?en|hagnyen|ibryeog)' "${_ROMAJA_FILES[@]}"
fi
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _ts_kor_hit=$(grep -rn -P "^\s+[가-힣\w]*[가-힣][가-힣\w]*\s*[?:]" "${TSX_FILES[@]}" 2>/dev/null \
        | grep -vP ':\s*(//|/\*|\*|\{/\*)' \
        | grep -vP '행\d+[:]' \
        || true)
    if [ -n "$_ts_kor_hit" ]; then
        _fail "Low" "TS 인터페이스 필드명에 한글 없음"
        echo "$_ts_kor_hit" | head -3 | sed 's/^/         /'
        if [ "$USE_DB" = true ]; then
            echo "$_ts_kor_hit" | grep -oP '[가-힣]+' | sort -u | head -5 | while IFS= read -r kor; do
                sqlite3 "$DB" \
                  "SELECT '         → ' || korean || ': TS=' || ts_name || ' / DTO=' || dto_name
                     FROM column_map WHERE korean = '${kor}';" 2>/dev/null || true
            done
        fi
    else
        _pass "TS 인터페이스 필드명에 한글 없음"
    fi
    check_absent "Low" "GridCtrl dataField에 한글 없음" \
        "dataField\s*:\s*['\"][가-힣]" "${TSX_FILES[@]}"
fi

# SPEC 내 ⚠️ 미등록 컬럼 잔존 여부 검출
SPECS_ROOT_WIN=$(get_cfg "SPECS_ROOT")
if [ -n "$SPECS_ROOT_WIN" ]; then
    SPECS_ROOT_UNIX=$(win_to_unix "$SPECS_ROOT_WIN")
else
    SPECS_ROOT_UNIX="${SCRIPT_DIR}/../../../../specs"
fi
SPEC_FILE="${SPECS_ROOT_UNIX}/${TOBE_ID}_SPEC.md"
if [ -f "$SPEC_FILE" ]; then
    hit=$(grep -n "⚠️.*미등록\|column-naming-map.md 미등록" "$SPEC_FILE" 2>/dev/null || true)
    if [ -n "$hit" ]; then
        _fail "Low" "SPEC에 ⚠️ 미등록 컬럼 잔존 — column-naming-map.md 업데이트 필요"
        echo "$hit" | head -5 | sed 's/^/         /'
    else
        _pass "SPEC: 미등록 컬럼(⚠️) 없음"
    fi
else
    _skip "SPEC 미등록 컬럼 검증 (SPEC 파일 없음: ${SPEC_FILE})"
fi

# 하드코딩 한국어 메시지 (viewAlert/confirm/alert/window.confirm)
# 참고: tools/ast-grep-rules/rule-05-hardcoded-alert.yml, rule-06-window-confirm.yml
# GC-001 (2026-08-14): 한국어 리터럴 '전면 금지' → 'getmsg-map.json 에 동일 문구가 있을 때만 위반'으로 완화.
#   근거: 아래 843행 표준(= getmsg-map.json 에 있으면 getMsg('code'), 없으면 한국어 인라인 하드코딩)과
#         전면 금지 규칙이 자체 모순이었다. taa096m 에 없는 코드로 getMsg 를 쓰면 폴백이 키 문자열을
#         그대로 반환해 화면에 "414" 같은 숫자가 노출되므로(ASIS 원문 리터럴이 정답) 전면 금지는 오탐이다.
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    _GETMSG_MAP="${SCRIPT_DIR}/../refs/getmsg-map.json"
    _hardcoded_label="viewAlert/confirm/alert 한국어 리터럴 — getmsg-map.json 등재 문구 미사용 (getMsg 필요)"
    if [ ! -f "$_GETMSG_MAP" ]; then
        _skip "$_hardcoded_label"
    else
        _hard_hits=""
        while IFS= read -r _hline; do
            [ -z "$_hline" ] && continue
            _lit=$(printf '%s' "$_hline" | grep -oP "(viewAlert|window\.confirm|confirm|alert)\s*\(\s*['\"]\K[^'\"]+" | head -1)
            [ -z "$_lit" ] && continue
            # getmsg-map.json 에 동일 문구가 등재돼 있으면 getMsg('code') 를 썼어야 함 → 위반
            if grep -Fq "\": \"${_lit}\"" "$_GETMSG_MAP" 2>/dev/null; then
                _hard_hits="${_hard_hits}${_hline}"$'\n'
            fi
        done < <(grep -rn -P "(viewAlert|confirm|alert|window\.confirm)\s*\(\s*['\"][가-힣]" "${TSX_FILES[@]}" 2>/dev/null || true)
        if [ -n "$_hard_hits" ]; then
            _fail "Low" "$_hardcoded_label"
            echo "$_hard_hits" | grep -v '^$' | head -3 | sed 's/^/         /'
        else
            _pass "$_hardcoded_label"
        fi
    fi
fi

# MSG_ 모듈 상수 추출 금지 (getMsg 인라인 또는 한국어 인라인 사용)
# 잘못된 패턴: const MSG_XXX = '...' 또는 const MSG_XXX = (...) => `...`
# 표준: getmsg-map.json에 있으면 getMsg('code'), 없으면 한국어 인라인 하드코딩
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "MSG_ 모듈 상수 추출 금지 (getMsg 인라인 또는 한국어 인라인 사용)" \
        "^\s*const\s+MSG_[A-Z0-9_]+\s*[:=]" "${TSX_FILES[@]}"
fi

# rowstate 소문자 표준 이탈 (c/u/d/i/m — 대문자 표준)
# 참고: tools/ast-grep-rules/rule-07-nonstandard-rowstate.yml (대문자 비표준 값은 도메인 플래그 가능성으로 제외)
if [ ${#REPO_ARR[@]} -gt 0 ]; then
    check_absent "Low" "rowstate 소문자 할당 금지 (C/U/D/I/M 대문자 표준)" \
        'rowstate\s*=\s*"[cudim]"' "${REPO_ARR[@]}"
fi

# TODO / 미구현 / placeholder
if [ ${#TSX_FILES[@]} -gt 0 ] || [ ${#CS_ALL[@]} -gt 0 ]; then
    all_src=("${TSX_FILES[@]}" "${CS_ALL[@]}")
    check_absent "Low" "TODO / 미구현 / 추후 없음" \
        "TODO|미구현|추후\s*구현|NotImplementedException" "${all_src[@]}"
fi

# GridCtrl 금지 alignment 속성
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "GridCtrl 컬럼: alignment/headerAlignment 금지 (align/headerAlign 사용)" \
        "\balignment\s*:|headerAlignment\s*:" "${TSX_FILES[@]}"
fi

# 탭 버튼: <a class="nav-link"> 금지 (tabs-style01 표준 — <button class="nav-link"> 사용)
if [ ${#NORM_FILES[@]} -gt 0 ]; then
    check_absent "Low" "탭 버튼: <a class=\"nav-link\"> 금지 (button 태그 사용 — tabs-style01 표준)" \
        '<a\s[^>]*\bnav-link\b' "${NORM_FILES[@]}"
fi

# CheckboxCtrl 금지 props
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "CheckboxCtrl: label/checked/items prop 금지" \
        "<CheckboxCtrl[^>]*(label=|checked=| items=)" "${TSX_FILES[@]}"
    check_absent "Low" "RadioboxCtrl: value/items/label prop 금지" \
        "<RadioboxCtrl[^>]*(value=| items=|label=)" "${TSX_FILES[@]}"
fi

# SQL 키워드 대소문자 (SP SQL 파일)
if [ ${#SP_FILES[@]} -gt 0 ]; then
    check_absent_ki "Low" "SQL 키워드 소문자 유지 (대문자 키워드 없음)" \
        "\b(SELECT|FROM|WHERE|INNER\s+JOIN|LEFT\s+JOIN|RIGHT\s+JOIN|ORDER\s+BY|GROUP\s+BY|INSERT\s+INTO|UPDATE\s+SET|DELETE\s+FROM|CREATE|ALTER|DROP)\b" \
        "SQL 키워드" "${SP_FILES[@]}"
else
    # CS 파일 내 동적 SQL 체크
    if [ ${#CS_ALL[@]} -gt 0 ]; then
        # 주석 줄(// ///) 제외 — XML 문서 주석의 "C"(INSERT) 등 인접 따옴표 쌍 사이 텍스트 오인 방지 (2026-07-28 SOA005 오탐)
        check_absent_ki "Low" "CS 내 동적 SQL 대문자 키워드 없음" \
            '^(?!\s*//).*"[^"]*\b(SELECT|FROM|WHERE|INSERT|UPDATE|DELETE)\b[^"]*"' "SQL 키워드" "${CS_ALL[@]}"
    fi
fi

# ButtonCtrl text 하드코딩 (getMsg 미사용)
if [ ${#TSX_FILES[@]} -gt 0 ]; then
    check_absent "Low" "ButtonCtrl text 하드코딩 한국어 없음" \
        '<ButtonCtrl[^>]*\btext\s*=\s*["\x27][가-힣]' "${TSX_FILES[@]}"
fi

echo ""

# ============================================================
# 🔵 C# try/catch 작성 규칙 (GC-030 — tools/cs-catch-checker.py)
#   주석·문자열 제거 후 다중행 분석 — grep 정규식으로는 catch 본문·catch 절 집합을 못 잡는다.
#   CATCH-EMPTY / CATCH-RETURN-ONLY / CATCH-NO-FINAL (High), CATCH-NO-VAR / CATCH-SQLEXCEPTION / CATCH-GENERIC-ONLY (Low)
# ============================================================
echo -e "${BOLD}${CYAN}🔵 C# try/catch 작성 규칙 (GC-030)${NC}"
_PYBIN=$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)
_CATCH_CHECKER="${SCRIPT_DIR}/../../../../tools/cs-catch-checker.py"

if [ -n "$_PYBIN" ] && [ -f "$_CATCH_CHECKER" ] && [ ${#CS_ALL[@]} -gt 0 ]; then
    _CATCH_OUT=$(PYTHONIOENCODING=utf-8 "$_PYBIN" "$_CATCH_CHECKER" "${CS_ALL[@]}" 2>&1)
    echo "$_CATCH_OUT"
    _CATCH_LINE=$(echo "$_CATCH_OUT" | grep "^CATCH_RESULT:" || true)
    if [ -n "$_CATCH_LINE" ]; then
        PASS=$((PASS + $(echo "$_CATCH_LINE" | grep -oP 'PASS=\K\d+' || echo 0)))
        FAIL=$((FAIL + $(echo "$_CATCH_LINE" | grep -oP 'FAIL=\K\d+' || echo 0)))
        SKIP=$((SKIP + $(echo "$_CATCH_LINE" | grep -oP 'SKIP=\K\d+' || echo 0)))
        CRIT_HIGH=$((CRIT_HIGH + $(echo "$_CATCH_LINE" | grep -oP 'CH=\K\d+' || echo 0)))
    fi
elif [ ${#CS_ALL[@]} -eq 0 ]; then
    _skip "C# try/catch 작성 규칙 (GC-030)"
else
    echo -e "  ${YELLOW}SKIP${NC} C# try/catch 작성 규칙 (python 또는 cs-catch-checker.py 없음)"
    ((SKIP++))
fi
echo ""

# ============================================================
# 🔵 TSX 화면 표기 규칙 (GC-044·045·046 — tools/tsx-style-checker.py, 수령팀 확인사항 기반)
#   SEARCHBOX-MARGIN / REPORT-TITLE / REPORT-REQUIRED (전부 Low) — div 깊이·ButtonModal 블록 단위 분석이라 grep 불가
# ============================================================
echo -e "${BOLD}${CYAN}🔵 TSX 화면 표기 규칙 (GC-044~046·056·057·065~070)${NC}"
_TSX_CHECKER="${SCRIPT_DIR}/../../../../tools/tsx-style-checker.py"
if [ -n "$_PYBIN" ] && [ -f "$_TSX_CHECKER" ] && [ ${#TSX_FILES[@]} -gt 0 ]; then
    _TSX_OUT=$(PYTHONIOENCODING=utf-8 "$_PYBIN" "$_TSX_CHECKER" "${TSX_FILES[@]}" 2>&1)
    echo "$_TSX_OUT"
    _TSX_LINE=$(echo "$_TSX_OUT" | grep "^TSX_RESULT:" || true)
    if [ -n "$_TSX_LINE" ]; then
        PASS=$((PASS + $(echo "$_TSX_LINE" | grep -oP 'PASS=\K\d+' || echo 0)))
        FAIL=$((FAIL + $(echo "$_TSX_LINE" | grep -oP 'FAIL=\K\d+' || echo 0)))
        SKIP=$((SKIP + $(echo "$_TSX_LINE" | grep -oP 'SKIP=\K\d+' || echo 0)))
        CRIT_HIGH=$((CRIT_HIGH + $(echo "$_TSX_LINE" | grep -oP 'CH=\K\d+' || echo 0)))
    fi
elif [ ${#TSX_FILES[@]} -eq 0 ]; then
    _skip "TSX 화면 표기 규칙 (GC-044~046·056·057·065~070)"
else
    echo -e "  ${YELLOW}SKIP${NC} TSX 화면 표기 규칙 (python 또는 tsx-style-checker.py 없음)"
    ((SKIP++))
fi
echo ""

# ============================================================
# 🔵 SP 원문 검증 (MSSQL — sp-checker.py)
# ============================================================
echo -e "${BOLD}${CYAN}🔵 SP 원문 검증 (MSSQL)${NC}"
_PYBIN=$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)
_SP_CHECKER="${SCRIPT_DIR}/../../../../tools/sp-checker.py"

if [ -n "$_PYBIN" ] && [ -f "$_SP_CHECKER" ]; then
    _SP_OUT=$("$_PYBIN" "$_SP_CHECKER" "$TOBE_ID" "$TOBE_ROOT_WIN" 2>&1)
    echo "$_SP_OUT"
    _SP_LINE=$(echo "$_SP_OUT" | grep "^SP_RESULT:" || true)
    if [ -n "$_SP_LINE" ]; then
        _SP_PASS=$(echo "$_SP_LINE" | grep -oP 'PASS=\K\d+' || echo 0)
        _SP_FAIL=$(echo "$_SP_LINE" | grep -oP 'FAIL=\K\d+' || echo 0)
        _SP_SKIP=$(echo "$_SP_LINE" | grep -oP 'SKIP=\K\d+' || echo 0)
        _SP_CH=$(echo "$_SP_LINE" | grep -oP 'CH=\K\d+' || echo 0)
        PASS=$((PASS + _SP_PASS))
        FAIL=$((FAIL + _SP_FAIL))
        SKIP=$((SKIP + _SP_SKIP))
        CRIT_HIGH=$((CRIT_HIGH + _SP_CH))
    fi
else
    echo -e "  ${YELLOW}SKIP${NC} SP 원문 검증 (python 또는 sp-checker.py 없음)"
    ((SKIP++))
fi
echo ""

# ============================================================
# 🔵 SP 실측 시그니처 ↔ 코드 대조 (GC-055 — tools/sp-signature.py + tools/sig-compare.py, SIG-MISMATCH)
#    Repository 익명객체 키↔sys.parameters · DTO/TS 속성↔결과 컬럼(철자·타입) · rowstate 상수↔분기 · 다중 결과셋.
#    코어 Phase2 가 생성 직후 같은 대조를 돌리지만, 산문 경로·수동 수정·소급 감사용 사후 그물로 여기서도 돈다.
# ============================================================
echo -e "${BOLD}${CYAN}🔵 SP 시그니처 ↔ 코드 대조 (GC-055 SIG-MISMATCH)${NC}"
_PYBIN=$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)
_SPSIG_TOOL="${SCRIPT_DIR}/../../../../tools/sp-signature.py"
_SIGCMP_TOOL="${SCRIPT_DIR}/../../../../tools/sig-compare.py"
_LOGS_ROOT_WIN=$(get_cfg "LOGS_ROOT")
_SPSIG_OUT="${_LOGS_ROOT_WIN:-.}/${TOBE_ID}_SPSIG.json"

if [ -n "$_PYBIN" ] && [ -f "$_SPSIG_TOOL" ] && [ -f "$_SIGCMP_TOOL" ] && [ -n "$TOBE_ROOT_WIN" ]; then
    _SPSIG_LINE=$("$_PYBIN" "$_SPSIG_TOOL" "$TOBE_ID" "$TOBE_ROOT_WIN" --out "$_SPSIG_OUT" 2>&1 | grep "^SPSIG_RESULT:" || true)
    if echo "$_SPSIG_LINE" | grep -q "SKIP=1"; then
        echo -e "  ${YELLOW}SKIP${NC} SP 시그니처 실측 불가 (pymssql/DB) — 대조 생략"
        ((SKIP++))
    elif [ -z "$_SPSIG_LINE" ]; then
        echo -e "  ${YELLOW}SKIP${NC} SP 시그니처 — Repository 에서 SP 를 찾지 못함"
        ((SKIP++))
    else
        echo "  $_SPSIG_LINE"
        _SIG_OUT=$("$_PYBIN" "$_SIGCMP_TOOL" "$TOBE_ID" "$TOBE_ROOT_WIN" "$_SPSIG_OUT" 2>&1)
        echo "$_SIG_OUT" | grep -v "^SIG_RESULT:" | sed 's/^/  /'
        _SIG_LINE=$(echo "$_SIG_OUT" | grep "^SIG_RESULT:" || true)
        _SIG_CH=$(echo "$_SIG_LINE" | grep -oP 'CH=\K\d+' || echo 0)
        _SIG_LOW=$(echo "$_SIG_LINE" | grep -oP 'LOW=\K\d+' || echo 0)
        if [ "$_SIG_CH" -gt 0 ]; then
            echo -e "  ${RED}FAIL${NC} [High] [SIG-MISMATCH] SP 실측 시그니처와 코드 불일치 ${_SIG_CH}건 (GC-055)"
            FAIL=$((FAIL + 1)); CRIT_HIGH=$((CRIT_HIGH + 1))
        elif [ "$_SIG_LOW" -gt 0 ]; then
            echo -e "  ${RED}FAIL${NC} [Low] [SIG-MISMATCH] 참고 불일치 ${_SIG_LOW}건 — 입력 겸용 속성이면 무시 (GC-055)"
            FAIL=$((FAIL + 1))
        else
            echo -e "  ${GREEN}PASS${NC} SP 시그니처 ↔ Repository/DTO/TS 일치"
            ((PASS++))
        fi
    fi
else
    echo -e "  ${YELLOW}SKIP${NC} SP 시그니처 대조 (python 또는 도구 없음)"
    ((SKIP++))
fi
echo ""

# ============================================================
# ── 요약 ───────────────────────────────────────────────────
# ============================================================
TOTAL=$((PASS + FAIL + SKIP))

# ── DB: tracker 결과 기록 (UPSERT — 최초 스캔 시 행이 없어도 기록 누락 방지) ──
# asis_id는 이 시점에 알 수 없어 빈 문자열로 씨딩 — Step 4.5 UPSERT가 실값으로 채움
if [ "$USE_DB" = true ]; then
    sqlite3 "$DB" \
      "INSERT INTO tracker (tobe_id, asis_id, scan_pass, scan_fail, scan_total, phase3)
       VALUES ('${TOBE_ID}', '', ${PASS}, ${FAIL}, ${TOTAL},
               CASE WHEN ${FAIL} > 0 THEN '⚠️' ELSE '✅' END)
       ON CONFLICT(tobe_id) DO UPDATE SET
          scan_pass  = excluded.scan_pass,
          scan_fail  = excluded.scan_fail,
          scan_total = excluded.scan_total,
          phase3     = excluded.phase3,
          updated_at = datetime('now');" 2>/dev/null || true
    _db_found=$(sqlite3 "$DB" \
      "SELECT 1 FROM tracker WHERE tobe_id='${TOBE_ID}';" 2>/dev/null || true)
    [ -n "$_db_found" ] && echo -e "  ${CYAN}DB${NC} tracker 갱신 완료 (${TOBE_ID}: PASS=${PASS} FAIL=${FAIL})"
fi

echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BOLD}결과 요약: 총 ${TOTAL}건${NC}  |  ${GREEN}PASS: ${PASS}${NC}  ${RED}FAIL: ${FAIL}${NC}  ${YELLOW}SKIP: ${SKIP}${NC}"
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
# 기계용 요약줄 (무색·1줄 고정) — 오케스트레이터/verify-fix-core가 이 줄만 파싱한다.
# ANSI 색코드 때문에 '^\s*PASS\s' 류 grep 카운트가 로그에서 0이 되는 문제의 공식 대체 수단 (2026-07-28)
echo "SCAN_SUMMARY pass=${PASS} fail=${FAIL} skip=${SKIP} critical_high=${CRIT_HIGH} low=$((FAIL - CRIT_HIGH))"

if [ "$FAIL" -gt 0 ]; then
    echo -e ""
    echo -e "${RED}FAIL 항목을 수정 후 재실행하세요.${NC}"
    exit 1
else
    echo -e ""
    echo -e "${GREEN}자동 검증 통과. AI 검증(체크리스트 나머지 항목)을 계속 진행하세요.${NC}"
    exit 0
fi
