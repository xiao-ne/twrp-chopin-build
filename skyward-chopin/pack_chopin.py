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
DROP_PROPS = (b"ro.build.version.release", b"ro.build.version.security_patch", b"ro.vendor.build.security_patch")
ADD_PROPS = (b"\nro.secure=0\nro.adb.secure=0\nro.debuggable=1\nro.ota.allow_downgrade=true\n")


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
        _ino, mode, uid, gid, _nlink, mtime, size, _maj, _min, _rmaj, _rmin, namesize, _check = fields
        name_start = pos + 110
        name = data[name_start:name_start + namesize].rstrip(b"\x00")
        data_start = align4(name_start + namesize)
        payload = data[data_start:data_start + size]
        if name == b"TRAILER!!!":
            break
        entries.append({"name": name, "mode": mode, "uid": uid, "gid": gid,
                        "mtime": mtime, "payload": payload})
        pos = align4(data_start + size)
    return entries


def build_cpio(entries):
    out = bytearray()
    for ino, entry in enumerate(entries, 1):
        name = entry["name"] + b"\x00"
        payload = entry["payload"]
        fields = [ino, entry["mode"], entry["uid"], entry["gid"], 1, entry["mtime"],
                  len(payload), entry.get("devmajor", 0), entry.get("devminor", 0),
                  entry.get("rdevmajor", 0), entry.get("rdevminor", 0), len(name), 0]
        out += MAGIC + b"".join(f"{f:08x}".encode() for f in fields)
        out += name
        out += b"\x00" * (align4(len(out)) - len(out))
        out += payload
        out += b"\x00" * (align4(len(out)) - len(out))
    out += MAGIC + b"".join(f"{f:08x}".encode() for f in [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0])
    out += b"TRAILER!!!\x00"
    out += b"\x00" * (align4(len(out)) - len(out))
    return bytes(out)
