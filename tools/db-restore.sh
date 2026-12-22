#!/usr/bin/env bash
# =============================================================
# tools/db-restore.sh — dump.sql에서 SQLite DB 복원
# =============================================================
# 사용법:
#   bash tools/db-restore.sh                       # 기본 dump (state/migration.dump.sql)
#   bash tools/db-restore.sh --in path/to/x.sql    # 특정 dump 지정
#   bash tools/db-restore.sh --force               # 기존 DB 있어도 백업 후 덮어쓰기
# =============================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"
DUMP_PATH="${REPO_ROOT}/state/migration.dump.sql"
FORCE=0

# ── 파라미터 ────────────────────────────────────────────────
while [ "$#" -gt 0 ]; do
    case "$1" in
        --in)    DUMP_PATH="$2"; shift 2 ;;
        --force) FORCE=1; shift ;;
        *)       echo -e "${RED}알 수 없는 옵션: $1${NC}"; exit 1 ;;
    esac
done

# ── 사전 검증 ──────────────────────────────────────────────
if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}오류:${NC} sqlite3 CLI가 없습니다."
    exit 1
fi

if [ ! -f "$DUMP_PATH" ]; then
    echo -e "${RED}오류:${NC} dump 파일이 없습니다: $DUMP_PATH"
    exit 1
fi

# ── 기존 DB 처리 ───────────────────────────────────────────
if [ -f "$DB_PATH" ]; then
    if [ "$FORCE" -eq 1 ]; then
        BACKUP_PATH="${DB_PATH}.$(date +%Y%m%d_%H%M%S).bak"
        cp "$DB_PATH" "$BACKUP_PATH"
        echo -e "${YELLOW}기존 DB 백업: ${BACKUP_PATH}${NC}"
        rm -f "$DB_PATH" "${DB_PATH}-wal" "${DB_PATH}-shm"
    else
        echo -e "${RED}오류:${NC} 이미 DB가 존재합니다: $DB_PATH"
        echo -e "  강제 덮어쓰기: bash tools/db-restore.sh --force"
        exit 1
    fi
fi

# ── 복원 실행 ──────────────────────────────────────────────
echo -e "${CYAN}dump.sql → DB 복원 중...${NC}"
echo -e "  소스:  ${DUMP_PATH}"
echo -e "  대상:  ${DB_PATH}"
echo ""

sqlite3 "$DB_PATH" < "$DUMP_PATH"

# ── 검증 ───────────────────────────────────────────────────
echo -e "${BOLD:-}생성된 테이블${NC}"
sqlite3 "$DB_PATH" ".tables" | sed 's/^/  /'

echo ""
INTEGRITY=$(sqlite3 "$DB_PATH" "PRAGMA integrity_check;")
if [ "$INTEGRITY" = "ok" ]; then
    echo -e "  ${GREEN}PASS${NC} integrity_check = ok"
else
    echo -e "  ${RED}FAIL${NC} integrity_check = $INTEGRITY"
    exit 1
fi

VERSION=$(sqlite3 "$DB_PATH" "SELECT value FROM schema_meta WHERE key='schema_version';" 2>/dev/null || echo "?")
echo -e "  스키마 버전: ${VERSION}"

echo ""
echo -e "${GREEN}복원 완료.${NC}"
