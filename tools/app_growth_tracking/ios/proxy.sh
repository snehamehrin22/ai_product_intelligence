#!/usr/bin/env bash
# Start mitmproxy for iPhone capture.
# Usage: ios/proxy.sh <app-name> [--ignore <host> ...] [--upload] [--auth-state <logged_out|logged_in|mixed>]
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -x ".venv/bin/python3" ]; then
  PYTHON=".venv/bin/python3"
elif [ -x "../analytics_funnel_capture/.venv/bin/python3" ]; then
  PYTHON="../analytics_funnel_capture/.venv/bin/python3"
else
  echo "No .venv found. Create tools/app_growth_tracking/.venv first." >&2
  exit 1
fi

APP=""
UPLOAD=0
AUTH_STATE="logged_out"
IGNORE_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --ignore) shift; [ $# -gt 0 ] || { echo "--ignore requires a hostname" >&2; exit 1; }; IGNORE_ARGS+=("$1") ;;
    --ignore=*) IGNORE_ARGS+=("${1#--ignore=}") ;;
    --upload) UPLOAD=1 ;;
    --auth-state) shift; [ $# -gt 0 ] || { echo "--auth-state requires a value" >&2; exit 1; }; AUTH_STATE="$1" ;;
    --auth-state=*) AUTH_STATE="${1#--auth-state=}" ;;
    -*) echo "Unknown option: $1" >&2; exit 1 ;;
    *) [ -z "$APP" ] && APP="$1" || { echo "Unexpected argument: $1" >&2; exit 1; } ;;
  esac
  shift
done

[ -n "$APP" ] || { echo "usage: ios/proxy.sh <app-name> [--ignore <host> ...] [--upload] [--auth-state <logged_out|logged_in|mixed>]" >&2; exit 1; }

if [ -n "${IGNORE_HOSTS:-}" ]; then
  IFS=',' read -r -a ENV_HOSTS <<< "$IGNORE_HOSTS"
  for h in "${ENV_HOSTS[@]}"; do
    h="$(echo "$h" | tr -d '[:space:]')"
    [ -n "$h" ] && IGNORE_ARGS+=("$h")
  done
fi

MITM_ARGS=()
for h in "${IGNORE_ARGS[@]+"${IGNORE_ARGS[@]}"}"; do
  escaped="${h//./\\.}"
  MITM_ARGS+=(--ignore-hosts "(^|\\.)${escaped}(:443)?$")
done

PORT="${PORT:-8080}"
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
[ -n "$IP" ] || { echo "No Wi-Fi IP found; is the Mac on Wi-Fi?" >&2; exit 1; }

STAMP="$(date +%Y%m%d_%H%M%S)"
export FUNNEL_OUT="data/ios_${APP}_${STAMP}.jsonl"
export FUNNEL_HOSTS_OUT="data/ios_${APP}_${STAMP}.hosts.jsonl"
export FUNNEL_STEP_FILE="data/ios_step.txt"
export FUNNEL_PLATFORM="ios-app"
mkdir -p data && echo "launch" > "$FUNNEL_STEP_FILE"

cleanup() {
  if [ "$UPLOAD" -eq 1 ] && [ -s "$FUNNEL_OUT" ]; then
    echo "Uploading capture to Supabase via app-growth-tracking API..."
    "$PYTHON" core/upload_capture.py --app "$APP" --surface ios --events "$FUNNEL_OUT" --hosts "$FUNNEL_HOSTS_OUT" --auth-state "$AUTH_STATE" || \
      echo "Auto-upload failed; retry manually with: $PYTHON core/upload_capture.py --app $APP --surface ios --events $FUNNEL_OUT --hosts $FUNNEL_HOSTS_OUT --auth-state $AUTH_STATE" >&2
  fi
}
trap cleanup EXIT

cat <<EOF
iPhone: Settings > Wi-Fi > (i) > Configure Proxy > Manual (Server: $IP  Port: $PORT)
Trust cert: Settings > General > About > Certificate Trust Settings > mitmproxy ON
Logging events: $FUNNEL_OUT
Logging hosts:  $FUNNEL_HOSTS_OUT
Mark steps:     ios/mark.sh "<mobbin_screen_name>"
EOF

"$PYTHON" -c 'import sys; from mitmproxy.tools.main import mitmdump; sys.exit(mitmdump())' \
  --listen-port "$PORT" \
  -s core/mitm_addon.py \
  --set termlog_verbosity=warn \
  "${MITM_ARGS[@]+"${MITM_ARGS[@]}"}"
