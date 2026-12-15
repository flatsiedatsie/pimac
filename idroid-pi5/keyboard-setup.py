#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lets AllyKeyboard type in a stopped macOS root, and starts it, as an icon, at login.

Only for people who said yes to it in the installer: macOS's "Accessibility" permission lets the
app control everything in that macOS. start-macos.sh runs this at the first start where macOS's
own list of permissions exists, which macOS makes the first time it runs.
Exit status 3: that list isn't there yet. Usage: keyboard-setup.py /opt/idroid/root
"""
import json
import os
import plistlib
import sqlite3
import sys

APP_ID = "com.umkasanki.AllyKeyboard"
APP = "Applications/AllyKeyboard.app"
# The app's signing rule, as `codesign -d -r-` and `csreq -b` give it for release 1.10.5:
# identifier "com.umkasanki.AllyKeyboard" and the developer's own certificate.
REQUIREMENT = bytes.fromhex(
    "fade0c00000000540000000100000006000000020000001a636f6d2e756d6b6173616e6b692e416c6c79"
    "4b6579626f61726400000000000400000000000000144fcc74bb53b31b0c0c4a0ed1e0008e589f560d27")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = sys.argv[1]
    if not os.path.isdir(os.path.join(root, APP)):
        print("AllyKeyboard is not installed", file=sys.stderr)
        return 1
    permissions = os.path.join(root, "Library/Application Support/com.apple.TCC/TCC.db")
    if not os.path.exists(permissions):
        return 3

    home = os.path.join(root, "Users/darwin/Library")
    prefs = os.path.join(home, f"Preferences/{APP_ID}.plist")
    data = {}
    if os.path.exists(prefs):
        with open(prefs, "rb") as f:
            data = plistlib.load(f)
    # The layout's id keeps it from switching to the wider "Extended" one.
    data.setdefault("AllyKeyboard.settings", json.dumps(
        {"startCollapsed": True, "activeLayoutID": "00000000-0000-0000-0000-00000000A11E"}).encode())
    with open(prefs, "wb") as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
    os.chmod(prefs, 0o600)

    agents = os.path.join(home, "LaunchAgents")
    os.makedirs(agents, exist_ok=True)
    with open(os.path.join(agents, "local.allykeyboard.plist"), "wb") as f:
        plistlib.dump({
            "Label": "local.allykeyboard",
            "ProgramArguments": [f"/{APP}/Contents/MacOS/AllyKeyboard"],
            "RunAtLoad": True,
            "LimitLoadToSessionType": "Aqua",
            "ProcessType": "Interactive",
        }, f)

    db = sqlite3.connect(permissions)
    with db:
        db.execute(
            "INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason,"
            " auth_version, csreq, flags) VALUES ('kTCCServiceAccessibility', ?, 0, 2, 3, 1, ?, 0)",
            (APP_ID, REQUIREMENT))
    db.close()
    print("AllyKeyboard may now type, and starts at login")
    return 0


if __name__ == "__main__":
    sys.exit(main())
