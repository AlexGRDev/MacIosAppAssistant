# MacIosAppAssistant

A web-based tool for patching Fortnite iOS IPAs to run on Apple Silicon Macs.  
Drop an IPA, apply the patches, sign with Sideloadly — done.

---

## Credits & Attribution

**This project is inspired by and built on top of work from [isacucho/FnMacAssistant](https://github.com/isacucho/FnMacAssistant) by [Isacucho](https://github.com/isacucho).**

The PLIST patch list (fullscreen, device family, minimum OS version, file sharing) and the overall patching approach are derived from studying FnMacAssistant's IPA distribution and patch methodology. Credit where it's due — Isacucho did the original research and built the macOS app that proved these patches work.

**The following parts are original work by [code_itsalexito](https://github.com/AlexGRDev):**

- `server.py` — Python HTTP server with CSRF token auth, file upload, patch runner, iTunes version check, dylib discovery, Downloads auto-import
- `patch.py` — pure-Python IPA patcher using `plistlib` + `zipfile` (no external tools, runs on any OS)
- `dylib_inject.py` — pure-Python Mach-O ARM64 `LC_LOAD_WEAK_DYLIB` injector for FAT and thin binaries
- `static/index.html` — full web UI: modal wizard, progress bar, version check, dylib toggle, Discord page

---

## What it patches

| Key | Value | Effect |
|---|---|---|
| `UIRequiresFullScreen` | `false` | Allows windowed mode on Mac |
| `UILaunchToFullScreenByDefaultOnMac` | `false` | Prevents forced fullscreen on launch |
| `NSHighResolutionCapable` | `true` | Enables Retina / HiDPI rendering |
| `UIApplicationSupportsIndirectInputEvents` | `true` | KBM (keyboard + mouse) input support |
| `UIDeviceFamily` | `[1, 2]` | Removes device restriction, enables iPad mode on Mac ARM |
| `MinimumOSVersion` | `10.0` | Removes iOS version gate on sideloaded install |
| `UIFileSharingEnabled` | `true` | Allows file access from Files.app |
| `UISupportsDocumentBrowser` | `true` | Document browser support |

Optionally injects `FnMacBypass.dylib` (from [FnMacUpdateFix](https://github.com/AlexGRDev/FnMacUpdateFix)) via `LC_LOAD_WEAK_DYLIB`.

---

## Requirements

- Python 3.9+
- macOS (Apple Silicon recommended) or Linux/Docker
- [Sideloadly](https://sideloadly.io) or [PlumeImpactor](https://plumeimpactor.com) for signing

---

## Usage

```bash
python3 server.py
# Opens http://127.0.0.1:<port>/?t=<token> in your browser
```

Or with Docker:

```bash
docker compose up
```

### CLI (headless)

```bash
# PLIST patches only
python3 patch.py Fortnite-23.0.ipa

# PLIST + dylib injection
python3 patch.py Fortnite-23.0.ipa path/to/FnMacBypass.dylib
```

Output IPA is saved next to the input as `<name>-patched.ipa`.

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `PORT` | `0` (random) | Server port |
| `HOST` | `127.0.0.1` | Bind address |
| `OUT` | `~/Downloads/MacIosAppAssistant` | Output directory for patched IPAs |
| `DYLIB_DIR` | `~/Documents/Dev/Fortnite/FnMacUpdateFix/builds/public` | Directory scanned for `FnMacBypass-V*.dylib` |

---

## Discord

- **MacIosAppAssistant** — [discord.gg/Ft3Mxxj2H](https://discord.gg/Ft3Mxxj2H)
- **Fortnite Mac** (Isacucho's server) — [discord.gg/qccfkx9FC](https://discord.gg/qccfkx9FC)
