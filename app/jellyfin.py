"""Jellyfin: API key access to libraries, movies and episodes."""
import json, urllib.parse, urllib.request

import rules


def _res(width, height):
    """Resolution tier from the video size (width first: 1920x800 is still 1080p)."""
    w, h = width or 0, height or 0
    if w >= 3200 or h >= 1800:
        return 2160
    if w >= 1800 or h >= 1000:
        return 1080
    if w >= 1200 or h >= 700:
        return 720
    if w >= 900 or h >= 560:
        return 576
    return 480 if w or h else 0


class Jellyfin:
    def __init__(self, url, apikey):
        self.url, self.key = url.rstrip("/"), apikey

    def get(self, path, **params):
        q = urllib.parse.urlencode(params)
        req = urllib.request.Request(f"{self.url}{path}{'?' + q if q else ''}", headers={
            "Accept": "application/json", "User-Agent": "libopt/1.0",
            "Authorization": f'MediaBrowser Client="libopt", Device="libopt", DeviceId="libopt", Version="1.0", Token="{self.key}"'})
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read()
        return json.loads(body) if body else {}

    def info(self):
        """Authenticated call: checks both the URL and the API key."""
        i = self.get("/System/Info")
        return {"name": i.get("ServerName", ""), "version": i.get("Version", "")}

    def libraries(self):
        out = []
        for f in self.get("/Library/VirtualFolders"):
            kind = {"movies": "movie", "tvshows": "show"}.get(f.get("CollectionType"))
            if kind:
                out.append({"id": f["ItemId"], "title": f["Name"], "type": kind, "paths": f.get("Locations", [])})
        return out

    def items(self, lib_id, kind, fields="Path,MediaSources,ProviderIds,ProductionYear"):
        """All items of one type (Movie, Series, Episode) under a library, in pages."""
        out, start = [], 0
        while True:
            r = self.get("/Items", ParentId=lib_id, Recursive="true", IncludeItemTypes=kind, Fields=fields,
                         StartIndex=start, Limit=500, EnableImages="false", EnableUserData="false")
            out += r.get("Items", [])
            start += 500
            if start >= r.get("TotalRecordCount", 0) or not r.get("Items"):
                return out


def ids(item):
    p = {k.lower(): v for k, v in (item.get("ProviderIds") or {}).items() if v}
    return {k: p[k] for k in ("tmdb", "tvdb", "imdb") if k in p}


def media(source):
    """(audio codes, normalised subtitle codes, resolution) of one media source."""
    audio, subs, res = set(), set(), 0
    for st in source.get("MediaStreams") or []:
        t = st.get("Type")
        if t == "Audio":
            audio.add(st.get("Language") or "und")
        elif t == "Subtitle":
            subs.add(rules.norm_lang(st.get("Language") or "und"))
        elif t == "Video" and not res:
            res = _res(st.get("Width"), st.get("Height"))
    return audio, subs, res
