#!/usr/bin/env python3
import os, plistlib, sys, zipfile

PATCHES = [
    ("UIRequiresFullScreen",                    False),
    ("UILaunchToFullScreenByDefaultOnMac",      False),
    ("NSHighResolutionCapable",                 True),
    ("UIApplicationSupportsIndirectInputEvents", True),
]


def _fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def patch(ipa_path):
    base     = os.path.splitext(os.path.basename(ipa_path))[0]
    out_path = os.path.join(os.path.dirname(ipa_path), base + "-patched.ipa")

    print(f"Patching {base}...")

    with zipfile.ZipFile(ipa_path, "r") as src:
        plist_name = next(
            (n for n in src.namelist()
             if n.startswith("Payload/") and n.endswith("/Info.plist") and n.count("/") == 2),
            None,
        )
        if not plist_name:
            print("Info.plist not found in IPA.")
            sys.exit(1)

        plist = plistlib.loads(src.read(plist_name))
        print("Applying patches...")
        for key, new_val in PATCHES:
            old_val = plist.get(key, "(absent)")
            plist[key] = new_val
            print(f"CHG|{key}|{_fmt(old_val)}|{_fmt(new_val)}")

        new_plist_bytes = plistlib.dumps(plist, fmt=plistlib.FMT_BINARY)

        print("Repackaging...")
        with zipfile.ZipFile(out_path, "w") as dst:
            for info in src.infolist():
                if info.filename == plist_name:
                    new_info              = zipfile.ZipInfo(info.filename, info.date_time)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    new_info.external_attr = info.external_attr
                    dst.writestr(new_info, new_plist_bytes)
                else:
                    dst.writestr(info, src.read(info.filename))

    print(f"New IPA created: {out_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <file.ipa>", file=sys.stderr)
        sys.exit(1)
    patch(sys.argv[1])
