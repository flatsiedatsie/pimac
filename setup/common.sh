# SPDX-License-Identifier: GPL-3.0-or-later
# Shared settings and checks, sourced by the numbered scripts.
# shellcheck shell=bash disable=SC2034
PROJ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPT=/opt/idroid                                   # fixed: start-macos.sh uses it too
IDROID_TAG=v0.8
IDROID_COMMIT=5513f0fb126205b2e983ee9810548dd8be78907d
IDROID_REPO="${IDROID_REPO:-/root/iDroid-v08}"
DEVICE=MacBookAir10,1
GO_VERSION=1.26.0
GO_SHA256=bd03b743eb6eb4193ea3c3fd3956546bf0e3ca5b7076c8226334afe6b75704cd
APK_URL=https://github.com/tiann/iDroid/releases/download/v0.8/iDroid-v0.8.apk
APK_SHA256=f4846666616cb02c66ad9726ec48fa128c6869a0c5bf2a6d42f516f5e121ad13
KEYBOARD_URL=https://github.com/umkasanki/ally-keyboard/releases/download/v1.10.5/AllyKeyboard-1.10.5.zip
KEYBOARD_SHA256=38622579e5d3ec547c30e0c088b2f228ae1d2021abee1f57e9577b5de9e40769
export PATH="/usr/local/go/bin:$HOME/.cargo/bin:$PATH"

say()  { printf '\n== %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

require_pi() {
  [ "$(id -u)" = 0 ] || die "run this as root"
  [ "$(uname -m)" = aarch64 ] || die "run this on the Raspberry Pi (64-bit)"
  [ "$(getconf PAGESIZE)" = 16384 ] || die "needs the Pi 5 kernel with 16 KB pages (uname -r should end in -rpi-2712)"
}

# The nearest folder above (or at) a path that exists, to ask df about.
existing_parent() {
  local d="$1"
  while [ ! -e "$d" ]; do d="$(dirname "$d")"; done
  echo "$d"
}

require_stopped() {
  if pgrep -x ikernel >/dev/null || systemctl is-active --quiet idroid-macos; then
    die "macOS is running. Stop it first: systemctl stop idroid-hdmi idroid-macos"
  fi
}

# download URL SHA256 DEST: keeps a good copy, refuses a wrong one.
download() {
  if [ -f "$3" ] && echo "$2  $3" | sha256sum -c --status; then return; fi
  curl -fL --retry 3 -o "$3.part" "$1"
  echo "$2  $3.part" | sha256sum -c --status || { rm -f "$3.part"; die "checksum mismatch: $1"; }
  mv "$3.part" "$3"
}

# Asks whether to add the on-screen keyboard, unless KEYBOARD=yes or KEYBOARD=no is set already.
ask_keyboard() {
  if [ -z "${KEYBOARD:-}" ]; then
    KEYBOARD=no
    if [ -t 0 ]; then
      cat <<TXT

Optional: an on-screen keyboard, for a touchscreen without a real keyboard.
This adds AllyKeyboard (https://github.com/umkasanki/ally-keyboard) and gives it macOS's
Accessibility permission. With that permission it can control everything in this macOS.
TXT
      read -r -p "Add AllyKeyboard and give it the Accessibility permission? (yes/no) " KEYBOARD
      [ "$KEYBOARD" = yes ] || KEYBOARD=no
    fi
  fi
  export KEYBOARD
}
