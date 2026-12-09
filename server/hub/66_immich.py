# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Immich: your own photo library (0.46) ------------------------------------------------------------------------
# Connects to an Immich server (self-hosted photos) with an API key (Immich → Account Settings → API Keys; the
# "asset.read", "album.read" and "person.read" permissions are enough). Stella can search it by what's in the
# pictures ("the lake trip", "the dog in the snow": Immich's smart search), by place and date, by person, or by album,
# and show what she finds on the TVs and projectors as a slideshow (show on screen). Pictures travel from Immich
# through this server to the screens; nothing goes anywhere else.

IMMICH_MAX = 60


def immich_settings():
    s = _read_json("immich.json", {})
    s.setdefault("url", "")             # http://192.168.1.20:2283
    return s


def immich_key():
    return _read_json("immich-secrets.json", {}).get("key", "")


SECRET_FILES.add("immich-secrets.json")


def immich(method, path, body=None, url=None, key=None, raw=False, timeout=30):
    base = (url or immich_settings()["url"]).rstrip("/")
    key = immich_key() if key is None else key
    if not base or not key:
        raise RuntimeError("Immich isn't set up (web chat → Settings → Integrations → Immich)")
    if not base.endswith("/api"):
        base += "/api"
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-api-key": key, "Accept": "application/json" if not raw else "*/*",
                                          "Content-Type": "application/json", "User-Agent": "StellAI"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return (data, r.headers.get("Content-Type", "image/jpeg")) if raw else json.loads(data or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise RuntimeError("Immich refused the API key")
        if e.code == 403:
            raise RuntimeError("the Immich API key doesn't have permission for that")
        raise RuntimeError(f"Immich said {e.code}")


def _asset(a):
    ex = a.get("exifInfo") or {}
    when = str(a.get("localDateTime") or a.get("fileCreatedAt") or "")[:16].replace("T", " ")
    place = ", ".join(x for x in (ex.get("city"), ex.get("state"), ex.get("country")) if x)
    return {"id": a.get("id"), "type": str(a.get("type") or "IMAGE").lower(), "when": when, "place": place,
            "file": a.get("originalFileName", ""), "favorite": bool(a.get("isFavorite")),
            "people": [p.get("name") for p in a.get("people") or [] if p.get("name")][:6]}


def _items(r):
    if isinstance(r, dict):
        a = r.get("assets") or {}
        return a.get("items", []) if isinstance(a, dict) else a
    return r or []


def immich_search(query="", city="", after="", before="", person="", album="", size=24):
    size = max(1, min(IMMICH_MAX, int(size or 24)))
    if album:
        albums = immich("GET", "/albums") or []
        al = next((x for x in albums if x.get("albumName", "").lower() == album.lower()), None) or \
            next((x for x in albums if album.lower() in x.get("albumName", "").lower()), None)
        if not al:
            raise ValueError("no album called " + album + ": " + ", ".join(x.get("albumName", "") for x in albums[:20]))
        full = immich("GET", f"/albums/{al['id']}") or {}
        return [_asset(a) for a in (full.get("assets") or [])[:size]], al.get("albumName", "")
    body = {"size": size}
    for k, v in (("city", city), ("takenAfter", after), ("takenBefore", before)):
        if v:
            body[k] = v
    if person:
        people = immich("GET", "/people") or {}
        plist = people.get("people", []) if isinstance(people, dict) else people
        p = next((x for x in plist if x.get("name", "").lower() == person.lower()), None)
        if not p:
            raise ValueError(f"Immich doesn't know anyone called {person}" +
                             (": " + ", ".join(x["name"] for x in plist if x.get("name"))[:300] if plist else ""))
        body["personIds"] = [p["id"]]
    if query:
        body["query"] = query
        return [_asset(a) for a in _items(immich("POST", "/search/smart", body))], query
    body.setdefault("order", "desc")
    return [_asset(a) for a in _items(immich("POST", "/search/metadata", body))], "photos"


def tool_photos_library(args):
    action = str(args.get("action") or "search").lower()
    if action == "albums":
        albums = immich("GET", "/albums") or []
        return {"albums": [{"name": a.get("albumName"), "count": a.get("assetCount")} for a in albums[:50]]}, "Listed the albums"
    if action in ("search", "show"):
        found, label = immich_search(args.get("query") or "", args.get("city") or "", args.get("after") or "",
                                     args.get("before") or "", args.get("person") or "", args.get("album") or "",
                                     args.get("count") or (24 if action == "show" else 12))
        if action == "search":
            return {"found": len(found), "photos": found}, f"Found {len(found)} photo(s)"
        pics = [f["id"] for f in found if f["type"] == "image"]
        if not pics:
            raise ValueError("no photos matched, so there's nothing to show")
        show, room = show_on_screen({"what": "slideshow", "images": [f"immich:{i}" for i in pics],
                                     "title": args.get("title") or label, "room": args.get("room") or "",
                                     "interval": args.get("interval") or 8, "seconds": args.get("seconds") or 0})
        return {"showing": len(pics), "room": room or "all"}, f"Showing {len(pics)} photo(s) on " + \
            (f"the {room} screen" if room else "every screen")
    raise ValueError("action: search, show, albums")


TOOL_FILTERS.append(lambda data, name: (feature_on("immich") and bool(immich_settings()["url"]))
                    if name == "photos_library" else True)
TOOL_GATES.append(lambda data, conv_id, name, args: (
    {"ok": False, "error": "The photo library is the owner's."}, "✗ The photo library is the owner's")
    if name == "photos_library" and "profile_of" in globals() and profile_of(data)["role"] != "owner" else None)
SERVER_TOOLS["photos_library"] = (tool_photos_library, _fn(
    "photos_library", "The user's own photo library (Immich). action=search (query = what's in the pictures, e.g. "
                      "'birthday cake', 'the lake'; or city, after/before as YYYY-MM-DD, person, album), show (the same, "
                      "as a slideshow on the TVs/projectors: room, interval in seconds), albums.",
    {"action": _p("search | show | albums"), "query": _p("What's in the pictures"), "city": _p("Where they were taken"),
     "after": _p("Taken after (YYYY-MM-DD)"), "before": _p("Taken before (YYYY-MM-DD)"), "person": _p("Someone's name in Immich"),
     "album": _p("An album's name"), "count": _p("How many (up to 60)", "integer"), "room": _p("For show: which room's screen"),
     "interval": _p("For show: seconds per photo", "integer"), "title": _p("For show: a title")},
    ["action"]))
TOOL_GROUPS["photos_library"] = ["photos_library"]
TOOL_TRIGGERS["photos_library"] = re.compile(r"\b(photos?|pictures?|pics|album|immich|slideshow|memories from)\b", re.I)


def _immich_doctor(add):
    if not feature_on("immich") or not immich_settings()["url"]:
        return
    try:
        immich("GET", "/server/ping")
        add("Immich", "ok", "Reachable")
    except Exception as e:   # noqa: BLE001
        add("Immich", "warn", f"Can't reach Immich: {e}", "Check Settings → Integrations → Immich.")


DOCTOR_EXTRAS.append(_immich_doctor)


def _immich_routes(routes, cfg, chats):
    @routes.add("GET", "/integrations/immich")
    def get_immich(self, path, m):
        return self.send_json(200, {"url": immich_settings()["url"], "has_key": bool(immich_key())})

    @routes.add("POST", "/integrations/immich")    # {url, key}: tested before it's saved
    def post_immich(self, path, m):
        d = json_body(self)
        if d.get("forget"):
            _write_json("immich.json", {})
            _write_json("immich-secrets.json", {}, private=True)
            return self.send_json(200, {"ok": True})
        url = str(d.get("url") or "").strip().rstrip("/")
        key = str(d.get("key") or "").strip() or immich_key()
        if not re.match(r"https?://", url):
            return self.send_json(400, {"error": "Immich's address starts with http:// or https://"})
        try:
            ping = immich("GET", "/server/ping", url=url, key=key)
            immich("POST", "/search/metadata", {"size": 1}, url=url, key=key)
        except Exception as e:   # noqa: BLE001
            return self.send_json(400, {"error": str(e)[:300]})
        _write_json("immich.json", {"url": url})
        _write_json("immich-secrets.json", {"key": key}, private=True)
        return self.send_json(200, {"ok": True, "ping": ping})

    @routes.add("GET", R(r"/immich/asset/([0-9a-f-]{36})\.jpg"))   # for the screens (they pass ?key=)
    def get_asset(self, path, m):
        size = "fullsize" if "size=full" in (urlparse(self.path).query or "") else "preview"
        try:
            data, ctype = immich("GET", f"/assets/{m.group(1)}/thumbnail?size={size}", raw=True)
        except Exception as e:   # noqa: BLE001
            return self.send_json(502, {"error": str(e)[:200]})
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "private, max-age=3600")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


EXTRA_ROUTES.append(_immich_routes)
