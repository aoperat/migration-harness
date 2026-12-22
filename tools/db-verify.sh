#!/usr/bin/env bash
# =============================================================
# tools/db-verify.sh — SQLite DB 무결성 + view 동기화 검증
# =============================================================
# 검증 항목:
#   1) PRAGMA integrity_check       — SQLite 자체 무결성
#   2) PRAGMA foreign_key_check     — FK 위반
#   3) 핵심 테이블 행 수 (0 이상)
#   4) tracker tobe_id 형식 검증
#   5) view 동기화 (DB → 임시 view 생성 후 원본과 행 수 비교)
#   6) dump 라운드트립 가능성
#
# 사용법:
#   bash tools/db-verify.sh                # 전체 검증
#   bash tools/db-verify.sh --quick        # 1~3만 (10초 이내)
#   bash tools/db-verify.sh --quiet        # FAIL만 출력
# =============================================================

set -uo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"

QUICK=0
QUIET=0
for arg in "$@"; do
    case "$arg" in
        --quick) QUICK=1 ;;
        --quiet) QUIET=1 ;;
        *)       echo "알 수 없는 옵션: $arg"; exit 1 ;;
    esac
done

PASS=0; FAIL=0; WARN=0

_pass() { [ "$QUIET" -eq 1 ] || echo -e "  ${GREEN}PASS${NC} $1"; PASS=$((PASS+1)); }
_fail() { echo -e "  ${RED}FAIL${NC} $1"; FAIL=$((FAIL+1)); }
_warn() { echo -e "  ${YELLOW}WARN${NC} $1"; WARN=$((WARN+1)); }

# ── 사전 검증 ──────────────────────────────────────────────
if [ ! -f "$DB_PATH" ]; then
    echo -e "${RED}DB 없음:${NC} $DB_PATH"
    exit 2
fi
if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}sqlite3 CLI 없음${NC}"
    exit 2
fi

[ "$QUIET" -eq 1 ] || {
    echo -e "${BOLD}${CYAN}╔══════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}${CYAN}  SQLite DB 검증${NC}"
    echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════╝${NC}"
    echo ""
    echo -e "DB: ${DB_PATH}"
    echo ""
}

# ── 1) integrity_check ─────────────────────────────────────
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[1] PRAGMA integrity_check${NC}"
RES=$(sqlite3 "$DB_PATH" "PRAGMA integrity_check;")
if [ "$RES" = "ok" ]; then
    _pass "integrity_check = ok"
else
    _fail "integrity_check 실패: $RES"
fi

# ── 2) foreign_key_check ──────────────────────────────────
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[2] PRAGMA foreign_key_check${NC}"
FK_RES=$(sqlite3 "$DB_PATH" "PRAGMA foreign_key_check;")
if [ -z "$FK_RES" ]; then
    _pass "FK 위반 없음"
else
    _fail "FK 위반: $FK_RES"
fi

# ── 3) 핵심 테이블 행 수 ──────────────────────────────────
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[3] 핵심 테이블 행 수${NC}"
for T in tracker known_issues column_map popup_registry popup_asis_mapping view_templates; do
    CNT=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM $T" 2>/dev/null || echo "ERR")
    if [ "$CNT" = "ERR" ]; then
        _fail "$T: 조회 실패 (테이블 없음?)"
    elif [ "$CNT" -eq 0 ] && [ "$T" != "view_templates" ]; then
        _warn "$T: 0 행 (import 미실행 또는 데이터 손실?)"
    else
        _pass "$T: $CNT 행"
    fi
done

# ── 4) tracker tobe_id 형식 검증 ──────────────────────────
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[4] tracker tobe_id 형식${NC}"
BAD_IDS=$(sqlite3 "$DB_PATH" "SELECT tobe_id FROM tracker WHERE tobe_id NOT GLOB '[A-Z]*';" | head -5)
if [ -z "$BAD_IDS" ]; then
    _pass "모든 tobe_id 가 대문자로 시작"
else
    _warn "비표준 tobe_id: $BAD_IDS"
fi

if [ "$QUICK" -eq 1 ]; then
    echo ""
    echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${BOLD}결과:${NC}  ${GREEN}PASS: $PASS${NC}  ${RED}FAIL: $FAIL${NC}  ${YELLOW}WARN: $WARN${NC}  (--quick)"
    echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    [ "$FAIL" -gt 0 ] && exit 1 || exit 0
fi

# ── 5) view 동기화 검증 ──────────────────────────────────
# DB에서 새로 생성한 view 줄 수와 메인 워크트리 원본 줄 수가 어느 정도 일치하는지
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[5] view 동기화 (db-render-views.sh 출력 vs 원본)${NC}"
TMP_DIR=$(mktemp -d)
bash "${SCRIPT_DIR}/db-render-views.sh" >/dev/null 2>&1 || true
# state/views/ 의 최신 view 파일과 원본 비교
for pair in \
    "specs/progress-tracker.md|progress-tracker.md|tracker" \
    ".claude/commands/migrate-asis/refs/column-naming-map.md|column-naming-map.md|column_map" \
    ".claude/commands/migrate-asis/refs/popup-registry.md|popup-registry.md|popup_registry" \
    ".claude/commands/migrate-asis/refs/known-issues.md|known-issues.md|known_issues"; do
    ORIG_REL="${pair%%|*}"
    rest="${pair#*|}"
    VIEW_NAME="${rest%%|*}"
    TBL="${rest##*|}"
    VIEW_PATH="${REPO_ROOT}/state/views/${VIEW_NAME}"
    # 원본은 메인 워크트리 우선
    for try in "${REPO_ROOT}/../ACME.AI2026/${ORIG_REL}" "${REPO_ROOT}/${ORIG_REL}"; do
        if [ -f "$try" ]; then ORIG="$try"; break; fi
    done
    if [ ! -f "${ORIG:-/nonexistent}" ] || [ ! -f "$VIEW_PATH" ]; then
        _warn "${VIEW_NAME}: 비교 파일 미존재"
        ORIG=""
        continue
    fi
    ORIG_LINES=$(wc -l < "$ORIG")
    VIEW_LINES=$(wc -l < "$VIEW_PATH")
    DIFF=$((VIEW_LINES > ORIG_LINES ? VIEW_LINES - ORIG_LINES : ORIG_LINES - VIEW_LINES))
    # 줄 수 차이가 원본의 30% 이내면 PASS
    THRESHOLD=$((ORIG_LINES / 3))
    if [ "$DIFF" -le "$THRESHOLD" ]; then
        _pass "${VIEW_NAME}: 원본=${ORIG_LINES}, view=${VIEW_LINES} (Δ=${DIFF}, 30% 이내)"
    else
        _warn "${VIEW_NAME}: 원본=${ORIG_LINES}, view=${VIEW_LINES} (Δ=${DIFF}, 30% 초과)"
    fi
    ORIG=""
done

# ── 6) dump 라운드트립 ──────────────────────────────────
[ "$QUIET" -eq 1 ] || echo -e "${BOLD}[6] dump 라운드트립${NC}"
TMP_DUMP=$(mktemp --suffix=.sql)
TMP_DB2=$(mktemp -u --suffix=.db)
sqlite3 "$DB_PATH" ".dump" > "$TMP_DUMP" 2>/dev/null
sqlite3 "$TMP_DB2" < "$TMP_DUMP" 2>/dev/null
ORIG_TBL=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM sqlite_master WHERE type='table';")
RES_TBL=$(sqlite3 "$TMP_DB2" "SELECT COUNT(*) FROM sqlite_master WHERE type='table';" 2>/dev/null || echo 0)
if [ "$ORIG_TBL" = "$RES_TBL" ]; then
    _pass "dump → 임시 DB 복원 OK (테이블 $ORIG_TBL 개 일치)"
else
    _fail "dump 라운드트립 실패 (원본 $ORIG_TBL, 복원 $RES_TBL)"
fi
rm -f "$TMP_DUMP" "$TMP_DB2" "${TMP_DB2}-wal" "${TMP_DB2}-shm"

# ── 요약 ────────────────────────────────────────────────
echo ""
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BOLD}결과:${NC}  ${GREEN}PASS: $PASS${NC}  ${RED}FAIL: $FAIL${NC}  ${YELLOW}WARN: $WARN${NC}"
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

if [ "$FAIL" -gt 0 ]; then
    echo -e "\n${RED}FAIL 항목을 점검하세요. DB 손상 의심 시 dump.sql 에서 복원:${NC}"
    echo -e "  bash tools/db-restore.sh --force"
    exit 1
fi
exit 0
