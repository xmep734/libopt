"""Plex: PIN sign-in through plex.tv and library reads from the server."""
import json, re, urllib.parse, urllib.request

PRODUCT = "Library Optimizer"


def _req(url, headers=None, method="GET", timeout=60):
    h = {"Accept": "application/json"}
    h.update(headers or {})
    data = b"" if method == "POST" else None
    req = urllib.request.Request(url, headers=h, method=method, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return json.loads(body) if body else {}


def _tv_headers(cid, token=None):
    h = {"X-Plex-Product": PRODUCT, "X-Plex-Client-Identifier": cid}
    if token:
        h["X-Plex-Token"] = token
    return h


def create_pin(cid):
    p = _req("https://plex.tv/api/v2/pins?strong=true", _tv_headers(cid), "POST")
    url = "https://app.plex.tv/auth#?" + urllib.parse.urlencode(
        {"clientID": cid, "code": p["code"], "context[device][product]": PRODUCT})
    return p["id"], url


def check_pin(cid, pin_id):
    return _req(f"https://plex.tv/api/v2/pins/{int(pin_id)}", _tv_headers(cid)).get("authToken")


def servers(cid, token):
    out = []
    for r in _req("https://plex.tv/api/v2/resources?includeHttps=1", _tv_headers(cid, token)):
        if "server" not in r.get("provides", ""):
            continue
        for c in r.get("connections", []):
            out.append({"name": r["name"], "uri": c["uri"], "local": bool(c.get("local")),
                        "relay": bool(c.get("relay")), "token": r.get("accessToken") or token})
    return out


class Plex:
    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token

    def get(self, path, **params):
        q = urllib.parse.urlencode(params)
        return _req(f"{self.url}{path}{'?' + q if q else ''}", {"X-Plex-Token": self.token})["MediaContainer"]

    def sections(self):
        return [{"id": d["key"], "title": d["title"], "type": d["type"],
                 "paths": [l["path"] for l in d.get("Location", [])]}
                for d in self.get("/library/sections").get("Directory", [])
                if d["type"] in ("movie", "show")]

    def items(self, section_id):
        return self.get(f"/library/sections/{section_id}/all", includeGuids=1).get("Metadata", [])

    def leaves(self, rating_key):
        return self.get(f"/library/metadata/{rating_key}/allLeaves").get("Metadata", [])

    def detail(self, rating_key):
        return self.get(f"/library/metadata/{rating_key}")["Metadata"][0]


LEGACY_AGENTS = {"thetvdb": "tvdb", "themoviedb": "tmdb", "imdb": "imdb", "tvdb": "tvdb", "tmdb": "tmdb"}


def guids(meta):
    ids = {g["id"].split("://")[0]: g["id"].split("://")[1] for g in meta.get("Guid", []) if "://" in g["id"]}
    # legacy agents: com.plexapp.agents.thetvdb://81797?lang=fr
    m = re.match(r"com\.plexapp\.agents\.(\w+)://([^?/]+)", meta.get("guid", ""))
    if m and m.group(1) in LEGACY_AGENTS:
        kind = LEGACY_AGENTS[m.group(1)]
        val = m.group(2)
        if kind == "tvdb" or kind == "tmdb" or val.startswith("tt"):
            ids.setdefault("imdb" if val.startswith("tt") else kind, val)
    return ids
