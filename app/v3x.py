"""Torznab client (V3X and backup trackers)."""
import time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

NS = {"t": "http://torznab.com/schemas/2015/feed"}


class V3X:
    def __init__(self, url, apikey, delay=1.0):
        self.url, self.key, self.delay = url, apikey, float(delay)
        self._last = 0.0
        self._cache = {}
        self.requests = 0  # real calls to the indexer (cache hits not counted)

    def search(self, **params):
        params = {k: v for k, v in params.items() if v not in (None, "")}
        ck = tuple(sorted(params.items()))
        if ck in self._cache:
            return self._cache[ck]
        wait = self.delay - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        q = urllib.parse.urlencode({**params, "apikey": self.key, "limit": 100})
        # some trackers behind Cloudflare reject Python's default User-Agent (HTTP 403)
        req = urllib.request.Request(f"{self.url}?{q}", headers={"User-Agent": "libopt/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            root = ET.fromstring(r.read())
        self._last = time.time()
        self.requests += 1
        out = []
        for it in root.iter("item"):
            a = {}
            for x in it.findall("t:attr", NS):
                a.setdefault(x.get("name"), []).append(x.get("value"))
            out.append({
                "title": it.findtext("title") or "",
                "size": int(it.findtext("size") or 0) / 1e9,
                "seeders": int((a.get("seeders") or ["0"])[0]),
                "languages": a.get("language", []),
                "tmdb": (a.get("tmdbid") or [""])[0],
                "tvdb": (a.get("tvdbid") or [""])[0],
                "imdb": (a.get("imdbid") or [""])[0],
                "link": it.findtext("comments") or it.findtext("guid") or "",
            })
        self._cache[ck] = out
        return out
