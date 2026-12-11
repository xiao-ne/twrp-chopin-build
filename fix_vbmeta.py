#!/usr/bin/env python3
"""Set the AVB flags field of a vbmeta image so dm-verity stops checking it.

The field is |flags| in |AvbVBMetaImageHeader|: a **big-endian** uint32 at
offset **120** (0x78) of the vbmeta image. Two bits are defined:

    AVB_VBMETA_IMAGE_FLAGS_HASHTREE_DISABLED     (1 << 0)
    AVB_VBMETA_IMAGE_FLAGS_VERIFICATION_DISABLED (1 << 1)

Writing 3 as the three bytes 03 00 00 00 is the classic mistake: the field is
big-endian, so that byte order is the value 0x03000000, i.e. bits 24 and 25,
which are not defined at all. libavb rejects a vbmeta whose flags contain
undefined bits, and so does the MediaTek bootloader in lk -- the device then
refuses to boot and sits on the logo rebooting forever.

The byte order that means "flags = 3" is 00 00 00 03. fastboot does the same
thing: it ORs the low byte at offset 123, which is the last byte of the
big-endian field.

    flags = 0   verification and dm-verity on
    flags = 1   HASHTREE_DISABLED -- dm-verity off, signature still checked
    flags = 2   VERIFICATION_DISABLED -- the whole AVB check is skipped
    flags = 3   both of the above

On chopin (MT6891, MediaTek lk) only 1 works. flags = 3 leaves the chain
unverified and lk refuses to boot; flags = 0 keeps dm-verity on, and a ported
boot.img fails its hash, which is what shows up as the small warning text on
the logo. flags = 1 turns dm-verity off without touching the rest of the
verification, so the port boots and the warning is gone. That is also exactly
what "fastboot --disable-verity flash vbmeta_a" produces, and it is the state
MiFlash leaves the device in.

Two more things this has to get right:

* The flags field is covered by the vbmeta signature, so a patched image no
  longer verifies. That is fine on an unlocked bootloader -- the whole point of
  the flag is that the check is skipped -- but the device cannot be relocked
  afterwards.
* platform-tools fastboot 36.0.x cannot patch the flags on this device at
  all: it fails with "Failed to find AVB_MAGIC at offset: 0" because
  copy_avb_footer() consumes the file descriptor without rewinding it before
  the magic is checked. 35.0.1 and 29.0.5 do it fine. Baking the flags into
  the image sidesteps the whole problem and makes every flashing route behave
  the same.

Xiaomi's fastboot packages carry a CRC list (images/crclist.txt) that MiFlash
checks before flashing. Patching an image invalidates its entry, so this
script rewrites the list as well. The CRC is plain binascii.crc32 over the
file, and the list maps partition names to files:

    vbmeta_a          -> vbmeta.img
    vbmeta_system_a   -> vbmeta_system.img
    vbmeta_vendor_a   -> vbmeta_vendor.img

Usage:

    python3 fix_vbmeta.py <image-or-directory> [--flags N] [--no-crc]

<image-or-directory> may be a vbmeta image, or a directory holding
vbmeta*.img together with an optional crclist.txt. The script is idempotent
and exits non-zero when it cannot do what it was asked to do.
"""

import argparse
import binascii
import pathlib
import struct
import sys

FLAGS_OFFSET = 120
AVB_MAGIC = b"AVB0"

HASHTREE_DISABLED = 1 << 0
VERIFICATION_DISABLED = 1 << 1

# Which entry of a Xiaomi crclist.txt belongs to which image.
CRC_KEYS = {
    "vbmeta.img": "vbmeta_a",
    "vbmeta_system.img": "vbmeta_system_a",
    "vbmeta_vendor.img": "vbmeta_vendor_a",
}

TARGETS = ("vbmeta.img", "vbmeta_system.img", "vbmeta_vendor.img")


def read_flags(data):
    return struct.unpack(">I", data[FLAGS_OFFSET:FLAGS_OFFSET + 4])[0]


def write_flags(data, flags):
    data = bytearray(data)
    data[FLAGS_OFFSET:FLAGS_OFFSET + 4] = struct.pack(">I", flags)
    return bytes(data)


def crc32_of(path):
    crc = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                break
            crc = binascii.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


def patch_image(path, flags):
    data = path.read_bytes()
    if data[:4] != AVB_MAGIC:
        print("ERROR: %s: not an AVB image (magic %r)" % (path, data[:4]), file=sys.stderr)
        return None
    if len(data) < FLAGS_OFFSET + 4:
        print("ERROR: %s: too short to hold a vbmeta header" % path, file=sys.stderr)
        return None

    old = read_flags(data)
    if old == flags:
        print("%s: flags already 0x%08x" % (path.name, old))
        return old

    path.write_bytes(write_flags(data, flags))
    new = read_flags(path.read_bytes())
    if new != flags:
        print("ERROR: %s: flags did not take (read back 0x%08x)" % (path, new), file=sys.stderr)
        return None
    print("%s: flags 0x%08x -> 0x%08x" % (path.name, old, new))
    return new


def update_crclist(crclist, images):
    """Rewrite the CRC entries of the images we touched. Returns True on success."""
    text = crclist.read_text(encoding="utf-8")
    lines = text.splitlines()
    out = []
    touched = 0
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[1].lower().startswith("0x"):
            key, value = parts
            image = images.get(key)
            if image is not None:
                value = "0x%x" % crc32_of(image)
                touched += 1
                print("crclist: %s = %s" % (key, value))
            out.append("%s %s" % (key, value))
        else:
            out.append(line)
    if touched:
        crclist.write_text("\n".join(out) + ("\n" if text.endswith("\n") else ""),
                           encoding="utf-8", newline="")
    return touched


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", help="vbmeta image or a directory containing vbmeta*.img")
    parser.add_argument("--flags", type=int, default=HASHTREE_DISABLED,
                        help="flags value to set (default: %d, dm-verity off)" % HASHTREE_DISABLED)
    parser.add_argument("--no-crc", action="store_true",
                        help="do not touch a crclist.txt next to the images")
    args = parser.parse_args()

    if args.flags < 0 or args.flags > (HASHTREE_DISABLED | VERIFICATION_DISABLED):
        print("ERROR: --flags must be 0..3", file=sys.stderr)
        return 1

    target = pathlib.Path(args.target)
    if target.is_dir():
        images = [target / name for name in TARGETS if (target / name).is_file()]
        if not images:
            print("ERROR: %s holds none of %s" % (target, ", ".join(TARGETS)), file=sys.stderr)
            return 1
    else:
        images = [target]

    failed = False
    for path in images:
        if patch_image(path, args.flags) is None:
            failed = True
    if failed:
        return 1

    if not args.no_crc:
        crclist = None
        if target.is_dir():
            for candidate in (target / "crclist.txt", target.parent / "crclist.txt"):
                if candidate.is_file():
                    crclist = candidate
                    break
        if crclist is not None:
            by_key = {}
            for path in images:
                key = CRC_KEYS.get(path.name)
                if key:
                    by_key[key] = path
            if by_key and not update_crclist(crclist, by_key):
                print("WARNING: %s has no entry for the images we patched" % crclist,
                      file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
