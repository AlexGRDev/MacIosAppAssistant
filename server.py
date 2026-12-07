#!/usr/bin/env python3
import glob, http.server, json, os, secrets, shutil, subprocess, sys
import tempfile, threading, time, urllib.parse, urllib.request, webbrowser

HERE      = os.path.dirname(os.path.abspath(__file__))
HOST      = os.environ.get("HOST", "127.0.0.1")
PORT      = int(os.environ.get("PORT", "0"))
OUT       = os.environ.get("OUT", os.path.expanduser("~/Downloads/MacIosAppAssistant"))
TOKEN     = os.environ.get("TOKEN") or secrets.token_urlsafe(24)
DYLIB_DIR = os.environ.get("DYLIB_DIR",
            os.path.expanduser("~/Documents/Dev/Fortnite/FnMacUpdateFix/builds/public"))

ARMSTORE_URL = ("https://armconverter.com/store/us/app/fortnite/"
                "id6483539426?bundleId=com.epicgames.FortniteGame")

DOWNLOADS = os.path.expanduser("~/Downloads")
FORTNITE_IPA_GLOB = "Fortnite*.ipa"

_files     = {}
_lock      = threading.Lock()
_last_seen = time.time()
_tmp       = tempfile.mkdtemp(prefix="mcs-")


# ── helpers ───────────────────────────────────────────────────────────────────

def _latest_fortnite_ipa_in_downloads():
    """Return path of most-recently-modified Fortnite IPA in ~/Downloads, or None."""
    matches = glob.glob(os.path.join(DOWNLOADS, FORTNITE_IPA_GLOB))
    if not matches:
        return None
    return max(matches, key=os.path.getmtime)


def _latest_dylib():
    """Return path of the highest-versioned FnMacBypass-V*.dylib, or None."""
    if not os.path.isdir(DYLIB_DIR):
        return None
    matches = sorted(glob.glob(os.path.join(DYLIB_DIR, "FnMacBypass-V*.dylib")))
    return matches[-1] if matches else None


def _latest_store_version(bundle_id="com.epicgames.FortniteGame"):
    """
    Fetch latest published version from the iTunes lookup API.
    Returns version string or None.
    """
    app_id = "6483539426"   # Fortnite iOS
    url    = f"https://itunes.apple.com/us/lookup?id={app_id}&bundleId={bundle_id}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MacIosAppAssistant/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        results = data.get("results", [])
        if results:
            return results[0].get("version", "")
    except Exception:
        pass
    return None


# ── HTTP handler ──────────────────────────────────────────────────────────────

class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def _reply(self, code, body, kind="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def _auth(self, q):
        return secrets.compare_digest(q.get("t", ""), TOKEN)

    def handle_one_request(self):
        global _last_seen
        _last_seen = time.time()
        super().handle_one_request()
        _last_seen = time.time()

    def _route(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, dict(urllib.parse.parse_qsl(u.query))

    # ── GET ──────────────────────────────────────────────────────────────────

    def do_GET(self):
        path, q = self._route()
        if path != "/" or not self._auth(q):
            return self._reply(403, {"error": "Open the app again."})
        with open(os.path.join(HERE, "static", "index.html"), encoding="utf-8") as f:
            self._reply(200, f.read(), "text/html")

    # ── POST ─────────────────────────────────────────────────────────────────

    def do_POST(self):
        path, q = self._route()
        if not self._auth(q):
            return self._reply(403, {"error": "Open the app again."})
        routes = {
            "/upload":          self._upload,
            "/apply":           self._apply,
            "/reveal":          self._reveal,
            "/ping":            lambda _: self._reply(200, {}),
            "/info":            self._info,
            "/latest-version":  self._latest_version,
            "/dylibs":          self._dylibs,
            "/open-store":      self._open_store,
            "/scan-downloads":  self._scan_downloads,
            "/auto-import":     self._auto_import,
        }
        fn = routes.get(path)
        if fn:
            fn(q)
        else:
            self._reply(404, {"error": "Not found"})

    # ── routes ────────────────────────────────────────────────────────────────

    def _upload(self, q):
        name = os.path.basename(q.get("name", ""))
        if not name.lower().endswith(".ipa"):
            return self._reply(400, {"error": "Please choose an .ipa file."})
        folder = os.path.join(_tmp, "ipa")
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        dest = os.path.join(folder, name)
        _files.pop("ipa", None)
        left = int(self.headers.get("Content-Length", 0))
        with open(dest, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    return
                f.write(chunk)
                left -= len(chunk)
        _files["ipa"] = dest
        self._reply(200, {})

    def _info(self, _q):
        """Return bundle_id, version, display_name from the uploaded IPA."""
        if "ipa" not in _files:
            return self._reply(400, {"error": "No IPA uploaded."})
        from patch import read_ipa_info
        bundle_id, version, name = read_ipa_info(_files["ipa"])
        if bundle_id is None:
            return self._reply(400, {"error": "Could not read Info.plist."})
        self._reply(200, {
            "bundle_id":    bundle_id,
            "version":      version,
            "display_name": name,
            "file_size":    os.path.getsize(_files["ipa"]),
        })

    def _latest_version(self, q):
        """Check latest App Store version for the given bundle_id."""
        bundle_id = q.get("bundle_id", "com.epicgames.FortniteGame")
        version   = _latest_store_version(bundle_id)
        if version is None:
            return self._reply(502, {"error": "Could not reach App Store API."})
        self._reply(200, {
            "version":    version,
            "store_url":  ARMSTORE_URL,
        })

    def _dylibs(self, _q):
        """List available FnMacBypass dylibs."""
        if not os.path.isdir(DYLIB_DIR):
            return self._reply(200, {"dylibs": [], "dir": DYLIB_DIR})
        matches = sorted(glob.glob(os.path.join(DYLIB_DIR, "FnMacBypass-V*.dylib")))
        dylibs  = [{"name": os.path.basename(p), "path": p} for p in matches]
        self._reply(200, {"dylibs": dylibs, "latest": dylibs[-1]["name"] if dylibs else None})

    def _open_store(self, _q):
        """Open armconverter store in the user's browser."""
        if sys.platform == "darwin":
            subprocess.run(["open", ARMSTORE_URL])
        self._reply(200, {"url": ARMSTORE_URL})

    def _scan_downloads(self, _q):
        """Check ~/Downloads for the latest Fortnite IPA."""
        p = _latest_fortnite_ipa_in_downloads()
        if p is None:
            return self._reply(200, {"found": False})
        stat = os.stat(p)
        self._reply(200, {
            "found":    True,
            "path":     p,
            "name":     os.path.basename(p),
            "size":     stat.st_size,
            "mtime":    stat.st_mtime,
        })

    def _auto_import(self, q):
        """Import the latest Fortnite IPA from ~/Downloads without uploading."""
        p = _latest_fortnite_ipa_in_downloads()
        if p is None:
            return self._reply(404, {"error": "No Fortnite IPA found in ~/Downloads."})
        folder = os.path.join(_tmp, "ipa")
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        dest = os.path.join(folder, os.path.basename(p))
        shutil.copy2(p, dest)
        _files["ipa"] = dest
        self._reply(200, {"name": os.path.basename(dest), "size": os.path.getsize(dest)})

    def _apply(self, q):
        if "ipa" not in _files:
            return self._reply(400, {"error": "Add an IPA first."})
        if not _lock.acquire(blocking=False):
            return self._reply(409, {"error": "A patch is already running."})

        inject_dylib = q.get("dylib") == "1"
        dylib_path   = _latest_dylib() if inject_dylib else None

        if inject_dylib and not dylib_path:
            _lock.release()
            return self._reply(400, {
                "error": f"No FnMacBypass dylib found in {DYLIB_DIR}. "
                         "Build it first with 'make public' in FnMacUpdateFix."
            })

        try:
            os.makedirs(OUT, exist_ok=True)
            work = tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=OUT)
            ipa  = shutil.copy(_files["ipa"], work)
            snap = (os.stat(ipa).st_mtime_ns, os.stat(ipa).st_size)

            cmd  = [sys.executable, os.path.join(HERE, "patch.py"), ipa]
            if dylib_path:
                cmd.append(dylib_path)

            proc = subprocess.run(
                cmd,
                cwd=work, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=3600,
            )
            log = proc.stdout.decode(errors="replace")[-8_000:]

            new_ipas = [
                n for n in os.listdir(work)
                if n.lower().endswith(".ipa") and os.path.join(work, n) != ipa
            ]
            changed = os.path.exists(ipa) and (os.stat(ipa).st_mtime_ns, os.stat(ipa).st_size) != snap

            if proc.returncode != 0:
                msg = f"Patch failed (code {proc.returncode})."
            elif new_ipas:
                msg = "New IPA created: " + os.path.join(work, new_ipas[0])
                if os.path.exists(ipa):
                    os.remove(ipa)
            elif changed:
                msg = "The patch changed the copy of your IPA: " + ipa
            else:
                msg = "The patch finished, but no new IPA was found in " + work

            self._reply(200, {
                "log":        log + "\n" + msg,
                "dylib_used": os.path.basename(dylib_path) if dylib_path else None,
            })
        except Exception as exc:
            self._reply(500, {"error": str(exc)})
        finally:
            _lock.release()

    def _reveal(self, _q):
        os.makedirs(OUT, exist_ok=True)
        if sys.platform == "darwin":
            subprocess.run(["open", OUT])
        self._reply(200, {})


# ── watchdog + main ───────────────────────────────────────────────────────────

def _watch(server):
    while _lock.locked() or time.time() - _last_seen < 600:
        time.sleep(15)
    shutil.rmtree(_tmp, ignore_errors=True)
    server.shutdown()


def main():
    server       = http.server.ThreadingHTTPServer((HOST, PORT), _Handler)
    actual_port  = server.server_address[1]
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    url          = f"http://{display_host}:{actual_port}/?t={TOKEN}"
    print(f"MacIosAppAssistant → {url}", flush=True)
    if HOST == "127.0.0.1" and "--print" not in sys.argv:
        webbrowser.open(url)
        threading.Thread(target=_watch, args=(server,), daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
