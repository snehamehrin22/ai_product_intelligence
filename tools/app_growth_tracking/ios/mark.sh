#!/usr/bin/env bash
# Label the funnel step on iPhone. Usage: ios/mark.sh "paywall_annual"
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
echo "${1:?usage: ios/mark.sh <step label>}" > data/ios_step.txt
echo "ios step -> $1"
