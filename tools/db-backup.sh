#!/usr/bin/env bash
# =============================================================
# tools/db-backup.sh — SQLite DB 시점별 백업 + 보관 주기 관리
# =============================================================
# 사용법:
#   bash tools/db-backup.sh                # 백업 1개 생성 + 7일 초과분 삭제
#   bash tools/db-backup.sh --keep 14      # 14일 보관
#   bash tools/db-backup.sh --no-prune     # 백업만 하고 오래된 파일 삭제 안 함
#   bash tools/db-backup.sh --list         # 현재 백업 목록 출력
# =============================================================
# 호출 시점 (자동):
#   - Step 7 종료 시 (선택적, 매 마이그레이션 종료마다)
#   - 작업자가 수동 호출 (대규모 변경 직전)
# =============================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"
BACKUP_DIR="${REPO_ROOT}/state/backups"

KEEP_DAYS=7
DO_PRUNE=1
LIST_ONLY=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --keep)     KEEP_DAYS="$2"; shift 2 ;;
        --no-prune) DO_PRUNE=0; shift ;;
        --list)     LIST_ONLY=1; shift ;;
        *)          echo -e "${RED}알 수 없는 옵션: $1${NC}"; exit 1 ;;
    esac
done

mkdir -p "$BACKUP_DIR"

if [ "$LIST_ONLY" -eq 1 ]; then
    echo -e "${BOLD}백업 목록 (${BACKUP_DIR})${NC}"
    if ls -1 "$BACKUP_DIR"/migration-*.db 2>/dev/null; then
        echo ""
        echo "총 $(ls -1 "$BACKUP_DIR"/migration-*.db 2>/dev/null | wc -l)개"
    else
        echo "  (백업 없음)"
    fi
    exit 0
fi

if [ ! -f "$DB_PATH" ]; then
    echo -e "${RED}오류:${NC} DB 없음 — $DB_PATH"
    exit 1
fi
if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}오류:${NC} sqlite3 CLI 없음"
    exit 1
fi

STAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_PATH="${BACKUP_DIR}/migration-${STAMP}.db"

echo -e "${CYAN}백업 생성 중...${NC}"
# WAL 체크포인트로 미커밋 변경을 main DB 파일로 확정 후 단순 파일 복사
# (sqlite3 .backup 명령은 Git Bash 경로 변환 문제로 실패하는 경우가 있음)
sqlite3 "$DB_PATH" "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null
cp "$DB_PATH" "$BACKUP_PATH"
# 백업 파일도 sqlite로 무결성 확인
BK_OK=$(sqlite3 "$BACKUP_PATH" "PRAGMA integrity_check;")
if [ "$BK_OK" != "ok" ]; then
    echo -e "  ${RED}FAIL${NC} 백업 무결성 실패: $BK_OK"
    rm -f "$BACKUP_PATH"
    exit 1
fi
SIZE=$(wc -c < "$BACKUP_PATH")
echo -e "  ${GREEN}OK${NC} ${BACKUP_PATH} (${SIZE} bytes)"

# 보관 정책 — KEEP_DAYS일 초과 백업 삭제
if [ "$DO_PRUNE" -eq 1 ]; then
    echo ""
    echo -e "${CYAN}${KEEP_DAYS}일 초과 백업 정리 중...${NC}"
    PRUNED=0
    while IFS= read -r f; do
        rm -f "$f"
        echo -e "  ${YELLOW}삭제${NC} $(basename "$f")"
        PRUNED=$((PRUNED + 1))
    done < <(find "$BACKUP_DIR" -name "migration-*.db" -type f -mtime "+${KEEP_DAYS}" 2>/dev/null)
    if [ "$PRUNED" -eq 0 ]; then
        echo -e "  ${GREEN}정리 대상 없음${NC}"
    else
        echo -e "  ${GREEN}${PRUNED}개 삭제${NC}"
    fi
fi

echo ""
TOTAL=$(ls -1 "$BACKUP_DIR"/migration-*.db 2>/dev/null | wc -l)
echo -e "현재 백업 ${TOTAL}개 보관 중. 목록: ${CYAN}bash tools/db-backup.sh --list${NC}"
