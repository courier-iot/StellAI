# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Seeing (0.52): every camera in one place, screens with eyes, "what's this?", watching ------------------------------
#
# Stella looks in snapshots: one picture, read by the vision model, when you ask or when something happens. She never
# watches a video stream (a Tesla T4 can't do that and talk too), and nothing is recorded: pictures she takes follow
# Settings → Keep records like the doorbell snapshots.
#
# Cameras she can look through:
#   - the ones in Settings → Home → Cameras (Home Assistant, Frigate, any snapshot address), as before;
#   - StellAI cameras (firmware/stellai-cam: an ESP32-CAM or a XIAO ESP32-S3 Sense, or anything speaking the device
#     protocol as a camera), found like the arms; some can turn (pan/tilt) and have a motion sensor;
#   - avatar screens with a camera (a laptop's webcam, a tablet, the CM5's camera), when that screen allows it.
# Each StellAI camera and each screen is off until you turn it on for it. Only the owner can ask her to look.
#
# "What's this?" looks through the camera of the screen you're talking to (or the one in that room).
# Watching: a camera that notices something (its motion sensor; Frigate's people, cars, pets) is an event, and event
# jobs can take a proper look first: "when the workshop camera sees motion while I'm away, look for a person and tell
# me". Timed jobs can look too: "every 10 minutes, check whether the print came loose".

VISION = {"looks": {}, "screens": {}, "lock": threading.Lock(), "frigate_after": {}}
SCREEN_SEEN_S = 90
LOOK_WAIT_S = 12


# ---- every camera ----------------------------------------------------------------------------------------------------
def device_cameras():
    """StellAI cameras that are connected (and whether you've turned them on)."""
    known = devices_settings()["known"]
    with HW["lock"]:
        links = [l for l in HW["links"].values() if l.alive and l.info.get("kind") == "camera"]
    return [{"name": l.info["name"], "source": "device", "device": l.id, "room": (known.get(l.id) or {}).get("room", ""),
             "on": bool((known.get(l.id) or {}).get("camera_on")), "turns": bool(l.info.get("joints")),
             "motion": bool((l.info.get("camera") or {}).get("motion"))} for l in links]


def screen_cameras():
    now = time.time()
    with VISION["lock"]:
        items = [dict(v, screen=k) for k, v in VISION["screens"].items() if now - v["seen"] < SCREEN_SEEN_S and v["camera"]]
    return [{"name": s["name"] or ((s["room"] + " screen") if s["room"] else "Screen"), "source": "screen",
             "screen": s["screen"], "room": s["room"], "on": True} for s in items]


def all_cameras():
    return [dict(c, on=True) for c in cameras()] + device_cameras() + screen_cameras()


def find_camera(want="", room=""):
    """A camera by name; 'here' (or nothing) means the one where you're talking: that room's screen, then that room's
    other cameras."""
    cams = [c for c in all_cameras() if c.get("on")]
    want = str(want or "").strip().lower()
    if want in ("", "here", "this", "this screen", "you", "your camera", "me"):
        room = str(room or "").lower()
        here = [c for c in cams if room and c.get("room", "").lower() == room]
        here.sort(key=lambda c: c["source"] != "screen")
        if here:
            return here[0]
        screens = [c for c in cams if c["source"] == "screen"]
        if len(screens) == 1:
            return screens[0]
        if len(cams) == 1:
            return cams[0]
        if not want:
            raise ValueError("which camera? " + ", ".join(c["name"] for c in cams) if cams else
                             "no camera is on: Settings → Hardware (StellAI cameras), Home → Cameras, or a screen's camera")
        raise ValueError("I can't tell which screen you're at: say which camera (" + ", ".join(c["name"] for c in cams) + ")")
    hit = next((c for c in cams if c["name"].lower() == want), None) or \
        next((c for c in cams if want in c["name"].lower()), None) or \
        next((c for c in cams if c.get("room") and c["room"].lower() == want), None)
    if not hit:
        off = [c["name"] for c in all_cameras() if not c.get("on")]
        raise ValueError(f"no camera called {want}" + (f" (turned off: {', '.join(off)}; Settings → Hardware)" if off else "")
                         + (": " + ", ".join(c["name"] for c in cams) if cams else ""))
    return hit


def camera_snapshot(cam):
    """JPEG bytes from any camera."""
    if cam["source"] == "device":
        with HW["lock"]:
            link = HW["links"].get(cam["device"])
        if not link or not link.alive:
            raise RuntimeError(f"{cam['name']} isn't connected")
        r = link.send("snapshot", timeout=20)
        try:
            jpeg = base64.b64decode(r.get("jpeg") or "")
        except ValueError:
            jpeg = b""
        if not jpeg.startswith(b"\xff\xd8"):
            raise RuntimeError(f"{cam['name']} didn't send a picture")
        return jpeg
    if cam["source"] == "screen":
        return screen_look(cam["screen"])
    return snapshot(cam)


def aim_camera(cam, where):
    """Turns a pan/tilt camera: left/right/up/down (30°), center, a pose it knows, or {pan, tilt}."""
    if cam["source"] != "device":
        raise ValueError(f"{cam['name']} can't turn")
    with HW["lock"]:
        link = HW["links"].get(cam["device"])
    if not link or not link.info.get("joints"):
        raise ValueError(f"{cam['name']} can't turn (no pan/tilt)")
    if isinstance(where, dict):
        return arm_move(link, where, wait=8)
    w = str(where or "").lower().strip()
    poses = {**link.info.get("poses", {}), **((devices_settings()["known"].get(link.id) or {}).get("poses") or {})}
    pose = next((v for k, v in poses.items() if k.lower() == w), None)
    if pose:
        return arm_move(link, pose, wait=8)
    names = {j["name"] for j in link.info["joints"]}
    steps = {"left": ("pan", -30), "right": ("pan", 30), "up": ("tilt", 20), "down": ("tilt", -20)}
    if w in ("center", "centre", "home", "straight", "ahead"):
        return arm_move(link, {j: 0 for j in names}, wait=8)
    if w in steps and steps[w][0] in names:
        return arm_move(link, {steps[w][0]: steps[w][1]}, relative=True, wait=8)
    raise ValueError("aim: left, right, up, down, center" + (", or " + ", ".join(poses) if poses else ""))


# ---- screens with eyes -------------------------------------------------------------------------------------------------
def screen_hello(d):
    sid = re.sub(r"[^\w-]", "", str(d.get("id") or ""))[:40]
    if not sid:
        raise ValueError("which screen?")
    with VISION["lock"]:
        VISION["screens"][sid] = {"name": " ".join(str(d.get("name") or "").split())[:40],
                                  "room": " ".join(str(d.get("room") or "").split())[:40],
                                  "camera": bool(d.get("camera")), "seen": time.time()}
        for k in [k for k, v in VISION["screens"].items() if time.time() - v["seen"] > 3600]:
            VISION["screens"].pop(k)
    return {"ok": True}


def screen_look(sid, timeout=LOOK_WAIT_S):
    """Asks one screen for a picture from its camera, and waits for it."""
    lid = uuid.uuid4().hex[:12]
    box = {"ev": threading.Event(), "jpeg": None, "screen": sid}
    with VISION["lock"]:
        VISION["looks"][lid] = box
    try:
        AVATAR_BUS.post({"state": "look", "text": f"{lid} {sid}", "source": "vision", "device": "server"})
        if not box["ev"].wait(timeout) or not box["jpeg"]:
            raise RuntimeError("that screen didn't send a picture (is its camera allowed in its settings, and is it on?)")
        return box["jpeg"]
    finally:
        with VISION["lock"]:
            VISION["looks"].pop(lid, None)


def screen_picture(lid, jpeg):
    with VISION["lock"]:
        box = VISION["looks"].get(lid)
    if not box:
        return False
    if not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 8_000_000:
        raise ValueError("that isn't a JPEG picture")
    box["jpeg"] = jpeg
    box["ev"].set()
    return True


# ---- looking -------------------------------------------------------------------------------------------------------------
def look(camera="", question="", aim="", room=""):
    """Takes a picture with a camera, reads it, keeps it with the chat photos. Returns (camera, text, jpeg, picture id)."""
    if not feature_on("cameras"):
        raise RuntimeError("cameras are switched off (Settings → Features)")
    cam = find_camera(camera, room)
    if aim:
        aim_camera(cam, aim)
        time.sleep(0.6)                 # let it settle
    jpeg = camera_snapshot(cam)
    pid = _keep_snapshot(jpeg)
    text = describe_image(jpeg, str(question or "Describe what you see, briefly. Mention any people, vehicles, animals "
                                                "or packages."))
    timeline_add("camera", f"Looked through {cam['name']}", text[:200])
    return cam, text, jpeg, pid


def tool_look(args):
    data = current_reply_data()
    cam, text, jpeg, pid = look(args.get("camera") or "", args.get("question") or "", args.get("aim") or "",
                                data.get("room") or "")
    return {"camera": cam["name"], "description": text}, f"Looked through {cam['name']}\n![{cam['name']}](image:{pid})"


def look_for(camera, what, room=""):
    """Does the camera see <what>? (yes/no, the sentence, the picture)"""
    cam, text, jpeg, pid = look(camera, f"Look at this picture. Is there {what}? Start your answer with yes or no, "
                                        "then say what you see in one short sentence.", "", room)
    yes = bool(re.match(r"\W*(yes|yeah|yep)\b", text, re.I))
    return yes, re.sub(r"^\W*(yes|yeah|yep|no|nope)\W*", "", text, flags=re.I).strip() or text, jpeg


SERVER_TOOLS["look_at_camera"] = (tool_look, _fn(
    "look_at_camera", "Take a picture with a camera and describe it: the home's cameras, StellAI cameras, and the camera "
                      "of the screen the user is talking to. camera='here' (or empty) means that screen's camera, for "
                      "'what's this?', 'what am I holding?', 'look at me'. aim turns a pan/tilt camera first: left, "
                      "right, up, down, center or a pose name.",
    {"camera": _p("Which camera, or 'here'"), "question": _p("What to look for (optional)"),
     "aim": _p("For cameras that turn: left | right | up | down | center | a pose name (optional)")}, []))
TOOL_GROUPS["vision"] = ["look_at_camera"]
TOOL_TRIGGERS["vision"] = re.compile(r"\b(what'?s this|what is this|what am i holding|look at (this|me|that|the)|can you "
                                     r"see|do you see|take a look|have a look|look around|camera|webcam|show you|what do "
                                     r"you see|turn (the camera|left|right)|is (anyone|someone|there anyone) in)\b", re.I)
TOOL_GROUP_LABELS["vision"] = "looking through cameras"


# ---- Frigate: every kind of thing it sees is an event ---------------------------------------------------------------------
@upkeep_every(15, "frigate events")
def _frigate_events(now):
    if not feature_on("cameras"):
        return
    for cam in cameras():
        if cam["source"] != "frigate":
            continue
        after = VISION["frigate_after"].get(cam["name"])
        VISION["frigate_after"][cam["name"]] = now
        if after is None:
            continue                         # the first round only sets the start
        try:
            q = urllib.parse.urlencode({"cameras": cam["camera"], "after": int(after), "limit": 10})
            with urllib.request.urlopen(f"{cam['url'].rstrip('/')}/api/events?{q}", timeout=10) as r:
                events = json.loads(r.read() or b"[]")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"frigate: {cam['name']}: {e}")
            continue
        for label in dict.fromkeys(str(e.get("label") or "") for e in events if isinstance(e, dict)):
            if label:
                emit_event("camera", cam["name"], label, "frigate")


# ---- settings and routes ------------------------------------------------------------------------------------------------
def camera_device_settings(did, on=None, room=None):
    s = devices_settings()
    k = s["known"].setdefault(did, {})
    if on is not None:
        k["camera_on"] = bool(on)
    if room is not None:
        k["room"] = " ".join(str(room).split())[:40]
    save_devices_settings(s)
    timeline_add("settings", f"Camera {k.get('name') or did}: " + ("on" if k.get("camera_on") else "off"), k.get("room", ""))
    return device_cameras()


def _vision_routes(routes, cfg, chats):
    @routes.add("GET", "/cameras")          # every camera: Home, StellAI cameras, screens
    def get_cameras(self, path, m):
        return self.send_json(200, {"cameras": all_cameras()})

    @routes.add("POST", "/cameras/device")   # {device, on, room}
    def post_camera_device(self, path, m):
        d = json_body(self)
        return self.send_json(200, {"cameras": camera_device_settings(str(d.get("device") or ""), d.get("on"), d.get("room"))})

    @routes.add("POST", "/screens/hello")    # a screen: {id, name, room, camera}
    def post_screen_hello(self, path, m):
        try:
            return self.send_json(200, screen_hello(json_body(self)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", R(r"/screens/look/([0-9a-f]{12})"))   # the picture a screen took (raw JPEG)
    def post_screen_look(self, path, m):
        try:
            ok = screen_picture(m.group(1), self.read_body(8_000_000))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200 if ok else 404, {"ok": ok})


EXTRA_ROUTES.append(_vision_routes)
