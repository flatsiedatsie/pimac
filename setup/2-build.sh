#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds and installs ikernel, fwprep and the GPU bridge. The GPU part takes 30-90 minutes the
# first time and is skipped when already built (FORCE_GPU=1 builds it again).
set -euo pipefail
. "$(dirname "$0")/common.sh"
require_pi
require_stopped
[ -d "$IDROID_REPO/kernel" ] || die "run setup/1-prepare.sh first"
cd "$IDROID_REPO"

say "ikernel"
cmake -S . -B build/pi -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build/pi
install -m 755 build/pi/ikernel /usr/local/bin/ikernel

say "fwprep"
scripts/build-fwprep.sh host
install -m 755 build/host/fwprep /usr/local/bin/fwprep

say "GPU bridge"
stamp="$OPT/gpu/.built-for"
if [ "${FORCE_GPU:-0}" != 1 ] && [ "$(cat "$stamp" 2>/dev/null || true)" = "$IDROID_COMMIT" ]; then
  echo "already built"
else
  IDROID_REPO="$IDROID_REPO" OUT_DIR=/root/gpu-out-v08 PROJ="$PROJ" \
    bash "$PROJ/idroid-pi5/gpu/build-gpu-native-pi.sh"
  echo "$IDROID_COMMIT" > "$stamp"
fi

say "Done. Next: download macOS (see README), then setup/3-install-macos.sh"
