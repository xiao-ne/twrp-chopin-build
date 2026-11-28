#!/usr/bin/env python3
"""Patch Skyward v0.5.0 for chopin's MTK keypad and backlight."""

import argparse
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skyward", required=True, type=Path)
    args = ap.parse_args()

    ui = args.skyward / "crates/skyward/src/ui.rs"
    text = ui.read_text()
    old = 'let top = normal_max(read("max_brightness")?)?;'
    new = 'let top = read("max_brightness")?;'
    if old not in text:
        raise SystemExit(f"{ui}: backlight line not found")
    ui.write_text(text.replace(old, new))

    inp = args.skyward / "crates/skyward/src/input.rs"
    text = inp.read_text()
    old = "let keys = dev.supported_keys().is_some_and(|k| KEYS.iter().any(|c| k.contains(*c)));"
    new = ('let keys = dev.name() == Some("mtk-kpd")\n'
           "            || dev.supported_keys().is_some_and(|k| KEYS.iter().any(|c| k.contains(*c)));")
    if old not in text:
        raise SystemExit(f"{inp}: keys line not found")
    inp.write_text(text.replace(old, new))
    print("patched ui.rs and input.rs")


if __name__ == "__main__":
    main()
