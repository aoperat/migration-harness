#!/usr/bin/env bash
# migrate-status.sh — /migrate-asis 실행 중 실시간 진행상황 확인 (GC-021)
#
# STATUS 타임라인(migrate-logs/{TOBE_ID}_STATUS.md)은
#   · 오케스트레이터가 Step 0에서 초기화하고 직접 수행 단계 경계마다 1줄씩 append
#   · Workflow 코어의 각 에이전트가 시작/완료 시점에 1줄씩 append
# 하는 append 전용 파일이다. 이 스크립트는 그 파일을 찾아 출력만 한다.
#
# 사용:
#   bash tools/migrate-status.sh                # 가장 최근 갱신된 STATUS 1회 출력
#   bash tools/migrate-status.sh SRI020_07      # 해당 페이지 STATUS 1회 출력
#   bash tools/migrate-status.sh SRI020_07 -f   # 실시간 tail (Ctrl+C 종료)
#   bash tools/migrate-status.sh -f             # 최근 STATUS 실시간 tail
#   bash tools/migrate-status.sh --gui [ID]     # 진행 현황 창(tkinter, migrate-status-gui.pyw)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOGS_DIR="${SCRIPT_DIR}/../migrate-logs"

TOBE_ID=""
FOLLOW=0
GUI=0
for arg in "$@"; do
  case "$arg" in
    -f|--follow) FOLLOW=1 ;;
    --gui)       GUI=1 ;;
    -h|--help)   sed -n '2,15p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *)           TOBE_ID="$arg" ;;
  esac
done

if [ "$GUI" -eq 1 ]; then
  # orchestrator .venv 에는 tkinter 가 없어 Python 3.14 를 명시한다.
  # 트레이 상주 + 여러 페이지 동시 표시 창 (이미 떠 있으면 창만 앞으로)
  pyw -3.14 "${SCRIPT_DIR}/migrate-tray.pyw" --show >/dev/null 2>&1 &
  disown || true
  echo "진행 현황 창을 띄웠습니다${TOBE_ID:+ ($TOBE_ID)}"
  exit 0
fi

if [ -n "$TOBE_ID" ]; then
  FILE="${LOGS_DIR}/${TOBE_ID}_STATUS.md"
  if [ ! -f "$FILE" ]; then
    echo "❌ STATUS 파일 없음: $FILE"
    echo "   (해당 페이지의 /migrate-asis 가 아직 시작되지 않았거나, STATUS 도입(2026-08-24) 이전 실행분입니다)"
    exit 1
  fi
else
  # 가장 최근 갱신된 STATUS 파일
  FILE="$(ls -t "${LOGS_DIR}"/*_STATUS.md 2>/dev/null | head -1 || true)"
  if [ -z "$FILE" ]; then
    echo "❌ ${LOGS_DIR} 에 *_STATUS.md 가 없습니다 — 진행 중인 마이그레이션이 없습니다."
    exit 1
  fi
fi

if [ "$FOLLOW" -eq 1 ]; then
  echo "── $(basename "$FILE") 실시간 (Ctrl+C 종료) ──"
  tail -n 40 -f "$FILE"
else
  cat "$FILE"
  echo ""
  echo "── 마지막 갱신: $(date -r "$FILE" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || stat -c %y "$FILE") · 실시간: bash tools/migrate-status.sh ${TOBE_ID:+$TOBE_ID }-f ──"
fi
