"""Background scan: Plex + Jellyfin inventory -> V3X search (backup trackers if needed) -> rule evaluation -> results.json."""
import os, threading, time, traceback
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import jellyfin as jf
import rules, settings
from jellyfin import Jellyfin
from plex import Plex, guids
from v3x import V3X


DATA = "/data"


def local_path(s, p):
    """Where a Plex path is in this container: the path itself, else /data + the
    path, dropping leading folders until it exists (Plex /media/x -> /data/media/x)."""
    if os.path.exists(p):
        return p
    parts = p.strip("/").split("/")
    for i in range(len(parts)):
        c = os.path.join(DATA, *parts[i:])
        if os.path.exists(c):
            return c
    return p


def in_scope(s, plex_path):
    root = os.path.realpath(s["paths"]["media_root"])
    lp = os.path.realpath(local_path(s, plex_path))
    return (lp == root or lp.startswith(root + os.sep)) and os.path.exists(lp)


_dirs = {}


def files_of(s, paths):
    """Real paths of the files in this container (folders resolved once each), used to
    find Plex and Jellyfin items that are the same files."""
    out = []
    for p in paths:
        d, name = os.path.split(p)
        if d not in _dirs:
            _dirs[d] = os.path.realpath(local_path(s, d))
        out.append(os.path.join(_dirs[d], name))
    return out


def streams(md):
    audio, subs = set(), set()
    for p in md.get("Part", []):
        for st in p.get("Stream", []):
            code = st.get("languageCode") or "und"
            if st.get("streamType") == 2:
                audio.add(code)
            elif st.get("streamType") == 3:
                subs.add(rules.norm_lang(code))
    return audio, subs


class Scanner:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.stop_flag = False
        self.plex_skipped = set()
        self.status = {"running": False, "phase": "idle", "done": 0, "total": 0, "current": "",
                       "started": None, "finished": None, "error": "", "matched": 0, "skipped": {}, "errors": 0}

    # ---- control -------------------------------------------------------
    def start(self, reapply=False):
        """reapply=False: full scan (searches V3X). reapply=True: rebuild results from the
        stored V3X answers with the current profiles; no V3X search."""
        with self.lock:
            if self.thread and self.thread.is_alive():
                return False
            self.stop_flag = False
            self.thread = threading.Thread(target=self._run, args=(reapply,), daemon=True)
            self.thread.start()
            return True

    def stop(self):
        self.stop_flag = True

    def get(self):
        with self.lock:
            return dict(self.status, skipped=dict(self.status["skipped"]))

    def _set(self, **kw):
        with self.lock:
            self.status.update(kw)

    def _skip(self, reason):
        with self.lock:
            self.status["skipped"][reason] = self.status["skipped"].get(reason, 0) + 1

    # ---- main ----------------------------------------------------------
    def _run(self, reapply):
        self._set(running=True, phase="Reading libraries", mode="reapply" if reapply else "scan", done=0, total=0,
                  current="", error="", matched=0, skipped={}, errors=0, started=time.time(), finished=None)
        try:
            s = settings.load()
            _dirs.clear()
            self.plex_skipped = set()
            has_plex = bool(s["plex"]["url"] and s["plex"]["token"])
            has_jf = bool(s["jellyfin"]["url"] and s["jellyfin"]["apikey"])
            if not has_plex and not has_jf:
                raise RuntimeError("Neither Plex nor Jellyfin is configured (Settings).")
            if not reapply and not s["v3x"]["apikey"]:
                raise RuntimeError("V3X API key is missing (Settings → V3X).")
            if not os.path.isdir(s["paths"]["media_root"]):
                raise RuntimeError(f"Library path {s['paths']['media_root']} not found in the container.")
            v3x = V3X(s["v3x"]["url"], s["v3x"]["apikey"], s["v3x"]["delay"])
            clients = {b["id"]: V3X(b["url"], b["apikey"], b["delay"]) for b in s["backups"] if b["apikey"]}
            bstore = settings.read_json("backup_raw.json", {})  # item key -> {"manual", "raw": {tracker id: raw}}
            backup_searched = 0
            profiles = {p["name"]: p for p in s["profiles"]}
            raw_store = settings.read_json("v3x_raw.json", {})
            prev = settings.read_json("results.json", {})
            owner = {l: p for p in s["profiles"] for l in p["libraries"]}
            secs = []
            if has_plex:
                plex = Plex(s["plex"]["url"], s["plex"]["token"])
                secs += [("plex", plex, sec, owner[f"plex:{sec['id']}"]) for sec in plex.sections()
                         if f"plex:{sec['id']}" in owner]
            if has_jf:
                jelly = Jellyfin(s["jellyfin"]["url"], s["jellyfin"]["apikey"])
                secs += [("jellyfin", jelly, sec, owner[f"jf:{sec['id']}"]) for sec in jelly.libraries()
                         if f"jf:{sec['id']}" in owner]
            found = {"plex": [], "jellyfin": []}
            for si, (src, client, sec, prof) in enumerate(secs, 1):
                if self.stop_flag:
                    continue
                name = "Plex" if src == "plex" else "Jellyfin"
                self._set(current=f"{name}: {sec['title']} ({si}/{len(secs)})")
                if src == "plex":
                    got = (self._movies if sec["type"] == "movie" else self._shows)(client, s, sec, prof)
                else:
                    got = (self._jf_movies if sec["type"] == "movie" else self._jf_shows)(client, s, sec, prof)
                for it in got:
                    it["sources"] = [src]
                found[src] += got
            items = self._merge(found["plex"], found["jellyfin"])
            items.sort(key=lambda i: -i["cur_gb"])
            self._set(phase="Re-applying rules" if reapply else "Checking items", total=len(items), searched=0, backup_searched=0)
            results, searched, reused, not_searched = [], 0, 0, 0

            def save(partial):
                if reapply:
                    self._save(results, {**{k: prev.get(k) for k in ("scanned_at", "searched", "searches", "reused",
                                                                     "backup_searched", "backup_searches")},
                                         "partial": prev.get("partial", False), "reapplied_at": time.time(),
                                         "not_searched": not_searched})
                else:
                    settings.write_json("v3x_raw.json", raw_store)
                    settings.write_json("backup_raw.json", bstore)
                    self._save(results, {"scanned_at": time.time(), "partial": partial, "searched": searched,
                                         "searches": v3x.requests, "reused": reused, "reapplied_at": None,
                                         "not_searched": 0, "backup_searched": backup_searched,
                                         "backup_searches": sum(c.requests for c in clients.values())})

            for n, it in enumerate(items, 1):
                if self.stop_flag:
                    break
                self._set(done=n - 1, current=it["label"])
                if it["key"] in raw_store:          # searched before: never sent to V3X again
                    raw = raw_store[it["key"]]["raw"]
                    reused += 1
                elif reapply:
                    not_searched += 1
                    continue
                else:
                    try:
                        raw = self._fetch(v3x, it)
                    except Exception as e:  # keep going on single failures
                        self._set(errors=self.get()["errors"] + 1, error=f"{it['label']}: {e}")
                        continue
                    raw_store[it["key"]] = {"at": time.time(), "raw": raw}
                    searched += 1
                    self._set(searched=searched)
                    if searched % 20 == 0:
                        save(True)
                prof = profiles[it["profile"]]
                cands = self._evaluate(it, raw, prof, "V3X")
                entry = bstore.get(it["key"], {})
                if entry.get("manual"):             # searched by hand: backup releases listed first
                    it["backup_manual"] = True
                    cands = self._backup_cands(it, entry, prof, s["backups"]) + cands
                elif not cands:                     # backups, in order, only when V3X has nothing valid
                    hit = False
                    for b in s["backups"]:
                        braw = entry.get("raw", {}).get(b["id"])
                        if braw is None and b["id"] in clients and not reapply:
                            try:
                                braw = self._fetch(clients[b["id"]], it, tvdb=b["tvdb"], imdb=True)
                            except Exception as e:
                                self._set(errors=self.get()["errors"] + 1, error=f"{it['label']} ({b['name']}): {e}")
                                continue
                            entry = bstore.setdefault(it["key"], {"raw": {}})
                            entry["raw"][b["id"]] = braw
                            entry["at"] = time.time()
                            if not hit:
                                hit = True
                                backup_searched += 1
                                self._set(backup_searched=backup_searched)
                        if braw:
                            cands = self._evaluate(it, braw, prof, b["name"], tvdb=b["tvdb"], imdb=True)
                            if cands:
                                break
                if cands:
                    it["candidates"] = cands
                    it["save_gb"] = cands[0]["save_gb"]
                    results.append(it)
                    self._set(matched=len(results))
            save(bool(self.stop_flag))
            self._set(phase="stopped" if self.stop_flag else "done",
                      done=self.get()["done"] if self.stop_flag else len(items))
        except Exception as e:
            traceback.print_exc()
            self._set(phase="failed", error=str(e))
        finally:
            self._set(running=False, finished=time.time(), current="")

    def _backup_cands(self, it, entry, prof, backups):
        out = []
        for b in backups:
            if b["id"] in entry.get("raw", {}):
                out += self._evaluate(it, entry["raw"][b["id"]], prof, b["name"], tvdb=b["tvdb"], imdb=True)
        return out

    def search_backups(self, key):
        """Manual search of every backup tracker for one result row (even if V3X has releases).
        Their releases are listed first, and kept on later scans / re-applies."""
        if self.get()["running"]:
            raise ValueError("A scan is running; wait for it to finish.")
        s = settings.load()
        backups = [b for b in s["backups"] if b["apikey"]]
        if not backups:
            raise ValueError("No backup tracker with an API key (Settings → Backup trackers).")
        res = settings.read_json("results.json", {"items": []})
        it = next((i for i in res["items"] if i["key"] == key), None)
        if not it:
            raise ValueError("Item not found in the results.")
        prof = next((p for p in s["profiles"] if p["name"] == it["profile"]), None)
        if not prof:
            raise ValueError(f"Profile {it['profile']} no longer exists.")
        entry, report = {"at": time.time(), "manual": True, "raw": {}}, []
        for b in backups:
            try:
                raw = self._fetch(V3X(b["url"], b["apikey"], 0), it, tvdb=b["tvdb"], imdb=True)
            except Exception as e:
                report.append({"name": b["name"], "error": str(e)})
                continue
            entry["raw"][b["id"]] = raw
            passing = self._evaluate(it, raw, prof, b["name"], tvdb=b["tvdb"], imdb=True)
            report.append({"name": b["name"], "releases": len(raw), "passing": len(passing)})
        store = settings.read_json("backup_raw.json", {})
        store[key] = entry
        settings.write_json("backup_raw.json", store)
        v3x_raw = settings.read_json("v3x_raw.json", {}).get(key, {}).get("raw", [])
        cands = self._backup_cands(it, entry, prof, s["backups"]) + self._evaluate(it, v3x_raw, prof, "V3X")
        if cands:
            it.update(candidates=cands, save_gb=cands[0]["save_gb"], backup_manual=True)
            settings.write_json("results.json", res)
        return {"trackers": report}

    def _save(self, results, meta):
        # a show with a whole-series match: its season matches are not listed
        series = {r["key"].split(":")[1] for r in results if r["key"].startswith("series:")}
        items = [r for r in results if not (r["key"].startswith("season:") and r["key"].split(":")[1] in series)]
        items.sort(key=lambda r: -r["save_gb"])
        settings.write_json("results.json", {**meta, "items": items})

    # ---- inventory -----------------------------------------------------
    def _base(self, sec, prof, meta, kind):
        ids = guids(meta)
        return {"kind": kind, "library": sec["title"], "profile": prof["name"], "title": meta.get("title", ""),
                "year": meta.get("year", ""), "tmdb": ids.get("tmdb", ""), "tvdb": ids.get("tvdb", ""),
                "imdb": ids.get("imdb", "")}

    def _finish(self, it, prof, audio_codes, subs, filename, res):
        audio, src = rules.current_audio(audio_codes, filename, prof["assumed_audio"])
        want = {rules.norm_lang(a) for a in prof["current_audio_any_of"]}
        if want and audio and not (set(audio) & want):
            self._skip("current audio not in profile list")
            if ":jf-" not in it["key"]:  # Plex skipped these files: the same files on Jellyfin are skipped too
                self.plex_skipped.update((it["kind"], it.get("season"), f) for f in it.get("_files", []))
            return None
        flags = []
        if src != "plex":
            flags.append(f"audio from {src}")
        missing = [x for x in prof["required_subs"] if rules.norm_lang(x) not in subs]
        if missing:
            flags.append("current lacks " + "+".join(missing) + " subs")
        it.update(audio=audio, audio_src=src, subs=sorted(subs - {"und"}), file=os.path.basename(filename),
                  cur_res=res, flags=flags)
        return it

    def _movies(self, plex, s, sec, prof):
        wanted = []
        for m in plex.items(sec["id"]):
            for md in m.get("Media", []):
                parts = md.get("Part", [])
                gb = sum(p.get("size", 0) for p in parts) / 1e9
                if not parts or gb < prof["min_file_gb"]:
                    continue
                if not in_scope(s, parts[0]["file"]):
                    self._skip("outside mounted folder")
                    continue
                wanted.append((m, md["id"], gb))

        def build(w):
            m, mid, gb = w
            d = plex.detail(m["ratingKey"])
            md = next((x for x in d.get("Media", []) if x["id"] == mid), None)
            if not md:
                return None
            audio, subs = streams(md)
            it = self._base(sec, prof, m, "movie")
            it.update(key=f"movie:{m['ratingKey']}:{mid}", label=f"{it['title']} ({it['year']})",
                      cur_gb=round(gb, 2), episodes=None, season=None,
                      _files=files_of(s, [p["file"] for p in md["Part"]]))
            return self._finish(it, prof, audio, subs, md["Part"][0]["file"], rules.res_of(md.get("videoResolution")))

        with ThreadPoolExecutor(8) as ex:
            return [i for i in ex.map(build, wanted) if i]

    def _shows(self, plex, s, sec, prof):
        shows = plex.items(sec["id"])

        def build(sh):
            out = []
            seasons = defaultdict(list)
            for ep in plex.leaves(sh["ratingKey"]):
                for md in ep.get("Media", []):
                    seasons[ep.get("parentIndex", 0)].append((ep, md))
            samples = {}

            def season_info(lst):
                parts = [p for _, md in lst for p in md.get("Part", [])]
                gb = sum(p.get("size", 0) for p in parts) / 1e9
                res = Counter(rules.res_of(md.get("videoResolution")) for _, md in lst).most_common(1)[0][0]
                return parts, gb, res

            def sample(n, lst):
                if n not in samples:
                    ep, md = lst[0]
                    d = plex.detail(ep["ratingKey"])
                    dm = next((x for x in d.get("Media", []) if x["id"] == md["id"]), d.get("Media", [{}])[0])
                    samples[n] = streams(dm)
                return samples[n]

            total, scoped = 0.0, []
            for n, lst in sorted(seasons.items()):
                parts, gb, res = season_info(lst)
                total += gb
                if not parts or not in_scope(s, parts[0]["file"]):
                    self._skip("outside mounted folder")
                    continue
                scoped.append(n)
                if n == 0 or not prof["season_packs"] or gb < prof["min_file_gb"]:
                    continue
                audio, subs = sample(n, lst)
                it = self._base(sec, prof, sh, "season")
                it.update(key=f"season:{sh['ratingKey']}:{n}", label=f"{it['title']} S{n:02d}", season=n,
                          episodes=len({ep['ratingKey'] for ep, _ in lst}), cur_gb=round(gb, 2),
                          _files=files_of(s, [p["file"] for p in parts]))
                it = self._finish(it, prof, audio, subs, parts[0]["file"], res)
                if it:
                    out.append(it)
            regular = [n for n in scoped if n]
            if prof["complete_series"] and len(regular) > 1 and total >= prof["min_file_gb"]:
                first = regular[0]
                parts, _, res = season_info(seasons[first])
                audio, subs = sample(first, seasons[first])
                it = self._base(sec, prof, sh, "series")
                it.update(key=f"series:{sh['ratingKey']}", label=f"{it['title']} (complete)", season=None,
                          episodes=sum(len(seasons[n]) for n in regular), seasons=len(regular), cur_gb=round(total, 2),
                          _files=files_of(s, [p["file"] for n in regular for _, md in seasons[n]
                                                for p in md.get("Part", [])]))
                it = self._finish(it, prof, audio, subs, parts[0]["file"], res)
                if it:
                    out.append(it)
            return out

        with ThreadPoolExecutor(6) as ex:
            return [i for lst in ex.map(build, shows) for i in lst]

    def _merge(self, plex_items, jf_items):
        """One row per title: a Jellyfin item that is the same files as a Plex item is
        merged into it (Plex key and profile kept; a different Jellyfin profile is flagged)."""
        by_file = {}
        for it in plex_items:
            for f in it.pop("_files", []):
                by_file.setdefault((it["kind"], it.get("season"), f), it)
        out = list(plex_items)
        for it in jf_items:
            files = it.pop("_files", [])
            keys = [(it["kind"], it.get("season"), f) for f in files]
            p = next((by_file[k] for k in keys if k in by_file), None)
            if not p and any(k in self.plex_skipped for k in keys):
                continue
            if not p:
                out.append(it)
                continue
            p["sources"] = ["plex", "jellyfin"]
            if it["library"] != p["library"]:
                p["jf_library"] = it["library"]
            if it["profile"] != p["profile"]:
                p["flags"].append(f"Jellyfin library uses profile {it['profile']} (Plex's {p['profile']} applied)")
            for k in ("tmdb", "tvdb", "imdb"):  # fill IDs Plex lacks (e.g. "none" agent)
                if not p[k] and it[k]:
                    p[k] = it[k]
        return out

    def _jf_base(self, sec, prof, item, kind):
        ids = jf.ids(item)
        return {"kind": kind, "library": sec["title"], "profile": prof["name"], "title": item.get("Name", ""),
                "year": item.get("ProductionYear") or "", "tmdb": ids.get("tmdb", ""), "tvdb": ids.get("tvdb", ""),
                "imdb": ids.get("imdb", "")}

    def _jf_movies(self, client, s, sec, prof):
        out = []
        for m in client.items(sec["id"], "Movie"):
            for src in m.get("MediaSources") or []:
                path, gb = src.get("Path") or m.get("Path") or "", (src.get("Size") or 0) / 1e9
                if not path or gb < prof["min_file_gb"]:
                    continue
                if not in_scope(s, path):
                    self._skip("outside mounted folder")
                    continue
                audio, subs, res = jf.media(src)
                it = self._jf_base(sec, prof, m, "movie")
                it.update(key=f"movie:jf-{m['Id']}:{src.get('Id', '')}", label=f"{it['title']} ({it['year']})",
                          cur_gb=round(gb, 2), episodes=None, season=None, _files=files_of(s, [path]))
                it = self._finish(it, prof, audio, subs, path, res)
                if it:
                    out.append(it)
        return out

    def _jf_shows(self, client, s, sec, prof):
        shows = {x["Id"]: x for x in client.items(sec["id"], "Series", "ProviderIds,ProductionYear")}
        eps = defaultdict(lambda: defaultdict(list))  # series id -> season -> [(episode, media source)]
        for ep in client.items(sec["id"], "Episode", "Path,MediaSources"):
            if ep.get("LocationType") == "Virtual" or ep.get("SeriesId") not in shows:
                continue
            for src in ep.get("MediaSources") or []:
                if src.get("Path"):
                    eps[ep["SeriesId"]][ep.get("ParentIndexNumber") or 0].append((ep, src))
        out = []
        for sid, seasons in eps.items():
            sh = shows[sid]
            total, scoped = 0.0, []

            def info(lst):
                gb = sum((src.get("Size") or 0) for _, src in lst) / 1e9
                res = Counter(jf.media(src)[2] for _, src in lst).most_common(1)[0][0]
                return [src["Path"] for _, src in lst], gb, res

            for n, lst in sorted(seasons.items()):
                paths, gb, res = info(lst)
                total += gb
                if not in_scope(s, paths[0]):
                    self._skip("outside mounted folder")
                    continue
                scoped.append(n)
                if n == 0 or not prof["season_packs"] or gb < prof["min_file_gb"]:
                    continue
                audio, subs, _ = jf.media(lst[0][1])
                it = self._jf_base(sec, prof, sh, "season")
                it.update(key=f"season:jf-{sid}:{n}", label=f"{it['title']} S{n:02d}", season=n,
                          episodes=len({ep["Id"] for ep, _ in lst}), cur_gb=round(gb, 2), _files=files_of(s, paths))
                it = self._finish(it, prof, audio, subs, paths[0], res)
                if it:
                    out.append(it)
            regular = [n for n in scoped if n]
            if prof["complete_series"] and len(regular) > 1 and total >= prof["min_file_gb"]:
                paths, _, res = info(seasons[regular[0]])
                audio, subs, _ = jf.media(seasons[regular[0]][0][1])
                it = self._jf_base(sec, prof, sh, "series")
                it.update(key=f"series:jf-{sid}", label=f"{it['title']} (complete)", season=None,
                          episodes=sum(len(seasons[n]) for n in regular), seasons=len(regular), cur_gb=round(total, 2),
                          _files=files_of(s, [src["Path"] for n in regular for _, src in seasons[n]]))
                it = self._finish(it, prof, audio, subs, paths[0], res)
                if it:
                    out.append(it)
        return out

    # ---- search ------------------------------------------------------
    @staticmethod
    def _id_param(it, tvdb, imdb):
        """Search parameter: the best ID the tracker supports, else the name.
        TV: tvdbid > tmdbid > imdbid; movies: tmdbid > imdbid."""
        order = (["tvdb"] if tvdb and it["kind"] != "movie" else []) + ["tmdb"] + (["imdb"] if imdb else [])
        for k in order:
            if it.get(k):
                return {k + "id": it[k]}
        return {"q": f"{it['title']} {it['year']}" if it["kind"] == "movie" else it["title"]}

    def _fetch(self, v3x, it, tvdb=True, imdb=False):
        """Tracker results that are the same title (ID / season / complete-series checks).
        Stored as-is so rules can be re-applied later without searching again.
        V3X: tvdb=True, imdb=False. Backups: per tracker settings, imdb=True."""
        idp = self._id_param(it, tvdb, imdb)
        if it["kind"] == "movie":
            res = v3x.search(t="movie", **idp)
        else:
            if it["kind"] == "season":
                res = [c for c in v3x.search(t="tvsearch", season=it["season"], **idp)
                       if rules.season_pack(c["title"], it["season"])]
            else:
                res = [c for c in v3x.search(t="tvsearch", **idp) if rules.complete_series(c["title"])]
        if "q" in idp:
            res = [c for c in res if rules.title_matches(it["title"], c["title"], it["year"])]
        out = []
        for c in res:
            if it["tmdb"] and c["tmdb"] and c["tmdb"] != it["tmdb"]:
                continue
            if it["tvdb"] and c["tvdb"] and c["tvdb"] != it["tvdb"]:
                continue
            if it["imdb"] and c.get("imdb") and c["imdb"] != it["imdb"]:
                continue
            out.append(c)
        return out

    def _evaluate(self, it, raw, prof, source, tvdb=True, imdb=False):
        by_name = "q" in self._id_param(it, tvdb, imdb)
        out = []
        for c in raw:
            e = rules.evaluate(c, it["cur_gb"], it["cur_res"], prof)
            if e:
                e["source"] = source
                e["flags"] = [] if e["vostfr"] else [f"subtitles not listed on {source}"]
                if it["kind"] != "movie":
                    e["flags"].append(f"episode count not listed on {source}")
                if by_name and (it["tmdb"] or it["tvdb"] or it["imdb"]):
                    e["flags"].append(f"matched by name on {source} (no ID it can search)")
                elif by_name:
                    e["flags"].append("matched by name (no ID in Plex or Jellyfin)")
                out.append(e)
        return rules.rank(out)[: max(1, int(prof["max_alternatives"]))]
