#!/usr/bin/env bash
# Native (on the Raspberry Pi 5 itself) variant of idroid-pi5/gpu/build-reims-and-gpuhost.sh.
# Same steps, but builds with the Pi's own gcc/rustc instead of cross-compiling from x86-64.
#
# Usage (as root on the Pi):
#   IDROID_REPO=/root/iDroid bash build-gpu-native-pi.sh
# Output: /opt/idroid/gpu/{bin,lib}
set -euo pipefail

IDROID_REPO="${IDROID_REPO:-/root/iDroid}"
PROJ="${PROJ:-$(cd "$(dirname "$0")/../.." && pwd)}"
OUT_DIR="${OUT_DIR:-/root/gpu-out}"
STUB="$PROJ/idroid-pi5/gpu/display_out_linux_stub.hpp"

[ -d "$IDROID_REPO/gpu" ] || { echo "IDROID_REPO not found: $IDROID_REPO" >&2; exit 1; }
[ -f "$STUB" ] || { echo "stub not found: $STUB" >&2; exit 1; }
[ "$(uname -m)" = aarch64 ] || { echo "run this on the Pi (aarch64)" >&2; exit 1; }

# Headless SDL3 for sdl3-sys, native compilers.
TC="$OUT_DIR/sdl3-headless-native.cmake"
mkdir -p "$OUT_DIR/bin" "$OUT_DIR/lib" "$OUT_DIR/include" "$OUT_DIR/stub-inc"
cat > "$TC" <<'CM'
set(SDL_UNIX_CONSOLE_BUILD ON CACHE BOOL "" FORCE)
set(SDL_X11 OFF CACHE BOOL "" FORCE)
set(SDL_X11_XTEST OFF CACHE BOOL "" FORCE)
set(SDL_WAYLAND OFF CACHE BOOL "" FORCE)
set(SDL_KMSDRM OFF CACHE BOOL "" FORCE)
set(SDL_OPENGL OFF CACHE BOOL "" FORCE)
set(SDL_OPENGLES OFF CACHE BOOL "" FORCE)
set(SDL_VULKAN OFF CACHE BOOL "" FORCE)
set(SDL_DUMMY ON CACHE BOOL "" FORCE)
CM

echo "== 1. fetch + patch reims-vgpu and metal2vulkan"
cd "$IDROID_REPO"
bash scripts/gpu-sources.sh reims-vgpu metal2vulkan

echo "== 2. build libreims_vgpu + reims-vgpu-compile (long: 30-90 min on a Pi 5)"
RVG="$IDROID_REPO/work/src/reims-vgpu"
cd "$RVG"
export CMAKE_TOOLCHAIN_FILE="$TC"
export RVG_COMMITTED_METALLIBS=1
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-3}"   # keep RAM use in check
rm -rf target/release/build/sdl3-sys*
cargo rustc --release -p reims-vgpu-c --lib --crate-type cdylib -- \
  -C link-arg=-Wl,-soname,libreims_vgpu.so
cargo build --release -p reims-vgpu-c -p reims-vgpu-vulkan

echo "== 3. stage library"
cp target/release/libreims_vgpu_c.so "$OUT_DIR/lib/libreims_vgpu.so"
cp target/release/reims-vgpu-compile "$OUT_DIR/bin/reims-vgpu-compile"
cp crates/reims-vgpu-c/include/reims_vgpu.h "$OUT_DIR/include/"
strip --strip-unneeded "$OUT_DIR/lib/libreims_vgpu.so"
strip "$OUT_DIR/bin/reims-vgpu-compile"

echo "== 4. build gpu-host with the non-Android display stub"
cp "$STUB" "$OUT_DIR/stub-inc/display_out.hpp"
cp "$IDROID_REPO/gpu/host/gpu-host.cpp" "$IDROID_REPO/gpu/host/frame_hint.hpp" "$OUT_DIR/stub-inc/"
g++ -std=c++17 -O2 -Wall -Wextra -Wno-unused-parameter -Wno-unused-function \
  -I "$OUT_DIR/stub-inc" -I "$OUT_DIR/include" \
  -I "$RVG/crates/reims-vgpu-graphics/include" -I "$RVG/guest/kext/src" \
  -I "$IDROID_REPO/kernel" \
  "$OUT_DIR/stub-inc/gpu-host.cpp" -o "$OUT_DIR/bin/gpu-host" \
  -L "$OUT_DIR/lib" -lreims_vgpu -lpthread -ldl -lm \
  -Wl,-rpath,'$ORIGIN/../lib:$ORIGIN'
strip "$OUT_DIR/bin/gpu-host"

echo "== 5. install to /opt/idroid/gpu"
mkdir -p /opt/idroid/gpu
cp -r "$OUT_DIR/bin" "$OUT_DIR/lib" /opt/idroid/gpu/
ls -lh /opt/idroid/gpu/bin /opt/idroid/gpu/lib
echo "DONE"
