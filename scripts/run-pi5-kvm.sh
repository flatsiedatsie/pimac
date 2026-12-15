#!/usr/bin/env bash
# Run UniXNU (iPadOS 17.7.11 / macOS 27) on Raspberry Pi 5 DietPi KVM
# Target location on Pi 5: /opt/unixnu/run-pi5-kvm.sh
set -euo pipefail

UNIXNU_DIR="${UNIXNU_DIR:-/opt/unixnu}"
ESP_DIR="${ESP_DIR:-${UNIXNU_DIR}/esp}"
AAVMF_CODE="${AAVMF_CODE:-/usr/share/AAVMF/AAVMF_CODE.fd}"
AAVMF_VARS_TEMPLATE="${AAVMF_VARS_TEMPLATE:-/usr/share/AAVMF/AAVMF_VARS.fd}"
AAVMF_VARS="${AAVMF_VARS:-${UNIXNU_DIR}/AAVMF_VARS.fd}"
SERIAL_LOG="${SERIAL_LOG:-${UNIXNU_DIR}/serial.log}"

MEM_SIZE="${MEM_SIZE:-3400M}"
SMP_CPUS="${SMP_CPUS:-1}"
SCREEN_SIZE="${SCREEN_SIZE:-1376x1024}"
VNC_DISPLAY="${VNC_DISPLAY:-:0}"

OS_RAW="${OS_RAW:-${UNIXNU_DIR}/disks/os.raw}"
SYSTEMOS_RAW="${SYSTEMOS_RAW:-${UNIXNU_DIR}/disks/systemos.raw}"
APPOS_RAW="${APPOS_RAW:-${UNIXNU_DIR}/disks/appos.raw}"
DATA_RAW="${DATA_RAW:-${UNIXNU_DIR}/disks/data.raw}"

if [ ! -e /dev/kvm ]; then
    echo "ERROR: /dev/kvm not found. Ensure KVM is enabled on Pi 5 DietPi." >&2
    exit 1
fi
if [ ! -f "$AAVMF_CODE" ]; then
    echo "ERROR: AAVMF firmware not found at $AAVMF_CODE" >&2
    exit 1
fi
if [ ! -d "$ESP_DIR" ]; then
    echo "ERROR: ESP directory not found at $ESP_DIR" >&2
    exit 1
fi

if [ ! -f "$AAVMF_VARS" ]; then
    cp "$AAVMF_VARS_TEMPLATE" "$AAVMF_VARS"
fi

QEMU_ARGS=(
    -M "virt,virtualization=off,secure=off,gic-version=2"
    -accel kvm
    -cpu host
    -m "$MEM_SIZE"
    -smp "$SMP_CPUS"
    -drive "if=pflash,format=raw,readonly=on,file=${AAVMF_CODE}"
    -drive "if=pflash,format=raw,file=${AAVMF_VARS}"
    -drive "if=none,id=esp,format=raw,readonly=on,file=fat:${ESP_DIR}"
    -device "virtio-blk-pci,drive=esp"
    -device ramfb
    -fw_cfg "name=opt/org.unixnu/ramfb-size,string=${SCREEN_SIZE}"
    -device qemu-xhci
    -device usb-kbd
    -global virtio-mmio.force-legacy=false
    -device virtio-tablet-device
    -device virtio-keyboard-device
    -netdev user,id=net0
    -device "virtio-net-pci,netdev=net0,romfile="
    -display none
    -vnc "$VNC_DISPLAY"
    -no-reboot
    -serial "file:${SERIAL_LOG}"
    -qmp "unix:${UNIXNU_DIR}/qmp.sock,server=on,wait=off"
)

if [ -f "$OS_RAW" ]; then
    QEMU_ARGS+=(
        -blockdev "{\"driver\":\"raw\",\"node-name\":\"os\",\"read-only\":true,\"file\":{\"driver\":\"file\",\"filename\":\"${OS_RAW}\",\"read-only\":true,\"locking\":\"off\"}}"
        -device "virtio-blk-device,drive=os"
    )
fi

if [ -f "$SYSTEMOS_RAW" ]; then
    QEMU_ARGS+=(
        -blockdev "{\"driver\":\"raw\",\"node-name\":\"systemos\",\"read-only\":true,\"file\":{\"driver\":\"file\",\"filename\":\"${SYSTEMOS_RAW}\",\"read-only\":true,\"locking\":\"off\"}}"
        -device "virtio-blk-device,drive=systemos"
    )
fi

if [ -f "$APPOS_RAW" ]; then
    QEMU_ARGS+=(
        -blockdev "{\"driver\":\"raw\",\"node-name\":\"appos\",\"read-only\":true,\"file\":{\"driver\":\"file\",\"filename\":\"${APPOS_RAW}\",\"read-only\":true,\"locking\":\"off\"}}"
        -device "virtio-blk-device,drive=appos"
    )
fi

if [ -f "$DATA_RAW" ]; then
    QEMU_ARGS+=(
        -blockdev "{\"driver\":\"raw\",\"node-name\":\"data\",\"file\":{\"driver\":\"file\",\"filename\":\"${DATA_RAW}\",\"locking\":\"off\"}}"
        -device "virtio-blk-device,drive=data"
    )
fi

rm -f "$SERIAL_LOG" "${UNIXNU_DIR}/qmp.sock"
echo "Starting QEMU KVM -> VNC ${VNC_DISPLAY}, serial -> ${SERIAL_LOG}"
exec qemu-system-aarch64 "${QEMU_ARGS[@]}"
