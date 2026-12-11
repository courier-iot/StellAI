# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Starseed, her own small model (0.59) -------------------------------------------------------------------------
# Starseed (github.com/courier-iot/Starseed) is a model trained from scratch on your own hardware. Its `serve` command
# answers like llama-server, and StellAI can run it beside itself (on a PC or a server alike).
# Settings → Starseed:
#   · Off.
#   · Shadow: Starseed quietly answers alongside her main model; you only see the main model's reply, but both are
#     kept side by side (Settings → Starseed → Recent comparisons), so you can see when it's ready.
#   · Router: Starseed answers what it's good at (small talk, greetings, thanks, how she's doing, quick personal
#     replies). Anything that needs tools, facts, code, photos, a project or a long answer stays with her main model,
#     and so does anything Starseed isn't sure of (its confidence), or when it's down or slow.
#   · Voice rewrite (Router, off by default): short plain answers from her main model are reworded by Starseed in
#     her voice, kept only if every number and name survived and the length stayed close. Never for code, links,
#     tables, tool results or long answers.
# A "⇄ Starseed answered" line marks its replies in every app ("⇄" lines aren't shown to the models).
# StellAI can start Starseed itself: give it Starseed's folder (the one with .venv) and it runs
# `python -m starseed serve` there, restarting it if it stops.
STARSEED_MODES = ("off", "shadow", "router")
STARSEED_DEFAULTS = {"mode": "off", "url": "http://127.0.0.1:8093", "key": "", "folder": "", "autostart": True,
                     "device": "cpu", "threads": 0, "max_words": 30, "min_confidence": -2.5, "rewrite": False,
                     "timeout": 25, "network": True}
STARSEED = {"lock": threading.Lock(), "proc": None, "status": "stopped", "error": "", "started": 0, "restarts": 0,
            "thread": None, "stop": threading.Event()}
STARSEED_NEEDS_MAIN = re.compile(
    r"\b(weather|news|price|prices|cost|costs|stock|latest|current|today'?s|tomorrow'?s|schedule|calendar|remind|"
    r"reminder|timer|alarm|list|note|remember|forget|search|look ?up|find|open|play|turn (on|off)|switch|call|text|"
    r"email|message|send|calculate|convert|translate|code|python|kotlin|script|error|bug|install|download|"
    r"who (is|was|won|made)|when (is|was|did|does)|where (is|are|was)|how (much|many|far|long|old|do|does|to)|"
    r"what (is|are|was|were|does) (a|an|the)\b|define|explain|why (do|does|is|are))\b|\d|```|`|https?://", re.I)
STARSEED_LINE = "⇄ Starseed answered"
STARSEED_REWORD_LINE = "⇄ Reworded in her voice by Starseed"


def starseed_settings():
    d = _read_json("starseed.json", {})
    s = dict(STARSEED_DEFAULTS)
    for k, v in d.items():
        if k in s and isinstance(v, type(s[k])) or (k in ("min_confidence",) and isinstance(v, (int, float))):
            s[k] = v
    if s["mode"] not in STARSEED_MODES:
        s["mode"] = "off"
    s["key"] = str(_starseed_secrets().get("key") or "")   # kept apart, out of backups
    return s


# ---- keys (0.60): Starseed's own key (its page and its replies), and a service key it reads her training set with
def _starseed_secrets():
    return _read_json("starseed-secrets.json", {})


def _starseed_secrets_update(**kv):
    cur = _starseed_secrets()
    cur.update(kv)
    _write_json("starseed-secrets.json", cur)
    return cur


def starseed_ensure_key():
    """Starseed's own key: made once (its page is reachable on your network, so it always has one)."""
    import secrets as _s
    key = str(_starseed_secrets().get("key") or "")
    if not key:
        key = "ss-" + _s.token_urlsafe(24)
        _starseed_secrets_update(key=key)
    return key


def starseed_sync_key():
    """A service key that can only read her training set (Settings → Security and devices shows it; removing it
    there cuts Starseed off, and a new one is made the next time StellAI starts Starseed)."""
    sec = _starseed_secrets()
    did, key = sec.get("device_id"), sec.get("device_key")
    if did and key and any(d["id"] == did for d in devices()):
        return key
    made = device_add("Starseed (training sync)", "owner")
    with DEVICES["lock"]:
        items = devices()
        for d in items:
            if d["id"] == made["id"]:
                d["scope"] = "starseed"
        _write_json("devices.json", items, private=True)
    _starseed_secrets_update(device_id=made["id"], device_key=made["key"])
    return made["key"]


def starseed_env():
    """What StellAI tells Starseed when it starts it: where StellAI is, and the key to read her training set with."""
    return {"STARSEED_HUB": f"http://127.0.0.1:{_hub_port()}", "STARSEED_HUB_KEY": starseed_sync_key()}


def save_starseed(data):
    cur = starseed_settings()
    if "mode" in data and data["mode"] not in STARSEED_MODES:
        raise ValueError("the mode is off, shadow or router")
    if "url" in data and data["url"] and not re.match(r"^https?://[\w.\-\[\]:]+(:\d+)?/?$", str(data["url"])):
        raise ValueError("the address looks like http://127.0.0.1:8093")
    if "device" in data and data["device"] not in ("cpu", "cuda"):
        raise ValueError("the device is cpu or cuda")
    for k in ("mode", "url", "folder", "device"):
        if k in data:
            cur[k] = str(data[k] or "").strip()
    if "key" in data:
        _write_json("starseed-secrets.json", {"key": str(data["key"] or "").strip()})
    for k in ("autostart", "rewrite", "network"):
        if k in data:
            cur[k] = bool(data[k])
    if "threads" in data:
        cur["threads"] = max(0, min(64, int(data["threads"])))
    if "max_words" in data:
        cur["max_words"] = max(3, min(200, int(data["max_words"])))
    if "min_confidence" in data:
        cur["min_confidence"] = max(-20.0, min(0.0, float(data["min_confidence"])))
    if "timeout" in data:
        cur["timeout"] = max(3, min(120, int(data["timeout"])))
    if cur["folder"] and not os.path.isdir(cur["folder"]):
        raise ValueError(f"there's no folder at {cur['folder']}")
    cur["url"] = cur["url"] or STARSEED_DEFAULTS["url"]
    _write_json("starseed.json", {k: v for k, v in cur.items() if k != "key"})
    starseed_supervise()
    return starseed_payload()


def _starseed_tables():
    if STARSEED.get("tables"):
        return
    with CHATS.lock:
        CHATS.db.executescript("""
            CREATE TABLE IF NOT EXISTS starseed_log(id TEXT PRIMARY KEY, at INTEGER, conv_id TEXT, kind TEXT,
                user_text TEXT, starseed_text TEXT, confidence REAL, outcome TEXT, ms INTEGER);
            CREATE INDEX IF NOT EXISTS starseed_log_at ON starseed_log(at);
        """)
        CHATS.db.commit()
    STARSEED["tables"] = True


def _starseed_note(conv_id, kind, user_text, text, confidence, outcome, ms):
    _starseed_tables()
    with CHATS.lock:
        CHATS.db.execute("INSERT INTO starseed_log VALUES(?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex[:12], _now_ms(), conv_id, kind, user_text[:2000], (text or "")[:4000],
                          confidence, outcome, ms))
        CHATS.db.execute("DELETE FROM starseed_log WHERE at < ?", (_now_ms() - 60 * 86400_000,))
        CHATS.db.commit()


# ---- talking to Starseed ------------------------------------------------------------------------------------------
def starseed_ask(messages, max_tokens=200, temperature=0.7, s=None):
    """{"text", "confidence", "ms"} from Starseed's server. Raises on any problem (the caller falls back)."""
    s = s or starseed_settings()
    body = {"model": "starseed", "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    headers = {"Content-Type": "application/json"}
    if s["key"]:
        headers["Authorization"] = "Bearer " + s["key"]
    t0 = time.time()
    req = urllib.request.Request(s["url"].rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=s["timeout"]) as r:
        j = json.load(r)
    text = str(((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    conf = (j.get("starseed") or {}).get("confidence")
    return {"text": text, "confidence": float(conf) if conf is not None else -99.0,
            "ms": int((time.time() - t0) * 1000)}


def starseed_health(s=None):
    s = s or starseed_settings()
    try:
        with urllib.request.urlopen(s["url"].rstrip("/") + "/health", timeout=3) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def starseed_eligible(text, run=None, s=None):
    """(True, "") when this message is Starseed's kind: short, chatty, no tools, facts or code. Else (False, why)."""
    s = s or starseed_settings()
    t = (text or "").strip()
    if not t:
        return False, "empty"
    if len(t.split()) > s["max_words"]:
        return False, "long message"
    if REPLY_PHOTO.search(t):
        return False, "photo"
    if STARSEED_NEEDS_MAIN.search(t):
        return False, "needs facts or tools"
    if run is not None:
        if getattr(run, "project_id", ""):
            return False, "project chat"
        if (getattr(run, "chat_mode", "") or "general") != "general":
            return False, "a mode"
    base = set(select_tools("ok"))
    if set(select_tools(t)) - base:
        return False, "needs tools"
    return True, ""


def _starseed_history(conv_id, turns=8):
    hist = _reply_history(_reply_messages(conv_id))
    out = [{"role": h["role"], "content": REPLY_PHOTO.sub("", h.get("_text") or h["content"]).strip()
            if h["role"] == "user" else str(h["content"]).strip()} for h in hist if isinstance(h.get("content"), str)]
    return [m for m in out if m["content"]][-turns:]


def starseed_route(run):
    """Router mode: Starseed answers this message if it's its kind and it's sure. True if it answered."""
    s = starseed_settings()
    if s["mode"] != "router":
        return False
    hist = _starseed_history(run.conv)
    last = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
    ok, why = starseed_eligible(last, run, s)
    if not ok:
        return False
    run.emit({"type": "status", "text": "Starseed is answering…"})
    try:
        r = starseed_ask(hist, 200, 0.7, s)
    except (urllib.error.URLError, OSError, ValueError, KeyError, TimeoutError) as e:
        _starseed_note(run.conv, "router", last, "", None, f"unreachable: {e}"[:200], 0)
        return False
    if len(r["text"]) < 2 or r["confidence"] < s["min_confidence"]:
        _starseed_note(run.conv, "router", last, r["text"], r["confidence"], "unsure: passed on", r["ms"])
        return False
    run.emit({"type": "delta", "text": r["text"], "reasoning": ""})
    _reply_save(run, "tool", STARSEED_LINE)
    _reply_save(run, "assistant", r["text"])
    _starseed_note(run.conv, "router", last, r["text"], r["confidence"], "answered", r["ms"])
    return True


def starseed_shadow(run):
    """Shadow mode: Starseed answers in the background; nothing is shown, both replies are kept to compare."""
    s = starseed_settings()
    if s["mode"] != "shadow":
        return
    hist = _starseed_history(run.conv)
    last = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
    if not last:
        return
    ok, why = starseed_eligible(last, run, s)
    conv = run.conv

    def go():
        try:
            r = starseed_ask(hist, 200, 0.7, s)
            sure = r["confidence"] >= s["min_confidence"]
            _starseed_note(conv, "shadow", last, r["text"], r["confidence"],
                           ("would answer" if sure else "would pass on: unsure") if ok else f"would pass on: {why}",
                           r["ms"])
        except (urllib.error.URLError, OSError, ValueError, KeyError, TimeoutError) as e:
            _starseed_note(conv, "shadow", last, "", None, f"unreachable: {e}"[:200], 0)
    threading.Thread(target=go, daemon=True, name="starseed-shadow").start()


STARSEED_FACTS = re.compile(r"[A-Za-z]*\d[\w.,:/-]*|\b[A-Z][\w'-]+")
STARSEED_COMMON = {"The", "This", "That", "These", "Those", "It", "It's", "Its", "I", "I'm", "I'll", "I've", "You",
                   "You're", "Your", "She", "He", "We", "They", "A", "An", "In", "On", "At", "If", "So", "But", "And",
                   "Or", "Yes", "No", "Sure", "Well", "Hi", "Hello", "Hey", "Thanks", "Thank", "There", "Here", "What",
                   "When", "Where", "Why", "How", "Just", "Also", "Then", "Now", "My", "Our", "Of", "For", "To", "As",
                   "Let", "Let's", "Great", "Okay", "OK", "Oh", "Good", "Nice", "Sorry", "Not", "All", "Some", "Most",
                   "One", "Each", "Every", "Maybe", "Probably", "Usually", "Sometimes", "Try", "Remember", "Note"}


def starseed_reword_ok(original, reworded):
    """True when the rewrite kept every number and name (any word with a digit or a capital that isn't just a
    sentence starter), and stayed about as long."""
    if not reworded or not (0.5 <= len(reworded) / max(1, len(original)) <= 1.8):
        return False
    facts = {f.rstrip(".,:") for f in STARSEED_FACTS.findall(original)} - STARSEED_COMMON - {""}
    return all(f in reworded for f in facts)


def starseed_maybe_reword(run, text, used_tools):
    """Router + voice rewrite: her main model's short plain answer, reworded by Starseed. The original if not."""
    s = starseed_settings()
    if s["mode"] != "router" or not s["rewrite"] or used_tools or not text:
        return text
    if len(text) > 500 or re.search(r"```|`|https?://|\|.*\||^\s*[-*#\d]+[.)]?\s", text, re.M):
        return text
    hist = _starseed_history(run.conv)
    last = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
    try:
        r = starseed_ask([{"role": "user", "content": "Say this in your own words, keeping every fact, number and "
                                                      "name exactly: " + text}], 220, 0.5, s)
    except (urllib.error.URLError, OSError, ValueError, KeyError, TimeoutError) as e:
        _starseed_note(run.conv, "rewrite", last, "", None, f"unreachable: {e}"[:200], 0)
        return text
    if r["confidence"] < s["min_confidence"] or not starseed_reword_ok(text, r["text"]):
        _starseed_note(run.conv, "rewrite", last, r["text"], r["confidence"], "kept the original", r["ms"])
        return text
    _reply_save(run, "tool", STARSEED_REWORD_LINE)
    _starseed_note(run.conv, "rewrite", last, r["text"], r["confidence"], "reworded", r["ms"])
    return r["text"]


# ---- running Starseed beside StellAI -----------------------------------------------------------------------------
def starseed_python(folder):
    for p in (os.path.join(folder, ".venv", "bin", "python"), os.path.join(folder, ".venv", "Scripts", "python.exe")):
        if os.path.isfile(p):
            return p
    return ""


def starseed_command(s):
    """The command that starts Starseed's server from its folder, or (None, why not)."""
    if not s["folder"]:
        return None, "no Starseed folder set"
    py = starseed_python(s["folder"])
    if not py:
        return None, "Starseed's folder has no .venv yet (run its setup script first)"
    u = urlparse(s["url"])
    if (u.hostname or "") not in ("127.0.0.1", "localhost", "::1"):
        return None, "the address isn't on this computer, so StellAI doesn't start it"
    cmd = [py, "-m", "starseed", "serve", "--port", str(u.port or 8093), "--device", s["device"]]
    if s.get("network", True):
        cmd.append("--network")      # its page on your network and Tailscale (never the open internet)
    if s["threads"]:
        cmd += ["--threads", str(s["threads"])]
    if s["key"]:
        cmd += ["--key", s["key"]]
    return cmd, ""


def _starseed_loop():
    backoff = 5
    while not STARSEED["stop"].is_set():
        s = starseed_settings()
        if s["mode"] != "off" and s["autostart"] and not s["key"]:
            starseed_ensure_key()
            s = starseed_settings()
        cmd, why = starseed_command(s)
        if s["mode"] == "off" or not s["autostart"] or not cmd:
            STARSEED["status"], STARSEED["error"] = "stopped", why if s["mode"] != "off" and s["autostart"] else ""
            break
        log_path = tools_dir("starseed.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        if os.path.exists(log_path) and os.path.getsize(log_path) > 2_000_000:
            os.replace(log_path, log_path + ".old")
        with open(log_path, "ab") as logf:
            try:
                p = subprocess.Popen(cmd, cwd=s["folder"], stdout=logf, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, env=dict(os.environ, **starseed_env()),
                                     creationflags=0x08000000 if os.name == "nt" else 0)
            except (OSError, ValueError) as e:
                STARSEED["status"], STARSEED["error"] = "failed", str(e)
                break
            STARSEED.update(proc=p, status="running", error="", started=_now_ms())
            log(f"starseed: started ({' '.join(cmd[1:])})")
            while p.poll() is None and not STARSEED["stop"].is_set():
                time.sleep(1)
            if STARSEED["stop"].is_set():
                break
        ran = (_now_ms() - STARSEED["started"]) / 1000
        STARSEED["restarts"] += 1
        STARSEED["status"], STARSEED["error"] = "restarting", f"it stopped (code {p.returncode}); see {log_path}"
        log(f"starseed: stopped with code {p.returncode} after {ran:.0f} s; restarting in {backoff} s")
        backoff = 5 if ran > 120 else min(300, backoff * 2)
        if STARSEED["stop"].wait(backoff):
            break
    STARSEED["proc"] = None


def starseed_stop():
    STARSEED["stop"].set()
    p = STARSEED.get("proc")
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    t = STARSEED.get("thread")
    if t and t.is_alive() and t is not threading.current_thread():
        t.join(15)
    STARSEED.update(proc=None, thread=None, status="stopped")


def starseed_supervise(restart=False):
    """Starts, keeps or stops Starseed to match the settings."""
    with STARSEED["lock"]:
        s = starseed_settings()
        cmd, _ = starseed_command(s)
        want = s["mode"] != "off" and s["autostart"] and cmd is not None
        running = STARSEED.get("thread") is not None and STARSEED["thread"].is_alive()
        if running and (restart or not want):
            starseed_stop()
            running = False
        if want and not running:
            STARSEED["stop"] = threading.Event()
            STARSEED["thread"] = threading.Thread(target=_starseed_loop, daemon=True, name="starseed")
            STARSEED["thread"].start()


def starseed_payload():
    s = starseed_settings()
    cmd, why = starseed_command(s)
    u = urlparse(s["url"])
    local = (u.hostname or "") in ("127.0.0.1", "localhost", "::1")
    out = {**{k: v for k, v in s.items() if k != "key"}, "has_key": bool(s["key"]), "modes": list(STARSEED_MODES),
           # Open Starseed: its page on this server's address (the browser fills in the host it used for StellAI)
           "open": {"port": u.port or 8093, "key": s["key"]} if local and s.get("network", True) else None,
           "installed": bool(starseed_installed_version()), "install": starseed_install_state(),
           "process": {"status": STARSEED["status"], "error": STARSEED["error"] or (why if s["autostart"] else ""),
                       "restarts": STARSEED["restarts"], "can_start": cmd is not None},
           "health": starseed_health(s) if s["mode"] != "off" else None}
    return out


def starseed_log(limit=50, kind=""):
    """Recent Starseed replies, each beside what her main model said to the same message (shadow comparisons)."""
    _starseed_tables()
    with CHATS.lock:
        rows = CHATS.db.execute("SELECT id, at, conv_id, kind, user_text, starseed_text, confidence, outcome, ms "
                                "FROM starseed_log WHERE (?='' OR kind=?) ORDER BY at DESC LIMIT ?",
                                (kind, kind, limit)).fetchall()
    out = []
    for r in rows:
        e = dict(zip(("id", "at", "conv_id", "kind", "user", "starseed", "confidence", "outcome", "ms"), r))
        if e["kind"] == "shadow":
            try:
                main = next((m["text"] for m in _reply_messages(e["conv_id"])
                             if m["role"] == "assistant" and m["created_at"] >= e["at"] - 5000), "")
            except sqlite3.Error:
                main = ""
            e["main"] = main[:2000]
        out.append(e)
    counts = {}
    with CHATS.lock:
        for kind_, outcome, n in CHATS.db.execute("SELECT kind, outcome, COUNT(*) FROM starseed_log "
                                                  "WHERE at > ? GROUP BY kind, outcome", (_now_ms() - 7 * 86400_000,)):
            counts.setdefault(kind_, {})[outcome.split(":")[0]] = counts.setdefault(kind_, {}).get(
                outcome.split(":")[0], 0) + n
    return {"entries": out, "week": counts}


# ---- installing Starseed from the Setup checklist (0.60) ----------------------------------------------------------
# One click: the newest Starseed release from GitHub (its checksum checked) into StellAI's own tools folder, its own
# Python environment with PyTorch (with CUDA when there's an NVIDIA card), then StellAI connects and starts it.
# Works the same in a Proxmox container, on a Linux server or on a Windows PC. Updating keeps your data, runs, ladder
# and configs: only Starseed's own code is replaced.
STARSEED_REPO = "courier-iot/Starseed"
STARSEED_KEEP = {"data", "runs", "ladder", ".starseed", ".venv", "configs"}


def starseed_dir():
    return tools_dir("starseed")


def starseed_installed_version(folder=None):
    folder = folder or starseed_dir()
    try:
        with open(os.path.join(folder, "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        return ""
    return v if os.path.isfile(os.path.join(folder, "starseed", "__init__.py")) and starseed_python(folder) else ""


def _starseed_merge(new_dir, dest):
    """Starseed's code from new_dir into dest; your data, runs, ladder and environment stay, configs only gain files."""
    os.makedirs(dest, exist_ok=True)
    for name in os.listdir(new_dir):
        src, dst = os.path.join(new_dir, name), os.path.join(dest, name)
        if name in STARSEED_KEEP:
            if name == "configs" and os.path.isdir(src):
                os.makedirs(dst, exist_ok=True)
                for f in os.listdir(src):
                    if not os.path.exists(os.path.join(dst, f)):
                        shutil.copy2(os.path.join(src, f), os.path.join(dst, f))
            continue
        if os.path.isdir(dst) and not os.path.islink(dst):
            shutil.rmtree(dst)
        elif os.path.exists(dst):
            os.remove(dst)
        shutil.move(src, dst)


def install_starseed(task=None):
    rel = _http_json(f"{GH_API}/repos/{STARSEED_REPO}/releases/latest")
    asset = next((a for a in rel.get("assets") or [] if re.fullmatch(r"Starseed-v[\d.]+\.zip", a.get("name", ""))), None)
    if not asset:
        raise RuntimeError("couldn't find Starseed's download in its newest release (it needs v0.3.0 or newer)")
    digest = str(asset.get("digest") or "")
    if not digest:
        raise RuntimeError("Starseed's release doesn't list a checksum, so it wasn't installed")
    arc = download_checked(asset["browser_download_url"], tools_dir("downloads", asset["name"]), digest, task, "Starseed")
    if task is not None:
        task_check(task, None, "Unpacking Starseed…")
    tmp = tools_dir("starseed.new")
    extract_into(arc, tmp)
    os.remove(arc)
    _starseed_merge(tmp, starseed_dir())
    shutil.rmtree(tmp, ignore_errors=True)
    folder = starseed_dir()
    if not starseed_python(folder):
        uv = uv_exe() or install_uv(task)
        if task is not None:
            task_check(task, None, "Making Starseed's Python environment (PyTorch: about 3 GB)…")
        _run([uv, "venv", "--python", "3.11", os.path.join(folder, ".venv")], timeout=1800)
    py = starseed_python(folder)
    uv = uv_exe() or install_uv(task)
    gpu = bool(shutil.which("nvidia-smi"))
    if task is not None:
        task_check(task, None, f"Installing PyTorch ({'with CUDA' if gpu else 'for the CPU'}) and Starseed's parts…")
    index = "https://download.pytorch.org/whl/cu124" if gpu else "https://download.pytorch.org/whl/cpu"
    _run([uv, "pip", "install", "--python", py, "torch", "--index-url", index], timeout=7200)
    _run([uv, "pip", "install", "--python", py, "-r", os.path.join(folder, "requirements.txt"), "pyarrow"], timeout=3600)
    cur = starseed_settings()
    if not cur["folder"] or cur["folder"] == folder:
        data = {"folder": folder, "autostart": True}
        if cur["mode"] == "off":
            data["mode"] = "shadow"       # installed to be used: it starts listening (shadow shows nothing)
        save_starseed(data)
    starseed_supervise(restart=True)
    return f"Starseed {starseed_installed_version(folder)}"


def _starseed_check_text():
    v = starseed_installed_version()
    if not v:
        return "not installed"
    latest = starseed_latest()
    return f"Starseed {v}" + (f" · {latest} is out: update it from the admin page" if latest and _ver(latest) > _ver(v)
                               else "")


DEPS["starseed"] = {"label": "Starseed (her own model)",
                    "for": "her own from-scratch model, beside her main one (Settings → Starseed)",
                    "size": "about 3 GB with PyTorch", "needs": ["uv"],
                    "check": lambda: (bool(starseed_installed_version()), _starseed_check_text()),
                    "install": install_starseed}


STARSEED_RELEASE = {"at": 0, "latest": "", "error": ""}
STARSEED_MARKER = ".install-starseed"      # left by the setup or the Windows installer: install on the first start


def _starseed_fetch_latest():
    try:
        rel = _http_json(f"{GH_API}/repos/{STARSEED_REPO}/releases/latest", timeout=15)
        STARSEED_RELEASE.update(latest=str(rel.get("tag_name") or "").lstrip("v"), error="")
    except (urllib.error.URLError, OSError, ValueError) as e:
        STARSEED_RELEASE["error"] = str(e)[:200]


def starseed_latest(force=False):
    """The newest Starseed release on GitHub: checked at most every 6 hours, in the background (pages never wait
    on GitHub). force=True asks now and waits."""
    stale = time.time() - STARSEED_RELEASE["at"] > 6 * 3600
    if force:
        STARSEED_RELEASE["at"] = time.time()
        _starseed_fetch_latest()
    elif stale:
        STARSEED_RELEASE["at"] = time.time()
        threading.Thread(target=_starseed_fetch_latest, daemon=True, name="starseed-release").start()
    return STARSEED_RELEASE["latest"]


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def starseed_install_state():
    """For the admin page and the StellAI windows: installed, newest, whether an update is waiting, the install."""
    installed = starseed_installed_version()
    latest = starseed_latest()
    t = TOOL_STATE["installing"].get("starseed")
    return {"installed": installed, "latest": latest, "folder": starseed_dir(),
            "update": bool(installed and latest and _ver(latest) > _ver(installed)),
            "task": {k: t.get(k) for k in ("state", "progress", "status", "error", "summary")} if t else None,
            "check_error": STARSEED_RELEASE["error"]}


def starseed_install_start(by="admin"):
    """Installs Starseed, or updates it when it's already there: the same steps as the Setup checklist, started
    straight away because the owner asked for it here (the admin page, a StellAI window, the setup, the terminal)."""
    t = TOOL_STATE["installing"].get("starseed")
    if t and t.get("state") == "running":
        return starseed_install_state()
    updating = bool(starseed_installed_version())
    chain = [n for n in DEPS["starseed"].get("needs", []) if not DEPS[n]["check"]()[0]] + ["starseed"]

    def work(task):
        for dep in chain:
            TOOL_STATE["installing"][dep] = task
            task_check(task, None, f"{'Updating' if dep == 'starseed' and updating else 'Installing'} "
                                   f"{DEPS[dep]['label']}…")
            DEPS[dep]["install"](task)
        v = starseed_installed_version()
        return {"version": v}, f"Starseed {v} {'updated' if updating else 'installed'}"
    task = task_start("Updating Starseed" if updating else "Installing Starseed", work, kind="install")
    TOOL_STATE["installing"]["starseed"] = task
    timeline_add("settings", ("Updating" if updating else "Installing") + " Starseed", f"asked from {by}")
    return starseed_install_state()


def _starseed_marker_check():
    marker = os.path.join(MOVE["base"] or ".", STARSEED_MARKER)
    if os.path.exists(marker):
        try:
            os.remove(marker)
        except OSError:
            return
        log("starseed: the setup asked for Starseed; installing it now")
        starseed_install_start(by="the setup")


def _starseed_startup(cfg):
    _starseed_tables()
    starseed_supervise()
    t = threading.Timer(20, _starseed_marker_check)       # once the hub is fully up
    t.daemon = True
    t.start()


EXTRA_STARTUP.append(_starseed_startup)


def _starseed_routes(routes, cfg, chats):
    @routes.add("GET", "/starseed")
    def get_starseed(self, path, m):
        return self.send_json(200, starseed_payload())

    @routes.add("POST", "/starseed")   # {mode, url, key, folder, autostart, device, threads, max_words, …}
    def post_starseed(self, path, m):
        try:
            return self.send_json(200, save_starseed(json_body(self, 20_000)))
        except (ValueError, TypeError, AttributeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/starseed/restart")
    def post_starseed_restart(self, path, m):
        starseed_supervise(restart=True)
        return self.send_json(200, starseed_payload())

    @routes.add("GET", "/starseed/install")
    def get_starseed_install(self, path, m):
        return self.send_json(200, starseed_install_state())

    @routes.add("POST", "/starseed/install")   # install, or update when it's there (owner, your network only)
    def post_starseed_install(self, path, m):
        if not _admin_allowed(self):
            return
        return self.send_json(200, starseed_install_start(str(json_body(self, 1000).get("by") or "the admin page")[:40]))

    @routes.add("GET", "/starseed/log")   # ?kind=shadow|router|rewrite
    def get_starseed_log(self, path, m):
        q = parse_qs(urlparse(self.path).query)
        return self.send_json(200, starseed_log(50, (q.get("kind") or [""])[0]))


EXTRA_ROUTES.append(_starseed_routes)
