#!/usr/bin/env python3
"""Prepare the chopin recovery ramdisk for Skyward after magiskboot unpack."""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pack_chopin as p

RC = b"""
service skyward /system/bin/recovery
    class main
    user root
    group root
    oneshot

on init
    mkdir /mnt 0777
    mkdir /mnt/bl 0777
    mkdir /mnt/bl/lcd 0777
    symlink /sys/class/leds/lcd-backlight/brightness /mnt/bl/lcd/brightness
    symlink /sys/class/leds/lcd-backlight/max_brightness /mnt/bl/lcd/max_brightness
    mount none /mnt/bl /sys/class/backlight bind

on init
    mkdir /skyward 0777
    copy /cfg/device.toml /skyward/device.toml
    copy /cfg/system-init /skyward/system-init
    chmod 0755 /skyward/system-init
    copy /cfg/MiSansVF.ttf /skyward/MiSansVF.ttf
    copy /cfg/KirkMono-Regular.ttf /skyward/KirkMono-Regular.ttf
    copy /cfg/KirkMono-OFL.txt /skyward/KirkMono-OFL.txt
    copy /cfg/skyward-mtp.rc /system/etc/init/skyward-mtp.rc

on boot
    start skyward
"""

RCS = (b"init.recovery.hardware.rc", b"init.recovery.mt6893.rc", b"system/etc/init/hw/init.rc")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--binary", required=True)
    ap.add_argument("--system-init", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--font", required=True)
    ap.add_argument("--mono", required=True)
    ap.add_argument("--mono-license", required=True)
    ap.add_argument("--mtp-rc", required=True)
    args = ap.parse_args()

    work = args.work
    cpio_path = os.path.join(work, "ramdisk.cpio")
    entries = p.parse_cpio(open(cpio_path, "rb").read())
    print("base entries", len(entries))

    for e in entries:
        if e["name"] == b"system/bin/recovery":
            e["payload"] = open(args.binary, "rb").read()
        if e["name"] in RCS:
            e["payload"] = e["payload"] + RC
        if e["name"] == b"prop.default":
            props = e["payload"]
            drop = (
                b"ro.build.version.release",
                b"ro.build.version.security_patch",
                b"ro.vendor.build.security_patch",
            )
            props = b"".join(
                line for line in props.splitlines(keepends=True)
                if not any(line.startswith(key + b"=") for key in drop)
            )
            if b"ro.secure=0" not in props:
                props += b"\nro.secure=0\nro.adb.secure=0\nro.debuggable=1\nro.ota.allow_downgrade=true\n"
            e["payload"] = props

    def add(name, path, mode=0o100644):
        entries.append({"name": name, "mode": mode, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": open(path, "rb").read()})

    for name in (b"cfg",):
        entries.append({"name": name, "mode": 0o040755, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": b""})
    for name, minor in ((b"dev/binder", 200), (b"dev/hwbinder", 212), (b"dev/vndbinder", 214)):
        entries.append({"name": name, "mode": 0o060000 | 0o666, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": b"", "rdevmajor": 10, "rdevminor": minor})
    add(b"cfg/device.toml", args.config)
    add(b"cfg/system-init", args.system_init, 0o100755)
    add(b"cfg/MiSansVF.ttf", args.font)
    add(b"cfg/KirkMono-Regular.ttf", args.mono)
    add(b"cfg/KirkMono-OFL.txt", args.mono_license)
    add(b"cfg/skyward-mtp.rc", args.mtp_rc)

    open(cpio_path, "wb").write(p.build_cpio(entries))

    header_path = os.path.join(work, "header")
    header = open(header_path, encoding="utf-8").read()
    header = header.replace("androidboot.selinux=enforcing", "androidboot.selinux=permissive")
    open(header_path, "w", encoding="utf-8", newline="\n").write(header)
    print("prepared", len(entries), "entries")


if __name__ == "__main__":
    main()
#!/usr/bin/env python3
"""Prepare the chopin recovery ramdisk for Skyward after magiskboot unpack."""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pack_chopin as p

RC = b"""
service skyward /system/bin/recovery
    class main
    user root
    group root
    oneshot

on init
    mkdir /mnt 0777
    mkdir /mnt/bl 0777
    mkdir /mnt/bl/lcd 0777
    symlink /sys/class/leds/lcd-backlight/brightness /mnt/bl/lcd/brightness
    symlink /sys/class/leds/lcd-backlight/max_brightness /mnt/bl/lcd/max_brightness
    mount none /mnt/bl /sys/class/backlight bind

on init
    mkdir /skyward 0777
    copy /cfg/device.toml /skyward/device.toml
    copy /cfg/system-init /skyward/system-init
    chmod 0755 /skyward/system-init
    copy /cfg/MiSansVF.ttf /skyward/MiSansVF.ttf
    copy /cfg/KirkMono-Regular.ttf /skyward/KirkMono-Regular.ttf
    copy /cfg/KirkMono-OFL.txt /skyward/KirkMono-OFL.txt
    copy /cfg/skyward-mtp.rc /system/etc/init/skyward-mtp.rc

on boot
    start skyward
"""

RCS = (b"init.recovery.hardware.rc", b"init.recovery.mt6893.rc", b"system/etc/init/hw/init.rc")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--binary", required=True)
    ap.add_argument("--system-init", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--font", required=True)
    ap.add_argument("--mono", required=True)
    ap.add_argument("--mono-license", required=True)
    ap.add_argument("--mtp-rc", required=True)
    args = ap.parse_args()

    work = args.work
    cpio_path = os.path.join(work, "ramdisk.cpio")
    entries = p.parse_cpio(open(cpio_path, "rb").read())
    print("base entries", len(entries))

    for e in entries:
        if e["name"] == b"system/bin/recovery":
            e["payload"] = open(args.binary, "rb").read()
        if e["name"] in RCS:
            e["payload"] = e["payload"] + RC
        if e["name"] == b"prop.default":
            props = e["payload"]
            drop = (
                b"ro.build.version.release",
                b"ro.build.version.security_patch",
                b"ro.vendor.build.security_patch",
            )
            props = b"".join(
                line for line in props.splitlines(keepends=True)
                if not any(line.startswith(key + b"=") for key in drop)
            )
            if b"ro.secure=0" not in props:
                props += b"\nro.secure=0\nro.adb.secure=0\nro.debuggable=1\nro.ota.allow_downgrade=true\n"
            e["payload"] = props

    def add(name, path, mode=0o100644):
        entries.append({"name": name, "mode": mode, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": open(path, "rb").read()})

    for name in (b"cfg",):
        entries.append({"name": name, "mode": 0o040755, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": b""})
    add(b"cfg/device.toml", args.config)
    add(b"cfg/system-init", args.system_init, 0o100755)
    add(b"cfg/MiSansVF.ttf", args.font)
    add(b"cfg/KirkMono-Regular.ttf", args.mono)
    add(b"cfg/KirkMono-OFL.txt", args.mono_license)
    add(b"cfg/skyward-mtp.rc", args.mtp_rc)

    open(cpio_path, "wb").write(p.build_cpio(entries))

    header_path = os.path.join(work, "header")
    header = open(header_path, encoding="utf-8").read()
    header = header.replace("androidboot.selinux=enforcing", "androidboot.selinux=permissive")
    open(header_path, "w", encoding="utf-8", newline="\n").write(header)
    print("prepared", len(entries), "entries")


if __name__ == "__main__":
    main()
