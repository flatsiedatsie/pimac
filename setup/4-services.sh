#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Installs the launcher, the browser and HDMI viewers, the start page and the auto-start services.
# HDMI=0 leaves out the HDMI viewer. Safe to rerun.
set -euo pipefail
. "$(dirname "$0")/common.sh"
require_pi
require_stopped
[ -d "$OPT/root" ] || die "run setup/3-install-macos.sh first"
[ -x "$OPT/gpu/bin/gpu-host" ] || die "run setup/2-build.sh first"
[ -f /usr/share/vulkan/icd.d/lvp_icd.json ] || die "Mesa's llvmpipe is missing (package mesa-vulkan-drivers)"

say "Launcher and browser viewer"
install -m 755 "$PROJ/idroid-pi5/start-macos.sh" "$OPT/start-macos.sh"
install -m 644 "$PROJ/idroid-pi5/web-panel-v08.py" "$OPT/mac-web-panel.py"
install -m 755 "$PROJ/idroid-pi5/keyboard-setup.py" "$OPT/keyboard-setup.py"
[ -e "$OPT/pimac.conf" ] || install -m 644 "$PROJ/idroid-pi5/pimac.conf" "$OPT/pimac.conf"
install -m 644 "$PROJ/idroid-pi5/systemd/idroid-macos.service" /etc/systemd/system/

say "Start page (Safari in macOS opens it; only reachable from the Pi itself)"
install -m 755 "$PROJ/idroid-pi5/pi-start.py" "$OPT/pi-start.py"
install -m 644 "$PROJ/idroid-pi5/systemd/idroid-start.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable idroid-macos.service idroid-start.service

if [ "${HDMI:-1}" = 1 ]; then
  say "HDMI touch viewer"
  # shellcheck disable=SC2046  # sdl2-config prints several flags
  gcc -O2 "$PROJ/idroid-pi5/hdmi-panel-v08.c" -o "$OPT/hdmi-panel.new" $(sdl2-config --cflags --libs) -lpthread
  mv "$OPT/hdmi-panel.new" "$OPT/hdmi-panel"
  install -m 644 "$PROJ/idroid-pi5/systemd/idroid-hdmi.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable idroid-hdmi.service

  cfg=/boot/firmware/config.txt
  if [ ! -f "$cfg" ]; then
    warn "$cfg not found: turn on the display driver yourself (dtoverlay=vc4-kms-v3d)"
  elif ! grep -q '^dtoverlay=vc4-kms-v3d' "$cfg"; then
    cp "$cfg" "$cfg.before-idroid"
    printf '\n[all]\ndtoverlay=vc4-kms-v3d\n' >> "$cfg"
    echo "display driver turned on (old file: $cfg.before-idroid)"
  fi
fi

warn "the browser viewer (port 8081) has no password. To keep it off the network, set WEB_LISTEN=127.0.0.1 in $OPT/pimac.conf."
say "Done. Reboot to start macOS. First boot takes a few minutes; log in as darwin / darwin."
