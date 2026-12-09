# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- ntfy: phone notifications without Google's push service (0.46) ---------------------------------------------------
# Alerts, requests that need your OK and reminders that come due are also sent to an ntfy topic
# (https://ntfy.sh, or your own ntfy server). The ntfy app (F-Droid or the app stores; it can run without Google
# services) subscribed to that topic rings even when StellAI's own app is closed or the phone is asleep.
#
# A topic name works like a password on a public ntfy server: StellAI makes a long random one, and "short" detail
# sends only a title like "Stella needs your OK" instead of the text. Your own ntfy server, or an access token, keeps
# it private altogether.

NTFY_SENT = {"reminders": set(), "lock": threading.Lock()}


def ntfy_settings():
    s = _read_json("ntfy.json", {})
    if not s.get("topic"):
        s.update(server=s.get("server") or "https://ntfy.sh", topic="stellai-" + uuid.uuid4().hex[:20], on=False)
        _write_json("ntfy.json", s)
    s.setdefault("server", "https://ntfy.sh")
    s.setdefault("on", False)
    s.setdefault("detail", "full")           # full | short
    s.setdefault("send", {"alerts": True, "approvals": True, "reminders": True})
    return s


def ntfy_token():
    return _read_json("ntfy-secrets.json", {}).get("token", "")


SECRET_FILES.add("ntfy-secrets.json")


def ntfy_send(title, message="", priority=3, tags=(), settings=None):
    s = settings or ntfy_settings()
    body = {"topic": s["topic"], "title": str(title)[:200], "message": str(message or title)[:3500],
            "priority": max(1, min(5, int(priority))), "tags": list(tags)[:5]}
    if s.get("detail") == "short":
        body["message"] = "Open StellAI to see it."
    headers = {"Content-Type": "application/json", "User-Agent": "StellAI"}
    if ntfy_token():
        headers["Authorization"] = "Bearer " + ntfy_token()
    req = urllib.request.Request(s["server"].rstrip("/") + "/", data=json.dumps(body).encode(), headers=headers,
                                 method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status == 200


def _ntfy_async(*a, **kw):
    threading.Thread(target=lambda: _ntfy_try(*a, **kw), daemon=True).start()


def _ntfy_try(*a, **kw):
    try:
        ntfy_send(*a, **kw)
    except Exception as e:   # noqa: BLE001
        log(f"ntfy: {e}")


def _ntfy_notify(title, text, kind, urgent):
    if not feature_on("ntfy"):
        return
    s = ntfy_settings()
    if not s["on"]:
        return
    if kind == "approval":
        if s["send"].get("approvals", True):
            short = "Stella needs your OK" if s.get("detail") == "short" else title
            _ntfy_async(short, text, 4, ("raised_hand",), settings=s)
        return
    if not s["send"].get("alerts", True):
        return
    if kind in ("task",) and not urgent:
        return                           # finished background jobs are in the app's inbox; no need to ring
    short = "Stella: something needs you" if s.get("detail") == "short" else title
    _ntfy_async(short, text, 5 if urgent else 3, ("rotating_light",) if urgent else ("bell",), settings=s)


NOTIFY_SENDERS.append(_ntfy_notify)


@upkeep_every(30, "ntfy reminders")
def _ntfy_reminders(now):
    if not feature_on("ntfy"):
        return
    s = ntfy_settings()
    if not s["on"] or not s["send"].get("reminders", True):
        return
    ms = _now_ms()
    for r in CHATS.reminders(0):
        if r["done"] or not ms - 120_000 <= r["due_at"] <= ms:
            continue
        key = f"{r['id']}:{r['due_at']}"
        with NTFY_SENT["lock"]:
            if key in NTFY_SENT["reminders"]:
                continue
            NTFY_SENT["reminders"].add(key)
            if len(NTFY_SENT["reminders"]) > 500:
                NTFY_SENT["reminders"] = set(list(NTFY_SENT["reminders"])[-200:])
        _ntfy_try("Reminder" if s.get("detail") == "short" else "Reminder: " + r["text"][:120], r["text"], 4,
                  ("alarm_clock",), settings=s)


def tool_notify_phone(args):
    s = ntfy_settings()
    if not s["on"]:
        raise RuntimeError("phone notifications by ntfy aren't set up (Settings → Integrations → ntfy)")
    ntfy_send(args.get("title") or "Stella", args.get("text") or "", 5 if args.get("urgent") else 3, ("speech_balloon",))
    return {"sent": True}, "Sent to your phone"


TOOL_FILTERS.append(lambda data, name: (feature_on("ntfy") and ntfy_settings()["on"]) if name == "notify_phone" else True)
SERVER_TOOLS["notify_phone"] = (tool_notify_phone, _fn(
    "notify_phone", "Send a notification to the user's phones right now (through ntfy; it rings even when the app is "
                    "closed). For things they should see soon; reminders for later use set_reminder.",
    {"title": _p("A short title"), "text": _p("The message"), "urgent": _p("Rings loudly, even in Do Not Disturb", "boolean")},
    ["text"]))
TOOL_GROUPS["notify"] = ["notify_phone"]
TOOL_TRIGGERS["notify"] = re.compile(r"\b(notify|notification|ping me|alert me|send (it )?to my phone|push)\b", re.I)


def ntfy_subscribe_link(s=None):
    s = s or ntfy_settings()
    u = urlparse(s["server"])
    return {"web": f"{s['server'].rstrip('/')}/{s['topic']}",
            "app": f"ntfy://{u.netloc}/{s['topic']}" + ("?secure=false" if u.scheme == "http" else "")}


def _ntfy_routes(routes, cfg, chats):
    @routes.add("GET", "/integrations/ntfy")
    def get_ntfy(self, path, m):
        s = ntfy_settings()
        return self.send_json(200, {**s, "has_token": bool(ntfy_token()), "subscribe": ntfy_subscribe_link(s)})

    @routes.add("POST", "/integrations/ntfy")   # {on, server, topic, detail, send: {...}, token, test}
    def post_ntfy(self, path, m):
        d = json_body(self)
        s = ntfy_settings()
        if "server" in d:
            srv = str(d["server"]).strip().rstrip("/")
            if not re.match(r"https?://", srv):
                return self.send_json(400, {"error": "the ntfy server's address starts with https://"})
            s["server"] = srv
        if d.get("new_topic"):
            s["topic"] = "stellai-" + uuid.uuid4().hex[:20]
        elif d.get("topic"):
            t = str(d["topic"]).strip()
            if not re.fullmatch(r"[\w-]{8,64}", t):
                return self.send_json(400, {"error": "a topic is 8-64 letters, digits, - or _"})
            s["topic"] = t
        for k in ("on",):
            if k in d:
                s[k] = bool(d[k])
        if d.get("detail") in ("full", "short"):
            s["detail"] = d["detail"]
        if isinstance(d.get("send"), dict):
            s["send"] = {k: bool(d["send"].get(k, s["send"].get(k, True))) for k in ("alerts", "approvals", "reminders")}
        _write_json("ntfy.json", s)
        if "token" in d:
            _write_json("ntfy-secrets.json", {"token": str(d["token"]).strip()}, private=True)
        if d.get("test"):
            try:
                ntfy_send("StellAI test", "If you can read this on your phone, notifications work.", 3, ("tada",), settings=s)
            except Exception as e:   # noqa: BLE001
                return self.send_json(400, {"error": f"couldn't send to {s['server']}: {e}"})
        return self.send_json(200, {**s, "subscribe": ntfy_subscribe_link(s)})


EXTRA_ROUTES.append(_ntfy_routes)


def _ntfy_store_write(conf, answer):
    s = ntfy_settings()
    s.update(server=conf["server"].rstrip("/"), on=True)
    if conf.get("topic"):
        s["topic"] = conf["topic"]
    _write_json("ntfy.json", s)
    if conf.get("token"):
        _write_json("ntfy-secrets.json", {"token": conf["token"]}, private=True)


def _ntfy_store_forget():
    s = ntfy_settings()
    s["on"] = False
    _write_json("ntfy.json", s)


def _ntfy_test(c):
    if not re.match(r"https?://", c.get("server") or ""):
        raise ValueError("the ntfy server's address starts with https://")
    s = {**ntfy_settings(), "server": c["server"].rstrip("/"), "topic": c.get("topic") or ntfy_settings()["topic"]}
    ntfy_send("StellAI test", "If you can read this on your phone, notifications work.", 3, ("tada",), settings=s)
    return {"subscribe": ntfy_subscribe_link(s)}


service("ntfy", "Phone notifications (ntfy)", "Alerts, requests for your OK and due reminders ring on your phone "
        "through the ntfy app, even when StellAI is closed, without Google's push service.",
        [{"name": "server", "label": "ntfy server", "placeholder": "https://ntfy.sh"},
         {"name": "topic", "label": "Topic (long and random)", "optional": True},
         {"name": "token", "label": "Access token (optional)", "secret": True, "optional": True}],
        _ntfy_test, "docs/integrations.md#phone-notifications-ntfy",
        store=(lambda: {**ntfy_settings(), "token": ntfy_token()}, _ntfy_store_write, _ntfy_store_forget), card="ntfy")
