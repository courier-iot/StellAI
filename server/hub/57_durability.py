# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Data that lasts (0.43): numbered migrations, a weekly restore test, encrypted off-site copies --------------------
#
# Migrations: tables are made "if missing" by each part, which can't change a column later. From 0.43 on, changes to
# existing tables are numbered steps (MIGRATIONS below), each run once, in order, after a backup, and recorded in the
# database (meta: schema:version). A server several versions behind runs every step it missed.
#
# Restore test: once a week the newest backup is put back into a scratch folder exactly as a real restore would, its
# chat database is checked (SQLite's integrity check, the number of chats it says it has) and the result is shown in
# the health check. A backup that can't be restored is an alert, not a surprise.
#
# Off-site copies: after each backup, an encrypted copy goes to a second place: a folder (a NAS or USB drive mounted
# on this computer) or another StellAI server over Tailscale. AES-256-GCM, with a key made from a passphrase you
# choose (scrypt); without the passphrase the copy is unreadable, so keep it somewhere safe. To open one anywhere:
#   python3 tools/decrypt_backup.py stellai-backup-….zip.enc       (asks for the passphrase, writes the .zip)

# ---- migrations ---------------------------------------------------------------------------------------------------
def _m1_indexes(db):
    """Indexes for the lookups that grew with the newer parts."""
    db.executescript("""
        CREATE INDEX IF NOT EXISTS messages_conv_time ON messages(conv_id, created_at);
        CREATE INDEX IF NOT EXISTS messages_role ON messages(role);
    """)
    for table, col in (("ratings", "conv_id"), ("timeline", "ts"), ("alerts", "ts")):
        cols = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        if col in cols:
            db.execute(f"CREATE INDEX IF NOT EXISTS {table}_{col} ON {table}({col})")


# (number, what it does, function(db)). Append only; never renumber or change a step that has shipped.
MIGRATIONS = [
    (1, "indexes for chats, ratings, the timeline and alerts", _m1_indexes),
]


def schema_version():
    with CHATS.lock:
        row = CHATS.db.execute("SELECT v FROM meta WHERE k='schema:version'").fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else 0


def run_migrations(cfg=None):
    """Runs the steps this database hasn't had yet. A backup is made first when there's anything to do."""
    have = schema_version()
    todo = [m for m in MIGRATIONS if m[0] > have]
    if not todo:
        return []
    if have > 0 or CHATS.db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]:
        try:
            backup_now()
        except Exception as e:   # noqa: BLE001 - a failed backup shouldn't block the start; it's in the log
            log(f"migrations: backup first failed ({e}); going ahead")
    done = []
    for num, what, fn in todo:
        with CHATS.lock:
            try:
                fn(CHATS.db)
                CHATS.db.execute("INSERT OR REPLACE INTO meta VALUES('schema:version', ?)", (str(num),))
                CHATS.db.commit()
            except sqlite3.Error as e:
                CHATS.db.rollback()
                log(f"migrations: step {num} ({what}) failed: {e}; the rest wait for the next start")
                problem_note("migration", f"Database step {num} failed", str(e))
                break
        done.append(num)
        log(f"migrations: step {num} done ({what})")
    return done


EXTRA_STARTUP.append(run_migrations)


# ---- the weekly restore test ---------------------------------------------------------------------------------------
def restore_check(zip_path=None):
    """Restores the newest backup into a scratch folder and checks it. -> {ok, backup, chats, detail, at}."""
    import argparse
    import zipfile
    files = _backup_files(BACKUP["dir"]) if BACKUP["dir"] else []
    zip_path = zip_path or (os.path.join(BACKUP["dir"], files[-1]) if files else "")
    res = {"ok": False, "backup": os.path.basename(zip_path), "at": _now_ms(), "chats": 0, "detail": ""}
    if not zip_path:
        res["detail"] = "no backups yet"
        return res
    try:
        with zipfile.ZipFile(zip_path) as z:
            bad = z.testzip()
            if bad:
                raise ValueError(f"{bad} is damaged in the zip")
            info = json.loads(z.read("backup-info.json")) if "backup-info.json" in z.namelist() else {}
        with tempfile.TemporaryDirectory() as tmp:
            cfg = argparse.Namespace(db=os.path.join(tmp, "chats.db"), project_dir=os.path.join(tmp, "projects"),
                                     image_dir=os.path.join(tmp, "images"), diagram_dir=os.path.join(tmp, "diagrams"),
                                     wakeword_dir=os.path.join(tmp, "wakewords"), avatar_dir=os.path.join(tmp, "avatar"))
            restore_backup(zip_path, cfg)
            db = sqlite3.connect(cfg.db)
            try:
                ok = db.execute("PRAGMA integrity_check").fetchone()[0]
                if ok != "ok":
                    raise ValueError(f"the chat database isn't sound: {ok}")
                n = db.execute("SELECT COUNT(*) FROM conversations WHERE deleted=0").fetchone()[0]
                msgs = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            finally:
                db.close()
            if info.get("chats") is not None and n != info["chats"]:
                raise ValueError(f"it says {info['chats']} chats but holds {n}")
        res.update(ok=True, chats=n, detail=f"{n} chats and {msgs} messages came back")
    except Exception as e:   # noqa: BLE001
        res["detail"] = str(e)[:300]
    _write_json("restore-check.json", res)
    if not res["ok"]:
        alert_add("A backup couldn't be restored", f"{res['backup']}: {res['detail']}", "backup", urgent=False)
        problem_note("backup", "Restore test failed", res["detail"])
    return res


@upkeep_every(3600, "restore-check")
def _restore_tick(now):
    last = _read_json("restore-check.json", {})
    if _now_ms() - int(last.get("at") or 0) > 7 * 86400_000 and BACKUP["dir"] and server_idle(300):
        restore_check()


def _durability_doctor(add):
    last = _read_json("restore-check.json", {})
    if last:
        age = (_now_ms() - int(last.get("at") or 0)) // 86400_000
        add("Backups restore", "ok" if last.get("ok") else "fail",
            f"{last.get('backup')}: {last.get('detail')} ({age} day(s) ago)", "" if last.get("ok") else
            "Look at the backup folder's free space; make a new backup and run the restore test again")
    st = offsite_status()
    if st["configured"]:
        add("Off-site copy", "ok" if not st["error"] else "warn",
            st["error"] or (f"last copy {st['last_name']}" if st["last_name"] else "none yet"),
            "Settings → Backups → Off-site copy" if st["error"] else "")
    add("Database version", "ok", f"step {schema_version()} of {MIGRATIONS[-1][0]}", "")


DOCTOR_EXTRAS.append(_durability_doctor)


# ---- encrypted off-site copies ------------------------------------------------------------------------------------
OFFSITE_MAGIC = b"STELLAI-OFFSITE-1\n"
OFFSITE_CHUNK = 1 << 20
OFFSITE = {"lock": threading.Lock(), "running": False}
SECRET_FILES.add("offsite-secrets.json")


def offsite_crypto_ok():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM   # noqa: F401
        return True
    except ImportError:
        return False


def offsite_settings():
    d = _read_json("offsite.json", {})
    kind = d.get("kind") if d.get("kind") in ("folder", "server") else ""
    return {"kind": kind, "folder": str(d.get("folder") or ""), "server": str(d.get("server") or "")[:200],
            "keep": max(2, min(60, int(d.get("keep") or 14))), "last_name": str(d.get("last_name") or ""),
            "last_at": int(d.get("last_at") or 0), "error": str(d.get("error") or "")}


def offsite_status():
    s = offsite_settings()
    sec = _read_json("offsite-secrets.json", {})
    return {**s, "configured": bool(s["kind"]) and bool(sec.get("passphrase")), "passphrase_set": bool(sec.get("passphrase")),
            "server_key_set": bool(sec.get("server_key")), "crypto": offsite_crypto_ok(), "enabled": feature_on("offsite")}


def save_offsite(data):
    cur = offsite_settings()
    sec = _read_json("offsite-secrets.json", {})
    if "kind" in data:
        if data["kind"] not in ("", "folder", "server"):
            raise ValueError("kind is folder or server")
        cur["kind"] = data["kind"]
    if "folder" in data:
        f = os.path.expanduser(str(data["folder"] or "").strip())
        if f and not os.path.isdir(f):
            raise ValueError(f"folder not found: {f}")
        cur["folder"] = f
    if "server" in data:
        srv = str(data["server"] or "").strip().rstrip("/")
        if srv and not re.match(r"^https?://[\w.\-\[\]:]+$", srv):
            raise ValueError("the other server's address, like http://100.101.1.2:8092")
        cur["server"] = srv
    if "keep" in data:
        cur["keep"] = int(data["keep"])
    if data.get("passphrase"):
        if len(str(data["passphrase"])) < 12:
            raise ValueError("use a passphrase of at least 12 characters (a few words is best)")
        sec["passphrase"] = str(data["passphrase"])
    if data.get("server_key"):
        sec["server_key"] = str(data["server_key"]).strip()
    if cur["kind"] == "folder" and not cur["folder"]:
        raise ValueError("which folder?")
    if cur["kind"] == "server" and not cur["server"]:
        raise ValueError("which server?")
    _write_json("offsite.json", cur)
    _write_json("offsite-secrets.json", sec, private=True)
    timeline_add("settings", "Off-site backup settings changed", cur["kind"] or "off")
    return offsite_status()


def _offsite_key(passphrase, salt, n=2 ** 15):
    return _hashlib.scrypt(passphrase.encode(), salt=salt, n=n, r=8, p=1, maxmem=128 * 1024 * 1024, dklen=32)


def offsite_encrypt(src, dest, passphrase):
    """AES-256-GCM in 1 MB chunks; each chunk's number (and whether it's the last) is authenticated, so chunks
    can't be reordered, dropped or cut off unnoticed."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    import secrets as _s
    salt, prefix = _s.token_bytes(16), _s.token_bytes(4)
    header = {"salt": base64.b64encode(salt).decode(), "n": 2 ** 15, "r": 8, "p": 1, "chunk": OFFSITE_CHUNK,
              "prefix": base64.b64encode(prefix).decode(), "name": os.path.basename(src)}
    head = OFFSITE_MAGIC + json.dumps(header).encode() + b"\n"
    aes = AESGCM(_offsite_key(passphrase, salt))
    size = os.path.getsize(src)
    with open(src, "rb") as f, open(dest + ".part", "wb") as out:
        out.write(head)
        i = 0
        while True:
            data = f.read(OFFSITE_CHUNK)
            last = f.tell() >= size
            aad = head + _struct.pack(">QB", i, 1 if last else 0)
            ct = aes.encrypt(prefix + _struct.pack(">Q", i), data, aad)
            out.write(_struct.pack(">I", len(ct)) + ct)
            i += 1
            if last:
                break
    os.replace(dest + ".part", dest)
    return dest


def offsite_decrypt(src, dest, passphrase):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    with open(src, "rb") as f:
        if f.read(len(OFFSITE_MAGIC)) != OFFSITE_MAGIC:
            raise ValueError("that isn't a StellAI off-site copy")
        line = f.readline()
        header = json.loads(line)
        head = OFFSITE_MAGIC + line
        aes = AESGCM(_offsite_key(passphrase, base64.b64decode(header["salt"]), header["n"]))
        prefix = base64.b64decode(header["prefix"])
        with open(dest + ".part", "wb") as out:
            i, last = 0, False
            while not last:
                n = f.read(4)
                if len(n) < 4:
                    raise ValueError("the copy is cut short")
                ct = f.read(_struct.unpack(">I", n)[0])
                for flag in (0, 1):
                    try:
                        out.write(aes.decrypt(prefix + _struct.pack(">Q", i), ct, head + _struct.pack(">QB", i, flag)))
                        last = bool(flag)
                        break
                    except InvalidTag:
                        if flag:
                            raise ValueError("wrong passphrase, or the copy was changed")
                i += 1
            if f.read(1):
                raise ValueError("there's extra data after the end of the copy")
    os.replace(dest + ".part", dest)
    return dest


def offsite_copy(zip_path=None):
    st = offsite_status()
    if not st["configured"]:
        raise ValueError("no off-site copy is set up")
    if not st["crypto"]:
        raise ValueError("this server needs the cryptography package for off-site copies (Setup checklist)")
    files = _backup_files(BACKUP["dir"])
    zip_path = zip_path or (os.path.join(BACKUP["dir"], files[-1]) if files else "")
    if not zip_path:
        raise ValueError("no backup to copy yet")
    sec = _read_json("offsite-secrets.json", {})
    with OFFSITE["lock"]:
        OFFSITE["running"] = True
        try:
            name = os.path.basename(zip_path) + ".enc"
            with tempfile.TemporaryDirectory() as tmp:
                enc = offsite_encrypt(zip_path, os.path.join(tmp, name), sec["passphrase"])
                if st["kind"] == "folder":
                    import shutil
                    shutil.copyfile(enc, os.path.join(st["folder"], name + ".part"))
                    os.replace(os.path.join(st["folder"], name + ".part"), os.path.join(st["folder"], name))
                    old = sorted(f for f in os.listdir(st["folder"]) if f.startswith("stellai-backup-") and f.endswith(".enc"))
                    for f in old[:-st["keep"]]:
                        os.remove(os.path.join(st["folder"], f))
                else:
                    with open(enc, "rb") as f:
                        req = urllib.request.Request(st["server"] + "/backups/receive", data=f, method="PUT", headers={
                            "Authorization": f"Bearer {sec.get('server_key', '')}", "X-Name": name,
                            "X-From": socket_name(), "Content-Length": str(os.path.getsize(enc)),
                            "Content-Type": "application/octet-stream"})
                        urllib.request.urlopen(req, timeout=1800).close()
            cur = offsite_settings()
            cur.update(last_name=name, last_at=_now_ms(), error="")
            _write_json("offsite.json", cur)
            log(f"off-site copy: {name} → {st['folder'] or st['server']}")
            return cur
        except Exception as e:   # noqa: BLE001
            cur = offsite_settings()
            cur["error"] = str(e)[:300]
            _write_json("offsite.json", cur)
            problem_note("backup", "Off-site copy failed", str(e))
            raise
        finally:
            OFFSITE["running"] = False


def socket_name():
    import socket
    return re.sub(r"[^\w.-]", "-", socket.gethostname())[:40] or "stellai"


@upkeep_every(1800, "offsite-copy")
def _offsite_tick(now):
    st = offsite_status()
    if not (st["configured"] and st["enabled"] and st["crypto"]) or OFFSITE["running"]:
        return
    files = _backup_files(BACKUP["dir"]) if BACKUP["dir"] else []
    if files and files[-1] + ".enc" != st["last_name"]:
        try:
            offsite_copy()
        except Exception as e:   # noqa: BLE001
            log(f"off-site copy failed: {e}")


def install_crypto_lib(task=None):
    if getattr(sys, "frozen", False):
        raise RuntimeError("the Windows app includes it; update the app")
    _run([sys.executable, "-m", "pip", "install", "--quiet", "cryptography>=42"], timeout=900)
    return "cryptography"


DEPS["crypto_lib"] = {"label": "Encryption library", "for": "encrypted off-site backup copies", "size": "about 5 MB",
                      "needs": [], "check": lambda: (offsite_crypto_ok(), "installed" if offsite_crypto_ok() else "missing"),
                      "install": install_crypto_lib}


def _durability_routes(routes, cfg, chats):
    @routes.add("GET", "/backups/offsite")
    def get_offsite(self, path, m):
        return self.send_json(200, offsite_status())

    @routes.add("POST", "/backups/offsite")   # {kind: folder|server|"", folder, server, server_key, passphrase, keep}
    def post_offsite(self, path, m):
        try:
            return self.send_json(200, save_offsite(json_body(self, 5000)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/backups/offsite/now")
    def post_offsite_now(self, path, m):
        try:
            return self.send_json(200, offsite_copy())
        except Exception as e:   # noqa: BLE001
            return self.send_json(400, {"error": str(e)[:300]})

    @routes.add("PUT", "/backups/receive")   # another StellAI server's encrypted copy (it can't be read here)
    def put_offsite_receive(self, path, m):
        name = os.path.basename(self.headers.get("X-Name") or "")
        src = re.sub(r"[^\w.-]", "-", self.headers.get("X-From") or "other")[:40]
        if not re.fullmatch(r"stellai-backup-[\w-]+\.zip\.enc", name):
            return self.send_json(400, {"error": "not an off-site copy"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 20 * 1024 ** 3:
            return self.send_json(400, {"error": "bad size"})
        folder = os.path.join(BACKUP["dir"], "from-" + src)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name + ".part"), "wb") as out:
            left = n
            while left:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    break
                out.write(chunk)
                left -= len(chunk)
        if left:
            os.remove(os.path.join(folder, name + ".part"))
            return self.send_json(400, {"error": "cut short"})
        os.replace(os.path.join(folder, name + ".part"), os.path.join(folder, name))
        old = sorted(f for f in os.listdir(folder) if f.endswith(".enc"))
        for f in old[:-14]:
            os.remove(os.path.join(folder, f))
        return self.send_json(200, {"stored": name})

    @routes.add("GET", "/backups/restore-check")
    def get_restore_check(self, path, m):
        return self.send_json(200, _read_json("restore-check.json", {}))

    @routes.add("POST", "/backups/restore-check")
    def post_restore_check(self, path, m):
        return self.send_json(200, restore_check())

    @routes.add("GET", "/migrations")
    def get_migrations(self, path, m):
        return self.send_json(200, {"version": schema_version(), "latest": MIGRATIONS[-1][0],
                                    "steps": [{"n": n, "what": w} for n, w, _ in MIGRATIONS]})


EXTRA_ROUTES.append(_durability_routes)
