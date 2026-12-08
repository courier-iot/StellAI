# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Home: Home Assistant, presence and routines, rooms, announcements, find my phone, cameras ------------------
# Home Assistant: Settings → Home → address + a long-lived access token. Stella talks to Home Assistant's built-in MCP
# server through the MCP client (lights, plugs, climate, scenes, states) — added like any MCP server, so it waits for
# your OK once. Locks, garage doors, gates, alarms and sirens always ask first (approval inbox), whatever else is set.
# The same token reads sensors directly (the PC's smart plug for energy, monitors, presence, cameras).
#
# Presence: phones say whether they're home (they can reach this server on the home network) and/or Home Assistant's
# people. Routines: plain-language rules ("when I get home after dark, turn on the hall light and tell me what's
# new") run as a normal reply in the Routines chat; anything that needs an OK still asks.
#
# Rooms: each avatar screen can be given a room; requests from it mean that room ("turn off the lights"), and when
# several screens hear the wake word only the one that heard it best answers. Announcements go to every screen or
# one room. Find my phone rings the phone at full volume, even on silent.
#
# Cameras: Home Assistant camera entities, Frigate cameras or any snapshot address. Stella can look and describe;
# with a doorbell or Frigate's person detection she says who's at the door on the screens and tells the phones.
SECURITY_WORDS = re.compile(r"\b(lock|locks|unlock|garage|alarm|disarm|arm|gate|siren|security|safe|door lock|"
                            r"front door|back door|door)\b", re.I)
HA_PRESET_NAME = "home-assistant"
HOME = {"presence": {}, "anyone_home": None, "claims": {}, "lock": threading.Lock(), "doorbells": {}, "frigate_after": {}}


# ---- Home Assistant ---------------------------------------------------------------------------------------------
def ha_settings():
    d = _read_json("home-assistant.json", {})
    return {"url": str(d.get("url") or "").rstrip("/"), "presence_entities": [str(x) for x in d.get("presence_entities") or []],
            "tailscale_devices": [str(x)[:60] for x in d.get("tailscale_devices") or []][:10]}


def ha_token():
    return _mcp_secrets().get(HA_PRESET_NAME, "")


def ha_configured():
    return bool(ha_settings()["url"] and ha_token())


def ha_get(path, raw=False, timeout=20):
    s = ha_settings()
    if not (s["url"] and ha_token()):
        raise RuntimeError("Home Assistant isn't set up (Settings → Home)")
    req = urllib.request.Request(s["url"] + path, headers={"Authorization": f"Bearer {ha_token()}",
                                                           "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Home Assistant answered {e.code}" + (" (check the token)" if e.code == 401 else ""))
    return data if raw else json.loads(data or b"{}")


def ha_connect(url, token, by="settings"):
    """Saves the address and token and adds Home Assistant's MCP server (waits for your OK in the inbox)."""
    url = str(url or "").strip().rstrip("/")
    if not re.match(r"https?://[^\s/]+", url):
        raise ValueError("give Home Assistant's address, e.g. http://homeassistant.local:8123")
    cur = _read_json("home-assistant.json", {})
    cur["url"] = url
    _write_json("home-assistant.json", cur)
    s = mcp_add({"name": HA_PRESET_NAME, "url": url + "/api/mcp", "token": token, "label": "Home Assistant",
                 "ask_first": "security", "triggers": HA_TRIGGERS, "modes": []}, by=by)
    servers = mcp_config()
    for x in servers:      # its results are the house's own state, not outside text
        if x["name"] == HA_PRESET_NAME:
            x["trusted"] = True
    _mcp_save(servers)
    return s


HA_TRIGGERS = (r"\b(lights?|lamp|switch|plugs?|fan|thermostat|heat(ing)?|temperature|blinds?|curtains?|scene|tv|"
               r"music|speaker|lock|unlock|garage|door|alarm|vacuum|humidity|sensor|turn (on|off)|dim|brighten|"
               r"home assistant|kitchen|bedroom|living room|hallway|office)\b")


def _security_check(name, args):
    """Home Assistant actions on locks, garage doors, gates, alarms and sirens always ask first."""
    if not name.startswith(f"mcp__{HA_PRESET_NAME.replace('-', '_')}__"):
        s = next((x for x in mcp_config() if name.startswith(f"mcp__{x['name'].replace('-', '_')}__")
                  and x.get("ask_first") == "security"), None)
        if not s:
            return False
    if mcp_tool_read_only(name) or re.search(r"(Get|List|State|Context)", name.split("__")[-1]):
        return False
    return bool(SECURITY_WORDS.search(json.dumps(args or {}).replace("_", " ")))


APPROVAL_CHECKS.append(_security_check)


# ---- presence ---------------------------------------------------------------------------------------------------
def lan_addresses():
    """This server's addresses on the home network (not Tailscale), for phones to test 'am I home?'."""
    import ipaddress
    import socket
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))      # no packet is sent; it only picks the home-network interface
        found.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    out = []
    for a in found:
        ip = ipaddress.ip_address(a)
        if ip.is_private and not ip.is_loopback and ip not in ipaddress.ip_network("100.64.0.0/10"):
            out.append(a)
    return sorted(out)


def presence_update(device, home, by="phone"):
    device = " ".join(str(device or "phone").split())[:40]
    with HOME["lock"]:
        old = HOME["presence"].get(device, {}).get("home")
        HOME["presence"][device] = {"home": bool(home), "at": _now_ms(), "by": by}
        before = HOME["anyone_home"]
        HOME["anyone_home"] = any(v["home"] for v in HOME["presence"].values())
        now_any = HOME["anyone_home"]
    _write_json("presence.json", HOME["presence"])
    events = []
    if old is not None and old != bool(home):
        events.append(("arrive" if home else "leave", device))
        timeline_add("presence", f"{device} {'arrived home' if home else 'left home'}", "", why=by)
    if before is not None and before and not now_any:
        events.append(("everyone_left", device))
    for ev, dev in events:
        fire_routines(ev, dev)
    return presence_status()


def presence_status():
    return {"devices": HOME["presence"], "anyone_home": HOME["anyone_home"], "lan": lan_addresses(),
            "port": WEB.server_address[1] if WEB else None}


@upkeep_every(60, "ha-presence")
def _ha_presence(now):
    ents = ha_settings()["presence_entities"]
    if not ents or not ha_configured() or not feature_on("home"):
        return
    for e in ents:
        try:
            st = ha_get(f"/api/states/{e}")
            name = (st.get("attributes") or {}).get("friendly_name") or e
            home = st.get("state") == "home"
            if HOME["presence"].get(name, {}).get("home") != home:
                presence_update(name, home, by="Home Assistant")
        except (RuntimeError, urllib.error.URLError, OSError, ValueError):
            pass


# Tailscale: a phone on the tailnet is home when Tailscale reaches it directly at an address on this server's home
# network (it's on the home Wi-Fi), and away when it's reached through a relay or another network, or is offline.
def tailscale_exe():
    import shutil
    return shutil.which("tailscale") or ("C:\\Program Files\\Tailscale\\tailscale.exe" if _win() and os.path.isfile(
        "C:\\Program Files\\Tailscale\\tailscale.exe") else "")


def tailscale_peers():
    exe = tailscale_exe()
    if not exe:
        return None
    r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=20,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        return None
    return list((json.loads(r.stdout or "{}").get("Peer") or {}).values())


def _same_lan(ip, lans):
    parts = ip.split(".")
    return len(parts) == 4 and any(l.split(".")[:3] == parts[:3] for l in lans)


def tailscale_home(peer, lans):
    if not peer.get("Online"):
        return False
    addr = str(peer.get("CurAddr") or "")
    ip = addr.rsplit(":", 1)[0].strip("[]") if addr else ""
    return bool(ip) and _same_lan(ip, lans)


@upkeep_every(60, "tailscale-presence")
def _tailscale_presence(now):
    want = [d.lower() for d in ha_settings()["tailscale_devices"]]
    if not want or not feature_on("home"):
        return
    try:
        peers = tailscale_peers()
    except (OSError, ValueError, subprocess.SubprocessError):
        return
    if peers is None:
        return
    lans = lan_addresses()
    for p in peers:
        name = str(p.get("HostName") or p.get("DNSName") or "").split(".")[0]
        if name.lower() not in want:
            continue
        home = tailscale_home(p, lans)
        if HOME["presence"].get(name, {}).get("home") != home:
            presence_update(name, home, by="Tailscale")


# ---- sun (for "after dark" and sunrise/sunset routines) --------------------------------------------------------
def sun_times(day=None):
    """(sunrise, sunset) as unix seconds for home on that day (NOAA's formula), or (None, None)."""
    p = home_place()
    if p["lat"] is None:
        return None, None
    t = time.localtime(day or time.time())
    n = t.tm_yday
    lng_h = p["lon"] / 15
    out = []
    for rising in (True, False):
        tt = n + ((6 if rising else 18) - lng_h) / 24
        m = 0.9856 * tt - 3.289
        lon = (m + 1.916 * math.sin(math.radians(m)) + 0.020 * math.sin(math.radians(2 * m)) + 282.634) % 360
        ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(lon)))) % 360
        ra = (ra + (math.floor(lon / 90) * 90 - math.floor(ra / 90) * 90)) / 15
        sin_dec = 0.39782 * math.sin(math.radians(lon))
        cos_dec = math.cos(math.asin(sin_dec))
        cos_h = (math.cos(math.radians(90.833)) - sin_dec * math.sin(math.radians(p["lat"]))) / \
            (cos_dec * math.cos(math.radians(p["lat"])))
        if not -1 <= cos_h <= 1:
            return None, None          # midnight sun or polar night
        h = (360 - math.degrees(math.acos(cos_h)) if rising else math.degrees(math.acos(cos_h))) / 15
        ut = (h + ra - 0.06571 * tt - 6.622 - lng_h) % 24
        midnight_utc = calendar_timegm(t.tm_year, t.tm_mon, t.tm_mday)
        when = midnight_utc + ut * 3600
        noon = midnight_utc + (12 - lng_h) * 3600      # solar noon at home on that date
        while when < noon - 12 * 3600:
            when += 86400
        while when > noon + 12 * 3600:
            when -= 86400
        out.append(when)
    return out[0], out[1]


def calendar_timegm(y, mo, d):
    import calendar
    return calendar.timegm((y, mo, d, 0, 0, 0, 0, 0, 0))


def is_dark(t=None):
    t = t or time.time()
    rise, sset = sun_times(t)
    if rise is None:
        return time.localtime(t).tm_hour >= 18 or time.localtime(t).tm_hour < 7
    return not (rise <= t < sset)


# ---- routines --------------------------------------------------------------------------------------------------
ROUTINE_TRIGGERS = ("arrive", "leave", "everyone_left", "time", "sunset", "sunrise")
ROUTINES_MAX = 30


def routines():
    return [r for r in _read_json("routines.json", []) if isinstance(r, dict)]


def routine_save(data):
    items = routines()
    rid = str(data.get("id") or "")
    r = next((x for x in items if x["id"] == rid), None) if rid else None
    if not r:
        if len(items) >= ROUTINES_MAX:
            raise ValueError(f"there are already {ROUTINES_MAX} routines")
        r = {"id": uuid.uuid4().hex[:10], "created_at": _now_ms(), "enabled": True, "last_run": 0}
        items.append(r)
    trig = str(data.get("trigger") or r.get("trigger") or "")
    if trig not in ROUTINE_TRIGGERS:
        raise ValueError("trigger is arrive, leave, everyone_left, time, sunset or sunrise")
    do = str(data.get("do") or r.get("do") or "").strip()[:1000]
    if not do:
        raise ValueError("what should happen?")
    tm = str(data.get("time") or r.get("time") or "")
    if trig == "time" and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", tm):
        raise ValueError("a time routine needs a time like 22:30")
    days = data.get("days") if data.get("days") in ("daily", "weekdays", "weekends") else r.get("days", "daily")
    r.update(trigger=trig, do=do, time=tm.zfill(5) if tm else "", days=days,
             name=" ".join(str(data.get("name") or r.get("name") or do[:40]).split())[:60],
             only_after_dark=bool(data.get("only_after_dark", r.get("only_after_dark", False))),
             only_when_home=bool(data.get("only_when_home", r.get("only_when_home", False))),
             only_when_away=bool(data.get("only_when_away", r.get("only_when_away", False))),
             between=_window(data["between"]) if "between" in data else r.get("between", ""),
             device=str(data.get("device") if "device" in data else r.get("device") or "")[:40],
             offset_min=int(data.get("offset_min", r.get("offset_min", 0)) or 0),
             enabled=bool(data.get("enabled", r.get("enabled", True))))
    _write_json("routines.json", items)
    return r


def _window(text):
    """'22:00-06:30' (may cross midnight) or '' for any time."""
    t = re.sub(r"\s+", "", str(text or ""))
    if not t:
        return ""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)-([01]?\d|2[0-3]):([0-5]\d)", t)
    if not m:
        raise ValueError("between is like 18:00-23:30")
    return f"{int(m.group(1)):02d}:{m.group(2)}-{int(m.group(3)):02d}:{m.group(4)}"


def in_window(window, t=None):
    if not window:
        return True
    lt = time.localtime(t or time.time())
    now = lt.tm_hour * 60 + lt.tm_min
    a, b = [int(x[:2]) * 60 + int(x[3:]) for x in window.split("-")]
    return a <= now < b if a <= b else (now >= a or now < b)


def routine_delete(rid):
    items = routines()
    keep = [r for r in items if r["id"] != str(rid)]
    _write_json("routines.json", keep)
    return len(keep) != len(items)


def _day_ok(r, t):
    wd = time.localtime(t).tm_wday
    return r.get("days", "daily") == "daily" or (r["days"] == "weekdays") == (wd < 5)


def run_routine(r, why, name="Stella"):
    if not feature_on("home"):
        return False
    t = time.time()
    if r.get("only_after_dark") and not is_dark(t):
        return False
    if r.get("only_when_home") and not HOME["anyone_home"]:
        return False
    if r.get("only_when_away") and HOME["anyone_home"]:
        return False
    if not in_window(r.get("between", ""), t):
        return False
    if not _day_ok(r, t) or t - (r.get("last_run") or 0) / 1000 < 120:
        return False
    items = routines()
    for x in items:
        if x["id"] == r["id"]:
            x["last_run"] = _now_ms()
    _write_json("routines.json", items)
    cid = "routines"
    ts = _now_ms()
    CHATS.sync(0, [{"id": cid, "title": "Routines", "created_at": ts, "updated_at": ts, "mode": ""}],
               [{"id": str(uuid.uuid4()), "conv_id": cid, "role": "user", "created_at": ts, "updated_at": ts,
                 "deleted": False, "text": f"(Routine “{r['name']}”, because {why}.) Do this now: {r['do']}"}])
    now = time.strftime("%Y-%m-%dT%H:%M:%S") + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
    timeline_add("routine", f"Routine: {r['name']}", r["do"][:200], cid, why=why)
    threading.Thread(target=start_reply, args=(cid, {"client": "web", "name": name, "fresh": True, "now": now,
                                                     "unattended": True, "auto_level": "auto",
                                                     "now_line": "Current time: " + time.strftime("%A %Y-%m-%d %H:%M")},
                                               lambda ev: None), daemon=True, name="routine").start()
    return True


def fire_routines(event, device=""):
    ran = []
    for r in routines():
        if r.get("enabled") and r["trigger"] == event and (not r.get("device") or r["device"] == device):
            why = {"arrive": f"{device} arrived home", "leave": f"{device} left home",
                   "everyone_left": "everyone left home"}.get(event, event)
            if run_routine(r, why):
                ran.append(r["name"])
    return ran


@upkeep_every(30, "routines")
def _routines_tick(now):
    if not feature_on("home"):
        return
    rise, sset = sun_times(now)
    for r in routines():
        if not r.get("enabled") or r["trigger"] not in ("time", "sunset", "sunrise"):
            continue
        if r["trigger"] == "time":
            hh, mm = (int(x) for x in r["time"].split(":"))
            at = time.mktime(time.localtime(now)[:3] + (hh, mm, 0, 0, 0, -1))
        else:
            base = sset if r["trigger"] == "sunset" else rise
            if base is None:
                continue
            at = base + r.get("offset_min", 0) * 60
        if 0 <= now - at < 120 and (r.get("last_run") or 0) / 1000 < at - 60:
            run_routine(r, {"time": f"it's {r['time']}", "sunset": "the sun set", "sunrise": "the sun rose"}[r["trigger"]])


def tool_routine(args):
    action = str(args.get("action") or "add").lower()
    if action == "list":
        return {"routines": routines()}, f"{len(routines())} routines"
    if action == "delete":
        ok = routine_delete(args.get("id"))
        return {"deleted": ok}, "Deleted a routine" if ok else "No such routine"
    r = routine_save(args)
    return {"saved": r["name"], "id": r["id"]}, f"Routine saved: {r['name']}"


SERVER_TOOLS["routine"] = (tool_routine, _fn(
    "routine", "Make a home routine from plain words: what triggers it (arrive / leave / everyone_left home, a time, "
               "sunset or sunrise) and what to do (in plain words, done as a normal request then). action: add "
               "(default), list, delete (id).",
    {"action": _p("add, list or delete"), "trigger": _p("arrive, leave, everyone_left, time, sunset or sunrise"),
     "do": _p("What to do, e.g. 'turn on the hall light and tell me what's new'"), "name": _p("Short name"),
     "time": _p("For time: like 22:30"), "days": _p("daily, weekdays or weekends"),
     "only_after_dark": _p("Only when it's dark", "boolean"), "only_when_home": _p("Only when someone's home", "boolean"),
     "only_when_away": _p("Only when nobody's home", "boolean"),
     "between": _p("Only between these times, e.g. 18:00-23:30 (may cross midnight)"),
     "device": _p("Only for this person/phone (optional)"), "offset_min": _p("Minutes after (+) or before (-) sunset/sunrise",
                                                                             "integer"),
     "id": _p("For delete")}, []))
CHANGING_TOOLS.add("routine")


# ---- rooms and the wake word on several screens ------------------------------------------------------------------
def _context_room(data):
    room = " ".join(str(data.get("room") or "").split())[:40]
    if not room:
        return "", ""
    return "", (f"The user is talking to the avatar screen in the {room}. When they don't say which room (\"turn off "
                f"the lights\", \"here\"), they mean the {room}.")


CONTEXT_EXTRAS.append(_context_room)
WAKE_WINDOW_S = 0.7


def wake_claim(screen, level, room=""):
    """Several screens heard the wake word: the one that heard it best (highest score) answers. Each screen asks and
    waits about 0.7 s; True for the winner."""
    screen = str(screen)[:60]
    now = time.time()
    with HOME["lock"]:
        claims = HOME["claims"]
        for k in [k for k, v in claims.items() if now - v["t"] > 5]:
            claims.pop(k)
        claims[screen] = {"t": now, "level": float(level or 0), "room": room}
    time.sleep(WAKE_WINDOW_S)
    with HOME["lock"]:
        rivals = {k: v for k, v in HOME["claims"].items() if abs(v["t"] - now) < WAKE_WINDOW_S / 2}
    best = max(rivals.items(), key=lambda kv: (kv[1]["level"], kv[0]))[0] if rivals else screen
    return best == screen


# ---- announcements and find my phone -----------------------------------------------------------------------------
def announce(text, room="", phones=False):
    text = " ".join(str(text or "").split())[:500]
    if not text:
        raise ValueError("what should I announce?")
    AVATAR_BUS.post({"state": "announce", "text": text, "room": str(room or "")[:40], "source": "announce",
                     "device": "server"})
    if phones:
        alert_add("Announcement", text, kind="announce", urgent=True)
    timeline_add("announce", f"Announced{' in the ' + room if room else ''}: {text[:120]}")
    return True


def tool_announce(args):
    announce(args.get("text"), args.get("room") or "", bool(args.get("phones")))
    where = f"the {args.get('room')}" if args.get("room") else "every screen"
    return {"announced": True}, f"Announced on {where}"


def tool_find_phone(args):
    alert_add("Find my phone", "Stella is ringing this phone so you can find it.", kind="find_phone", urgent=True)
    timeline_add("phone", "Rang the phone (find my phone)")
    return {"ringing": True, "note": "Phones with the StellAI app ring at full volume for 30 seconds (or until "
                                     "someone taps Stop), even on silent."}, "Ringing your phone"


SERVER_TOOLS["announce"] = (tool_announce, _fn(
    "announce", "Say something out loud on the avatar screens: every screen, or one room (intercom). phones=true also "
                "notifies the phones.",
    {"text": _p("What to say"), "room": _p("Only this room (optional)"), "phones": _p("Also the phones", "boolean")},
    ["text"]))
SERVER_TOOLS["find_phone"] = (tool_find_phone, _fn(
    "find_phone", "Ring the user's phone at full volume (even on silent) so they can find it.", {}, []))
CHANGING_TOOLS.update({"announce", "find_phone"})


# ---- cameras -----------------------------------------------------------------------------------------------------
def cameras():
    return [c for c in _read_json("cameras.json", []) if isinstance(c, dict) and c.get("name")]


def save_cameras(items):
    out = []
    for c in items or []:
        name = " ".join(str(c.get("name") or "").split())[:40]
        src = c.get("source") if c.get("source") in ("ha", "frigate", "url") else "ha"
        if not name:
            continue
        cam = {"name": name, "source": src, "entity": str(c.get("entity") or "").strip()[:80],
               "url": str(c.get("url") or "").strip()[:300], "camera": str(c.get("camera") or "").strip()[:60],
               "doorbell": str(c.get("doorbell") or "").strip()[:80], "people": bool(c.get("people", src == "frigate")),
               "room": str(c.get("room") or "")[:40]}
        if src == "ha" and not re.fullmatch(r"camera\.[a-z0-9_]+", cam["entity"]):
            raise ValueError(f"{name}: a Home Assistant camera is like camera.front_door")
        if src in ("frigate", "url") and not re.match(r"https?://", cam["url"]):
            raise ValueError(f"{name}: give the address (Frigate: http://frigate:5000)")
        out.append(cam)
    _write_json("cameras.json", out[:12])
    return cameras()


def snapshot(cam):
    """JPEG bytes from a camera."""
    if cam["source"] == "ha":
        return ha_get(f"/api/camera_proxy/{cam['entity']}", raw=True, timeout=20)
    url = (cam["url"].rstrip("/") + f"/api/{urllib.parse.quote(cam['camera'])}/latest.jpg") if cam["source"] == "frigate" \
        else cam["url"]
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "StellAI"}), timeout=20) as r:
        return r.read(5_000_000)


def _keep_snapshot(jpeg):
    """Saves it with the chat photos (so it shows in the chat) and in camera-snapshots (cleared after a week)."""
    pid = uuid.uuid4().hex[:16]
    if IMAGE_DIR:
        with open(os.path.join(IMAGE_DIR, pid + ".jpg"), "wb") as f:
            f.write(jpeg)
    d = _ext_path("camera-snapshots")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, time.strftime("%Y%m%d-%H%M%S-") + pid + ".jpg"), "wb") as f:
        f.write(jpeg)
    return pid


def describe_image(jpeg, question="Describe what you see in one or two sentences."):
    url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    try:
        return _model_once(LLAMA_URL, [{"role": "user", "content": [{"type": "text", "text": question},
                                                                    {"type": "image_url", "image_url": {"url": url}}]}],
                           200, timeout=180).strip()
    except urllib.error.HTTPError as e:
        raise RuntimeError("the model can't look at pictures (load a model with vision in Settings → Server)" if
                           e.code in (400, 500) else f"the model answered {e.code}")


def tool_look_at_camera(args):
    if not feature_on("cameras"):
        raise RuntimeError("cameras are switched off (Settings → Features)")
    want = str(args.get("camera") or "").lower()
    cams = cameras()
    cam = next((c for c in cams if c["name"].lower() == want), None) or \
        next((c for c in cams if want and want in c["name"].lower()), None) or (cams[0] if len(cams) == 1 else None)
    if not cam:
        raise ValueError("which camera? " + ", ".join(c["name"] for c in cams) if cams else
                         "no cameras are set up (Settings → Home → Cameras)")
    jpeg = snapshot(cam)
    pid = _keep_snapshot(jpeg)
    text = describe_image(jpeg, str(args.get("question") or "Describe what you see, briefly. Mention any people, "
                                                             "vehicles, animals or packages."))
    timeline_add("camera", f"Looked at the {cam['name']} camera", text[:200])
    return {"camera": cam["name"], "description": text}, f"Looked at the {cam['name']} camera\n![{cam['name']}](image:{pid})"


SERVER_TOOLS["look_at_camera"] = (tool_look_at_camera, _fn(
    "look_at_camera", "Take a picture from one of the home's cameras and describe it (who's at the door, is the garage "
                      "open, did a package come…).",
    {"camera": _p("Which camera, e.g. front door"), "question": _p("What to look for (optional)")}, ["camera"]))
TOOL_GROUPS["home"] = ["routine", "announce", "find_phone", "look_at_camera", "monitor"]
TOOL_TRIGGERS["home"] = re.compile(r"\b(routine|when i (get|come) home|when i leave|announce|intercom|tell everyone|"
                                   r"find my phone|where'?s my phone|ring my phone|camera|doorbell|who'?s at the door|"
                                   r"front door|garage|sunset|sunrise)\b", re.I)


@upkeep_every(10, "doorbells")
def _door_tick(now):
    """Doorbell presses (Home Assistant) and people (Frigate): a look, a description, a word on the screens."""
    if not (feature_on("cameras") and feature_on("home")):
        return
    for cam in cameras():
        try:
            hit = False
            if cam.get("doorbell") and ha_configured():
                st = ha_get(f"/api/states/{cam['doorbell']}").get("state")
                prev = HOME["doorbells"].get(cam["name"])
                HOME["doorbells"][cam["name"]] = st
                hit = prev is not None and prev != st and st in ("on", "pressed") or \
                    (cam["doorbell"].startswith("event.") and prev is not None and prev != st)
            if cam["source"] == "frigate" and cam.get("people"):
                after = HOME["frigate_after"].get(cam["name"]) or now
                q = urllib.parse.urlencode({"cameras": cam["camera"], "labels": "person", "after": int(after),
                                            "limit": 3})
                with urllib.request.urlopen(f"{cam['url'].rstrip('/')}/api/events?{q}", timeout=10) as r:
                    events = json.loads(r.read() or b"[]")
                HOME["frigate_after"][cam["name"]] = now
                hit = hit or bool(events)
            if hit:
                jpeg = snapshot(cam)
                pid = _keep_snapshot(jpeg)
                try:
                    said = describe_image(jpeg, "Someone may be at the door. In one short sentence, who or what is "
                                                "there? (Describe, don't guess names.)")
                except RuntimeError:
                    said = "Someone's at the door."
                if not in_quiet_hours():
                    announce(f"{cam['name']}: {said}", cam.get("room") or "")
                alert_add(f"{cam['name']}", said, kind="camera", urgent=True)
                timeline_add("camera", f"{cam['name']}: {said[:150]}", f"image:{pid}", why="doorbell or person")
        except Exception as e:   # noqa: BLE001 - one camera failing doesn't stop the others
            log(f"cameras: {cam['name']}: {e}")


def home_status():
    s = ha_settings()
    srv = _mcp_server(HA_PRESET_NAME)
    return {"ha_url": s["url"], "ha_token_set": bool(ha_token()), "ha_state": (MCP["status"].get(HA_PRESET_NAME) or {})
            .get("state") or ("waiting for your OK" if srv and not srv.get("approved") else "not added" if not srv
                              else "not started"), "presence_entities": s["presence_entities"],
            "tailscale_devices": s["tailscale_devices"], "tailscale": bool(tailscale_exe()),
            "presence": presence_status(), "routines": routines(), "cameras": cameras(), "place": home_place(),
            "energy": energy_settings(), "enabled": feature_on("home")}


def _home_routes(routes, cfg, chats):
    def body(self):
        return json.loads(self.read_body(100_000) or b"{}")

    @routes.add("GET", "/home")
    def get_home(self, path, m):
        return self.send_json(200, home_status())

    @routes.add("POST", "/home/assistant")   # {url, token, presence_entities}
    def post_home_assistant(self, path, m):
        try:
            d = body(self)
            if isinstance(d.get("presence_entities"), list):
                cur = _read_json("home-assistant.json", {})
                cur["presence_entities"] = [e for e in d["presence_entities"] if re.fullmatch(r"(person|device_tracker)\.[a-z0-9_]+", str(e))]
                _write_json("home-assistant.json", cur)
            if isinstance(d.get("tailscale_devices"), list):
                cur = _read_json("home-assistant.json", {})
                cur["tailscale_devices"] = [" ".join(str(x).split())[:60] for x in d["tailscale_devices"] if str(x).strip()][:10]
                _write_json("home-assistant.json", cur)
            if d.get("url") and d.get("token"):
                ha_connect(d["url"], d["token"])
            elif d.get("url"):
                cur = _read_json("home-assistant.json", {})
                cur["url"] = str(d["url"]).rstrip("/")
                _write_json("home-assistant.json", cur)
            return self.send_json(200, home_status())
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/presence")   # from phones: {"device": "Pixel 8a", "home": true}
    def post_presence(self, path, m):
        d = body(self)
        return self.send_json(200, presence_update(d.get("device"), bool(d.get("home"))))

    @routes.add("GET", "/presence")
    def get_presence(self, path, m):
        return self.send_json(200, presence_status())

    @routes.add("POST", "/routines")
    def post_routine(self, path, m):
        try:
            return self.send_json(200, routine_save(body(self)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/routines/([0-9a-f]{10})"))
    def delete_routine(self, path, m):
        return self.send_json(200, {"ok": routine_delete(m.group(1))})

    @routes.add("POST", R(r"/routines/([0-9a-f]{10})/run"))
    def post_routine_run(self, path, m):
        r = next((x for x in routines() if x["id"] == m.group(1)), None)
        if not r:
            return self.send_json(404, {"error": "no such routine"})
        r = {**r, "only_after_dark": False, "only_when_home": False, "only_when_away": False, "between": "",
             "last_run": 0, "days": "daily"}
        return self.send_json(200, {"ran": run_routine(r, "you ran it by hand")})

    @routes.add("POST", "/cameras")   # {"cameras": [{name, source, entity|url+camera, doorbell, people, room}]}
    def post_cameras(self, path, m):
        try:
            return self.send_json(200, {"cameras": save_cameras(body(self).get("cameras"))})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/announce")   # {text, room, phones}
    def post_announce(self, path, m):
        d = body(self)
        try:
            return self.send_json(200, {"ok": announce(d.get("text"), d.get("room") or "", bool(d.get("phones")))})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/avatar/wake")   # a screen heard the wake word: {"screen", "level", "room"} -> {"answer": bool}
    def post_avatar_wake(self, path, m):
        d = body(self)
        return self.send_json(200, {"answer": wake_claim(d.get("screen") or "", d.get("level") or 0, d.get("room") or "")})


EXTRA_ROUTES.append(_home_routes)


def _home_start(cfg):
    HOME["presence"] = {k: v for k, v in _read_json("presence.json", {}).items() if isinstance(v, dict)}
    if HOME["presence"]:
        HOME["anyone_home"] = any(v.get("home") for v in HOME["presence"].values())


EXTRA_STARTUP.append(_home_start)
