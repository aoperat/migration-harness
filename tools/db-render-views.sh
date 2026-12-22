#!/usr/bin/env bash
# =============================================================
# tools/db-render-views.sh — SQLite DB → Markdown view 자동 생성
# =============================================================
# 생성 대상:
#   1) specs/progress-tracker.md
#   2) .claude/commands/migrate-asis/refs/column-naming-map.md
#   3) .claude/commands/migrate-asis/refs/popup-registry.md
#   4) .claude/commands/migrate-asis/refs/known-issues.md
#   5) docs/page-sp-index.md            (페이지-SP-Table 인덱스)
#   6) state/views/guideline-conflicts.md          (지침 충돌 목록)
#   7) state/views/sp-migration-patterns.md        (SP 변환 패턴)
#   8) .claude/commands/migrate-asis/CHANGELOG.md  (지침 개선이력 GC-XXX)
#
# 사용법:
#   bash tools/db-render-views.sh                 # state/views/ 에 생성 (안전 기본)
#   bash tools/db-render-views.sh --in-place      # 원본 위치에 덮어쓰기
#   bash tools/db-render-views.sh --diff          # state/views/ 생성 후 원본과 diff
# =============================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"

# ── 출력 경로 결정 ─────────────────────────────────────────
IN_PLACE=0
RUN_DIFF=0
for arg in "$@"; do
    case "$arg" in
        --in-place) IN_PLACE=1 ;;
        --diff)     RUN_DIFF=1 ;;
        *)          echo -e "${RED}알 수 없는 옵션: $arg${NC}"; exit 1 ;;
    esac
done

if [ "$IN_PLACE" -eq 1 ]; then
    OUT_TRACKER="${REPO_ROOT}/specs/progress-tracker.md"
    OUT_COLUMN="${REPO_ROOT}/.claude/commands/migrate-asis/refs/column-naming-map.md"
    OUT_POPUP="${REPO_ROOT}/.claude/commands/migrate-asis/refs/popup-registry.md"
    OUT_KI="${REPO_ROOT}/.claude/commands/migrate-asis/refs/known-issues.md"
    mkdir -p "${REPO_ROOT}/docs"
    OUT_PAGE_SP="${REPO_ROOT}/docs/page-sp-index.md"
    # docs/page-sp-index.md 에서 state/sp-cache/... 로의 상대 경로
    CACHE_LINK_PREFIX="../state/"
    mkdir -p "${REPO_ROOT}/state/views"
    OUT_CONFLICTS="${REPO_ROOT}/state/views/guideline-conflicts.md"
    OUT_SP_PATTERNS="${REPO_ROOT}/state/views/sp-migration-patterns.md"
    OUT_CHANGELOG="${REPO_ROOT}/.claude/commands/migrate-asis/CHANGELOG.md"
else
    OUT_DIR="${REPO_ROOT}/state/views"
    mkdir -p "$OUT_DIR"
    OUT_TRACKER="${OUT_DIR}/progress-tracker.md"
    OUT_COLUMN="${OUT_DIR}/column-naming-map.md"
    OUT_POPUP="${OUT_DIR}/popup-registry.md"
    OUT_KI="${OUT_DIR}/known-issues.md"
    OUT_PAGE_SP="${OUT_DIR}/page-sp-index.md"
    # state/views/page-sp-index.md 입장에서 state/sp-cache 는 ../sp-cache
    CACHE_LINK_PREFIX="../"
    OUT_CONFLICTS="${OUT_DIR}/guideline-conflicts.md"
    OUT_SP_PATTERNS="${OUT_DIR}/sp-migration-patterns.md"
    OUT_CHANGELOG="${OUT_DIR}/CHANGELOG.md"
fi

# ── 사전 검증 ──────────────────────────────────────────────
if [ ! -f "$DB_PATH" ]; then
    echo -e "${RED}오류:${NC} DB가 없습니다: $DB_PATH"
    exit 1
fi
if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}오류:${NC} sqlite3 CLI가 없습니다."
    exit 1
fi

echo -e "${BOLD}${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${CYAN}  SQLite → Markdown view 생성${NC}"
echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════╝${NC}"
echo ""
echo -e "DB:   ${DB_PATH}"
echo -e "모드: $([ "$IN_PLACE" -eq 1 ] && echo "IN-PLACE (원본 덮어쓰기)" || echo "SAFE (state/views/ 에 생성)")"
echo ""

# =============================================================
# 1) progress-tracker.md
# =============================================================
echo -e "${CYAN}[1/8] progress-tracker.md 생성 중...${NC}"

{
cat <<'HEADER'
# 마이그레이션 현황 추적

> 자동 생성: `tools/db-render-views.sh` (SQLite `state/migration.db` 의 `tracker` 테이블)
> 수동 수정 금지 — DB 직접 UPDATE 후 재생성하세요.
>
> **Scan 컬럼**: Step 3.4에서 `phase3/scan.sh`를 실행한 결과 (`PASS/TOTAL` 형식)
> - `✅ 34/34` — 모든 검사 통과
> - `⚠️ 29/34 (FAIL 5)` — 5건 FAIL 잔존
> - `❓` — scan.sh 미실행

HEADER

sqlite3 -separator '|' "$DB_PATH" <<'SQL' | awk -F'|' '
BEGIN {
    printf "| TOBE_ID | ASIS_ID | 메뉴명 | 완료 일시 | Phase1 | Phase2a | Phase2b | Phase2c | Phase3 | Scan | 빌드 | Playwright | Step6 등록 |\n"
    printf "|---------|---------|--------|-----------|--------|---------|---------|---------|--------|------|------|------------|------------|\n"
}
{
    # Scan 컬럼 포매팅
    scan_pass = $10; scan_fail = $11; scan_total = $12
    if (scan_total == "" || scan_total == "NULL") {
        scan = "❓"
    } else if (scan_fail == 0 || scan_fail == "0") {
        scan = "✅ " scan_pass "/" scan_total
    } else {
        scan = "⚠️ " scan_pass "/" scan_total " (FAIL " scan_fail ")"
    }
    printf "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |\n",
        $1, $2, $3, $4, $5, $6, $7, $8, $9, scan, $13, $14, $15
}
'
SELECT tobe_id, asis_id, COALESCE(menu_name, ''), COALESCE(completed_at, ''),
       phase1, phase2a, phase2b, phase2c, phase3,
       COALESCE(scan_pass, ''), COALESCE(scan_fail, ''), COALESCE(scan_total, ''),
       build, playwright, register
  FROM tracker
 ORDER BY completed_at ASC, tobe_id ASC;
SQL
        # ── Spec 체크 현황 ────────────────────────────────────
        echo ""
        echo "## Spec 체크 현황"
        echo ""
        echo "> Phase 2c 완료 후 spec 품질 체크 기록 — ✅ 완료 / ⚠️ 해당항목있음 / ⏭ 해당없음 / ❓ 미검토"
        echo ""

        sqlite3 "$DB_PATH" "
SELECT
  COUNT(*) FILTER (WHERE phase2c = '✅')                    AS done,
  COUNT(*) FILTER (WHERE phase2c = '✅' AND (
      spec_conflicts_checked = '❓' OR spec_ki_checked = '❓'
      OR spec_sp_checked = '❓' OR spec_column_checked = '❓'
  ))                                                         AS unchecked,
  COUNT(*) FILTER (WHERE spec_conflicts_checked = '⚠️')    AS conflicts_warn,
  COUNT(*) FILTER (WHERE spec_ki_checked = '⚠️')           AS ki_warn
FROM tracker;" | while IFS='|' read -r done unc cw kw; do
            echo "> Phase2c 완료 **${done}건** | 미검토 **${unc}건** | 충돌 경고 **${cw}건** | KI 경고 **${kw}건**"
        done

        echo ""
        echo "| TOBE_ID | 메뉴명 | 충돌(C*) | KI | SP규칙 | 컬럼명 |"
        echo "|---------|--------|----------|----|--------|--------|"

        sqlite3 -separator '|' "$DB_PATH" "
SELECT tobe_id, COALESCE(menu_name,''),
       spec_conflicts_checked, spec_ki_checked,
       spec_sp_checked, spec_column_checked
FROM tracker
WHERE phase2c = '✅'
ORDER BY completed_at DESC;" | while IFS='|' read -r tid mn sc sk ss sco; do
            echo "| $tid | $mn | $sc | $sk | $ss | $sco |"
        done
} > "$OUT_TRACKER"

LINES=$(wc -l < "$OUT_TRACKER")
echo -e "  ${GREEN}OK${NC} $OUT_TRACKER ($LINES 줄)"

# =============================================================
# 2) column-naming-map.md
# =============================================================
echo -e "${CYAN}[2/8] column-naming-map.md 생성 중...${NC}"

{
cat <<'HEADER'
# 한글→영문 컬럼명 공용 매핑

> 자동 생성: `tools/db-render-views.sh` (SQLite `state/migration.db` 의 `column_map` 테이블)
> 추가/수정은 DB INSERT 후 재생성하세요.

## 고정 매핑 (반드시 이 이름 사용)

| 한글 | DTO 속성 (PascalCase) | TS 필드 (camelCase) | 비고 |
|------|----------------------|---------------------|------|
HEADER

sqlite3 -separator '|' "$DB_PATH" <<'SQL' | awk -F'|' '{
    printf "| %s | %s | %s | %s |\n", $1, $2, $3, $4
}'
SELECT korean,
       COALESCE(dto_name, ''),
       COALESCE(ts_name, ''),
       COALESCE(note, '')
  FROM column_map
 ORDER BY rowid;
SQL

cat <<'FOOTER'

## 도메인별 접두사 가이드

| 도메인 | 접두사 예시 | 설명 |
|--------|-------------|------|
| 학사 일반 | `hagbu`, `hakgwa`, `jeongong` | 학부/학과/전공 (DB 실컬럼 우세 표기 — hakbu·jeonkong 금지) |
| 장학 | `janghak` | 장학 관련 |
| 인사 | `dept`, `jigeub` | 부서/직급 |
| 공통코드 | `cd`, `nm` | 코드/명칭 쌍 |
| 날짜 범위 | `frDt`, `toDt` | 시작일/종료일 |

## 변환 원칙

1. 한글 컬럼은 camelCase 영문으로 변환
2. 위 표에 없는 컬럼은 의미에 맞게 작명 후 표에 추가
3. DTO는 PascalCase, TS interface는 camelCase
FOOTER
} > "$OUT_COLUMN"

LINES=$(wc -l < "$OUT_COLUMN")
echo -e "  ${GREEN}OK${NC} $OUT_COLUMN ($LINES 줄)"

# =============================================================
# 3) popup-registry.md
# =============================================================
# 구성 흐름:
#   sort_order  0: 헤더
#   sort_order 10: 정적 §1 컨트롤 3종류 (view_templates)
#   sort_order 20: 자동 생성 — app_code별 컴포넌트 표
#   sort_order 30: 정적 §2 선택 기준표 (view_templates)
#   sort_order 60: 자동 생성 — ASIS→TOBE 매핑 표
#   sort_order 70+: 정적 §7/§8/§9 (view_templates)
# =============================================================
echo -e "${CYAN}[3/8] popup-registry.md 생성 중...${NC}"

render_view_template_section() {
    # $1: 시작 sort_order (포함), $2: 끝 sort_order (제외)
    local START="$1" END="$2"
    local TMP_TPL=$(mktemp)
    sqlite3 -separator $'\x1f' "$DB_PATH" "
        SELECT REPLACE(content, char(10), char(30))
          FROM view_templates
         WHERE view_name = 'popup-registry'
           AND sort_order >= ${START}
           AND sort_order <  ${END}
         ORDER BY sort_order;
    " > "$TMP_TPL"
    while IFS= read -r row; do
        [ -z "$row" ] && continue
        echo ""
        printf '%s' "$row" | tr $'\x1e' '\n'
        echo ""
        echo "---"
    done < "$TMP_TPL"
    rm -f "$TMP_TPL"
}

render_popup_registry_table() {
    # app_code별 그룹화
    sqlite3 -separator '|' "$DB_PATH" "SELECT DISTINCT tobe_app_code FROM popup_registry ORDER BY tobe_app_code;" | while IFS= read -r APP_CODE; do
        [ -z "$APP_CODE" ] && continue
        echo ""
        echo "### \`appCode: \"${APP_CODE}\"\`"
        echo ""
        echo "| componentCode | 화면명 | searchParams 키 | onClose 반환 주요 필드 | 비고 |"
        echo "|---------------|--------|-----------------|----------------------|------|"
        sqlite3 -separator '|' "$DB_PATH" <<SQL | awk -F'|' -v bt='`' '{
            gsub(/^\[/, "", $3); gsub(/\]$/, "", $3); gsub(/", "/, bt ", " bt, $3); gsub(/"/, bt, $3)
            gsub(/^\[/, "", $4); gsub(/\]$/, "", $4); gsub(/", "/, bt ", " bt, $4); gsub(/"/, bt, $4)
            printf "| " bt "%s" bt " | %s | %s | %s | %s |\n", $1, $2, $3, $4, $5
        }'
SELECT tobe_component,
       COALESCE(description, ''),
       COALESCE(search_params, ''),
       COALESCE(return_fields, ''),
       COALESCE(note, '')
  FROM popup_registry
 WHERE tobe_app_code = '${APP_CODE}'
 ORDER BY tobe_component;
SQL
    done
}

render_popup_asis_mapping_table() {
    echo ""
    echo "## ASIS → TOBE 팝업 매핑표"
    echo ""
    echo "| ASIS 팝업 파일 | ASIS 경로 | TOBE componentCode | TOBE appCode | 호출 컨트롤 |"
    echo "|----------------|-----------|---------------------|--------------|-------------|"
    sqlite3 -separator '|' "$DB_PATH" <<'SQL' | awk -F'|' -v bt='`' '{
        printf "| %s | %s | " bt "%s" bt " | " bt "\"%s\"" bt " | " bt "%s" bt " |\n", $1, $2, $3, $4, $5
    }'
SELECT asis_file,
       COALESCE(asis_path, ''),
       tobe_component,
       tobe_app_code,
       COALESCE(control_type, '')
  FROM popup_asis_mapping
 ORDER BY tobe_app_code, asis_file;
SQL
    echo ""
    echo "> ⚠️ 매핑 미확인 팝업은 위 표에 없다. 해당 ASIS 팝업 코드를 읽고 SP를 확인하여 동일 SP를 쓰는 TOBE 팝업을 Glob으로 찾는다."
}

{
cat <<'HEADER'
# TOBE 팝업 컴포넌트 레지스트리

> 자동 생성: `tools/db-render-views.sh` (SQLite `popup_registry` + `popup_asis_mapping` + `view_templates`)
> 정적 섹션은 `view_templates` 테이블에 저장됨. DB 수정 후 재생성하세요.
HEADER

# §1 정적: 컨트롤 3종류 (sort 10~19)
render_view_template_section 10 20

# 자동 생성: app_code별 컴포넌트 표
echo ""
echo "## app_code 별 팝업 컴포넌트"
render_popup_registry_table

# §2 정적: 팝업 선택 기준표 (sort 30~59)
render_view_template_section 30 60

# 자동 생성: ASIS → TOBE 매핑 표
render_popup_asis_mapping_table

# §7, §8, §9 정적 (sort 70+)
render_view_template_section 70 100
} > "$OUT_POPUP"

LINES=$(wc -l < "$OUT_POPUP")
echo -e "  ${GREEN}OK${NC} $OUT_POPUP ($LINES 줄)"

# =============================================================
# 4) known-issues.md
# =============================================================
echo -e "${CYAN}[4/8] known-issues.md 생성 중...${NC}"

{
cat <<'HEADER'
# Known Issues — 마이그레이션 반복 오류 패턴

> 자동 생성: `tools/db-render-views.sh` (SQLite `known_issues` 테이블)
> 신규 항목 추가는 DB INSERT 후 재생성하세요.

HEADER

# SQLite 본문 내 줄바꿈을 마커(\x1e: RECORD SEPARATOR)로 치환해서
# 한 레코드 = 한 줄로 만들고, while read 후 마커를 다시 \n으로 복원
TMP_KI=$(mktemp)
sqlite3 -separator $'\x1f' "$DB_PATH" "
SELECT ki_no,
       title,
       REPLACE(COALESCE(fix_summary, ''), char(10), char(30))
  FROM known_issues
 WHERE status = 'active'
 ORDER BY CAST(SUBSTR(ki_no, 4) AS INTEGER), ki_no;
" > "$TMP_KI"

while IFS=$'\x1f' read -r ki_no title fix_summary; do
    [ -z "$ki_no" ] && continue
    echo ""
    echo "## ${ki_no} — ${title}"
    echo ""
    if [ -n "$fix_summary" ] && [ "$fix_summary" != "NULL" ]; then
        # 마커(\x1e)를 실제 줄바꿈으로 복원
        printf '%s' "$fix_summary" | tr $'\x1e' '\n'
        echo ""
    fi
    echo ""
    echo "---"
done < "$TMP_KI"

rm -f "$TMP_KI"
} > "$OUT_KI"

LINES=$(wc -l < "$OUT_KI")
echo -e "  ${GREEN}OK${NC} $OUT_KI ($LINES 줄)"

# =============================================================
# 5) page-sp-index.md
# =============================================================
echo -e "${CYAN}[5/8] page-sp-index.md 생성 중...${NC}"

TOTAL_PAGES=$(sqlite3 "$DB_PATH" "SELECT COUNT(DISTINCT tobe_id) FROM page_sp_mapping;")
TOTAL_SPS=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM page_sp_mapping;")
CACHED_SPS=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM page_sp_mapping WHERE cache_file IS NOT NULL;")
TOTAL_TBLS=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM page_table_mapping;")

{
cat <<HEADER
# 페이지-SP-Table 인덱스

> 자동 생성: \`tools/db-render-views.sh\` (SQLite \`page_sp_mapping\` + \`page_table_mapping\` + \`tracker\`)
> 데이터 갱신은 \`tools/scan-page-sp-tables.py\` (SP 매핑), \`tools/sp-refresh.py\` (SP 본문 캐시) 로.
>
> **현황**: ${TOTAL_PAGES} 페이지 · SP ${TOTAL_SPS}건 (캐시 ${CACHED_SPS}건) · Table ${TOTAL_TBLS}건
>
> **조회 도구**: \`python tools/sp.py --list TOBE_ID\` · \`python tools/sp.py --show TOBE_ID SP_ROLE [--live]\`

HEADER

while IFS= read -r TID; do
    TID="${TID%$'\r'}"   # Windows CRLF 보정
    [ -z "$TID" ] && continue
    INFO=$(sqlite3 -separator '|' "$DB_PATH" "SELECT COALESCE(asis_id,''), COALESCE(menu_name,'') FROM tracker WHERE tobe_id='$TID';")
    ASIS="${INFO%%|*}"
    MENU="${INFO##*|}"

    echo ""
    HDR="## ${TID}"
    [ -n "$ASIS" ] && HDR="${HDR} (ASIS: ${ASIS})"
    [ -n "$MENU" ] && HDR="${HDR} — ${MENU}"
    echo "$HDR"
    echo ""

    echo "### SP"
    echo ""
    echo "| 캐시 | sp_role | call_type | method | SP 이름 |"
    echo "|:---:|---------|-----------|--------|---------|"
    sqlite3 -separator '|' "$DB_PATH" <<SQL | awk -F'|' -v p="$CACHE_LINK_PREFIX" '{
        sp_role = $1; call_type = $2; method = $3; sp_name = $4; cache = $5
        if (cache == "" || cache == "NULL") {
            mark = "—"
        } else {
            mark = "[보기](" p cache ")"
        }
        printf "| %s | %s | %s | %s | %s |\n", mark, sp_role, call_type, method, sp_name
    }'
SELECT sp_role,
       call_type,
       COALESCE(method_name, ''),
       sp_name,
       COALESCE(SUBSTR(cache_file, 7), '')
  FROM page_sp_mapping
 WHERE tobe_id = '${TID}'
 ORDER BY sp_role;
SQL

    HAS_TBL=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM page_table_mapping WHERE tobe_id='${TID}';")
    if [ "$HAS_TBL" -gt 0 ]; then
        echo ""
        echo "### Table"
        echo ""
        echo "| 테이블 | 접근 | via sp_role |"
        echo "|--------|------|-------------|"
        sqlite3 -separator '|' "$DB_PATH" <<SQL | awk -F'|' '{
            printf "| %s | %s | %s |\n", $1, $2, $3
        }'
SELECT table_name, COALESCE(access_type, ''), COALESCE(via_sp_roles, '')
  FROM page_table_mapping
 WHERE tobe_id = '${TID}'
 ORDER BY table_name;
SQL
    fi
done < <(sqlite3 "$DB_PATH" "SELECT DISTINCT tobe_id FROM page_sp_mapping ORDER BY tobe_id;")
} > "$OUT_PAGE_SP"

LINES=$(wc -l < "$OUT_PAGE_SP")
echo -e "  ${GREEN}OK${NC} $OUT_PAGE_SP ($LINES 줄)"

# =============================================================
# 6) guideline-conflicts.md
# =============================================================
echo -e "${CYAN}[6/8] guideline-conflicts.md 생성 중...${NC}"

{
    echo "# 마이그레이션 지침 충돌 목록"
    echo ""
    echo "> 자동 생성 — \`tools/db-render-views.sh\` / 원본: \`specs/migrate-asis-conflicts-2026-05-08.md\`"
    echo "> 마지막 갱신: $(date '+%Y-%m-%d %H:%M')"
    echo ""
    echo "| ID | 심각도 | 제목 | 영역 | 해결방법 | 상태 |"
    echo "|----|--------|------|------|----------|------|"

    sqlite3 -separator '|' "$DB_PATH" "
SELECT conflict_id, severity, title, area, resolution, status
FROM guideline_conflicts
ORDER BY
    CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'MAJOR' THEN 2 ELSE 3 END,
    conflict_id;" | while IFS='|' read -r cid sev title area res stat; do
        echo "| $cid | $sev | $title | ${area:---} | ${res:---} | $stat |"
    done

    echo ""
    echo "## 상세"
    echo ""

    while IFS='|' read -r cid sev title area fa la ra fb lb rb ev rec res stat; do
        echo "### $cid — $title"
        echo ""
        echo "- **심각도**: $sev | **영역**: ${area:---} | **해결방법**: ${res:---} | **상태**: $stat"
        echo ""
        echo "| | 위치 | 규칙 |"
        echo "|-|-|-|"
        echo "| A | \`$fa\` $la | $ra |"
        echo "| B | \`$fb\` $lb | $rb |"
        echo ""
        [ -n "$ev"  ] && echo "**근거**: $ev" && echo ""
        [ -n "$rec" ] && echo "**권장**: $rec" && echo ""
        echo "---"
        echo ""
    done < <(sqlite3 -separator '|' "$DB_PATH" "
SELECT conflict_id, severity, title, area,
       file_a, location_a, rule_a,
       file_b, location_b, rule_b,
       evidence, recommended, resolution, status
FROM guideline_conflicts
ORDER BY
    CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'MAJOR' THEN 2 ELSE 3 END,
    conflict_id;")
} > "$OUT_CONFLICTS"

LINES=$(wc -l < "$OUT_CONFLICTS")
echo -e "  ${GREEN}OK${NC} $OUT_CONFLICTS ($LINES 줄)"

# =============================================================
# 7) sp-migration-patterns.md
# =============================================================
echo -e "${CYAN}[7/8] sp-migration-patterns.md 생성 중...${NC}"

{
    echo "# ASIS→TOBE SP 변환 패턴"
    echo ""
    echo "> 자동 생성 — \`tools/db-render-views.sh\` / 원본: \`specs/sp-migration-report.md\`"
    echo "> 마지막 갱신: $(date '+%Y-%m-%d %H:%M')"
    echo ""

    for cat in naming parameter case_format; do
        case $cat in
            naming)      echo "## 1. 명명 규칙 패턴" ;;
            parameter)   echo "## 2. 파라미터 변환 패턴" ;;
            case_format) echo "## 3. CASE 포매팅 패턴" ;;
        esac
        echo ""
        echo "| 패턴명 | ASIS | TOBE |"
        echo "|----|----|----|"

        while IFS='|' read -r name ap tp; do
            echo "| **$name** | ${ap:---} | ${tp:---} |"
        done < <(sqlite3 -separator '|' "$DB_PATH" "
SELECT pattern_name, asis_pattern, tobe_pattern
FROM sp_migration_patterns
WHERE category = '$cat'
ORDER BY priority;")
        echo ""
    done
} > "$OUT_SP_PATTERNS"

LINES=$(wc -l < "$OUT_SP_PATTERNS")
echo -e "  ${GREEN}OK${NC} $OUT_SP_PATTERNS ($LINES 줄)"

# =============================================================
# 8) CHANGELOG.md — 지침 개선이력 (guideline_changes)
# =============================================================
# 소급(retrofit) 대상 페이지는 저장하지 않고 tracker와 조인해 매번 계산한다.
#   대상 = tracker.completed_at 이 applied_from 보다 이른 완료 페이지
#   → 규칙이 생기기 전에 만들어진 페이지이므로 새 규칙이 반영되지 않았다.
# =============================================================
echo -e "${CYAN}[8/8] CHANGELOG.md 생성 중...${NC}"

GC_TOTAL=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM guideline_changes WHERE status='active';")
GC_RETRO=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM guideline_changes WHERE status='active' AND retrofit_needed=1;")
GC_AUTO=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM guideline_changes WHERE status='active' AND enforcement='auto-scan';")
GC_DOC=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM guideline_changes WHERE status='active' AND enforcement='doc-only';")

{
cat <<HEADER
# migrate-asis 지침 개선이력

> 자동 생성: \`tools/db-render-views.sh\` (SQLite \`state/migration.db\` 의 \`guideline_changes\` 테이블)
> **수동 수정 금지** — DB INSERT/UPDATE 후 재생성하세요.
> 마지막 갱신: $(date '+%Y-%m-%d %H:%M')

## 현황

| 활성 규칙 | 소급 필요 | 자동 검출(scan.sh) | 문서 규칙만 |
|:---:|:---:|:---:|:---:|
| ${GC_TOTAL} | ${GC_RETRO} | ${GC_AUTO} | ${GC_DOC} |

> **강제 수단(enforcement)** — \`auto-scan\`: scan.sh가 정적 검출 / \`agent-check\`: 검증 에이전트가 맥락 판단 / \`doc-only\`: 문서 규칙만 (재발 가능)
> **소급 대상 건수**는 \`tracker.completed_at < applied_from\` 인 완료 페이지 수를 매번 계산한 값입니다.

HEADER

if [ "$GC_TOTAL" -eq 0 ]; then
    echo ""
    echo "_아직 기록된 개선이력이 없습니다._"
    echo ""
    echo '```sql'
    echo "-- 기록 예시"
    echo "INSERT INTO guideline_changes"
    echo "  (chg_no, title, category, trigger_src, problem, change_summary,"
    echo "   files_changed, enforcement, scan_rule, verification,"
    echo "   retrofit_needed, retrofit_scope, applied_from, related_ki)"
    echo "VALUES"
    echo "  ('GC-001', '제목', 'sp', '계기', '문제', '개선내용',"
    echo "   '[\"refs/sp-creation-rules.md\"]', 'auto-scan', 'scan 라벨', '검증방법',"
    echo "   1, '소급 범위', '$(date '+%Y-%m-%d')', 'KI-000');"
    echo '```'
else
    # 멀티라인 필드는 known-issues 렌더러와 동일하게 \x1e 마커로 치환 후 복원
    TMP_GC=$(mktemp)
    sqlite3 -separator $'\x1f' "$DB_PATH" "
    SELECT chg_no,
           title,
           COALESCE(category, ''),
           applied_from,
           COALESCE(trigger_src, ''),
           REPLACE(COALESCE(problem, ''), char(10), char(30)),
           REPLACE(COALESCE(change_summary, ''), char(10), char(30)),
           COALESCE(files_changed, ''),
           enforcement,
           COALESCE(scan_rule, ''),
           REPLACE(COALESCE(verification, ''), char(10), char(30)),
           retrofit_needed,
           COALESCE(retrofit_scope, ''),
           COALESCE(related_ki, ''),
           (SELECT COUNT(*) FROM tracker t
             WHERE t.completed_at IS NOT NULL AND t.completed_at != ''
               AND DATE(t.completed_at) < DATE(guideline_changes.applied_from))
      FROM guideline_changes
     WHERE status = 'active'
     ORDER BY applied_from DESC, chg_no DESC;
    " > "$TMP_GC"

    while IFS=$'\x1f' read -r no title cat afrom trig prob chg files enf srule verif retro rscope ki rcount; do
        [ -z "$no" ] && continue
        echo ""
        echo "## ${no} — ${title}"
        echo ""

        # 배지 줄
        BADGE="**적용 시작**: \`${afrom}\`"
        [ -n "$cat" ] && BADGE="${BADGE} | **분류**: ${cat}"
        BADGE="${BADGE} | **강제**: \`${enf}\`"
        [ -n "$ki" ] && BADGE="${BADGE} | **연관**: ${ki}"
        echo "$BADGE"
        echo ""

        [ -n "$trig" ] && echo "**계기**: ${trig}" && echo ""

        if [ -n "$prob" ]; then
            echo "**개선 전 문제**"
            echo ""
            printf '%s' "$prob" | tr $'\x1e' '\n'
            echo ""
            echo ""
        fi

        if [ -n "$chg" ]; then
            echo "**개선 내용**"
            echo ""
            printf '%s' "$chg" | tr $'\x1e' '\n'
            echo ""
            echo ""
        fi

        if [ -n "$files" ] && [ "$files" != "NULL" ]; then
            # JSON 배열 → 백틱 목록
            echo "**수정 파일**: $(printf '%s' "$files" | sed -E 's/^\[//; s/\]$//; s/", *"/`, `/g; s/"/`/g')"
            echo ""
        fi

        [ -n "$srule" ] && echo "**scan 규칙**: \`${srule}\`" && echo ""

        if [ -n "$verif" ]; then
            echo "**검증**"
            echo ""
            printf '%s' "$verif" | tr $'\x1e' '\n'
            echo ""
            echo ""
        fi

        # 소급 — 재실행 판단의 핵심
        if [ "$retro" = "1" ]; then
            echo "> ⚠️ **소급 필요** — 이 규칙 이전에 완료된 페이지 **${rcount}건**이 미반영 상태입니다."
            [ -n "$rscope" ] && echo ">"  && echo "> 범위 한정: ${rscope}"
            echo ">"
            echo "> 대상 추출:"
            echo "> \`\`\`sql"
            echo "> SELECT tobe_id, menu_name, completed_at FROM tracker"
            echo ">  WHERE completed_at IS NOT NULL AND completed_at != ''"
            echo ">    AND DATE(completed_at) < DATE('${afrom}')"
            echo ">  ORDER BY completed_at DESC;"
            echo "> \`\`\`"
        else
            echo "> ✅ 소급 불필요 — \`${afrom}\` 이후 신규 페이지에만 적용됩니다."
        fi
        echo ""
        echo "---"
    done < "$TMP_GC"

    rm -f "$TMP_GC"
fi
} > "$OUT_CHANGELOG"

LINES=$(wc -l < "$OUT_CHANGELOG")
echo -e "  ${GREEN}OK${NC} $OUT_CHANGELOG ($LINES 줄)"

# =============================================================
# diff (옵션)
# =============================================================
if [ "$RUN_DIFF" -eq 1 ] && [ "$IN_PLACE" -eq 0 ]; then
    echo ""
    echo -e "${BOLD}${CYAN}━━━ 원본과 diff ━━━${NC}"
    for pair in \
        "specs/progress-tracker.md|${OUT_TRACKER}" \
        ".claude/commands/migrate-asis/refs/column-naming-map.md|${OUT_COLUMN}" \
        ".claude/commands/migrate-asis/refs/popup-registry.md|${OUT_POPUP}" \
        ".claude/commands/migrate-asis/refs/known-issues.md|${OUT_KI}"; do
        ORIG_REL="${pair%%|*}"
        VIEW_PATH="${pair##*|}"
        # 원본은 메인 워크트리에서 우선 탐색
        for try in "${REPO_ROOT}/../ACME.AI2026/${ORIG_REL}" "${REPO_ROOT}/${ORIG_REL}"; do
            if [ -f "$try" ]; then
                ORIG="$try"
                break
            fi
        done
        [ -z "${ORIG:-}" ] && continue
        DIFF_LINES=$(diff -u "$ORIG" "$VIEW_PATH" 2>&1 | wc -l)
        echo -e "  ${ORIG_REL}: ${DIFF_LINES} 줄 차이"
        ORIG=""
    done
fi

echo ""
echo -e "${GREEN}view 생성 완료.${NC}"
if [ "$IN_PLACE" -eq 0 ]; then
    echo -e "원본과 비교: ${CYAN}bash tools/db-render-views.sh --diff${NC}"
    echo -e "원본 교체:   ${CYAN}bash tools/db-render-views.sh --in-place${NC}"
fi
