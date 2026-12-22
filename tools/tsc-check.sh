#!/usr/bin/env bash
# tsc-check.sh — 프론트 앱 1개 타입검사 (Step 5 빌드 플래그와 무관하게 Phase 2 레인 B 에서 실행)
#
# 사용: tools/tsc-check.sh <client_root> <app_rel> <tobe_id> [timeout_s=180]
#   client_root : FRONTEND_CLIENT_ROOT (…\80.Client\acme.app.client)
#   app_rel     : 앱 디렉터리 (client_root 기준, 예 apps/ECFF/ACNT — tsconfig.json 이 있어야 한다)
#   tobe_id     : 이번 페이지 ID — 오류 파일명이 {tobe_id}.tsx|.ts 면 own, 나머지는 masked(다른 파일·packages)
#
# 배경: VCJ003 B 산출물의 GridCtrl keyExpr 누락(TS2741 — `tsc -b` 실패)이 Step 5 빌드 off 라 PASS 로 통과했다.
# 순서:
#   ① packages 선빌드 확인 — packages/dist/types/index.d.ts 가 없으면 `tsc -b packages --force` 1회(시간 기록).
#      packages 는 html2canvas 모듈 오류(TS2307)를 상시 안고 있어 종료코드가 0 이 아니어도 .d.ts 는 내보낸다
#      (TS 5.6+). 그래서 성공 판정은 종료코드가 아니라 index.d.ts 생성 여부로 한다.
#      선빌드 없이 앱만 `tsc -p` 하면 TS6305(Output file … has not been built)가 난다.
#   ② 앱 검사 — TS ≥ 5.6(실측 5.9)이면 `tsc -b`(앱 package.json build 의 앞 절반과 동일 — 증분·참조 포함. 앱은
#      tsconfig.base 의 noEmit:true 라 JS 를 내보내지 않고 gitignore 된 tsbuildinfo 만 쓴다), 아니면 `tsc --noEmit -p`.
#      주의: `tsc -b --noEmit` 은 쓰지 않는다 — 앱 재검사가 필요할 때 TS6310(Referenced project may not disable
#      emit)만 내고 타입검사를 건너뛰어 own=0 거짓 통과가 된다(VCJ003 B 버전 실측). -b 출력에 TS6305·TS6306·TS6310
#      (참조/빌드 구성 오류)이 보이면 `-p --noEmit` 으로 1회 폴백한다.
# 출력: OWN_ERROR <줄> / MASKED_ERROR <줄>(최대 30) + 마지막 줄
#   TSC_RESULT: ran=1 errors=N own=M masked=K elapsed=Ns prebuild=Ps mode=b|p
#   TSC_RESULT: ran=0 reason=<사유> elapsed=Ns
# 종료코드: 항상 0 (판정은 요약줄로 — 호출자가 summary 로 읽는다)

set -u
CLIENT_ROOT="${1:-}"
APP_REL="${2:-}"
TOBE_ID="${3:-}"
TIMEOUT_S="${4:-180}"
START=$(date +%s)

finish_fail() {  # $1 = reason
  echo "TSC_RESULT: ran=0 reason=$1 elapsed=$(( $(date +%s) - START ))s"
  exit 0
}

[ -n "$CLIENT_ROOT" ] && [ -n "$APP_REL" ] && [ -n "$TOBE_ID" ] || finish_fail "usage"
# Windows 경로(C:\…) → posix (Git bash cygpath 가 있으면 사용)
if command -v cygpath >/dev/null 2>&1; then CLIENT_ROOT=$(cygpath -u "$CLIENT_ROOT"); fi
APP_REL="${APP_REL//\\//}"
[ -d "$CLIENT_ROOT" ] || finish_fail "no-client-root"
APP_DIR="$CLIENT_ROOT/$APP_REL"
[ -f "$APP_DIR/tsconfig.json" ] || finish_fail "no-app-tsconfig"
command -v npx >/dev/null 2>&1 || finish_fail "no-npx"

TO=""
command -v timeout >/dev/null 2>&1 && TO="timeout ${TIMEOUT_S}s"

# ① packages 선빌드
PREBUILD=0
PKG="$CLIENT_ROOT/packages"
if [ -f "$PKG/tsconfig.json" ] && [ ! -f "$PKG/dist/types/index.d.ts" ]; then
  P0=$(date +%s)
  # --force 필수: dist/.tsbuildinfo 만 남고 types/ 가 지워진 상태(vite build·정리 후 흔함)에서 증분 -b 는 "이미 내보냄"으로
  # 보고 .d.ts 를 다시 쓰지 않는다(실측 — 작업 시작 시 트리가 이 상태였다).
  ( cd "$CLIENT_ROOT" && $TO npx tsc -b packages --force --pretty false >/dev/null 2>&1 )
  rc=$?
  PREBUILD=$(( $(date +%s) - P0 ))
  echo "TSC_PREBUILD packages rc=$rc elapsed=${PREBUILD}s"
  [ $rc -eq 124 ] && finish_fail "prebuild-timeout"
  [ -f "$PKG/dist/types/index.d.ts" ] || finish_fail "prebuild-failed(rc=$rc)"
fi

# ② 앱 검사 — tsc -b --noEmit 지원 여부는 버전으로 판정 (5.6+)
VER=$(cd "$APP_DIR" && npx tsc -v 2>/dev/null | sed -n 's/^Version \([0-9]*\)\.\([0-9]*\).*/\1 \2/p')
MAJ=${VER% *}; MIN=${VER#* }
MODE=p
if [ -n "$VER" ] && { [ "$MAJ" -gt 5 ] || { [ "$MAJ" -eq 5 ] && [ "$MIN" -ge 6 ]; }; }; then MODE=b; fi

T0=$(date +%s)
if [ "$MODE" = b ]; then
  OUT=$(cd "$APP_DIR" && $TO npx tsc -b --pretty false 2>&1)
  rc=$?
  [ $rc -eq 124 ] && finish_fail "timeout(${TIMEOUT_S}s)"
  if printf '%s
' "$OUT" | grep -qE 'error TS(6305|6306|6310):'; then
    echo "TSC_FALLBACK: -b 구성 오류($(printf '%s
' "$OUT" | grep -oE 'error TS(6305|6306|6310)' | head -1)) → -p --noEmit"
    MODE=p
  fi
fi
if [ "$MODE" = p ]; then
  OUT=$(cd "$APP_DIR" && $TO npx tsc --noEmit -p tsconfig.json --pretty false 2>&1)
  rc=$?
  [ $rc -eq 124 ] && finish_fail "timeout(${TIMEOUT_S}s)"
fi

# 오류 줄: path(line,col): error TSxxxx: msg
ERRS=$(printf '%s\n' "$OUT" | grep -E '^[^ ].*\([0-9]+,[0-9]+\): error TS[0-9]+:' || true)
OWN_RE="(^|[\\/])${TOBE_ID}\.tsx?\("
if [ -n "$ERRS" ]; then
  N=$(printf '%s\n' "$ERRS" | wc -l | tr -d ' ')
  OWN_LINES=$(printf '%s\n' "$ERRS" | grep -E "$OWN_RE" || true)
  MASKED_LINES=$(printf '%s\n' "$ERRS" | grep -vE "$OWN_RE" || true)
else
  N=0; OWN_LINES=""; MASKED_LINES=""
fi
M=0; [ -n "$OWN_LINES" ] && M=$(printf '%s\n' "$OWN_LINES" | wc -l | tr -d ' ')
K=$(( N - M ))

# -p 폴백 후에도 TS6305(packages .d.ts 미빌드) 류가 남으면 검사 불가
if printf '%s
' "$OUT" | grep -qE 'error TS(6305|6306|6310):'; then
  printf '%s
' "$OUT" | grep -E 'error TS(6305|6306|6310):' | head -3
  finish_fail "build-config(TS6305/6306/6310)"
fi

# 오류 줄 0 인데 종료코드가 0/1/2 가 아니면 tsc 자체 실패(설치·옵션 오류)
if [ "$N" -eq 0 ] && [ $rc -ne 0 ] && [ $rc -ne 1 ] && [ $rc -ne 2 ]; then
  printf '%s\n' "$OUT" | tail -5
  finish_fail "tsc-failed(rc=$rc)"
fi
if [ "$N" -eq 0 ] && [ $rc -ne 0 ]; then
  # 진단 형식이 아닌 실패(옵션 오류 error TS5xxx: … 처럼 위치 없는 줄) — 확인용으로 출력
  printf '%s\n' "$OUT" | grep -E 'error TS[0-9]+' | head -5
  finish_fail "tsc-failed(rc=$rc)"
fi

[ -n "$OWN_LINES" ] && printf '%s\n' "$OWN_LINES" | sed 's/^/OWN_ERROR /'
[ -n "$MASKED_LINES" ] && printf '%s\n' "$MASKED_LINES" | head -30 | sed 's/^/MASKED_ERROR /'
echo "TSC_RESULT: ran=1 errors=$N own=$M masked=$K elapsed=$(( $(date +%s) - T0 ))s prebuild=${PREBUILD}s mode=$MODE"
exit 0
