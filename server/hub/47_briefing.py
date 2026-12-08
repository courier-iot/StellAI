# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- The morning briefing ------------------------------------------------------------------------------------
# At the time set (Settings → Morning briefing), Stella puts together: today's calendar (shared by the phone app),
# reminders due today, the weather for home (open-meteo.com, no account), headlines for your topics, how the server
# did overnight (health check warnings, failed builds, held alerts) — then says it on the avatar screens section by
# section ("skip", "repeat", "more on that", "stop" while she talks), saves it in the "Morning briefing" chat and
# tells the phones it's ready. Everything is gathered without the AI; the model only words it (a plain version is
# used if the model isn't available).
BRIEFING_SECTIONS = ["calendar", "reminders", "weather", "news", "server", "alerts"]   # later parts add more
BRIEFING_EXTRA = {}       # section id -> function() returning its facts (0.42: email)
CALENDAR_EXTRA = []       # functions() returning today's events [{title, start|all_day}] (0.42: CalDAV)
SECTION_TITLES = {"calendar": "Today's calendar", "reminders": "Reminders", "weather": "Weather", "news": "News",
                  "server": "Your server", "alerts": "While you slept"}
BRIEFING_CHAT = "briefing"
WEATHER_API = os.environ.get("STELLAI_WEATHER_API", "https://api.open-meteo.com/v1/forecast")
WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
       67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "showers",
       81: "showers", 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms",
       96: "thunderstorms with hail", 99: "thunderstorms with hail"}
BRIEFING = {"running": False, "last": None}


def briefing_settings():
    d = _read_json("briefing.json", {})
    order = [s for s in d.get("sections") or BRIEFING_SECTIONS if s in BRIEFING_SECTIONS]
    order += [s for s in BRIEFING_SECTIONS if s not in order and s not in (d.get("off") or [])]
    return {"enabled": bool(d.get("enabled", False)), "time": str(d.get("time") or "07:00"),
            "days": d.get("days") if d.get("days") in ("daily", "weekdays", "weekends") else "daily",
            "sections": order, "off": [s for s in d.get("off") or [] if s in BRIEFING_SECTIONS],
            "news_topics": str(d.get("news_topics") or "")[:200], "speak": bool(d.get("speak", True)),
            "room": str(d.get("room") or "")[:40], "last_run": int(d.get("last_run") or 0)}


def save_briefing_settings(data):
    cur = briefing_settings()
    was = (cur["enabled"], cur["time"])
    for k in ("enabled", "speak"):
        if k in data:
            cur[k] = bool(data[k])
    if "time" in data:
        v = str(data["time"]).strip()
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", v):
            raise ValueError("the time is like 07:00")
        cur["time"] = v.zfill(5)
    if data.get("days") in ("daily", "weekdays", "weekends"):
        cur["days"] = data["days"]
    if isinstance(data.get("sections"), list):
        cur["sections"] = [s for s in data["sections"] if s in BRIEFING_SECTIONS]
    if isinstance(data.get("off"), list):
        cur["off"] = [s for s in data["off"] if s in BRIEFING_SECTIONS]
    for k in ("news_topics", "room"):
        if k in data:
            cur[k] = str(data[k] or "").strip()
    if cur["enabled"] and (cur["enabled"], cur["time"]) != was:
        cur["last_run"] = _now_ms()      # from now on: turning it on at 9:00 doesn't fire today's 07:00 one
    _write_json("briefing.json", cur)
    return briefing_settings()


def briefing_next_run(now=None):
    b = briefing_settings()
    if not b["enabled"]:
        return None
    rep = {"daily": "daily", "weekdays": "weekdays"}.get(b["days"], "daily")
    nxt = job_next_run({"enabled": True, "repeat": rep, "time": b["time"], "last_run": b["last_run"]}, now)
    if b["days"] == "weekends":
        while nxt and time.localtime(nxt).tm_wday < 5:
            nxt = job_next_run({"enabled": True, "repeat": "daily", "time": b["time"], "last_run": int(nxt * 1000)})
    return nxt


# ---- home location (weather here, sunrise/sunset for routines) --------------------------------------------------
def home_place():
    d = _read_json("home.json", {})
    try:
        lat, lon = float(d.get("lat")), float(d.get("lon"))
    except (TypeError, ValueError):
        lat = lon = None
    return {"lat": lat, "lon": lon, "name": str(d.get("place") or ""), "units": "imperial" if d.get("units") == "imperial"
            else "metric"}


def weather_today():
    p = home_place()
    if p["lat"] is None:
        return ""
    imp = p["units"] == "imperial"
    q = urllib.parse.urlencode({"latitude": p["lat"], "longitude": p["lon"], "timezone": "auto", "forecast_days": 1,
                                "current": "temperature_2m,weather_code",
                                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                                "temperature_unit": "fahrenheit" if imp else "celsius",
                                "wind_speed_unit": "mph" if imp else "kmh"})
    with urllib.request.urlopen(urllib.request.Request(f"{WEATHER_API}?{q}", headers={"User-Agent": "StellAI"}),
                                timeout=20) as r:
        w = json.loads(r.read())
    unit = "°F" if imp else "°C"
    cur, day = w.get("current") or {}, w.get("daily") or {}
    first = lambda k: (day.get(k) or [None])[0]   # noqa: E731
    parts = []
    if cur.get("temperature_2m") is not None:
        parts.append(f"Now {round(cur['temperature_2m'])}{unit}, {WMO.get(cur.get('weather_code'), '')}".strip(", "))
    if first("temperature_2m_max") is not None:
        parts.append(f"high {round(first('temperature_2m_max'))}{unit}, low {round(first('temperature_2m_min'))}{unit}, "
                     f"{WMO.get(first('weather_code'), '')}")
    if first("precipitation_probability_max"):
        parts.append(f"{first('precipitation_probability_max')}% chance of rain or snow")
    return (p["name"] + ": " if p["name"] else "") + "; ".join(parts)


# ---- gathering -------------------------------------------------------------------------------------------------
def _calendar_today():
    d = _read_json("calendar-today.json", {})
    out = [e for e in d.get("events") or [] if isinstance(e, dict)][:20] if d.get("date") == time.strftime("%Y-%m-%d") \
        else []
    for more in CALENDAR_EXTRA:       # calendars on the server too (CalDAV), without doubling what the phone sent
        try:
            for e in more():
                if not any(str(x.get("title", "")).strip().lower() == str(e.get("title", "")).strip().lower() and
                           x.get("start") == e.get("start") for x in out):
                    out.append(e)
        except Exception as e:   # noqa: BLE001
            log(f"briefing: a calendar was skipped ({e})")
    return sorted(out, key=lambda e: ("" if e.get("all_day") else str(e.get("start", ""))))[:25]


def gather_briefing():
    """{section: facts} for today (no AI)."""
    b = briefing_settings()
    out = {}
    for sec in b["sections"]:
        if sec in b["off"]:
            continue
        try:
            if sec == "calendar":
                ev = _calendar_today()
                out[sec] = "\n".join(("all day: " if e.get("all_day") else f"{e.get('start', '')}: ") + str(e.get("title", ""))
                                     for e in ev) or ("Nothing on the calendar." if _read_json("calendar-today.json", {})
                                                      else "")
            elif sec == "reminders":
                end = time.mktime(time.localtime()[:3] + (23, 59, 59, 0, 0, -1)) * 1000
                due = [r for r in CHATS.reminders(0) if not r["done"] and r["due_at"] <= end]
                out[sec] = "\n".join(f"{time.strftime('%H:%M', time.localtime(r['due_at'] / 1000))}: {r['text']}"
                                     for r in due[:15])
            elif sec == "weather":
                out[sec] = weather_today()
            elif sec == "news" and b["news_topics"]:
                lines = []
                for topic in [t.strip() for t in b["news_topics"].split(",") if t.strip()][:3]:
                    res, _ = run_server_tool("web_search", {"query": f"{topic} news today", "count": 3})
                    for hit in (res.get("results") or [])[:3]:
                        lines.append(f"{topic}: {hit.get('title', '')}")
                out[sec] = "\n".join(lines)
            elif sec == "server":
                d = run_doctor()
                bad = [f"{c['name']}: {c['detail']}" for c in d.get("checks", []) if c.get("state") in ("warn", "fail")]
                fails = [m for m in monitors() if m["kind"] == "github_build" and (m.get("value") or {}).get("ok") is False]
                out[sec] = "\n".join(bad[:6] + [f"Last build failing: {m['target']}" for m in fails]) or \
                    "Everything's healthy."
            elif sec in BRIEFING_EXTRA:
                out[sec] = BRIEFING_EXTRA[sec]()
            elif sec == "alerts":
                held = quiet_take()
                out[sec] = "\n".join(f"{a['title']}" + (f" ({a['text']})" if a.get("text") else "") for a in held[:15])
        except Exception as e:   # noqa: BLE001 - one section failing doesn't stop the briefing
            log(f"briefing: {sec} skipped ({e})")
    return {k: v for k, v in out.items() if v}


BRIEF_PROMPT = ("You are {name}, giving the user their spoken morning briefing. For each section in the facts, write "
                "1-3 short, warm, natural spoken sentences (no lists, no markdown, numbers as words where natural). "
                "Only use the facts given. Reply with JSON: {\"sections\": [{\"id\": …, \"text\": …}]} in the same order, "
                "plus an opening greeting as id \"hello\" first.")
BRIEF_SCHEMA = {"type": "object", "properties": {"sections": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "string"}, "text": {"type": "string"}}, "required": ["id", "text"]}}},
    "required": ["sections"]}


def word_briefing(facts, name="Stella"):
    plain = [{"id": "hello", "title": "Good morning", "text": f"Good morning! Here's your briefing."}] + \
        [{"id": k, "title": SECTION_TITLES[k], "text": v.replace("\n", ". ")} for k, v in facts.items()]
    if not _llama_up():
        return plain
    try:
        raw = _model_once(LLAMA_URL, [{"role": "system", "content": BRIEF_PROMPT.replace("{name}", name)},
                                      {"role": "user", "content": json.dumps(facts)}], 900, schema=BRIEF_SCHEMA,
                          timeout=240)
        secs = json.loads(re.search(r"\{[\s\S]*\}", raw).group(0))["sections"]
        out = []
        for s in secs:
            sid = str(s.get("id") or "")
            if (sid == "hello" or sid in facts) and str(s.get("text") or "").strip():
                out.append({"id": sid, "title": SECTION_TITLES.get(sid, "Good morning"), "text": s["text"].strip()})
        return out if len(out) >= 2 else plain
    except (ValueError, KeyError, AttributeError, TypeError, urllib.error.URLError, OSError):
        return plain


def make_briefing(name="Stella", deliver=True):
    if BRIEFING["running"]:
        raise ValueError("a briefing is already being made")
    BRIEFING["running"] = True
    try:
        facts = gather_briefing()
        sections = word_briefing(facts, name)
        b = briefing_settings()
        item = {"ts": _now_ms(), "sections": sections}
        os.makedirs(_ext_path("briefings"), exist_ok=True)
        with open(os.path.join(_ext_path("briefings"), time.strftime("%Y-%m-%d") + ".json"), "w", encoding="utf-8") as f:
            json.dump(item, f)
        BRIEFING["last"] = item
        if deliver:
            text = "\n\n".join((f"**{s['title']}**\n" if s["id"] != "hello" else "") + s["text"] for s in sections)
            ts = _now_ms()
            CHATS.sync(0, [{"id": BRIEFING_CHAT, "title": "Morning briefing", "created_at": ts, "updated_at": ts}],
                       [{"id": str(uuid.uuid4()), "conv_id": BRIEFING_CHAT, "role": "assistant", "text": text,
                         "created_at": ts, "updated_at": ts, "deleted": False}])
            if b["speak"]:
                AVATAR_BUS.post({"state": "briefing", "sections": sections, "room": b["room"], "source": "briefing",
                                 "device": "server"})
            alert_add("Your morning briefing is ready", sections[0]["text"][:160] if sections else "", kind="briefing",
                      conv_id=BRIEFING_CHAT, urgent=True)
            timeline_add("briefing", "Morning briefing", ", ".join(s["title"] for s in sections[1:]), BRIEFING_CHAT,
                         why="scheduled" if deliver else "asked")
        return item
    finally:
        BRIEFING["running"] = False


@upkeep_every(30, "briefing")
def _briefing_tick(now):
    if not feature_on("briefing"):
        return
    nxt = briefing_next_run()
    if not nxt or nxt > now:
        return
    cur = _read_json("briefing.json", {})
    cur["last_run"] = _now_ms()
    _write_json("briefing.json", cur)
    if now - nxt > 3 * 3600:
        return            # missed by hours (the server was off): skip this one
    threading.Thread(target=lambda: _safe(make_briefing), daemon=True, name="briefing").start()


def tool_briefing(args):
    item = make_briefing(str(args.get("name") or "Stella"), deliver=bool(args.get("speak", True)))
    return {"sections": item["sections"]}, "Made the morning briefing"


SERVER_TOOLS["morning_briefing"] = (tool_briefing, _fn(
    "morning_briefing", "Make the morning briefing now (calendar, reminders, weather, news, the server, held alerts) "
                        "and say it on the avatar screens.",
    {"speak": _p("false to only return it", "boolean")}, []))
TOOL_GROUPS["briefing"] = ["morning_briefing"]
TOOL_TRIGGERS["briefing"] = re.compile(r"\bbriefing\b|what'?s (on )?(today|my day)|brief me", re.I)


def _briefing_routes(routes, cfg, chats):
    @routes.add("GET", "/briefing")
    def get_briefing(self, path, m):
        return self.send_json(200, {**briefing_settings(), "next_run": briefing_next_run(), "last": BRIEFING["last"],
                                    "home": home_place(), "quiet": quiet_status()})

    @routes.add("POST", "/briefing")   # settings {enabled, time, days, sections, off, news_topics, speak, room}
    def post_briefing(self, path, m):
        try:
            return self.send_json(200, save_briefing_settings(json.loads(self.read_body(20_000) or b"{}")))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/briefing/now")
    def post_briefing_now(self, path, m):
        try:
            d = json.loads(self.read_body(10_000) or b"{}")
            return self.send_json(200, make_briefing(str(d.get("name") or "Stella")))
        except ValueError as e:
            return self.send_json(409, {"error": str(e)})

    @routes.add("POST", "/briefing/calendar")   # from the phone: {"date": "2026-12-09", "events": [{title, start, end, all_day}]}
    def post_briefing_calendar(self, path, m):
        d = json.loads(self.read_body(100_000) or b"{}")
        ev = [{"title": str(e.get("title") or "")[:120], "start": str(e.get("start") or "")[:5],
               "end": str(e.get("end") or "")[:5], "all_day": bool(e.get("all_day"))}
              for e in d.get("events") or [] if isinstance(e, dict)][:30]
        _write_json("calendar-today.json", {"date": str(d.get("date") or time.strftime("%Y-%m-%d"))[:10], "events": ev})
        return self.send_json(200, {"ok": True, "events": len(ev)})

    @routes.add("POST", "/home/place")   # {lat, lon, place, units}
    def post_home_place(self, path, m):
        d = json.loads(self.read_body(10_000) or b"{}")
        try:
            lat, lon = float(d["lat"]), float(d["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            return self.send_json(400, {"error": "give latitude and longitude, e.g. 50.45 and -104.61"})
        _write_json("home.json", {"lat": lat, "lon": lon, "place": str(d.get("place") or "")[:60],
                                  "units": "imperial" if d.get("units") == "imperial" else "metric"})
        return self.send_json(200, home_place())


EXTRA_ROUTES.append(_briefing_routes)
