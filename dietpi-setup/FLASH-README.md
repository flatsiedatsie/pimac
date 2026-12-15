# DietPi First-Boot Automation Bundle (Raspberry Pi 5)

This folder (`./dietpi-setup/`) prepares a freshly flashed DietPi SD card for headless, automated setup as a KVM host for UniXNU (`iPadOS 17.7.11` / `macOS 27`).

## Contents
- `dietpi-overrides.txt` — `dietpi.txt` keys for headless automated setup (`pi5-xnu`, OpenSSH, APT packages for QEMU/KVM/zram/Vulkan/Python).
- `apply-dietpi-config.py` (with `.bat` and `.ps1` wrappers) — safely patches `dietpi.txt` in-place on the FAT32 boot partition without deleting DietPi's remaining defaults, and copies `Automation_Custom_Script.sh`.
- `Automation_Custom_Script.sh` — post-install script that configures:
  - LZ4 `zram` (50% RAM)
  - 4 GB `/swapfile` persisted in `/etc/fstab`
  - `dietpi` user added to `kvm`, `render`, `video`
  - `/opt/unixnu/` workspace
  - Systemd service `hailo-bridge.service` (FastAPI Hailo-8L skeleton on `0.0.0.0:8080`)

## How to Apply to a Flashed SD Card
0. **Set your own root password:** replace `CHANGE-ME` in `dietpi-overrides.txt`.
1. Flash `DietPi_RPi5-ARMv8-Trixie.img.xz` to your SD card using Raspberry Pi Imager, Balena Etcher, or Rufus.
2. Re-insert or mount the SD card's FAT32 boot partition (e.g., `D:\` on Windows, or `/mnt/d` in WSL2).
3. Run the patcher:
   - **Windows CMD:** `apply-dietpi-config.bat D:\`
   - **PowerShell:** `.\apply-dietpi-config.ps1 D:\`
   - **Python / WSL2:** `python3 apply-dietpi-config.py /mnt/d`
   (Optional: pass `--dry-run` to `apply-dietpi-config.py` first to preview.)
4. Safely eject the SD card, insert it into the Raspberry Pi 5 (with Ethernet connected), and power on.
5. Wait ~3–5 minutes for the automated first boot and APT installs to finish.

## Post-Boot Verification
SSH into the Pi 5 (`ssh root@pi5-xnu.local`, password `CHANGE-ME`) and verify:

```bash
# 1. Verify native 16 KB page size and Pi 5 2712 kernel
uname -r
getconf PAGESIZE   # Must print: 16384

# 2. Verify /dev/kvm exists and permissions
ls -l /dev/kvm
groups dietpi

# 3. Verify zram + 4 GB swapfile
swapon --show
free -h

# 4. Verify Hailo-8L FastAPI bridge skeleton
systemctl status hailo-bridge.service --no-pager
curl -s http://localhost:8080/health
```
