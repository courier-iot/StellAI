# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Handoff with Stellar Membrane (the home security monitor), like StellAI <-> Starseed -----------------------
# If Membrane is running on this machine (or you point StellAI at it), Stella can ask it about the network's
# security and request scans, and Membrane sends its serious alerts here so you hear them through StellAI.
# Membrane enforces its own rules (it only tests devices you marked as yours); StellAI just talks to it.
import ipaddress

MEMBRANE = {"last": {}, "seen_findings": set(), "last_health": None}

# Membrane's hub always listens on 8787. When it's installed on this same machine its pairing token sits in its
# config file, so co-located setups pair themselves with nothing to type.
MEMBRANE_PORT = 8787
MEMBRANE_CONFIG_PATHS = [
    os.path.join(os.environ.get("MEMBRANE_DATA", ""), "config.json") if os.environ.get("MEMBRANE_DATA") else "",
    os.path.join(os.path.expanduser("~"), ".stellar-membrane", "config.json"),
]


def membrane_settings():
    s = _read_json("membrane.json", {})
    return {"url": s.get("url", ""), "autodetect": s.get("autodetect", True)}


def membrane_token():
    tok = _read_json("membrane-secrets.json", {}).get("token", "")
    if tok:
        return tok
    for p in MEMBRANE_CONFIG_PATHS:          # co-located: read Membrane's own token
        if not p:
            continue
        try:
            with open(p, encoding="utf-8") as f:
                t = json.load(f).get("token", "")
            if t:
                return t
        except (OSError, ValueError):
            continue
    return ""


def _membrane_ping(base):
    try:
        req = urllib.request.Request(base.rstrip("/") + "/api/ping", headers={"User-Agent": "StellAI"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read()).get("app") == "stellar-membrane"
    except Exception:
        return False


def membrane_find():
    """The Membrane hub's base URL, or '' if none answers."""
    s = membrane_settings()
    cands = [s["url"]] if s["url"] else []
    if s["autodetect"]:
        cands.append(f"http://127.0.0.1:{MEMBRANE_PORT}")
    for base in cands:
        if base and _membrane_ping(base):
            return base.rstrip("/")
    return ""


def _membrane_call(method, path, body=None, timeout=20):
    base = membrane_find()
    if not base:
        raise RuntimeError("Stellar Membrane isn't reachable (is it running? set its address in Settings → Integrations).")
    tok = membrane_token()
    if not tok:
        raise RuntimeError("No Membrane pairing token yet. Paste it in Settings → Integrations, or install Membrane on this machine.")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"X-Membrane-Token": tok, "Content-Type": "application/json", "User-Agent": "StellAI"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def membrane_feed():
    return _membrane_call("GET", "/api/integration/feed")


def membrane_scan(goal):
    return _membrane_call("POST", "/api/automation/run", {"goal": goal, "by": "stellai"})


# ---- what Stella can do with it (tools) ------------------------------------------------------------------------

def tool_security_status(args):
    f = membrane_feed()
    counts = f.get("open_findings", {})
    top = "; ".join(f"{x['severity']}: {x['title']}" for x in f.get("top_findings", [])[:6]) or "no open weaknesses"
    summary = f"Network health {f.get('health', '?')}/100. {top}."
    return {"health": f.get("health"), "open_findings": counts, "top_findings": f.get("top_findings", []),
            "recent_alerts": f.get("recent_alerts", [])}, summary


def tool_security_scan(args):
    goal = (args.get("goal") or "").strip()
    if not goal:
        raise RuntimeError("Say what to check, e.g. 'test the ESP bulb for a default login'.")
    r = membrane_scan(goal)
    return {"started": True, "run": r.get("run", r)}, "Asked Stellar Membrane to run that security test; it reports back when done."


SERVER_TOOLS["security_status"] = (tool_security_status, _fn(
    "security_status", "Check the home network's security through Stellar Membrane: health score, open weaknesses "
                       "(risky services, default logins, exposed ports) and recent security alerts.",
    {}, []))
SERVER_TOOLS["security_scan"] = (tool_security_scan, _fn(
    "security_scan", "Ask Stellar Membrane to run an AI security test against the owner's own devices. Describe what "
                     "to check in plain words; Membrane only tests devices the owner marked as theirs.",
    {"goal": _p("What to test, e.g. 'check my router for an open admin page' or 'see if the ESP bulb uses a default login'")},
    ["goal"]))
APPROVAL_TOOLS.add("security_scan")          # running a scan is an action — ask the user first
TOOL_GROUPS["security"] = ["security_status", "security_scan"]
TOOL_TRIGGERS["security"] = re.compile(
    r"\b(security|secure|vulnerab\w*|pen.?test|open ports?|is my network safe|network scan|membrane|intrus\w*|"
    r"default (login|password)|who'?s on my (wi-?fi|network))\b", re.I)
TOOL_FILTERS.append(lambda data, name: feature_on("membrane") if name in ("security_status", "security_scan") else True)


# ---- Membrane -> StellAI: receive its serious alerts, and let it see us ----------------------------------------

def _is_local(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_loopback or a.is_private or a in ipaddress.ip_network("100.64.0.0/10")


def _membrane_routes(routes, cfg, chats):
    @routes.add("GET", "/api/identity", access="open")
    def get_identity(self, path, m):     # lets Stellar Membrane recognise StellAI on the network
        return self.send_json(200, {"app": "stellai", "name": "Stella", "role": "home AI assistant"})

    @routes.add("POST", "/api/integration/inbox", access="open")
    def post_integration_inbox(self, path, m):
        # Membrane posts its high/critical alerts here. Accept only from the local network; surface, don't act.
        if not _is_local(self.client_address[0]):
            return self.send_json(403, {"error": "integration inbox is local-network only"})
        try:
            d = json_body(self, 20_000)
        except ValueError:
            return self.send_json(400, {"error": "bad json"})
        if d.get("from") != "stellar-membrane":
            return self.send_json(400, {"error": "unknown sender"})
        level = d.get("level", "info")
        title = str(d.get("title", "Security alert"))[:200]
        detail = str(d.get("detail", ""))[:2000]
        MEMBRANE["last"] = {"level": level, "title": title, "detail": detail, "at": _now_ms()}
        alert_add(f"Security: {title}", detail, kind="problem" if level in ("high", "critical") else "info",
                  urgent=(level == "critical"))
        return self.send_json(200, {"ok": True})

    @routes.add("GET", "/integrations/membrane")
    def get_membrane(self, path, m):
        return self.send_json(200, {**membrane_settings(), "has_token": bool(membrane_token()),
                                    "found": bool(membrane_find()), "feature_on": feature_on("membrane")})

    @routes.add("POST", "/integrations/membrane")   # {url, autodetect, token}
    def post_membrane(self, path, m):
        d = json_body(self)
        s = membrane_settings()
        if "url" in d:
            u = str(d["url"]).strip().rstrip("/")
            if u and not re.match(r"https?://", u):
                return self.send_json(400, {"error": "the address starts with http:// or https://"})
            s["url"] = u
        if "autodetect" in d:
            s["autodetect"] = bool(d["autodetect"])
        _write_json("membrane.json", s)
        if "token" in d:
            _write_json("membrane-secrets.json", {"token": str(d["token"]).strip()}, private=True)
        return self.send_json(200, {**membrane_settings(), "has_token": bool(membrane_token()), "found": bool(membrane_find())})


EXTRA_ROUTES.append(_membrane_routes)


# ---- keep an eye on it: a quiet check that raises an alert when the picture gets worse --------------------------

@upkeep_every(300, "membrane watch")
def _membrane_watch(now):
    if not feature_on("membrane"):
        return
    base = membrane_find()
    if not base:
        return
    try:
        f = membrane_feed()
    except Exception as e:                       # noqa: BLE001 - a failed poll must never crash upkeep
        log(f"membrane: {e}")
        return
    health = f.get("health")
    MEMBRANE["last_health"] = health
    for finding in f.get("top_findings", []):
        if finding.get("severity") not in ("high", "critical"):
            continue
        key = f"{finding.get('severity')}:{finding.get('title')}:{finding.get('device_ip')}"
        if key in MEMBRANE["seen_findings"]:
            continue
        MEMBRANE["seen_findings"].add(key)
        alert_add(f"Security: {finding.get('title')}", f"On {finding.get('device_ip') or 'the network'} — found by Stellar Membrane.",
                  kind="problem", urgent=(finding.get("severity") == "critical"))
    if len(MEMBRANE["seen_findings"]) > 500:
        MEMBRANE["seen_findings"] = set(list(MEMBRANE["seen_findings"])[-200:])


FEATURES_DEFAULT["membrane"] = True
FEATURE_LABELS["membrane"] = "Home security (Stellar Membrane handoff)"
