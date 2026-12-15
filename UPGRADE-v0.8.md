# Upgrading the Pi from iDroid v0.6 to v0.8 (direct point-and-tap touch)

Prepared 2026-12-14 against iDroid tag `v0.8` (commit `5513f0f`). Run on an 8 GB Raspberry Pi 5
on 2026-12-15: macOS boots to the desktop and direct touch works. See "Known problems" below.

This is for an existing v0.6 setup. On a new Pi, use the installer in [README.md](README.md).

**What v0.8 brings:** macOS sees a real touchscreen (tap where you point, PR #1668), a real
mouse (no more trackpad emulation), and upstream fixes for the extension sandbox crash
(#1116) and the open-file limit (#1129).

**What stays:** your current v0.6 setup is kept next to it as a fallback (see "Roll back").

Files (in `idroid-pi5/`):
- `idroid-v0.8-pi5-cortex-a76.patch`: the Pi CPU patch, re-ported to v0.8 (SHA3 is upstream
  now) and with FRINT32Z and its relatives, without which Safari loads no page, plus the Mac entry for `fetch-firmware.py` with the new App cryptex.
- `idroid-v0.8-keyboard-permissions.patch`: lets macOS's permission system work for apps, so AllyKeyboard
  can type. Apply it second.
- `hdmi-panel-v08.c`: HDMI viewer that sends direct touches and real mouse events. Taps on the
  menu bar go out as mouse clicks, because macOS ignores touches there.
- `web-panel-v08.py`: the browser viewer, and `pi-start.py`: the start page with Wi-Fi settings.

All commands run as root on the Pi.

## 0. Get this repository on the Pi

```bash
git clone https://github.com/flatsiedatsie/pimac.git /root/pimac
```

## 1. Stop and back up v0.6

```bash
systemctl stop idroid-hdmi idroid-macos
cp -a /usr/local/bin/ikernel /usr/local/bin/ikernel-v06
cp -a /usr/local/bin/fwprep  /usr/local/bin/fwprep-v06
cp -a /opt/idroid/gpu /opt/idroid/gpu-v06
cp -a /opt/idroid/mac-web-panel.py /opt/idroid/mac-web-panel-v06.py
cp -a /opt/idroid/hdmi-panel /opt/idroid/hdmi-panel-v06
df -h /opt/idroid     # need ~35 GB free for the second macOS root
```

## 2. Get iDroid v0.8 and apply the Pi patch

```bash
cd /root
git clone --branch v0.8 https://github.com/tiann/iDroid.git iDroid-v08
cd iDroid-v08
git apply /root/pimac/idroid-pi5/idroid-v0.8-pi5-cortex-a76.patch && echo PATCH-OK
git apply /root/pimac/idroid-pi5/idroid-v0.8-keyboard-permissions.patch && echo PATCH-2-OK
```

## 3. Build ikernel and fwprep

```bash
export PATH=/usr/local/go/bin:$PATH
cmake -S . -B build/pi -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo && cmake --build build/pi
install -m 755 build/pi/ikernel /usr/local/bin/ikernel
scripts/build-fwprep.sh host && install -m 755 build/host/fwprep /usr/local/bin/fwprep
```

If `go` complains about its version, v0.8 may need a newer Go: check `tools/fwprep/go.mod`.

## 4. Download the one new firmware file (~52 MB)

v0.8 also installs macOS's App cryptex (`141-12233-179.dmg`). The files you already have are
skipped ("already present").

```bash
python3 docker/fetch-firmware.py --device MacBookAir10,1 --out /opt/idroid/firmware
ls -la /opt/idroid/firmware
```

## 5. Build the v0.8 macOS files (~40 min), next to the old ones

```bash
pgrep -a fwprep    # must print nothing
nohup fwprep install -firmware /opt/idroid/firmware -root /opt/idroid/root-v08 \
  -ikernel /usr/local/bin/ikernel -device MacBookAir10,1 -keep > /opt/idroid/fwprep-v08.log 2>&1 &
tail -f /opt/idroid/fwprep-v08.log | grep --line-buffered -v '^progress'
```

Wait for `step done`, then check: `ikernel --root /opt/idroid/root-v08 /usr/bin/sw_vers`.

## 6. Rebuild the GPU bridge for v0.8 (30-90 min)

```bash
. "$HOME/.cargo/env"
IDROID_REPO=/root/iDroid-v08 OUT_DIR=/root/gpu-out-v08 PROJ=/root/pimac \
  nohup bash /root/pimac/idroid-pi5/gpu/build-gpu-native-pi.sh > /opt/idroid/gpu-build-v08.log 2>&1 &
tail -f /opt/idroid/gpu-build-v08.log
```

It ends with `DONE` and installs into `/opt/idroid/gpu` (the v0.6 copy is in `gpu-v06`).

## 7. Metal driver bundle from the v0.8 app

```bash
cd /root
URL=$(curl -s https://api.github.com/repos/tiann/iDroid/releases/tags/v0.8 | grep -o 'https://[^"]*\.apk' | head -1); echo "$URL"
curl -L -o idroid-v0.8.apk "$URL"
rm -rf apk8 && unzip -o idroid-v0.8.apk 'assets/gpu-mac/*' -d apk8
cp -R apk8/assets/gpu-mac/reims-graphics.bundle /opt/idroid/root-v08/System/Library/Extensions/
```

## 8. Viewers

```bash
# Browser viewer: v0.8's own, with typing, real mouse clicks and a size button added
cp /root/pimac/idroid-pi5/web-panel-v08.py /opt/idroid/mac-web-panel.py
# HDMI viewer: direct touch + real mouse
cp /root/pimac/idroid-pi5/hdmi-panel-v08.c /opt/idroid/
gcc -O2 /opt/idroid/hdmi-panel-v08.c -o /opt/idroid/hdmi-panel $(sdl2-config --cflags --libs) -lpthread
```

## 9. Switch over and boot

```bash
mv /opt/idroid/root /opt/idroid/root-v06
mv /opt/idroid/root-v08 /opt/idroid/root
systemctl start idroid-macos idroid-hdmi
tail -f /opt/idroid/ikernel.log
```

Log in as `darwin` / `darwin`. Taps on the touchscreen should now click where you touch.

This is a fresh macOS install: files and settings from the v0.6 root are not carried over.

## 10. DNS helper (if macOS says Ethernet is "Not connected")

macOS uses the Pi's own network connection, but name lookups need iDroid's `idroid-dns` helper.
The v0.8 APK from step 7 contains a ready-built one:

```bash
systemctl stop idroid-hdmi idroid-macos
cd /root
unzip -o idroid-v0.8.apk 'assets/daemons-mac/*' -d apk8
install -m 755 apk8/assets/daemons-mac/idroid-dns /opt/idroid/root/usr/libexec/idroid-dns
fwprep job -root /opt/idroid/root
systemctl start idroid-macos idroid-hdmi
```

## 11. Start page, settings and keyboard (optional)

With macOS stopped (`systemctl stop idroid-hdmi idroid-macos`):

```bash
cd /root/pimac
python3 -I setup/macos-settings.py /opt/idroid/root   # faster interface, plain desktop colour, Safari start page
bash setup/4-services.sh                              # viewers, start page and services
ln -sfn "/var/db/timezone/zoneinfo/$(timedatectl show -p Timezone --value)" /opt/idroid/root/private/etc/localtime   # the Pi's time zone
systemctl start idroid-start idroid-macos idroid-hdmi
```

## Known problems

- **Flickering windows, beachball, high CPU:** the default moving wallpaper (`Golden Gate.mov`)
  fills iDroid's 1 GB of graphics memory (`no room` errors in the logs). Choose a still wallpaper
  in System Settings. If that isn't enough, stop macOS and move `Golden Gate.mov` out of
  `/opt/idroid/root` (keep a backup).
- **Finder's Recents view stays on "Loading...".** Ordinary folders work.
- **Slow disk:** check that the SSD runs at USB 3 speed with `lsusb -t` (`5000M`, not `480M`).
  A USB 2 cable limits it to about 25 MB/s.

## Roll back to v0.6

```bash
systemctl stop idroid-hdmi idroid-macos
mv /opt/idroid/root /opt/idroid/root-v08 && mv /opt/idroid/root-v06 /opt/idroid/root
cp -a /usr/local/bin/ikernel-v06 /usr/local/bin/ikernel
rm -rf /opt/idroid/gpu && cp -a /opt/idroid/gpu-v06 /opt/idroid/gpu
cp -a /opt/idroid/mac-web-panel-v06.py /opt/idroid/mac-web-panel.py
cp -a /opt/idroid/hdmi-panel-v06 /opt/idroid/hdmi-panel
systemctl start idroid-macos idroid-hdmi
```
