# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- People: voice ID and user profiles (0.42) ------------------------------------------------------------------
# Profiles: the owner (everything, as before), adults (their own memory; no projects, GitHub, email, chat history or
# server settings), kids and guests (no locks, projects, GitHub, memory, phone actions or anything personal). A chat
# started by anyone but the owner is private: it's never learned from.
#
# Voice ID: a small speaker-recognition model (WeSpeaker ResNet34, ~26 MB, runs on the CPU in a fraction of a second)
# turns a few seconds of speech into a voiceprint. Each person records a few samples once (Settings → People);
# afterwards /transcribe says who spoke, and the screen sends that with the message. Unknown voices are guests (or
# the owner, if you prefer). Voiceprints stay on this server: they're not in backups and don't move with Stella.
#
# The engine runs in the hub's own Python when it has numpy and onnxruntime, otherwise in a small worker process
# with its own Python environment (Setup checklist → Voice ID: uv makes it, ~60 MB).

PEOPLE = {"lock": threading.Lock(), "engine": None, "proc": None, "err": ""}
ROLES = ("owner", "adult", "kid", "guest", "kiosk")
ROLE_LABELS = {"owner": "Owner", "adult": "Adult", "kid": "Kid", "guest": "Guest", "kiosk": "Kiosk"}
PROFILE_ROLES = ("adult", "kid", "kiosk")      # the ones you add in Settings → People
VOICEID_MODEL = {
    "name": "wespeaker_en_voxceleb_resnet34.onnx",
    "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
           "wespeaker_en_voxceleb_resnet34.onnx",
    "sha256": "6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8",
}
VOICEID_PACKAGES = ["onnxruntime==1.20.1", "numpy>=1.24,<3"]
VOICE_MIN_SECONDS = 1.0
VOICE_SAMPLES_MAX = 10
PROFILES_MAX = 12

# Shared by the in-hub engine and the worker: Kaldi-style 80-bin log-mel features (what WeSpeaker was trained on),
# then the model's 256-number embedding, normalised so a dot product is the cosine similarity.
VOICEID_CODE = r'''
import numpy as np


def fbank(pcm, rate=16000, bins=80):
    x = np.asarray(pcm, dtype=np.float32)            # int16 scale: this model wants unnormalised samples
    if rate != 16000:
        n = int(len(x) * 16000 / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
        rate = 16000
    fl, fs, nfft = 400, 160, 512
    if len(x) < fl:
        return np.zeros((0, bins), np.float32)
    n = 1 + (len(x) - fl) // fs
    idx = np.arange(fl)[None, :] + fs * np.arange(n)[:, None]
    fr = x[idx]
    fr = fr - fr.mean(axis=1, keepdims=True)
    fr = np.concatenate([fr[:, :1] - 0.97 * fr[:, :1], fr[:, 1:] - 0.97 * fr[:, :-1]], axis=1)
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(fl) / (fl - 1))) ** 0.85
    spec = np.abs(np.fft.rfft(fr * win, nfft)) ** 2
    mel = lambda f: 1127.0 * np.log(1 + f / 700.0)
    pts = np.linspace(mel(20.0), mel(rate / 2), bins + 2)
    fmel = mel(np.arange(nfft // 2 + 1) * rate / nfft)
    w = np.zeros((bins, nfft // 2 + 1), np.float32)
    for b in range(bins):
        l, c, r = pts[b], pts[b + 1], pts[b + 2]
        w[b] = np.clip(np.minimum((fmel - l) / (c - l), (r - fmel) / (r - c)), 0, None)
    feat = np.log(np.maximum(spec @ w.T, np.finfo(np.float32).eps))
    return (feat - feat.mean(axis=0)).astype(np.float32)


class VoiceEngine:
    def __init__(self, model):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.s = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])

    def embed(self, pcm_bytes, rate=16000):
        pcm = np.frombuffer(pcm_bytes, "<i2")
        f = fbank(pcm, rate)
        if len(f) < 50:
            return None
        e = self.s.run(None, {"feats": f[None]})[0][0]
        return (e / (np.linalg.norm(e) + 1e-9)).astype(float).round(5).tolist()
'''
VOICEID_WORKER = VOICEID_CODE + r'''

if __name__ == "__main__":     # one JSON line in ({"pcm": base64, "rate": n}), one JSON line out
    import base64, json, sys
    eng = VoiceEngine(sys.argv[1])
    print("ready", flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            print(json.dumps({"emb": eng.embed(base64.b64decode(req["pcm"]), int(req.get("rate", 16000)))}), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"error": str(e)}), flush=True)
'''


# ---- settings and profiles ------------------------------------------------------------------------------------
def people_settings():
    d = _read_json("people.json", {})
    out = {"unknown": d.get("unknown") if d.get("unknown") in ("guest", "owner") else "guest",
           "threshold": min(0.9, max(0.3, float(d.get("threshold") or 0.5))),
           "owner_name": " ".join(str(d.get("owner_name") or "").split())[:40]}
    items = [p for p in d.get("profiles") or [] if isinstance(p, dict) and p.get("role") in PROFILE_ROLES]
    out["profiles"] = [{"id": "owner", "name": out["owner_name"] or "Owner", "role": "owner"}] + items[:PROFILES_MAX]
    return out


def _save_people(s):
    _write_json("people.json", {"unknown": s["unknown"], "threshold": s["threshold"], "owner_name": s["owner_name"],
                                "profiles": [p for p in s["profiles"] if p["role"] != "owner"]})


GUEST = {"id": "guest", "name": "Guest", "role": "guest"}


def profile_get(pid):
    pid = str(pid or "")
    if pid == "guest":
        return dict(GUEST)
    return next((dict(p) for p in people_settings()["profiles"] if p["id"] == pid), None)


def profile_save(data):
    s = people_settings()
    if "unknown" in data and data["unknown"] in ("guest", "owner"):
        s["unknown"] = data["unknown"]
    if "threshold" in data:
        s["threshold"] = min(0.9, max(0.3, float(data["threshold"])))
    if "owner_name" in data:
        s["owner_name"] = " ".join(str(data["owner_name"] or "").split())[:40]
    p = None
    if data.get("name") or data.get("id"):
        pid = str(data.get("id") or "")
        p = next((x for x in s["profiles"] if x["id"] == pid), None) if pid else None
        if pid == "owner":
            if data.get("name"):
                s["owner_name"] = " ".join(str(data["name"]).split())[:40]
            p = None
        else:
            if not p:
                if pid:
                    raise ValueError("no such person")
                if len(s["profiles"]) > PROFILES_MAX:
                    raise ValueError(f"there are already {PROFILES_MAX} people")
                p = {"id": uuid.uuid4().hex[:8], "created_at": _now_ms()}
                s["profiles"].append(p)
            name = " ".join(str(data.get("name") or p.get("name") or "").split())[:40]
            role = data.get("role") or p.get("role") or "adult"
            if not name:
                raise ValueError("a name, please")
            if role not in PROFILE_ROLES:
                raise ValueError("role is adult, kid or kiosk (guests are anyone not recognised)")
            p.update(name=name, role=role)
            if role == "adult" and "learn" in data:
                p["learn"] = bool(data["learn"])
            if role == "kiosk":
                kiosk_update(p, data)
    _save_people(s)
    timeline_add("settings", f"People: {p['name']} ({ROLE_LABELS[p['role']]})" if p else "People settings changed")
    return people_status()


def profile_delete(pid):
    s = people_settings()
    if pid == "owner":
        raise ValueError("the owner stays")
    keep = [p for p in s["profiles"] if p["id"] != pid]
    if len(keep) == len(s["profiles"]):
        return False
    s["profiles"] = keep
    _save_people(s)
    vp = _voiceprints()
    vp.pop(pid, None)
    _write_json("voiceprints.json", vp, private=True)
    mem = _read_json("profile-memory.json", {})
    mem.pop(pid, None)
    _write_json("profile-memory.json", mem)
    return True


def _voiceprints():
    return {k: v for k, v in _read_json("voiceprints.json", {}).items() if isinstance(v, list)}


def people_status():
    s = people_settings()
    vp = _voiceprints()
    return {**{k: v for k, v in s.items() if k != "profiles"},
            "profiles": [{**p, "label": ROLE_LABELS[p["role"]], "samples": len(vp.get(p["id"], []))} for p in s["profiles"]],
            "engine": voice_engine_state(), "enabled": feature_on("people")}


# ---- the voice engine --------------------------------------------------------------------------------------------
def voiceid_dir(*parts):
    return tools_dir("voice-id", *parts)


def voiceid_model_path():
    override = os.environ.get("STELLAI_VOICEID_MODEL", "")
    return override if override else voiceid_dir(VOICEID_MODEL["name"])


def voiceid_python():
    py = voiceid_dir("venv", "Scripts", "python.exe") if _win() else voiceid_dir("venv", "bin", "python")
    return py if os.path.isfile(py) else ""


def _hub_can_embed():
    try:
        import numpy   # noqa: F401
        import onnxruntime   # noqa: F401
        return True
    except ImportError:
        return False


def voice_engine_state():
    if PEOPLE["engine"] is not None or (PEOPLE["proc"] and PEOPLE["proc"].poll() is None):
        return "ready"
    if not os.path.isfile(voiceid_model_path()):
        return "not installed"
    if not (_hub_can_embed() or voiceid_python()):
        return "not installed"
    return "error: " + PEOPLE["err"] if PEOPLE["err"] else "installed"


def _engine_start():
    """In the hub when it can, else the worker. Called with PEOPLE["lock"] held."""
    model = voiceid_model_path()
    if not os.path.isfile(model):
        raise RuntimeError("Voice ID isn't installed (Settings → Setup checklist)")
    if _hub_can_embed():
        ns = {}
        exec(compile(VOICEID_CODE, "voiceid", "exec"), ns)   # noqa: S102 - our own code, kept as text for the worker
        PEOPLE["engine"] = ns["VoiceEngine"](model)
        return
    py = voiceid_python()
    if not py:
        raise RuntimeError("Voice ID needs its Python environment (Settings → Setup checklist)")
    script = voiceid_dir("worker.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(VOICEID_WORKER)
    p = subprocess.Popen([py, script, model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if (p.stdout.readline() or "").strip() != "ready":
        p.kill()
        raise RuntimeError("the Voice ID worker didn't start")
    PEOPLE["proc"] = p


def voice_embed(pcm, rate=16000):
    """A normalised voiceprint (list of floats) for some speech, or None (too short, or no engine)."""
    if len(pcm) < VOICE_MIN_SECONDS * rate * 2:
        return None
    with PEOPLE["lock"]:
        try:
            if PEOPLE["engine"] is None and not (PEOPLE["proc"] and PEOPLE["proc"].poll() is None):
                _engine_start()
            PEOPLE["err"] = ""
            if PEOPLE["engine"] is not None:
                return PEOPLE["engine"].embed(pcm, rate)
            p = PEOPLE["proc"]
            p.stdin.write(json.dumps({"pcm": base64.b64encode(pcm).decode(), "rate": rate}) + "\n")
            p.stdin.flush()
            out = json.loads(p.stdout.readline() or "{}")
            if "error" in out:
                raise RuntimeError(out["error"])
            return out.get("emb")
        except (OSError, ValueError, RuntimeError) as e:
            PEOPLE["err"] = str(e)[:200]
            if PEOPLE["proc"]:
                PEOPLE["proc"].kill()
                PEOPLE["proc"] = None
            log(f"voice id: {e}")
            return None


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


def voice_enroll(pid, pcm, rate=16000):
    p = profile_get(pid)
    if not p or p["role"] == "guest":
        raise ValueError("no such person")
    emb = voice_embed(pcm, rate)
    if emb is None:
        raise ValueError("couldn't hear enough speech: talk for about five seconds" if not PEOPLE["err"]
                         else "Voice ID isn't working: " + PEOPLE["err"])
    vp = _voiceprints()
    vp[pid] = (vp.get(pid, []) + [emb])[-VOICE_SAMPLES_MAX:]
    _write_json("voiceprints.json", vp, private=True)
    timeline_add("settings", f"Voice sample saved for {p['name']}", f"{len(vp[pid])} sample(s)")
    return {"id": pid, "samples": len(vp[pid])}


def voice_forget(pid):
    vp = _voiceprints()
    n = len(vp.pop(pid, []))
    _write_json("voiceprints.json", vp, private=True)
    return n


def voice_identify(pcm, rate=16000):
    """{id, name, role, score} of whoever spoke, the unknown-voice profile when nobody matches, or None when voice ID
    isn't set up (no voiceprints) or the speech was too short to tell."""
    if not feature_on("people"):
        return None
    vp = _voiceprints()
    if not vp:
        return None
    emb = voice_embed(pcm, rate)
    if emb is None:
        return None
    s = people_settings()
    best, score = None, -1.0
    for pid, samples in vp.items():
        # the average of a person's best two matches: steadier than one sample, kinder than the mean of all
        sims = sorted((_cos(emb, e) for e in samples if len(e) == len(emb)), reverse=True)[:2]
        if sims and sum(sims) / len(sims) > score:
            best, score = pid, sum(sims) / len(sims)
    p = profile_get(best) if best and score >= s["threshold"] else None
    if not p:
        p = profile_get("owner") if s["unknown"] == "owner" else dict(GUEST)
        p["unknown"] = True
    return {**p, "score": round(score, 3)}


TRANSCRIBE_EXTRAS.append(lambda pcm, rate: {"speaker": voice_identify(pcm, rate)} if feature_on("people") else {})


# ---- what each person may do ---------------------------------------------------------------------------------------
# Allow-lists for kids and guests (new tools stay out until they're added here); adults get everything except these.
KID_TOOLS = {"calculate", "web_search", "fetch_page", "ohms_law", "voltage_divider", "led_resistor", "rc_filter",
             "combine_resistors", "standard_resistor", "render_diagram", "avatar_gesture", "switch_mode", "use_skill",
             "set_reminder", "list_reminders", "cancel_reminder", "add_to_list", "show_list", "check_off",
             "set_wake_alarm", "announce", "run_python", "blender_generate", "task_status", "task_result"}
GUEST_TOOLS = {"calculate", "web_search", "fetch_page", "ohms_law", "voltage_divider", "led_resistor", "rc_filter",
               "combine_resistors", "standard_resistor", "render_diagram", "avatar_gesture", "switch_mode", "announce"}
ADULT_BLOCKED = re.compile(r"^(github_\w+|project_\w+|move_stella|import_skills|save_skill|schedule_job|monitor|"
                           r"routine|reverse_files|reach_\w+|search_chats|recall_chat|recall_past_chat|email|send_email|"
                           r"calendar|morning_briefing|look_at_camera|pin_note|library_search)$")
HOME_TOOL = re.compile(r"^mcp__home_assistant__")
OWNER_ONLY = set()      # tools only the owner gets, whatever the role (filled in by 62_working_together)


def profile_of(data):
    """The person a reply is for: the profile the screen sent (from voice ID or its own setting), else the owner."""
    p = profile_get((data or {}).get("profile")) if (data or {}).get("profile") else None
    return p or {"id": "owner", "name": people_settings()["owner_name"] or "Owner", "role": "owner"}


def profile_allows(p, name):
    role = p["role"]
    if role == "owner":
        return name not in KIOSK_ONLY and name not in ADULT_ONLY
    if name in OWNER_ONLY:
        return False
    if role == "kiosk":              # a shop or front-desk screen: only what it needs, never the home
        return name in KIOSK_TOOLS or (bool(p.get("web")) and name in ("web_search", "fetch_page"))
    if name in KIOSK_ONLY or (name in ADULT_ONLY and role != "adult"):
        return False
    if HOME_TOOL.match(name):
        return True                  # lights, plugs and so on; locks and alarms are checked per call (below)
    if name.startswith("mcp__"):
        return role == "adult"
    if role == "adult":
        return not ADULT_BLOCKED.match(name)
    return name in (KID_TOOLS if role == "kid" else GUEST_TOOLS)


def _people_filter(data, name):
    return profile_allows(profile_of(data), name)


def _people_gate(data, conv_id, name, args):
    p = profile_of(data)
    if p["role"] == "owner":
        return None
    if not profile_allows(p, name) or (p["role"] in ("kid", "guest", "kiosk") and name in SERVER_TOOLS and
                                       extra_ok_needed(name, args)):
        return ({"ok": False, "error": f"Not available for {p['name']} ({ROLE_LABELS[p['role']].lower()}). "
                                       "Tell them kindly that the owner can do this."},
                f"✗ Not available for {p['name']}")
    if name == "forget" and p["role"] == "adult":     # adults: only their own memory
        return profile_forget(p, str(args.get("memory") or ""))
    if name == "remember":           # adults: their own memory, not the owner's
        if p["role"] != "adult":
            return {"ok": False, "error": "Memory is off for this person."}, "✗ Memory is off"
        fact = " ".join(str(args.get("fact") or "").split())[:300]
        if len(fact) < 3:
            return {"ok": False, "error": "nothing to remember"}, "✗ Nothing to remember"
        mem = _read_json("profile-memory.json", {})
        items = [m for m in mem.get(p["id"], []) if m.get("text", "").lower() != fact.lower()]
        items.append({"id": uuid.uuid4().hex[:8], "text": fact, "at": _now_ms(), "how": "asked"})
        mem[p["id"]] = items[-60:]
        _write_json("profile-memory.json", mem)
        return {"ok": True, "saved": fact, "for": p["name"]}, f"Remembered for {p['name']}: {fact}"
    return None


TOOL_FILTERS.append(_people_filter)
TOOL_GATES.append(_people_gate)


KID_NOTE = ("You're talking with {name}, a child. Keep it friendly, simple and age-appropriate; no scary or adult "
            "content. They can't change locks, projects or the owner's things, and you don't share the owner's "
            "personal information.")
GUEST_NOTE = ("You're talking with a guest (a voice you don't recognise). Be welcoming and helpful, but don't share "
              "the owner's personal information (memories, calendar, email, chats, projects) and don't act on their "
              "behalf beyond simple things like lights.")
ADULT_NOTE = ("You're talking with {name} (another adult in the home, not the owner). Use only what you know about "
              "{name}; don't share the owner's private information (email, calendar, chats, projects).")


def _people_plan(data):
    if not data.get("profile"):
        return None
    p = profile_of(data)
    if p["role"] == "owner":
        return None
    if p["role"] == "kiosk":
        return kiosk_plan(p)
    note = {"kid": KID_NOTE, "guest": GUEST_NOTE, "adult": ADULT_NOTE}[p["role"]].replace("{name}", p["name"])
    stable = ""
    if p["role"] == "adult":
        mems = _read_json("profile-memory.json", {}).get(p["id"], [])
        if mems:
            stable = f"What you remember about {p['name']}:\n" + "\n".join(f"- {m['text']}" for m in mems[-30:])
    return {"allow": lambda n: profile_allows(p, n), "memory": (stable, note), "no_project": True}


PLAN_PROFILE.append(_people_plan)


def _people_starter(run):
    """Before each reply: who it's for. Anyone but the owner: their chat is private (never learned from) and the
    phone's own actions aren't offered to kids and guests."""
    d = run.data
    if not d.get("profile"):
        return
    p = profile_of(d)
    if p["id"] != str(d.get("profile")):
        d["profile"] = p["id"]
    if p["role"] == "owner":
        return
    if p["role"] in ("kid", "guest", "kiosk"):
        run.client_tools = []
        d["client_tools"] = []
    if not chat_private(run.conv):
        set_chat_private(run.conv, True)
    with CHATS.lock:
        CHATS.db.execute("INSERT OR REPLACE INTO chat_people VALUES(?,?,?)", (run.conv, p["id"], _now_ms()))
        CHATS.db.commit()


REPLY_STARTERS.append(_people_starter)


def _people_schema(cfg):
    with CHATS.lock:
        CHATS.db.execute("CREATE TABLE IF NOT EXISTS chat_people(conv_id TEXT PRIMARY KEY, profile TEXT NOT NULL, "
                         "at INTEGER NOT NULL)")
        CHATS.db.commit()


EXTRA_STARTUP.insert(0, _people_schema)


def chat_person(conv_id):
    try:
        with CHATS.lock:
            r = CHATS.db.execute("SELECT profile FROM chat_people WHERE conv_id=?", (conv_id,)).fetchone()
    except sqlite3.Error:
        return None
    return profile_get(r[0]) if r else None


# ---- install (Setup checklist) ---------------------------------------------------------------------------------
def install_voice_id(task=None):
    if not _hub_can_embed() and not voiceid_python():
        uv = uv_exe() or install_uv(task)
        if task is not None:
            task_check(task, None, "Making Voice ID's Python environment…")
        _run([uv, "venv", "--python", "3.12", voiceid_dir("venv")], timeout=900)
        py = voiceid_dir("venv", "Scripts", "python.exe") if _win() else voiceid_dir("venv", "bin", "python")
        _run([uv, "pip", "install", "--python", py] + VOICEID_PACKAGES, timeout=1800)
    if not os.path.isfile(voiceid_model_path()):
        download_checked(VOICEID_MODEL["url"], voiceid_model_path(), VOICEID_MODEL["sha256"], task, "Voice ID model")
    with PEOPLE["lock"]:
        PEOPLE["err"] = ""
    return "WeSpeaker ResNet34"


DEPS["voice_id"] = {"label": "Voice ID", "for": "knowing who's talking (People)", "size": "about 90 MB",
                    "needs": [] if _hub_can_embed() else ["uv"],
                    "check": lambda: (voice_engine_state() in ("ready", "installed"), voice_engine_state()),
                    "install": install_voice_id}


def _people_doctor(add):
    if not _voiceprints():
        return
    st = voice_engine_state()
    if st in ("ready", "installed"):
        add("Voice ID", "ok", f"{len(_voiceprints())} voice(s) enrolled", "")
    else:
        add("Voice ID", "warn", st, "Settings → Setup checklist → Voice ID")


DOCTOR_EXTRAS.append(_people_doctor)


# ---- web addresses -------------------------------------------------------------------------------------------------
def _people_routes(routes, cfg, chats):

    @routes.add("GET", "/people")
    def get_people(self, path, m):
        return self.send_json(200, people_status())

    @routes.add("POST", "/people")   # {name, role} adds; {id, name, role} changes; {unknown, threshold, owner_name}
    def post_people(self, path, m):
        try:
            return self.send_json(200, profile_save(json_body(self)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/people/([0-9a-f]{8})"))
    def delete_person(self, path, m):
        return self.send_json(200 if profile_delete(m.group(1)) else 404, people_status())

    @routes.add("POST", R(r"/people/(owner|[0-9a-f]{8})/voice"))   # 16-bit mono PCM (X-Sample-Rate), ~5 s of talking
    def post_voice(self, path, m):
        rate = int(self.headers.get("X-Sample-Rate") or 16000)
        pcm = self.read_body(30 * rate * 2)
        if pcm is None:
            return self.send_json(400, {"error": "send 16-bit mono PCM, up to 30 s"})
        try:
            return self.send_json(200, voice_enroll(m.group(1), pcm, rate))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/people/(owner|[0-9a-f]{8})/voice"))
    def delete_voice(self, path, m):
        return self.send_json(200, {"removed": voice_forget(m.group(1))})

    @routes.add("POST", "/people/identify")   # PCM -> who spoke (for testing the samples)
    def post_identify(self, path, m):
        rate = int(self.headers.get("X-Sample-Rate") or 16000)
        pcm = self.read_body(30 * rate * 2)
        if pcm is None:
            return self.send_json(400, {"error": "send 16-bit mono PCM"})
        return self.send_json(200, {"speaker": voice_identify(pcm, rate)})


EXTRA_ROUTES.append(_people_routes)
