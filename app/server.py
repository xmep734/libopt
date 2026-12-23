"""Library Optimizer web server (stdlib only)."""
import http.cookies, ipaddress, json, os, sys, traceback, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auth, plex, settings  # noqa: E402
from jellyfin import Jellyfin  # noqa: E402
from scanner import Scanner, local_path  # noqa: E402
from v3x import V3X  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
SCANNER = Scanner()
MAX_BODY = 1_000_000  # bytes; settings updates are far smaller


def _private_client(addr):
    """True for LAN / localhost / container-network addresses."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback


def api_get(path, q):
    s = settings.load()
    if path == "/api/settings":
        return settings.public(s)
    if path == "/api/scan":
        return SCANNER.get()
    if path == "/api/results":
        r = settings.read_json("results.json", {"scanned_at": None, "partial": False, "items": []})
        r["dismissed"] = settings.read_json("dismissed.json", [])
        r["saved_answers"] = len(settings.read_json("v3x_raw.json", {}))
        r["saved_answers_backup"] = len(settings.read_json("backup_raw.json", {}))
        return r
    if path == "/api/plex/pin":
        token = plex.check_pin(s["plex"]["client_id"], q.get("id", ["0"])[0])
        if token:
            settings.merge({"plex": {"account_token": token}})
        return {"signed_in": bool(token)}
    if path == "/api/plex/servers":
        if not s["plex"]["account_token"]:
            return {"servers": []}
        return {"servers": [{k: v for k, v in x.items() if k != "token"}
                            for x in plex.servers(s["plex"]["client_id"], s["plex"]["account_token"])]}
    if path == "/api/libraries":
        # Plex and Jellyfin libraries, each with a "ref" (plex:<id> / jf:<id>) used by profiles
        out, errors = [], []
        sources = []
        if s["plex"]["url"] and s["plex"]["token"]:
            sources.append(("plex", "Plex", lambda: plex.Plex(s["plex"]["url"], s["plex"]["token"]).sections()))
        if s["jellyfin"]["url"] and s["jellyfin"]["apikey"]:
            sources.append(("jf", "Jellyfin", lambda: Jellyfin(s["jellyfin"]["url"], s["jellyfin"]["apikey"]).libraries()))
        root = os.path.realpath(s["paths"]["media_root"])
        for prefix, name, read in sources:
            try:
                libs = read()
            except Exception as e:
                errors.append(f"{name}: {e}")
                continue
            for l in libs:
                l.update(ref=f"{prefix}:{l['id']}", source="plex" if prefix == "plex" else "jellyfin", local=[])
                for p in l["paths"]:
                    lp = os.path.realpath(local_path(s, p))
                    l["local"].append({"path": lp, "exists": os.path.isdir(lp),
                                       "in_library_path": lp == root or lp.startswith(root + os.sep)})
                out.append(l)
        if not sources:
            errors.append("No Plex or Jellyfin server set (Settings).")
        return {"libraries": out, "errors": errors}
    return None


def api_post(path, body):
    s = settings.load()
    if path == "/api/settings":
        return settings.public(settings.merge(body))
    if path == "/api/plex/pin":
        pin_id, url = plex.create_pin(s["plex"]["client_id"])
        return {"id": pin_id, "url": url}
    if path == "/api/plex/server":
        uri = body.get("uri", "").strip().rstrip("/")
        token = s["plex"]["account_token"]
        name = body.get("name", "")
        if token:
            for x in plex.servers(s["plex"]["client_id"], token):
                if x["uri"].rstrip("/") == uri:
                    token, name = x["token"], x["name"]
                    break
        if not token:
            raise ValueError("Sign in with Plex first.")
        plex.Plex(uri, token).sections()  # verify before saving
        settings.merge({"plex": {"url": uri, "token": token, "server_name": name}})
        return {"ok": True}
    if path in ("/api/jellyfin/test", "/api/jellyfin/save"):
        # empty or "set" key: the saved one
        url = body.get("url", "").strip().rstrip("/")
        key = body.get("apikey", "").strip()
        key = s["jellyfin"]["apikey"] if key in ("", "set") else key
        if not url or not key:
            raise ValueError("Type the Jellyfin URL and API key.")
        try:
            info = Jellyfin(url, key).info()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ValueError(f"Jellyfin refused this API key (HTTP {e.code}).")
            raise
        except urllib.error.URLError as e:
            raise ValueError(f"Jellyfin not reachable at {url} ({e.reason}).")
        if path == "/api/jellyfin/save":
            settings.merge({"jellyfin": {"url": url, "apikey": key, "server_name": info["name"]}})
        return {"ok": True, **info}
    if path in ("/api/v3x/test", "/api/backup/test"):
        # test what is typed in the form; empty fields fall back to the saved values
        if path == "/api/v3x/test":
            name, saved = "V3X", s["v3x"]
        else:
            saved = next((b for b in s["backups"] if b["id"] == body.get("id")), {})
            name = body.get("name", "").strip() or saved.get("name", "Tracker")
        url = body.get("url", "").strip() or saved.get("url", "")
        key = body.get("apikey", "").strip()
        key = saved.get("apikey", "") if key in ("", "set") else key
        if not key:
            raise ValueError("No API key typed or saved.")
        try:
            res = V3X(url, key, 0).search(t="search", q="test")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ValueError(f"{name} refused this API key (HTTP {e.code}).")
            raise
        return {"ok": True, "results": len(res)}
    if path == "/api/backups/search":
        return SCANNER.search_backups(body.get("key", ""))
    if path == "/api/scan":
        return {"started": SCANNER.start(reapply=bool(body.get("reapply")))}
    if path == "/api/results/clear":
        if SCANNER.get()["running"]:
            raise ValueError("A scan is running; stop it first.")
        for name in ("v3x_raw.json", "backup_raw.json", "results.json"):
            try:
                os.remove(os.path.join(settings.CONFIG_DIR, name))
            except FileNotFoundError:
                pass
        return {"ok": True}
    if path == "/api/scan/stop":
        SCANNER.stop()
        return {"ok": True}
    if path == "/api/dismiss":
        d = set(settings.read_json("dismissed.json", []))
        for k in body.get("keys") or [body["key"]]:
            (d.add if body.get("dismissed", True) else d.discard)(k)
        settings.write_json("dismissed.json", sorted(d))
        return {"ok": True}
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if not self.path.startswith("/api/scan"):
            sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    def _send(self, code, body, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _api(self, fn, *args):
        try:
            r = fn(*args)
            self._send(200, r) if r is not None else self._send(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _signed_in(self):
        c = http.cookies.SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except http.cookies.CookieError:
            return False
        return auth.valid_session(c[auth.COOKIE].value if auth.COOKIE in c else "")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/auth/state":
            return self._send(200, {"set": auth.is_set()})
        signed_in = self._signed_in()
        if u.path.startswith("/api/"):
            if not signed_in:
                return self._send(401, {"error": "Sign in first."})
            return self._api(api_get, u.path, urllib.parse.parse_qs(u.query))
        if u.path in ("/", "/index.html"):
            page = "index.html" if signed_in else "login.html"
            with open(os.path.join(STATIC, page), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        # JSON only: a plain HTML form on another site cannot send this
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self._send(415, {"error": "JSON expected"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send(400, {"error": "invalid Content-Length"})
        if n < 0 or n > MAX_BODY:
            return self._send(413, {"error": "Request too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid JSON"})
        if not isinstance(body, dict):
            return self._send(400, {"error": "JSON object expected"})
        if path.startswith("/api/auth/"):
            return self._auth(path, body)
        if not self._signed_in():
            return self._send(401, {"error": "Sign in first."})
        self._api(api_post, path, body)

    def _auth(self, path, body):
        pw, repeat = str(body.get("password", "")), str(body.get("repeat", ""))
        try:
            if path == "/api/auth/setup":
                # no password yet: only a private client may claim the app
                if not _private_client(self.client_address[0]):
                    return self._send(403, {"error": "First-run setup is only allowed from a private network."})
                return self._send(200, {"ok": True}, cookie=auth.cookie(auth.setup(pw, repeat)))
            if path == "/api/auth/login":
                if not auth.verify(pw):
                    return self._send(403, {"error": "Wrong password."})
                return self._send(200, {"ok": True}, cookie=auth.cookie(auth.new_session()))
            if not self._signed_in():
                return self._send(401, {"error": "Sign in first."})
            if path == "/api/auth/logout":
                return self._send(200, {"ok": True}, cookie=auth.clear_cookie())
            if path == "/api/auth/change":
                token = auth.change(str(body.get("current", "")), pw, repeat)
                return self._send(200, {"ok": True}, cookie=auth.cookie(token))
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "34444"))
    print(f"Library Optimizer on :{port}, config in {settings.CONFIG_DIR}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
