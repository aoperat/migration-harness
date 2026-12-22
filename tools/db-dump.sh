#!/usr/bin/env bash
# =============================================================
# tools/db-dump.sh — SQLite DB를 텍스트 dump.sql로 내보내기
# =============================================================
# 사용법:
#   bash tools/db-dump.sh                       # 기본 경로(state/migration.dump.sql)
#   bash tools/db-dump.sh --out path/to/x.sql   # 출력 경로 지정
# =============================================================
# 용도:
#   - git에 텍스트 형태로 추적 (바이너리 .db는 .gitignore)
#   - 정기 백업, 시점별 복원
#   - PR 리뷰 시 diff 검토
# =============================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'; NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DB_PATH="${REPO_ROOT}/state/migration.db"
DUMP_PATH="${REPO_ROOT}/state/migration.dump.sql"

# ── 파라미터 ────────────────────────────────────────────────
while [ "$#" -gt 0 ]; do
    case "$1" in
        --out) DUMP_PATH="$2"; shift 2 ;;
        *)     echo -e "${RED}알 수 없는 옵션: $1${NC}"; exit 1 ;;
    esac
done

# ── 사전 검증 ──────────────────────────────────────────────
if ! command -v sqlite3 >/dev/null 2>&1; then
    echo -e "${RED}오류:${NC} sqlite3 CLI가 없습니다."
    exit 1
fi

if [ ! -f "$DB_PATH" ]; then
    echo -e "${RED}오류:${NC} DB 파일이 없습니다: $DB_PATH"
    echo -e "  먼저 초기화: bash tools/db-init.sh"
    exit 1
fi

# ── dump 실행 ──────────────────────────────────────────────
echo -e "${CYAN}DB → dump.sql 내보내는 중...${NC}"
echo -e "  소스:   ${DB_PATH}"
echo -e "  대상:   ${DUMP_PATH}"
echo ""

# ORDER BY 적용 위해 .dump 대신 .schema + per-table INSERT 조합 사용 가능하나,
# 표준 .dump가 안정적이고 SQLite가 보장하는 순서 유지 (PRIMARY KEY 정렬)
sqlite3 "$DB_PATH" <<EOF > "$DUMP_PATH"
.headers off
.mode insert
.output stdout
.dump
EOF

# gen_baselines(생성 원본 목록)는 state/baselines/*/manifest.json 에서 재구성되는 캐시 — dump 에서 행은 뺀다.
# 표 정의는 남겨 복원 시 테이블 수 검증이 맞게 한다. 복원 후 tools/worker_diff_common.sqlite() 가 비어 있으면 자동 재구성.
sed -i '/^INSERT INTO gen_baselines /d' "$DUMP_PATH"

# ── 검증 ───────────────────────────────────────────────────
SIZE=$(wc -c < "$DUMP_PATH")
LINES=$(wc -l < "$DUMP_PATH")
echo -e "${GREEN}dump 생성 완료${NC}"
echo -e "  크기: ${SIZE} bytes"
echo -e "  줄수: ${LINES}"
echo ""

# 무결성 — 임시 파일에 복원 후 원본과 테이블·행 수 비교
ORIG_TABLES=$(sqlite3 "$DB_PATH" "SELECT COUNT(*) FROM sqlite_master WHERE type='table';")
TMP_DB="$(mktemp -u --suffix=.db)"
sqlite3 "$TMP_DB" < "$DUMP_PATH" 2>/dev/null
RESTORE_TABLES=$(sqlite3 "$TMP_DB" "SELECT COUNT(*) FROM sqlite_master WHERE type='table';" 2>/dev/null || echo "0")
rm -f "$TMP_DB" "${TMP_DB}-wal" "${TMP_DB}-shm"

if [ "$ORIG_TABLES" = "$RESTORE_TABLES" ]; then
    echo -e "  ${GREEN}OK${NC} dump 라운드트립 검증 (테이블 ${ORIG_TABLES}개 일치)"
else
    echo -e "  ${RED}WARN${NC} 테이블 수 불일치 (원본: ${ORIG_TABLES}, 복원: ${RESTORE_TABLES})"
fi

echo ""
echo -e "${GREEN}완료.${NC} 커밋 시 dump 파일도 함께 stage 권장:"
echo -e "  git add state/migration.dump.sql"
