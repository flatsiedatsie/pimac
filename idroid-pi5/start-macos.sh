#!/usr/bin/env bash
set -euo pipefail
ulimit -n 65536

# Settings people may want to change live in pimac.conf.
WEB_LISTEN=0.0.0.0
PANEL=1024x640
if [ -f /opt/idroid/pimac.conf ]; then . /opt/idroid/pimac.conf; fi

# Kill ALL ikernel guest processes (every process whose /proc/$pid/exe points to /usr/local/bin/ikernel)
for p in /proc/[0-9]*; do
  exe=$(readlink -f "$p/exe" 2>/dev/null || true)
  if [ "$exe" = "/usr/local/bin/ikernel" ] || [ "$exe" = "/opt/idroid/gpu/bin/gpu-host" ]; then
    kill -9 "${p#/proc/}" 2>/dev/null || true
  fi
done
if [ -f /opt/idroid/web-panel.pid ]; then
  kill -9 "$(cat /opt/idroid/web-panel.pid)" 2>/dev/null || true
  rm -f /opt/idroid/web-panel.pid
fi
rm -f /tmp/idroid-gpu.sock
sleep 1

# The on-screen keyboard, if it was chosen: possible from the second start on.
if [ -e /opt/idroid/.keyboard-wanted ] && python3 -I /opt/idroid/keyboard-setup.py /opt/idroid/root; then
  rm -f /opt/idroid/.keyboard-wanted
fi

# Ensure Desktop Pictures directory exists with a minimal solid-color PNG fallback
mkdir -p "/opt/idroid/root/System/Library/Desktop Pictures/Solid Colors"
python3 - << 'PYEOF'
from PIL import Image
p = "/opt/idroid/root/System/Library/Desktop Pictures/Solid Colors/Solid Gray Dark.png"
Image.new("RGB", (64, 64), (30, 40, 60)).save(p)
PYEOF

VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json nohup /opt/idroid/gpu/bin/gpu-host --surface-ram 512 /tmp/idroid-gpu.sock \
  </dev/null >/opt/idroid/gpu-host.log 2>&1 &
echo $! > /opt/idroid/gpu-host.pid

for i in $(seq 1 30); do
  [ -S /tmp/idroid-gpu.sock ] && break
  sleep 0.5
done

nohup python3 /opt/idroid/mac-web-panel.py \
  --panel-host 127.0.0.1 --panel-port 27042 \
  --listen-host "$WEB_LISTEN" --listen-port 8081 \
  </dev/null >/opt/idroid/web-panel.log 2>&1 &
echo $! > /opt/idroid/web-panel.pid

nohup /usr/local/bin/ikernel \
  --root /opt/idroid/root \
  --gpu /tmp/idroid-gpu.sock \
  --panel "$PANEL" \
  --panel-port 27042 \
  --refresh 30 \
  /sbin/launchd \
  </dev/null >/opt/idroid/ikernel.log 2>&1 &
echo $! > /opt/idroid/ikernel.pid

echo "Cleanly started gpu-host, web-panel (:8081), and ikernel ($PANEL)"
