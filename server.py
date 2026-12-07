#!/usr/bin/env python3
"""Local server for MacIosAppAssistant. Listens only on this computer."""
import http.server, json, os, secrets, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.expanduser("~/Downloads/MacIosAppAssistant")
TOKEN = secrets.token_urlsafe(24)
files = {}  # "ipa" / "patch" -> path
lock = threading.Lock()
last_seen = time.time()
upload_dir = tempfile.mkdtemp(prefix="mcs-")

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self, query):
        host = "127.0.0.1:%d" % self.server.server_port
        return self.headers.get("Host") == host and secrets.compare_digest(query.get("t", ""), TOKEN)

    def handle_one_request(self):
        global last_seen
        last_seen = time.time()
        super().handle_one_request()
        last_seen = time.time()

    def parts(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, dict(urllib.parse.parse_qsl(u.query))

    def do_GET(self):
        path, q = self.parts()
        if path != "/" or not self.allowed(q):
            return self.reply(403, {"error": "Open the app again."})
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            self.reply(200, f.read(), "text/html")

    def do_POST(self):
        path, q = self.parts()
        if not self.allowed(q):
            return self.reply(403, {"error": "Open the app again."})
        if path == "/upload":
            return self.upload(q)
        if path == "/apply":
            return self.apply(q)
        if path == "/reveal":
            os.makedirs(OUT, exist_ok=True)
            if sys.platform == "darwin":
                subprocess.run(["open", OUT])
            return self.reply(200, {})
        if path == "/ping":
            return self.reply(200, {})
        self.reply(404, {"error": "Not found"})

    def upload(self, q):
        kind, name = "ipa", os.path.basename(q.get("name", ""))
        if not name.lower().endswith(".ipa"):
            return self.reply(400, {"error": "Please choose an .ipa file."})
        folder = os.path.join(upload_dir, kind)
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        dest, left = os.path.join(folder, name), int(self.headers.get("Content-Length", 0))
        files.pop(kind, None)
        with open(dest, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    return
                f.write(chunk)
                left -= len(chunk)
        files[kind] = dest
        self.reply(200, {})

    def apply(self, q):
        patch = os.path.join(HERE, "patch.sh")
        if "ipa" not in files:
            return self.reply(400, {"error": "Add an IPA first."})
        if not lock.acquire(blocking=False):
            return self.reply(409, {"error": "A patch is already running."})
        try:
            os.makedirs(OUT, exist_ok=True)
            work = tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=OUT)
            ipa = shutil.copy(files["ipa"], work)
            before = os.stat(ipa)
            run = [sys.executable if patch.endswith(".py") else "/bin/bash", patch, ipa]
            p = subprocess.run(run, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=3600)
            log = p.stdout.decode(errors="replace")[-6000:]
            new = [n for n in os.listdir(work) if n.lower().endswith(".ipa") and os.path.join(work, n) != ipa]
            changed = os.path.exists(ipa) and (os.stat(ipa).st_mtime_ns, os.stat(ipa).st_size) != (before.st_mtime_ns, before.st_size)
            if p.returncode != 0:
                msg = "Patch failed (code %d)." % p.returncode
            elif new:
                msg = "New IPA created: " + os.path.join(work, new[0])
                if os.path.exists(ipa):
                    os.remove(ipa)
            elif changed:
                msg = "The patch changed the copy of your IPA: " + ipa
            else:
                msg = "The patch finished, but no new IPA was found in " + work
            self.reply(200, {"log": log + "\n" + msg})
        except Exception as e:
            self.reply(500, {"error": str(e)})
        finally:
            lock.release()

def watch(server):
    while lock.locked() or time.time() - last_seen < 600:
        time.sleep(15)
    shutil.rmtree(upload_dir, ignore_errors=True)
    server.shutdown()

def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = "http://127.0.0.1:%d/?t=%s" % (server.server_port, TOKEN)
    if "--print" in sys.argv:
        print(url, flush=True)
    else:
        webbrowser.open(url)
    threading.Thread(target=watch, args=(server,), daemon=True).start()
    server.serve_forever()

if __name__ == "__main__":
    main()
