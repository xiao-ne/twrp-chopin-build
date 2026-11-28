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

    surface = args.skyward / "crates/skyward-ui/src/surface.rs"
    text = surface.read_text()
    old = """            let pick = [
                (DrmFourcc::Xbgr8888, Order::Rgba),
                (DrmFourcc::Abgr8888, Order::Rgba),
                (DrmFourcc::Xrgb8888, Order::Bgra),
                (DrmFourcc::Argb8888, Order::Bgra),
            ];"""
    new = """            let pick = [
                (DrmFourcc::Xrgb8888, Order::Bgra),
                (DrmFourcc::Argb8888, Order::Bgra),
                (DrmFourcc::Xbgr8888, Order::Rgba),
                (DrmFourcc::Abgr8888, Order::Rgba),
            ];"""
    if old not in text:
        raise SystemExit(f"{surface}: format list not found")
    text = text.replace(old, new)
    start = text.index("        pub fn turn_off(&mut self) -> Result<()> {")
    end = text.index("\n        }", start) + len("\n        }")
    text = text[:start] + """        pub fn turn_off(&mut self) -> Result<()> {
            // MTK panels do not come back from a CRTC disable; leave KMS on
            // and blank through the backlight instead.
            Ok(())
        }""" + text[end:]
    old = "let fastest = (mode.vrefresh() != preferred.vrefresh()).then_some(blob);"
    new = "let fastest = None;"
    if old not in text:
        raise SystemExit(f"{surface}: fastest line not found")
    text = text.replace(old, new)
    old = "            s.to_fastest()?;\n"
    new = "            // Stay in the panel's preferred mode; MTK panels tear when switched here.\n"
    if old not in text:
        raise SystemExit(f"{surface}: to_fastest call not found")
    text = text.replace(old, new)
    surface.write_text(text)

    fstab = args.skyward / "crates/skyward-block/src/fstab.rs"
    text = fstab.read_text()
    old = 'pub const FILES: [&str; 2] = ["/vendor/etc/fstab.qcom", "/odm/etc/fstab.qcom"];'
    new = ('pub const FILES: [&str; 4] = [\n'
           '    "/vendor/etc/fstab.qcom",\n'
           '    "/odm/etc/fstab.qcom",\n'
           '    "/vendor/etc/fstab.mt6893",\n'
           '    "/odm/etc/fstab.mt6893",\n'
           '];')
    if old not in text:
        raise SystemExit(f"{fstab}: fstab FILES line not found")
    fstab.write_text(text.replace(old, new))

    main = args.skyward / "crates/skyward/src/main.rs"
    text = main.read_text()
    helper = '''#[cfg(target_os = "android")]
fn ensure_binder_nodes() {
    for (path, minor) in [("/dev/binder", 200u64), ("/dev/hwbinder", 212), ("/dev/vndbinder", 214)] {
        let name = std::ffi::CString::new(path).expect("binder path has no NUL");
        let dev = ((10u64) << 8) | minor;
        unsafe {
            libc::mknod(name.as_ptr(), libc::S_IFCHR | 0o666, dev as libc::dev_t);
        }
    }
}

'''
    if "fn ensure_binder_nodes()" not in text:
        marker = "fn recovery() -> Result<()> {"
        if marker not in text:
            raise SystemExit(f"{main}: recovery function not found")
        text = text.replace(marker, helper + marker, 1)
    old = "    let run = || -> Result<()> {\n        // Open to the programs"
    new = "    let run = || -> Result<()> {\n        #[cfg(target_os = \"android\")]\n        ensure_binder_nodes();\n        // Open to the programs"
    if old not in text:
        raise SystemExit(f"{main}: recovery body not found")
    text = text.replace(old, new, 1)
    main.write_text(text)

    text = main.read_text()
    old = '    std::fs::write(FIRMWARE_FALLBACK, "1").with_context(|| format!("write 1 to {FIRMWARE_FALLBACK}"))?;'
    new = '    let _ = std::fs::write(FIRMWARE_FALLBACK, "1");'
    if old not in text:
        raise SystemExit(f"{main}: firmware fallback line not found")
    text = text.replace(old, new, 1)
    old = "            let found = secure::libraries().and_then(|libraries| keys::found(slot, libraries.as_deref()));"
    new = "            let libraries = secure::libraries().unwrap_or(None);\n            let found = keys::found(slot, libraries.as_deref());"
    if old not in text:
        raise SystemExit(f"{main}: prepare libraries line not found")
    text = text.replace(old, new, 1)
    old = "    let libraries = secure::libraries()?;"
    new = "    let libraries = secure::libraries().unwrap_or(None);"
    if old not in text:
        raise SystemExit(f"{main}: bring_up libraries line not found")
    text = text.replace(old, new, 1)
    main.write_text(text)

    secure = args.skyward / "crates/skyward/src/secure.rs"
    text = secure.read_text()
    old = "    let device = skyward_block::loopdev::attach(&file, offset, length)?;"
    new = ("    let device = match skyward_block::loopdev::attach(&file, offset, length) {\n"
           "        Ok(device) => device,\n"
           "        Err(_) => return Ok(None),\n"
           "    };")
    if old not in text:
        raise SystemExit(f"{secure}: loop attach line not found")
    text = text.replace(old, new, 1)
    old = "    skyward_block::mount::mount_ro(&device, &at)?;"
    new = "    if skyward_block::mount::mount_ro(&device, &at).is_err() { return Ok(None); }"
    if old not in text:
        raise SystemExit(f"{secure}: mount line not found")
    text = text.replace(old, new, 1)
    secure.write_text(text)

    secure = args.skyward / "crates/skyward/src/secure.rs"
    text = secure.read_text()
    old = """    let binder = skyward_binder::driver::Binder::open()?;
    // The first it does not know described settles that it starts again.
    let mut unknown = false;
    for name in wanted {
        if !skyward_binder::service::declared(&binder, name).with_context(|| format!("ask the service directory whether it knows {name} described"))? {
            unknown = true;
            break;
        }
    }"""
    new = """    let binder = skyward_binder::driver::Binder::open().ok();
    // The first it does not know described settles that it starts again.
    let mut unknown = true;
    if let Some(binder) = &binder {
        unknown = false;
        for name in wanted {
            if !skyward_binder::service::declared(binder, name).unwrap_or(false) {
                unknown = true;
                break;
            }
        }
    }"""
    if old not in text:
        raise SystemExit(f"{secure}: declared block not found")
    text = text.replace(old, new, 1)
    old = '        skyward_sys::set_prop("ctl.restart", DIRECTORY_SERVICE).context("have the service directory start again")?;'
    new = '        let _ = skyward_sys::set_prop("ctl.restart", DIRECTORY_SERVICE);'
    if old not in text:
        raise SystemExit(f"{secure}: restart prop line not found")
    text = text.replace(old, new, 1)
    old = "        answering_again(was)?;"
    new = "        let _ = answering_again(was);"
    if old not in text:
        raise SystemExit(f"{secure}: answering_again line not found")
    text = text.replace(old, new, 1)
    secure.write_text(text)

    phone = args.skyward / "crates/skyward-programs/src/phone.rs"
    text = phone.read_text()
    old = """            let text = match fs::read_to_string(&file) {
                Ok(text) => text,
                Err(e) if e.kind() == ErrorKind::NotFound => continue,
                Err(e) => return Err(e).with_context(|| format!("read {}", file.display())),
            };"""
    new = """            let text = match fs::read(&file) {
                Ok(bytes) => String::from_utf8_lossy(&bytes).into_owned(),
                Err(e) if e.kind() == ErrorKind::NotFound => continue,
                Err(e) => return Err(e).with_context(|| format!("read {}", file.display())),
            };"""
    if old not in text:
        raise SystemExit(f"{phone}: rc read line not found")
    text = text.replace(old, new, 1)
    old = "                let text = fs::read_to_string(&at).with_context(|| format!(\"read {}\", at.display()))?;"
    new = ("                let bytes = fs::read(&at).with_context(|| format!(\"read {}\", at.display()))?;\n"
           "                let text = String::from_utf8_lossy(&bytes).into_owned();")
    if old not in text:
        raise SystemExit(f"{phone}: description read line not found")
    text = text.replace(old, new, 1)
    phone.write_text(text)

    keys = args.skyward / "crates/skyward/src/keys.rs"
    text = keys.read_text()
    old = ("        let partition = mounted.iter().find(|m| m.partition == named)"
           ".with_context(|| format!(\"{named} is not mounted\"))?;\n"
           "        partitions.push(Partition::mounted(name, &partition.mount_point));")
    new = ("        let Some(partition) = mounted.iter().find(|m| m.partition == named) else { continue };\n"
           "        partitions.push(Partition::mounted(name, &partition.mount_point));")
    if old not in text:
        raise SystemExit(f"{keys}: partition read line not found")
    keys.write_text(text.replace(old, new, 1))

    inp = args.skyward / "crates/skyward/src/input.rs"
    text = inp.read_text()
    old = "let keys = dev.supported_keys().is_some_and(|k| KEYS.iter().any(|c| k.contains(*c)));"
    new = ('let keys = dev.name() == Some("mtk-kpd")\n'
           "            || dev.supported_keys().is_some_and(|k| KEYS.iter().any(|c| k.contains(*c)));")
    if old not in text:
        raise SystemExit(f"{inp}: keys line not found")
    inp.write_text(text.replace(old, new))
    print("patched ui.rs, surface.rs and input.rs")


if __name__ == "__main__":
    main()
