#!/usr/bin/env bash
# Deploy staged artifacts to Raspberry Pi 5 (pi5-xnu.local), run KVM boot with
# timeout, and fetch /opt/unixnu/serial.log back to WSL2 for inspection.
#
# NOTE: Do not run until Pi 5 is flashed, booted, and reachable on the network.
set -euo pipefail

PI5_HOST="${PI5_HOST:-root@pi5-xnu.local}"
REMOTE_DIR="${REMOTE_DIR:-/opt/unixnu}"
TIMEOUT_SEC="${TIMEOUT_SEC:-25}"
LOCAL_OUT="${LOCAL_OUT:-${HOME}/unixnu/pi5-out}"
ESP_SRC="${ESP_SRC:-${HOME}/unixnu/pi5-stage/esp}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY_RUN=0
if [ "${1:-}" = "--dry-run" ]; then
    DRY_RUN=1
fi

mkdir -p "$LOCAL_OUT"

echo "=== [pi5-kvm-iter] Target: ${PI5_HOST}:${REMOTE_DIR} (timeout ${TIMEOUT_SEC}s) ==="

if [ "$DRY_RUN" -eq 1 ]; then
    echo "[DRY-RUN] ssh ${PI5_HOST} \"mkdir -p ${REMOTE_DIR}/esp\""
    echo "[DRY-RUN] upload ${SCRIPT_DIR}/run-pi5-kvm.sh -> ${PI5_HOST}:${REMOTE_DIR}/run-pi5-kvm.sh"
    if [ -d "$ESP_SRC" ]; then
        echo "[DRY-RUN] tar-stream ${ESP_SRC}/ -> ${PI5_HOST}:${REMOTE_DIR}/esp/"
    fi
    echo "[DRY-RUN] ssh ${PI5_HOST} \"timeout ${TIMEOUT_SEC}s ${REMOTE_DIR}/run-pi5-kvm.sh || true\""
    echo "[DRY-RUN] fetch ${PI5_HOST}:${REMOTE_DIR}/serial.log -> ${LOCAL_OUT}/serial.log"
else
    ssh "$PI5_HOST" "mkdir -p ${REMOTE_DIR}/esp"
    ssh "$PI5_HOST" "cat > ${REMOTE_DIR}/run-pi5-kvm.sh && chmod +x ${REMOTE_DIR}/run-pi5-kvm.sh" < "${SCRIPT_DIR}/run-pi5-kvm.sh"

    if [ -d "$ESP_SRC" ]; then
        tar -C "$ESP_SRC" -cf - . | ssh "$PI5_HOST" "tar -xf - -C ${REMOTE_DIR}/esp"
    else
        echo "NOTE: Local ESP directory not found at ${ESP_SRC}; skipping ESP upload."
    fi

    echo "=== Launching QEMU KVM on ${PI5_HOST} (timeout ${TIMEOUT_SEC}s) ==="
    ssh "$PI5_HOST" "timeout ${TIMEOUT_SEC}s ${REMOTE_DIR}/run-pi5-kvm.sh || true"

    echo "=== Fetching serial.log ==="
    ssh "$PI5_HOST" "cat ${REMOTE_DIR}/serial.log" > "${LOCAL_OUT}/serial.log" || true
fi

if [ "$DRY_RUN" -eq 0 ] && [ -f "${LOCAL_OUT}/serial.log" ]; then
    echo "=== Tail of ${LOCAL_OUT}/serial.log ==="
    tail -n 60 "${LOCAL_OUT}/serial.log"
fi
