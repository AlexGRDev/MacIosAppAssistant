#!/usr/bin/env bash
set -euo pipefail

IPA="${1:?Usage: patch.sh <file.ipa>}"
WORK="$(mktemp -d)"
BASE="$(basename "$IPA" .ipa)"
OUT="$(dirname "$IPA")/${BASE}-patched.ipa"

echo "Extracting ${BASE}.ipa..."
unzip -q "$IPA" -d "$WORK"

PLIST="$(find "$WORK/Payload" -maxdepth 2 -name "Info.plist" | head -1)"
if [ -z "$PLIST" ]; then
  echo "Info.plist not found in IPA."
  rm -rf "$WORK"
  exit 1
fi

patch_bool() {
  local KEY="$1" VAL="$2" OLD
  OLD="$(plutil -extract "$KEY" raw -expect bool "$PLIST" 2>/dev/null || echo "(absent)")"
  plutil -replace "$KEY" -bool "$VAL" "$PLIST" 2>/dev/null \
    || plutil -insert "$KEY" -bool "$VAL" "$PLIST" 2>/dev/null \
    || { echo "Could not patch $KEY"; return; }
  echo "CHG|$KEY|$OLD|$VAL"
}

echo "Patching Info.plist..."
patch_bool UIRequiresFullScreen NO
patch_bool UILaunchToFullScreenByDefaultOnMac NO
patch_bool NSHighResolutionCapable YES
patch_bool UIApplicationSupportsIndirectInputEvents YES

echo "Repackaging..."
(cd "$WORK" && zip -qr "$OUT" Payload)
rm -rf "$WORK"
echo "New IPA created: $OUT"
