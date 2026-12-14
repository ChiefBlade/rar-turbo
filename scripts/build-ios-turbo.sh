#!/usr/bin/env bash
# Experimental optimized candidate; run on a standard macOS runner with Xcode.
set -euo pipefail
KODI_REV=d686683a55d50e576dd282f53fb2bf9914931b38
RAR_REV=76c0bc985b58d72dc541428a8b2918efc8b26d0a
# RAR_REV is a pinned candidate, not yet proven identical to the RC2 release.
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
work=$(mktemp -d)
printf 'Build workspace: %s\n' "$work"
xcodebuild -version
xcrun --sdk iphoneos --show-sdk-version
git init "$work/kodi"
git -C "$work/kodi" fetch --depth=1 https://github.com/xbmc/xbmc.git "$KODI_REV"
git -C "$work/kodi" checkout --detach FETCH_HEAD
mkdir -p "$work/definitions/vfs.rar"
git clone --no-checkout https://github.com/xbmc/vfs.rar.git "$work/vfs.rar"
git -C "$work/vfs.rar" checkout --detach "$RAR_REV"
python3 "$repo_root/scripts/apply-volume-observer.py" "$work/vfs.rar"
printf 'vfs.rar file://%s\n' "$work/vfs.rar" > "$work/definitions/vfs.rar/vfs.rar.txt"
cd "$work/kodi/tools/depends"
./bootstrap
./configure --host=aarch64-apple-darwin --with-platform=ios
# Only skip the dependency build for an exact cache hit produced by this
# script after a successful full dependency build. Verify all cached files.
prefix=/Users/Shared/xbmc-depends
manifest="$prefix/.rar-turbo-depends.sha256"
if [[ "${DEPENDS_CACHE_HIT:-}" == true && -s "$manifest" ]] &&
   (cd "$prefix" && shasum -a 256 -c "$manifest" >/dev/null); then
  echo "Verified dependency cache; skipping full dependency compilation"
else
  echo "Dependency cache missing or invalid; running full dependency compilation"
  rm -f "$manifest"
  make -j"$(getconf _NPROCESSORS_ONLN)"
  # Hash regular files under installed native and target prefixes, not tarballs.
  (cd "$prefix" && find . -type f ! -path './xbmc-tarballs/*' ! -name '.rar-turbo-depends.sha256' -exec shasum -a 256 {} +) > "$manifest"
  test -s "$manifest"
fi
make -C target/binary-addons ADDONS=vfs.rar ADDONS_DEFINITION_DIR="$work/definitions"
test -f ../../cmake/addons/.success
grep -Fx vfs.rar ../../cmake/addons/.success
if test -f ../../cmake/addons/.failure; then
  if grep -Fxq vfs.rar ../../cmake/addons/.failure; then exit 1; fi
fi
printf 'RAR Turbo 22.0.5.1 compilation reported successful; binary architecture and packaging still require verification.\n'
