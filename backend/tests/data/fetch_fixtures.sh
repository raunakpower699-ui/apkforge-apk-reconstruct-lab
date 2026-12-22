#!/usr/bin/env bash
# Optional: pull additional real samples used for manual exploration.
set -euo pipefail
BASE="https://raw.githubusercontent.com/androguard/androguard/master/tests/data"
cd "$(dirname "$0")"
for f in APK/app-prod-debug.apk APK/Test.dex APK/TestActivity_signed_both.apk AXML/test.xml; do
  out="$(basename "$f")"
  [ -f "$out" ] && continue
  echo "fetching $f"
  curl -fsSL "$BASE/$f" -o "$out"
done
echo "done"
