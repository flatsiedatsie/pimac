#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs every step, from a fresh DietPi to macOS starting by itself. It asks two questions, then
# needs no attention. If it stops, fix what it names and run it again: finished steps are kept.
set -euo pipefail
cd "$(dirname "$0")"
. ./common.sh
require_pi

cat <<TXT
This installs macOS 27.2.1 on this Raspberry Pi with iDroid. It will:
  - install build tools, Go and Rust, and build iDroid (about 1 to 2 hours)
  - download about 14 GB of macOS from Apple to $OPT/firmware
  - set up macOS in $OPT (25 to 40 minutes) and start it at every boot

Good to know:
  - Apple's licence only allows macOS on Apple hardware. Whether you go on is your decision.
  - macOS can be seen and controlled, without a password, by anyone on your network
    at port 8081. You can limit that afterwards in $OPT/pimac.conf.
  - This is an experiment. Use a Pi that holds nothing important.

$OPT is on: $(df -h --output=source,avail "$(existing_parent "$OPT")" | tail -1 | awk '{print $1 " (" $2 " free)"}')
TXT
if [ -n "${SSH_CONNECTION:-}" ] && [ -z "${TMUX:-}${STY:-}" ]; then
  warn "if your SSH connection drops, this stops. Better: apt-get install -y tmux; tmux; then run it again."
fi
read -r -p "Type yes to start: " answer
[ "$answer" = yes ] || die "nothing was changed"
ask_keyboard

exec > >(tee -a /var/log/pimac-install.log) 2>&1
for step in 1-prepare 2-build; do bash "./$step.sh"; done

if [ ! -e "$OPT/root" ]; then
  say "Downloading macOS from Apple (an interrupted download goes on where it stopped)"
  python3 "$IDROID_REPO/docker/fetch-firmware.py" --device "$DEVICE" --out "$OPT/firmware"
fi
for step in 3-install-macos 4-services; do bash "./$step.sh"; done

say "Everything is installed. Type 'reboot' to start macOS."
if [ -e "$OPT/.keyboard-wanted" ]; then
  echo "The on-screen keyboard comes after one more restart: log in to macOS once, then type 'reboot' again."
fi
