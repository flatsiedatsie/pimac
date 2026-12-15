#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes a few settings into a stopped macOS root, for its user "darwin":

  - a faster interface: less motion and transparency, no window, Dock or Finder animations
  - a plain gold desktop: pictures take more of iDroid's little graphics memory, and videos fill it
  - Safari opens the Pi's own start page (http://127.0.0.1:8090/)

Other settings in the same files are kept; the desktop picture is replaced. Usage: macos-settings.py /opt/idroid/root
"""
import datetime
import os
import plistlib
import sys

SAFARI = {
    "HomePage": "http://127.0.0.1:8090/",
    "NewWindowBehavior": 0,
    "NewTabBehavior": 0,
    "AlwaysRestoreSessionAtLaunch": False,
    "ApplePersistenceIgnoreState": True,
}
USER = {
    "com.apple.universalaccess": {"reduceMotion": True, "reduceTransparency": True},
    ".GlobalPreferences": {
        "NSAutomaticWindowAnimationsEnabled": False,
        "NSWindowResizeTime": 0.001,
        "NSScrollAnimationEnabled": False,
        "NSUseAnimatedFocusRing": False,
        "QLPanelAnimationDuration": 0.0,
        "NSToolbarFullScreenAnimationDuration": 0.0,
        "NSDocumentRevisionsWindowTransformAnimation": False,
    },
    "com.apple.dock": {
        "launchanim": False,
        "expose-animation-duration": 0.1,
        "autohide-time-modifier": 0.0,
        "autohide-delay": 0.0,
        "mineffect": "scale",
        "springboard-show-duration": 0.0,
        "springboard-hide-duration": 0.0,
    },
    "com.apple.finder": {"DisableAllAnimations": True},
    "com.apple.Safari": SAFARI,
}


def merge(into: dict, values: dict) -> None:
    for key, value in values.items():
        if isinstance(value, dict):
            merge(into.setdefault(key, {}), value)
        else:
            into[key] = value


def edit(path: str, values: dict) -> None:
    mode = 0o600
    fmt, data = plistlib.FMT_BINARY, {}
    if os.path.exists(path):
        mode = os.stat(path).st_mode & 0o7777
        with open(path, "rb") as f:
            raw = f.read()
        if not raw.startswith(b"bplist"):
            fmt = plistlib.FMT_XML
        data = plistlib.loads(raw)
    merge(data, values)
    new = path + ".new"
    with open(new, "wb") as f:
        plistlib.dump(data, f, fmt=fmt)
    os.chmod(new, mode)
    os.replace(new, path)
    print("set", path)


def plain_desktop(home: str) -> None:
    """Chooses macOS's own colour "Gold 2" as the desktop, on every screen and space."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    def packed(value: dict) -> bytes:
        return plistlib.dumps(value, fmt=plistlib.FMT_BINARY)

    choice = {"Type": "linked", "Linked": {"LastSet": now, "LastUse": now, "Content": {
        "Choices": [{
            "Provider": "com.apple.wallpaper.choice.color",
            "Files": [],
            "Configuration": packed({"type": "systemColor", "systemColor": {"gold2": {}}}),
        }],
        "Shuffle": "$null",
        "EncodedOptionValues": packed({"values": {}}),
    }}}
    path = os.path.join(home, "Library/Application Support/com.apple.wallpaper/Store/Index.plist")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    new = path + ".new"
    with open(new, "wb") as f:
        plistlib.dump({"AllSpacesAndDisplays": choice, "SystemDefault": choice, "Spaces": {}, "Displays": {}},
                      f, fmt=plistlib.FMT_BINARY)
    os.chmod(new, 0o600)
    os.replace(new, path)
    print("set", path)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = sys.argv[1]
    home = os.path.join(root, "Users/darwin")
    prefs = os.path.join(home, "Library/Preferences")
    if not os.path.isdir(prefs):
        print(f"no macOS user folder at {home}", file=sys.stderr)
        return 1
    for name, values in USER.items():
        edit(os.path.join(prefs, name + ".plist"), values)
    plain_desktop(home)
    # Safari's own container, where it exists already.
    container = os.path.join(home, "Library/Containers/com.apple.Safari/Data/Library/Preferences")
    if os.path.isdir(container):
        edit(os.path.join(container, "com.apple.Safari.plist"), SAFARI)
    return 0


if __name__ == "__main__":
    sys.exit(main())
