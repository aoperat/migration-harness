#!/usr/bin/env bash
# =============================================================
# tools/db-init.sh — SQLite 마이그레이션 DB 초기화
# =============================================================
# 사용법:
#   bash tools/db-init.sh              # 신규 생성 (기존 DB 있으면 실패)
#   bash tools/db-init.sh --force      # 기존 DB 삭제 후 재생성
#   bash tools/db-init.sh --from-dump  # dump.sql에서 복원 (db-restore.sh와 동일)
# =============================================================

set -euo pipefail

# ── 색상 ────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

# ── 경로 ────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"
SCHEMA_PATH="${REPO_ROOT}/state/migration.schema.sql"
DUMP_PATH="${REPO_ROOT}/state/migration.dump.sql"

# ── 파라미터 ────────────────────────────────────────────────
FORCE=0
FROM_DUMP=0
for arg in "$@"; do
    case "$arg" in
        --force)     FORCE=1 ;;
        --from-dump) FROM_DUMP=1 ;;
        *)           echo -e "${RED}알 수 없는 옵션: $arg${NC}"; exit 1 ;;
    esac
done

# ── 사전 검증 ──────────────────────────────────────────────
echo -e "${BOLD}${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${CYAN}  SQLite DB 초기화${NC}"
echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════╝${NC}"
echo ""
echo -e "DB 경로:      ${DB_PATH}"
echo -e "스키마 경로:  ${SCHEMA_PATH}"
echo ""

if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}오류:${NC} sqlite3 CLI가 없습니다."
    echo -e "  Windows: https://www.sqlite.org/download.html 에서 설치 후 PATH 등록"
    echo -e "  또는 Git Bash 기본 포함 버전 사용"
    exit 1
fi

if [ ! -f "$SCHEMA_PATH" ]; then
    echo -e "${RED}오류:${NC} 스키마 파일을 찾을 수 없습니다: $SCHEMA_PATH"
    exit 1
fi

# ── 기존 DB 처리 ───────────────────────────────────────────
if [ -f "$DB_PATH" ]; then
    if [ "$FORCE" -eq 1 ]; then
        echo -e "${YELLOW}--force 지정: 기존 DB 백업 후 삭제${NC}"
        BACKUP_PATH="${DB_PATH}.$(date +%Y%m%d_%H%M%S).bak"
        cp "$DB_PATH" "$BACKUP_PATH"
        echo -e "  백업: ${BACKUP_PATH}"
        rm -f "$DB_PATH"
        # WAL/SHM 파일도 정리
        rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
    else
        echo -e "${RED}오류:${NC} 이미 DB가 존재합니다: $DB_PATH"
        echo -e "  강제 재생성: bash tools/db-init.sh --force"
        echo -e "  덤프에서 복원: bash tools/db-init.sh --from-dump"
        exit 1
    fi
fi

# ── 초기화 실행 ────────────────────────────────────────────
if [ "$FROM_DUMP" -eq 1 ]; then
    if [ ! -f "$DUMP_PATH" ]; then
        echo -e "${RED}오류:${NC} dump 파일을 찾을 수 없습니다: $DUMP_PATH"
        exit 1
    fi
    echo -e "${CYAN}dump.sql 에서 복원 중...${NC}"
    sqlite3 "$DB_PATH" < "$DUMP_PATH"
    echo -e "${GREEN}복원 완료${NC}"
else
    echo -e "${CYAN}스키마 적용 중...${NC}"
    sqlite3 "$DB_PATH" < "$SCHEMA_PATH"
    echo -e "${GREEN}스키마 적용 완료${NC}"
fi

# ── 검증 ───────────────────────────────────────────────────
echo ""
echo -e "${BOLD}생성된 테이블${NC}"
sqlite3 "$DB_PATH" ".tables" | sed 's/^/  /'

echo ""
echo -e "${BOLD}스키마 버전${NC}"
sqlite3 "$DB_PATH" "SELECT '  ' || key || ' = ' || value FROM schema_meta;"

echo ""
echo -e "${BOLD}무결성 검사${NC}"
INTEGRITY=$(sqlite3 "$DB_PATH" "PRAGMA integrity_check;")
if [ "$INTEGRITY" = "ok" ]; then
    echo -e "  ${GREEN}PASS${NC} integrity_check = ok"
else
    echo -e "  ${RED}FAIL${NC} integrity_check = $INTEGRITY"
    exit 1
fi

echo ""
echo -e "${GREEN}DB 초기화 완료. 다음 단계:${NC}"
echo -e "  - 데이터 이전: bash tools/db-import-markdown.py (Phase 2)"
echo -e "  - 백업/dump:  bash tools/db-dump.sh"
echo -e "  - 복원:       bash tools/db-init.sh --from-dump"
