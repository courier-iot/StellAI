# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Show on screen (0.45) -----------------------------------------------------------------------------------------
# Stella puts something full-screen on the avatar screens (a TV, a projector, the CM5 display, any browser showing
# /avatar): a picture or diagram from the chat, a chart she makes from numbers, a document or some text, a web page,
# a video, a camera's live view, or the home dashboard (clock, weather, today's calendar and reminders, devices).
# One screen (by its room), or all of them. It stays until the time runs out or she's asked to go back ("back to
# you"), then the screen shows her avatar again. Screens hear about it the way they hear announcements
# (AvatarBus events, state "show" / "show_end"), so nothing new has to be set up on a screen.

SHOW_KINDS = ("image", "slideshow", "media", "chart", "text", "document", "web", "video", "camera", "dashboard")
SCREEN_SHOWS = {"current": {}, "lock": threading.Lock()}       # room ("" = every screen) -> what's showing
MAX_SHOW_SECONDS = 6 * 3600


def _media_src(ref):
    """A chat picture or diagram ("image:<id>", "diagram:<id>", a bare id) as a path the screen can load."""
    ref = str(ref or "").strip().strip("[]")
    if re.fullmatch(r"/(printer/camera\.jpg|paperless/\d{1,9}\.png|immich/asset/[0-9a-f-]{36}\.jpg|media/art/[\w-]{1,40}/[\w.-]{1,80})", ref):
        return ref                                       # pictures this server passes on from a service (0.47)
    im = re.fullmatch(r"immich:([0-9a-f-]{36})", ref)
    if im:
        return f"/immich/asset/{im.group(1)}.jpg"        # a photo from Immich (66_immich), through this server
    m = re.fullmatch(r"(?:(image|photo|diagram):)?([0-9a-f]{16}|[0-9a-f]{12})", ref)
    if not m:
        return ""
    kind, rid = m.group(1) or "", m.group(2)
    if kind == "diagram" or (not kind and DIAGRAM_DIR and os.path.exists(os.path.join(DIAGRAM_DIR, rid + ".png"))):
        return f"/diagrams/{rid}.png"
    return f"/images/{rid}.jpg"


def _youtube_embed(url):
    m = re.match(r"https?://(?:www\.|m\.)?(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([\w-]{6,20})", url)
    return f"https://www.youtube-nocookie.com/embed/{m.group(1)}?autoplay=1" if m else ""


def _chart(args):
    labels = [str(x)[:40] for x in (args.get("labels") or [])][:60]
    series = []
    for s in (args.get("series") or [])[:6]:
        try:
            vals = [float(v) for v in (s.get("values") or [])][:60]
        except (TypeError, ValueError, AttributeError):
            raise ValueError("chart values must be numbers")
        series.append({"name": str(s.get("name") or "")[:40], "values": vals})
    if not series or not any(s["values"] for s in series):
        raise ValueError("a chart needs series: [{name, values: [numbers]}] (and labels for them)")
    kind = args.get("chart_type") if args.get("chart_type") in ("bar", "line") else "bar"
    return {"chart_type": kind, "labels": labels, "series": series, "unit": str(args.get("unit") or "")[:20]}


def build_show(args):
    """What a screen needs to show it: {kind, title, src | text | chart …}. Raises ValueError with a helpful note."""
    kind = str(args.get("what") or args.get("kind") or "").lower().strip()
    if kind in ("picture", "photo", "diagram"):
        kind = "image"
    if kind in ("page", "website", "url"):
        kind = "web"
    if kind in ("doc",):
        kind = "document"
    if kind not in SHOW_KINDS:
        raise ValueError("what to show: " + ", ".join(SHOW_KINDS))
    title = " ".join(str(args.get("title") or "").split())[:120]
    show = {"kind": kind, "title": title}
    if kind == "image":
        ref = str(args.get("image") or args.get("ref") or "")
        src = _media_src(ref) or (ref if re.match(r"https?://", ref) else "")
        if not src:
            raise ValueError("which picture? Give its reference from the chat, like image:0123456789abcdef or "
                             "diagram:…, or a web address")
        show["src"] = src
        if args.get("refresh"):          # a live picture (a printer's camera): fetched again every few seconds
            show["refresh"] = max(1.0, min(60.0, float(args["refresh"])))
    elif kind == "slideshow":
        srcs = [x for x in (_media_src(r) or (r if re.match(r"https?://", str(r)) else "")
                            for r in (args.get("images") or [])[:100]) if x]
        if not srcs:
            raise ValueError("which pictures? images = a list of image:…, diagram:…, immich:… references")
        try:
            interval = int(args.get("interval") or 8)
        except (TypeError, ValueError):
            interval = 8
        show.update(srcs=srcs, interval=max(2, min(600, interval)))
    elif kind == "media":           # music or video from Navidrome/Jellyfin (69_home_media_chat), played in turn
        items = []
        for it in (args.get("items") or [])[:300]:
            src = str((it or {}).get("src") or "")
            if not re.fullmatch(r"/media/(navidrome|jellyfin)/[\w-]{1,80}(\?audio=1)?", src):
                continue
            art = str(it.get("art") or "")
            try:
                start = max(0, int(it.get("start") or 0))
            except (TypeError, ValueError):
                start = 0
            items.append({"src": src, "title": str(it.get("title") or "")[:160], "kind": "video" if it.get("kind") == "video" else "audio",
                          "start": start,
                          "art": art if re.fullmatch(r"/media/art/(navidrome|jellyfin)/[\w-]{1,80}", art) else ""})
        if not items:
            raise ValueError("nothing to play")
        show["items"] = items
    elif kind == "chart":
        show.update(_chart(args))
    elif kind == "text":
        text = str(args.get("text") or "").strip()[:20000]
        if not text:
            raise ValueError("what text? (Markdown is fine)")
        show["text"] = text
    elif kind == "document":
        d = _resolve_doc(str(args.get("conversation_id") or ""), args.get("document") or args.get("ref") or "")
        show.update(text=d["text"][:60000], title=title or d["title"], language=d.get("language") or "",
                    code=d.get("kind") == "code")
    elif kind in ("web", "video"):
        url = str(args.get("url") or "").strip()
        if not re.match(r"https?://", url):
            raise ValueError("which web address? (http:// or https://)")
        if kind == "video" and _youtube_embed(url):
            show.update(kind="web", src=_youtube_embed(url))
        else:
            show["src"] = url
        show["note"] = "Some sites refuse to be shown inside another page; then the screen offers to open it."
    elif kind == "camera":
        if not feature_on("cameras"):
            raise ValueError("cameras are switched off (Settings → Features)")
        want = str(args.get("camera") or "").lower()
        cams = cameras()
        cam = next((c for c in cams if c["name"].lower() == want), None) or \
            next((c for c in cams if want and want in c["name"].lower()), None) or (cams[0] if len(cams) == 1 else None)
        if not cam:
            raise ValueError("which camera? " + ", ".join(c["name"] for c in cams) if cams else
                             "no cameras are set up (Settings → Home → Cameras)")
        show.update(src=f"/screens/camera/{urllib.parse.quote(cam['name'])}.jpg", refresh=1.0,
                    title=title or cam["name"])
    elif kind == "dashboard":
        show["src"] = "/screens/dashboard"
        show["refresh"] = 60
    return show


def show_on_screen(args):
    if not feature_on("screens"):
        raise ValueError("showing things on the screens is switched off (Settings → Features)")
    show = build_show(args)
    room = " ".join(str(args.get("room") or "").split())[:40]
    try:
        seconds = int(args.get("seconds") or 0)
    except (TypeError, ValueError):
        seconds = 0
    seconds = max(0, min(MAX_SHOW_SECONDS, seconds)) or (0 if show["kind"] in ("dashboard", "camera", "web", "video",
                                                                               "document", "slideshow", "media") else 120)
    show["seconds"] = seconds
    show["id"] = uuid.uuid4().hex[:10]
    show["at"] = time.time()
    with SCREEN_SHOWS["lock"]:
        if not room:
            SCREEN_SHOWS["current"].clear()
        SCREEN_SHOWS["current"][room] = show
    AVATAR_BUS.post({"state": "show", "room": room, "show": show, "source": "show", "device": "server",
                     "text": show.get("title") or show["kind"]})
    timeline_add("screen", f"Showed {show['kind']}{' — ' + show['title'] if show['title'] else ''} on "
                           f"{'the ' + room + ' screen' if room else 'every screen'}")
    return show, room


def screen_back(room=""):
    room = " ".join(str(room or "").split())[:40]
    with SCREEN_SHOWS["lock"]:
        if room:
            SCREEN_SHOWS["current"].pop(room, None)
        else:
            SCREEN_SHOWS["current"].clear()
    AVATAR_BUS.post({"state": "show_end", "room": room, "source": "show", "device": "server", "text": ""})
    return True


def screens_showing():
    now = time.time()
    with SCREEN_SHOWS["lock"]:
        for k, v in list(SCREEN_SHOWS["current"].items()):
            if v["seconds"] and now - v["at"] > v["seconds"]:
                SCREEN_SHOWS["current"].pop(k)
        return {k: dict(v) for k, v in SCREEN_SHOWS["current"].items()}


def tool_show_on_screen(args):
    show, room = show_on_screen(args)       # (ValueError: what to fix goes back to Stella)
    where = f"the {room} screen" if room else "every screen"
    how_long = f" for {show['seconds']} s" if show["seconds"] else " until you say to go back"
    return {"showing": show["kind"], "title": show["title"], "room": room or "all", "seconds": show["seconds"],
            "note": show.get("note", "")}, f"Showing {show['kind']} on {where}{how_long}"


def tool_screen_back(args):
    screen_back(args.get("room") or "")
    return {"ok": True}, "Back to Stella on " + (f"the {args['room']} screen" if args.get("room") else "every screen")


def dashboard_data():
    """The home dashboard: weather, today's calendar and reminders, who's home, devices and problems."""
    out = {"time": time.strftime("%H:%M"), "date": time.strftime("%A %d %B"), "sections": []}

    def add(title, lines):
        lines = [str(x) for x in lines if x]
        if lines:
            out["sections"].append({"title": title, "lines": lines[:10]})
    try:
        add("Weather", [weather_today()])
    except Exception:   # noqa: BLE001 - a section that fails is just left out
        pass
    try:
        add("Today", [("all day: " if e.get("all_day") else f"{e.get('start', '')} ") + str(e.get("title", ""))
                      for e in _calendar_today()])
    except Exception:   # noqa: BLE001
        pass
    try:
        end = time.mktime(time.localtime()[:3] + (23, 59, 59, 0, 0, -1)) * 1000
        add("Reminders", [f"{time.strftime('%H:%M', time.localtime(r['due_at'] / 1000))} {r['text']}"
                          for r in CHATS.reminders(0) if not r["done"] and r["due_at"] <= end])
    except Exception:   # noqa: BLE001
        pass
    try:
        if "hw_devices_list" in globals():
            add("Devices", [f"{d['name']}: {d['state']}" for d in hw_devices_list()])
    except Exception:   # noqa: BLE001
        pass
    try:
        add("Problems", [p["title"] for p in problems_list(1)][:3])
    except Exception:   # noqa: BLE001
        pass
    return out


def _show_gate(data, conv_id, name, args):
    """Camera views are the owner's (like look_at_camera)."""
    if name == "show_on_screen" and str(args.get("what") or "").lower() == "camera" and "profile_of" in globals():
        p = profile_of(data)
        if p["role"] != "owner":
            return {"ok": False, "error": "Camera views are for the owner."}, "✗ Camera views are for the owner"
    return None


TOOL_GATES.append(_show_gate)
TOOL_FILTERS.append(lambda data, name: feature_on("screens") if name in ("show_on_screen", "screen_back") else True)

SERVER_TOOLS["show_on_screen"] = (tool_show_on_screen, _fn(
    "show_on_screen",
    "Show something full-screen on the avatar screens (TVs, projectors, displays): what=image (a picture or diagram "
    "from the chat: image=its reference), slideshow (images=[references], interval seconds), chart (title, labels, series=[{name, values}], chart_type bar|line, unit), "
    "text (Markdown), document (one of this chat's documents), web (url), video (url, YouTube works), camera "
    "(camera=name, live), dashboard (clock, weather, today's calendar and reminders, devices). room = only that "
    "screen (leave empty for every screen; 'here' means the room the user is in). seconds = how long (0 = until "
    "screen_back). Use it when the user says show me / put it on the TV / on the wall / on the screen.",
    {"what": _p("image | chart | text | document | web | video | camera | dashboard"),
     "room": _p("Only the screen in this room (optional)"), "title": _p("A title to show (optional)"),
     "image": _p("For image: image:<id> or diagram:<id> from the chat, or a web address"),
     "images": {"type": "array", "items": {"type": "string"}, "description": "For slideshow: picture references"},
     "interval": _p("For slideshow: seconds per picture", "integer"),
     "url": _p("For web or video"), "text": _p("For text: what to show (Markdown)"),
     "document": _p("For document: its title or doc:<id>"), "camera": _p("For camera: its name"),
     "labels": {"type": "array", "items": {"type": "string"}, "description": "For chart: the x labels"},
     "series": {"type": "array", "items": {"type": "object", "properties": {
         "name": {"type": "string"}, "values": {"type": "array", "items": {"type": "number"}}}},
         "description": "For chart: one or more series of numbers"},
     "chart_type": _p("bar or line"), "unit": _p("For chart: the unit (optional)"),
     "seconds": _p("How long (0 = until told to go back)", "integer")},
    ["what"]))
SERVER_TOOLS["screen_back"] = (tool_screen_back, _fn(
    "screen_back", "Stop showing things and put Stella's avatar back on the screens (one room, or every screen).",
    {"room": _p("Only this room (optional)")}, []))
TOOL_GROUPS["screens"] = ["show_on_screen", "screen_back"]
TOOL_TRIGGERS["screens"] = re.compile(r"\b(show|put|display|cast|throw|project)\b.{0,40}\b(screen|tv|television|"
                                      r"projector|wall|display|monitor)\b|\bon the (tv|screen|wall|projector|big screen)\b|"
                                      r"\bdashboard\b|\bback to you\b|\b(stop|close|clear) (showing|the screen)\b|"
                                      r"\bgo back\b.{0,20}\bscreen", re.I)


def _screens_routes(routes, cfg, chats):
    @routes.add("GET", "/screens")
    def get_screens(self, path, m):
        return self.send_json(200, {"showing": screens_showing()})

    @routes.add("POST", "/screens/show")     # the same arguments as the tool
    def post_show(self, path, m):
        try:
            show, room = show_on_screen(json_body(self))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"show": show, "room": room})

    @routes.add("POST", "/screens/back")     # {"room": …}
    def post_back(self, path, m):
        return self.send_json(200, {"ok": screen_back(json_body(self).get("room") or "")})

    @routes.add("GET", "/screens/dashboard")
    def get_dashboard(self, path, m):
        return self.send_json(200, dashboard_data())

    @routes.add("GET", R(r"/screens/camera/([^/]{1,80})\.jpg"))
    def get_camera(self, path, m):
        if not feature_on("cameras"):
            return self.send_json(403, {"error": "cameras are switched off"})
        name = urllib.parse.unquote(m.group(1)).lower()
        cam = next((c for c in cameras() if c["name"].lower() == name), None)
        if not cam:
            return self.send_json(404, {"error": "no such camera"})
        try:
            jpeg = snapshot(cam)
        except Exception as e:   # noqa: BLE001
            return self.send_json(502, {"error": f"the camera didn't answer ({e})"})
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(jpeg)))
        self.end_headers()
        self.wfile.write(jpeg)


EXTRA_ROUTES.append(_screens_routes)
