#!/usr/bin/env bash
# Start mitmproxy for iPhone capture.
# Usage: ios/proxy.sh <app-name> [--ignore <host> ...]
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
IGNORE_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --ignore) shift; [ $# -gt 0 ] || { echo "--ignore requires a hostname" >&2; exit 1; }; IGNORE_ARGS+=("$1") ;;
    --ignore=*) IGNORE_ARGS+=("${1#--ignore=}") ;;
    -*) echo "Unknown option: $1" >&2; exit 1 ;;
    *) [ -z "$APP" ] && APP="$1" || { echo "Unexpected argument: $1" >&2; exit 1; } ;;
  esac
  shift
done

[ -n "$APP" ] || { echo "usage: ios/proxy.sh <app-name> [--ignore <host> ...]" >&2; exit 1; }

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

cat <<EOF
iPhone: Settings > Wi-Fi > (i) > Configure Proxy > Manual (Server: $IP  Port: $PORT)
Trust cert: Settings > General > About > Certificate Trust Settings > mitmproxy ON
Logging events: $FUNNEL_OUT
Logging hosts:  $FUNNEL_HOSTS_OUT
Mark steps:     ios/mark.sh "<mobbin_screen_name>"
EOF

exec "$PYTHON" -c 'import sys; from mitmproxy.tools.main import mitmdump; sys.exit(mitmdump())' \
  --listen-port "$PORT" \
  -s core/mitm_addon.py \
  --set termlog_verbosity=warn \
  "${MITM_ARGS[@]+"${MITM_ARGS[@]}"}"
