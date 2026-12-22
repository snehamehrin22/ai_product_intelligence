#!/usr/bin/env bash
# Label the funnel step in the Android emulator. Usage: android/mark.sh "paywall_annual"
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
echo "${1:?usage: android/mark.sh <step label>}" > data/android_step.txt
echo "android step -> $1"
