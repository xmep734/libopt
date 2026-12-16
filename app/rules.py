"""Language/resolution parsing and the per-profile candidate rules."""
import re

LANG_NAMES = {"french": "fra", "english": "eng", "japanese": "jpn", "chinese": "zho", "mandarin": "zho",
              "cantonese": "zho", "korean": "kor", "german": "deu", "spanish": "spa", "italian": "ita",
              "russian": "rus", "portuguese": "por"}
CODE_ALIASES = {"fre": "fra", "fr": "fra", "en": "eng", "ja": "jpn", "jap": "jpn", "chi": "zho", "zh": "zho",
                "ko": "kor", "ger": "deu", "de": "deu", "es": "spa", "it": "ita", "ru": "rus", "pt": "por"}
NAME_TAGS = {
    "multi": {"multi"},
    "vostfr": {"vostfr", "subfrench"},
    "fra": {"vff", "vfq", "vfi", "vf2", "vf", "truefrench", "french"},
    "eng": {"eng", "english"},
    "jpn": {"jap", "japanese", "jpn"},
    "zho": {"chi", "chinese", "mandarin", "cantonese", "chn"},
    "kor": {"kor", "korean"},
}
RES = {"4k": 2160, "2160p": 2160, "uhd": 2160, "2k": 1080, "1080p": 1080, "1080": 1080,
       "720p": 720, "720": 720, "576p": 576, "576": 576, "480p": 480, "480": 480, "sd": 480}


def norm_lang(code):
    code = (code or "").lower()
    return CODE_ALIASES.get(code, code)


def tokens(name):
    return set(re.split(r"[^a-z0-9]+", name.lower()))


def name_tags(name):
    t = tokens(name)
    return {tag for tag, words in NAME_TAGS.items() if t & words}


def res_of(value):
    """Resolution from a Plex videoResolution value or a release title."""
    v = (value or "").lower()
    if v in RES:
        return RES[v]
    t = tokens(v)
    for k in ("2160p", "4k", "uhd", "1080p", "720p", "576p", "480p"):
        if k in t:
            return RES[k]
    return 0


def parse_res_list(items):
    return [r for r in (res_of(x) for x in items) if r]


def group_of(title):
    m = re.search(r"-\s*([A-Za-z0-9]+)\s*(?:\.mkv|\.mp4)?\s*$", title)
    return m.group(1) if m else ""


def has_kw(title, kw):
    return re.search(r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])", title.lower()) is not None


def current_audio(stream_langs, filename, assumed=()):
    """Audio languages of the current file: Plex tracks, else filename tags, else the profile's
    assumed languages. Returns (langs, source)."""
    langs = {norm_lang(l) for l in stream_langs if l and l != "und"}
    if langs:
        return sorted(langs), "plex"
    tags = name_tags(filename)
    langs = {t for t in tags if t not in ("multi", "vostfr")}
    if "multi" in tags:
        langs |= {"fra", "multi"}
    if langs:
        return sorted(langs), "filename"
    if assumed:
        return sorted({norm_lang(a) for a in assumed}), "assumed"
    return [], "unknown"


def candidate_audio(c, assumed=()):
    langs = {LANG_NAMES.get(l.lower(), norm_lang(l)) for l in c["languages"]}
    tags = name_tags(c["title"])
    langs |= {t for t in tags if t not in ("multi", "vostfr")}
    if "multi" in tags:
        langs.add("fra")
    if not langs and "vostfr" not in tags and assumed:
        langs = {norm_lang(a) for a in assumed}
    multi = "multi" in tags or len(langs) >= 2
    return langs, multi, "vostfr" in tags


def evaluate(c, cur_gb, cur_res, prof):
    """Return an annotated candidate if it passes the profile, else None."""
    title = c["title"]
    tiers = parse_res_list(prof["resolutions"])
    r = res_of(title)
    if not tiers or r not in tiers:
        return None
    if prof["no_lower_than_current"] and cur_res and r < min(cur_res, tiers[0]):
        return None
    if c["seeders"] < prof["min_seeders"]:
        return None
    grp = group_of(title)
    if grp.lower() in {g.lower() for g in prof["banned_groups"]}:
        return None
    if any(has_kw(title, k) for k in prof["banned_keywords"]):
        return None
    langs, multi, vostfr = candidate_audio(c, prof["assumed_audio"])
    audio_ok = all(norm_lang(a) in langs for a in prof["required_audio"]) and (multi or not prof["require_multi"])
    if not audio_ok and not (prof["accept_vostfr"] and vostfr):
        return None
    save = cur_gb - c["size"]
    if save < prof["min_saving_gb"] or c["size"] > cur_gb * (1 - prof["min_saving_pct"] / 100):
        return None
    preferred = grp.lower() in {g.lower() for g in prof["preferred_groups"]}
    kws = [k for k in prof["preferred_keywords"] if has_kw(title, k)]
    return {**c, "size": round(c["size"], 2), "save_gb": round(save, 2), "res": r, "group": grp,
            "preferred": preferred, "keywords": kws, "audio": sorted(langs), "multi": multi, "vostfr": vostfr,
            "tier": tiers.index(r), "score": (100 if preferred else 0) + 10 * len(kws)}


def rank(cands):
    """Best resolution tier first, then score, then smallest."""
    cands.sort(key=lambda c: (c["tier"], -c["score"], c["size"]))
    return cands


def season_pack(title, n):
    t = title.lower()
    if re.search(r"(?<![a-z0-9])s\d{1,2}\s*-\s*s?\d{1,2}(?![0-9])", t):
        return False
    return bool(re.search(rf"(?<![a-z0-9])s0*{n}(?![0-9e])", t)
                or re.search(rf"(?<![a-z])(season|saison)[ ._]*0*{n}(?![0-9])", t))


SEASON_RANGE = r"(?<![a-z0-9])s\d{1,2}\s*-\s*s?\d{1,2}(?![0-9])"


def complete_series(title):
    t = title.lower()
    if re.search(SEASON_RANGE, t):
        return True
    if re.search(r"(?<![a-z0-9])s\d{1,2}(?![0-9])", t) or re.search(r"(?<![a-z])(season|saison)[ ._]*\d", t):
        return False  # a single season, even if tagged COMPLETE
    return bool(re.search(r"int[eé]grale|complete", t))


def title_matches(item_title, release_title, year=None):
    """Fallback when the item has no ID: release name must start with the item title,
    and a year right after the title (if any) must match the Plex year (±1)."""
    a = [x for x in re.split(r"[^a-z0-9]+", item_title.lower()) if x]
    b = [x for x in re.split(r"[^a-z0-9]+", release_title.lower()) if x]
    if not a or b[:len(a)] != a:
        return False
    nxt = b[len(a)] if len(b) > len(a) else ""
    if re.fullmatch(r"(19|20)\d\d", nxt) and (not year or abs(int(nxt) - int(year)) > 1):
        return False  # year present in the release but unknown or different in Plex
    return True
