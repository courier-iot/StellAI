# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Security (0.43): device keys, encrypted secrets, HTTPS over Tailscale, signed releases ---------------------
#
# Device keys: each phone, tablet or screen can have its own key instead of the main one, so a lost device is turned
# off on its own (Settings → Devices). A device key can be tied to a person: a kid's tablet is always the kid, so it
# only sees the kid's own chats and can't reach settings, whoever is holding it. The main key still works everywhere.
#
# Stored secrets (mail and MCP passwords, MCP sign-ins, voiceprints) are encrypted on disk with ChaCha20-Poly1305.
# The key lives outside the data folder (~/.config/stellai/secrets.key, Windows: protected by the Windows account),
# so a copy of the data folder, a backup or a stray upload doesn't carry readable passwords. A server whose key is
# lost reads them as missing: enter them again.
#
# HTTPS: Tailscale can put the server behind its own HTTPS address (https://<computer>.<tailnet>.ts.net) with a real
# certificate; phones use https://… instead of http://…:8092.
#
# Signed releases: the server can make an Ed25519 release key. Its secret half goes into the GitHub repo's secrets
# (RELEASE_SIGNING_KEY, e.g. with Stellar AutoHub), where build.yml signs each release's checksum list; the public
# half is pinned here, and from then on updates without a valid signature are refused.

SECRET_FILES = {"mcp-secrets.json", "mail-secrets.json", "mcp-oauth.json", "voiceprints.json", "accounts.json",
                "starseed-secrets.json"}
SECRET_MAGIC = b"STELLAI-SECRET-1\n"
SECRETS = {"key": None, "error": ""}


def secret_key_dir():
    d = os.environ.get("STELLAI_KEY_DIR", "")
    if d:
        return d
    if os.name == "nt":
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "StellAI", "keys")
    return os.path.join(os.path.expanduser("~"), ".config", "stellai")


def _dpapi(data, protect=True):
    """Windows: wraps the key with the Windows account's own protection (CryptProtectData)."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)) if protect else \
        fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
    if not ok:
        raise OSError("Windows couldn't protect/unprotect the secrets key")
    res = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return res


def secret_key():
    """The 32-byte key for stored secrets (made on first use)."""
    if SECRETS["key"]:
        return SECRETS["key"]
    import secrets as _s
    d = secret_key_dir()
    path = os.path.join(d, "secrets.key")
    try:
        with open(path, "rb") as f:
            raw = f.read()
        key = _dpapi(raw, False) if os.name == "nt" and len(raw) != 32 else raw
    except OSError:
        key = _s.token_bytes(32)
        os.makedirs(d, mode=0o700, exist_ok=True)
        data = _dpapi(key) if os.name == "nt" and not os.environ.get("STELLAI_KEY_DIR") else key
        fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)
        log(f"security: made the secrets key in {d}")
    if len(key) != 32:
        raise ValueError("the secrets key file is damaged")
    SECRETS["key"] = key
    return key


def secret_encrypt(data: bytes) -> bytes:
    import secrets as _s
    nonce = _s.token_bytes(12)
    return SECRET_MAGIC + base64.b64encode(nonce + aead_encrypt(secret_key(), nonce, data, SECRET_MAGIC))


def secret_decrypt(blob: bytes) -> bytes:
    raw = base64.b64decode(blob[len(SECRET_MAGIC):])
    return aead_decrypt(secret_key(), raw[:12], raw[12:], SECRET_MAGIC)


def secrets_migrate(cfg=None):
    """Encrypts any secret file still stored as plain text (from before 0.43)."""
    for name in SECRET_FILES:
        path = _ext_path(name)
        try:
            with open(path, "rb") as f:
                head = f.read(len(SECRET_MAGIC))
        except OSError:
            continue
        if head != SECRET_MAGIC:
            data = _read_json(name, {})
            _write_json(name, data, private=True)
            log(f"security: {name} is encrypted now")


EXTRA_STARTUP.append(secrets_migrate)


# ---- device keys ----------------------------------------------------------------------------------------------------
DEVICES = {"lock": threading.Lock(), "seen": {}}
DEVICE_KEY_PREFIX = "sk-dev-"
# What a device tied to someone other than the owner may reach: chatting, voice, the avatar screen, reminders and lists.
DEVICE_ROUTES = re.compile(r"^(/health|/prompts|/modes|/sync|/chats/[^/]+/reply|/replies/[0-9a-f]{12}/(answer|stop)|"
                           r"/transcribe|/tts|/avatar(/.*)?|/wakewords(/.*)?|/images/[0-9a-f]{16}\.jpg|"
                           r"/diagrams/[0-9a-f]{16}\.png|/reminders(/.*)?|/lists(/.*)?|/people/identify|/messages/[^/]+/rate|"
                           r"/devices/me|/peripherals/stop|/computers/stop|/auth/(me|logout|password)|"   # the emergency stop works from every phone and screen
                           # what Stella puts on a screen (0.48): a screen with a limited key can still show it
                           r"/screens|/screens/dashboard|/screens/camera/[^/]{1,80}\.jpg|/media/(art/)?(navidrome|jellyfin)/[\w-]{1,80}|"
                           r"/media/now|/printer/camera\.jpg|/screens/hello|/screens/look/[0-9a-f]{12}|/immich/asset/[0-9a-f-]{36}\.jpg|/paperless/\d{1,9}\.png)$")


def _key_hash(key):
    return _hashlib.sha256(("stellai-device:" + key).encode()).hexdigest()


def devices():
    return [d for d in _read_json("devices.json", []) if isinstance(d, dict) and d.get("id")]


def device_add(name, profile="owner", kind="device", people=None):
    """kind: "device" (a key you give a phone or screen) or "session" (a sign-in with a user name and password).
    people: for a shared screen, who voice ID may pick there (anyone else is the device's own person)."""
    import secrets as _s
    name = " ".join(str(name or "").split())[:40]
    if not name:
        raise ValueError("name the device (e.g. Sam's tablet)")
    if profile != "owner" and not profile_get(profile):
        raise ValueError("no such person")
    people = [str(x) for x in (people or []) if x == "owner" or profile_get(x)][:PROFILES_MAX + 1]
    with DEVICES["lock"]:
        items = devices()
        if len(items) >= 100:
            raise ValueError("there are already 100 devices and sign-ins; remove some first")
        key = DEVICE_KEY_PREFIX + _s.token_urlsafe(32)
        d = {"id": uuid.uuid4().hex[:10], "name": name, "profile": profile or "owner", "hash": _key_hash(key),
             "created": _now_ms(), "last_used": 0, "last_ip": "", "kind": "session" if kind == "session" else "device",
             "people": people}
        items.append(d)
        _write_json("devices.json", items, private=True)
    if kind != "session":
        timeline_add("settings", f"Added the device {name}", f"for {profile_get(profile)['name'] if profile != 'owner' else 'you'}")
    return {**_device_public(d), "key": key}


def device_remove(did):
    with DEVICES["lock"]:
        items = devices()
        keep = [d for d in items if d["id"] != did]
        if len(keep) == len(items):
            return False
        _write_json("devices.json", keep, private=True)
    timeline_add("settings", "Removed a device", next((d["name"] for d in items if d["id"] == did), ""))
    return True


def device_for_key(key):
    if not key.startswith(DEVICE_KEY_PREFIX):
        return None
    h = _key_hash(key)
    for d in devices():
        if hmac.compare_digest(d.get("hash", ""), h):
            return d
    return None


def device_seen(d, ip):
    """Remembers when a device was last used (at most every five minutes, so it isn't a disk write per request)."""
    now = time.time()
    if now - DEVICES["seen"].get(d["id"], 0) < 300:
        return
    DEVICES["seen"][d["id"]] = now
    with DEVICES["lock"]:
        items = devices()
        for x in items:
            if x["id"] == d["id"]:
                x.update(last_used=_now_ms(), last_ip=str(ip)[:45])
        _write_json("devices.json", items, private=True)


def _device_public(d):
    p = profile_get(d.get("profile")) if d.get("profile") != "owner" else None
    return {k: d.get(k) for k in ("id", "name", "profile", "created", "last_used", "last_ip", "scope")} | \
        {"person": p["name"] if p else "Owner", "restricted": bool(p), "kind": d.get("kind") or "device",
         "people": d.get("people") or []} | ({"kiosk": kiosk_public(p)} if p and p["role"] == "kiosk" else {})


def device_restricted(d):
    return bool(d) and (d.get("profile", "owner") != "owner" or bool(d.get("scope")))


# A kiosk screen (a shop or front desk, 0.54): less again. Chatting, speech and its avatar; no household lists,
# reminders, other screens' pictures or media, and it can't change the avatar or the wake words.
KIOSK_ROUTES = re.compile(r"^(/health|/prompts|/modes|/sync|/chats/[^/]+/reply|/replies/[0-9a-f]{12}/(answer|stop)|"
                          r"/transcribe|/tts|/images/[0-9a-f]{16}\.jpg|/diagrams/[0-9a-f]{16}\.png|/messages/[^/]+/rate|"
                          r"/devices/me|/peripherals/stop|/computers/stop|/auth/(me|logout))$")
KIOSK_READ = re.compile(r"^(/avatar(/.*)?|/wakewords(/.*)?)$")


# A service key (0.60): another program of yours with one job, e.g. Starseed reading her training set each night.
SERVICE_SCOPES = {"starseed": lambda path, method: path == "/health" or (method == "GET" and path == "/training/export")}


def device_allows(d, path, method="GET"):
    scope = (d or {}).get("scope")
    if scope:
        check = SERVICE_SCOPES.get(scope)
        return bool(check and check(path, method))
    if not device_restricted(d):
        return True
    if kiosk_of_device(d):
        return bool(KIOSK_ROUTES.match(path)) or (method == "GET" and bool(KIOSK_READ.match(path))) or \
            (method == "POST" and path == "/avatar/event")
    return bool(DEVICE_ROUTES.match(path))


def device_owns_chat(d, conv_id):
    """A restricted device reaches only its person's chats (new ones become theirs)."""
    with CHATS.lock:
        row = CHATS.db.execute("SELECT profile FROM chat_people WHERE conv_id=?", (conv_id,)).fetchone()
        exists = CHATS.db.execute("SELECT 1 FROM conversations WHERE id=?", (conv_id,)).fetchone()
    return (row[0] == d["profile"]) if row else not exists


def device_sync(d, since, convs, msgs):
    """/sync for a restricted device: uploads only to its person's chats; answers only with those."""
    convs = [c for c in convs if isinstance(c, dict) and device_owns_chat(d, str(c.get("id", "")))]
    ok_ids = {str(c.get("id")) for c in convs}
    with CHATS.lock:
        mine = {r[0] for r in CHATS.db.execute("SELECT conv_id FROM chat_people WHERE profile=?", (d["profile"],))}
    msgs = [m for m in msgs if isinstance(m, dict) and (str(m.get("conv_id")) in ok_ids or str(m.get("conv_id")) in mine)]
    with CHATS.lock:
        for cid in ok_ids - mine:
            CHATS.db.execute("INSERT OR IGNORE INTO chat_people VALUES(?,?,?)", (cid, d["profile"], _now_ms()))
        CHATS.db.commit()
    for cid in ok_ids - mine:
        set_chat_private(cid, True)
    res = CHATS.sync(since, convs, msgs)
    mine |= ok_ids
    res["conversations"] = [c for c in res.get("conversations", []) if c.get("id") in mine]
    res["messages"] = [m for m in res.get("messages", []) if m.get("conv_id") in mine]
    return res


# ---- HTTPS over Tailscale --------------------------------------------------------------------------------------------
def _hub_port():
    return WEB.server_address[1] if WEB else 8092


def https_status():
    exe = tailscale_exe()
    if not exe:
        return {"available": False, "on": False, "url": "", "note": "Tailscale isn't installed on this server"}
    try:
        st = json.loads(subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=20,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout or "{}")
        dns = str((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
        sv = subprocess.run([exe, "serve", "status", "--json"], capture_output=True, text=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        on = f":{_hub_port()}" in (sv.stdout or "") and "443" in (sv.stdout or "")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"available": True, "on": False, "url": "", "note": str(e)[:200]}
    return {"available": True, "on": on, "url": f"https://{dns}" if dns else "",
            "note": "" if dns else "Turn on MagicDNS and HTTPS certificates in Tailscale's admin page first"}


def https_set(on):
    exe = tailscale_exe()
    if not exe:
        raise ValueError("Tailscale isn't installed on this server")
    target = f"http://127.0.0.1:{_hub_port()}"
    cmd = [exe, "serve", "--bg", "--https=443", target] if on else [exe, "serve", "--https=443", "off"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0:
        err = (p.stderr or p.stdout).strip()
        if "access denied" in err.lower() or "permission" in err.lower():
            err += ("\nOn Linux, let Stella's account use Tailscale once: sudo tailscale set --operator=" +
                    (os.environ.get("USER") or "stellai"))
        raise ValueError(err[:400] or "tailscale serve failed")
    timeline_add("settings", "HTTPS over Tailscale turned " + ("on" if on else "off"))
    return https_status()


# ---- signed releases -------------------------------------------------------------------------------------------------
def release_public_key():
    return str(_read_json("release-key.json", {}).get("public") or "")


def release_key_pin(public_b64):
    try:
        raw = base64.b64decode(public_b64.strip(), validate=True)
    except ValueError:
        raw = b""
    if len(raw) != 32:
        raise ValueError("that isn't an Ed25519 public key (44 characters of base64)")
    _write_json("release-key.json", {"public": public_b64.strip(), "pinned_at": _now_ms()})
    timeline_add("settings", "Updates now need a signed release", public_b64.strip()[:12] + "…")


def release_key_make():
    """A new release key: the public half is pinned here; the secret half is shown once, for the GitHub secret."""
    import secrets as _s
    seed = _s.token_bytes(32)
    pub = base64.b64encode(ed25519_public(seed)).decode()
    release_key_pin(pub)
    return {"public": pub, "secret": base64.b64encode(seed).decode(),
            "how": "Add the secret as a GitHub Actions secret named RELEASE_SIGNING_KEY in the StellAI repo (Stellar "
                   "AutoHub: Secrets). From the next release on, updates must be signed with it. Keep a copy somewhere "
                   "safe; it isn't stored on this server."}


def release_key_unpin():
    try:
        os.remove(_ext_path("release-key.json"))
    except OSError:
        return False
    timeline_add("settings", "Updates no longer need a signed release")
    return True


SIGNATURE_NAME = "stellai-server-files.sha256.sig"


def check_release_signature(tag, manifest, sig_text):
    """Raises unless the release's checksum list is signed by the pinned key (no key pinned: nothing to check)."""
    pub = release_public_key()
    if not pub:
        return
    if not sig_text:
        raise RuntimeError(f"release {tag} isn't signed, and this server only takes signed releases")
    if not release_signature_ok(pub, manifest, sig_text):
        raise RuntimeError(f"release {tag}'s signature doesn't match this server's release key; not updating")


def _security_doctor(add):
    if SECRETS["error"]:
        add("Stored passwords", "warn", SECRETS["error"], "Enter the passwords again (Email, MCP servers)")
    pub = release_public_key()
    add("Signed updates", "ok" if pub else "warn", "only signed releases are installed" if pub else
        "updates are checked against GitHub's checksums, but not signed", "" if pub else "Settings → Security → Release key")


DOCTOR_EXTRAS.append(_security_doctor)


def _security_routes(routes, cfg, chats):
    @routes.add("GET", "/devices")
    def get_devices(self, path, m):
        return self.send_json(200, {"devices": [_device_public(d) for d in devices()]})

    @routes.add("GET", "/devices/me")
    def get_device_me(self, path, m):
        d = getattr(self, "device", None)
        return self.send_json(200, {"device": _device_public(d) if d else None})

    @routes.add("POST", "/devices")   # {name, profile?, people?} -> the new key (shown once)
    def post_devices(self, path, m):
        try:
            b = json_body(self, 2000)
            return self.send_json(200, device_add(b.get("name"), str(b.get("profile") or "owner"),
                                                  people=b.get("people") if isinstance(b.get("people"), list) else None))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/devices/([0-9a-f]{10})"))
    def delete_device(self, path, m):
        return self.send_json(200 if device_remove(m.group(1)) else 404, {"ok": True})

    @routes.add("GET", "/security")
    def get_security(self, path, m):
        return self.send_json(200, {"https": https_status(), "release_key": release_public_key(),
                                    "secrets_dir": secret_key_dir(), "secrets_error": SECRETS["error"],
                                    "devices": len(devices())})

    @routes.add("POST", "/security/https")   # {on}
    def post_https(self, path, m):
        try:
            return self.send_json(200, https_set(bool(json_body(self, 1000).get("on"))))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/security/release-key")   # {make: true} | {public: "..."} | {remove: true}
    def post_release_key(self, path, m):
        try:
            b = json_body(self, 2000)
            if b.get("make"):
                return self.send_json(200, release_key_make())
            if b.get("remove"):
                return self.send_json(200, {"removed": release_key_unpin()})
            release_key_pin(str(b.get("public") or ""))
            return self.send_json(200, {"public": release_public_key()})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_security_routes)
