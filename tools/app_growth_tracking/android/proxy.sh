#!/usr/bin/env bash
# Start mitmproxy for the sandboxed Android 13 emulator.
# Usage: android/proxy.sh <app-name> [--ignore <host> ...] [--no-boot] [--avd <name>] [--upload] [--auth-state <logged_out|logged_in|mixed>]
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

ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ADB="$ANDROID_HOME/platform-tools/adb"
EMULATOR="$ANDROID_HOME/emulator/emulator"
AVD="${AVD:-funnel_capture}"
NO_BOOT=0
UPLOAD=0
AUTH_STATE="logged_out"

APP=""
IGNORE_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --ignore) shift; [ $# -gt 0 ] || { echo "--ignore requires a hostname" >&2; exit 1; }; IGNORE_ARGS+=("$1") ;;
    --ignore=*) IGNORE_ARGS+=("${1#--ignore=}") ;;
    --avd) shift; [ $# -gt 0 ] || { echo "--avd requires a name" >&2; exit 1; }; AVD="$1" ;;
    --avd=*) AVD="${1#--avd=}" ;;
    --no-boot) NO_BOOT=1 ;;
    --upload) UPLOAD=1 ;;
    --auth-state) shift; [ $# -gt 0 ] || { echo "--auth-state requires a value" >&2; exit 1; }; AUTH_STATE="$1" ;;
    --auth-state=*) AUTH_STATE="${1#--auth-state=}" ;;
    -*) echo "Unknown option: $1" >&2; exit 1 ;;
    *) [ -z "$APP" ] && APP="$1" || { echo "Unexpected argument: $1" >&2; exit 1; } ;;
  esac
  shift
done

[ -n "$APP" ] || { echo "usage: android/proxy.sh <app-name> [--ignore <host> ...] [--no-boot] [--avd <name>] [--upload] [--auth-state <logged_out|logged_in|mixed>]" >&2; exit 1; }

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
STAMP="$(date +%Y%m%d_%H%M%S)"
export FUNNEL_OUT="data/android_${APP}_${STAMP}.jsonl"
export FUNNEL_HOSTS_OUT="data/android_${APP}_${STAMP}.hosts.jsonl"
export FUNNEL_STEP_FILE="data/android_step.txt"
export FUNNEL_PLATFORM="android-app"
mkdir -p data && echo "launch" > "$FUNNEL_STEP_FILE"

ATTACHED_RUNNING=0
cleanup() {
  if [ "$ATTACHED_RUNNING" -eq 1 ] && [ -x "$ADB" ]; then
    "$ADB" shell settings put global http_proxy :0 >/dev/null 2>&1 || true
    echo "Cleared emulator HTTP proxy."
  fi
  if [ "$UPLOAD" -eq 1 ] && [ -s "$FUNNEL_OUT" ]; then
    echo "Uploading capture to Supabase via app-growth-tracking API..."
    "$PYTHON" core/upload_capture.py --app "$APP" --surface android --events "$FUNNEL_OUT" --hosts "$FUNNEL_HOSTS_OUT" --auth-state "$AUTH_STATE" || \
      echo "Auto-upload failed; retry manually with: $PYTHON core/upload_capture.py --app $APP --surface android --events $FUNNEL_OUT --hosts $FUNNEL_HOSTS_OUT --auth-state $AUTH_STATE" >&2
  fi
}
trap cleanup EXIT

if [ -x "$ADB" ] && "$ADB" devices | awk 'NR>1 && $2=="device" {found=1} END {exit !found}'; then
  ATTACHED_RUNNING=1
  "$ADB" shell settings put global http_proxy "10.0.2.2:${PORT}"
elif [ "$NO_BOOT" -eq 0 ]; then
  [ -x "$EMULATOR" ] || { echo "emulator not found at $EMULATOR" >&2; exit 1; }
  nohup "$EMULATOR" -avd "$AVD" -writable-system -http-proxy "http://127.0.0.1:${PORT}" >/tmp/android_emulator.log 2>&1 &
  echo "Launched AVD '$AVD' (log: /tmp/android_emulator.log)"
fi

cat <<EOF
Android emulator capture ready (isolated from your personal phone).
Logging events: $FUNNEL_OUT
Logging hosts:  $FUNNEL_HOSTS_OUT
Mark steps:     android/mark.sh "<mobbin_screen_name>"
Inspect:        $PYTHON core/show_events.py $FUNNEL_OUT --hosts
EOF

"$PYTHON" -c 'import sys; from mitmproxy.tools.main import mitmdump; sys.exit(mitmdump())' \
  --listen-host 127.0.0.1 \
  --listen-port "$PORT" \
  -s core/mitm_addon.py \
  --set termlog_verbosity=warn \
  "${MITM_ARGS[@]+"${MITM_ARGS[@]}"}"
