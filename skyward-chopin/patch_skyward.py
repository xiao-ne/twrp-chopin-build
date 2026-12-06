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

    # chopin (and other MTK phones) describe a HIDL Keymaster 4.0 instead of
    # an AIDL KeyMint. Skyward's discovery asserted an AIDL KeyMint and gave
    # up on the whole key bring-up, so hwservicemanager, gatekeeper and the
    # keymaster service never started. Accept either kind, AIDL first.
    pse = args.skyward / "crates/skyward-programs/src/secure.rs"
    text = pse.read_text()
    old = 'const KEYS: &str = "android.hardware.security.keymint.IKeyMintDevice/default";'
    new = ('const KEYS: (&str, &str) = ("android.hardware.security.keymint", "IKeyMintDevice");\n'
           'const KEYS_HIDL: (&str, &str) = ("android.hardware.keymaster", "IKeymasterDevice");')
    if old not in text:
        raise SystemExit(f"{pse}: KEYS constant not found")
    text = text.replace(old, new, 1)

    old = 'const KEY_PACKAGES: [&str; 3] = ["android.hardware.security.keymint", "android.hardware.security.secureclock", "android.hardware.security.sharedsecret"];'
    new = 'const KEY_PACKAGES: [&str; 4] = ["android.hardware.security.keymint", "android.hardware.security.secureclock", "android.hardware.security.sharedsecret", "android.hardware.keymaster"];'
    if old not in text:
        raise SystemExit(f"{pse}: KEY_PACKAGES not found")
    text = text.replace(old, new, 1)

    start_marker = "pub fn steps(phone: &Phone) -> Result<Vec<Step>> {"
    end_marker = "\n    Ok(out)\n}\n"
    start = text.index(start_marker)
    end = text.index(end_marker, start) + len(end_marker)
    new_steps = '''pub fn steps(phone: &Phone) -> Result<Vec<Step>> {
    let mut out = Vec::new();
    let start = |out: &mut Vec<Step>, started: Started| out.push(Step::Start(Box::new(started)));
    if let Some(listeners) = named(phone, LISTENERS)? {
        start(&mut out, started(phone, listeners, Ready::Property(LISTENERS_READY), Vec::new()));
    }
    for opener in OPENERS {
        if let Some(program) = named(phone, opener)? {
            start(&mut out, started(phone, program, Ready::Nothing, Vec::new()));
        }
    }

    // The key service is AIDL KeyMint on some phones and HIDL Keymaster 4.0
    // on others, MTK ones among them. Take whichever the phone describes.
    let (keys, keys_kind) = offered(phone, KEYS)
        .or_else(|| offered(phone, KEYS_HIDL))
        .context("the phone describes no key service")?;
    let (credentials, credentials_kind) = offered(phone, CREDENTIALS).context("the phone describes no credential service")?;
    let (boot, boot_kind) = offered(phone, BOOT).context("the phone describes no boot control")?;
    let ready = |name: String, kind: Kind| match kind {
        Kind::Aidl => Ready::Service(name),
        Kind::Hidl => Ready::HardwareService(name),
    };

    // A HIDL service cannot register until the directory for hardware
    // services is up, so it goes before the key service as well as the
    // credential and boot services.
    if credentials_kind == Kind::Hidl || boot_kind == Kind::Hidl || keys_kind == Kind::Hidl {
        // Start the hardware service directory here, after the installed
        // system is mounted. The phone's rc puts it under /system, which a
        // recovery does not read, so Android's init tries too early and its
        // loader cannot find the HIDL libraries in /mnt/system. Starting it
        // through the recovery gives it the right library path.
        let directory_service = skyward_config::Service {
            path: "/system/bin/hwservicemanager".into(),
            args: Vec::new(),
            libraries: vec![
                "/mnt/system/system/lib64/bootstrap".into(),
                "/mnt/system/system/lib64".into(),
                "/mnt/system_ext/lib64".into(),
                "/system/lib64".into(),
            ],
            oneshot: false,
            ready_property: Some(HARDWARE_DIRECTORY_READY.into()),
            ready_service: None,
            registers: Vec::new(),
            ready_hardware_service: None,
            when: None,
            user: Some("system".into()),
            groups: vec!["system".into(), "readproc".into()],
            capabilities: Vec::new(),
        };
        start(&mut out, Started::from(directory_service));

        // MediaTek's keymaster talks to the TEE through tee-supplicant,
        // which Android's init starts only after the tee nodes appear. In a
        // recovery those nodes are already there once init has run, so start
        // it here as root before keymaster needs it.
        let tee_supplicant = skyward_config::Service {
            path: "/vendor/bin/tee-supplicant".into(),
            args: Vec::new(),
            libraries: vec!["/vendor/lib64".into(), "/system/lib64".into()],
            oneshot: false,
            ready_property: None,
            ready_service: None,
            registers: Vec::new(),
            ready_hardware_service: None,
            when: None,
            user: None,
            groups: Vec::new(),
            capabilities: Vec::new(),
        };
        start(&mut out, Started::from(tee_supplicant));
    }

    let keys_program = behind(phone, "the key service", &keys, |file| {
        (file.contains("keymint") || file.contains("keymaster")) && !file.contains("strongbox")
    })?;
    let with_keys = |d: &Described| d.instance == INSTANCE && KEY_PACKAGES.contains(&d.package.as_str());
    let mut key_started = started(phone, keys_program, ready(keys.clone(), keys_kind), besides(phone, keys_program, &keys, with_keys));
    // In a recovery the TEE nodes are owned by root, not by the accounts
    // the installed system's init uses. Run the key HAL as root so it can
    // open them; a recovery gives this program no other privilege.
    key_started.service.user = None;
    key_started.service.groups.clear();
    start(&mut out, key_started);

    let alone = |_: &Described| false;
    let program = behind(phone, "the credential service", &credentials, |file| file.contains("gatekeeper"))?;
    let registers = besides(phone, program, &credentials, alone);
    start(&mut out, started(phone, program, ready(credentials, credentials_kind), registers));

    if described(phone, Kind::Aidl, WEAVER).is_some() {
        out.extend(weaver(phone)?);
    }

    let program = behind(phone, "the boot control", &boot, |file| file.starts_with(BOOT.0))?;
    let registers = besides(phone, program, &boot, alone);
    start(&mut out, started(phone, program, ready(boot, boot_kind), registers));
    Ok(out)
}
'''
    text = text[:start] + new_steps + text[end:]
    pse.write_text(text)

    # Vendor HALs must load their own libraries before the recovery
    # ramdisk's copies. MTK's keymaster mitee needs the vendor
    # libkeymaster_portable.so (a different ABI from the one in ramdisk's
    # /system/lib64) or it exits with status 255. Put vendor/odm first and
    # keep /system/lib64 only as a fallback for the bionic base libraries.
    old = 'const VENDOR_LIBRARIES: [&str; 3] = ["/system/lib64", "/vendor/lib64", "/vendor/lib64/hw"];'
    new = 'const VENDOR_LIBRARIES: [&str; 3] = ["/vendor/lib64", "/vendor/lib64/hw", "/system/lib64"];'
    if old not in text:
        raise SystemExit(f"{pse}: VENDOR_LIBRARIES not found")
    text = text.replace(old, new, 1)
    old = 'const ODM_LIBRARIES: [&str; 4] = ["/system/lib64", "/vendor/lib64", "/vendor/lib64/hw", "/odm/lib64"];'
    new = 'const ODM_LIBRARIES: [&str; 4] = ["/odm/lib64", "/vendor/lib64", "/vendor/lib64/hw", "/system/lib64"];'
    if old not in text:
        raise SystemExit(f"{pse}: ODM_LIBRARIES not found")
    text = text.replace(old, new, 1)
    pse.write_text(text)

    # MTK/HyperOS keeps the metadata encryption key in the directory its
    # fstab names, but leaves the `metadata_encryption` flag out of that
    # fstab. Without the flag Skyward reads the encrypted partition itself
    # as f2fs and the mount fails. Where the directory holds a key, the
    # partition is encrypted whole with AES-256-XTS and has to be mapped
    # through the key service first, just as on phones that say so.
    enc = args.skyward / "crates/skyward-crypto/src/encryption.rs"
    text = enc.read_text()
    old = """    for entry in entries {
        if let Some(encryption) = Encryption::of(entry)? {
            return Ok(Some((entry, encryption)));
        }
    }
    Ok(None)"""
    new = """    for entry in entries {
        if let Some(encryption) = Encryption::of(entry)? {
            return Ok(Some((entry, encryption)));
        }
    }
    for entry in entries {
        let Some(dir) = entry.extra("keydirectory") else { continue };
        if Path::new(dir).join(KEY_DIR).join("encrypted_key").is_file() {
            return Ok(Some((entry, Encryption { cipher: "aes-xts-plain64".into(), wrapped: false })));
        }
    }
    Ok(None)"""
    if old not in text:
        raise SystemExit(f"{enc}: whole not found")
    enc.write_text(text.replace(old, new, 1))

    # This phone keeps what its users' secrets are bound to elsewhere, so
    # there is no directory of blobs to read. The users whose own files
    # stay closed are then left closed, rather than the whole command
    # failing on a directory that is not there.
    #
    # It also keeps each user's own keys wrapped by the secure world, in
    # the same place as the keys of the files that belong to no one user.
    # Those open with the key service, as those do, and the user's files
    # open with them.
    dr = args.skyward / "crates/skyward-crypto/src/data.rs"
    text = dr.read_text()
    old = """    for user in open_users(service)? {
        let protector = protector(user)?;"""
    new = """    let mode = std::fs::read_to_string(FILE_MODE).with_context(|| format!("read {FILE_MODE}"))?;
    let wrapped = crate::fscrypt::hardware_wrapped(mode.trim());
    for user in open_users(service)? {
        let current = Path::new(USER_KEYS).join("ce").join(user.to_string()).join("current");
        let dir = match current.join("keymaster_key_blob").is_file() {
            true => current,
            false => Path::new(USER_KEYS).join("ce").join(user.to_string()),
        };
        if dir.join("keymaster_key_blob").is_file() {
            match hardware_key(service, &dir, wrapped) {
                Ok(raw) => {
                    crate::fscrypt::add_key(Path::new(MOUNT), &raw, wrapped)?;
                    if user == OWNER && Path::new(SHARED_STORAGE).join(OWNER.to_string()).is_dir() {
                        show_owner_storage()?;
                    }
                    continue;
                }
                Err(e) => eprintln!("the key of user {user} did not open: {e:#}"),
            }
        }
        if !Path::new(PROTECTORS).join(user.to_string()).join(BLOBS).exists() {
            continue;
        }
        let protector = protector(user)?;"""
    if old in text:
        text = text.replace(old, new, 1)
    dr.write_text(text)

    # A recovery has no service directory for the newer kind of service:
    # only the directory for hardware services runs. Asking the newer
    # directory whether it describes a service therefore fails outright, and
    # the older kind is never tried. Ask it best-effort, so a phone whose
    # boot control and credential service are the older kind are reached.
    for rel in ["crates/skyward-vab/src/boot.rs", "crates/skyward-crypto/src/gatekeeper.rs"]:
        path = args.skyward / rel
        text = path.read_text()
        old = "if service::declared(binder, SERVICE)? {"
        new = "if service::declared(binder, SERVICE).unwrap_or(false) {"
        if old in text:
            text = text.replace(old, new, 1)
        path.write_text(text)

    # This phone's persist keeps no time offset of its own, so the RTC's
    # count alone tells the time.
    ck = args.skyward / "crates/skyward-sys/src/clock.rs"
    text = ck.read_text()
    old = """    let offset_ms = offset(&read?)?;"""
    new = """    // A phone whose persist keeps no offset of its own has the RTC's
    // count alone to tell the time.
    let offset_ms = match read {
        Ok(bytes) if !bytes.is_empty() => offset(&bytes)?,
        _ => 0,
    };"""
    if old in text:
        text = text.replace(old, new, 1)
    ck.write_text(text)

    # MTK/HyperOS marks its FBE key directories with a "stretching" file
    # whose contents are just "nopassword" rather than a real scrypt
    # stretching record. Skyward refuses any key directory that has the
    # file, which would stop the data key being read before the key service
    # is even asked. Read such a key as the ordinary layout instead.
    ks = args.skyward / "crates/skyward-crypto/src/keystore.rs"
    text = ks.read_text()
    old = """        if dir.join(FN_STRETCHING).exists() {
            bail!("{} was written by an Android too old for Skyward to read", dir.display());
        }"""
    if old not in text:
        raise SystemExit(f"{ks}: stretching check not found")
    text = text.replace(old, "", 1)
    ks.write_text(text)

    # MTK/MediaTek HALs (keymaster mitee, hwservicemanager) ask for
    # /system/bin/linker64, which the recovery ramdisk already carries, not
    # the bootstrap linker inside com.android.runtime. That APEX is absent
    # here, so do not let the missing loader abort the whole hardware
    # directory preparation - the rest of it (hwbinder node, the HIDL
    # manifest, hwservicemanager.disabled=false) is what keymaster needs.
    sd = args.skyward / "crates/skyward/src/secure.rs"
    text = sd.read_text()
    old = """    let from = bundle(RUNTIME_BUNDLE)?
        .map(|at| at.join(BUNDLE_LOADER))
        .filter(|p| p.is_file())
        .with_context(|| format!("the installed system carries no {RUNTIME_BUNDLE}, which holds the loader its own programs ask for"))?;
    let dir = loader.parent().expect("the loader is in a directory");
    fs::create_dir_all(dir).with_context(|| format!("make {}", dir.display()))?;
    // Made under the recovery's own umask the folder is root's alone, and
    // the programs that ask for this loader run as the users their init
    // scripts name: as the system's own folder is, it is open to all.
    fs::set_permissions(dir, std::os::unix::fs::PermissionsExt::from_mode(0o755))
        .with_context(|| format!("open {} to every user", dir.display()))?;
    if loader.exists() {
        fs::remove_file(loader).with_context(|| format!("take away {}", loader.display()))?;
    }
    std::os::unix::fs::symlink(&from, loader).with_context(|| format!("point {} at {}", loader.display(), from.display()))?;"""
    new = """    let bootstrap = bundle(RUNTIME_BUNDLE).ok().flatten()
        .map(|at| at.join(BUNDLE_LOADER))
        .filter(|p| p.is_file());
    if let Some(from) = bootstrap {
        let dir = loader.parent().expect("the loader is in a directory");
        fs::create_dir_all(dir).with_context(|| format!("make {}", dir.display()))?;
        fs::set_permissions(dir, std::os::unix::fs::PermissionsExt::from_mode(0o755))
            .with_context(|| format!("open {} to every user", dir.display()))?;
        if loader.exists() {
            fs::remove_file(loader).with_context(|| format!("take away {}", loader.display()))?;
        }
        std::os::unix::fs::symlink(&from, loader).with_context(|| format!("point {} at {}", loader.display(), from.display()))?;
    }"""
    if old not in text:
        raise SystemExit(f"{sd}: bootstrap loader block not found")
    sd.write_text(text.replace(old, new, 1))

    # ---- Full HIDL Keymaster 4.0 support, adapted from the skyward-d1x
    # port (a real MediaTek Dimensity device). Copy in the two self-contained
    # files: the HIDL wire helpers and the keymaster 4.0 client.
    here = Path(__file__).resolve().parent
    d1x = here / "d1x"
    hidl_dst = d1x / "crates_skyward-binder_src_hidl.rs"
    keym_dst = d1x / "crates_skyward-crypto_src_keymaster4.rs"
    if not (hidl_dst.is_file() and keym_dst.is_file()):
        # The reference files come from the skyward-d1x port of a real MTK
        # Dimensity phone. Fetch them from a pinned commit when they are not
        # vendored next to this script.
        import subprocess
        import tempfile
        import tarfile
        import os
        commit = "a5b840b462efbefed101089e456ef6a6f2f72c0d"
        url = f"https://codeload.github.com/mcajun87/skyward-d1x/tar.gz/{commit}"
        with tempfile.TemporaryDirectory() as td:
            tgz = os.path.join(td, "d1x.tgz")
            subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", tgz, url], check=True)
            with tarfile.open(tgz, "r:gz") as tf:
                root = tf.getnames()[0].split("/")[0]
                wanted = {
                    f"{root}/crates/skyward-binder/src/hidl.rs": hidl_dst,
                    f"{root}/crates/skyward-crypto/src/keymaster4.rs": keym_dst,
                }
                d1x.mkdir(parents=True, exist_ok=True)
                for member, dest in wanted.items():
                    data = tf.extractfile(member).read()
                    dest.write_bytes(data)
    (args.skyward / "crates/skyward-binder/src/hidl.rs").write_bytes(hidl_dst.read_bytes())
    (args.skyward / "crates/skyward-crypto/src/keymaster4.rs").write_bytes(keym_dst.read_bytes())

    # The phone's own key storage opens a stored key with only the tag
    # length, the binding and the nonce. Naming the key's making parameters
    # here makes the MTK secure world refuse the blob.
    k4 = args.skyward / "crates/skyward-crypto/src/keymaster4.rs"
    text = k4.read_text()

    # Keymaster 4.0 numbers its tags by type and index: the type sits in
    # the top nibble and the index in the low bits (types.hal). The port
    # carried the numbers of an older revision of the interface, so the
    # secure world did not recognise the parameters at all and refused
    # every blob as invalid.
    tag_numbers = {
        "TAG_PURPOSE": "0x2000_0001",
        "TAG_ALGORITHM": "0x1000_0002",
        "TAG_KEY_SIZE": "0x3000_0003",
        "TAG_BLOCK_MODE": "0x2000_0004",
        "TAG_PADDING": "0x2000_0006",
        "TAG_MAC_LENGTH": "0x3000_03EB",
        "TAG_NO_AUTH_REQUIRED": "0x7000_01F7u32 as i32",
        "TAG_APPLICATION_ID": "0x9000_0259u32 as i32",
        "TAG_NONCE": "0x9000_03E9u32 as i32",
    }
    for name, number in tag_numbers.items():
        pattern = f"const {name}: i32 = "
        start = text.find(pattern)
        if start < 0:
            if f"const {name}: i32 = {number};" not in text:
                raise SystemExit(f"{k4}: {name} not found")
            continue
        end = text.index(";", start) + 1
        text = text[:start] + f"const {name}: i32 = {number};" + text[end:]
    if "const TAG_MIN_MAC_LENGTH" not in text:
        text = text.replace(
            "const TAG_MAC_LENGTH: i32 = 0x3000_03EB;",
            "const TAG_MAC_LENGTH: i32 = 0x3000_03EB;\nconst TAG_MIN_MAC_LENGTH: i32 = 0x3000_0008;",
            1,
        )
    if "const TAG_CALLER_NONCE" not in text:
        text = text.replace(
            "const TAG_MIN_MAC_LENGTH: i32 = 0x3000_0008;",
            "const TAG_MIN_MAC_LENGTH: i32 = 0x3000_0008;\nconst TAG_CALLER_NONCE: i32 = 0x7000_0007;",
            1,
        )

    old = """    let mut params = vec![
        Param::enum_value(TAG_ALGORITHM, ALGORITHM_AES),
        Param::integer(TAG_KEY_SIZE, 256),
        Param::enum_value(TAG_BLOCK_MODE, BLOCK_MODE_GCM),
        Param::enum_value(TAG_PADDING, PADDING_NONE),
        Param::integer(TAG_MAC_LENGTH, 128),
        Param::blob(TAG_NONCE, nonce),
    ];
    if !app_id.is_empty() {
        params.push(Param::blob(TAG_APPLICATION_ID, app_id));
    }
    params"""
    new = """    let mut params = vec![
        Param::enum_value(TAG_BLOCK_MODE, BLOCK_MODE_GCM),
        Param::enum_value(TAG_PADDING, PADDING_NONE),
        Param::integer(TAG_MAC_LENGTH, 128),
    ];
    if !app_id.is_empty() {
        params.push(Param::blob(TAG_APPLICATION_ID, app_id));
    }
    params.push(Param::blob(TAG_NONCE, nonce));
    params"""
    if old in text:
        text = text.replace(old, new, 1)
    elif """    let mut params = vec![Param::integer(TAG_MAC_LENGTH, 128)];
    if !app_id.is_empty() {
        params.push(Param::blob(TAG_APPLICATION_ID, app_id));
    }
    params.push(Param::blob(TAG_NONCE, nonce));
    params""" in text:
        text = text.replace("""    let mut params = vec![Param::integer(TAG_MAC_LENGTH, 128)];
    if !app_id.is_empty() {
        params.push(Param::blob(TAG_APPLICATION_ID, app_id));
    }
    params.push(Param::blob(TAG_NONCE, nonce));
    params""", new, 1)
    else:
        raise SystemExit(f"{k4}: begin params not found")
    old = """        let seed = read.vector().context("read the HMAC seed")?.to_vec();
        let nonce = read.vector().context("read the HMAC nonce")?.to_vec();"""
    new = """        let field = read.pointed().context("read the HMAC parameters")?.to_vec();
        let seed = if field.len() >= 12 {
            let at = u64::from_le_bytes(field[0..8].try_into().expect("eight bytes"));
            let count = u32::from_le_bytes(field[8..12].try_into().expect("four bytes")) as usize;
            if at != 0 && count > 0 {
                unsafe { std::slice::from_raw_parts(at as *const u8, count) }.to_vec()
            } else {
                Vec::new()
            }
        } else {
            Vec::new()
        };
        let nonce = if field.len() >= 48 { field[16..48].to_vec() } else { vec![0u8; 32] };
        let _child = read.pointed().ok();"""
    if old in text:
        text = text.replace(old, new, 1)
    elif 'read.pointed().context("read the HMAC parameters")' not in text:
        raise SystemExit(f"{k4}: HMAC fields not found")
    old = """        let mut call = Message::call(HARDWARE_SERVICE);
        call.hmac_parameters(&[(seed, nonce)]);
        let reply = self
            .device
            .transact(COMPUTE_SHARED_HMAC, &call)
            .context("compute the shared HMAC")?;
        let mut read = Answer::new(reply.bytes());
        read.status().context("compute the shared HMAC")?;
        let error = read.i32().context("read whether the shared HMAC was computed")?;
        if error != 0 {
            bail!("the key service refused to compute the shared HMAC with its code {error}");
        }
        let _check = read.vector().context("read the shared HMAC check")?;"""
    if old in text:
        text = text.replace(old, "        let _ = (seed, nonce, COMPUTE_SHARED_HMAC);", 1)
    elif "let _ = (seed, nonce, COMPUTE_SHARED_HMAC);" not in text:
        raise SystemExit(f"{k4}: compute shared HMAC not found")

    # AOSP finishes the HMAC agreement here. The secure world on this phone
    # rejects our element layout with a driver error, and the agreement is not
    # needed to use a key that was written without a password, so send it but
    # never let its answer stop the decryption.
    shared = """        let mut call = Message::call(HARDWARE_SERVICE);
        call.hmac_parameters(&[(seed, nonce)]);
        match self.device.transact(COMPUTE_SHARED_HMAC, &call) {
            Ok(reply) => {
                let mut read = Answer::new(reply.bytes());
                let _ = read.status();
                match read.i32() {
                    Ok(0) => { let _ = read.vector(); }
                    Ok(error) => println!("shared HMAC was not computed: {error}"),
                    Err(e) => println!("shared HMAC reply could not be read: {e:#}"),
                }
            }
            Err(e) => println!("shared HMAC was not sent: {e:#}"),
        }"""
    text = text.replace("        let _ = (seed, nonce, COMPUTE_SHARED_HMAC);", shared, 1)
    if "let _ = (seed, nonce, COMPUTE_SHARED_HMAC);" in text:
        raise SystemExit(f"{k4}: compute shared HMAC was left disabled")

    # Keystore strips the eight bytes it puts in front of a hardware key before
    # it calls the key service, and upgrades a blob written by an older boot.
    # Going straight to `begin` with the file's bytes asks the secure world to
    # parse keystore's marker and is refused as an invalid blob.
    old = """        let handle = self.begin(key_blob, app_id, nonce, note)?;
        let mut out = self.update(handle, body)?;
        out.extend_from_slice(&self.finish(handle, &[])?);
        Ok(out)
    }
"""
    new = """        let stripped = key_blob.strip_prefix(b"pKMblob\\0").unwrap_or(key_blob);
        let mut handle = self.begin_with(stripped, app_id, nonce, note, false).ok();
        if handle.is_none() {
            if let Some(upgraded) = self.upgrade(stripped)? {
                handle = self.begin_with(&upgraded, app_id, nonce, note, false).ok();
            }
        }
        let handle = match handle {
            Some(handle) => handle,
            None => self.begin_with(key_blob, app_id, nonce, note, false)?,
        };
        // The phone's own key storage feeds the ciphertext to `update` and
        // closes the operation with `finish`. This secure world may close
        // the operation itself when the tag arrives, so what came back
        // from `update` is taken when there is any.
        match self.update(handle, body) {
            Ok(out) if !out.is_empty() => Ok(out),
            Ok(_) => self.finish(handle, &[]),
            Err(_) => self.finish(handle, body),
        }
    }

    /// The newer blob the key service returns when the stored one was
    /// written under older patch levels. Keystore does this on the phone;
    /// recovery has to do it for itself.
    fn upgrade(&self, key_blob: &[u8]) -> Result<Option<Vec<u8>>> {
        let mut call = Message::call(HARDWARE_SERVICE);
        call.bytes(key_blob);
        call.key_parameters(&[]);
        let reply = match self.device.transact(12, &call) {
            Ok(reply) => reply,
            Err(_) => return Ok(None),
        };
        let mut read = Answer::new(reply.bytes());
        if read.status().is_err() {
            return Ok(None);
        }
        Ok(match read.i32() {
            Ok(0) => read.vector().ok().map(|v| v.to_vec()).filter(|v| !v.is_empty()),
            _ => None,
        })
    }
"""
    if old not in text:
        raise SystemExit(f"{k4}: decrypt body not found")
    text = text.replace(old, new, 1)

    # The phone's own key storage opens a stored key with only the tag
    # length, the binding and the nonce. The tags that made the key are
    # named when it is made, and naming them again here is
    # what this phone's secure world refuses with INVALID_ARGUMENT.
    old = """fn params(app_id: &[u8], nonce: &[u8]) -> Vec<Param> {"""
    full_params = r'''fn full_params(app_id: &[u8], nonce: &[u8]) -> Vec<Param> {
    let mut params = vec![
        Param::enum_value(TAG_ALGORITHM, ALGORITHM_AES),
        Param::integer(TAG_KEY_SIZE, 256),
        Param::enum_value(TAG_BLOCK_MODE, BLOCK_MODE_GCM),
        Param::enum_value(TAG_PADDING, PADDING_NONE),
        Param::integer(TAG_MAC_LENGTH, 128),
        Param::integer(TAG_MIN_MAC_LENGTH, 128),
    ];
    if !app_id.is_empty() {
        params.push(Param::blob(TAG_APPLICATION_ID, app_id));
    }
    params.push(Param::blob(TAG_NONCE, nonce));
    params
}

fn params(app_id: &[u8], nonce: &[u8]) -> Vec<Param> {'''
    if old not in text:
        raise SystemExit(f"{k4}: params function not found")
    text = text.replace(old, full_params, 1)

    old = """        let params = params(app_id, nonce);
        let pairs: Vec<_> = params.into_iter().map(Param::into_pair).collect();
        call.key_parameters(&pairs);"""
    new = """        let params = if full { full_params(app_id, nonce) } else { params(app_id, nonce) };
        let pairs: Vec<_> = params.into_iter().map(Param::into_pair).collect();
        call.key_parameters(&pairs);"""
    if old not in text:
        raise SystemExit(f"{k4}: begin params line not found")
    text = text.replace(old, new, 1)
    text = text.replace("""    fn begin(
        &self,
        key_blob: &[u8],
        app_id: &[u8],
        nonce: &[u8],
        note: Option<&crate::token::Token>,
    ) -> Result<u64> {""", """    fn begin(
        &self,
        key_blob: &[u8],
        app_id: &[u8],
        nonce: &[u8],
        note: Option<&crate::token::Token>,
    ) -> Result<u64> {
        self.begin_with(key_blob, app_id, nonce, note, false)
    }

    fn begin_with(
        &self,
        key_blob: &[u8],
        app_id: &[u8],
        nonce: &[u8],
        note: Option<&crate::token::Token>,
        full: bool,
    ) -> Result<u64> {""", 1)
    if "fn begin_with(" not in text:
        raise SystemExit(f"{k4}: begin wrapper not inserted")
    start = text.index("    pub fn probe_upgrade(")
    end = text.index("    /// Whether the secure world will unwrap the key at all", start)
    upgrade_probe = '''    pub fn probe_upgrade(&self, key_blob: &[u8]) -> Result<String> {
        let mut shapes: Vec<(&str, &[u8])> = vec![("full", key_blob)];
        if let Some(rest) = key_blob.strip_prefix(b"pKMblob\\0") {
            shapes.push(("no-magic", rest));
            if rest.len() >= 8 {
                shapes.push(("strip16", &rest[8..]));
            }
        }
        let nonce = [0u8; 12];
        let pairs: Vec<_> = params(&[], &nonce).into_iter().map(Param::into_pair).collect();
        let mut said = String::new();
        for (name, shape) in shapes {
            let mut call = Message::call(HARDWARE_SERVICE);
            call.bytes(shape);
            call.key_parameters(&[]);
            match self.device.transact(12, &call) {
                Ok(reply) => {
                    let mut read = Answer::new(reply.bytes());
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => {
                            let blob = if error == 0 {
                                read.vector().map(|v| v.to_vec()).unwrap_or_default()
                            } else {
                                Vec::new()
                            };
                            said.push_str(&format!(
                                "upgrade {name} ({} bytes): error {error}, {} bytes back\\n",
                                shape.len(),
                                blob.len()
                            ));
                            if error == 0 && !blob.is_empty() {
                                let mut open = Message::call(HARDWARE_SERVICE);
                                open.i32(PURPOSE_DECRYPT);
                                open.bytes(&blob);
                                open.key_parameters(&pairs);
                                empty_auth_token(&mut open);
                                match self.device.transact(BEGIN, &open) {
                                    Ok(reply) => {
                                        let raw = reply.bytes();
                                        let head = raw
                                            .iter()
                                            .take(16)
                                            .map(|b| format!("{b:02x}"))
                                            .collect::<Vec<_>>()
                                            .join("");
                                        said.push_str(&format!(
                                            "  begin on upgraded blob: reply {} bytes {head}\\n",
                                            raw.len()
                                        ));
                                    }
                                    Err(e) => said.push_str(&format!(
                                        "  begin on upgraded blob: {e:#}\\n"
                                    )),
                                }
                            }
                        }
                        Err(e) => said.push_str(&format!("upgrade {name}: {e:#}\\n")),
                    }
                }
                Err(e) => said.push_str(&format!("upgrade {name}: {e:#}\\n")),
            }
        }
        Ok(said)
    }

'''
    text = text[:start] + upgrade_probe + text[end:]

    # Print what each candidate parameter set does, so a refusal caused by a
    # short authorization list can be told from a blob the TEE will not read.
    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    finish_probe = '''    pub fn probe_finish(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let nonce = [0x22u8; 12];
        let body = vec![0x33u8; 32];
        let mut said = String::new();
        for (name, mode) in [("current", 0), ("no-verify", 1), ("no-tokens", 2), ("input-only", 3), ("no-signature", 4)] {
            let pairs: Vec<_> = full_params(app_id, &nonce).into_iter().map(Param::into_pair).collect();
            let mut open = Message::call(HARDWARE_SERVICE);
            open.i32(PURPOSE_DECRYPT);
            open.bytes(key_blob);
            open.key_parameters(&pairs);
            empty_auth_token(&mut open);
            let reply = match self.device.transact(BEGIN, &open) {
                Ok(reply) => reply,
                Err(e) => { said.push_str(&format!("{name}: begin {e:#}\\n")); continue; }
            };
            let mut read = Answer::new(reply.bytes());
            let handle = match read.status().and_then(|()| read.i32()) {
                Ok(0) => {
                    let _ = read.pointed();
                    match read.u64() { Ok(handle) => handle, Err(e) => { said.push_str(&format!("{name}: handle {e:#}\\n")); continue; } }
                }
                Ok(error) => { said.push_str(&format!("{name}: begin error {error}\\n")); continue; }
                Err(e) => { said.push_str(&format!("{name}: begin reply {e:#}\\n")); continue; }
            };
            let mut call = Message::call(HARDWARE_SERVICE);
            call.u64(handle);
            match mode {
                1 => { call.bytes(&[]); call.bytes(&body); call.bytes(&[]); empty_auth_token(&mut call); }
                2 => { call.bytes(&[]); call.bytes(&body); call.bytes(&[]); }
                3 => { call.bytes(&body); }
                4 => { call.bytes(&[]); call.bytes(&body); empty_auth_token(&mut call); empty_verification_token(&mut call); }
                _ => { call.bytes(&[]); call.bytes(&body); call.bytes(&[]); empty_auth_token(&mut call); empty_verification_token(&mut call); }
            }
            match self.device.transact(FINISH, &call) {
                Ok(reply) => {
                    let mut rd = Answer::new(reply.bytes());
                    match rd.status().and_then(|()| rd.i32()) {
                        Ok(error) => said.push_str(&format!("{name}: finish error {error}, handle {handle:#x}\\n")),
                        Err(e) => said.push_str(&format!("{name}: finish reply {e:#}\\n")),
                    }
                }
                Err(e) => said.push_str(&format!("{name}: finish {e:#}, handle {handle:#x}\\n")),
            }
        }
        Ok(said)
    }

'''
    text = text[:start] + finish_probe + text[start:]

    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    update_probe = '''    pub fn probe_update(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let nonce = [0x22u8; 12];
        let body = vec![0x33u8; 16];
        let mut said = String::new();
        for (name, mode) in [
            ("current", 0), ("keyparams", 1), ("no-verify", 2),
            ("no-tokens", 3), ("input-only", 4),
        ] {
            let pairs: Vec<_> = full_params(app_id, &nonce).into_iter().map(Param::into_pair).collect();
            let mut open = Message::call(HARDWARE_SERVICE);
            open.i32(PURPOSE_DECRYPT);
            open.bytes(key_blob);
            open.key_parameters(&pairs);
            empty_auth_token(&mut open);
            let reply = match self.device.transact(BEGIN, &open) {
                Ok(reply) => reply,
                Err(e) => { said.push_str(&format!("{name}: begin {e:#}\\n")); continue; }
            };
            let mut read = Answer::new(reply.bytes());
            let handle = match read.status().and_then(|()| read.i32()) {
                Ok(0) => {
                    let _ = read.pointed();
                    match read.u64() { Ok(handle) => handle, Err(e) => { said.push_str(&format!("{name}: handle {e:#}\\n")); continue; } }
                }
                Ok(error) => { said.push_str(&format!("{name}: begin error {error}\\n")); continue; }
                Err(e) => { said.push_str(&format!("{name}: begin reply {e:#}\\n")); continue; }
            };
            let mut call = Message::call(HARDWARE_SERVICE);
            call.u64(handle);
            match mode {
                1 => { call.key_parameters(&[]); call.bytes(&body); empty_auth_token(&mut call); empty_verification_token(&mut call); }
                2 => { call.bytes(&[]); call.bytes(&body); empty_auth_token(&mut call); }
                3 => { call.bytes(&[]); call.bytes(&body); }
                _ => { call.bytes(&[]); call.bytes(&body); empty_auth_token(&mut call); empty_verification_token(&mut call); }
            }
            match self.device.transact(UPDATE, &call) {
                Ok(reply) => {
                    let mut read = Answer::new(reply.bytes());
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => said.push_str(&format!("{name}: update error {error}\\n")),
                        Err(e) => said.push_str(&format!("{name}: update reply {e:#}\\n")),
                    }
                }
                Err(e) => said.push_str(&format!("{name}: update {e:#}\\n")),
            }
            let _ = self.abort(handle);
        }
        Ok(said)
    }

'''
    text = text[:start] + update_probe + text[start:]
    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    buffer_probe = '''    pub fn probe_buffer_style(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let mut said = String::new();
        let nonce = [0x11u8; 12];
        let pairs: Vec<_> = params(app_id, &nonce).into_iter().map(Param::into_pair).collect();
        for (name, stripped) in [("full", false), ("stripped", true)] {
            let blob = if stripped { key_blob.strip_prefix(b"pKMblob\\0").unwrap_or(key_blob) } else { key_blob };
            let mut call = Message::call(HARDWARE_SERVICE);
            call.buffer(blob);
            call.buffer(app_id);
            call.buffer(&[]);
            match self.device.transact(GET_KEY_CHARACTERISTICS, &call) {
                Ok(reply) => {
                    let raw = reply.bytes();
                    let head = raw.iter().take(40).map(|b| format!("{b:02x}")).collect::<Vec<_>>().join("");
                    let mut read = Answer::new(raw);
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => said.push_str(&format!("{name} chars: error {error}, {} bytes {head}\\n", raw.len())),
                        Err(e) => said.push_str(&format!("{name} chars: reply {e:#}, {} bytes {head}\\n", raw.len())),
                    }
                }
                Err(e) => said.push_str(&format!("{name} chars: {e:#}\\n")),
            }
            let mut open = Message::call(HARDWARE_SERVICE);
            open.i32(PURPOSE_DECRYPT);
            open.buffer(blob);
            open.key_parameters(&pairs);
            empty_auth_token(&mut open);
            match self.device.transact(BEGIN, &open) {
                Ok(reply) => {
                    let raw = reply.bytes();
                    let head = raw.iter().take(48).map(|b| format!("{b:02x}")).collect::<Vec<_>>().join("");
                    let mut read = Answer::new(raw);
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => said.push_str(&format!("{name} begin: error {error}, {} bytes {head}\\n", raw.len())),
                        Err(e) => said.push_str(&format!("{name} begin: reply {e:#}, {} bytes {head}\\n", raw.len())),
                    }
                }
                Err(e) => said.push_str(&format!("{name} begin: {e:#}\\n")),
            }
        }
        Ok(said)
    }

'''
    text = text[:start] + buffer_probe + text[start:]
    # Ask the service to make a key of its own, then use that key all the
    # way through. A blob the secure world made itself tells a broken
    # transport apart from a blob it will not read.
    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    flow_probe = '''    pub fn probe_flow(&self, key_blob: &[u8], app_id: &[u8], nonce: &[u8], body: &[u8]) -> Result<String> {
        let blob = key_blob.strip_prefix(b"pKMblob\\0").unwrap_or(key_blob);
        let pairs: Vec<_> = params(app_id, nonce).into_iter().map(Param::into_pair).collect();
        let mut said = String::new();
        for mode in 0..4usize {
            let mut open = Message::call(HARDWARE_SERVICE);
            open.i32(PURPOSE_DECRYPT);
            open.bytes(blob);
            open.key_parameters(&pairs);
            empty_auth_token(&mut open);
            let reply = match self.device.transact(BEGIN, &open) {
                Ok(reply) => reply,
                Err(e) => { said.push_str(&format!("mode {mode}: begin {e:#}")); said.push(10 as char); continue; }
            };
            let raw = reply.bytes().to_vec();
            let mut read = Answer::new(&raw);
            let error = match read.status().and_then(|()| read.i32()) {
                Ok(error) => error,
                Err(e) => { said.push_str(&format!("mode {mode}: reply {e:#}")); said.push(10 as char); continue; }
            };
            if error != 0 {
                said.push_str(&format!("mode {mode}: begin error {error}")); said.push(10 as char); continue;
            }
            let mut read = Answer::new(&raw);
            let _ = read.status();
            let _ = read.i32();
            let _ = read.vector();
            let handle = match read.u64() {
                Ok(handle) => handle,
                Err(e) => { said.push_str(&format!("mode {mode}: handle {e:#}")); said.push(10 as char); continue; }
            };
            said.push_str(&format!("mode {mode}: handle {handle:#x}")); said.push(10 as char);
            let split = body.len().saturating_sub(16);
            let (update_input, finish_input): (&[u8], &[u8]) = match mode {
                2 => (&body[..split], &body[split..]),
                3 => (&body[..0], body),
                _ => (body, &body[..0]),
            };
            if mode != 1 {
                let mut call = Message::call(HARDWARE_SERVICE);
                call.u64(handle);
                call.bytes(&[]);
                call.bytes(update_input);
                empty_auth_token(&mut call);
                empty_verification_token(&mut call);
                match self.device.transact(UPDATE, &call) {
                    Ok(reply) => {
                        let raw = reply.bytes().to_vec();
                        let mut read = Answer::new(&raw);
                        match read.status().and_then(|()| read.i32()) {
                            Ok(error) => {
                                let _ = read.u32();
                                let _ = read.vector();
                                let out = match read.vector() { Ok(v) => v.to_vec(), Err(_) => Vec::new() };
                                let hex: String = out.iter().map(|b| format!("{b:02x}")).collect();
                                said.push_str(&format!("  update error {error}, {} bytes out: {hex}", out.len()));
                                said.push(10 as char);
                            }
                            Err(e) => { said.push_str(&format!("  update reply {e:#}")); said.push(10 as char); }
                        }
                    }
                    Err(e) => { said.push_str(&format!("  update {e:#}")); said.push(10 as char); }
                }
            }
            let mut call = Message::call(HARDWARE_SERVICE);
            call.u64(handle);
            call.bytes(&[]);
            call.bytes(finish_input);
            call.bytes(&[]);
            empty_auth_token(&mut call);
            empty_verification_token(&mut call);
            match self.device.transact(FINISH, &call) {
                Ok(reply) => {
                    let raw = reply.bytes().to_vec();
                    let mut read = Answer::new(&raw);
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => {
                            let _ = read.vector();
                            let out = match read.vector() { Ok(v) => v.to_vec(), Err(_) => Vec::new() };
                            let hex: String = out.iter().map(|b| format!("{b:02x}")).collect();
                            said.push_str(&format!("  finish error {error}, {} bytes out: {hex}", out.len()));
                            said.push(10 as char);
                        }
                        Err(e) => { said.push_str(&format!("  finish reply {e:#}")); said.push(10 as char); }
                    }
                }
                Err(e) => { said.push_str(&format!("  finish {e:#}")); said.push(10 as char); }
            }
            let _ = self.abort(handle);
        }
        Ok(said)
    }

'''
    text = text[:start] + flow_probe + text[start:]

    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    generated_probe = '''    pub fn probe_generated(&self) -> Result<String> {
        let spec = vec![
            Param::enum_value(TAG_ALGORITHM, ALGORITHM_AES).into_pair(),
            Param::integer(TAG_KEY_SIZE, 256).into_pair(),
            Param::enum_value(TAG_PURPOSE, PURPOSE_ENCRYPT).into_pair(),
            Param::enum_value(TAG_PURPOSE, PURPOSE_DECRYPT).into_pair(),
            Param::enum_value(TAG_BLOCK_MODE, BLOCK_MODE_GCM).into_pair(),
            Param::enum_value(TAG_PADDING, PADDING_NONE).into_pair(),
            Param::integer(TAG_MAC_LENGTH, 128).into_pair(),
            Param::integer(TAG_MIN_MAC_LENGTH, 128).into_pair(),
            Param::integer(TAG_NO_AUTH_REQUIRED, 1).into_pair(),
        ];
        let mut call = Message::call(HARDWARE_SERVICE);
        call.key_parameters(&spec);
        let reply = self.device.transact(6, &call).context("make a test key")?;
        let raw = reply.bytes().to_vec();
        let mut read = Answer::new(&raw);
        read.status().context("make a test key")?;
        let error = read.i32().context("read whether the test key was made")?;
        if error != 0 {
            return Ok(format!("generate error {error}, {} bytes", raw.len()));
        }
        let blob = read.vector().context("read the test key's blob")?.to_vec();
        let _software = read.vector().ok();
        let _hardware = read.vector().ok();
        let hex: String = blob.iter().map(|b| format!("{b:02x}")).collect();
        let mut said = format!("generated {} bytes: {hex}\\n", blob.len());

        let mut call = Message::call(HARDWARE_SERVICE);
        call.bytes(&blob);
        call.bytes(&[]);
        call.bytes(&[]);
        match self.device.transact(GET_KEY_CHARACTERISTICS, &call) {
            Ok(reply) => {
                let raw = reply.bytes();
                let mut read = Answer::new(raw);
                match read.status().and_then(|()| read.i32()) {
                    Ok(error) => said.push_str(&format!("characteristics of generated blob: error {error}\\n")),
                    Err(e) => said.push_str(&format!("characteristics of generated blob: {e:#}\\n")),
                }
            }
            Err(e) => said.push_str(&format!("characteristics of generated blob: {e:#}\\n")),
        }

        let nonce = [0x42u8; 12];
        let pairs: Vec<_> = params(&[], &nonce).into_iter().map(Param::into_pair).collect();
        let mut open = Message::call(HARDWARE_SERVICE);
        open.i32(PURPOSE_DECRYPT);
        open.bytes(&blob);
        open.key_parameters(&pairs);
        empty_auth_token(&mut open);
        match self.device.transact(BEGIN, &open) {
            Ok(reply) => {
                let raw = reply.bytes().to_vec();
                let hex: String = raw.iter().map(|b| format!("{b:02x}")).collect();
                let mut read = Answer::new(&raw);
                let error = read.status().and_then(|()| read.i32()).unwrap_or(-1000);
                said.push_str(&format!("begin on generated blob: error {error}, {} bytes {hex}\\n", raw.len()));
                if error == 0 {
                    let mut read = Answer::new(&raw);
                    let _ = read.status();
                    let _ = read.i32();
                    let _ = read.vector();
                    match read.u64() {
                        Ok(handle) => {
                            said.push_str(&format!("handle {handle:#x}\\n"));
                            let mut call = Message::call(HARDWARE_SERVICE);
                            call.u64(handle);
                            call.bytes(&[]);
                            call.bytes(&[0x33u8; 16]);
                            empty_auth_token(&mut call);
                            empty_verification_token(&mut call);
                            match self.device.transact(UPDATE, &call) {
                                Ok(reply) => {
                                    let mut read = Answer::new(reply.bytes());
                                    match read.status().and_then(|()| read.i32()) {
                                        Ok(error) => said.push_str(&format!("update error {error}\\n")),
                                        Err(e) => said.push_str(&format!("update reply {e:#}\\n")),
                                    }
                                }
                                Err(e) => said.push_str(&format!("update {e:#}\\n")),
                            }
                        }
                        Err(e) => said.push_str(&format!("handle could not be read: {e:#}\\n")),
                    }
                }
            }
            Err(e) => said.push_str(&format!("begin on generated blob: {e:#}\\n")),
        }
        Ok(said)
    }

'''
    text = text[:start] + generated_probe + text[start:]

    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    handle_probe = '''    pub fn probe_handle(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let nonce = [0x22u8; 12];
        let blob = key_blob.strip_prefix(b"pKMblob\\0").unwrap_or(key_blob);
        let pairs: Vec<_> = params(app_id, &nonce).into_iter().map(Param::into_pair).collect();
        let mut said = String::new();
        let mut open = Message::call(HARDWARE_SERVICE);
        open.i32(PURPOSE_DECRYPT);
        open.bytes(blob);
        open.key_parameters(&pairs);
        empty_auth_token(&mut open);
        let reply = match self.device.transact(BEGIN, &open) {
            Ok(reply) => reply,
            Err(e) => { said.push_str(&format!("begin {e:#}\\n")); return Ok(said); }
        };
        let raw = reply.bytes().to_vec();
        let mut head = Answer::new(&raw);
        let error = head.status().and_then(|()| head.i32()).unwrap_or(-1000);
        said.push_str(&format!("begin error {error}, {} bytes\\n", raw.len()));
        let hex: String = raw.iter().map(|b| format!("{b:02x}")).collect();
        said.push_str(&format!("reply {hex}\\n"));
        let mut off = 0usize;
        while off + 8 <= raw.len() {
            let candidate = u64::from_le_bytes(raw[off..off + 8].try_into().expect("eight bytes"));
            let mut call = Message::call(HARDWARE_SERVICE);
            call.u64(candidate);
            call.bytes(&[]);
            call.bytes(&[0x44u8; 16]);
            empty_auth_token(&mut call);
            empty_verification_token(&mut call);
            match self.device.transact(UPDATE, &call) {
                Ok(reply) => {
                    let mut read = Answer::new(reply.bytes());
                    match read.status().and_then(|()| read.i32()) {
                        Ok(e) => said.push_str(&format!("off {off} ({candidate:#x}): update error {e}\\n")),
                        Err(e) => said.push_str(&format!("off {off} ({candidate:#x}): update reply {e:#}\\n")),
                    }
                }
                Err(e) => said.push_str(&format!("off {off} ({candidate:#x}): update {e:#}\\n")),
            }
            let _ = self.abort(candidate);
            off += 8;
        }
        Ok(said)
    }

'''
    text = text[:start] + handle_probe + text[start:]

    # The secure world answers -38 to the nine-parameter list and -33 to the
    # three-parameter list. Try the sets between them and report which one
    # actually yields an operation handle that `update` accepts.
    start = text.index("    /// Ask for the key's authorizations with each candidate application id")
    matrix_probe = '''    pub fn probe_param_matrix(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let nonce = [0x11u8; 12];
        let blob = key_blob.strip_prefix(b"pKMblob\\0").unwrap_or(key_blob);
        let mut said = String::new();
        for kind in 0..8usize {
            let mut v = Vec::new();
            if kind != 0 && kind != 7 {
                v.push(Param::enum_value(TAG_BLOCK_MODE, BLOCK_MODE_GCM));
                v.push(Param::enum_value(TAG_PADDING, PADDING_NONE));
            }
            v.push(Param::integer(TAG_MAC_LENGTH, 128));
            if !app_id.is_empty() && kind != 6 {
                v.push(Param::blob(TAG_APPLICATION_ID, app_id));
            }
            v.push(Param::blob(TAG_NONCE, &nonce));
            match kind {
                2 => { v.push(Param::enum_value(TAG_ALGORITHM, ALGORITHM_AES)); v.push(Param::integer(TAG_KEY_SIZE, 256)); }
                3 => { v.push(Param::integer(TAG_NO_AUTH_REQUIRED, 1)); }
                4 => { v.push(Param::integer(TAG_CALLER_NONCE, 1)); }
                5 => { v.push(Param::enum_value(TAG_PURPOSE, PURPOSE_DECRYPT)); }
                7 => { v.push(Param::integer(TAG_NO_AUTH_REQUIRED, 1)); }
                _ => {}
            }
            let pairs: Vec<_> = v.into_iter().map(Param::into_pair).collect();
            let mut open = Message::call(HARDWARE_SERVICE);
            open.i32(PURPOSE_DECRYPT);
            open.bytes(blob);
            open.key_parameters(&pairs);
            empty_auth_token(&mut open);
            let reply = match self.device.transact(BEGIN, &open) {
                Ok(reply) => reply,
                Err(e) => { said.push_str(&format!("kind {kind}: begin {e:#}")); said.push(10 as char); continue; }
            };
            let raw = reply.bytes().to_vec();
            let mut read = Answer::new(&raw);
            let error = match read.status().and_then(|()| read.i32()) {
                Ok(error) => error,
                Err(e) => { said.push_str(&format!("kind {kind}: reply {e:#}")); said.push(10 as char); continue; }
            };
            let mut line = format!("kind {kind}: begin {error}, reply {} bytes", raw.len());
            if error == 0 {
                let mut read = Answer::new(&raw);
                let _ = read.status();
                let _ = read.i32();
                let _ = read.vector();
                match read.u64() {
                    Ok(handle) => {
                        line.push_str(&format!(" | handle {handle:#x}"));
                        let mut call = Message::call(HARDWARE_SERVICE);
                        call.u64(handle);
                        call.bytes(&[]);
                        call.bytes(&[0x44u8; 16]);
                        empty_auth_token(&mut call);
                        empty_verification_token(&mut call);
                        match self.device.transact(UPDATE, &call) {
                            Ok(reply) => {
                                let mut read = Answer::new(reply.bytes());
                                match read.status().and_then(|()| read.i32()) {
                                    Ok(e) => line.push_str(&format!(" | update {e}")),
                                    Err(e) => line.push_str(&format!(" | update reply {e:#}")),
                                }
                            }
                            Err(e) => line.push_str(&format!(" | update {e:#}")),
                        }
                        let _ = self.abort(handle);
                    }
                    Err(e) => line.push_str(&format!(" | handle {e:#}")),
                }
            }
            said.push_str(&line);
            said.push(10 as char);
        }
        Ok(said)
    }

'''
    text = text[:start] + matrix_probe + text[start:]
    param_probe = '''    pub fn probe_param_sets(&self, key_blob: &[u8], app_id: &[u8]) -> Result<String> {
        let nonce = [0x11u8; 12];
        let mut said = String::new();
        for (name, params) in [
            ("minimal", params(app_id, &nonce)),
            ("full", full_params(app_id, &nonce)),
        ] {
            let pairs: Vec<_> = params.into_iter().map(Param::into_pair).collect();
            let mut call = Message::call(HARDWARE_SERVICE);
            call.i32(PURPOSE_DECRYPT);
            call.bytes(key_blob);
            call.key_parameters(&pairs);
            empty_auth_token(&mut call);
            match self.device.transact(BEGIN, &call) {
                Ok(reply) => {
                    let raw = reply.bytes();
                    let head = raw.iter().take(96).map(|b| format!("{b:02x}")).collect::<Vec<_>>().join("");
                    let mut read = Answer::new(raw);
                    match read.status().and_then(|()| read.i32()) {
                        Ok(error) => {
                            said.push_str(&format!("{name}: error {error}, reply {} bytes {head}\\n", raw.len()));
                            if error == 0 {
                                match read.pointed() {
                                    Ok(params) => match read.u64() {
                                        Ok(handle) => {
                                            said.push_str(&format!("  outParams {} bytes, handle {handle:#x}, abort {:?}\\n", params.len(), self.abort(handle)));
                                        }
                                        Err(e) => said.push_str(&format!("  handle {e:#}\\n")),
                                    },
                                    Err(e) => said.push_str(&format!("  outParams {e:#}\\n")),
                                }
                            }
                        }
                        Err(e) => said.push_str(&format!("{name}: {e:#}\\n")),
                    }
                }
                Err(e) => said.push_str(&format!("{name}: {e:#}\\n")),
            }
        }
        Ok(said)
    }

'''
    text = text[:start] + param_probe + text[start:]

    # A reply carries a top-level vec as the frame and data pair a request
    # uses, so `vector()` reads both of them. Reading only the frame left
    # the operation handle read from the data object's own header.
    old = """fn empty_verification_token(p: &mut Message) {
    let mut head = Vec::new();
    let mut field = Message::default();
    field.u64(0); // challenge
    field.u64(0); // timestamp
    field.i32(0); // security level
    field.u32(0); // padding before the 8-byte aligned vec
    head.extend_from_slice(skyward_binder::parcel::Payload::values(&field));
    p.struct_with_tail_vec(&head, &[], 24); // mac at offset 24
}"""
    new = """fn empty_verification_token(p: &mut Message) {
    let mut head = Vec::new();
    let mut field = Message::default();
    field.u64(0); // challenge
    field.u64(0); // timestamp
    field.u64(0); // parametersVerified: an empty vec at offset 16
    field.u64(0); // its count and ownership word
    field.u32(0); // security level at offset 32
    field.u32(0); // padding before the mac
    field.u64(0); // padding of the mac's frame
    head.extend_from_slice(skyward_binder::parcel::Payload::values(&field));
    p.struct_with_two_tail_vecs(&head, &[], 16, &[], 40);
}"""
    if old not in text:
        raise SystemExit(f"{k4}: verification token not found")
    text = text.replace(old, new, 1)
    k4.write_text(text)

    # A `HmacSharingParameters` is a seed vector followed by a fixed
    # 32-byte nonce, so each element is 48 bytes on the wire: the seed's
    # frame, then the nonce inline. Only a non-empty seed names a child.
    hi = args.skyward / "crates/skyward-binder/src/hidl.rs"
    text = hi.read_text()
    start = text.index("    pub fn hmac_parameters")
    end = text.index("    /// Text, which is a run of bytes", start)
    marshalling = '''    pub fn hmac_parameters(&mut self, params: &[(Vec<u8>, Vec<u8>)]) {
        const ELEMENT_BYTES: usize = 48;
        const NONCE_OFFSET: usize = 16;
        let mut body = vec![0u8; params.len() * ELEMENT_BYTES];
        let mut children = Vec::new();
        for (i, (seed, nonce)) in params.iter().enumerate() {
            let at = i * ELEMENT_BYTES;
            let seed_at = if seed.is_empty() { 0 } else { self.keep(seed.clone()) };
            body[at..at + 8].copy_from_slice(&seed_at.to_le_bytes());
            body[at + 8..at + 12].copy_from_slice(&(seed.len() as u32).to_le_bytes());
            if !seed.is_empty() {
                children.push((seed_at, seed.len(), at));
            }
            let nonce = &nonce[..nonce.len().min(32)];
            body[at + NONCE_OFFSET..at + NONCE_OFFSET + nonce.len()].copy_from_slice(nonce);
        }
        let body_at = self.keep(body);
        let body_len = params.len() * ELEMENT_BYTES;
        let mut frame = Vec::with_capacity(FRAME_BYTES);
        frame.extend_from_slice(&body_at.to_le_bytes());
        frame.extend_from_slice(&(params.len() as u32).to_le_bytes());
        frame.extend_from_slice(&[0; 4]);
        let frame_at = self.keep(frame);
        let frame_address = self.address(frame_at, FRAME_BYTES, None, 0);
        let array_address = self.address(body_at, body_len, Some(frame_address), 0);
        for (bytes_at, bytes_len, offset) in children {
            self.address(bytes_at, bytes_len, Some(array_address), offset);
        }
    }

'''
    hi.write_text(text[:start] + marshalling + text[end:])

    # VerificationToken holds two nested vectors: parametersVerified at
    # offset 16 and mac at offset 40, with securityLevel at 32. The
    # vendored helper wrote only one vector and put securityLevel at 16,
    # so the HAL read the wrong bytes and refused every update and finish
    # with INVALID_ARGUMENT (-22).
    hi_text = hi.read_text()
    old = """    pub fn struct_with_tail_vec(&mut self, head: &[u8], tail: &[u8], tail_offset: usize) {
        let tail_at = self.keep(tail.to_vec());
        let mut body = head.to_vec();
        body.resize(tail_offset + FRAME_BYTES, 0);
        body[tail_offset..tail_offset + 8].copy_from_slice(&tail_at.to_le_bytes());
        body[tail_offset + 8..tail_offset + 12].copy_from_slice(&(tail.len() as u32).to_le_bytes());
        let body_at = self.keep(body);
        let body_len = tail_offset + FRAME_BYTES;
        let parent = self.address(body_at, body_len, None, 0);
        self.address(tail_at, tail.len(), Some(parent), tail_offset);
    }
"""
    new = """    pub fn struct_with_tail_vec(&mut self, head: &[u8], tail: &[u8], tail_offset: usize) {
        let tail_at = self.keep(tail.to_vec());
        let mut body = head.to_vec();
        body.resize(tail_offset + FRAME_BYTES, 0);
        body[tail_offset..tail_offset + 8].copy_from_slice(&tail_at.to_le_bytes());
        body[tail_offset + 8..tail_offset + 12].copy_from_slice(&(tail.len() as u32).to_le_bytes());
        let body_at = self.keep(body);
        let body_len = tail_offset + FRAME_BYTES;
        let parent = self.address(body_at, body_len, None, 0);
        self.address(tail_at, tail.len(), Some(parent), tail_offset);
    }

    pub fn struct_with_two_tail_vecs(
        &mut self,
        head: &[u8],
        first: &[u8],
        first_offset: usize,
        second: &[u8],
        second_offset: usize,
    ) {
        let first_at = self.keep(first.to_vec());
        let second_at = self.keep(second.to_vec());
        let mut body = head.to_vec();
        body.resize(second_offset + FRAME_BYTES, 0);
        body[first_offset..first_offset + 8].copy_from_slice(&first_at.to_le_bytes());
        body[first_offset + 8..first_offset + 12]
            .copy_from_slice(&(first.len() as u32).to_le_bytes());
        body[second_offset..second_offset + 8].copy_from_slice(&second_at.to_le_bytes());
        body[second_offset + 8..second_offset + 12]
            .copy_from_slice(&(second.len() as u32).to_le_bytes());
        let body_at = self.keep(body);
        let body_len = second_offset + FRAME_BYTES;
        let parent = self.address(body_at, body_len, None, 0);
        self.address(first_at, first.len(), Some(parent), first_offset);
        self.address(second_at, second.len(), Some(parent), second_offset);
    }
"""
    if old not in hi_text:
        raise SystemExit(f"{hi}: struct_with_tail_vec not found")
    hi.write_text(hi_text.replace(old, new, 1))

    # An empty hidl_vec is a null pointer with a zero count. Rust's empty
    # slice has a non-null dangling address, which the binder driver rejects
    # with EINVAL when `update` sends an empty parameter list.
    hi_text = hi.read_text()
    old = """    fn keep(&mut self, bytes: Vec<u8>) -> u64 {
        let bytes = bytes.into_boxed_slice();"""
    new = """    fn keep(&mut self, bytes: Vec<u8>) -> u64 {
        if bytes.is_empty() {
            return 0;
        }
        let bytes = bytes.into_boxed_slice();"""
    if old not in hi_text:
        raise SystemExit(f"{hi}: keep function not found")
    hi.write_text(hi_text.replace(old, new, 1))

    # The d1x hidl.rs implements Payload::nested, which the v0.5.0 trait does
    # not declare, and the driver uses it to send nested buffers as SG. Add
    # both, matching the upstream 0.5.1 change.
    pc = args.skyward / "crates/skyward-binder/src/parcel.rs"
    text = pc.read_text()
    if "fn nested(&self)" not in text:
        old = """    fn pointed(&self) -> u64 {
        0
    }
}"""
        new = """    fn pointed(&self) -> u64 {
        0
    }

    /// Whether any address points inside another one, which the driver
    /// needs told apart from a plain buffer.
    fn nested(&self) -> bool {
        false
    }
}"""
        if old not in text:
            raise SystemExit(f"{pc}: Payload trait tail not found")
        text = text.replace(old, new, 1)
        pc.write_text(text)

    dv = args.skyward / "crates/skyward-binder/src/driver.rs"
    text = dv.read_text()
    old = """        let mut write = match addresses.is_empty() {
            true => BC_TRANSACTION.to_ne_bytes().to_vec(),
            false => BC_TRANSACTION_SG.to_ne_bytes().to_vec(),
        };
        write.extend_from_slice(bytes_of(&td));
        if !addresses.is_empty() {
            write.extend_from_slice(&data.pointed().to_ne_bytes());
        }"""
    new = """        let mut write = match data.nested() {
            true => BC_TRANSACTION_SG.to_ne_bytes().to_vec(),
            false => BC_TRANSACTION.to_ne_bytes().to_vec(),
        };
        write.extend_from_slice(bytes_of(&td));
        if data.nested() {
            write.extend_from_slice(&data.pointed().to_ne_bytes());
        }"""
    if old not in text:
        raise SystemExit(f"{dv}: transact buffer block not found")
    dv.write_text(text.replace(old, new, 1))

    km = args.skyward / "crates/skyward-crypto/src/keymint.rs"
    text = km.read_text()
    text = text.replace("use anyhow::{Context, Result};", "use anyhow::{bail, Context, Result};", 1)
    if "pub enum KeyService" not in text:
        service_enum = r'''

/// The phone's key service, whichever interface the vendor serves. Newer
/// phones register KeyMint in the service directory; MTK phones register
/// keymaster 4.0 in the hardware directory only, so opening data has to use
/// that just as it uses KeyMint.
pub enum KeyService<'a> {
    Aidl(KeyMint<'a>),
    Hidl(crate::keymaster4::Keymaster<'a>),
}

impl<'a> KeyService<'a> {
    pub fn open(hardware: &'a Binder) -> Result<KeyService<'a>> {
        // Try the hardware directory's keymaster first: an MTK phone serves
        // only that one, and a KeyMint phone has no keymaster 4.0 to find.
        match crate::keymaster4::Keymaster::open(hardware) {
            Ok(service) => Ok(KeyService::Hidl(service)),
            Err(hidl) => match KeyMint::open(hardware) {
                Ok(service) => Ok(KeyService::Aidl(service)),
                Err(aidl) => bail!("neither key service answers: keymaster 4.0 ({hidl:#}); KeyMint ({aidl:#})"),
            },
        }
    }

    pub fn authorizations(&self, key_blob: &[u8], app_id: &[u8]) -> Result<Vec<(i32, i64)>> {
        match self {
            KeyService::Aidl(service) => service.authorizations(key_blob, app_id),
            KeyService::Hidl(service) => service.authorizations(key_blob, app_id),
        }
    }

    pub fn gcm_decrypt(&self, key_blob: &[u8], app_id: &[u8], nonce: &[u8], body: &[u8], note: Option<&Token>) -> Result<Vec<u8>> {
        match self {
            KeyService::Aidl(service) => service.gcm_decrypt(key_blob, app_id, nonce, body, note),
            KeyService::Hidl(service) => service.gcm_decrypt_with_token(key_blob, app_id, nonce, body, note),
        }
    }

    pub fn usable(&self, key_blob: &[u8], app_id: &[u8]) -> Result<()> {
        match self {
            KeyService::Aidl(service) => service.usable(key_blob, app_id),
            KeyService::Hidl(service) => service.usable(key_blob, app_id),
        }
    }

    pub fn ephemeral_storage_key(&self, key: &[u8]) -> Result<Vec<u8>> {
        match self {
            KeyService::Aidl(service) => service.ephemeral_storage_key(key),
            KeyService::Hidl(service) => service.export_raw(key, &[], &[]).context(
                "keymaster 4.0 has no convertStorageKeyToEphemeral; export the storage key instead"
            ),
        }
    }
}
'''
        text = text.rstrip() + "\n" + service_enum
        km.write_text(text)

    # Register the new module and the new Decryptor impl.
    cl = args.skyward / "crates/skyward-crypto/src/lib.rs"
    text = cl.read_text()
    if "pub mod keymaster4;" not in text:
        text = text.replace("pub mod keymint;", "pub mod keymaster4;\npub mod keymint;", 1)
    if "impl keystore::Decryptor for keymint::KeyService" not in text:
        text += r'''

#[cfg(target_os = "android")]
impl keystore::Decryptor for keymint::KeyService<'_> {
    fn gcm_decrypt(&self, key_blob: &[u8], app_id: &[u8], nonce: &[u8], body: &[u8]) -> anyhow::Result<Vec<u8>> {
        keymint::KeyService::gcm_decrypt(self, key_blob, app_id, nonce, body, None)
    }
}
'''
    cl.write_text(text)

    # data.rs uses the service type throughout; switch it to KeyService and
    # open through the hardware driver.
    da = args.skyward / "crates/skyward-crypto/src/data.rs"
    text = da.read_text()
    # Every KeyMint mention in data.rs becomes KeyService, as in the d1x port.
    text = text.replace("KeyMint", "KeyService")
    da.write_text(text)

    # decrypt.rs: use KeyService instead of KeyMint, reached over hwbinder.
    dec = args.skyward / "crates/skyward/src/decrypt.rs"
    dec_text = dec.read_text()
    dec_text = dec_text.replace("use skyward_crypto::keymint::KeyMint;", "use skyward_crypto::keymint::KeyService;")
    dec_text = dec_text.replace("KeyMint", "KeyService")
    # chopin has a separate hwbinder device; reach keymaster through it.
    dec_text = dec_text.replace("let binder = Binder::open()?;", "let binder = Binder::hardware()?;")
    dec.write_text(dec_text)

    # main.rs: the two KeyMint::open call sites must open a KeyService. The
    # Data subcommand's Option type is inferred, so only the open path and
    # the explicit type in Keymint subcommand need editing.
    mn = args.skyward / "crates/skyward/src/main.rs"
    text = mn.read_text()
    # Only the Data subcommand decrypts real keys; switch it to KeyService
    # reached over hwbinder. Leave the Keymint info subcommand alone, as it
    # reports the AIDL service and is only a diagnostic aid.
    old = """            let binder = skyward_binder::driver::Binder::open()?;
            // A partition the phone's table has encrypted in no way opens
            // with no key service.
            let service = match data::keyed()? {
                true => Some(skyward_crypto::keymint::KeyMint::open(&binder)?),
                false => None,
            };"""
    new = """            let binder = skyward_binder::driver::Binder::hardware()?;
            // A partition the phone's table has encrypted in no way opens
            // with no key service.
            let service = match data::keyed()? {
                true => Some(skyward_crypto::keymint::KeyService::open(&binder)?),
                false => None,
            };"""
    if old not in text:
        raise SystemExit(f"{mn}: Data key-service block not found")
    text = text.replace(old, new, 1)

    # The keymint diagnostic subcommand drives the AIDL service, which this
    # phone does not have. Point it at the HIDL keymaster and print the wire
    # probes the client already carries, so a refused key can be told apart
    # from a wrong parameter layout or a wrong application id.
    start = text.index("        Cmd::Keymint { key, alias } => {")
    end = text.index('        #[cfg(target_os = "android")]\n        Cmd::Gatekeeper', start)
    diagnostic = '''        #[cfg(target_os = "android")]
        Cmd::Keymint { key, .. } => {
            let binder = skyward_binder::driver::Binder::hardware()?;
            let service = skyward_crypto::keymaster4::Keymaster::open(&binder)?;
            let blob = std::fs::read(key.join("keymaster_key_blob"))?;
            let stripped = blob.strip_prefix(b"pKMblob\0").unwrap_or(&blob);
            println!("keymaster says: {:?}", service.hardware());
            let sec = std::fs::read(key.join("secdiscardable"))?;
            let real = skyward_crypto::keystore::hash_with_prefix(b"Android secdiscardable SHA512", &sec);
            let enc = std::fs::read(key.join("encrypted_key"))?;
            let (nonce, body) = enc.split_at(12);
            println!("flow probe:");
            println!("{}", service.probe_flow(stripped, &real, nonce, body).unwrap_or_else(|e| format!("{e:#}")));
            match service.gcm_decrypt(stripped, &real, nonce, body) {
                Ok(out) => println!("REAL DECRYPT: {} bytes, head {:02x?}", out.len(), &out[..out.len().min(8)]),
                Err(e) => println!("REAL DECRYPT failed: {e:#}"),
            }
            println!("authorizations: {:?}", service.authorizations(stripped, &[]));
            print!("begin probes:\\n{}", service.probe_begin(&blob)?);
            print!("layout probes:\\n{}", service.probe_layout(&blob)?);
            print!("shape probes:\\n{}", service.probe_shapes(&blob)?);
            print!("auth-shape probes:\\n{}", service.probe_auth_shapes(&blob)?);
            let ids: Vec<(&str, &[u8])> = vec![("empty", &[]), ("nopassword", b"nopassword")];
            print!("app-id probes:\\n{}", service.probe_app_ids(&blob, &ids)?);
            print!("authorizations with real app-id: {:?}\\n", service.authorizations(&blob, &real));
            print!("parameter-set probes:\\n{}", service.probe_param_sets(stripped, &real)?);
            print!("update probes:\\n{}", service.probe_update(stripped, &real)?);
            print!("finish probes:\\n{}", service.probe_finish(stripped, &real)?);
            print!("buffer-style probes:\\n{}", service.probe_buffer_style(stripped, &real)?);
            print!("handle probes:\\n{}", service.probe_handle(&blob, &real)?);
            print!("param matrix:\\n{}", service.probe_param_matrix(stripped, &real)?);
            println!("upgrade probe: {}", service.probe_upgrade(&blob)?);
            println!("generate probe: {}", service.probe_generate().unwrap_or_else(|e| format!("{e:#}")));
            println!("generated key probe:");
            println!("{}", service.probe_generated().unwrap_or_else(|e| format!("{e:#}")));
            Ok(())
        }
'''
    text = text[:start] + diagnostic + text[end:]
    mn.write_text(text)

    # wlan.rs waits for the driver's interface before starting the
    # supplicant. On MTK's chip the interface does not exist until the
    # supplicant has started the hardware over nl80211, so that wait always
    # ran out: "the driver made no wlan0 in 20 seconds" and the WLAN page
    # could not be turned on. The device is loaded first and the interface
    # waited for after the supplicant is up.
    wl = args.skyward / "crates/skyward/src/wlan.rs"
    text = wl.read_text()
    old = """/// How long the supplicant may take to open its control socket.
const SOCKET_WAIT: Duration = Duration::from_secs(10);"""
    new = """/// How long the supplicant may take to open its control socket. On a chip
/// whose driver the supplicant starts, this also covers the wait for the
/// interface, the firmware loading meanwhile; on MTK it covers the wrapper's
/// power-on and calibration as well.
const SOCKET_WAIT: Duration = Duration::from_secs(60);"""
    if old not in text:
        raise SystemExit(f"{wl}: SOCKET_WAIT not found")
    text = text.replace(old, new, 1)
    old = """/// How long the supplicant gets to end once asked to.
const END_WAIT: Duration = Duration::from_secs(3);"""
    new = """/// How long the supplicant gets to end once asked to.
const END_WAIT: Duration = Duration::from_secs(3);

/// How long a file a write asks for may take to appear. The node of a driver
/// that was just loaded is made by ueventd a moment after it registers.
const WRITE_WAIT: Duration = Duration::from_secs(8);"""
    if old not in text:
        raise SystemExit(f"{wl}: END_WAIT not found")
    text = text.replace(old, new, 1)
    old = """        for w in &cfg.writes {
            fs::write(&w.path, &w.value).with_context(|| format!("write {} to {}", w.value, w.path))?;
        }"""
    new = """        for w in &cfg.writes {
            // A node the driver just registered is made by ueventd a moment
            // later, so a write may have to wait for what it writes to.
            let until = Instant::now() + WRITE_WAIT;
            while !Path::new(&w.path).exists() && Instant::now() < until {
                thread::sleep(Duration::from_millis(100));
            }
            fs::write(&w.path, &w.value).with_context(|| format!("write {} to {}", w.value, w.path))?;
        }"""
    if old not in text:
        raise SystemExit(f"{wl}: writes block not found")
    text = text.replace(old, new, 1)
    old = """    let settings = home.join("wpa_supplicant.conf");
    fs::write(&settings, format!("ctrl_interface={}\\nupdate_config=0\\np2p_disabled=1\\npmf=1\\nsae_pwe=2\\n", sockets.display()))
        .with_context(|| format!("write {}", settings.display()))?;"""
    new = """    let settings = home.join("wpa_supplicant.conf");
    // Only the options every supplicant reads: the ones this phone's own one
    // takes beyond these are fields it alone knows, and a plain supplicant
    // turns down the whole file over them.
    fs::write(&settings, format!("ctrl_interface={}\\nupdate_config=0\\n", sockets.display()))
        .with_context(|| format!("write {}", settings.display()))?;"""
    if old not in text:
        raise SystemExit(f"{wl}: settings file not found")
    text = text.replace(old, new, 1)
    old = """/// Load the driver where its interface is not there yet, and bring the
/// interface up.
fn bring_up(cfg: &Config, modules: &[PathBuf]) -> Result<()> {"""
    new = """/// Load the driver where its interface is not there yet. The interface is
/// waited for in `wait_interface`, once the supplicant has started the
/// hardware.
fn bring_up(cfg: &Config, modules: &[PathBuf]) -> Result<()> {"""
    if old not in text:
        raise SystemExit(f"{wl}: bring_up doc not found")
    text = text.replace(old, new, 1)
    old = """        let until = Instant::now() + INTERFACE_WAIT;
        while !net.exists() {
            ensure!(Instant::now() < until, "the driver made no {} in {} seconds", cfg.interface, INTERFACE_WAIT.as_secs());
            thread::sleep(Duration::from_millis(100));
        }
    }
    iface::set_up(&cfg.interface, true)
}
"""
    new = """    }
    Ok(())
}

/// Wait for the interface the driver makes, and bring it up. This comes
/// after the supplicant is started: on MTK's chip the driver makes its
/// interface only once the supplicant has started the hardware over
/// nl80211, so a wait before that waits for nothing.
fn wait_interface(cfg: &Config) -> Result<()> {
    let net = Path::new("/sys/class/net").join(&cfg.interface);
    let until = Instant::now() + INTERFACE_WAIT;
    while !net.exists() {
        ensure!(Instant::now() < until, "the driver made no {} in {} seconds", cfg.interface, INTERFACE_WAIT.as_secs());
        thread::sleep(Duration::from_millis(100));
    }
    iface::set_up(&cfg.interface, true)
}
"""
    if old not in text:
        raise SystemExit(f"{wl}: interface wait not found")
    text = text.replace(old, new, 1)
    old = """    fn start(&self) -> Result<Running> {
        bring_up(&self.cfg, &self.modules)?;
        let mut child = start_supplicant(&self.cfg, self.libraries.as_deref())?;
        let socket = Path::new(HOME).join("sockets").join(&self.cfg.interface);
        let connected = (|| -> Result<(Control, Control)> {
            let control = Control::open(&socket)?;"""
    new = """    fn start(&self) -> Result<Running> {
        bring_up(&self.cfg, &self.modules)?;
        // The supplicant comes before the wait for the interface: a chip
        // whose driver it starts makes it only then, and the wait that used
        // to come first never ended.
        let mut child = start_supplicant(&self.cfg, self.libraries.as_deref())?;
        let socket = Path::new(HOME).join("sockets").join(&self.cfg.interface);
        let connected = (|| -> Result<(Control, Control)> {
            wait_interface(&self.cfg)?;
            let control = Control::open(&socket)?;"""
    if old not in text:
        raise SystemExit(f"{wl}: start order not found")
    text = text.replace(old, new, 1)
    wl.write_text(text)

    # A recovery is often told what to do by a script rather than by a finger,
    # and erasing a part of the phone was only offered by the pages. Give it a
    # command, with a dry run so a script can ask what would go first.
    mn = args.skyward / "crates/skyward/src/main.rs"
    text = mn.read_text()
    old = """    /// Drive the panel and touchscreen with the recovery UI.
    #[cfg(target_os = "android")]
    Ui {"""
    new = """    /// Erase parts of the phone, or make it as it came: the data partition,
    /// the cache, /metadata, each app's files, the files users share.
    #[cfg(target_os = "android")]
    Wipe {
        /// What to erase, separated by commas: all, data, cache, metadata,
        /// appdata, media, appcaches, systemcaches, art, logs, updates.
        #[arg(long, value_delimiter = ',', default_value = "all")]
        parts: Vec<String>,
        /// Make the data partition afresh as this filesystem, f2fs or ext4.
        #[arg(long)]
        reformat: Option<String>,
        /// Say what would be erased and change nothing.
        #[arg(long)]
        dry: bool,
    },
    /// Drive the panel and touchscreen with the recovery UI.
    #[cfg(target_os = "android")]
    Ui {"""
    if old not in text:
        raise SystemExit(f"{mn}: Ui subcommand not found")
    text = text.replace(old, new, 1)
    old = """        #[cfg(target_os = "android")]
        Cmd::Ui { config, font, mono, unlock, dump } => {"""
    new = """        #[cfg(target_os = "android")]
        Cmd::Wipe { parts, reformat, dry } => wipe(parts, reformat, dry),
        #[cfg(target_os = "android")]
        Cmd::Ui { config, font, mono, unlock, dump } => {"""
    if old not in text:
        raise SystemExit(f"{mn}: Ui dispatch not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
fn wipe(parts: Vec<String>, reformat: Option<String>, dry: bool) -> Result<()> {
    use crate::wipe::{self, Event, Step};

    let named = |part: &str| -> Result<Step> {
        Ok(match part {
            "data" => Step::Data,
            "cache" => Step::Cache,
            "metadata" => Step::Metadata,
            "appdata" => Step::AppData,
            "media" => Step::Media,
            "appcaches" => Step::AppCaches,
            "systemcaches" => Step::SystemCaches,
            "art" => Step::Art,
            "logs" => Step::Logs,
            "updates" => Step::Updates,
            other => anyhow::bail!(
                "no part called {other}: all, data, cache, metadata, appdata, media, appcaches, systemcaches, art, logs, updates"
            ),
        })
    };
    let told = |stop: wipe::Stop| anyhow::anyhow!("{}", wipe::said(&stop));
    let show = |steps: &[Step]| {
        println!("what would be erased:");
        for step in steps {
            println!("  {step:?}");
        }
    };
    let mut tell = |event: Event| match event {
        Event::At(step) => println!("erasing {step:?}"),
        Event::Progress(done, of) => println!("  {done} of {of}"),
        Event::Opened(_) => println!("the data partition opened"),
        Event::Ended(result) => match result {
            Ok(()) => println!("erased"),
            Err(stop) => eprintln!("stopped: {}", wipe::said(&stop)),
        },
    };

    if parts.iter().any(|p| p == "all") {
        let plan = wipe::factory_reset(reformat).map_err(told)?;
        show(&plan.steps());
        if dry {
            return Ok(());
        }
        plan.carry_out(false, &mut tell).map_err(told)
    } else {
        let wanted = parts.iter().map(|p| named(p)).collect::<Result<Vec<_>>>()?;
        if wanted.is_empty() {
            anyhow::bail!("nothing to erase: say what, such as --parts data or --parts all");
        }
        let plan = wipe::parts(wanted, &[], reformat).map_err(told)?;
        show(&plan.steps());
        if dry {
            return Ok(());
        }
        plan.carry_out(&mut tell).map_err(told)
    }
}
'''
    mn.write_text(text)

    old = """    /// Erase parts of the phone, or make it as it came: the data partition,
    /// the cache, /metadata, each app's files, the files users share.
    #[cfg(target_os = "android")]
    Wipe {"""
    new = """    /// Back the phone up into a folder, the way the backup page does.
    #[cfg(target_os = "android")]
    Backup {
        /// The folder the backups live in; this one goes into a folder of
        /// its own there.
        #[arg(long, default_value = "/sdcard/Skyward")]
        to: PathBuf,
        /// Which parts, separated by commas: all, boot, system, data, media,
        /// efs.
        #[arg(long, value_delimiter = ',', default_value = "all")]
        parts: Vec<String>,
        /// Pack each file as it goes.
        #[arg(long)]
        compress: bool,
        /// Read the backup back after making it.
        #[arg(long)]
        verify: bool,
        /// Say what would be taken and change nothing.
        #[arg(long)]
        dry: bool,
        /// Device configuration, which names the partitions a backup leaves
        /// out.
        #[arg(long, default_value = "/skyward/device.toml")]
        config: String,
    },
    /// Put the parts of a backup back.
    #[cfg(target_os = "android")]
    Restore {
        /// The backup's own folder, the one holding its manifest.
        from: PathBuf,
        /// Which parts, separated by commas; with none, all the backup holds.
        #[arg(long, value_delimiter = ',')]
        parts: Vec<String>,
        /// Say what would be written and change nothing.
        #[arg(long)]
        dry: bool,
        /// Device configuration.
        #[arg(long, default_value = "/skyward/device.toml")]
        config: String,
    },
    /// Erase parts of the phone, or make it as it came: the data partition,
    /// the cache, /metadata, each app's files, the files users share.
    #[cfg(target_os = "android")]
    Wipe {"""
    if old not in text:
        raise SystemExit(f"{mn}: Wipe subcommand not found")
    text = text.replace(old, new, 1)
    old = """        #[cfg(target_os = "android")]
        Cmd::Wipe { parts, reformat, dry } => wipe(parts, reformat, dry),"""
    new = """        #[cfg(target_os = "android")]
        Cmd::Backup { to, parts, compress, verify, dry, config } => back_up(to, parts, compress, verify, dry, &config),
        #[cfg(target_os = "android")]
        Cmd::Restore { from, parts, dry, config } => restore(from, parts, dry, &config),
        #[cfg(target_os = "android")]
        Cmd::Wipe { parts, reformat, dry } => wipe(parts, reformat, dry),"""
    if old not in text:
        raise SystemExit(f"{mn}: Wipe dispatch not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
fn part_mask(names: &[String], all: [bool; 5]) -> Result<[bool; 5]> {
    if names.iter().any(|n| n == "all") {
        return Ok(all);
    }
    let mut mask = [false; 5];
    for name in names {
        let at = match name.as_str() {
            "boot" => 0usize,
            "system" => 1,
            "data" => 2,
            "media" => 3,
            "efs" => 4,
            other => anyhow::bail!("no part called {other}: all, boot, system, data, media, efs"),
        };
        mask[at] = true;
    }
    Ok(mask)
}

/// Whether what goes into `into` keeps the owner it had, or has one given as
/// the system gives them, or the shared storage's own. Read the way the
/// backup page reads it.
#[cfg(target_os = "android")]
fn ownership_of(into: &Path) -> skyward_files::Ownership {
    use skyward_crypto::data;
    let at = Path::new(data::MOUNT);
    if !skyward_block::mount::is_mount_point(at).unwrap_or(false) {
        return skyward_files::Ownership::Kept;
    }
    let real = std::fs::canonicalize(into).unwrap_or_else(|_| into.to_path_buf());
    let shared = [data::SHARED_STORAGE, data::SDCARD].iter().any(|s| real.starts_with(s));
    if shared { skyward_files::Ownership::Shared } else { skyward_files::Ownership::Folder }
}

#[cfg(target_os = "android")]
fn back_up(to: PathBuf, parts: Vec<String>, compress: bool, verify: bool, dry: bool, config: &str) -> Result<()> {
    use crate::backup::{self, BackupTask, End, Event, Task};

    let cfg = DeviceConfig::load(config)?;
    let info = skyward_info::collect(&cfg)?;
    let mask = part_mask(&parts, [true; 5])?;
    let made = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let stamp = made.to_string();
    println!("into  = {}", to.join(&stamp).display());
    println!("parts = {mask:?}");
    if dry {
        return Ok(());
    }
    let task = BackupTask {
        parts: mask,
        into: to.clone(),
        stamp,
        ownership: ownership_of(&to),
        compress,
        verify,
        remount: None,
        made,
        device: cfg.device.codename.clone(),
        system: info.os_version.clone(),
        android: info.android.clone(),
        efs: cfg.backup.efs.clone(),
        skipped: cfg.backup.data_skipped.clone(),
    };
    let worker = backup::Worker::start(Task::Backup(task))?;
    let mut ended = false;
    while !ended {
        std::thread::sleep(std::time::Duration::from_millis(200));
        for event in worker.events() {
            match event {
                Event::Plan(plan) => {
                    println!("what it takes:");
                    for (name, bytes) in &plan {
                        println!("  {name}: {bytes} bytes");
                    }
                }
                Event::At { item, done, of, checking } => {
                    if of == 0 || done == of {
                        println!("  item {item}: {done}/{of}{}", if checking { " (checking)" } else { "" });
                    }
                }
                Event::Ended(end) => {
                    match end {
                        End::Saved(folder) => println!("saved to {}", folder.display()),
                        End::Restored { .. } => println!("restored"),
                        End::Stopped => println!("stopped"),
                        End::Refused(refusal) => eprintln!("refused: {refusal}"),
                        End::Failed(why) => eprintln!("failed: {why}"),
                    }
                    ended = true;
                }
            }
        }
    }
    Ok(())
}

#[cfg(target_os = "android")]
fn restore(from: PathBuf, parts: Vec<String>, dry: bool, config: &str) -> Result<()> {
    use crate::backup::{self, End, Event, RestoreTask, Task};

    let cfg = DeviceConfig::load(config)?;
    let info = skyward_info::collect(&cfg)?;
    let manifest = skyward_backup::Manifest::read(&from)?;
    let mask = if parts.is_empty() {
        manifest.parts()
    } else {
        part_mask(&parts, manifest.parts())?
    };
    println!("from  = {}", from.display());
    println!("parts = {mask:?}");
    if dry {
        return Ok(());
    }
    if mask == [false; 5] {
        anyhow::bail!("this backup holds none of the parts asked for");
    }
    let task = RestoreTask {
        folder: from,
        parts: mask,
        device: cfg.device.codename.clone(),
        android: info.android.clone(),
        skipped: cfg.backup.data_skipped.clone(),
        detach: Box::new(|| Ok(())),
    };
    let worker = backup::Worker::start(Task::Restore(task))?;
    let mut ended = false;
    while !ended {
        std::thread::sleep(std::time::Duration::from_millis(200));
        for event in worker.events() {
            match event {
                Event::Plan(plan) => {
                    println!("what it writes:");
                    for (name, bytes) in &plan {
                        println!("  {name}: {bytes} bytes");
                    }
                }
                Event::At { item, done, of, checking } => {
                    if of == 0 || done == of {
                        println!("  item {item}: {done}/{of}{}", if checking { " (checking)" } else { "" });
                    }
                }
                Event::Ended(end) => {
                    match end {
                        End::Saved(folder) => println!("saved to {}", folder.display()),
                        End::Restored { unmade } => {
                            println!("restored");
                            for at in unmade {
                                println!("  not made again: {}", at.display());
                            }
                        }
                        End::Stopped => println!("stopped"),
                        End::Refused(refusal) => eprintln!("refused: {refusal}"),
                        End::Failed(why) => eprintln!("failed: {why}"),
                    }
                    ended = true;
                }
            }
        }
    }
    Ok(())
}
'''
    mn.write_text(text)

    old = """    /// Back the phone up into a folder, the way the backup page does.
    #[cfg(target_os = "android")]
    Backup {"""
    new = """    /// Install a package, an image or an update the way the install page
    /// does: a file on the phone, answered as the page would be.
    #[cfg(target_os = "android")]
    Install {
        /// The package, image or update to install.
        file: PathBuf,
        /// Run a zip that installs by its own script; without this such a
        /// zip is left alone.
        #[arg(long)]
        script: bool,
        /// Go back into the recovery partitions an install writes over.
        #[arg(long)]
        keep: bool,
        /// Take only what the phone's update keys signed.
        #[arg(long)]
        signed: bool,
        /// Say what the file is and change nothing.
        #[arg(long)]
        dry: bool,
    },
    /// Wait for a computer to send a package over `adb sideload`, and
    /// install it the way the install page does.
    #[cfg(target_os = "android")]
    Sideload {
        /// Run a zip that installs by its own script.
        #[arg(long)]
        script: bool,
        /// Go back into the recovery partitions an install writes over.
        #[arg(long)]
        keep: bool,
        /// Take only what the phone's update keys signed.
        #[arg(long)]
        signed: bool,
    },
    /// Back the phone up into a folder, the way the backup page does.
    #[cfg(target_os = "android")]
    Backup {"""
    if old not in text:
        raise SystemExit(f"{mn}: Backup subcommand not found")
    text = text.replace(old, new, 1)
    old = """        #[cfg(target_os = "android")]
        Cmd::Backup { to, parts, compress, verify, dry, config } => back_up(to, parts, compress, verify, dry, &config),"""
    new = """        #[cfg(target_os = "android")]
        Cmd::Install { file, script, keep, signed, dry } => install(file, script, keep, signed, dry),
        #[cfg(target_os = "android")]
        Cmd::Sideload { script, keep, signed } => sideload(script, keep, signed),
        #[cfg(target_os = "android")]
        Cmd::Backup { to, parts, compress, verify, dry, config } => back_up(to, parts, compress, verify, dry, &config),"""
    if old not in text:
        raise SystemExit(f"{mn}: Backup dispatch not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
fn install(file: PathBuf, script: bool, keep: bool, signed: bool, dry: bool) -> Result<()> {
    use skyward_install::{Installer, Options};

    let installer = Installer::open(file, Box::new(|| Ok(())), Options { keep, signed })?;
    drive_installer(installer, script, dry)
}

/// Wait for a computer to send a package over `adb sideload`, and install it
/// the way the install page does.
#[cfg(target_os = "android")]
fn sideload(script: bool, keep: bool, signed: bool) -> Result<()> {
    use skyward_install::{Installer, Options};

    let installer = Installer::start(Box::new(|| Ok(())), Options { keep, signed })?;
    println!("waiting for a computer to send a package over adb sideload");
    let outcome = drive_installer(installer, script, false);
    // The installer hands the port back to what it offers at rest as it
    // ends, with the port bound to the adb function itself: doing that
    // again here would take the port down and up under the adb session
    // this command was started from.
    outcome
}

/// Answer the installer the way the pages would, until it ends.
#[cfg(target_os = "android")]
fn drive_installer(installer: skyward_install::Installer, script: bool, dry: bool) -> Result<()> {
    use skyward_install::{Event, Outcome, Place};

    let current = booted_slot()?;
    let mut ended = false;
    while !ended {
        std::thread::sleep(std::time::Duration::from_millis(200));
        for event in installer.events() {
            match event {
                Event::Waiting => println!("waiting for adb sideload"),
                Event::Checking { size } => println!("looking at {size} bytes"),
                Event::Ready { version, wipe } => {
                    match &version {
                        Some(v) => println!("update {v}"),
                        None => println!("an update package"),
                    }
                    if wipe {
                        println!("it erases the user data before that system starts");
                    }
                    if dry {
                        println!("nothing written: this was a dry run");
                        installer.cancel()?;
                        return Ok(());
                    }
                    installer.install();
                }
                Event::Installing { version } => match &version {
                    Some(v) => println!("installing {v}"),
                    None => println!("installing"),
                },
                Event::Image { kind, size, partitions } => {
                    println!("an image of {size} bytes, {kind:?}");
                    let Some(target) = partitions.first() else {
                        anyhow::bail!("the image names no partition to go to");
                    };
                    let slots = match target.place {
                        Place::Single => Vec::new(),
                        Place::Slotted | Place::Logical => vec![current],
                    };
                    println!("  it goes into {}", target.name);
                    if dry {
                        println!("nothing written: this was a dry run");
                        installer.cancel()?;
                        return Ok(());
                    }
                    installer.flash(target.name.clone(), slots);
                }
                Event::Script => {
                    println!("a zip that installs by the script inside it");
                    if !script {
                        eprintln!("nothing done: pass --script to run a script like this");
                        installer.cancel()?;
                        return Ok(());
                    }
                    if dry {
                        println!("nothing written: this was a dry run");
                        installer.cancel()?;
                        return Ok(());
                    }
                    installer.install();
                }
                Event::System { name, version, sizes } => {
                    println!("a system to install beside the running one: {name} {version}");
                    let Some(size) = sizes.last().copied() else {
                        anyhow::bail!("no room offered for {name}");
                    };
                    println!("  taking {size} bytes of the room offered");
                    if dry {
                        println!("nothing written: this was a dry run");
                        installer.cancel()?;
                        return Ok(());
                    }
                    installer.install_system(size);
                }
                Event::Running => println!("running its script"),
                Event::Print(line) => println!("  {line}"),
                Event::Overwriting => println!("writing over the running system"),
                Event::Reflashed(reflash) => println!("the recovery written back: {reflash:?}"),
                Event::Finished(outcome) => {
                    match outcome {
                        Outcome::Installed { slot, wipe } => println!(
                            "installed into {} next{}",
                            slot.suffix(),
                            if wipe { ", user data erased" } else { "" }
                        ),
                        Outcome::Flashed { partition, slots } => {
                            let said: Vec<&str> = slots.iter().map(|s| s.suffix()).collect();
                            println!("wrote {partition} into {said:?}");
                        }
                        Outcome::Ran { wipe_cache } => {
                            println!("its script ran{}", if wipe_cache { ", cache to erase" } else { "" })
                        }
                        Outcome::SystemInstalled { name } => {
                            println!("installed {name} beside the running system")
                        }
                        Outcome::Cancelled => println!("cancelled"),
                        Outcome::Refused(refusal) => eprintln!("refused: {refusal:?}"),
                        Outcome::Failed(failure) => eprintln!("failed: {failure:?}"),
                    }
                    ended = true;
                }
                _ => {}
            }
        }
    }
    Ok(())
}
'''
    mn.write_text(text)

    old = """    /// Install a package, an image or an update the way the install page
    /// does: a file on the phone, answered as the page would be.
    #[cfg(target_os = "android")]
    Install {"""
    new = """    /// Print what the pages keep between starts, or change what they keep.
    #[cfg(target_os = "android")]
    Settings {
        /// The language the pages speak, as a locale such as zh-CN.
        #[arg(long)]
        language: Option<String>,
        /// The dark pages.
        #[arg(long)]
        dark: Option<bool>,
        /// The brightness slider's place, from 0 to 1.
        #[arg(long)]
        brightness: Option<f32>,
        /// How long the screen stays on with nothing touched, in seconds; 0
        /// keeps it on.
        #[arg(long)]
        screen_off: Option<u64>,
        /// The time zone the clock keeps, by its name in the tz database.
        #[arg(long)]
        time_zone: Option<String>,
        /// The clock keeps the time zone the installed system is set to.
        #[arg(long)]
        follow_system_time_zone: Option<bool>,
        /// The phone buzzes as the pages are touched.
        #[arg(long)]
        vibrate: Option<bool>,
        /// A computer connected over USB is offered internal storage.
        #[arg(long)]
        file_transfer: Option<bool>,
    },
    /// Look at, copy, move, rename and delete files, as the files page does.
    #[cfg(target_os = "android")]
    Files {
        #[command(subcommand)]
        work: FilesWork,
    },
    /// Check a partition's filesystem and fix what is wrong, or make it
    /// afresh as another filesystem.
    #[cfg(target_os = "android")]
    Part {
        /// The partition, by the name the phone's table gives it, such as
        /// cache, metadata or data.
        name: String,
        /// Make its filesystem afresh as this one instead of checking it.
        #[arg(long)]
        remake: Option<String>,
    },
    /// Install a package, an image or an update the way the install page
    /// does: a file on the phone, answered as the page would be.
    #[cfg(target_os = "android")]
    Install {"""
    if old not in text:
        raise SystemExit(f"{mn}: Install subcommand not found")
    text = text.replace(old, new, 1)
    old = """        #[cfg(target_os = "android")]
        Cmd::Install { file, script, keep, signed, dry } => install(file, script, keep, signed, dry),"""
    new = """        #[cfg(target_os = "android")]
        Cmd::Settings { language, dark, brightness, screen_off, time_zone, follow_system_time_zone, vibrate, file_transfer } => {
            settings_kept(
                language,
                dark,
                brightness,
                screen_off,
                time_zone,
                follow_system_time_zone,
                vibrate,
                file_transfer,
            )
        }
        #[cfg(target_os = "android")]
        Cmd::Files { work } => files(work),
        #[cfg(target_os = "android")]
        Cmd::Part { name, remake } => part_filesystem(name, remake),
        #[cfg(target_os = "android")]
        Cmd::Install { file, script, keep, signed, dry } => install(file, script, keep, signed, dry),"""
    if old not in text:
        raise SystemExit(f"{mn}: Install dispatch not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
fn part_filesystem(name: String, remake: Option<String>) -> Result<()> {
    use crate::partwork::{self, Event, Task};

    let part = if name == "data" {
        partwork::Part::Data
    } else {
        let point = format!("/{name}");
        let entry = skyward_block::fstab::read(&point)?
            .into_iter()
            .next()
            .with_context(|| format!("the phone's table has no {point}"))?;
        partwork::Part::Entry(entry)
    };
    let task = match &remake {
        Some(filesystem) => {
            println!("making {name} afresh as {filesystem}");
            Task::Remake(part, filesystem.clone())
        }
        None => {
            println!("checking {name} and fixing what is wrong");
            Task::Repair(part)
        }
    };
    let worker = partwork::Worker::start(task)?;
    let mut ended = false;
    while !ended {
        std::thread::sleep(std::time::Duration::from_millis(200));
        for event in worker.events() {
            match event {
                Event::Listed(names) => println!("{} on the way: {names:?}", names.len()),
                Event::At(at) => println!("  working on {at}"),
                Event::Ended(at, item, said) => println!("  {at} ended {item:?} {said}"),
                Event::Done(result) => {
                    match result {
                        Ok(()) => println!("done"),
                        Err(stop) => eprintln!("stopped: {stop:?}"),
                    }
                    ended = true;
                }
            }
        }
    }
    Ok(())
}
'''
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
#[derive(Subcommand)]
enum FilesWork {
    /// List what these folders hold.
    List { paths: Vec<PathBuf> },
    /// Delete these entries, the folders with all they hold.
    Delete { paths: Vec<PathBuf> },
    /// Copy these into a folder.
    Copy {
        /// The folder they go into.
        #[arg(long)]
        into: PathBuf,
        sources: Vec<PathBuf>,
    },
    /// Move these into a folder.
    Move {
        /// The folder they go into.
        #[arg(long)]
        into: PathBuf,
        sources: Vec<PathBuf>,
    },
    /// Make a folder, and the folders above it that are missing.
    Mkdir { path: PathBuf },
    /// Give an entry another name where it is.
    Rename { path: PathBuf, name: String },
    /// Print the start of a file.
    Read { path: PathBuf },
}

#[cfg(target_os = "android")]
fn files(work: FilesWork) -> Result<()> {
    use skyward_files::{Clash, Ownership};

    let cancel = std::sync::atomic::AtomicBool::new(false);
    let mut tell = |p: skyward_files::Progress| {
        if p.total_entries == 0 || p.entries == p.total_entries {
            println!("  {} entries, {} of {} bytes", p.entries, p.bytes, p.total_bytes);
        }
    };
    match work {
        FilesWork::List { paths } => {
            for path in &paths {
                if paths.len() > 1 {
                    println!("{}:", path.display());
                }
                let mut entries: Vec<_> = std::fs::read_dir(path)
                    .with_context(|| format!("read {}", path.display()))?
                    .filter_map(|entry| entry.ok())
                    .collect();
                entries.sort_by_key(|entry| entry.file_name());
                for entry in entries {
                    let md = entry.metadata()?;
                    let kind = if md.is_dir() {
                        "d"
                    } else if md.file_type().is_symlink() {
                        "l"
                    } else {
                        "-"
                    };
                    println!("{kind} {:>12} {}", md.len(), entry.file_name().to_string_lossy());
                }
            }
        }
        FilesWork::Delete { paths } => {
            skyward_files::delete(&paths, &cancel, &mut tell)?;
            println!("deleted");
        }
        FilesWork::Copy { into, sources } => {
            let ownership = ownership_of(&into);
            skyward_files::copy(&sources, &into, Clash::Replace, ownership, &cancel, &mut tell)?;
            println!("copied");
        }
        FilesWork::Move { into, sources } => {
            let ownership = ownership_of(&into);
            skyward_files::move_into(&sources, &into, Clash::Replace, ownership, &cancel, &mut tell)?;
            println!("moved");
        }
        FilesWork::Mkdir { path } => {
            skyward_files::make_folders(&path, Ownership::Folder)?;
            println!("made {}", path.display());
        }
        FilesWork::Rename { path, name } => {
            let at = skyward_files::rename(&path, &name)?;
            println!("now {}", at.display());
        }
        FilesWork::Read { path } => match skyward_files::read_up_to(&path, 4096)? {
            Some(bytes) => print!("{}", String::from_utf8_lossy(&bytes)),
            None => println!("{} is not a file", path.display()),
        },
    }
    Ok(())
}
'''
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
#[allow(clippy::too_many_arguments)]
fn settings_kept(
    language: Option<String>,
    dark: Option<bool>,
    brightness: Option<f32>,
    screen_off: Option<u64>,
    time_zone: Option<String>,
    follow_system_time_zone: Option<bool>,
    vibrate: Option<bool>,
    file_transfer: Option<bool>,
) -> Result<()> {
    use crate::settings;
    use skyward_ui::settings::{Kept, Settings};

    let mut kept = match settings::read()? {
        Kept::Settings(settings) => *settings,
        Kept::Nothing => {
            println!("nothing is kept yet; the pages start as they came");
            Settings::default()
        }
        Kept::Unreadable => {
            println!("where the settings are kept could not be read, and is left alone");
            return Ok(());
        }
    };
    let mut changed = false;
    if let Some(value) = language {
        kept.spoken = Some(value.clone());
        kept.language = Some(value);
        changed = true;
    }
    if let Some(value) = dark {
        kept.dark = value;
        changed = true;
    }
    if let Some(value) = brightness {
        kept.brightness = value.clamp(0.0, 1.0);
        changed = true;
    }
    if let Some(value) = screen_off {
        kept.screen_off = value;
        changed = true;
    }
    if let Some(value) = time_zone {
        kept.time_zone = value;
        changed = true;
    }
    if let Some(value) = follow_system_time_zone {
        kept.follow_system_time_zone = value;
        changed = true;
    }
    if let Some(value) = vibrate {
        kept.vibrate = value;
        changed = true;
    }
    if let Some(value) = file_transfer {
        kept.file_transfer = value;
        changed = true;
    }
    if !changed {
        println!("{kept:?}");
        return Ok(());
    }
    settings::write(&kept)?;
    println!("kept");
    Ok(())
}
'''
    # The second system beside the installed one. The systems page drives
    # the same calls with the screen held; a script has no page, so reading
    # the systems, switching between them, installing one from its package
    # and taking it away are commands of their own.
    old = """    /// Install a package, an image or an update the way the install page
    /// does: a file on the phone, answered as the page would be.
    #[cfg(target_os = "android")]
    Install {"""
    new = """    /// Read the second system beside the installed one, switch between the
    /// two, install the second from its package or take it away, as the
    /// systems page does.
    #[cfg(target_os = "android")]
    Systems {
        #[command(subcommand)]
        work: Option<SystemsWork>,
    },
    /// Install a package, an image or an update the way the install page
    /// does: a file on the phone, answered as the page would be.
    #[cfg(target_os = "android")]
    Install {"""
    if old not in text:
        raise SystemExit(f"{mn}: Systems subcommand insertion point not found")
    text = text.replace(old, new, 1)
    old = """        #[cfg(target_os = "android")]
        Cmd::Install { file, script, keep, signed, dry } => install(file, script, keep, signed, dry),"""
    new = """        #[cfg(target_os = "android")]
        Cmd::Systems { work } => systems_work(work),
        #[cfg(target_os = "android")]
        Cmd::Install { file, script, keep, signed, dry } => install(file, script, keep, signed, dry),"""
    if old not in text:
        raise SystemExit(f"{mn}: Systems dispatch insertion point not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
#[cfg(target_os = "android")]
#[derive(Subcommand)]
enum SystemsWork {
    /// Read the systems: the installed one, the second where there is one,
    /// which of the two starts next, and the room there is for another.
    Read,
    /// Have one system or the other start next, by writing its boot set into
    /// the boot partitions; a restart then starts it.
    Switch {
        /// "installed", or the second system's id as read.
        to: String,
        /// Say what would be written and stop.
        #[arg(long)]
        dry: bool,
    },
    /// Finish a switch a restart cut off before.
    Resume,
    /// Install the second system from its package: a zip of a system.toml, a
    /// boot image and a root image. Its root goes into the data partition,
    /// which has to be open.
    Install {
        /// The package.
        file: PathBuf,
        /// The room its root takes, in whole gigabytes; the least there is
        /// room for where it is not said.
        #[arg(long)]
        size: Option<u64>,
        /// Say what would be written and stop.
        #[arg(long)]
        dry: bool,
    },
    /// Take the second system away: its root and the store out of the data
    /// partition, which has to be open, and its boot set out of the boot
    /// partitions.
    Remove {
        /// Say what would be taken away and stop.
        #[arg(long)]
        dry: bool,
    },
}

#[cfg(target_os = "android")]
fn systems_work(work: Option<SystemsWork>) -> Result<()> {
    use skyward_systems::{install, Who};

    match work.unwrap_or(SystemsWork::Read) {
        SystemsWork::Read => systems_read(),
        SystemsWork::Resume => {
            if install::resume()? {
                println!("a switch cut off before was finished");
            } else {
                println!("no switch was cut off before");
            }
            systems_read()
        }
        SystemsWork::Switch { to, dry } => {
            install::resume()?;
            let state = install::state()?;
            let who = Who::named(&to, &state).with_context(|| format!("no system named {to:?} is installed"))?;
            let starting = if state.occupied.is_some() { Who::Other } else { Who::Installed };
            if starting == who {
                println!("{to} starts already");
                return Ok(());
            }
            let next = crate::systems::next_slot()?;
            if dry {
                println!("would write the boot set into slot {} and have {to} start next", next.suffix());
                return Ok(());
            }
            install::switch_to(next, who)?;
            println!("the boot set is in slot {}, and {to} starts next", next.suffix());
            systems_read()
        }
        SystemsWork::Remove { dry } => {
            let state = install::state()?;
            let Some(system) = &state.system else {
                println!("no second system is installed");
                return Ok(());
            };
            if dry {
                println!("would take away {} {} and its root of {} bytes", system.name, system.version, system.root.size);
                return Ok(());
            }
            install::remove()?;
            println!("taken away");
            systems_read()
        }
        SystemsWork::Install { file, size, dry } => systems_install(&file, size, dry),
    }
}

#[cfg(target_os = "android")]
fn systems_read() -> Result<()> {
    use skyward_systems::install;

    let size = |bytes: u64| format!("{:.1} GB", bytes as f64 / 1_000_000_000.0);
    let short = |hash: &str| hash.chars().take(12).collect::<String>();
    let current = skyward_vab::current_slot()?.context("not an A/B phone")?;
    let version_prop = DeviceConfig::load("/skyward/device.toml").map(|cfg| cfg.device.os_version_prop).unwrap_or_else(|_| "ro.build.display.id".into());
    let props = skyward_info::installed_props(current)?;
    let installed = skyward_systems::installed_name(&props, &version_prop);
    let state = install::state()?;
    let changed = match state.system {
        Some(_) => install::changed(&state, crate::systems::next_slot()?)?,
        None => false,
    };
    let held = install::held(&state, current)?;
    println!("installed  = {} {}", installed.name, installed.version.as_deref().unwrap_or("(its build says no version)"));
    println!("slot       = {}", current.suffix());
    match &state.system {
        Some(system) => {
            println!("second     = {} {} ({})", system.name, system.version, system.id);
            println!("its root   = {} on {}, {} bytes", system.root.file.display(), system.filesystem, system.root.size);
            println!("its boot   = store entry {}, boot {}, init_boot {}", system.set.entry, short(&system.set.boot), short(&system.set.init_boot));
        }
        None => println!("second     = none installed"),
    }
    println!("starts     = {}", if state.occupied.is_some() { "the second system" } else { "the installed system" });
    println!("boot parts = {held:?}");
    if state.system.is_some() {
        let said = if changed { "the installed system's vendor_boot or dtbo is not what the second system starts with" } else { "no" };
        println!("changed    = {said}");
    }
    match skyward_block::mount::is_mount_point(Path::new("/data"))? {
        true => println!("room       = {} for a root, of {} free in the data partition", size(install::room_now(current)?), size(install::free()?)),
        false => println!("room       = (the data partition is not open; run `data` first)"),
    }
    Ok(())
}

#[cfg(target_os = "android")]
fn systems_install(file: &Path, size: Option<u64>, dry: bool) -> Result<()> {
    use anyhow::{bail, ensure};
    use skyward_systems::install;

    let opened = std::fs::File::open(file).with_context(|| format!("open {}", file.display()))?;
    let mut zip = zip::ZipArchive::new(std::io::BufReader::with_capacity(1 << 20, opened)).with_context(|| format!("read {} as a zip", file.display()))?;
    if !skyward_systems::package::is_system(&zip) {
        bail!("{} is not a second system's package; `identify` says what it is", file.display());
    }
    let contents = skyward_systems::package::read(&mut zip)?;
    println!("the system {} {} ({}), starting {}", contents.manifest.name, contents.manifest.version, contents.manifest.id, contents.manifest.init);
    let state = install::state()?;
    if let Some(other) = &state.system {
        bail!("{} is installed already; take it away first with `systems remove`", other.name);
    }
    if state.switching.is_some() {
        bail!("a switch begun before is not done yet; run `systems resume` first");
    }
    ensure!(skyward_block::mount::is_mount_point(Path::new("/data"))?, "the data partition is not open; run `data` first");
    let slot = skyward_vab::current_slot()?.context("not an A/B phone")?;
    let room = install::room_now(slot)?;
    let init_boot = Path::new(skyward_block::BY_NAME).join(format!("init_boot{}", slot.suffix()));
    if !init_boot.exists() {
        bail!(
            "this phone has no {} partition, and a second system is started from one, so it cannot be installed here; the data partition has {:.1} GB to spare for a root",
            init_boot.display(),
            room as f64 / 1_000_000_000.0
        );
    }
    let offered = install::sizes(contents.least(), room);
    if offered.is_empty() {
        bail!("the data partition has room for {room} bytes, less than the {} the root takes", contents.least());
    }
    let gigabytes: Vec<u64> = offered.iter().map(|bytes| bytes / 1_000_000_000).collect();
    let picked = match size {
        Some(asked) => {
            let bytes = asked * 1_000_000_000;
            ensure!(offered.contains(&bytes), "{asked} GB is not among the sizes there is room for, {gigabytes:?}");
            bytes
        }
        None => offered[0],
    };
    println!("its root takes {} bytes in the data partition, of {} bytes there is room for", picked, room);
    if dry {
        println!("would install it");
        return Ok(());
    }
    let program = Path::new("/").join(skyward_config::ramdisk::SYSTEM_INIT);
    let program = std::fs::read(&program).with_context(|| format!("read {}", program.display()))?;
    let mut told = std::time::Instant::now() - std::time::Duration::from_secs(60);
    install::install(&mut zip, &contents, picked, &program, slot, &mut |step| {
        let (what, last) = match step {
            install::Step::Allocating { done, total } => (format!("setting room aside: {done} of {total} bytes"), done == total),
            install::Step::Writing { done, total } => (format!("writing the root, then reading it back: {done} of {total} bytes"), done == total),
            install::Step::Finishing => ("putting the boot set in the store".to_string(), true),
        };
        if last || told.elapsed().as_secs() >= 10 {
            println!("  {what}");
            told = std::time::Instant::now();
        }
    })?;
    println!("installed; `systems switch {}` has it start next, and a restart starts it", contents.manifest.id);
    Ok(())
}
'''
    mn.write_text(text)

    # A phone that starts its system in one stage has no init_boot
    # partition: chopin is one. The systems page still has to read what room
    # the data partition has, and to say why a second system cannot be
    # started there, instead of failing on a partition the phone has not.
    sy = args.skyward / "crates/skyward-systems/src/install.rs"
    text = sy.read_text()
    old = """        let size = |name: &str| skyward_block::size_bytes(store::partition(by_name(), name, slot));"""
    new = """        let size = |name: &str| -> Result<u64> {
            let at = store::partition(by_name(), name, slot);
            match (skyward_block::size_bytes(&at), at.exists()) {
                (Ok(bytes), _) => Ok(bytes),
                (Err(_), false) => Ok(0),
                (Err(e), true) => Err(e),
            }
        };"""
    if old not in text:
        raise SystemExit(f"{sy}: the room's partition sizes not found")
    text = text.replace(old, new, 1)
    old = """        ensure!(size <= room, "the data partition has room for {room} bytes, less than {size}");"""
    new = """        ensure!(size <= room, "the data partition has room for {room} bytes, less than {size}");
        ensure!(
            store::partition(by_name(), store::INIT_BOOT, slot).exists(),
            "this phone has no init_boot partition, and a second system is started from one: it cannot be installed here"
        );"""
    if old not in text:
        raise SystemExit(f"{sy}: the room's check not found")
    text = text.replace(old, new, 1)
    sy.write_text(text)

    # The recovery's init rules bind the port only once someone has said the
    # adb function's descriptors are written, and the one who says that is
    # adbd, which a sideload stops. Nothing says it again when the sideload
    # hands the port back, so the port it hands back stays dark and the
    # phone has to be restarted by hand. The recovery binds the port itself
    # instead, from what the same rules write, and takes it down itself.
    ffs = args.skyward / "crates/skyward-install/src/ffs.rs"
    text = ffs.read_text()
    old = """use skyward_sys::set_prop;
use skyward_sys::usb::{resting, set};"""
    new = """use skyward_sys::{prop, set_prop};
use skyward_sys::usb::{resting, set};"""
    if old not in text:
        raise SystemExit(f"{ffs}: the USB module's imports not found")
    text = text.replace(old, new, 1)
    old = """use std::time::Duration;"""
    new = """use std::time::{Duration, Instant};"""
    if old not in text:
        raise SystemExit(f"{ffs}: the Duration import not found")
    text = text.replace(old, new, 1)
    old = """/// How long init gets to carry out a change of USB configuration.
const SWITCH: Duration = Duration::from_secs(10);"""
    new = """/// How long init gets to carry out a change of USB configuration.
const SWITCH: Duration = Duration::from_secs(10);

/// The gadget the recovery's init rules offer the port through, and where
/// the adb function lies in it.
const GADGET: &str = "/config/usb_gadget/g1";
const FUNCTION: &str = "ffs.adb";"""
    if old not in text:
        raise SystemExit(f"{ffs}: the switch timeout not found")
    text = text.replace(old, new, 1)
    old = """/// The function's control side: the thread that holds ep0 and answers the
/// computer's control requests there.
pub struct Usb {"""
    new = """/// Write `text` into a file of the gadget, which reads a line: a write
/// without its newline loses its last letter, and the port does not bind.
fn write_gadget(path: &str, text: &str) -> Result<()> {
    std::fs::write(path, format!("{text}\n")).with_context(|| format!("write {path}"))
}

/// Take the adb function off the port's configuration, where it is on it.
fn unlink_function() -> Result<()> {
    let at = format!("{GADGET}/configs/b.1/f1");
    match std::fs::remove_file(&at) {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e).with_context(|| format!("take {at} off the configuration")),
    }
}

/// Offer the port with the adb function, as the recovery's init rules do
/// when the port is to offer adb, but without waiting for someone to say the
/// function's descriptors are written: the rule for sideload waits for that
/// word, and the one who says it is adbd, which a sideload stops.
fn bind() -> Result<()> {
    let controller = prop("sys.usb.controller").unwrap_or_default();
    ensure!(!controller.is_empty(), "the port names no controller to bind to");
    write_gadget(&format!("{GADGET}/idProduct"), "0x4E11")?;
    write_gadget(&format!("{GADGET}/configs/b.1/strings/0x409/configuration"), "adb")?;
    unlink_function()?;
    std::os::unix::fs::symlink(format!("{GADGET}/functions/{FUNCTION}"), format!("{GADGET}/configs/b.1/f1"))
        .context("put the adb function in the configuration")?;
    write_gadget(&format!("{GADGET}/UDC"), &controller).with_context(|| format!("bind the adb function to the port {controller:?}"))
}

/// Take the port down and the adb function off it. The name to write is the
/// empty one: this kernel's configfs looks every other word up as a
/// controller, and the recovery's own rules, which write none, are refused
/// there, leaving the port bound. A port that is down already answers the
/// empty name with no device, which is what it means.
fn unbind() -> Result<()> {
    match write_gadget(&format!("{GADGET}/UDC"), "") {
        Ok(()) => {}
        Err(e) if already_down(&e) => {}
        Err(e) => return Err(e),
    }
    unlink_function()
}

/// Whether `e` is the kernel saying nothing is bound to the port.
fn already_down(e: &anyhow::Error) -> bool {
    e.root_cause().downcast_ref::<io::Error>().and_then(|io| io.raw_os_error()).is_some_and(|code| code == libc::ENODEV)
}

/// Offer the adb function again at rest: adbd takes the function back, and
/// the port is bound with it whether init's own rule for that ran or not.
fn rest(timeout: Duration) -> Result<()> {
    let config = resting();
    set_prop("sys.usb.ffs.ready", "0")?;
    set_prop("sys.usb.config", "none")?;
    set_prop("sys.usb.config", config)?;
    let start = Instant::now();
    while prop("sys.usb.ffs.ready").as_deref() != Some("1") {
        ensure!(start.elapsed() < timeout, "adbd did not take the adb function back in {} ms", timeout.as_millis());
        thread::sleep(Duration::from_millis(20));
    }
    if prop("sys.usb.state").as_deref() == Some(config) {
        return Ok(());
    }
    bind()?;
    set_prop("sys.usb.state", config)
}

/// The function's control side: the thread that holds ep0 and answers the
/// computer's control requests there.
pub struct Usb {"""
    if old not in text:
        raise SystemExit(f"{ffs}: the Usb struct not found")
    text = text.replace(old, new, 1)
    old = """            set(resting(), SWITCH).with_context(|| format!("after {e:#}"))?;"""
    if old not in text:
        raise SystemExit(f"{ffs}: the open's fallback not found")
    new = """            rest(SWITCH).with_context(|| format!("after {e:#}"))?;"""
    text = text.replace(old, new, 1)
    old = """        set_prop("sys.usb.ffs.ready", "1")?;
        set("sideload", SWITCH)?;
        Ok((usb, Endpoints { out, inn, shared }))"""
    new = """        bind()?;
        set_prop("sys.usb.state", "sideload")?;
        Ok((usb, Endpoints { out, inn, shared }))"""
    if old not in text:
        raise SystemExit(f"{ffs}: the sideload's offer not found")
    text = text.replace(old, new, 1)
    old = """    pub fn close(mut self, endpoints: Endpoints) -> Result<()> {
        set("none", SWITCH)?;
        drop(endpoints);
        let answered = self.stop_control();
        drop(self);
        set(resting(), SWITCH)?;
        answered
    }"""
    new = """    pub fn close(mut self, endpoints: Endpoints) -> Result<()> {
        set_prop("sys.usb.ffs.ready", "0")?;
        unbind()?;
        drop(endpoints);
        let answered = self.stop_control();
        drop(self);
        let back = rest(SWITCH);
        answered.and(back)
    }"""
    if old not in text:
        raise SystemExit(f"{ffs}: the close not found")
    text = text.replace(old, new, 1)
    old = """    pub fn open(shared: Arc<Shared>) -> Result<(Usb, Endpoints)> {
        set("none", SWITCH)?;"""
    new = """    pub fn open(shared: Arc<Shared>) -> Result<(Usb, Endpoints)> {
        set("none", SWITCH)?;
        // The port is still bound with the adb function after that: this
        // kernel's configfs refuses the name the recovery's own rule writes
        // there, so the recovery takes the port down itself, before the
        // function is opened.
        unbind().context("take the port down for sideload")?;"""
    if old not in text:
        raise SystemExit(f"{ffs}: the open not found")
    text = text.replace(old, new, 1)
    ffs.write_text(text)

    # Only the edge swipe and the strength slider's release tapped the motor:
    # a tap on a control, a slider dragged, and a dot of the unlock pattern
    # gave nothing, though the phone's own system gives a tap of its own for
    # each. The pages give them too now, through the one effect the shell
    # plays the motor with.
    ui_input = args.skyward / "crates/skyward-ui/src/app/input.rs"
    text = ui_input.read_text()
    old = """                Drag::Press { action: Some(a), .. } => {
                    if let Some(p) = &mut self.row_press {
                        p.lift(now);
                    }
                    fx.extend(self.act(a, now));
                }"""
    new = """                Drag::Press { action: Some(a), .. } => {
                    if let Some(p) = &mut self.row_press {
                        p.lift(now);
                    }
                    // A tap of the motor as the control answers.
                    if self.state.vibrate {
                        fx.push(Effect::Haptic);
                    }
                    fx.extend(self.act(a, now));
                }"""
    if old not in text:
        raise SystemExit(f"{ui_input}: the tap not found")
    text = text.replace(old, new, 1)
    old = """                Drag::Slider(which, track) => {
                    self.set_slider(&t, which, track, x);
                    self.drag = Drag::Slider(which, track);
                }"""
    new = """                Drag::Slider(which, track) => {
                    let was = steps(self.level(which));
                    self.set_slider(&t, which, track, x);
                    // A tap of the motor each time the slider reaches another
                    // tenth of its span, so the finger feels it move without
                    // the motor running all the way.
                    if self.state.vibrate && steps(self.level(which)) != was {
                        fx.push(Effect::Haptic);
                    }
                    self.drag = Drag::Slider(which, track);
                }"""
    if old not in text:
        raise SystemExit(f"{ui_input}: the slider's move not found")
    text = text.replace(old, new, 1)
    old = """                    Some((Action::Pattern, _)) => {
                        self.state.pattern.clear();
                        self.trace(&t, x, y + scroll);
                        Drag::Pattern
                    }"""
    new = """                    Some((Action::Pattern, _)) => {
                        self.state.pattern.clear();
                        self.trace(&t, x, y + scroll);
                        // A tap of the motor as the first dot is taken, as
                        // the pattern lock gives one for each.
                        if self.state.vibrate && !self.state.pattern.is_empty() {
                            fx.push(Effect::Haptic);
                        }
                        Drag::Pattern
                    }"""
    if old not in text:
        raise SystemExit(f"{ui_input}: the pattern's first dot not found")
    text = text.replace(old, new, 1)
    old = """                Drag::Pattern => {
                    self.trace(&t, x, y + scroll);
                    self.drag = Drag::Pattern;
                }"""
    new = """                Drag::Pattern => {
                    let drawn = self.state.pattern.len();
                    self.trace(&t, x, y + scroll);
                    // A tap of the motor for each dot joined.
                    if self.state.vibrate && self.state.pattern.len() != drawn {
                        fx.push(Effect::Haptic);
                    }
                    self.drag = Drag::Pattern;
                }"""
    if old not in text:
        raise SystemExit(f"{ui_input}: the pattern's dots not found")
    text = text.replace(old, new, 1)
    text = text.rstrip() + "\n" + r'''
/// A slider's place in tenths of its span, which the motor taps at.
fn steps(level: f32) -> u32 {
    (level.clamp(0.0, 1.0) * 10.0).round() as u32
}
'''
    text = text.rstrip() + "\n" + r'''
#[cfg(test)]
mod haptic_tests {
    use super::*;
    use crate::app::testing::*;

    #[test]
    fn a_control_answered_taps_the_motor() {
        let (f, i) = (fonts(), info());
        let mut app = App::new(Screen::Settings, W, H, PPD);
        let row = app.frame(&f, &i).hits.iter().find(|h| h.action == Action::Toggle(Switch::Vibrate)).expect("on the settings page").rect;
        let (x, y) = row.centre();
        let mut fx = app.touch(Touch::Down(x, y), &f, 0);
        fx.extend(app.touch(Touch::Up, &f, 0));
        assert!(fx.contains(&Effect::Haptic), "the motor taps as the switch answers");
        // The tap worked the switch, so touch vibration is off for the next
        // one, which is the one that must stay quiet.
        app.state.vibrate = false;
        let mut quiet = app.touch(Touch::Down(x, y), &f, 1000);
        quiet.extend(app.touch(Touch::Up, &f, 1000));
        assert!(!quiet.contains(&Effect::Haptic), "touch vibration off, the motor stays quiet");
    }

    #[test]
    fn a_slider_taps_the_motor_as_it_passes_its_steps() {
        let (f, i) = (fonts(), info());
        let mut app = App::new(Screen::Settings, W, H, PPD);
        let track = app.frame(&f, &i).hits.iter().find(|h| h.action == Action::Slider(Slider::Brightness)).expect("on the settings page").rect;
        let y = track.y + track.h / 2.0;
        app.touch(Touch::Down(track.x + track.w * 0.05, y), &f, 0);
        let mut tapped = 0;
        for step in 1..=8u64 {
            let x = track.x + track.w * (0.05 + 0.1 * step as f32);
            if app.touch(Touch::Move(x, y), &f, step * 16).contains(&Effect::Haptic) {
                tapped += 1;
            }
        }
        assert!(tapped >= 3, "the motor tapped as the slider climbed, {tapped} times");
    }
}
'''
    ui_input.write_text(text)

    dec = args.skyward / "crates/skyward-ui/src/app/decrypt.rs"
    text = dec.read_text()
    text = text.rstrip() + "\n" + r'''
#[cfg(test)]
mod haptic_tests {
    use super::*;
    use crate::app::testing::*;

    #[test]
    fn each_dot_joined_taps_the_motor() {
        let (f, i) = (fonts(), info());
        let mut app = App::new(Screen::Decrypt, W, H, PPD);
        app.data_waiting(Some((0, Keys::Pattern)));
        let (cx, cy, span) = app.frame(&f, &i).pattern.expect("the grid is on the page");
        let dots = widgets::pattern_dots(cx, cy, span);
        let scroll = app.top().1;
        assert!(app.touch(Touch::Down(dots[0].0, dots[0].1 - scroll), &f, 0).contains(&Effect::Haptic), "the first dot taps the motor");
        assert!(app.touch(Touch::Move(dots[1].0, dots[1].1 - scroll), &f, 16).contains(&Effect::Haptic), "and the next one taps it again");
    }
}
'''
    dec.write_text(text)

    # The pages' own checks look at what a control does; the motor's tap is
    # asked for on its own, in the two checks above.
    testing = args.skyward / "crates/skyward-ui/src/app/testing.rs"
    text = testing.read_text()
    old = """    let (x, y) = spot(app, f, i, action);
    let mut fx = app.touch(Touch::Down(x, y), f, now);
    fx.extend(app.touch(Touch::Up, f, now));
    fx
}"""
    new = """    let (x, y) = spot(app, f, i, action);
    let mut fx = app.touch(Touch::Down(x, y), f, now);
    fx.extend(app.touch(Touch::Up, f, now));
    fx.retain(|e| *e != Effect::Haptic);
    fx
}"""
    if old not in text:
        raise SystemExit(f"{testing}: the tap's helper not found")
    text = text.replace(old, new, 1)
    old = """    let (x, y) = widgets::button_rect(&app.theme()).centre();
    let mut fx = app.touch(Touch::Down(x, y), f, now);
    fx.extend(app.touch(Touch::Up, f, now));
    fx
}"""
    new = """    let (x, y) = widgets::button_rect(&app.theme()).centre();
    let mut fx = app.touch(Touch::Down(x, y), f, now);
    fx.extend(app.touch(Touch::Up, f, now));
    fx.retain(|e| *e != Effect::Haptic);
    fx
}"""
    if old not in text:
        raise SystemExit(f"{testing}: the button's helper not found")
    text = text.replace(old, new, 1)
    testing.write_text(text)

    # The checks that watched the motor stay still while a finger moved, or
    # named every effect a button answered with, now see the tap it makes.
    for path, old, new in [
        (
            args.skyward / "crates/skyward-ui/src/app/terminal.rs",
            """        assert_eq!(app.touch(Touch::Up, &f, 150), vec![Effect::StartShell("/data/adb".into())]);""",
            """        assert_eq!(
            app.touch(Touch::Up, &f, 150),
            vec![Effect::Haptic, Effect::StartShell("/data/adb".into())],
            "the button answers, with a tap of the motor"
        );""",
        ),
        (
            args.skyward / "crates/skyward-ui/src/app/prefs.rs",
            """        assert!(app.touch(Touch::Move(track.x + track.w * 0.75, y + 40.0), &f, 0).is_empty());
        assert_eq!(app.panel(0), Some(0.75));""",
            """        // The motor taps at the steps the finger passes, and the panel
        // shows where the slider has got to.
        assert!(app.touch(Touch::Move(track.x + track.w * 0.75, y + 40.0), &f, 0).iter().all(|e| *e == Effect::Haptic));
        assert_eq!(app.panel(0), Some(0.75));""",
        ),
        (
            args.skyward / "crates/skyward-ui/src/app/prefs.rs",
            """        assert!(app.touch(Touch::Move(track.x + track.w * 0.8, y + 40.0), &f, 0).is_empty(), "nothing taps while the finger moves");""",
            """        assert!(
            app.touch(Touch::Move(track.x + track.w * 0.8, y + 40.0), &f, 0).iter().all(|e| *e == Effect::Haptic),
            "each step the finger passes taps the motor"
        );""",
        ),
        (
            args.skyward / "crates/skyward-ui/src/app/terminal.rs",
            """        assert_eq!(app.touch(Touch::Up, &f, 1550), vec![Effect::SaveText { path: "/data/adb/a.txt".into(), text: "ba".into() }]);""",
            """        assert_eq!(
            app.touch(Touch::Up, &f, 1550),
            vec![Effect::Haptic, Effect::SaveText { path: "/data/adb/a.txt".into(), text: "ba".into() }],
            "the button answers, with a tap of the motor"
        );""",
        ),
    ]:
        body = path.read_text()
        if old not in body:
            raise SystemExit(f"{path}: the check for the motor found nothing")
        path.write_text(body.replace(old, new, 1))

    print("patched ui/surface/input/secure/keystore + HIDL keymaster 4.0 + wlan start order + wipe/backup/install/part/files/settings/systems commands + sideload USB bind + taps of the motor")


if __name__ == "__main__":
    main()
