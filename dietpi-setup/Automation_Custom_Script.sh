#!/usr/bin/env bash
# DietPi Post-Install Automation Script for Pi 5 UniXNU KVM Host
# Placed on FAT32 boot partition as Automation_Custom_Script.sh

set -euo pipefail
LOG_FILE="/var/log/unixnu-firstboot.log"
exec > >(tee -a "$LOG_FILE") 2>&1

echo "=== [UniXNU Pi5 Setup] Starting at $(date -Iseconds) ==="

# 1. Configure LZ4 zram (50% of RAM)
echo "[1/5] Configuring LZ4 zram (50%)..."
if [ -f /etc/default/zramswap ]; then
    sed -i 's/^#\?ALGO=.*/ALGO=lz4/' /etc/default/zramswap
    sed -i 's/^#\?PERCENT=.*/PERCENT=50/' /etc/default/zramswap
else
    cat <<'EOF' > /etc/default/zramswap
ALGO=lz4
PERCENT=50
PRIORITY=100
EOF
fi
systemctl enable zramswap || true
systemctl restart zramswap || true

# 2. Create 4 GB /swapfile and persist in /etc/fstab
echo "[2/5] Creating 4 GB /swapfile..."
if [ ! -f /swapfile ]; then
    fallocate -l 4G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
    chmod 600 /swapfile
    mkswap /swapfile
fi
if ! swapon --show=NAME --noheadings | grep -q '^/swapfile$'; then
    swapon /swapfile || true
fi
if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw,pri=10 0 0' >> /etc/fstab
fi

# 3. Add dietpi user to kvm, render, video groups
echo "[3/5] Updating group memberships for dietpi..."
if id dietpi >/dev/null 2>&1; then
    usermod -aG kvm,render,video dietpi
fi

# 4. Create /opt/unixnu workspace
echo "[4/5] Creating /opt/unixnu/..."
mkdir -p /opt/unixnu/hailo-bridge
chown -R root:kvm /opt/unixnu
chmod -R 775 /opt/unixnu

# 5. Stage FastAPI Hailo-8L inference bridge skeleton on 0.0.0.0:8080
echo "[5/5] Staging Hailo-8L FastAPI bridge skeleton..."
cat <<'EOF' > /opt/unixnu/hailo-bridge/requirements.txt
fastapi>=0.110.0
uvicorn[standard]>=0.29.0
EOF

cat <<'EOF' > /opt/unixnu/hailo-bridge/main.py
#!/usr/bin/env python3
"""
Hailo-8L Inference Bridge Skeleton for UniXNU / macOS / iPadOS KVM Guests.
Listens on 0.0.0.0:8080 (reachable from QEMU user-net guest at 10.0.2.2:8080).
"""
import os
from fastapi import FastAPI

app = FastAPI(title="UniXNU Hailo-8L Bridge", version="0.1.0")


@app.get("/health")
def health():
    hailo_dev = os.path.exists("/dev/hailo0")
    return {
        "status": "ok",
        "hailo_device_present": hailo_dev,
        "bridge": "unixnu-hailo8l",
    }


@app.post("/v1/infer")
def infer_stub(payload: dict):
    return {
        "status": "stub",
        "message": "HailoRT inference pipeline not yet bound; skeleton active.",
        "received_keys": list(payload.keys()),
    }
EOF

python3 -m venv /opt/unixnu/hailo-bridge/.venv
/opt/unixnu/hailo-bridge/.venv/bin/pip install --upgrade pip || true
/opt/unixnu/hailo-bridge/.venv/bin/pip install -r /opt/unixnu/hailo-bridge/requirements.txt || true

cat <<'EOF' > /etc/systemd/system/hailo-bridge.service
[Unit]
Description=UniXNU Hailo-8L FastAPI Inference Bridge
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/unixnu/hailo-bridge
ExecStart=/opt/unixnu/hailo-bridge/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8080
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable hailo-bridge.service
systemctl restart hailo-bridge.service || true

echo "=== [UniXNU Pi5 Setup] Complete at $(date -Iseconds) ==="
