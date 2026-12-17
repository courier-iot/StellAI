# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Homelab programs (0.65, the first part of the rich accessibility update) --------------------------------------------
# Frigate (what the cameras saw, clips and recordings on the screens), Docker (through Portainer, or Docker's own API),
# Pi-hole / AdGuard Home (blocking, "block that site for an hour"), Grafana (a panel's numbers, charts on the screens,
# alerts) and Mealie (recipes on the kitchen screen, the meal plan, the shopping list).
#
# Each is optional, for whoever installs StellAI: a card in Settings → Integrations with the same Test and save. The ones
# that can change something have "What Stella may change": ask first (the default), look only, or without asking.
# "Find programs on my network" looks for the ones below and the older integrations on the home network's addresses.
# The setup's Custom screens (Linux) and the setup window (Windows) ask which of these you have; those cards come first.


def _since_when(text, default):
    """'last night', 'yesterday', 'today', '3 hours', '14:30' or 2026-12-15 08:00 → seconds since 1970 (the start of it)."""
    t = " ".join(str(text or "").lower().split())
    if not t:
        return default
    now = time.time()
    day = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    if t in ("now",):
        return now
    if t == "today":
        return day
    if t == "yesterday":
        return day - 86400
    if t in ("last night", "overnight", "tonight"):
        return day - 3 * 3600 if t != "tonight" else day + 18 * 3600
    m = re.fullmatch(r"(?:last |past )?(\d+(?:\.\d+)?)?\s*(minute|min|hour|hr|h|day|week)s?(?: ago)?", t)
    if m:
        return now - float(m.group(1) or 1) * {"m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)[0]]
    m = re.fullmatch(r"(?:(yesterday|today) )?(?:at )?(\d{1,2}):(\d{2})", t)
    if m:
        s = day + int(m.group(2)) * 3600 + int(m.group(3)) * 60
        return s - 86400 if m.group(1) == "yesterday" or (not m.group(1) and s > now) else s
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%dt%H:%M", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(t, f))
        except ValueError:
            pass
    raise ValueError("a time like: last night, yesterday, 3 hours, 14:30, 2026-12-15 08:00")


def _day_clock(ts):
    return time.strftime("%a %H:%M", time.localtime(float(ts)))


# ---- Frigate -------------------------------------------------------------------------------------------------------------------
def frigate_get(path, conf=None, raw=False, timeout=30):
    c = conf or svc_need("frigate")
    return svc_http("GET", c["url"] + "/api" + path, raw=raw, timeout=timeout)


def frigate_cameras(conf=None):
    return sorted(((frigate_get("/config", conf) or {}).get("cameras") or {}).keys())


def frigate_events(after, before=None, camera="", label="", limit=60):
    q = {"after": int(after), "limit": limit, "include_thumbnails": 0}
    if before:
        q["before"] = int(before)
    if camera:
        q["cameras"] = _frigate_camera(camera)
    if label:
        q["labels"] = label.lower()
    out = []
    for e in frigate_get("/events?" + urllib.parse.urlencode(q)) or []:
        score = (e.get("data") or {}).get("top_score") or e.get("top_score")
        out.append({"id": e.get("id"), "camera": e.get("camera"), "what": e.get("label"), "who": e.get("sub_label") or "",
                    "at": _day_clock(e.get("start_time") or 0), "start": e.get("start_time"),
                    "seconds": round((e.get("end_time") or time.time()) - (e.get("start_time") or 0)),
                    "zones": e.get("zones") or [], "sure": round(100 * score) if score else None,
                    "clip": bool(e.get("has_clip")), "picture": bool(e.get("has_snapshot"))})
    return out


def _frigate_camera(want):
    cams = frigate_cameras()
    w = re.sub(r"[^a-z0-9]+", "", str(want).lower())
    hit = next((c for c in cams if re.sub(r"[^a-z0-9]+", "", c.lower()) == w), None) or \
        next((c for c in cams if w and w in re.sub(r"[^a-z0-9]+", "", c.lower())), None)
    if not hit:
        raise ValueError("which camera? " + ", ".join(cams))
    return hit


def tool_security_cameras(args):
    action = str(args.get("action") or "events").lower()
    svc_need("frigate")
    cam, what = str(args.get("camera") or ""), str(args.get("what") or "")
    if action == "status":
        st = frigate_get("/stats") or {}
        cams = {k: {"fps": v.get("camera_fps"), "working": bool(v.get("camera_fps"))} for k, v in (st.get("cameras") or {}).items()}
        disk = (((st.get("service") or {}).get("storage") or {}).get("/media/frigate/recordings") or {})
        down = [k for k, v in cams.items() if not v["working"]]
        return {"version": (st.get("service") or {}).get("version"), "cameras": cams,
                "recordings_gb": round((disk.get("used") or 0) / 1024, 1), "disk_gb": round((disk.get("total") or 0) / 1024, 1)}, \
            ("Not sending a picture: " + ", ".join(down)) if down else f"All {len(cams)} cameras are working"
    if action in ("events", "show"):
        after = _since_when(args.get("since"), time.time() - 86400)
        before = _since_when(args.get("until"), None) if args.get("until") else (after + 12 * 3600 if str(args.get("since") or "").lower() in (
            "last night", "overnight") else after + 86400 if str(args.get("since") or "").lower() == "yesterday" else None)
        if action == "show" and args.get("id"):
            ev = frigate_get("/events/" + urllib.parse.quote(str(args["id"]), safe="")) or {}
            evs = [{"id": ev.get("id"), "camera": ev.get("camera"), "what": ev.get("label"), "at": _day_clock(ev.get("start_time") or 0),
                    "clip": bool(ev.get("has_clip")), "picture": bool(ev.get("has_snapshot"))}]
        else:
            evs = frigate_events(after, before, cam, what)
        if action == "events":
            counts = {}
            for e in evs:
                counts.setdefault(e["camera"], {}).setdefault(e["what"], 0)
                counts[e["camera"]][e["what"]] += 1
            summary = "; ".join(f"{c}: " + ", ".join(f"{n} {w}" for w, n in d.items()) for c, d in counts.items())
            return {"from": _day_clock(after), "to": _day_clock(before or time.time()), "counts": counts, "events": evs[:25],
                    "more": max(0, len(evs) - 25)}, summary or "Nothing was seen"
        clips = [e for e in evs if e["clip"]]
        room = args.get("room") or ""
        if clips:
            items = [{"src": f"/frigate/clip/{e['id']}.mp4", "title": f"{e['camera']} · {e['what']} · {e['at']}", "kind": "video"} for e in clips[:20]]
            show_on_screen({"what": "media", "items": items, "room": room, "title": items[0]["title"] if len(items) == 1 else "Cameras"})
            return {"showing": len(items), "first": items[0]["title"]}, f"Showing {len(items)} clip(s): {items[0]['title']}"
        pics = [e for e in evs if e["picture"]]
        if pics:
            show_on_screen({"what": "slideshow", "images": [f"/frigate/snapshot/{e['id']}.jpg" for e in pics[:30]], "room": room, "title": "Cameras"})
            return {"showing": len(pics)}, f"Showing {len(pics)} picture(s); there are no clips"
        raise ValueError("there's no clip or picture for that")
    if action == "recording":
        if not cam:
            raise ValueError("which camera? " + ", ".join(frigate_cameras()))
        cam = _frigate_camera(cam)
        a = int(_since_when(args.get("since"), time.time() - 300))
        b = int(min(time.time(), _since_when(args.get("until"), None) if args.get("until") else a + 300))
        if not 1 <= b - a <= 3600:
            raise ValueError("a recording can be up to an hour long: give since and until")
        title = f"{cam} · {_day_clock(a)}"
        show_on_screen({"what": "media", "items": [{"src": f"/frigate/recording/{cam}/{a}-{b}.mp4", "title": title, "kind": "video"}],
                        "room": args.get("room") or "", "title": title})
        return {"showing": title, "minutes": round((b - a) / 60, 1)}, f"Showing {title}"
    raise ValueError("action: events, show, recording, status")


service("frigate", "Frigate (security cameras)", "Ask what the cameras saw (\"what happened on the driveway last night?\") and see "
        "the clips and recordings on a screen. Live pictures are set up in Settings → Home → Cameras.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:5000"}],
        lambda c: {"cameras": len(frigate_cameras(c))}, "docs/integrations.md#frigate")
_svc_filter("frigate", "security_cameras")
OWNER_ONLY.add("security_cameras")
SERVER_TOOLS["security_cameras"] = (tool_security_cameras, _fn(
    "security_cameras", "What the security cameras (Frigate) saw: action=events (people, cars, animals… with times; since, until, camera, "
                        "what), show (the clips of those events, or of one id, on a screen: room), recording (camera + since/until: "
                        "any recorded time, on a screen), status (are the cameras working). For a live look use look_at_camera.",
    {"action": _p("events | show | recording | status"), "camera": _p("Which camera (optional)"),
     "what": _p("person, car, dog, cat, package… (optional)"), "since": _p("last night | yesterday | today | 3 hours | 14:30 | 2026-12-15 08:00"),
     "until": _p("The end (optional)"), "id": _p("For show: one event's id"), "room": _p("Which room's screen")}, ["action"]))
TOOL_GROUPS["security_cameras"] = ["security_cameras"]
TOOL_TRIGGERS["security_cameras"] = re.compile(r"\b(cameras?|driveway|front door|back ?yard|porch|last night|overnight|who (was|came)|"
                                               r"anyone (at|come|been)|footage|recordings?|clips?|frigate|security|delivery|package)\b", re.I)


# ---- Docker: through Portainer, or Docker's own API ------------------------------------------------------------------------------
DOCKER_CHANGES = {"start", "stop", "restart"}


def _docker_call(c, method, path, env=None, raw=False):
    if c.get("kind") == "Docker API":
        return svc_http(method, c["url"] + path, raw=raw, cert=c.get("cert", ""))
    return svc_http(method, f"{c['url']}/api/endpoints/{env}/docker{path}", headers={"X-API-Key": c.get("key", "")}, raw=raw,
                    cert=c.get("cert", ""))


def _docker_test(c):
    """Portainer makes its own certificate on port 9443. Checks aren't switched off for it: the one it shows now is
    remembered, and from then on only that one is accepted."""
    c = {k: v for k, v in c.items() if k != "cert"}
    keep = {}
    if c["url"].startswith("https://"):
        import ssl as _s
        u = urlparse(c["url"])
        try:
            with socket.create_connection((u.hostname, u.port or 443), timeout=8) as raw, \
                    _s.create_default_context().wrap_socket(raw, server_hostname=u.hostname):
                pass
        except _s.SSLCertVerificationError:
            keep["cert"] = c["cert"] = _s.get_server_certificate((u.hostname, u.port or 443), timeout=8)
        except OSError as e:
            raise RuntimeError(f"can't reach {u.netloc} ({e})")
    n = len([r for r in docker_containers(c) if r["_id"]])
    return {"containers": n, "_keep": keep}


def docker_hosts(c):
    if c.get("kind") == "Docker API":
        return [{"id": 0, "name": (_docker_call(c, "GET", "/info") or {}).get("Name", "Docker")}]
    return [{"id": e.get("Id"), "name": e.get("Name")} for e in svc_http("GET", c["url"] + "/api/endpoints", headers={"X-API-Key": c.get("key", "")},
                                                                           cert=c.get("cert", "")) or []
            if e.get("Type") in (1, 2, 4)]                     # Docker hosts (not Kubernetes)


def docker_containers(conf=None):
    c = conf or svc_need("docker")
    out = []
    for host in docker_hosts(c):
        try:
            rows = _docker_call(c, "GET", "/containers/json?all=1", host["id"]) or []
        except RuntimeError as e:
            out.append({"name": f"({host['name']})", "host": host["name"], "state": "unreachable", "status": str(e)[:120], "_env": host["id"], "_id": ""})
            continue
        for x in rows:
            out.append({"name": (x.get("Names") or ["?"])[0].lstrip("/"), "host": host["name"], "image": x.get("Image", ""),
                        "state": x.get("State", ""), "status": x.get("Status", ""), "_env": host["id"], "_id": x.get("Id", ""),
                        "stack": (x.get("Labels") or {}).get("com.docker.compose.project", "")})
    return sorted(out, key=lambda x: (x["state"] == "running", x["name"].lower()))


def _docker_find(want):
    rows = [r for r in docker_containers() if r["_id"]]
    w = str(want or "").strip().lower()
    hit = [r for r in rows if r["name"].lower() == w] or [r for r in rows if w and w in r["name"].lower()]
    if len(hit) != 1:
        raise ValueError(("which one? " + ", ".join(r["name"] for r in (hit or rows)[:40])) if rows else "there are no containers")
    return hit[0]


def docker_logs(r, lines=60):
    raw, _ = _docker_call(svc_need("docker"), "GET", f"/containers/{r['_id']}/logs?stdout=1&stderr=1&tail={max(5, min(400, lines))}", r["_env"], raw=True)
    out, i = b"", 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1:i + 4] == b"\0\0\0":      # Docker's frames: 1 type byte, 3 zeros, length
        n = int.from_bytes(raw[i + 4:i + 8], "big")
        out += raw[i + 8:i + 8 + n]
        i += 8 + n
    return re.sub(r"\x1b\[[0-9;]*m", "", (out or raw).decode("utf-8", "replace"))[-8000:]


def tool_docker(args):
    action = str(args.get("action") or "list").lower()
    if action == "list":
        rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in docker_containers()]
        bad = [r["name"] for r in rows if r["state"] != "running" or "unhealthy" in r["status"]]
        return {"containers": rows[:120], "running": sum(r["state"] == "running" for r in rows), "not_running_or_unhealthy": bad}, \
            f"{len(rows)} containers" + (f"; look at: {', '.join(bad[:8])}" if bad else ", all running")
    r = _docker_find(args.get("container"))
    if action == "logs":
        return {"container": r["name"], "state": r["status"], "log": docker_logs(r, int(args.get("lines") or 60))}, f"Read {r['name']}'s log"
    if action in DOCKER_CHANGES:
        svc_may_change("docker")
        if action != "start" and _docker_is_me(r):
            raise RuntimeError(f"{r['name']} is where I'm running; do that from Portainer")
        _docker_call(svc_need("docker"), "POST", f"/containers/{r['_id']}/{action}", r["_env"])
        timeline_add("docker", f"{action.capitalize()} {r['name']}", r["host"])
        return {"container": r["name"], "did": action}, f"{action.capitalize()}ed {r['name']}".replace("Stoped", "Stopped")
    raise ValueError("action: list, logs, start, stop, restart")


def _docker_is_me(r):
    try:
        return r["_id"].startswith(socket.gethostname()) and len(socket.gethostname()) >= 12       # a container's host name is its id
    except OSError:
        return False


service("docker", "Docker (Portainer)", "Stella sees which containers are running or unhealthy, reads their logs, and starts, stops or "
        "restarts one. Portainer is the safer choice: Docker's own API has no password.",
        [{"name": "url", "label": "Address", "placeholder": "https://192.168.1.10:9443 or http://192.168.1.10:2375"},
         {"name": "kind", "label": "Which one", "options": ["Portainer", "Docker API"]},
         {"name": "key", "label": "Portainer access token (My account → Access tokens)", "secret": True, "optional": True}, LEVEL_FIELD],
        _docker_test, "docs/integrations.md#docker-and-portainer")
_svc_filter("docker", "docker")
OWNER_ONLY.add("docker")
CHANGING_TOOLS.add("docker")
OUTSIDE_TOOLS.add("docker")                    # a container's log can hold anyone's text
svc_changes("docker", "docker", DOCKER_CHANGES)
SERVER_TOOLS["docker"] = (tool_docker, _fn(
    "docker", "The user's Docker containers: action=list (which run, stopped or unhealthy), logs (container, lines), start, stop, restart (container; "
              "the user is asked first unless they turned that off).",
    {"action": _p("list | logs | start | stop | restart"), "container": _p("Its name"), "lines": _p("For logs: how many", "integer")}, ["action"]))
TOOL_GROUPS["docker"] = ["docker"]
TOOL_TRIGGERS["docker"] = re.compile(r"\b(docker|containers?|portainer|compose|stack|restart (the )?\w+|logs? (of|for|from))\b", re.I)


# ---- Pi-hole and AdGuard Home --------------------------------------------------------------------------------------------------------
DNS_CHANGES = {"pause", "resume", "block", "unblock"}
PIHOLE = {"sid": "", "for": "", "until": 0, "lock": threading.Lock()}


def _pihole(c, method, path, body=None):
    """Pi-hole 6: a password becomes a session; one is kept and used again (Pi-hole allows only a few at a time)."""
    mark = _key_hash(c["url"] + "\0" + c.get("password", ""))
    with PIHOLE["lock"]:
        for attempt in (0, 1):
            if c.get("password") and (PIHOLE["for"] != mark or time.time() > PIHOLE["until"]):
                s = (svc_http("POST", c["url"] + "/api/auth", body={"password": c["password"]}) or {}).get("session") or {}
                if not s.get("valid"):
                    raise RuntimeError("Pi-hole refused the password (an app password works with two-factor sign-in)")
                PIHOLE.update({"sid": s.get("sid") or "", "for": mark, "until": time.time() + max(30, int(s.get("validity") or 300) - 20)})
            try:
                out = svc_http(method, c["url"] + "/api" + path, body=body,
                               headers={"X-FTL-SID": PIHOLE["sid"]} if c.get("password") and PIHOLE["sid"] else None)
                PIHOLE["until"] = max(PIHOLE["until"], time.time() + 200)
                return out
            except RuntimeError as e:
                if attempt or "refused the key" not in str(e):
                    raise
                PIHOLE["until"] = 0                  # the session ended early: sign in once more


def _adguard(c, method, path, body=None):
    return svc_http(method, c["url"] + "/control" + path, body=body, auth=(c.get("user", ""), c.get("password", "")))


def _dns_domain(text):
    d = str(text or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0].strip(".")
    d = d[4:] if d.startswith("www.") else d
    if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", d):
        raise ValueError("which site? Its name, like example.com")
    return d


def dns_status(conf=None):
    c = conf or svc_need("dns")
    if c.get("kind") == "AdGuard Home":
        st, n = _adguard(c, "GET", "/status") or {}, _adguard(c, "GET", "/stats") or {}
        total, blocked = n.get("num_dns_queries") or 0, n.get("num_blocked_filtering") or 0
        return {"blocking": bool(st.get("protection_enabled")), "back_in_s": round((st.get("protection_disabled_duration") or 0) / 1000) or None,
                "queries": total, "blocked": blocked, "percent": round(100 * blocked / total, 1) if total else 0,
                "top_blocked": [next(iter(x.items())) for x in (n.get("top_blocked_domains") or [])[:8]]}
    b, s = _pihole(c, "GET", "/dns/blocking") or {}, (_pihole(c, "GET", "/stats/summary") or {}).get("queries") or {}
    top = (_pihole(c, "GET", "/stats/top_domains?blocked=true&count=8") or {}).get("domains") or []
    return {"blocking": b.get("blocking") == "enabled", "back_in_s": round(b["timer"]) if b.get("timer") else None, "queries": s.get("total") or 0,
            "blocked": s.get("blocked") or 0, "percent": round(s.get("percent_blocked") or 0, 1),
            "top_blocked": [(x.get("domain"), x.get("count")) for x in top]}


def dns_pause(minutes):
    c = svc_need("dns")
    if c.get("kind") == "AdGuard Home":
        _adguard(c, "POST", "/protection", {"enabled": minutes == 0, "duration": int(minutes * 60000)})
    else:
        _pihole(c, "POST", "/dns/blocking", {"blocking": minutes == 0, "timer": int(minutes * 60) if minutes else None})


def _pihole_rule(domain):
    return r"(\.|^)" + re.escape(domain).replace(r"\-", "-") + "$"        # the site and everything under it


def dns_block(domain, on):
    c = svc_need("dns")
    if c.get("kind") == "AdGuard Home":
        rules = list((_adguard(c, "GET", "/filtering/status") or {}).get("user_rules") or [])
        rule = f"||{domain}^"
        new = [r for r in rules if r.strip() != rule] + ([rule] if on else [])
        if new != rules:
            _adguard(c, "POST", "/filtering/set_rules", {"rules": new})
        return rule in rules
    rule = _pihole_rule(domain)
    have = any(d.get("domain") == rule for d in (_pihole(c, "GET", "/domains/deny/regex") or {}).get("domains") or [])
    if on and not have:
        _pihole(c, "POST", "/domains/deny/regex", {"domain": rule, "comment": "Blocked by Stella"})
    elif have and not on:
        _pihole(c, "DELETE", "/domains/deny/regex/" + urllib.parse.quote(rule, safe=""))
    return have


def _dns_timer(domain, until):
    t = {k: v for k, v in _read_json("dns-timers.json", {}).items() if k != domain}
    if until:
        t[domain] = until
    _write_json("dns-timers.json", t)


@upkeep_every(20, "dns timers")
def _dns_timers(now):
    for domain, until in list(_read_json("dns-timers.json", {}).items()):
        if now >= float(until) and svc_ready("dns"):
            dns_block(domain, False)             # a failure keeps the timer, so it's tried again
            _dns_timer(domain, 0)
            timeline_add("dns", f"{domain} is allowed again", "the time ran out")


def tool_network_blocking(args):
    action = str(args.get("action") or "status").lower()
    svc_need("dns")
    if action == "status":
        s = dns_status()
        timers = {k: _day_clock(v) for k, v in _read_json("dns-timers.json", {}).items()}
        return {**s, "blocked_until": timers}, f"Blocking is {'on' if s['blocking'] else 'off'}; {s['blocked']} of {s['queries']} requests blocked ({s['percent']}%)"
    if action not in DNS_CHANGES:
        raise ValueError("action: status, pause, resume, block, unblock")
    svc_may_change("dns")
    try:
        minutes = float(args.get("minutes") or 0)
    except (TypeError, ValueError):
        raise ValueError("minutes: a number")
    if action == "pause":
        minutes = max(1, min(1440, minutes or 5))        # never off for good by accident
        dns_pause(minutes)
        timeline_add("dns", f"Paused ad blocking for {minutes:g} min", "")
        return {"paused_minutes": minutes}, f"Paused blocking for {minutes:g} min; it comes back by itself"
    if action == "resume":
        dns_pause(0)
        return {"blocking": True}, "Blocking is on again"
    d = _dns_domain(args.get("site"))
    had = dns_block(d, action == "block")
    if action == "block":
        if minutes and not had:
            _dns_timer(d, time.time() + min(minutes, 43200) * 60)
        elif not minutes:
            _dns_timer(d, 0)
        timeline_add("dns", f"Blocked {d}" + (f" for {minutes:g} min" if minutes else ""), "")
        return {"blocked": d, "minutes": minutes or None, "was_already": had}, f"Blocked {d}" + (f" for {minutes:g} min" if minutes else "") + \
            ". Devices that already looked it up may reach it for a few more minutes"
    _dns_timer(d, 0)
    timeline_add("dns", f"Allowed {d} again", "")
    return {"allowed": d, "was_blocked": had}, f"{d} is allowed again" if had else f"{d} wasn't blocked by name (an ad list may still block it)"


service("dns", "Pi-hole or AdGuard Home", "Ad blocking for the whole house: what's blocked, a pause that ends by itself, and \"block that site for an hour\".",
        [{"name": "url", "label": "Address (Pi-hole: without /admin)", "placeholder": "http://192.168.1.2"},
         {"name": "kind", "label": "Which one", "options": ["Pi-hole", "AdGuard Home"]},
         {"name": "user", "label": "User name (AdGuard Home only)", "optional": True},
         {"name": "password", "label": "Password (Pi-hole 6: an app password works too)", "secret": True, "optional": True}, LEVEL_FIELD],
        lambda c: {"blocking": dns_status(c)["blocking"]}, "docs/integrations.md#pi-hole-and-adguard-home")
_svc_filter("dns", "network_blocking")
OWNER_ONLY.add("network_blocking")
CHANGING_TOOLS.add("network_blocking")
svc_changes("dns", "network_blocking", DNS_CHANGES)
SERVER_TOOLS["network_blocking"] = (tool_network_blocking, _fn(
    "network_blocking", "Ad and site blocking for the whole home network (Pi-hole or AdGuard Home): action=status, pause (minutes; comes back by itself), "
                        "resume, block (site, and minutes to block it only for a while), unblock (site).",
    {"action": _p("status | pause | resume | block | unblock"), "site": _p("For block and unblock: like example.com"),
     "minutes": _p("How long", "number")}, ["action"]))
TOOL_GROUPS["network_blocking"] = ["network_blocking"]
TOOL_TRIGGERS["network_blocking"] = re.compile(r"\b(pi-?hole|adguard|ad ?block\w*|block(ed|ing)?|unblock|ads?|dns)\b", re.I)


# ---- Grafana --------------------------------------------------------------------------------------------------------------------------------
GRAFANA = {"alerts": None}


def grafana(c, method, path, body=None):
    return svc_http(method, c["url"] + path, body=body, headers={"Authorization": "Bearer " + c["token"]}, timeout=45)


def grafana_panels(dash):
    out = []
    for p in dash.get("panels") or []:
        out += grafana_panels(p) if p.get("type") == "row" and p.get("panels") else [p] if p.get("type") not in ("row", "text") else []
    return out


def _grafana_find(c, dashboard, panel):
    q = urllib.parse.urlencode({"type": "dash-db", "query": dashboard or "", "limit": 40})
    found = grafana(c, "GET", "/api/search?" + q) or []
    if not found and dashboard:
        found = [d for d in grafana(c, "GET", "/api/search?type=dash-db&limit=500") or [] if any(w in d.get("title", "").lower() for w in dashboard.lower().split())]
    if not found:
        raise ValueError("no dashboard like that")
    want, seen = str(panel or "").lower(), []
    for d in found[:12]:
        dash = (grafana(c, "GET", f"/api/dashboards/uid/{d['uid']}") or {}).get("dashboard") or {}
        panels = grafana_panels(dash)
        seen += [f"{dash.get('title')}: {p.get('title')}" for p in panels if p.get("title")]
        hit = next((p for p in panels if (p.get("title") or "").lower() == want), None) or \
            next((p for p in panels if want and want in (p.get("title") or "").lower()), None) or (panels[0] if not want and len(panels) == 1 else None)
        if hit:
            return dash, hit
    raise ValueError("which panel? " + "; ".join(seen[:40]))


def _grafana_vars(dash, value):
    """Puts the dashboard's chosen variables into a panel's queries ($server, ${server}, [[server]])."""
    text = json.dumps(value)
    for v in (dash.get("templating") or {}).get("list") or []:
        cur = (v.get("current") or {}).get("value")
        cur = cur if isinstance(cur, list) else [cur]
        if not cur or cur[0] is None:
            continue
        if v.get("type") == "datasource":
            new = str(cur[0])
        else:
            new = (v.get("allValue") or ".*") if "$__all" in cur else "|".join(str(x) for x in cur)
        esc_ = json.dumps(new)[1:-1]
        n = re.escape(str(v.get("name")))
        text = re.sub(r"\$\{" + n + r"(:[\w]+)?\}|\[\[" + n + r"\]\]|\$" + n + r"\b", lambda m, e=esc_: e, text)
    return json.loads(text)


def grafana_numbers(c, dash, panel, since, points=48):
    ds = panel.get("datasource")
    queries = []
    for t in panel.get("targets") or []:
        if t.get("hide"):
            continue
        queries.append({"refId": "A", **t, "datasource": t.get("datasource") or ds, "intervalMs": max(1000, int((time.time() - since) * 1000 / points)),
                        "maxDataPoints": points})
    if not queries:
        raise ValueError("that panel has no query of its own (it shows another panel's data)")
    queries = _grafana_vars(dash, queries)
    r = grafana(c, "POST", "/api/ds/query", {"queries": queries, "from": str(int(since * 1000)), "to": str(int(time.time() * 1000))}) or {}
    unit = (((panel.get("fieldConfig") or {}).get("defaults") or {}).get("unit")) or ""
    times, series = [], []
    for ref, res in (r.get("results") or {}).items():
        if res.get("error"):
            raise RuntimeError("the data source said: " + str(res["error"])[:200])
        for fr in res.get("frames") or []:
            fields, vals = (fr.get("schema") or {}).get("fields") or [], (fr.get("data") or {}).get("values") or []
            ti = next((i for i, f in enumerate(fields) if f.get("type") == "time"), None)
            for i, f in enumerate(fields):
                if f.get("type") != "number" or i >= len(vals):
                    continue
                labels = f.get("labels") or {}
                name = (f.get("config") or {}).get("displayNameFromDS") or (fr.get("schema") or {}).get("name") or \
                    ", ".join(f"{v}" for v in labels.values()) or f.get("name") or ref
                nums = [(vals[ti][k] if ti is not None else k, float(v)) for k, v in enumerate(vals[i]) if v is not None]
                if nums:
                    series.append({"name": str(name)[:80], "points": nums})
                    if ti is not None and len(nums) > len(times):
                        times = [t for t, _ in nums]
    if not series:
        raise RuntimeError("that panel has no data for this time")
    return {"unit": unit, "times": times, "series": series}


def grafana_alerts(c):
    out = []
    for a in grafana(c, "GET", "/api/alertmanager/grafana/api/v2/alerts?active=true&silenced=false&inhibited=false") or []:
        lab, ann = a.get("labels") or {}, a.get("annotations") or {}
        out.append({"id": a.get("fingerprint"), "name": lab.get("alertname", "?"), "about": ann.get("summary") or ann.get("description") or
                    ", ".join(f"{k}={v}" for k, v in lab.items() if k not in ("alertname", "grafana_folder") and not k.startswith("__"))[:200],
                    "since": str(a.get("startsAt") or "")[:16]})
    return out


def tool_graphs(args):
    action = str(args.get("action") or "panel").lower()
    c = svc_need("grafana")
    if action == "dashboards":
        q = urllib.parse.urlencode({"type": "dash-db", "query": str(args.get("dashboard") or ""), "limit": 60})
        return {"dashboards": [d.get("title") for d in grafana(c, "GET", "/api/search?" + q) or []]}, "Listed the dashboards"
    if action == "panels":
        dash = _grafana_dash(c, args.get("dashboard"))
        return {"dashboard": dash.get("title"), "panels": [p.get("title") for p in grafana_panels(dash) if p.get("title")]}, f"Panels of {dash.get('title')}"
    if action == "alerts":
        a = grafana_alerts(c)
        return {"alerts": a}, ("Firing: " + ", ".join(x["name"] for x in a)) if a else "No alerts are firing"
    if action in ("panel", "show"):
        dash, p = _grafana_find(c, str(args.get("dashboard") or ""), args.get("panel"))
        since = _since_when(args.get("since"), time.time() - 6 * 3600)
        d = grafana_numbers(c, dash, p, since)
        rows = [{"name": s["name"], "now": round(s["points"][-1][1], 3), "lowest": round(min(v for _, v in s["points"]), 3),
                 "highest": round(max(v for _, v in s["points"]), 3), "average": round(sum(v for _, v in s["points"]) / len(s["points"]), 3)}
                for s in d["series"][:20]]
        title = f"{dash.get('title')}: {p.get('title')}"
        if action == "show":
            long = time.time() - since > 36 * 3600
            labels = [time.strftime("%a %H:%M" if long else "%H:%M", time.localtime(t / 1000)) for t in d["times"]][-60:]
            show_on_screen({"what": "chart", "chart_type": "line" if len(d["times"]) > 2 else "bar", "labels": labels, "title": title, "unit": "",
                            "series": [{"name": s["name"][:40], "values": [v for _, v in s["points"]][-60:]} for s in d["series"][:6]],
                            "room": args.get("room") or "", "seconds": int(args.get("seconds") or 600)})
        return {"panel": title, "unit": d["unit"], "since": _day_clock(since), "series": rows}, \
            ("Showing " if action == "show" else "Read ") + title
    raise ValueError("action: panel, show, dashboards, panels, alerts")


def _grafana_dash(c, want):
    found = grafana(c, "GET", "/api/search?" + urllib.parse.urlencode({"type": "dash-db", "query": str(want or ""), "limit": 5})) or []
    if not found:
        raise ValueError("no dashboard like that (action=dashboards lists them)")
    return (grafana(c, "GET", f"/api/dashboards/uid/{found[0]['uid']}") or {}).get("dashboard") or {}


@upkeep_every(60, "grafana alerts")
def _grafana_watch(now):
    if not svc_ready("grafana"):
        return
    try:
        cur = {a["id"]: a for a in grafana_alerts(svc_conf("grafana"))}
    except Exception as e:   # noqa: BLE001
        log(f"grafana: {e}")
        return
    before, GRAFANA["alerts"] = GRAFANA["alerts"], cur
    if before is None:
        return                               # the first look only sets the start
    for k, a in cur.items():
        if k not in before:
            emit_event("monitor", a["name"], "firing", a["about"])
            alert_add(f"Grafana: {a['name']}", a["about"], kind="monitor", urgent=True)
    for k, a in before.items():
        if k not in cur:
            emit_event("monitor", a["name"], "resolved", "")
            alert_add(f"Grafana: {a['name']} is over", "", kind="monitor")


service("grafana", "Grafana", "Ask for the numbers on your dashboards (\"how warm was the server today?\"), put a panel's chart on a screen, and hear when an alert fires.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:3000"},
         {"name": "token", "label": "Service account token (Administration → Service accounts; the Viewer role is enough)", "secret": True}],
        lambda c: {"dashboards": len(grafana(c, "GET", "/api/search?type=dash-db&limit=500") or [])}, "docs/integrations.md#grafana")
_svc_filter("grafana", "graphs")
OWNER_ONLY.add("graphs")
SERVER_TOOLS["graphs"] = (tool_graphs, _fn(
    "graphs", "The user's Grafana dashboards: action=panel (a panel's numbers: now, lowest, highest, average; panel = words from its title, dashboard optional, "
              "since), show (its chart on a screen: room), dashboards, panels (of one dashboard), alerts (what's firing).",
    {"action": _p("panel | show | dashboards | panels | alerts"), "dashboard": _p("Words from the dashboard's title"), "panel": _p("Words from the panel's title"),
     "since": _p("How far back: 6 hours (default), today, 2 days…"), "room": _p("Which room's screen"), "seconds": _p("For show: how long", "integer")}, ["action"]))
TOOL_GROUPS["graphs"] = ["graphs"]
TOOL_TRIGGERS["graphs"] = re.compile(r"\b(grafana|dashboards?|panel|metrics?|graphs?|cpu|memory usage|disk (usage|space)|temperature of the|server (load|temp\w*)|"
                                     r"alerts? (firing|active)|prometheus|influx)\b", re.I)


# ---- Mealie -----------------------------------------------------------------------------------------------------------------------------------
MEALIE_CHANGES = {"add_to_shopping", "import", "plan_meal"}


def mealie(c, method, path, body=None, raw=False):
    return svc_http(method, c["url"] + "/api" + path, body=body, raw=raw, headers={"Authorization": "Bearer " + c["token"]}, timeout=60)


def _mealie_house(c, method, path, body=None):
    """Mealie 2 and later keep plans and lists under /households, Mealie 1 under /groups."""
    try:
        return mealie(c, method, "/households" + path, body)
    except RuntimeError as e:
        if " said 404" not in str(e):
            raise
        return mealie(c, method, "/groups" + path, body)


def _mealie_find(c, want):
    w = str(want or "").strip()
    if not w:
        raise ValueError("which recipe?")
    if re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", w):
        try:
            return mealie(c, "GET", "/recipes/" + w)
        except RuntimeError:
            pass
    items = (mealie(c, "GET", "/recipes?" + urllib.parse.urlencode({"search": w, "perPage": 10})) or {}).get("items") or []
    hit = next((r for r in items if r["name"].lower() == w.lower()), None) or (items[0] if items else None)
    if not hit:
        raise ValueError(f"no recipe like “{w}”")
    return mealie(c, "GET", "/recipes/" + hit["slug"])


def _mealie_line(i):
    if i.get("display"):
        return str(i["display"])
    q = i.get("quantity") or 0
    return " ".join(str(x) for x in (f"{q:g}" if q else "", (i.get("unit") or {}).get("name") or "", (i.get("food") or {}).get("name") or "", i.get("note") or "") if x)


def mealie_text(r):
    lines = [f"{r.get('recipeYield') or ''}" + (f" · {r['totalTime']}" if r.get("totalTime") else "")]
    lines = [x for x in lines if x.strip(" ·")]
    lines.append("\n## Ingredients")
    for i in r.get("recipeIngredient") or []:
        if i.get("title"):
            lines.append(f"\n**{i['title']}**")
        if _mealie_line(i):
            lines.append("- " + _mealie_line(i))
    lines.append("\n## Steps")
    for n, s in enumerate(r.get("recipeInstructions") or [], 1):
        lines.append(f"{n}. " + (f"**{s['title']}** " if s.get("title") else "") + " ".join(str(s.get("text") or "").split()))
    return "\n".join(lines)


def tool_recipes(args):
    action = str(args.get("action") or "search").lower()
    c = svc_need("mealie")
    if action == "search":
        q = urllib.parse.urlencode({"search": str(args.get("recipe") or ""), "perPage": 15})
        items = (mealie(c, "GET", "/recipes?" + q) or {}).get("items") or []
        return {"recipes": [{"name": r.get("name"), "id": r.get("slug"), "time": r.get("totalTime"), "about": (r.get("description") or "")[:120]} for r in items]}, f"Found {len(items)}"
    if action in ("read", "show"):
        r = _mealie_find(c, args.get("recipe"))
        text = mealie_text(r)
        if action == "show":
            show_on_screen({"what": "text", "title": r["name"], "text": text, "room": args.get("room") or "", "seconds": int(args.get("seconds") or 7200)})
        return {"name": r["name"], "recipe": text[:8000]}, ("Showing " if action == "show" else "Read ") + r["name"]
    if action == "today":
        plan = _mealie_house(c, "GET", "/mealplans/today") or []
        rows = [{"meal": p.get("entryType"), "what": (p.get("recipe") or {}).get("name") or p.get("title") or p.get("text")} for p in plan]
        return {"today": rows}, ", ".join(f"{r['meal']}: {r['what']}" for r in rows) or "Nothing is planned for today"
    if action not in MEALIE_CHANGES:
        raise ValueError("action: search, read, show, today, plan_meal, add_to_shopping, import")
    svc_may_change("mealie")
    if action == "import":
        url = str(args.get("url") or "")
        if not re.match(r"https?://", url):
            raise ValueError("the recipe's web address?")
        site_check(url, "recipes")
        slug = mealie(c, "POST", "/recipes/create/url", {"url": url, "includeTags": False})
        return {"added": slug}, f"Added the recipe {slug}"
    if action == "plan_meal":
        r = _mealie_find(c, args.get("recipe"))
        day = str(args.get("date") or "").lower()
        ts = time.time() + {"": 0, "today": 0, "tomorrow": 86400}.get(day, 0)
        date = day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else time.strftime("%Y-%m-%d", time.localtime(ts)) if day in ("", "today", "tomorrow") else None
        if not date:
            raise ValueError("date: today, tomorrow or 2026-12-24")
        meal = args.get("meal") if args.get("meal") in ("breakfast", "lunch", "dinner", "side") else "dinner"
        _mealie_house(c, "POST", "/mealplans", {"date": date, "entryType": meal, "recipeId": r["id"], "title": "", "text": ""})
        return {"planned": r["name"], "date": date, "meal": meal}, f"Planned {r['name']} for {meal} on {date}"
    lists = (_mealie_house(c, "GET", "/shopping/lists?perPage=50") or {}).get("items") or []
    if not lists:
        raise ValueError("Mealie has no shopping list yet; make one there first")
    want = str(args.get("list") or "").lower()
    lst = next((x for x in lists if want and want in (x.get("name") or "").lower()), lists[0])
    if args.get("recipe") and not args.get("items"):
        r = _mealie_find(c, args["recipe"])
        things = [_mealie_line(i) for i in r.get("recipeIngredient") or []]
    else:
        raw = args.get("items")
        things = raw if isinstance(raw, list) else str(raw or "").split(",")
    things = [" ".join(str(t).split())[:200] for t in things if str(t).strip()][:80]
    if not things:
        raise ValueError("add what? items, or a recipe's name")
    for t in things:
        _mealie_house(c, "POST", "/shopping/items", {"shoppingListId": lst["id"], "note": t, "quantity": 1, "isFood": False, "checked": False})
    return {"list": lst.get("name"), "added": things}, f"Added {len(things)} thing(s) to {lst.get('name')}"


service("mealie", "Mealie (recipes)", "Recipes on the kitchen screen, the meal plan, and ingredients onto the shopping list.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:9925"},
         {"name": "token", "label": "API token (your profile → API Tokens)", "secret": True},
         {**LEVEL_FIELD, "options": ["without asking", "ask first", "look only"]}],
        lambda c: {"recipes": (mealie(c, "GET", "/recipes?perPage=1") or {}).get("total", 0)}, "docs/integrations.md#mealie")
_svc_filter("mealie", "recipes")
KID_TOOLS.add("recipes")
CHANGING_TOOLS.add("recipes")
OUTSIDE_TOOLS.add("recipes")                   # recipes are usually copied from websites
svc_changes("mealie", "recipes", MEALIE_CHANGES)
SERVER_TOOLS["recipes"] = (tool_recipes, _fn(
    "recipes", "The household's recipes (Mealie): action=search, read, show (on a screen, e.g. the kitchen's: room), today (the meal plan), plan_meal (recipe, date, meal), "
               "add_to_shopping (items, or recipe = all its ingredients), import (url of a recipe page).",
    {"action": _p("search | read | show | today | plan_meal | add_to_shopping | import"), "recipe": _p("Its name, or words to search for"),
     "items": _p("For add_to_shopping: things, separated by commas"), "list": _p("Which shopping list (optional)"), "date": _p("today | tomorrow | 2026-12-24"),
     "meal": _p("breakfast | lunch | dinner | side"), "url": _p("For import"), "room": _p("Which room's screen"), "seconds": _p("For show: how long", "integer")}, ["action"]))
TOOL_GROUPS["recipes"] = ["recipes"]
TOOL_TRIGGERS["recipes"] = re.compile(r"\b(recipes?|cook(ing)?|dinner|lunch|breakfast|meal|ingredients?|mealie|bake|baking|what'?s for|shopping list)\b", re.I)
TOOL_GROUP_LABELS.update({"security_cameras": "what the security cameras saw (Frigate)", "docker": "Docker containers", "network_blocking": "ad and site blocking (Pi-hole, AdGuard)",
                          "graphs": "Grafana dashboards and alerts", "recipes": "recipes and the meal plan (Mealie)"})


# ---- Homebox: where things are (0.66) ------------------------------------------------------------------------------------------------------------
# Homebox 0.26 and newer, with an API key (Profile → API Keys). Places and things are both "entities" there; a thing's place is its parent.
HOMEBOX_CHANGES = {"add", "move", "add_place"}


def homebox(c, method, path, body=None):
    key = re.sub(r"^bearer\s+", "", c["key"].strip(), flags=re.I)
    return svc_http(method, c["url"] + "/api/v1" + path, body=body, headers={"Authorization": "Bearer " + key})


def _homebox_search(c, q="", places=None, limit=25, parent=""):
    args = {"page": 1, "pageSize": limit}
    if q:
        args["q"] = q
    if places is not None:
        args["isLocation"] = "true" if places else "false"
    if parent:
        args["parentIds"] = parent
    return (homebox(c, "GET", "/entities?" + urllib.parse.urlencode(args)) or {}).get("items") or []


def _homebox_where(c, e):
    """'Garage › Shelf 2 › Red box' for a thing (the last step is the thing itself, so it's left off)."""
    path = homebox(c, "GET", f"/entities/{e['id']}/path") or []
    return " › ".join(str(p.get("name")) for p in path if p.get("id") != e["id"])


def _homebox_things(c, want):
    """Things by name: the words as said first, then without a plural s, then the longest word by itself."""
    w = " ".join(str(want or "").split())
    if not w:
        raise ValueError("which thing?")
    tries = [w] + ([w[:-1]] if len(w) > 3 and w.lower().endswith("s") else []) + \
        ([max(w.split(), key=len)] if " " in w else [])
    for t in dict.fromkeys(tries):
        hits = _homebox_search(c, t, places=False)
        if hits:
            return sorted(hits, key=lambda e: (e["name"].lower() != w.lower(), not e["name"].lower().startswith(t.lower()), len(e["name"])))
    return []


def _homebox_one(c, want, places):
    if places:
        w = " ".join(str(want or "").split())
        if not w:
            raise ValueError("which place?")
        hits = _homebox_search(c, w, places=True)
    else:
        hits = _homebox_things(c, want)
    same = [e for e in hits if e["name"].lower() == str(want).strip().lower()] or hits
    if not same:
        if places:
            raise ValueError(f"there's no place called “{want}”. Places: " + ", ".join(e["name"] for e in _homebox_search(c, "", True, 40)) +
                             " (action=add_place makes a new one)")
        raise ValueError(f"nothing called “{want}” is in Homebox")
    if len(same) > 1:
        raise ValueError("which one? " + "; ".join(f"{e['name']} ({_homebox_where(c, e) or 'no place'})" for e in same[:8]))
    return same[0]


def _homebox_type(c, place):
    t = next((t for t in homebox(c, "GET", "/entity-types") or [] if bool(t.get("isLocation")) == place), None)
    if not t:
        raise RuntimeError("Homebox has no type for that yet; make one there first")
    return t["id"]


def tool_inventory(args):
    action = str(args.get("action") or "find").lower()
    c = svc_need("homebox")
    if action == "find":
        hits = _homebox_things(c, args.get("item"))
        rows = [{"name": e["name"], "where": _homebox_where(c, e) or "no place set", "how_many": e.get("quantity"),
                 **({"about": e["description"][:200]} if e.get("description") else {})} for e in hits[:6]]
        return {"found": rows, "more": max(0, len(hits) - 6)}, "; ".join(f"{r['name']}: {r['where']}" for r in rows[:3]) or "It isn't in Homebox"
    if action == "places":
        rows = _homebox_search(c, "", True, 100)
        return {"places": [{"name": e["name"], **({"inside": e["parent"]["name"]} if e.get("parent") else {})} for e in rows]}, f"{len(rows)} places"
    if action == "list":
        p = _homebox_one(c, args.get("place"), True)
        rows = _homebox_search(c, "", None, 100, p["id"])
        return {"place": p["name"], "things": [{"name": e["name"], "how_many": e.get("quantity"),
                                                 **({"place": True} if (e.get("entityType") or {}).get("isLocation") else {})} for e in rows]}, \
            f"{len(rows)} in {p['name']}"
    if action not in HOMEBOX_CHANGES:
        raise ValueError("action: find, list, places, add, move, add_place")
    svc_may_change("homebox")
    if action == "move":
        e, p = _homebox_one(c, args.get("item"), False), _homebox_one(c, args.get("place"), True)
        was = _homebox_where(c, e)
        homebox(c, "PATCH", f"/entities/{e['id']}", {"id": e["id"], "parentId": p["id"]})
        return {"moved": e["name"], "from": was, "to": p["name"]}, f"{e['name']} is in {p['name']} now"
    name = " ".join(str(args.get("place") if action == "add_place" else args.get("item") or "").split())[:255]
    if not name or name == "None":
        raise ValueError("what is it called?")
    inside = args.get("inside") if action == "add_place" else args.get("place")
    parent = _homebox_one(c, inside, True) if inside else None
    if action == "add_place" and any(e["name"].lower() == name.lower() and ((e.get("parent") or {}).get("id") == (parent or {}).get("id"))
                                     for e in _homebox_search(c, name, True)):
        raise ValueError(f"{name} is already there")
    try:
        n = float(args.get("quantity") or 1)
    except (TypeError, ValueError):
        raise ValueError("quantity: a number")
    homebox(c, "POST", "/entities", {"name": name, "quantity": n, "description": str(args.get("notes") or "")[:1000],
                                     "entityTypeId": _homebox_type(c, action == "add_place"), "tagIds": [],
                                     **({"parentId": parent["id"]} if parent else {})})
    return {"added": name, "place": (parent or {}).get("name")}, f"Added {name}" + (f" in {parent['name']}" if parent else "")


service("homebox", "Homebox (where things are)", "\"Where's the soldering iron?\", \"what's on shelf 2?\", \"I put the drill in the garage.\"",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:3100"},
         {"name": "key", "label": "API key (Homebox: Profile → API Keys)", "secret": True},
         {**LEVEL_FIELD, "options": ["without asking", "ask first", "look only"]}],
        lambda c: {"things": (homebox(c, "GET", "/entities?page=1&pageSize=1&isLocation=false") or {}).get("total", 0)}, "docs/integrations.md#homebox")
_svc_filter("homebox", "inventory")
KID_TOOLS.add("inventory")
CHANGING_TOOLS.add("inventory")
svc_changes("homebox", "inventory", HOMEBOX_CHANGES)
SERVER_TOOLS["inventory"] = (tool_inventory, _fn(
    "inventory", "Where the household's things are (Homebox): action=find (item: where is it), list (place: what's in it), places, add (item, place, quantity, notes), "
                 "move (item, place: when the user put it somewhere else), add_place (place, inside).",
    {"action": _p("find | list | places | add | move | add_place"), "item": _p("The thing's name, e.g. soldering iron"),
     "place": _p("The place's name, e.g. Garage"), "inside": _p("For add_place: the place it's in (optional)"),
     "quantity": _p("How many", "number"), "notes": _p("For add: anything worth keeping")}, ["action"]))
TOOL_GROUPS["inventory"] = ["inventory"]
TOOL_TRIGGERS["inventory"] = re.compile(r"\b(where('?s| is| are| did)|homebox|inventory|shelf|drawer|garage|box|cupboard|attic|basement|toolbox|"
                                        r"i (put|moved|left|keep|stored)|do (we|i) have|how many)\b", re.I)
TOOL_GROUP_LABELS["inventory"] = "where the household's things are (Homebox)"


# ---- finding programs on the home network ----------------------------------------------------------------------------------------------------
# Only when you press the button, only this server's own home network (a /24), and only these programs' usual ports: one
# harmless page each, no passwords tried.
HOMELAB_PORTS = {
    5000: [("frigate", "http", "/api/version", r"^\d+\.\d+"), ("printer", "http", "/api/version", r'"text"\s*:\s*"OctoPrint')],
    9000: [("docker", "http", "/api/system/status", r'"InstanceID"'), ("mealie", "http", "/api/app/about", r'"demoStatus"|"allowSignup"')],
    9443: [("docker", "https", "/api/system/status", r'"InstanceID"')],
    2375: [("docker", "http", "/_ping", r"^OK")],
    80: [("dns", "http", "/api/info/login", r'"dns"'), ("dns", "http", "/control/status", "AdGuard")],
    3000: [("grafana", "http", "/api/health", r'"database"'), ("dns", "http", "/control/status", "AdGuard"), ("forgejo", "http", "/api/v1/version", r'"version"')],
    9925: [("mealie", "http", "/api/app/about", r'"demoStatus"|"allowSignup"')],
    3100: [("homebox", "http", "/api/v1/status", r'"allowRegistration"')],
    3001: [("uptime_kuma", "http", "/api/entry-page", r'"type"\s*:\s*"entryPage"')],
    8096: [("jellyfin", "http", "/System/Info/Public", r'"ServerName"')],
    4533: [("navidrome", "http", "/ping", r"^\.$")],
    2283: [("immich", "http", "/api/server/ping", r'"pong"')],
    8006: [("proxmox", "https", "/", r"Proxmox Virtual Environment")],
    8188: [("comfyui", "http", "/system_stats", r'"comfyui_version"|"devices"')],
    7125: [("printer", "http", "/server/info", r'"klippy_state"')],
}
HOMELAB = {"scan": None, "lock": threading.Lock()}


def _homelab_net():
    """This server's address on the home network (never a public address, never Tailscale's range)."""
    import ipaddress
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = ipaddress.ip_address(s.getsockname()[0])
    except OSError:
        return None
    finally:
        s.close()
    ok = ip.is_private and not ip.is_loopback and not ip.is_link_local and ip not in ipaddress.ip_network("100.64.0.0/10")
    return ipaddress.ip_network(f"{ip}/24", strict=False) if ok else None


def _homelab_probe(host, port):
    try:
        socket.create_connection((host, port), timeout=0.6).close()
    except OSError:
        return None
    import ssl as _s
    ctx = _s.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, _s.CERT_NONE      # only to see what it is; nothing secret is sent
    for sid, scheme, path, want in HOMELAB_PORTS[port]:
        url = f"{scheme}://{host}" + ("" if (scheme, port) in (("http", 80), ("https", 443)) else f":{port}")
        try:
            req = urllib.request.Request(url + path, headers={"User-Agent": "StellAI"})
            with urllib.request.urlopen(req, timeout=4, context=ctx if scheme == "https" else None) as r:
                text, head = r.read(60_000).decode("utf-8", "replace"), str(r.headers)
        except urllib.error.HTTPError as e:                          # "sign in first" still says which program it is
            text, head = e.read(20_000).decode("utf-8", "replace"), str(e.headers)
            if sid == "dns" and path == "/control/status" and e.code == 401 and "Pi-hole" not in text:
                text += " AdGuard"
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if re.search(want, text.strip()) or re.search(want, head):
            kind = {"dns": "AdGuard Home" if path.startswith("/control") else "Pi-hole", "docker": "Docker API" if port == 2375 else "Portainer"}.get(sid, "")
            return {"id": sid, "label": SERVICES[sid]["label"] if sid in SERVICES else sid, "url": url, "kind": kind,
                    "configured": svc_configured(sid) if sid in SERVICES else False}
    return None


def homelab_scan(task=None, hosts=None):
    from concurrent.futures import ThreadPoolExecutor
    net = _homelab_net()
    hosts = hosts or (["127.0.0.1"] + [str(h) for h in net.hosts()] if net else ["127.0.0.1"])
    jobs = [(h, p) for p in HOMELAB_PORTS for h in hosts]
    found, done_ = [], 0
    with ThreadPoolExecutor(max_workers=120) as ex:
        for r in ex.map(lambda j: _homelab_probe(*j), jobs):
            done_ += 1
            if r and r["id"] in SERVICES and not any(f["url"] == r["url"] and f["id"] == r["id"] for f in found):
                found.append(r)
            if task and done_ % 200 == 0:
                task_check(task, done_ / len(jobs), f"{len(found)} found")
    found.sort(key=lambda f: (f["configured"], f["label"]))
    with HOMELAB["lock"]:
        HOMELAB["scan"] = {"at": _now_ms(), "network": str(net) if net else "", "found": found}
    return HOMELAB["scan"], ", ".join(f["label"] for f in found) or "nothing found"


def homelab_wanted():
    """Programs picked during the setup ([ids]) that aren't connected yet, and whether to look for them."""
    d = _read_json("homelab-wanted.json", {})
    return [x for x in d.get("wanted") or [] if x in SERVICES and not svc_configured(x)]


def _homelab_marker(cfg=None):
    """The setup leaves .homelab-wanted ("frigate docker dns") in the data folder; it becomes a setting on the first start."""
    marker = os.path.join(MOVE["base"] or ".", ".homelab-wanted")
    try:
        with open(marker, encoding="utf-8") as f:
            ids = re.findall(r"[a-z_]{2,20}", f.read()[:2000])
        os.remove(marker)
    except OSError:
        return
    old = _read_json("homelab-wanted.json", {}).get("wanted") or []
    _write_json("homelab-wanted.json", {"wanted": list(dict.fromkeys(old + ids))})
    names = [SERVICES[i]["label"] for i in homelab_wanted()]
    if names:
        alert_add("Connect your programs", f"You picked {', '.join(names)} in the setup. Settings → Integrations: they're at the top, and "
                                           "“Find programs on my network” fills in their addresses.", kind="info")


EXTRA_STARTUP.append(_homelab_marker)


def _homelab_routes(routes, cfg, chats):
    @routes.add("POST", "/integrations/scan")            # looks on the home network; GET shows what it found
    def post_scan(self, path, m):
        t = task_start("Looking for programs on your network", homelab_scan, kind="scan")
        return self.send_json(200, {"task": t["id"]})

    @routes.add("GET", "/integrations/scan")
    def get_scan(self, path, m):
        busy = any(t.get("kind") == "scan" and t.get("state") == "running" for t in TASKS["items"].values())
        return self.send_json(200, {"running": busy, "last": HOMELAB["scan"], "wanted": homelab_wanted()})

    @routes.add("GET", R(r"/frigate/clip/([\w.-]{3,60})\.mp4"))
    def get_frigate_clip(self, path, m):
        return _frigate_stream(self, f"/api/events/{m.group(1)}/clip.mp4")

    @routes.add("GET", R(r"/frigate/recording/([\w-]{1,60})/(\d{9,11})-(\d{9,11})\.mp4"))
    def get_frigate_recording(self, path, m):
        return _frigate_stream(self, f"/api/{m.group(1)}/start/{m.group(2)}/end/{m.group(3)}/clip.mp4")

    @routes.add("GET", R(r"/frigate/snapshot/([\w.-]{3,60})\.jpg"))
    def get_frigate_snapshot(self, path, m):
        return _frigate_stream(self, f"/api/events/{m.group(1)}/snapshot.jpg")


def _frigate_stream(handler, path):
    try:
        c = svc_need("frigate")
    except RuntimeError as e:
        return handler.send_json(404, {"error": str(e)})
    return svc_stream(handler, c["url"] + path)


EXTRA_ROUTES.append(_homelab_routes)
