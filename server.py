#!/usr/bin/env python3
import http.server, json, os, secrets, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, webbrowser

HERE   = os.path.dirname(os.path.abspath(__file__))
HOST   = os.environ.get("HOST", "127.0.0.1")
PORT   = int(os.environ.get("PORT", "0"))
OUT    = os.environ.get("OUT", os.path.expanduser("~/Downloads/MacIosAppAssistant"))
TOKEN  = os.environ.get("TOKEN") or secrets.token_urlsafe(24)

_files      = {}
_lock       = threading.Lock()
_last_seen  = time.time()
_upload_dir = tempfile.mkdtemp(prefix="mcs-")


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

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

    def do_GET(self):
        path, q = self._route()
        if path != "/" or not self._auth(q):
            return self._reply(403, {"error": "Open the app again."})
        with open(os.path.join(HERE, "static", "index.html"), encoding="utf-8") as f:
            self._reply(200, f.read(), "text/html")

    def do_POST(self):
        path, q = self._route()
        if not self._auth(q):
            return self._reply(403, {"error": "Open the app again."})
        routes = {
            "/upload": self._upload,
            "/apply":  self._apply,
            "/reveal": self._reveal,
            "/ping":   lambda _q: self._reply(200, {}),
        }
        fn = routes.get(path)
        if fn:
            fn(q)
        else:
            self._reply(404, {"error": "Not found"})

    def _upload(self, q):
        name = os.path.basename(q.get("name", ""))
        if not name.lower().endswith(".ipa"):
            return self._reply(400, {"error": "Please choose an .ipa file."})
        folder = os.path.join(_upload_dir, "ipa")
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

    def _apply(self, q):
        if "ipa" not in _files:
            return self._reply(400, {"error": "Add an IPA first."})
        if not _lock.acquire(blocking=False):
            return self._reply(409, {"error": "A patch is already running."})
        try:
            os.makedirs(OUT, exist_ok=True)
            work = tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=OUT)
            ipa  = shutil.copy(_files["ipa"], work)
            snap = (os.stat(ipa).st_mtime_ns, os.stat(ipa).st_size)
            proc = subprocess.run(
                [sys.executable, os.path.join(HERE, "patch.py"), ipa],
                cwd=work, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=3600,
            )
            log      = proc.stdout.decode(errors="replace")[-6_000:]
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
            self._reply(200, {"log": log + "\n" + msg})
        except Exception as exc:
            self._reply(500, {"error": str(exc)})
        finally:
            _lock.release()

    def _reveal(self, q):
        os.makedirs(OUT, exist_ok=True)
        if sys.platform == "darwin":
            subprocess.run(["open", OUT])
        self._reply(200, {})


def _watch(server):
    while _lock.locked() or time.time() - _last_seen < 600:
        time.sleep(15)
    shutil.rmtree(_upload_dir, ignore_errors=True)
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
