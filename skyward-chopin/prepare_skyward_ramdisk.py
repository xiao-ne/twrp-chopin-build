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
    mkdir /dev/binderfs 0777
    mount binder binder /dev/binderfs
    symlink /dev/binderfs/binder /dev/binder
    symlink /dev/binderfs/hwbinder /dev/hwbinder
    symlink /dev/binderfs/vndbinder /dev/vndbinder
    chmod 0666 /dev/binder
    chmod 0666 /dev/hwbinder
    chmod 0666 /dev/vndbinder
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

# A sideload takes the port away from adbd by stopping it, and a process
# started from an adb shell goes with it: the work is started from init
# instead, which outlasts them both, and reports to a log on the data
# partition that outlasts a restart. It goes in the main rc alone, so the
# services are named once.
RC_SIDELOAD = b"""
on property:skyward.sideload=1
    mkdir /skyward/sideload 0777
    exec_background u:r:recovery:s0 root root -- /system/bin/sh /system/bin/skyward-sideload-watch
    exec_background u:r:recovery:s0 root root -- /system/bin/sh /system/bin/skyward-sideload-run
"""

# What the sideload runs from init, so that stopping adbd does not take it
# down. The log and the flag it leaves go in the data partition, which
# outlasts a restart; a port that does not come back on its own restarts the
# phone into the recovery rather than leaving it dark until it is picked up.
REBOOT_INTO_RECOVERY = r'''    dd if=/dev/zero of=/dev/block/by-name/misc bs=1 count=2048 conv=notrunc 2>/dev/null
    printf 'boot-recovery\0' | dd of=/dev/block/by-name/misc bs=1 seek=0 conv=notrunc 2>/dev/null
    printf 'recovery\0--\0' | dd of=/dev/block/by-name/misc bs=1 seek=512 conv=notrunc 2>/dev/null
    sync
    reboot
'''

SIDELOAD_RUN = r'''#!/system/bin/sh
# Take the port for sideload: adb is stopped and the function is taken over
# by the recovery's own adb, which reads the package the computer sends.
LOG=/data/local/tmp/sideload.log
DONE=/data/local/tmp/sideload.done
mkdir -p /data/local/tmp 2>/dev/null
rm -f $DONE
say() {
    echo "$1" >> $LOG
}
say "run start config=$(getprop sys.usb.config) state=$(getprop sys.usb.state) ffs=$(getprop sys.usb.ffs.ready) adbd=$(getprop init.svc.adbd)"
ln -sf /system/bin/recovery /dev/skywardsl
/dev/skywardsl sideload >> $LOG 2>&1
say "run exit=$? config=$(getprop sys.usb.config) state=$(getprop sys.usb.state) ffs=$(getprop sys.usb.ffs.ready) adbd=$(getprop init.svc.adbd)"
say "run gadget udc=$(cat /config/usb_gadget/g1/UDC 2>&1) f1=$(ls -l /config/usb_gadget/g1/configs/b.1/f1 2>&1)"
dmesg | grep -i 'install:' | tail -10 >> $LOG
sleep 8
if [ "$(getprop sys.usb.state)" != "adb" ] || [ "$(getprop init.svc.adbd)" != "running" ]; then
    say "run: the port did not come back; restarting into the recovery"
    touch $DONE
''' + REBOOT_INTO_RECOVERY + r'''fi
touch $DONE
'''

SIDELOAD_WATCH = r'''#!/system/bin/sh
# Put the port back on adb if the sideload has not let go of it, and restart
# into the recovery where even that does not bring it back. A package of a
# couple of gigabytes takes a while to come over, so the wait is long and it
# ends as soon as the sideload says it is done.
LOG=/data/local/tmp/sideload.log
DONE=/data/local/tmp/sideload.done
mkdir -p /data/local/tmp 2>/dev/null
n=0
while [ $n -lt 180 ]; do
    [ -f $DONE ] && exit 0
    sleep 5
    n=$((n + 1))
done
{
    echo "watchdog: the sideload did not finish, config=$(getprop sys.usb.config) state=$(getprop sys.usb.state) adbd=$(getprop init.svc.adbd)"
    pkill -f 'skywardsl sideload'
    sleep 2
    setprop sys.usb.config none
    sleep 2
    setprop sys.usb.config adb
    sleep 5
    echo "watchdog: after config=$(getprop sys.usb.config) state=$(getprop sys.usb.state) ffs=$(getprop sys.usb.ffs.ready) adbd=$(getprop init.svc.adbd)"
} >> $LOG 2>&1
if [ "$(getprop sys.usb.state)" != "adb" ] || [ "$(getprop init.svc.adbd)" != "running" ]; then
    echo "watchdog: the port did not come back; restarting into the recovery" >> $LOG
    touch $DONE
''' + REBOOT_INTO_RECOVERY + r'''fi
'''

WRAPPER = '''#!/system/bin/sh
# Before a supplicant runs on this chip the calibration the driver asks for has
# to be there: it lives on the nvdata partition, and the phone's own
# wlan_assistant hands it to the driver over /dev/wmtWifi. The chip is then
# brought up so the driver reads it, and the supplicant takes over.
mkdir -p /mnt/vendor/nvdata
grep -q " /mnt/vendor/nvdata " /proc/mounts 2>/dev/null || mount -o ro /dev/block/by-name/nvdata /mnt/vendor/nvdata 2>/dev/null
# A kernel that carries the connectivity built in registers /dev/wmtWifi only
# after the phone's own loader has brought connsys up; a kernel that loads it
# as modules has the node already, and the loader then finds nothing to do.
if [ ! -e /dev/wmtWifi ]; then
    LD_LIBRARY_PATH=/vendor/lib64:/vendor/lib64/hw:/mnt/system/system/lib64:/system/lib64 /vendor/bin/conninfra_loader >/dev/null 2>&1 &
fi
pgrep -f wlan_assistant >/dev/null 2>&1 || LD_LIBRARY_PATH=/vendor/lib64:/vendor/lib64/hw:/mnt/system/system/lib64:/system/lib64 /vendor/bin/wlan_assistant >/dev/null 2>&1 &
n=0
while [ ! -e /dev/wmtWifi ] && [ $n -lt 100 ]; do
    sleep 0.1
    n=$((n + 1))
done
sleep 1
echo 0 > /dev/wmtWifi 2>/dev/null
sleep 1
echo 1 > /dev/wmtWifi 2>/dev/null
n=0
while [ ! -e /sys/class/net/wlan0 ] && [ $n -lt 200 ]; do
    sleep 0.1
    n=$((n + 1))
done
exec /system/bin/wpa_supplicant.bin "$@"
'''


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
    ap.add_argument("--wlan-modules")
    ap.add_argument("--supplicant")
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
        if e["name"] == b"system/etc/init/hw/init.rc":
            e["payload"] = e["payload"] + RC_SIDELOAD
        # Skyward does not use Android's AIDL servicemanager: the keys come
        # from HIDL keymaster through hwservicemanager. The ramdisk's older
        # servicemanager fails to load its libraries here and, because it is
        # marked critical, four failures reboot the whole phone. Drop the
        # critical flag so its crash cannot take down the recovery.
        if e["name"] in (b"system/etc/init/servicemanager.rc", b"system/etc/init/hwservicemanager.rc"):
            lines = [ln for ln in e["payload"].splitlines(keepends=True)
                     if ln.strip() != b"critical"
                     and not ln.strip().startswith(b"onrestart")
                     and ln.strip() != b"shutdown critical"]
            e["payload"] = b"".join(lines)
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

    def add_text(name, text, mode=0o100755):
        entries.append({"name": name, "mode": mode, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": text.encode()})

    add_text(b"system/bin/skyward-sideload-run", SIDELOAD_RUN)
    add_text(b"system/bin/skyward-sideload-watch", SIDELOAD_WATCH)

    for name in (b"cfg", b"wlan-libs"):
        entries.append({"name": name, "mode": 0o040755, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": b""})
    # The phone's own system keeps these two under other names: libdl_android
    # only in the bootstrap folder, and the platform build of the keystore
    # library not at all, its APEX not being mounted in a recovery.
    for name, target in (
        (b"wlan-libs/libdl_android.so", b"/mnt/system/system/lib64/bootstrap/libdl_android.so"),
        (b"wlan-libs/android.system.keystore2-V1-ndk_platform.so",
         b"/mnt/system/system/lib64/android.system.keystore2-V1-ndk.so"),
    ):
        entries.append({"name": name, "mode": 0o120777, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": target})
    for name, minor in ((b"dev/binder", 200), (b"dev/hwbinder", 212), (b"dev/vndbinder", 214)):
        entries.append({"name": name, "mode": 0o020000 | 0o666, "uid": 0, "gid": 0,
                        "mtime": 0, "payload": b"", "rdevmajor": 10, "rdevminor": minor})
    config = args.config
    if args.wlan_modules:
        # The WLAN driver this kernel has no room for, built against it and
        # named here so the WLAN page loads it when it is turned on.
        files = sorted(f for f in os.listdir(args.wlan_modules) if f.endswith(".ko"))
        if not files:
            sys.exit("--wlan-modules holds no .ko")
        names = [f[:-3] for f in files]
        text = open(config, encoding="utf-8").read()
        if "modules = []" not in text:
            sys.exit(f"{config}: no empty [wlan] modules list to fill")
        text = text.replace("modules = []", "modules = [" + ", ".join(f'"{n}"' for n in names) + "]", 1)
        config = os.path.join(work, "device.toml")
        open(config, "w", encoding="utf-8", newline="\n").write(text)
        if not any(e["name"] == b"lib/modules" for e in entries):
            entries.append({"name": b"lib/modules", "mode": 0o040755, "uid": 0, "gid": 0,
                            "mtime": 0, "payload": b""})
        for name in sorted(os.listdir(args.wlan_modules)):
            add(b"lib/modules/" + name.encode(), os.path.join(args.wlan_modules, name))
            print("module", name)

    if args.supplicant:
        # The supplicant this recovery drives, and the wrapper that hands the
        # driver its calibration and brings the chip up before it runs.
        add(b"system/bin/wpa_supplicant.bin", args.supplicant, 0o100755)
        entries.append({"name": b"system/bin/wpa_supplicant", "mode": 0o100755,
                        "uid": 0, "gid": 0, "mtime": 0, "payload": WRAPPER.encode()})
        print("supplicant", os.path.getsize(args.supplicant), "bytes and its wrapper")

    add(b"cfg/device.toml", config)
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
