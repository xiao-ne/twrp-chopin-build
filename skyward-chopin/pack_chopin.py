#!/usr/bin/env python3
"""Build a Skyward recovery boot image for chopin from its stock boot.img.

The upstream skyward-pack only understands header v3/v4 images and recovery
partitions with an AVB footer. chopin has neither: it is recovery-as-boot with
a header v2 boot image. This script does the same ramdisk surgery as
skyward-pack recovery, but keeps the v2 layout and DTB of the base image.
"""

import argparse
import gzip
import struct
from pathlib import Path

MAGIC = b"070701"
DTB_MAGIC = b"\xd7\xb7\xab\x1e"
COMMANDS = [
    "system/bin/7za",
    "system/bin/avbctl",
    "system/bin/resetprop",
    "system/bin/unzip",
    "system/bin/zstd",
]
DROP_PROPS = (
    b"ro.build.version.release",
    b"ro.build.version.security_patch",
    b"ro.vendor.build.security_patch",
)
ADD_PROPS = (
    b"\nro.secure=0\nro.adb.secure=0\nro.debuggable=1\nro.ota.allow_downgrade=true\n"
)


def align4(n):
    return (n + 3) & ~3


def parse_cpio(data):
    entries = []
    pos = 0
    while pos + 110 <= len(data):
        header = data[pos:pos + 110]
        if header[:6] != MAGIC:
            break
        fields = [int(header[6 + i * 8:6 + (i + 1) * 8], 16) for i in range(13)]
        ino, mode, uid, gid, nlink, mtime, size, _maj, _min, _rmaj, _rmin, namesize, _check = fields
        name_start = pos + 110
        name = data[name_start:name_start + namesize].rstrip(b"\x00")
        data_start = align4(name_start + namesize)
        payload = data[data_start:data_start + size]
        if name == b"TRAILER!!!":
            break
        entries.append({
            "name": name,
            "mode": mode,
            "uid": uid,
            "gid": gid,
            "mtime": mtime,
            "payload": payload,
        })
        pos = align4(data_start + size)
    return entries


def build_cpio(entries):
    out = bytearray()
    for ino, entry in enumerate(entries, 1):
        name = entry["name"] + b"\x00"
        payload = entry["payload"]
        fields = [
            ino,
            entry["mode"],
            entry["uid"],
            entry["gid"],
            1,
            entry["mtime"],
            len(payload),
            0,
            0,
            0,
            0,
            len(name),
            0,
        ]
        out += MAGIC + b"".join(f"{f:08x}".encode() for f in fields)
        out += name
        out += b"\x00" * (align4(len(out)) - len(out))
        out += payload
        out += b"\x00" * (align4(len(out)) - len(out))
    out += MAGIC + b"".join(f"{f:08x}".encode() for f in [
        0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0,
    ])
    out += b"TRAILER!!!\x00"
    out += b"\x00" * (align4(len(out)) - len(out))
    return bytes(out)


def set_entry(entries, name, payload, mode):
    name = name.encode()
    for entry in entries:
        if entry["name"] == name:
            entry["payload"] = payload
            entry["mode"] = mode
            return
    entries.append({
        "name": name,
        "mode": mode,
        "uid": 0,
        "gid": 0,
        "mtime": 0,
        "payload": payload,
    })


def patch_props(entries):
    for entry in entries:
        if entry["name"] != b"prop.default":
            continue
        lines = [
            line for line in entry["payload"].splitlines(keepends=True)
            if not any(line.startswith(key + b"=") for key in DROP_PROPS)
        ]
        entry["payload"] = b"".join(lines) + ADD_PROPS
        return
    raise SystemExit("prop.default not found in the base ramdisk")


def read_boot(path):
    data = path.read_bytes()
    if data[:8] != b"ANDROID!":
        raise SystemExit(f"{path} is not an Android boot image")
    kernel_size = struct.unpack_from("<I", data, 8)[0]
    ramdisk_size = struct.unpack_from("<I", data, 16)[0]
    page = struct.unpack_from("<I", data, 36)[0]
    dtb_size = struct.unpack_from("<I", data, 1648)[0] if len(data) >= 1652 else 0
    rd_off = ((2048 + kernel_size + page - 1) // page) * page
    kernel = data[2048:2048 + kernel_size]
    ramdisk = data[rd_off:rd_off + ramdisk_size]
    tail = data[rd_off + ramdisk_size:]
    at = tail.find(DTB_MAGIC)
    dtb = tail[at:at + dtb_size] if at >= 0 and dtb_size else b""
    return bytearray(data[:2048]), kernel, ramdisk, dtb, len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--binary", required=True, type=Path)
    ap.add_argument("--system-init", required=True, type=Path)
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--font", required=True, type=Path)
    ap.add_argument("--mono", required=True, type=Path)
    ap.add_argument("--mono-license", required=True, type=Path)
    ap.add_argument("--task-profiles", required=True, type=Path)
    ap.add_argument("--mtp-rc", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    header, kernel, ramdisk_gz, dtb, total = read_boot(args.base)
    cpio = parse_cpio(gzip.decompress(ramdisk_gz))
    print(f"base ramdisk: {len(cpio)} entries, {len(ramdisk_gz)} compressed bytes, dtb {len(dtb)} bytes")

    set_entry(cpio, "system/bin/recovery", args.binary.read_bytes(), 0o100755)
    for command in COMMANDS:
        set_entry(cpio, command, b"recovery", 0o120777)
    set_entry(cpio, "skyward/system-init", args.system_init.read_bytes(), 0o100755)
    set_entry(cpio, "skyward/device.toml", args.config.read_bytes(), 0o100644)
    set_entry(cpio, "skyward/MiSansVF.ttf", args.font.read_bytes(), 0o100644)
    set_entry(cpio, "skyward/KirkMono-Regular.ttf", args.mono.read_bytes(), 0o100644)
    set_entry(cpio, "skyward/KirkMono-OFL.txt", args.mono_license.read_bytes(), 0o100644)
    if not any(e["name"] == b"system/etc/task_profiles.json" for e in cpio):
        set_entry(cpio, "system/etc/task_profiles.json", args.task_profiles.read_bytes(), 0o100644)
    set_entry(cpio, "system/etc/init/skyward-mtp.rc", args.mtp_rc.read_bytes(), 0o100644)
    patch_props(cpio)

    new_ramdisk = gzip.compress(build_cpio(cpio), 6, mtime=0)
    page = struct.unpack_from("<I", header, 36)[0]
    rd_off = ((2048 + len(kernel) + page - 1) // page) * page
    struct.pack_into("<I", header, 16, len(new_ramdisk))

    out = bytearray(total)
    out[:2048] = header
    out[2048:2048 + len(kernel)] = kernel
    out[rd_off:rd_off + len(new_ramdisk)] = new_ramdisk
    dtb_off = (rd_off + len(new_ramdisk) + 4095) // 4096 * 4096
    if dtb:
        out[dtb_off:dtb_off + len(dtb)] = dtb
    args.out.write_bytes(out)
    print(f"wrote {args.out} ({len(out)} bytes, ramdisk {len(new_ramdisk)} bytes)")


if __name__ == "__main__":
    main()
