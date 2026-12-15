#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds the macOS files from the firmware you downloaded (about 25-40 minutes), then adds the
# Metal driver, the DNS helper, the Pi's time zone, a plain desktop and a few settings
# (macos-settings.py), and AllyKeyboard if you want it. A finished install is never rebuilt or
# deleted: to start over, move /opt/idroid/root away yourself.
set -euo pipefail
. "$(dirname "$0")/common.sh"
require_pi
require_stopped
[ -e "$OPT/root/Applications/AllyKeyboard.app" ] || ask_keyboard
command -v fwprep >/dev/null && command -v ikernel >/dev/null || die "run setup/2-build.sh first"

fw="$OPT/firmware"
root="$OPT/root"
new="$OPT/root.new"          # unfinished install; moved to $root only once complete
stamp="$OPT/.root-installed"
settings="$OPT/.settings-applied"

if [ -e "$root" ] && [ "$(cat "$stamp" 2>/dev/null || true)" != "$IDROID_TAG" ]; then
  die "$root exists but was not made by this script. Move it away first (for example: mv $root $root-old)."
fi

if [ ! -e "$root" ]; then
  say "Checking the firmware"
  for f in DeviceTree.j313ap.im4p 141-12233-179.dmg 141-12293-176.dmg.aea 141-12228-174.dmg.aea; do
    [ -f "$fw/$f" ] || die "missing $fw/$f. Download the firmware first:
  python3 $IDROID_REPO/docker/fetch-firmware.py --device $DEVICE --out $fw"
  done
  if pgrep -x fwprep >/dev/null; then die "fwprep is already running; two at once damage each other's files"; fi

  say "Building the macOS files (log: $OPT/fwprep.log)"
  rm -f "$stamp" "$settings"
  fwprep install -firmware "$fw" -root "$new" -ikernel /usr/local/bin/ikernel \
    -device "$DEVICE" -keep > "$OPT/fwprep.log" 2>&1 \
    || { tail -30 "$OPT/fwprep.log" >&2; die "fwprep failed; rerunning starts this step over"; }
  ikernel --root "$new" /usr/bin/sw_vers
  mv "$new" "$root"
  echo "$IDROID_TAG" > "$stamp"
fi

say "Metal driver and DNS helper (from the iDroid $IDROID_TAG app)"
apk="/root/iDroid-$IDROID_TAG.apk"
download "$APK_URL" "$APK_SHA256" "$apk"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
unzip -q "$apk" 'assets/gpu-mac/*' 'assets/daemons-mac/*' -d "$tmp"
cp -R "$tmp/assets/gpu-mac/reims-graphics.bundle" "$root/System/Library/Extensions/"
install -m 755 "$tmp/assets/daemons-mac/idroid-dns" "$root/usr/libexec/idroid-dns"

say "On-screen keyboard (AllyKeyboard 1.10.5, MIT licence)"
if [ -e "$root/Applications/AllyKeyboard.app" ]; then
  echo "already installed"
elif [ "$KEYBOARD" != yes ]; then
  echo "skipped (KEYBOARD=yes setup/3-install-macos.sh adds it later)"
else
  download "$KEYBOARD_URL" "$KEYBOARD_SHA256" /root/AllyKeyboard-1.10.5.zip
  unzip -q /root/AllyKeyboard-1.10.5.zip -d "$tmp/keyboard"
  # macOS keeps its permissions in a file it makes when it first runs, so start-macos.sh
  # finishes this at the start after that (idroid-pi5/keyboard-setup.py).
  mkdir -p "$root/Applications"
  rm -rf "$root/Applications/AllyKeyboard.app.new"
  cp -R "$tmp/keyboard/AllyKeyboard.app" "$root/Applications/AllyKeyboard.app.new"
  touch "$OPT/.keyboard-wanted"
  mv "$root/Applications/AllyKeyboard.app.new" "$root/Applications/AllyKeyboard.app"
  echo "It appears after macOS has started twice."
fi

say "Time zone"
zone=$(timedatectl show -p Timezone --value 2>/dev/null || true)
if [ -n "$zone" ] && [ -f "$root/usr/share/zoneinfo.default/$zone" ]; then
  ln -sfn "/var/db/timezone/zoneinfo/$zone" "$root/private/etc/localtime"
  echo "macOS uses the Pi's time zone: $zone"
else
  warn "could not use the Pi's time zone (${zone:-unknown}); macOS will show another one"
fi

say "Moving wallpaper"
# The default video wallpaper fills iDroid's graphics memory: windows flicker and hang.
video="System/Library/Wallpapers/.default/Golden Gate.mov"
if [ -f "$root/$video" ]; then
  mkdir -p "$OPT/wallpaper-backup/$(dirname "$video")"
  mv "$root/$video" "$OPT/wallpaper-backup/$video"
  echo "video wallpaper moved to $OPT/wallpaper-backup"
fi

say "Settings: faster interface, plain desktop colour, Safari start page"
if [ -e "$settings" ]; then
  echo "already applied once; your own changes are kept"
else
  python3 -I "$PROJ/setup/macos-settings.py" "$root"
  touch "$settings"
fi

say "Registering the DNS helper"
fwprep job -root "$root"

say "Done. Next: setup/4-services.sh"
