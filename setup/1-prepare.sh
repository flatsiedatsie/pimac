#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Installs the build tools (and swap where memory is short), then fetches iDroid v0.8 and applies the Pi 5 patches. Safe to rerun.
set -euo pipefail
. "$(dirname "$0")/common.sh"
require_pi

say "Checking disk and memory"
mountpoint -q "$OPT" || warn "$OPT is not a separate disk. A USB 3 SSD or NVMe is strongly recommended (see README)."
mkdir -p "$OPT"
free_gb=$(df -BG --output=avail "$OPT" | tail -1 | tr -dc 0-9)
if [ ! -e "$OPT/root" ] && [ "$free_gb" -lt 60 ]; then
  die "only ${free_gb} GB free on $OPT; a first install needs about 60 GB. Is your SSD mounted there?"
fi
home_gb=$(df -BG --output=avail /root | tail -1 | tr -dc 0-9)
[ -d "$IDROID_REPO/build" ] || [ "$home_gb" -ge 10 ] || die "only ${home_gb} GB free for /root; building needs about 10 GB."
total_mb=$(awk '/^(MemTotal|SwapTotal):/{s+=$2} END{print int(s/1024)}' /proc/meminfo)
if [ "$total_mb" -lt 7500 ] && [ ! -e /swapfile ]; then
  echo "Only ${total_mb} MB of memory plus swap: adding a 4 GB swap file (/swapfile)."
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw,pri=10 0 0' >> /etc/fstab
fi

say "Installing packages"
apt-get update
apt-get install -y git curl ca-certificates unzip patch build-essential cmake ninja-build \
  python3 python3-pil zlib1g-dev mesa-vulkan-drivers vulkan-tools libsdl2-dev tmux procps iproute2

say "Go $GO_VERSION"
if [ "$(/usr/local/go/bin/go env GOVERSION 2>/dev/null || true)" != "go$GO_VERSION" ]; then
  [ ! -e /usr/local/go ] || die "/usr/local/go holds another Go version. Move it away, then rerun."
  tgz="/root/go$GO_VERSION.linux-arm64.tar.gz"
  download "https://go.dev/dl/go$GO_VERSION.linux-arm64.tar.gz" "$GO_SHA256" "$tgz"
  tar -C /usr/local -xzf "$tgz"
fi
go version

say "Rust (from rustup.rs)"
if ! command -v cargo >/dev/null; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /root/rustup-init.sh
  sh /root/rustup-init.sh -y
fi
cargo --version

say "iDroid $IDROID_TAG with the Pi 5 patches"
[ -d "$IDROID_REPO/.git" ] || git clone --branch "$IDROID_TAG" https://github.com/tiann/iDroid.git "$IDROID_REPO"
[ "$(git -C "$IDROID_REPO" rev-parse HEAD)" = "$IDROID_COMMIT" ] || die "$IDROID_REPO is not at $IDROID_TAG"
for name in idroid-v0.8-pi5-cortex-a76 idroid-v0.8-keyboard-permissions; do
  p="$PROJ/idroid-pi5/$name.patch"
  if git -C "$IDROID_REPO" apply --reverse --check "$p" 2>/dev/null; then
    echo "$name: already applied"
  else
    git -C "$IDROID_REPO" apply "$p"
    echo "$name: applied"
  fi
done

say "Done. Next: setup/2-build.sh"
