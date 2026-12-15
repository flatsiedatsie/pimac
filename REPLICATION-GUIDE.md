# Replicating "macOS on a Raspberry Pi 5": what it really is, and how to do it

Written 2026-12-14 after reading every file in this folder (especially `agent-log.md`) and
checking it against the upstream projects it is built on.

For a scripted install of iDroid v0.8, see [README.md](README.md).
This guide explains the project and installs iDroid v0.6 by hand. To move on to v0.8 (tap where you point, real mouse), follow
[UPGRADE-v0.8.md](UPGRADE-v0.8.md) afterwards. Replace `PI-IP` / `<pi-address>` with your Pi's address.

## 1. What this project actually is

**It is not a port of macOS to the Pi, and it is not emulation either.** It is a thin layer of
Pi-specific glue on top of an existing open-source project, **[tiann/iDroid](https://github.com/tiann/iDroid)**.

- iDroid's `ikernel` is a program that *pretends to be Apple's XNU kernel*. Apple's real
  arm64 userspace programs (`launchd`, `WindowServer`, `Finder`, ...) run directly on the
  Pi's CPU as ordinary Linux processes; every system call they make is caught (via
  `seccomp`) and answered by `ikernel`. So "no CPU emulation" is true, but no Apple kernel
  runs: Linux stays the real OS underneath.
- Upstream iDroid **already supports macOS 27.2.1 for `MacBookAir10,1`** (added 2026-12-12,
  upstream PR #431, marked "experiment"). Its `fwprep` tool already knows the Mac firmware.
- Graphics: macOS's `WindowServer` refuses to start without a Metal GPU. Metal is translated
  to Vulkan by **reims-vgpu + metal2vulkan**. The Pi's own GPU (VideoCore VII) is too weak for
  that, so it runs on **Mesa `llvmpipe`**, i.e. Vulkan drawn on the CPU. Expect it to be slow.

What this repo adds on top of iDroid:

| File | What it does | Needed? |
| --- | --- | --- |
| `idroid-pi5/patches/idroid-pi5-cortex-a76-macos27.patch` | Teaches `ikernel` 4 more CPU instructions the Pi's Cortex-A76 lacks, and adds the Mac IPSW to `docker/fetch-firmware.py` | Yes |
| `idroid-pi5/gpu/*` | Builds reims-vgpu + iDroid's `gpu-host` for plain Linux instead of Android | Yes, for a desktop |
| `idroid-pi5/start-macos.sh` | Starts gpu-host, the web viewer and `ikernel` | Yes |
| `idroid-pi5/mac-web-panel.py` | Browser viewer on port 8081 | One viewer needed |
| `idroid-pi5/hdmi-panel.c` | Full-screen HDMI viewer | Optional |
| `idroid-pi5/systemd/*.service` | Auto-start on boot | Optional |
| `dietpi-setup/`, `scripts/`, `AGENTS.md` | An **abandoned earlier attempt** (QEMU/KVM + UniXNU + a Hailo AI HAT). Not used by the working result | No |
| `video/` | A promo video project | No |

## 2. Claims that don't hold up, or that you should know before starting

1. **The patch only applies to iDroid `v0.6`** (tag of 2026-12-12, commit `bb5e85d`). I
   tested it: it applies cleanly to `v0.6` and **fails on today's `main`/`v0.8`**, because
   upstream has since rewritten `kernel/isa_compat.cpp` (and added its own SHA3 emulation).
   Use `v0.6`. That is also the version whose APK supplies the Mac Metal bundle (step 6).
2. **4 GB RAM is below upstream's requirement.** iDroid asks for 6 GB, recommends 8 GB, and
   calls 4 GB "experimental". The log shows it working on 4 GB with 2 GB zram + 4 GB swap.
   An 8 GB Pi 5 will be much less painful.
3. **A 32 GB SD card is not realistic.** The prepared macOS root is ~28-30 GB, and the
   download is ~13.7 GB on top. The agent prepared it on a PC and then *hand-trimmed* it to
   18 GB, and **never recorded what it deleted**. Use a 128 GB+ USB SSD or NVMe on the Pi.
4. **Several fixes were done by hand and are not in any script** (from `agent-log.md`):
   - Rewriting 26,774 "double-rebased" pointers in the dyld shared cache. This damage was
     **self-inflicted** by running `fwprep cache` a second time after `fwprep install`.
     Don't do that and you shouldn't need the fix.
   - Fixing 143 Swift string pointers in the same cache (needed for Control Center,
     System Settings, Terminal). No script, no details. This may also be a side effect of
     the above; unknown.
   - Turning on AutoLogin for user `darwin` (writing `kcpassword` and a loginwindow plist)
     to get past a crashing login screen.
   - Disabling `QuickLook` daemons and `audiomxd`, and editing the wallpaper plist.
   You may or may not hit these on a clean install; see "Troubleshooting".
5. **The original GPU build script needs a separate x86-64 PC.** Update 2026-12-14: building natively on an 8 GB Pi 5 with `build-gpu-native-pi.sh` worked and reached the macOS login screen, so prefer that. Original note: iDroid's patched
   reims-vgpu is an *Android* port, and `gpu-host.cpp` calls Android-only functions
   (`rvg_android_set_native_window`). The script cross-compiles it for plain Linux. The log
   says it worked, but nothing in the repo proves it, and it needs an x86-64 Linux/WSL2 machine.
6. **Small inconsistencies:** `start-macos.sh` runs at `1024x640` but the README says `1280x800`. "macOS 27 Tahoe" is a misnomer (Tahoe was macOS 26). The README's
   apt command compiles `/opt/idroid/hdmi-panel.c`, which you have to copy there first.
7. **Security:** the web viewer listens on `0.0.0.0:8081` with **no password**: anyone on
   your network can drive the Mac. The DietPi bundle sets the root password to the
   placeholder `CHANGE-ME`: put your own in `dietpi-setup/dietpi-overrides.txt` before using it.
8. **Licensing:** Apple's macOS licence only allows it on Apple hardware. Running it on a Pi
   is a licence violation even though no Apple files are in the repo.

The screenshots look genuine for this kind of setup (they show iDroid-style
`(ipc/mig) bad request message` errors in Terminal), but I could not verify them.

## 3. What you need

- Raspberry Pi 5 (8 GB strongly preferred; 4 GB works only with lots of swap)
- DietPi 64-bit (Debian Trixie) with the Pi 5 kernel `6.x ...-rpi-2712` (16 KB pages).
- 128 GB+ USB 3 SSD or NVMe for the macOS root (`/opt/idroid`)
- Internet on the Pi (downloads ~14 GB from Apple's CDN)
- For the GPU part: an x86-64 Linux or WSL2 machine (Ubuntu) with ~20 GB free
- HDMI display + USB keyboard/mouse, or just another computer's browser

## 4. Step by step

### Step 0. Check the Pi (with DietPi already installed)

```bash
uname -r              # should end in -rpi-2712
getconf PAGESIZE      # must print 16384
free -h; swapon --show
```

You don't need the QEMU/KVM/Hailo packages from `dietpi-setup/`. You **do** need swap on 4 GB:

```bash
sudo apt-get update
sudo apt-get install -y zram-tools
echo -e "ALGO=lz4\nPERCENT=50" | sudo tee /etc/default/zramswap
sudo systemctl restart zramswap
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Mount your SSD at `/opt/idroid` (adjust `/dev/sda1`):

```bash
sudo mkfs.ext4 /dev/sda1          # erases the SSD
sudo mkdir -p /opt/idroid
echo '/dev/sda1 /opt/idroid ext4 defaults,noatime 0 2' | sudo tee -a /etc/fstab
sudo mount -a
```

### Step 1. Install build tools on the Pi

```bash
sudo apt-get install -y git build-essential cmake ninja-build python3 python3-pil \
  zlib1g-dev patch mesa-vulkan-drivers vulkan-tools libsdl2-dev
# fwprep needs Go 1.26 (Debian's is older):
curl -LO https://go.dev/dl/go1.26.0.linux-arm64.tar.gz   # or the newest 1.26.x
sudo rm -rf /usr/local/go && sudo tar -C /usr/local -xzf go1.26.0.linux-arm64.tar.gz
export PATH=/usr/local/go/bin:$PATH
```

### Step 2. Get iDroid v0.6 and apply the patch

```bash
cd ~
git clone https://github.com/tiann/iDroid.git
cd iDroid
git checkout v0.6
git apply /path/to/pimac/idroid-pi5/patches/idroid-pi5-cortex-a76-macos27.patch
git status   # should show kernel/isa_compat.cpp and docker/fetch-firmware.py modified
```

If `git apply` fails, you are not on `v0.6`.

### Step 3. Build `ikernel` and `fwprep` natively on the Pi

```bash
cmake -S . -B build/pi -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build/pi
sudo install -m 755 build/pi/ikernel /usr/local/bin/ikernel

scripts/build-fwprep.sh host
sudo install -m 755 build/host/fwprep /usr/local/bin/fwprep
```

### Step 4. Download the macOS firmware and build the root (on the Pi)

Doing this **on the Pi itself** matters: `fwprep` detects that the Cortex-A76 has no PAuth/RCpc
and automatically applies the `-ldar -nopauth` rewrites. (If you prepare the root on an
Apple Silicon Mac or in Docker Desktop, it won't, see section 5.)

```bash
sudo mkdir -p /opt/idroid/firmware
sudo python3 docker/fetch-firmware.py --device MacBookAir10,1 --out /opt/idroid/firmware
sudo fwprep install -firmware /opt/idroid/firmware -root /opt/idroid/root \
     -ikernel /usr/local/bin/ikernel -device MacBookAir10,1
```

Run `fwprep install` **once**, and make sure only one copy is running (`pgrep -a fwprep`): two at once write over each other and you have to start over. Run it with `nohup ... > /opt/idroid/fwprep.log 2>&1 &` so a dropped SSH session doesn't kill it.

If you already downloaded the firmware with Docker on a Mac (`IDROID_KEEP_FIRMWARE=1`), copy its `/data/firmware` folder to `/opt/idroid/firmware` on the Pi and skip the `fetch-firmware.py` line.

Run `fwprep install` **once**. Do not run `fwprep cache` on the result afterwards (that is what
corrupted the agent's cache). If it fails halfway, delete `/opt/idroid/root` and start over.

Quick sanity check (no GUI yet):

```bash
sudo ikernel --root /opt/idroid/root /usr/bin/sw_vers
# expect ProductName: macOS / ProductVersion: 27.2.1 / BuildVersion: 26B131
```

### Step 5. Build the GPU pieces

**Easiest on an 8 GB Pi: build on the Pi itself** with `idroid-pi5/gpu/build-gpu-native-pi.sh` (added 2026-12-14; tested working on an 8 GB Pi 5, 30-90 min):

```bash
curl https://sh.rustup.rs -sSf | sh -s -- -y && . "$HOME/.cargo/env"
IDROID_REPO=/root/iDroid PROJ=/root/pimac \
  nohup bash /root/pimac/idroid-pi5/gpu/build-gpu-native-pi.sh > /opt/idroid/gpu-build.log 2>&1 &
```

It installs straight into `/opt/idroid/gpu/`. Alternatively, cross-compile on an x86-64 Ubuntu/WSL2 machine:

```bash
sudo apt-get install -y git curl cmake gcc-aarch64-linux-gnu g++-aarch64-linux-gnu
curl https://sh.rustup.rs -sSf | sh       # then restart the shell
git clone https://github.com/tiann/iDroid.git ~/iDroid && cd ~/iDroid && git checkout v0.6
git apply /path/to/idroid-pi5-cortex-a76-macos27.patch
cd /path/to/pimac/idroid-pi5/gpu
IDROID_REPO=~/iDroid ./build-reims-and-gpuhost.sh
```

This produces `out/bin/gpu-host`, `out/bin/reims-vgpu-compile`, `out/lib/libreims_vgpu.so`.
Copy them to the Pi:

```bash
tar -C out -cf - bin lib | ssh root@<pi-address> 'mkdir -p /opt/idroid/gpu && tar -C /opt/idroid/gpu -xf -'
```

This is the step most likely to fail (see claim 5). If it does, open an issue with the error.

### Step 6. Install the Mac Metal driver bundle

Download `iDroid-v0.6.apk` from <https://github.com/tiann/iDroid/releases/tag/v0.6>.
An APK is a zip file:

```bash
unzip iDroid-v0.6.apk 'assets/gpu-mac/*' -d apk
sudo cp -R apk/assets/gpu-mac/reims-graphics.bundle /opt/idroid/root/System/Library/Extensions/
```

### Step 7. Install the launcher and viewers

```bash
cd /path/to/pimac
sudo cp idroid-pi5/start-macos.sh idroid-pi5/mac-web-panel.py idroid-pi5/hdmi-panel.c /opt/idroid/
sudo chmod +x /opt/idroid/start-macos.sh
sudo gcc -O2 /opt/idroid/hdmi-panel.c -o /opt/idroid/hdmi-panel $(sdl2-config --cflags --libs) -lpthread
ls /usr/share/vulkan/icd.d/lvp_icd.json   # llvmpipe must exist; start-macos.sh uses it
```

Optionally change `--panel 1024x640` in `start-macos.sh` to `1280x800` (slower).

### Step 8. Boot it

`start-macos.sh` raises the open-file limit. Without that, apps crash with `xpc_fd_create failed: Invalid argument` (v0.6's `ikernel` needs file numbers above 2000; Debian's default limit is 1024):

```bash
sudo /opt/idroid/start-macos.sh
tail -f /opt/idroid/ikernel.log /opt/idroid/gpu-host.log
```

Open `http://<pi-address>:8081` in a browser. First boot sits at the Apple logo for a few minutes, then shows the login screen. **Log in as `darwin`, password `darwin`** (the account iDroid's `fwprep` creates).
**HDMI screen (optional).** Turn on the Pi's display driver once, then reboot:

```bash
grep -q '^dtoverlay=vc4-kms-v3d' /boot/firmware/config.txt || echo 'dtoverlay=vc4-kms-v3d' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

Plug the screen into HDMI0 (next to the USB-C power port). Build the viewer, using the **touch version** `idroid-pi5/hdmi-panel-touch.c` (added 2026-12-14). It also fixes a scroll-wheel bug in the original `hdmi-panel.c` that could break input. On a touchscreen it acts as a big trackpad: drag to move the pointer, tap to click, two fingers to scroll. iDroid v0.6 has no tap-where-you-point touch for macOS; that arrived upstream in PR #1668.

```bash
sudo cp idroid-pi5/hdmi-panel-touch.c /opt/idroid/
sudo gcc -O2 /opt/idroid/hdmi-panel-touch.c -o /opt/idroid/hdmi-panel $(sdl2-config --cflags --libs) -lpthread
sudo SDL_VIDEODRIVER=kmsdrm /opt/idroid/hdmi-panel 27042    # Ctrl+Alt+Q to quit
```

Run only one viewer at a time (`pgrep -a hdmi-panel`).

### Step 9 (optional). Start on power-on

These are the units in `idroid-pi5/systemd/` (tested 2026-12-14):

```bash
sudo tee /etc/systemd/system/idroid-macos.service >/dev/null <<'EOF2'
[Unit]
Description=macOS 27.2.1 (iDroid ikernel + GPU bridge + web viewer)
After=network-online.target local-fs.target
Wants=network-online.target
RequiresMountsFor=/opt/idroid

[Service]
Type=forking
ExecStart=/opt/idroid/start-macos.sh
RemainAfterExit=yes
LimitNOFILE=65536
TimeoutStartSec=120

[Install]
WantedBy=multi-user.target
EOF2

sudo tee /etc/systemd/system/idroid-hdmi.service >/dev/null <<'EOF2'
[Unit]
Description=macOS full-screen HDMI viewer
After=idroid-macos.service
Wants=idroid-macos.service

[Service]
Type=simple
Environment=SDL_VIDEODRIVER=kmsdrm
ExecStart=/opt/idroid/hdmi-panel 27042
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF2

sudo systemctl daemon-reload
sudo systemctl enable idroid-macos.service idroid-hdmi.service
```

Check after a reboot with `systemctl status idroid-macos idroid-hdmi`. Restart everything with `systemctl restart idroid-macos idroid-hdmi`. Note that `start-macos.sh` empties `ikernel.log` on every start.

## 5. If you prepared the root in Docker Desktop instead

iDroid's Docker image can download and prepare the firmware on a Mac:

```bash
docker build -t idroid-v06 .            # from the patched v0.6 checkout
docker run --rm -it --platform linux/arm64 --security-opt seccomp=unconfined \
  -e IDROID_DEVICE=MacBookAir10,1 -e IDROID_KEEP_FIRMWARE=1 \
  -p 127.0.0.1:8080:8080 -v idroid-data:/data idroid-v06
```

Things to know:
- You must build the image from **your patched v0.6 checkout**; the public
  `ghcr.io/tiann/idroid:latest` image is v0.8 and does not have the patch.
- `IDROID_DEVICE=MacBookAir10,1` is required, otherwise it downloads iOS for an iPhone.
- Docker Desktop's VM must get 8 GB RAM and ~60 GB disk.
- Without the GPU pieces, macOS will boot but `WindowServer` gives up after 30 s
  ("No suitable Metal devices"), so you won't see a desktop in Docker. That's expected.
- **The cache will be prepared for the Mac's CPU, not the Pi's.** On Apple Silicon the
  `-ldar -nopauth` rewrites are not applied, so the root will likely crash on the Pi. Either
  redo step 4 on the Pi (simplest), or re-prepare the cache from the *original* firmware copy
  with `fwprep cache -from <original cache dir> -ldar -nopauth <cache dir>`. Never run
  `fwprep cache` in place on an already-prepared cache (that's the agent's corruption bug).
- To move the root to the Pi, copy the volume's `root/` folder (~30 GB) to `/opt/idroid/root`
  with `tar` over `ssh`, preserving permissions and symlinks.

### Is the Docker step working? What you should see, in order

Check it with `docker ps` (note the container name) and `docker logs -f <name>`, or the
container's Logs tab in Docker Desktop.

1. `[idroid] rootfs not initialized in /data/root (device=MacBookAir10,1)`.
   **If it says `device=iPhone14,7`, you are downloading iOS, not macOS.** Stop it and add
   `-e IDROID_DEVICE=MacBookAir10,1`.
2. `[fetch] planning firmware download for MacBook Air M1 (macOS 27.2.1 / 26B131)...`.
   If you see "MacBook Air M1", your patch is in the image. If the script complains that
   `MacBookAir10,1` is not a valid choice, the image was not built from your patched checkout.
3. Download progress every 5 seconds, for three files (smallest first):
   `[fetch] 141-12293-176.dmg.aea:  42.0% (... MiB, 12.3 MiB/s)`, then the
   11 GB `141-12228-174.dmg.aea`. About 13.7 GB in total: roughly 30 min at 100 Mbit/s,
   3+ hours at 10 Mbit/s. As long as the percentage keeps going up, it is working.
   Each file ends with `verifying CRC32` and `ready`, then `[fetch] all firmware members ready.`
4. `[idroid] preparing iOS rootfs with fwprep install...` (the text says iOS; that's just
   the script's wording) followed by `step system`, `step cryptex`, `step cache`,
   `step registry`, `step data`, `step done`, with `progress N M` lines between them. This
   takes 10-40 minutes and is very disk-heavy. `step cache` is the longest, quiet stretch.
5. Then `ikernel` starts macOS. You'll see lots of log lines, and after ~30 s most likely
   `No suitable Metal devices present after 30 seconds` from WindowServer. **That is
   expected in Docker** (there's no GPU host), and means the root was built and macOS
   userspace actually ran. At that point the useful part of this step is done; stop the
   container with Ctrl+C.

Signs that it has failed:
- `unexpected member metadata` or `archive missing expected members`: the patch's IPSW
  URL or file sizes don't match what Apple serves.
- `failed downloading ...` after 10 retries, or HTTP 403/404: network/URL problem.
- `no space left on device`: give Docker Desktop's disk more space (Settings → Resources).
- `fwprep: ...` followed by the container exiting: open an issue with the last 50 lines.
- Container exits immediately with a `seccomp` or `operation not permitted` error: you left
  out `--security-opt seccomp=unconfined`.
- Nothing new in the log for more than ~20 minutes *outside* `step cache`.

If it is interrupted, re-running with the same `-v idroid-data:/data` volume resumes the
download where it left off.

## 6. Troubleshooting (from agent-log.md)

| Symptom | Cause found by the agent | Fix it used |
| --- | --- | --- |
| `SIGILL` in many processes | Cortex-A76 missing instructions | The patch (step 2) and `-ldar -nopauth` (step 4) |
| `No suitable Metal devices present after 30 seconds` | No GPU host | Steps 5-6, and `--gpu` in `start-macos.sh` |
| gpu-host rejects VideoCore (`/dev/dri/renderD128`) | V3D lacks `shaderInt64`, bindless descriptors etc. | Force llvmpipe: `VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json` (already in the script) |
| Login screen loops (`SecurityAgent` crash in `LoginUIKit`) | | Enable AutoLogin for `darwin`: `autoLoginUser=darwin` in `/opt/idroid/root/Library/Preferences/com.apple.loginwindow.plist` plus an XOR-encoded `/opt/idroid/root/private/etc/kcpassword` |
| `NSInvalidUnarchiveOperationException ... xpc_fd_create failed: Invalid argument` | Linux open-file limit (1024) below the fd number 2000 ikernel v0.6 parks fileports at (fixed upstream in PR #1129) | `ulimit -n 65536` (now in `start-macos.sh`) and `LimitNOFILE=65536` in the systemd unit |
| Beachball that doesn't spin, CPU idle; log shows `WardaSynthesizer`, `MacinTalkAUSP`, `SiriAUSP`, `KonaSynthesizer`, `MauiAUSP` ending on signal 5 | Speech-voice app extensions crash-loop with `plugin has invalid sandbox or container: error 45` (v0.6 lacks sandbox containers for extensions); whatever wants a voice hangs | Try upstream fix a2b78c4 (PR #1116): `git fetch --depth 2 origin a2b78c4867657c9a3dc36226c531fb831171c441 && git diff a2b78c4867657c9a3dc36226c531fb831171c441^ a2b78c4867657c9a3dc36226c531fb831171c441 \| git apply`, rebuild `ikernel`. Fallback: move those `.appex` bundles out of `/opt/idroid/root` (e.g. to `/opt/idroid/disabled-appex/`) |
| HDMI viewer logs `kmsdrm not available` | Display driver off, or screen not detected | `dtoverlay=vc4-kms-v3d` in `/boot/firmware/config.txt`, reboot, screen on HDMI0 |
| Input stops working after using the scroll wheel | Original viewers send 8-byte wheel packets; ikernel expects 20 | Use `hdmi-panel-touch.c`; `mac-web-panel.py` still has this bug |
| Memory leak / crash loop | `QuickLook` agents and `audiomxd` | Disable `ThumbnailsAgent`, `QuickLookUIService`, `quicklookd`, `audiomxd` |
| Control Center, System Settings, Terminal crash on launch | Corrupted pointers in the dyld cache | Not scripted. Start over with a single clean `fwprep install` first |
| Yellow wallpaper | Missing wallpaper | Cosmetic; `start-macos.sh` writes a grey fallback image |
