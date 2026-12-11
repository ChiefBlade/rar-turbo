#!/usr/bin/env bash
# Experimental baseline; run on a standard macOS runner with Xcode.
set -euo pipefail
KODI_REV=d686683a55d50e576dd282f53fb2bf9914931b38
RAR_REV=76c0bc985b58d72dc541428a8b2918efc8b26d0a
# RAR_REV is a pinned candidate, not yet proven identical to the RC2 release.
work=$(mktemp -d)
printf 'Build workspace: %s\n' "$work"
xcodebuild -version
xcrun --sdk iphoneos --show-sdk-version
git init "$work/kodi"
git -C "$work/kodi" fetch --depth=1 https://github.com/xbmc/xbmc.git "$KODI_REV"
git -C "$work/kodi" checkout --detach FETCH_HEAD
mkdir -p "$work/definitions/vfs.rar"
printf 'vfs.rar https://github.com/xbmc/vfs.rar %s\n' "$RAR_REV" > "$work/definitions/vfs.rar/vfs.rar.txt"
cd "$work/kodi/tools/depends"
./bootstrap
./configure --host=aarch64-apple-darwin --with-platform=ios
make -j"$(getconf _NPROCESSORS_ONLN)"
make -C target/binary-addons ADDONS=vfs.rar ADDONS_DEFINITION_DIR="$work/definitions"
test -f ../../cmake/addons/.success
grep -Fx vfs.rar ../../cmake/addons/.success
if test -f ../../cmake/addons/.failure; then
  if grep -Fxq vfs.rar ../../cmake/addons/.failure; then exit 1; fi
fi
printf 'Baseline compilation reported successful; binary architecture and packaging still require verification.\n'
