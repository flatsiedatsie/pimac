#!/usr/bin/env python3
"""
Safely apply dietpi-overrides.txt to a flashed DietPi FAT32 boot partition
and copy Automation_Custom_Script.sh onto the boot partition root.

Preserves all other DietPi default options in dietpi.txt and enforces LF
line endings on both dietpi.txt and Automation_Custom_Script.sh.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path


def parse_overrides(path: Path) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid override line (missing '='): {raw_line}")
        key, val = line.split("=", 1)
        overrides[key.strip()] = val.strip()
    return overrides


def apply_overrides(dietpi_txt: Path, overrides: dict[str, str]) -> tuple[list[str], list[str]]:
    original = dietpi_txt.read_text(encoding="utf-8", errors="replace")
    lines = original.splitlines()

    remaining = dict(overrides)
    updated_keys: list[str] = []
    new_lines: list[str] = []

    key_pattern = re.compile(r"^\s*#?\s*([A-Za-z0-9_\[\]]+)\s*=")
    for line in lines:
        m = key_pattern.match(line)
        if m and m.group(1) in remaining:
            key = m.group(1)
            new_lines.append(f"{key}={remaining.pop(key)}")
            updated_keys.append(key)
        else:
            new_lines.append(line)

    appended_keys: list[str] = []
    if remaining:
        new_lines.append("")
        new_lines.append("# Added by apply-dietpi-config.py")
        for key, val in remaining.items():
            new_lines.append(f"{key}={val}")
            appended_keys.append(key)

    # Write with LF line endings for DietPi compatibility
    dietpi_txt.write_bytes(("\n".join(new_lines) + "\n").encode("utf-8"))
    return updated_keys, appended_keys


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch dietpi.txt and install Automation_Custom_Script.sh on a DietPi boot drive."
    )
    parser.add_argument(
        "boot_path",
        type=Path,
        help="Path to the flashed DietPi FAT32 boot partition (e.g. D:\\ or /mnt/d)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be updated without modifying files.",
    )
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    overrides_path = script_dir / "dietpi-overrides.txt"
    wifi_overrides_path = script_dir / "dietpi-wifi-overrides.txt"
    custom_script_src = script_dir / "Automation_Custom_Script.sh"

    if not overrides_path.is_file():
        print(f"ERROR: Missing {overrides_path}", file=sys.stderr)
        return 1
    if not custom_script_src.is_file():
        print(f"ERROR: Missing {custom_script_src}", file=sys.stderr)
        return 1

    boot_path = args.boot_path
    dietpi_txt = boot_path / "dietpi.txt"
    dietpi_wifi_txt = boot_path / "dietpi-wifi.txt"
    if not dietpi_txt.is_file():
        print(
            f"ERROR: Could not find dietpi.txt at {dietpi_txt}.\n"
            "Make sure you pointed to the flashed DietPi FAT32 boot partition.",
            file=sys.stderr,
        )
        return 1

    overrides = parse_overrides(overrides_path)
    wifi_overrides = parse_overrides(wifi_overrides_path) if wifi_overrides_path.is_file() else {}
    print(f"Loaded {len(overrides)} overrides from {overrides_path.name}")
    if wifi_overrides:
        print(f"Loaded {len(wifi_overrides)} Wi-Fi overrides from {wifi_overrides_path.name}")

    if args.dry_run:
        print(f"[DRY RUN] Would backup {dietpi_txt} -> {dietpi_txt.with_suffix('.txt.bak')}")
        print(f"[DRY RUN] Would update keys: {', '.join(overrides.keys())}")
        if wifi_overrides and dietpi_wifi_txt.is_file():
            print(f"[DRY RUN] Would backup {dietpi_wifi_txt} -> {dietpi_wifi_txt.with_suffix('.txt.bak')}")
            print(f"[DRY RUN] Would update Wi-Fi keys: {', '.join(wifi_overrides.keys())}")
        print(f"[DRY RUN] Would copy {custom_script_src.name} -> {boot_path / custom_script_src.name}")
        return 0

    backup_path = dietpi_txt.with_suffix(".txt.bak")
    if not backup_path.exists():
        shutil.copy2(dietpi_txt, backup_path)
        print(f"Backed up original dietpi.txt -> {backup_path}")

    updated, appended = apply_overrides(dietpi_txt, overrides)
    print(f"Updated in-place ({len(updated)}): {', '.join(updated) if updated else 'none'}")
    if appended:
        print(f"Appended ({len(appended)}): {', '.join(appended)}")

    if wifi_overrides:
        if dietpi_wifi_txt.is_file():
            wifi_backup = dietpi_wifi_txt.with_suffix(".txt.bak")
            if not wifi_backup.exists():
                shutil.copy2(dietpi_wifi_txt, wifi_backup)
                print(f"Backed up original dietpi-wifi.txt -> {wifi_backup}")
            w_updated, w_appended = apply_overrides(dietpi_wifi_txt, wifi_overrides)
            print(f"Updated Wi-Fi in-place ({len(w_updated)}): {', '.join(w_updated) if w_updated else 'none'}")
            if w_appended:
                print(f"Appended Wi-Fi ({len(w_appended)}): {', '.join(w_appended)}")
        else:
            print(f"WARNING: {dietpi_wifi_txt} not found on boot partition; skipping Wi-Fi patching.")

    custom_script_dst = boot_path / "Automation_Custom_Script.sh"
    script_bytes = custom_script_src.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
    custom_script_dst.write_bytes(script_bytes)
    print(f"Installed {custom_script_dst} (LF line endings)")
    print("Done. Safely eject the SD card and boot your Raspberry Pi 5.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
