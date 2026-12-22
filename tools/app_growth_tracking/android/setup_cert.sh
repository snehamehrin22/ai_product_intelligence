#!/usr/bin/env bash
# One-time setup: install ~/.mitmproxy/mitmproxy-ca-cert.pem into the Android 13 (API 33)
# emulator's system cert store. Usage: android/setup_cert.sh [--avd funnel_capture]
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -x ".venv/bin/python3" ]; then
  PYTHON=".venv/bin/python3"
else
  PYTHON="../analytics_funnel_capture/.venv/bin/python3"
fi
ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ADB="$ANDROID_HOME/platform-tools/adb"
EMULATOR="$ANDROID_HOME/emulator/emulator"
AVD="${AVD:-funnel_capture}"

while [ $# -gt 0 ]; do
  case "$1" in
    --avd) shift; AVD="$1" ;;
    --avd=*) AVD="${1#--avd=}" ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done

CERT_PEM="$HOME/.mitmproxy/mitmproxy-ca-cert.pem"
if [ ! -f "$CERT_PEM" ]; then
  "$PYTHON" -c 'from mitmproxy.certs import CertStore; from pathlib import Path; CertStore.from_store(Path.home() / ".mitmproxy", "mitmproxy", 2048)'
fi
HASH="$(openssl x509 -inform PEM -subject_hash_old -in "$CERT_PEM" | head -n 1)"
TMP_CERT="/tmp/${HASH}.0"
cp "$CERT_PEM" "$TMP_CERT"

wait_for_boot() {
  "$ADB" wait-for-device
  while [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" != "1" ]; do
    sleep 2
  done
}

if ! "$ADB" devices | awk 'NR>1 && $2=="device" {found=1} END {exit !found}'; then
  nohup "$EMULATOR" -avd "$AVD" -writable-system -no-snapshot-load >/tmp/android_emulator.log 2>&1 &
  wait_for_boot
fi

"$ADB" root || true
"$ADB" wait-for-device
"$ADB" shell avbctl disable-verification 2>/dev/null || true
REMOUNT_OUT="$("$ADB" remount 2>&1 || true)"
if echo "$REMOUNT_OUT" | grep -qiE "reboot|overlayfs" && ! echo "$REMOUNT_OUT" | grep -qi "remount succeeded"; then
  "$ADB" reboot; sleep 3; wait_for_boot; "$ADB" root || true; "$ADB" wait-for-device; "$ADB" remount
fi
"$ADB" push "$TMP_CERT" "/system/etc/security/cacerts/${HASH}.0"
"$ADB" shell chmod 644 "/system/etc/security/cacerts/${HASH}.0"
rm -f "$TMP_CERT"
"$ADB" reboot; sleep 3; wait_for_boot
"$ADB" shell ls -l "/system/etc/security/cacerts/${HASH}.0"
