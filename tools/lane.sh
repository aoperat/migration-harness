#!/usr/bin/env bash
# lane.sh — LangGraph 마이그레이션 여러 건을 한 레인에서 순서대로 실행 (대기열은 진행 현황 창·트레이에 표시)
#
# 사용: bash tools/lane.sh <레인이름> <인자파일> [먼저-끝나길-기다릴-TOBE_ID]
#   인자파일: 한 줄에 run 인자 하나 —  -AS-IS: /GEFF/…/KEB11U_01 -TO-BE: /ECFF/ARTI/B/VFB007_01 특이사항…
#   같은 부모의 서브페이지(_01·_02 …)는 SP 이름이 겹치므로 반드시 한 레인에서 순서대로 (병렬 레인 금지).
#
# 기록: state/lanes/<레인>.json  {lane, started_at, ids[], finished_at}  ← migrate-status-gui / migrate-tray 가 읽음
#       migrate-logs/_lane-<레인>.log, migrate-logs/_lane-<레인>-<ID>.out
LANE="$1"; ARGS="$2"; WAIT="$3"
[ -n "$LANE" ] && [ -f "$ARGS" ] || { echo "사용: bash tools/lane.sh <레인> <인자파일> [대기 TOBE_ID]"; exit 2; }
ARGS=$(cd "$(dirname "$ARGS")" && pwd)/$(basename "$ARGS")
cd "$(dirname "$0")/.." || exit 9
PY=orchestrator/.venv/Scripts/python.exe
LOG="migrate-logs/_lane-$LANE.log"
STATE="state/lanes/$LANE.json"
mkdir -p state/lanes migrate-logs
now() { date '+%Y-%m-%dT%H:%M:%S'; }
idof() { printf '%s' "$1" | sed -n 's/.*-TO-BE: *[^ ]*\/\([A-Za-z0-9_]*\).*/\1/p'; }

ids=$(while IFS= read -r l; do [ -n "$l" ] && printf '"%s",' "$(idof "$l")"; done < "$ARGS")
write_state() { printf '{"lane":"%s","started_at":"%s","ids":[%s],"finished_at":%s}\n' \
                  "$LANE" "$START" "${ids%,}" "$1" > "$STATE"; }
START=$(now); write_state null

# 진행 현황 트레이 (이미 떠 있으면 바로 끝남)
[ "${MIGRATE_TRAY:-1}" != "0" ] && cmd //c start "" pyw -3.14 tools/migrate-tray.pyw >/dev/null 2>&1

: > "$LOG"
if [ -n "$WAIT" ]; then
  echo "[$(date '+%H:%M:%S')] … $WAIT 완료 대기" | tee -a "$LOG"
  while [ "$(sqlite3 state/orchestrator.db "select status from runs where tobe_id='$WAIT' order by started_at desc limit 1;")" = "running" ]; do sleep 30; done
  echo "[$(date '+%H:%M:%S')] $WAIT 끝 — $(sqlite3 state/orchestrator.db "select status from runs where tobe_id='$WAIT' order by started_at desc limit 1;")" | tee -a "$LOG"
fi
while IFS= read -r line; do
  [ -z "$line" ] && continue
  id=$(idof "$line")
  echo "[$(date '+%H:%M:%S')] ▶ $id START" | tee -a "$LOG"
  MSYS_NO_PATHCONV=1 PYTHONIOENCODING=utf-8 $PY -m orchestrator run -- "$line" > "migrate-logs/_lane-$LANE-$id.out" 2>&1
  rc=$?
  echo "[$(date '+%H:%M:%S')] ■ $id END rc=$rc" | tee -a "$LOG"
done < "$ARGS"
write_state "\"$(now)\""
echo "LANE_DONE $LANE" | tee -a "$LOG"
