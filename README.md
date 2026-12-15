# pimac: macOS 27 on a Raspberry Pi 5

![Lower your expectations](https://github.com/flatsiedatsie/pimac/blob/main/pimac_slowness.gif?raw=true)


Booting **unmodified macOS 27.2.1 (`26B131`, `MacBookAir10,1`)** natively on a **Raspberry Pi 5** (Broadcom BCM2712, 4× Cortex-A76 ARMv8.2-A, 16 KB pages, 32 GB SD card + SSD) using **[tiann/iDroid](https://github.com/tiann/iDroid)** HLE (`ikernel`) + **Metal-over-Vulkan** (`reims-vgpu` + `metal2vulkan` + Mesa `llvmpipe` Vulkan 1.4), with both a **direct HDMI fullscreen KMS/DRM viewer** and a **Pointer Lock + USB HID web desktop**.




> **pimac** is a modified copy of [yrlmz14/MacOS-on-Raspberry-Pi](https://github.com/yrlmz14/MacOS-on-Raspberry-Pi) by Okan Yorulmaz, with a Wi-Fi password, a default password and a private IP address replaced by placeholders. It adds an installer for iDroid v0.8, touchscreen support, typing and real mouse clicks in the browser viewer, a fix that lets Safari load pages, and a start page with Wi-Fi settings. Everything below "Original project" describes the original.

Original Reddit thread:
https://www.reddit.com/r/raspberry_pi/comments/1yjutu9/comment/19u5584574x6t

Follow-up Reddit thread:
https://www.reddit.com/r/raspberry_pi/comments/1ylis5h/mac_os_on_pi_5_reality_check/

## Install it on your own Raspberry Pi 5

**You need:**

- A Raspberry Pi 5. 8 GB is what this was tested on; 4 GB may work, slowly.
- A cooler or fan. Everything, graphics included, runs on the main processor.
- A USB 3 SSD or NVMe of 128 GB or more, with a USB 3 cable.
- A screen, or another computer's browser.

**1. Set up the Pi.** Flash [DietPi](https://dietpi.com) (64-bit, Raspberry Pi 5) to an SD card and boot it. Choose your own root password and set up Wi-Fi or Ethernet when DietPi asks. Set your time zone too (`dietpi-config` → Language/Regional Options): macOS takes it over. Then log in as root.

**2. Mount the SSD at `/opt/idroid`.** This erases the SSD, so the installer leaves it to you. Run `lsblk` to find its name, and replace `sdX1` with it:

```bash
mkfs.ext4 /dev/sdX1
mkdir -p /opt/idroid
echo "UUID=$(blkid -s UUID -o value /dev/sdX1) /opt/idroid ext4 defaults,noatime,nofail 0 2" >> /etc/fstab
mount /opt/idroid
```

**3. Run the installer.** It asks two questions, then works on its own for two to three hours, plus the 14 GB download from Apple:

```bash
apt-get update && apt-get install -y git tmux
git clone https://github.com/flatsiedatsie/pimac.git /root/pimac
tmux
bash /root/pimac/setup/install.sh
```

If your connection drops, log in again and type `tmux attach`. If the installer stops, fix what it names and run it again: finished steps are kept.

**4. Reboot.** macOS appears on the HDMI screen (use HDMI0, next to the power port) and at `http://<your Pi's address>:8081`. The first start takes a few minutes. Log in as **`darwin`**, password **`darwin`**. Safari's start page explains the rest and has the Wi-Fi settings.

### How well tested is this?

Everything the installer does was first done by hand on one 8 GB Pi 5, and works there. **The installer itself has not yet been run from start to finish on a clean Pi.** The preparation and build steps were run on a clean Debian 13 (arm64) in Docker, and passed. The macOS install and service steps were only run there with stand-ins for Apple's files and for iDroid's own programs. The download from Apple, the first start of macOS and the on-screen keyboard appearing by itself have not been tested through these scripts. Please open an issue if something fails, with the end of `/var/log/pimac-install.log`.

### Good to know

- **Apple's licence only allows macOS on Apple hardware.** This repository contains no Apple software; the installer downloads it from Apple's servers.
- **The browser viewer has no password.** Anyone on your network can see and control macOS. To limit it to the Pi itself, set `WEB_LISTEN=127.0.0.1` in `/opt/idroid/pimac.conf`, then run `systemctl restart idroid-macos idroid-hdmi`. The screen size is in the same file.
- **Known problems:** no sound, so volume and media keys do nothing. Safari can leave a long page black or out of date when it changes after loading (Cmd+R may help), and misplaces blocks on some sites. Finder's Recents view stays on "Loading..."; ordinary folders work. macOS's on-screen keyboard appears but can't type.
- **Treat the whole Pi as open to whoever can use macOS.** `darwin` has a well-known password, and iDroid runs everything as root on the Pi; it is not a secure sandbox. Change the password in macOS (`passwd` in Terminal; not yet tested under iDroid), and don't keep anything private on this Pi.
- **On-screen keyboard:** the installer asks whether you want [AllyKeyboard](https://github.com/umkasanki/ally-keyboard). If you say yes, it also gets macOS's Accessibility permission, which lets it control everything in this macOS. It appears after macOS has started twice, as a keyboard icon at the right edge of the screen: tap it to open the keyboard, and the yellow button to shrink it again. To add it later, stop macOS and run `KEYBOARD=yes bash setup/3-install-macos.sh`. To stop it starting at login, delete `/opt/idroid/root/Users/darwin/Library/LaunchAgents/local.allykeyboard.plist`.
- **System Settings refuses your password.** Anything there that asks for a password to unlock can't be changed, even with the right one. iDroid probably lacks the part of macOS that checks it. Logging in does work. Because of this, apps that ask for a protected permission (Accessibility, for example) can't be given one there.
- **The desktop is a plain colour on purpose.** You can choose a still picture instead, but not a moving one: those fill the graphics memory, so windows flicker and macOS hangs. The installer sets the default video aside in `/opt/idroid/wallpaper-backup`.
- **Networking goes through the Pi.** macOS shows "Ethernet" whatever the Pi uses, and its Wi-Fi looks switched off.
- After installing, you can delete `/opt/idroid/firmware` to free 14 GB.

### The steps one by one

`setup/install.sh` runs these, and each can be run again by itself:

| Step | What it does |
| --- | --- |
| `setup/1-prepare.sh` | Packages, Go, Rust, swap if memory is short, iDroid v0.8 with the Pi 5 patches |
| `setup/2-build.sh` | Builds `ikernel`, `fwprep` and the GPU bridge |
| `python3 /root/iDroid-v08/docker/fetch-firmware.py --device MacBookAir10,1 --out /opt/idroid/firmware` | Downloads macOS 27.2.1 from Apple |
| `setup/3-install-macos.sh` | Builds the macOS files; adds the Metal driver, DNS helper, time zone, plain desktop colour, settings and (if you want it) the on-screen keyboard |
| `setup/4-services.sh` | Viewers, start page and starting at boot |

Stop macOS before running one again: `systemctl stop idroid-hdmi idroid-macos`.

More: [REPLICATION-GUIDE.md](REPLICATION-GUIDE.md) explains how it works and has troubleshooting; [UPGRADE-v0.8.md](UPGRADE-v0.8.md) moves an older v0.6 setup to v0.8.

# Original project

## Highlights

- **No CPU emulation, no hypervisor:** Native ARM64 macOS 27.2.1 userspace binaries (`launchd`, `WindowServer`, `Finder`, `Dock`, `ControlCenter`, `System Settings`, `Terminal`) run directly on the Pi 5's Cortex-A76 cores via `ikernel` syscall/Mach IPC HLE.
- **Fits on 4 GB RAM + 32 GB SD Card:**
  - Trimmed rootfs: **18 GB** (~4.1 GB free on a 32 GB SD card).
  - Desktop RAM usage: **~1.8–2.5 GiB** (with 2 GiB LZ4 zram + 4 GiB swapfile).
  - `WindowServer` composites at **30 FPS (`1280×800`)** on Mesa 26.2.8 `llvmpipe` Vulkan 1.4.
- **Cortex-A76 ISA Compatibility:** Patches `iDroid/kernel/isa_compat.cpp` to emulate `CNTPCTSS_EL0`/`CNTVCTSS_EL0`, `SB`, `MSR/MRS DIT`, and ARMv8.2-SHA3 (`EOR3`, `BCAX`, `RAX1`, `XAR`) alongside `fwprep cache -ldar -nopauth` (all 82 dyld subcaches rewritten for non-PAC/non-RCpc silicon).
- **Direct HDMI + USB Mouse/Keyboard:** Lightweight 71 KB C/SDL2 `kmsdrm` fullscreen viewer ([`idroid-pi5/hdmi-panel.c`](idroid-pi5/hdmi-panel.c)) — plug in HDMI + USB mouse/keyboard and macOS appears fullscreen (`Ctrl+Alt+Q` exits to Linux console).
- **Remote Browser Desktop:** Zero-lag [`idroid-pi5/mac-web-panel.py`](idroid-pi5/mac-web-panel.py) on port `:8081` with Pointer Lock mouse, right-click, scroll wheel, full USB HID keyboard forwarding, and one-click Mac shortcuts (`Spotlight`, `Open Terminal`, `⌘Q`, `⌘W`, `⌘Tab`).
- **Auto-Boot on Power-On:** Ready-to-enable `systemd` services ([`idroid-macos.service`](idroid-pi5/systemd/idroid-macos.service), [`idroid-hdmi.service`](idroid-pi5/systemd/idroid-hdmi.service)).

## Screenshots

| Apple Boot Progress Bar (Live on Pi 5) | Full macOS 27.2.1 Desktop + System Settings |
| :---: | :---: |
| ![Apple Boot](idroid-pi5/screenshots/macos27-apple-boot.png) | ![macOS Desktop](idroid-pi5/screenshots/macos27-dark-desktop.jpg) |

## Repository Structure

```text
.
├── setup/                                        # Installer for iDroid v0.8 (start with install.sh)
├── idroid-pi5/
│   ├── gpu/
│   │   ├── build-reims-and-gpuhost.sh            # Cross-compile reims-vgpu + Linux arm64 gpu-host
│   │   ├── display_out_linux_stub.hpp            # Non-Android DisplayOut stub for gpu-host.cpp
│   │   └── sdl3-headless.cmake                   # Headless SDL3 CMake toolchain (SDL_UNIX_CONSOLE_BUILD=ON)
│   ├── patches/
│   │   └── idroid-pi5-cortex-a76-macos27.patch   # Cortex-A76 ISA compat + MacBookAir10,1 IPSW fetch
│   ├── mac-web-panel.py                          # Browser remote desktop (Pointer Lock + USB HID keyboard)
│   ├── hdmi-panel.c                              # 71 KB native C/SDL2 KMS/DRM fullscreen HDMI viewer
│   ├── start-macos.sh                            # Clean launcher (gpu-host + web panel + ikernel)
│   ├── systemd/
│   │   ├── idroid-macos.service                  # Auto-boot macOS 27.2.1 on power-on
│   │   └── idroid-hdmi.service                   # Auto-attach fullscreen HDMI viewer
│   └── screenshots/                              # Live captures from Raspberry Pi 5
├── dietpi-setup/                                 # Automated headless DietPi 64-bit first-boot bundle
├── scripts/                                      # Earlier UniXNU KVM pre-staging scripts (archived)
├── video/                                        # HyperFrames 1080p showcase video project
└── agent-log.md                                  # Complete engineering log of the port
```

## Hardware Notes (Why `llvmpipe` instead of Pi 5 VideoCore VII `V3DV`?)

We enabled Pi 5's VideoCore VII GPU (`dtoverlay=vc4-kms-v3d-pi5`, `/dev/dri/renderD128`, `V3D 7.1.7.0` Vulkan `1.3.354`) and tested `reims-vgpu` / `metal2vulkan` directly against it. `metal2vulkan-runtime` requires hardware features VideoCore VII does not have:
- `shaderInt64` and `tessellationShader`
- Bindless descriptor indexing (`maxPerStageDescriptorUpdateAfterBindSampledImages`: **16** on V3DV vs **196,608** required)
- `maxComputeWorkGroupInvocations`: **256** on V3DV vs **1,024** required

Mesa 26.2.8 **`llvmpipe` (Vulkan 1.4.354)** satisfies the entire `metal2vulkan` floor on the Pi 5's 4× Cortex-A76 cores. For true hardware GPU acceleration on Pi 5, an external PCIe GPU (e.g. AMD card running Mesa `RADV` Vulkan 1.4) is required.

## Quick Setup Overview

> **Note:** No Apple firmware, IPSWs, or macOS binaries are included in this repository. You must fetch official firmware using `iDroid`'s `fetch-firmware.py` and `fwprep`.

1. **Flash DietPi 64-bit** on Raspberry Pi 5 (16 KB pages) using [`dietpi-setup/`](dietpi-setup/) (enables 2 GiB zram + 4 GiB swapfile).
2. **Build `ikernel` & `fwprep`** from [`tiann/iDroid`](https://github.com/tiann/iDroid) with [`idroid-pi5/patches/idroid-pi5-cortex-a76-macos27.patch`](idroid-pi5/patches/idroid-pi5-cortex-a76-macos27.patch) applied.
3. **Prepare macOS 27.2.1 rootfs** (`fwprep install -device MacBookAir10,1`), enable AutoLogin for `darwin`, and disable leaking background `QuickLook` / `audiomxd` daemons.
4. **Build Linux arm64 `reims-vgpu` + `gpu-host`** using [`idroid-pi5/gpu/build-reims-and-gpuhost.sh`](idroid-pi5/gpu/build-reims-and-gpuhost.sh) (uses [`display_out_linux_stub.hpp`](idroid-pi5/gpu/display_out_linux_stub.hpp) + [`sdl3-headless.cmake`](idroid-pi5/gpu/sdl3-headless.cmake)), deploy `bin/` + `lib/` to `/opt/idroid/gpu/`, and extract macOS `assets/gpu-mac/reims-graphics.bundle` (from `iDroid-v0.6.apk`) to `/opt/idroid/root/System/Library/Extensions/`.
5. **Install HDMI viewer & `systemd` units:**
   ```bash
   sudo apt-get install -y libsdl2-dev python3-pil mesa-vulkan-drivers
   gcc -O2 /opt/idroid/hdmi-panel.c -o /opt/idroid/hdmi-panel $(sdl2-config --cflags --libs) -lpthread
   sudo cp idroid-pi5/systemd/*.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now idroid-macos.service idroid-hdmi.service
   ```

## Credits & License

- Built on **[tiann/iDroid](https://github.com/tiann/iDroid)** (GPL-3.0-or-later), **[steelbrain/reims-vgpu](https://github.com/steelbrain/reims-vgpu)**, and **[steelbrain/metal2vulkan](https://github.com/steelbrain/metal2vulkan)**.
- Licensed under **GPL-3.0-or-later** to match upstream `tiann/iDroid`.
