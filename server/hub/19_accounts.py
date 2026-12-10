# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Accounts: a user name and password for each person (0.49) ---------------------------------------------------------
#
# Each person in Settings → People (you, the owner, too) can have a user name and their own password. Signing in on a
# phone, the web chat or the Windows app gives that device a key of its own, tied to that person, so the server (not
# the phone) decides who is talking: a kid signed in on a tablet is the kid there, whatever the tablet says.
#
# Passwords are stored as scrypt hashes (in an encrypted file, like the other secrets) and never leave the server.
# Wrong passwords: five for one user name in ten minutes lock it for ten minutes, and the address counts towards the
# usual block for wrong keys.
#
# "Sign-in required" (off until you turn it on): the main API key then only works on this computer itself (the StellAI
# window, the panel). Everywhere else people sign in, or use a device key from Settings → Devices (shared screens).
# Turning it on needs a user name and password for you first, so you can't lock yourself out.
#
# Shared screens: a device key can list the people voice ID may pick on it (the living-room TV: the family); anyone
# else talking there is the screen's own person (usually a guest).

import hashlib as _accounts_hashlib

ACCOUNTS = {"lock": threading.Lock(), "fails": {}, "person": threading.local()}
USERNAME_RX = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
PASSWORD_MIN = 8
LOGIN_FAILS, LOGIN_WINDOW, LOGIN_LOCK = 5, 600, 600


def current_person():
    """Who the reply running in this thread is for (the owner outside replies)."""
    return getattr(ACCOUNTS["person"], "id", None) or "owner"


def set_current_person(pid, data=None):
    ACCOUNTS["person"].id = pid or None
    ACCOUNTS["person"].data = data if pid else None


def current_reply_data():
    """The reply running in this thread: its room, its screen… ({} outside replies)."""
    return getattr(ACCOUNTS["person"], "data", None) or {}


def accounts_settings():
    d = _read_json("accounts.json", {})
    users = {k: v for k, v in (d.get("users") or {}).items() if isinstance(v, dict) and v.get("username") and v.get("hash")}
    return {"users": users, "require": bool(d.get("require")) and "owner" in users}


def _accounts_save(s):
    _write_json("accounts.json", {"users": s["users"], "require": bool(s["require"])}, private=True)


def password_hash(pw, salt=None):
    salt = salt or os.urandom(16)
    h = _accounts_hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def password_ok(pw, stored):
    try:
        _, n, r, p, salt, want = stored.split("$")
        got = _accounts_hashlib.scrypt(str(pw).encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), want)
    except (ValueError, TypeError):
        return False


def _check_password(pw):
    pw = str(pw or "")
    if len(pw) < PASSWORD_MIN:
        raise ValueError(f"a password needs at least {PASSWORD_MIN} characters")
    if len(pw) > 200:
        raise ValueError("that password is too long")
    return pw


def account_set(pid, username=None, password=None):
    """Gives a person a user name and/or a new password (the owner does this for everyone; a password can be reset)."""
    p = profile_get(pid)
    if not p or p["role"] == "guest":
        raise ValueError("no such person")
    with ACCOUNTS["lock"]:
        s = accounts_settings()
        u = dict(s["users"].get(pid) or {})
        if username is not None:
            name = str(username).strip().lower()
            if not USERNAME_RX.fullmatch(name):
                raise ValueError("a user name is 3 to 32 letters, digits, dots, dashes or underscores")
            if any(k != pid and v["username"] == name for k, v in s["users"].items()):
                raise ValueError("someone else already has that user name")
            u["username"] = name
        if password:
            u["hash"] = password_hash(_check_password(password))
            u["changed"] = _now_ms()
        if not u.get("username") or not u.get("hash"):
            raise ValueError("give a user name and a password")
        s["users"][pid] = u
        _accounts_save(s)
    timeline_add("settings", f"Sign-in set for {p['name']}", u["username"])
    return accounts_public()


def account_remove(pid):
    with ACCOUNTS["lock"]:
        s = accounts_settings()
        if pid == "owner" and s["require"]:
            raise ValueError("turn off 'Sign-in required' first, or you'd lock yourself out")
        if not s["users"].pop(pid, None):
            return False
        _accounts_save(s)
    sessions_end(pid)
    return True


def sessions_end(pid, except_id=""):
    """Signs a person out everywhere (their sign-in keys stop working; device keys you made stay)."""
    n = 0
    for d in devices():
        if d.get("kind") == "session" and d.get("profile") == pid and d["id"] != except_id:
            n += bool(device_remove(d["id"]))
    return n


def accounts_public():
    s = accounts_settings()
    people = []
    for p in people_settings()["profiles"]:
        u = s["users"].get(p["id"]) or {}
        people.append({"id": p["id"], "name": p["name"], "role": p["role"], "username": u.get("username", ""),
                       "sessions": [_device_public(d) for d in devices() if d.get("kind") == "session" and d.get("profile") == p["id"]]})
    return {"require": s["require"], "people": people, "password_min": PASSWORD_MIN}


def account_login(username, password, device_name, ip):
    """A user name and password -> a key for this device, tied to that person."""
    name = str(username or "").strip().lower()
    now = time.time()
    with ACCOUNTS["lock"]:
        fails = [t for t in ACCOUNTS["fails"].get(name, []) if now - t < LOGIN_WINDOW]
        ACCOUNTS["fails"][name] = fails
        if len(fails) >= LOGIN_FAILS and now - fails[-1] < LOGIN_LOCK:
            raise PermissionError("too many wrong passwords for that user name; try again in ten minutes")
    s = accounts_settings()
    pid = next((k for k, v in s["users"].items() if v["username"] == name), None)
    # the same work for a user name that doesn't exist, so the time it takes doesn't say which ones do
    ok = password_ok(password, s["users"][pid]["hash"] if pid else password_hash("x" * PASSWORD_MIN))
    if not (pid and ok and (pid == "owner" or profile_get(pid))):
        with ACCOUNTS["lock"]:
            ACCOUNTS["fails"].setdefault(name, []).append(now)
        note_wrong_key(ip)
        raise PermissionError("wrong user name or password")
    with ACCOUNTS["lock"]:
        ACCOUNTS["fails"].pop(name, None)
    dev = device_add(" ".join(str(device_name or "").split())[:40] or "Signed in", pid, kind="session")
    p = profile_get(pid)
    timeline_add("settings", f"{p['name']} signed in", f"{dev['name']} ({ip})")
    return {"key": dev["key"], "device": dev["id"], "person": {"id": pid, "name": p["name"], "role": p["role"]}}


def main_key_allowed(handler):
    """The main API key: everywhere, unless sign-in is required; then only on this computer itself."""
    if not accounts_settings()["require"]:
        return True
    fwd = handler.headers.get("X-Forwarded-For") or handler.headers.get("Tailscale-User-Login")
    return is_local_address(handler.client_address[0]) and not fwd


def request_person(handler):
    d = getattr(handler, "device", None)
    pid = d.get("profile", "owner") if d else "owner"
    p = profile_get(pid) or {"id": "owner", "name": people_settings()["owner_name"] or "Owner", "role": "owner"}
    return p, d


def shared_screen_person(dev, claimed):
    """On a device with a people list (a shared screen), voice ID may pick only those people."""
    if not dev or not dev.get("people"):
        return None
    claimed = str(claimed or "")
    return claimed if claimed in dev["people"] else dev.get("profile", "guest")


def _accounts_doctor(add):
    s = accounts_settings()
    if s["require"]:
        add("Sign-in", "ok", "required: the main key works only on this computer", "")
    elif s["users"]:
        add("Sign-in", "ok", f"{len(s['users'])} account(s); the main key still works everywhere",
            "Settings → People → Sign-in required, once everyone has signed in")


DOCTOR_EXTRAS.append(_accounts_doctor)


def _accounts_routes(routes, cfg, chats):
    @routes.add("GET", "/auth/status", access="open")   # for the sign-in screen: are there accounts?
    def get_auth_status(self, path, m):
        s = accounts_settings()
        return self.send_json(200, {"accounts": bool(s["users"]), "require": s["require"]})

    @routes.add("POST", "/auth/login", access="open")   # {username, password, device} -> {key, person}
    def post_login(self, path, m):
        if is_blocked(self.client_address[0]):
            return self.send_json(429, {"error": "too many wrong keys or passwords from this address; try again later"})
        try:
            b = json_body(self, 4000)
            return self.send_json(200, account_login(b.get("username"), b.get("password"), b.get("device"),
                                                     self.client_address[0]))
        except PermissionError as e:
            return self.send_json(401, {"error": str(e)})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/auth/me")
    def get_me(self, path, m):
        p, d = request_person(self)
        u = accounts_settings()["users"].get(p["id"]) or {}
        return self.send_json(200, {"person": {"id": p["id"], "name": p["name"], "role": p["role"]},
                                    "username": u.get("username", ""), "signed_in": bool(d and d.get("kind") == "session"),
                                    "device": _device_public(d) if d else None})

    @routes.add("POST", "/auth/logout")
    def post_logout(self, path, m):
        d = getattr(self, "device", None)
        if not d or d.get("kind") != "session":
            return self.send_json(400, {"error": "this device uses a key, not a sign-in"})
        device_remove(d["id"])
        return self.send_json(200, {"ok": True})

    @routes.add("POST", "/auth/password")   # {old, new, everywhere?}: your own password
    def post_password(self, path, m):
        p, d = request_person(self)
        try:
            b = json_body(self, 4000)
            u = accounts_settings()["users"].get(p["id"])
            if not u:
                return self.send_json(400, {"error": "you don't have a sign-in yet: the owner sets one in Settings → People"})
            if not password_ok(b.get("old"), u["hash"]):
                note_wrong_key(self.client_address[0])
                return self.send_json(403, {"error": "the current password is wrong"})
            account_set(p["id"], password=b.get("new"))
            ended = sessions_end(p["id"], except_id=d["id"] if d else "") if b.get("everywhere") else 0
            return self.send_json(200, {"ok": True, "signed_out": ended})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/accounts")
    def get_accounts(self, path, m):
        return self.send_json(200, accounts_public())

    # {profile, username?, password?} sets a sign-in; {profile, remove: true}; {profile, sign_out: true}; {require}
    @routes.add("POST", "/accounts")
    def post_accounts(self, path, m):
        try:
            b = json_body(self, 4000)
            if "require" in b:
                with ACCOUNTS["lock"]:
                    s = accounts_settings()
                    if b["require"] and "owner" not in s["users"]:
                        raise ValueError("give yourself a user name and password first, so you can still get in")
                    s["require"] = bool(b["require"])
                    _accounts_save(s)
                timeline_add("settings", "Sign-in required" if b["require"] else "Sign-in no longer required")
                return self.send_json(200, accounts_public())
            pid = str(b.get("profile") or "")
            if b.get("remove"):
                account_remove(pid)
                return self.send_json(200, accounts_public())
            if b.get("sign_out"):
                sessions_end(pid)
                return self.send_json(200, accounts_public())
            return self.send_json(200, account_set(pid, b.get("username"), b.get("password") or None))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_accounts_routes)
