"""Single app password: chosen at first run, kept as a salted PBKDF2 hash in CONFIG_DIR."""
import hashlib, hmac, os, secrets, threading, time

import settings

FILE = "password.json"
ITERATIONS = 300_000
SESSION_DAYS = 30
COOKIE = "libopt_session"
MIN_LENGTH = 8
FAIL_LIMIT = 5          # wrong passwords allowed...
FAIL_WINDOW = 60        # ...per this many seconds; then everything is refused for the same period
_lock = threading.Lock()
_failures = []


def _hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations).hex()


def _load():
    return settings.read_json(FILE, {})


def is_set():
    return bool(_load().get("hash"))


def _store(password):
    salt = secrets.token_hex(16)
    settings.write_json(FILE, {"salt": salt, "iterations": ITERATIONS,
                               "hash": _hash(password, salt, ITERATIONS),
                               # new secret: every existing session ends
                               "secret": secrets.token_hex(32)})


def _check_new(password, repeat):
    if len(password) < MIN_LENGTH:
        raise ValueError(f"The password needs at least {MIN_LENGTH} characters.")
    if password != repeat:
        raise ValueError("The two passwords are different.")


def setup(password, repeat):
    """First run only."""
    _check_new(password, repeat)
    with _lock:
        if is_set():
            raise PermissionError("A password is already set.")
        _store(password)
    return new_session()


def verify(password):
    now = time.time()
    with _lock:
        _failures[:] = [t for t in _failures if now - t < FAIL_WINDOW]
        if len(_failures) >= FAIL_LIMIT:
            raise PermissionError("Too many wrong passwords. Wait a minute and try again.")
    p = _load()
    if not p.get("hash"):
        return False
    ok = hmac.compare_digest(_hash(password, p["salt"], p["iterations"]), p["hash"])
    if not ok:
        with _lock:
            _failures.append(time.time())
        time.sleep(1)  # slows down guessing
    return ok


def change(current, password, repeat):
    if not verify(current):
        raise ValueError("The current password is wrong.")
    _check_new(password, repeat)
    with _lock:
        _store(password)
    return new_session()


def new_session():
    expires = str(int(time.time()) + SESSION_DAYS * 86400)
    sig = hmac.new(bytes.fromhex(_load()["secret"]), expires.encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def valid_session(token):
    p = _load()
    if not token or not p.get("secret") or "." not in token:
        return False
    expires, sig = token.split(".", 1)
    good = hmac.new(bytes.fromhex(p["secret"]), expires.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, good) and expires.isdigit() and int(expires) > time.time()


def cookie(token):
    return f"{COOKIE}={token}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"


def clear_cookie():
    return f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"
