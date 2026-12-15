# AGENTS.md — Raspberry Pi 5 (4GB) DietPi KVM -> iPadOS 17 / macOS 27 Port

## 1. Environment & Target Hardware
- **Build Host:** Ubuntu WSL2 (`~/unixnu` — NEVER build inside `/mnt/c`).
- **Target Device:** Raspberry Pi 5 (4 GB RAM, Broadcom BCM2712, 4x Cortex-A76 ARMv8.2-A, native 16 KB pages, 54 MHz generic timer, **NO hardware arm64e PAC**).
- **Target Host OS:** DietPi 64-bit (`root@pi5-xnu.local`, working dir `/opt/unixnu/`).
- **Hardware Deployment Status:** **ONLINE / PROVISIONED** (`PI-IP`, `pi5-xnu`, `PAGESIZE=16384`, `/dev/kvm` active).
- **Accelerator:** QEMU `aarch64` with `-M virt,virtualization=off,secure=off,gic-version=2 -accel kvm -cpu host` (BCM2712 KVM rejects `gic-version=3`).
- **Reference Repos (Read-Only Truth):**
  - `./UniXNU` (core kernel, toolchain, `GopFramebuffer`, `qemu-entry`)
  - `./UniXNU-qemu` (iPadOS 17.7.11 QEMU `virt` + VirtIO input blueprint)
  - `./macOS-DroidVM` (Linux KVM `virt` + macOS 27 patches)

## 2. Agent Architecture (1 Builder + Read-Only Scouts)
- **Primary Builder (You):** Own all file edits, local builds, DietPi automation scripts, and `agent-log.md` updates.
- **Read-Only Scout Subagents:** Before modifying kernel, device tree, or QEMU flags, spawn read-only scouts to extract exact code/flags from `./UniXNU`, `./UniXNU-qemu`, and `./macOS-DroidVM`. Never guess register offsets, timer frequencies, or QEMU device flags.

## 3. Mandatory State Handoff (`agent-log.md`)
- Always read `agent-log.md` first before running commands or editing files.
- After every milestone or test cycle, append: (a) what changed, (b) exact build/test output, (c) root cause of any issue, and (d) next single action.

## 4. Test Loops (Offline Mode vs. Live Pi 5 Mode)
- **Phase A — Local WSL2 Mode (Current):**
  1. Generate and validate the DietPi first-boot automation bundle in `./dietpi-setup/`.
  2. Build `UniXNU` toolchain, kernel, and payloads inside `~/unixnu` in WSL2.
  3. Run local verification (`package/Scripts/smoke.sh` and local QEMU `aarch64` TCG boot tests) and pre-stage Pi 5 KVM launch/deploy scripts (`./scripts/pi5-kvm-iter.sh`, `./scripts/run-pi5-kvm.sh`).
- **Phase B — Live Pi 5 Mode (Active):**
  1. Stream artifacts via `tar` over `ssh` to `root@pi5-xnu.local:/opt/unixnu/` (or `PI-IP`; DietPi Dropbear has no `scp`/`sftp-server`).
  2. Run QEMU on Pi 5 via `ssh` with `-serial file:/opt/unixnu/serial.log -display none -vnc :0` wrapped in `timeout 25s`.
  3. Fetch and inspect `/opt/unixnu/serial.log` immediately after exit.

## 5. Strict Milestone Gates
- **Gate 0 (DietPi First-Boot Automation Bundle — Offline):** Generate ready-to-flash DietPi automation files in `./dietpi-setup/` (`dietpi.txt` overrides + safe patcher script, `Automation_Custom_Script.sh` for KVM/QEMU/zram/4GB swap/`/opt/unixnu`/Hailo-8L bridge, and `FLASH-README.md`).
- **Gate 1 (WSL2 Build & Smoke):** Clone reference repos, verify `UniXNU` toolchain, and pass `package/Scripts/smoke.sh` locally in WSL2.
- **Gate 2 (Pi 5 KVM Pre-Staging & Dry Run):** Adapt `./UniXNU-qemu` from Apple Silicon HVF to Linux KVM (`-M virt,gic-version=3 -accel kvm -cpu host`, 54 MHz -> 24 MHz timer scaling, `GopFramebuffer` + VNC, `virtio-tablet-pci` + `virtio-keyboard-pci`), compile payloads in WSL2, and verify QEMU command syntax locally so it is plug-and-play when DietPi boots.
- **Gate 3 (Live Pi 5 iPadOS 17.7.11 GUI — Skipped/Deferred):** Kernel `23.6.0` booted to root mount (`Waiting on IOMedia`); user prioritized Gate 4 (macOS 27).
- **Gate 4 (Stripped macOS 27):** Layer `./macOS-DroidVM` profile, add EL1 `EC == 0x00` trap handler (or offline opcode patcher) for non-hint `arm64e` PAC instructions on Cortex-A76, strip heavy `LaunchDaemons` to fit `-m 3500M` + swap, and boot desktop.
- **Gate 5 (Hailo-8L Bridge):** Connect guest (`10.0.2.2:8080`) over `virtio-net` to the DietPi host's HailoRT FastAPI inference daemon.