"""Settings and small JSON stores kept under CONFIG_DIR."""
import copy, json, os, threading, uuid

CONFIG_DIR = os.environ.get("CONFIG_DIR", "/config")
_lock = threading.Lock()

DEFAULT_PROFILE = {
    "name": "Default",
    # ordered preference; the first tier with a valid candidate wins
    "resolutions": ["1080p", "720p"],
    # candidate may not be below min(current resolution, first tier)
    "no_lower_than_current": True,
    # items (file, season or series) smaller than this are not searched
    "min_file_gb": 5,
    "min_saving_pct": 30,
    "min_saving_gb": 1,
    "min_seeders": 1,
    # candidate audio
    "require_multi": True,
    "required_audio": ["fra"],
    "accept_vostfr": False,
    # only search items whose current audio contains one of these (empty = all)
    "current_audio_any_of": [],
    # used when neither Plex tracks nor the file/release name give any audio language
    "assumed_audio": [],
    # flagged when missing (candidate subs are not listed by V3X)
    "required_subs": ["eng", "fra"],
    "preferred_groups": ["TyHD", "CHiLL", "GLOP"],
    "banned_groups": [],
    "preferred_keywords": ["x265", "HEVC", "H265"],
    "banned_keywords": ["REMUX"],
    # TV
    "season_packs": True,
    "complete_series": True,
    "max_alternatives": 5,
    # libraries this profile applies to: "plex:<section id>" / "jf:<library id>"
    # (a library belongs to one profile at most)
    "libraries": [],
}

DEFAULTS = {
    "v3x": {"url": "https://api.v3x.club/torznab", "apikey": "", "delay": 1.0},
    # backup Torznab trackers, in order: searched when V3X has no valid release, or by hand
    # each: {"id", "name", "url", "apikey", "delay", "tvdb" (supports tvdbid search)}
    "backups": [],
    "plex": {"url": "", "token": "", "account_token": "", "client_id": "", "server_name": ""},
    "jellyfin": {"url": "", "apikey": "", "server_name": ""},
    "paths": {"media_root": os.environ.get("MEDIA_ROOT", "/data/media/video")},
    "profiles": [DEFAULT_PROFILE],
}

SECRETS = (("v3x", "apikey"), ("plex", "token"), ("plex", "account_token"), ("jellyfin", "apikey"))


def _path(name):
    return os.path.join(CONFIG_DIR, name)


def read_json(name, default):
    try:
        with open(_path(name)) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return copy.deepcopy(default)


def write_json(name, data):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = _path(name) + ".tmp"
    with _lock:
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, _path(name))


def load():
    s = read_json("settings.json", DEFAULTS)
    for k, v in DEFAULTS.items():
        if isinstance(v, dict):
            s[k] = {**v, **s.get(k, {})}
        else:
            s.setdefault(k, copy.deepcopy(v))
    s["profiles"] = [{**DEFAULT_PROFILE, **p} for p in s["profiles"]] or [copy.deepcopy(DEFAULT_PROFILE)]
    changed = False
    old_libs = s.pop("libraries", None)  # plex section id -> profile name (until 2026-12-23)
    if old_libs is not None:
        changed = True
        for sec, name in old_libs.items():
            p = next((p for p in s["profiles"] if p["name"] == name), None)
            if p and f"plex:{sec}" not in p["libraries"]:
                p["libraries"] = p["libraries"] + [f"plex:{sec}"]
    for b in s["backups"]:
        if not b.get("id"):
            b["id"], changed = uuid.uuid4().hex[:8], True
    if not s["plex"]["client_id"]:
        s["plex"]["client_id"], changed = str(uuid.uuid4()), True
    if changed:
        write_json("settings.json", s)
    return s


def save(s):
    write_json("settings.json", s)


def public(s):
    """Settings for the browser: secrets replaced by a 'set' marker."""
    p = copy.deepcopy(s)
    for sec, key in SECRETS:
        p[sec][key] = "set" if s[sec][key] else ""
    for b in p["backups"]:
        b["apikey"] = "set" if b.get("apikey") else ""
    return p


def merge(update):
    """Apply a partial update from the browser; empty or 'set' secrets keep the stored value."""
    s = load()
    for sec, val in update.items():
        if sec not in DEFAULTS:
            continue
        if sec == "backups":
            old = {b["id"]: b for b in s["backups"]}
            out = []
            for b in val:
                b = {"name": str(b.get("name", "")).strip(), "url": str(b.get("url", "")).strip(),
                     "apikey": str(b.get("apikey", "")).strip(), "delay": float(b.get("delay") or 0),
                     "tvdb": bool(b.get("tvdb")), "id": b.get("id") or uuid.uuid4().hex[:8]}
                if b["apikey"] in ("", "set"):  # key not retyped: keep the stored one
                    b["apikey"] = old.get(b["id"], {}).get("apikey", "")
                if not b["name"] or not b["url"]:
                    raise ValueError("Each backup tracker needs a name and a URL.")
                out.append(b)
            names = [b["name"].lower() for b in out]
            if "v3x" in names or len(set(names)) != len(names):
                raise ValueError("Backup tracker names must be unique (and not V3X).")
            s["backups"] = out
            continue
        if sec == "profiles":  # a library belongs to the first profile that lists it
            seen = set()
            for p in val:
                p["libraries"] = [l for l in p.get("libraries", []) if not (l in seen or seen.add(l))]
        if isinstance(DEFAULTS[sec], dict):
            for k, v in val.items():
                if (sec, k) in SECRETS and v in ("", "set"):
                    continue
                s[sec][k] = v
        else:
            s[sec] = val
    save(s)
    return s
