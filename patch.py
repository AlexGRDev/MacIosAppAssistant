#!/usr/bin/env python3
"""
Patch iOS IPA for Apple Silicon Mac.
Optionally injects FnMacBypass.dylib.

Outputs tagged lines for the server to parse:
  VER|<bundle_id>|<version>
  CHG|<key>|<old>|<new>
"""
import os, plistlib, shutil, sys, tempfile, zipfile

PLIST_PATCHES = [
    # Mac fullscreen compatibility
    ("UIRequiresFullScreen",                     False),
    ("UILaunchToFullScreenByDefaultOnMac",       False),
    ("NSHighResolutionCapable",                  True),
    # KBM / indirect input support
    ("UIApplicationSupportsIndirectInputEvents", True),
    # Remove device restriction (allow iPad family, runs better on Mac ARM)
    ("UIDeviceFamily",                           [1, 2]),
    # Lower minimum iOS version to 10 (removes OS gate on sideloaded install)
    ("MinimumOSVersion",                         "10.0"),
    # File sharing (allow game data access from Files.app)
    ("UIFileSharingEnabled",                     True),
    ("UISupportsDocumentBrowser",                True),
]

DYLIB_RPATH = "@rpath/FnMacBypass.dylib"
FRAMEWORKS  = "Frameworks"


def _fmt(v):
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, list): return str(v)
    return str(v)


def read_ipa_info(ipa_path):
    """Return (bundle_id, version, display_name) or (None, None, None)."""
    try:
        with zipfile.ZipFile(ipa_path, "r") as z:
            pl_name = _find_plist(z)
            if not pl_name:
                return None, None, None
            pl = plistlib.loads(z.read(pl_name))
            return (
                pl.get("CFBundleIdentifier", ""),
                pl.get("CFBundleShortVersionString", pl.get("CFBundleVersion", "")),
                pl.get("CFBundleDisplayName", pl.get("CFBundleName", "")),
            )
    except Exception:
        return None, None, None


def _find_plist(z):
    return next(
        (n for n in z.namelist()
         if n.startswith("Payload/") and n.endswith("/Info.plist") and n.count("/") == 2),
        None,
    )


def patch(ipa_path, dylib_path=None):
    base     = os.path.splitext(os.path.basename(ipa_path))[0]
    out_path = os.path.join(os.path.dirname(ipa_path), base + "-patched.ipa")

    print(f"Opening {base}…")

    with zipfile.ZipFile(ipa_path, "r") as src:
        pl_name = _find_plist(src)
        if not pl_name:
            print("Error: Info.plist not found in IPA.")
            sys.exit(1)

        app_dir = pl_name.rsplit("/", 1)[0]   # Payload/App.app

        plist = plistlib.loads(src.read(pl_name))
        bundle_id = plist.get("CFBundleIdentifier", "")
        version   = plist.get("CFBundleShortVersionString", plist.get("CFBundleVersion", ""))
        print(f"VER|{bundle_id}|{version}")

        print("Patching Info.plist…")
        for key, new_val in PLIST_PATCHES:
            old_val = plist.get(key, "(absent)")
            plist[key] = new_val
            print(f"CHG|{key}|{_fmt(old_val)}|{_fmt(new_val)}")

        new_plist = plistlib.dumps(plist, fmt=plistlib.FMT_BINARY)

        if dylib_path:
            _repack_with_dylib(src, app_dir, pl_name, new_plist, dylib_path, out_path)
        else:
            _repack_plist_only(src, pl_name, new_plist, out_path)

    print(f"New IPA created: {out_path}")


def _repack_plist_only(src, pl_name, new_plist, out_path):
    print("Repackaging…")
    with zipfile.ZipFile(out_path, "w") as dst:
        for info in src.infolist():
            if info.filename == pl_name:
                ni = zipfile.ZipInfo(info.filename, info.date_time)
                ni.compress_type = zipfile.ZIP_DEFLATED
                ni.external_attr = info.external_attr
                dst.writestr(ni, new_plist)
            else:
                dst.writestr(info, src.read(info.filename))


def _repack_with_dylib(src, app_dir, pl_name, new_plist, dylib_path, out_path):
    import dylib_inject

    plist_data = plistlib.loads(new_plist)
    exe_name   = plist_data.get("CFBundleExecutable", "")
    if not exe_name:
        print("Warning: CFBundleExecutable missing; skipping dylib injection.")
        _repack_plist_only(src, pl_name, new_plist, out_path)
        return

    binary_zip_path = f"{app_dir}/{exe_name}"
    dylib_zip_path  = f"{app_dir}/{FRAMEWORKS}/{os.path.basename(dylib_path)}"

    tmpdir = tempfile.mkdtemp(prefix="mcs-inject-")
    try:
        binary_local = os.path.join(tmpdir, exe_name)
        with open(binary_local, "wb") as f:
            f.write(src.read(binary_zip_path))
        os.chmod(binary_local, 0o755)

        print(f"Injecting {os.path.basename(dylib_path)}…")
        injected = dylib_inject.inject(binary_local, DYLIB_RPATH)
        if injected:
            print(f"CHG|LC_LOAD_WEAK_DYLIB|(absent)|{DYLIB_RPATH}")
        else:
            print(f"CHG|LC_LOAD_WEAK_DYLIB|already present|{DYLIB_RPATH}")

        binary_data = open(binary_local, "rb").read()
        dylib_data  = open(dylib_path, "rb").read()

        print("Repackaging with dylib…")
        with zipfile.ZipFile(out_path, "w") as dst:
            for info in src.infolist():
                if info.filename == pl_name:
                    ni = zipfile.ZipInfo(info.filename, info.date_time)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = info.external_attr
                    dst.writestr(ni, new_plist)
                elif info.filename == binary_zip_path:
                    ni = zipfile.ZipInfo(info.filename, info.date_time)
                    ni.compress_type = zipfile.ZIP_STORED
                    ni.external_attr = info.external_attr | (0o755 << 16)
                    dst.writestr(ni, binary_data)
                else:
                    dst.writestr(info, src.read(info.filename))
            # Inject dylib into Frameworks/
            ni = zipfile.ZipInfo(dylib_zip_path)
            ni.compress_type = zipfile.ZIP_STORED
            ni.external_attr = (0o755 << 16)
            dst.writestr(ni, dylib_data)

        print(f"Dylib added → {dylib_zip_path}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <file.ipa> [dylib.dylib]", file=sys.stderr)
        sys.exit(1)
    patch(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
