# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Working together (0.48): who may use what, one list of devices, and the tools helping each other -----------------
#
# Who may use what, in one place: the owner gets everything; adults everything but the owner's servers, code and
# papers; kids and guests a short list (music, lights, the offline Wikipedia…), and locks never.
#
# One device list: Home Assistant, MQTT and the robot arms side by side, the same device once even when two of them
# know it (a Zigbee plug that's in Home Assistant and on MQTT).
#
# The tools helping each other:
#   - a finished or failed 3D print sends an alert with a camera picture;
#   - a service that goes down in Uptime Kuma: Stella looks for its VM or container in Proxmox and offers to start
#     or restart it (asking first);
#   - new Paperless documents with a warranty, renewal or due date: she offers a reminder;
#   - flashed firmware goes to a branch in your Git server, so there's a history to go back to;
#   - safety sensors (a door, motion near the arm) stop the arms and keep them still while they're on.
# (Alerts and requests for your OK by Matrix/Signal, and media controls, are in 69_home_media_chat; pictures for
# the 3D Modeler in 68_makers.)

# ---- who may use what ------------------------------------------------------------------------------------------------
OWNER_ONLY |= {"proxmox", "forge", "firmware", "paperless", "photos_library", "notify_phone", "look_at_camera", "crew"}
KID_TOOLS |= {"media", "offline_library", "mqtt", "house_devices"}
GUEST_TOOLS |= {"media", "mqtt", "house_devices"}


def permissions_table():
    """{tool: {role: allowed}} for every server tool: the web chat shows it, the tests check it."""
    roles = {"owner": {"role": "owner"}, "adult": {"role": "adult"}, "kid": {"role": "kid"}, "guest": {"role": "guest"},
             "kiosk": {"role": "kiosk", "web": True}}
    return {name: {r: profile_allows(p, name) for r, p in roles.items()} for name in sorted(SERVER_TOOLS)}


# ---- one list of devices ----------------------------------------------------------------------------------------------
HA_DEVICE_DOMAINS = ("light", "switch", "fan", "cover", "lock", "climate", "sensor", "binary_sensor", "media_player",
                     "vacuum", "alarm_control_panel", "siren", "button", "number", "select", "humidifier", "valve")


def _dev_key(name):
    return re.sub(r"[^a-z0-9]+", "", str(name or "").lower())


def house_devices():
    """Every device Stella knows, once each: [{name, kind, state, unit, sources, control}]."""
    out = {}

    def add(name, kind, state, unit, source, extra=None):
        k = _dev_key(name)
        if not k:
            return
        d = out.get(k)
        if d:
            if source not in d["sources"]:
                d["sources"].append(source)
            return
        out[k] = {"name": name, "kind": kind, "state": state, "unit": unit or "", "sources": [source], "control": source,
                  **(extra or {})}
    if "ha_configured" in globals() and ha_configured():
        try:
            for st in ha_get("/api/states") or []:
                eid = st.get("entity_id", "")
                if eid.split(".")[0] not in HA_DEVICE_DOMAINS:
                    continue
                attrs = st.get("attributes") or {}
                add(attrs.get("friendly_name") or eid, eid.split(".")[0], st.get("state"), attrs.get("unit_of_measurement"),
                    "home_assistant", {"entity_id": eid})
        except Exception as e:   # noqa: BLE001
            log(f"devices: Home Assistant: {e}")
    if svc_ready("mqtt"):
        for e in mqtt_entities():
            add(e["name"], e["kind"], e["state"], e["unit"], "mqtt")
    for d in hw_devices_list():
        add(d["name"], d["kind"] or "device", d["state"], "", "hardware", {"stopped": bool(HW.get("estop"))})
    return sorted(out.values(), key=lambda d: (d["kind"] or "", d["name"].lower()))


def tool_house_devices(args):
    q = str(args.get("name") or "").lower()
    kind = str(args.get("kind") or "").lower()
    devs = [d for d in house_devices() if (not q or q in d["name"].lower()) and (not kind or d["kind"] == kind)]
    on = [d["name"] for d in devs if str(d["state"]).lower() in ("on", "open", "unlocked", "playing", "home")]
    return {"devices": devs[:200], "on_or_open": on[:40]}, f"{len(devs)} device(s)" + (f"; on or open: {', '.join(on[:8])}" if on else "")


SERVER_TOOLS["house_devices"] = (tool_house_devices, _fn(
    "house_devices", "Every device in the house in one list: Home Assistant, MQTT and the robot arms, each device once, "
                     "with its state and which tool controls it (control: home_assistant → Home Assistant's tools, "
                     "mqtt → the mqtt tool, hardware → arm/device). Optional name or kind (light, switch, sensor, "
                     "lock…) to narrow it. Use it for 'what's on?', 'is anything open?', 'what devices do I have?'.",
    {"name": _p("Part of a device's name (optional)"), "kind": _p("light | switch | sensor | lock | cover | … (optional)")}, []))
TOOL_GROUPS["house_devices"] = ["house_devices"]
TOOL_TRIGGERS["house_devices"] = re.compile(r"\b(devices?|what'?s (on|open)|anything (on|open|left on)|left on|"
                                            r"status of the house|all the (lights|sensors)|sensors)\b", re.I)
TOOL_FILTERS.append(lambda data, name: ((("ha_configured" in globals() and ha_configured()) or svc_ready("mqtt")
                                         or bool(devices_settings()["known"])) if name == "house_devices" else True))


def _devices_routes_048(routes, cfg, chats):
    @routes.add("GET", "/home/devices")
    def get_house_devices(self, path, m):
        return self.send_json(200, {"devices": house_devices()})

    @routes.add("GET", "/people/permissions")
    def get_permissions(self, path, m):
        return self.send_json(200, {"tools": permissions_table()})


EXTRA_ROUTES.append(_devices_routes_048)


# ---- alerts with a picture (Signal and Matrix get the picture; ntfy and the apps the text) ----------------------------
NOTIFY_IMAGES = {}        # alert title -> jpeg, picked up by the chat bridges


def alert_with_picture(title, text, jpeg, kind="info", urgent=False):
    if jpeg:
        NOTIFY_IMAGES[title] = jpeg
        if IMAGE_DIR:
            iid = uuid.uuid4().hex[:16]
            os.makedirs(IMAGE_DIR, exist_ok=True)
            with open(os.path.join(IMAGE_DIR, iid + ".jpg"), "wb") as f:
                f.write(jpeg)
            timeline_add("image", title, f"![{title}](image:{iid})")
    return alert_add(title, text, kind=kind, urgent=urgent)


# ---- the 3D printer tells you when it's done ---------------------------------------------------------------------------
PRINT_WATCH = {"was": None, "file": "", "progress": 0}


def printer_snapshot():
    c = svc_conf("printer")
    url = c.get("camera") or (c["url"] + "/webcam/?action=snapshot" if c.get("kind") == "octoprint" else "")
    if not url:
        return None
    try:
        data, _ = svc_http("GET", url, raw=True, timeout=10)
        return data
    except RuntimeError:
        return None


@upkeep_every(30, "printer watch")
def _printer_watch(now):
    if not svc_ready("printer"):
        return
    try:
        s = printer_status()
    except Exception:   # noqa: BLE001 - the printer is off: nothing to say
        return
    was = PRINT_WATCH["was"]
    PRINT_WATCH["was"] = s["printing"]
    if s["printing"]:
        PRINT_WATCH.update(file=s.get("file") or PRINT_WATCH["file"], progress=s.get("progress_pct") or 0)
        return
    if not was:
        return
    state = str(s.get("state") or "").lower()
    name = PRINT_WATCH["file"] or "the print"
    outcome = ("failed" if ("error" in state or "offline" in state or "fail" in state) else "cancelled" if "cancel" in state
               else None if "paus" in state else "finished")
    if outcome:
        emit_event("print", name, outcome, s.get("state") or "")
    if "error" in state or "offline" in state or "fail" in state:
        alert_with_picture(f"Print failed: {name}", f"The printer says: {s.get('state')}.", printer_snapshot(),
                           kind="printer", urgent=True)
    elif "cancel" in state:
        alert_add(f"Print cancelled: {name}", "", kind="printer")
    elif "paus" in state:
        PRINT_WATCH["was"] = True            # still on: paused, not finished
    else:
        alert_with_picture(f"Print finished: {name}", "Done. Let the bed cool before taking it off.", printer_snapshot(),
                           kind="printer")


# ---- Uptime Kuma + Proxmox: a service is down → its VM or container ----------------------------------------------------
KUMA_DOWN = []          # fn(monitor) when Uptime Kuma says a monitor went down (called from 67_services)


def _guest_for_monitor(mon, guests):
    words = {_dev_key(mon.get("name"))}
    host = urlparse(mon.get("url") or "").hostname or ""
    if host:
        words.add(_dev_key(host.split(".")[0]))
    words.discard("")
    for g in guests:
        gk = _dev_key(g["name"])
        if gk and any(gk == w or (len(gk) >= 4 and gk in w) or (len(w) >= 4 and w in gk) for w in words):
            return g
    return None


def _kuma_proxmox(mon):
    if not (feature_on("proxmox") and pve_settings()["url"] and pve_secret()):
        return
    try:
        g = _guest_for_monitor(mon, pve_guests())
    except Exception as e:   # noqa: BLE001
        return log(f"uptime → proxmox: {e}")
    if not g or g.get("template"):
        return
    action = "start" if g["status"] != "running" else "reboot"
    approval_request("proxmox", f"{mon['name']} is down: {action} {g['type']} {g['vmid']} ({g['name']})?",
                     f"Uptime Kuma says {mon['name']} isn't answering, and its {'VM' if g['type'] == 'qemu' else 'container'} "
                     f"{g['name']} is {g['status']}. Stella can {action} it.", tool="kuma_proxmox",
                     args={"vmid": g["vmid"], "action": action, "monitor": mon["name"]}, wait=3600)


def _kuma_proxmox_decided(args, ok):
    if not ok:
        return
    try:
        pve_action(str(args.get("vmid")), args.get("action") or "start")
        timeline_add("proxmox", f"{args.get('action')} {args.get('vmid')} for {args.get('monitor')}", "after Uptime Kuma")
    except Exception as e:   # noqa: BLE001
        alert_add(f"Couldn't {args.get('action')} {args.get('vmid')}", str(e)[:300], kind="monitor")


KUMA_DOWN.append(_kuma_proxmox)
APPROVAL_HANDLERS["kuma_proxmox"] = _kuma_proxmox_decided


# ---- Paperless: dates in new documents → reminders -------------------------------------------------------------------
DATE_WORDS = re.compile(r"\b(warrant\w*|expir\w*|renew\w*|due (date|by|on)|payable by|valid (until|through|thru)|"
                        r"deadline|ends? on|coverage (ends|until)|guarantee\w*)\b", re.I)
MONTHS = {m: n for n, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def dates_in(text):
    """[(date, around)] for dates near a warranty/renewal/due word, in the usual ways dates are written."""
    import datetime as _dt
    out = []
    pats = [(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", lambda m: (int(m[1]), int(m[2]), int(m[3]))),
            (r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", lambda m: (int(m[3]), int(m[1]), int(m[2]))),
            (r"\b([A-Za-z]{3,9})\.? (\d{1,2}),? (20\d\d)\b", lambda m: (int(m[3]), MONTHS.get(m[1][:3].lower(), 0), int(m[2]))),
            (r"\b(\d{1,2}) ([A-Za-z]{3,9})\.? (20\d\d)\b", lambda m: (int(m[3]), MONTHS.get(m[2][:3].lower(), 0), int(m[1])))]
    for rx, conv in pats:
        for m in re.finditer(rx, text):
            before = re.split(r"[.!?;]\s|\n\n", text[max(0, m.start() - 100):m.start()])[-1]
            if not DATE_WORDS.search(before):     # the word comes first: "warranty valid until …", "renews …"
                continue
            around = text[max(0, m.start() - 120):m.end() + 40]
            try:
                y, mo, d = conv(m)
                day = _dt.date(y, mo, d)
            except (ValueError, TypeError):
                continue
            out.append((day, " ".join(around.split())))
    return out


@upkeep_every(6 * 3600, "paperless dates")
def _paperless_dates(now):
    if not svc_ready("paperless") or not feature_on("paperless_reminders"):
        return
    import datetime as _dt
    seen = _read_json("paperless-dates.json", {"last_id": 0})
    try:
        docs = (paperless(svc_conf("paperless"), "GET", "/documents/?ordering=-added&page_size=25") or {}).get("results", [])
    except Exception as e:   # noqa: BLE001
        return log(f"paperless dates: {e}")
    today = _dt.date.today()
    asked = 0
    for d in sorted(docs, key=lambda x: x.get("id") or 0):
        if (d.get("id") or 0) <= seen["last_id"]:
            continue
        seen["last_id"] = d["id"]
        for day, around in dates_in(str(d.get("content") or ""))[:1]:
            if day <= today or asked >= 5:
                continue
            ahead = day - _dt.timedelta(days=14)
            when = ahead if ahead > today else day
            due = int(time.mktime(when.timetuple()) + 9 * 3600) * 1000
            approval_request("reminder", f"Remind you about “{d.get('title')}” on {when.isoformat()}?",
                             f"From the document: …{around[:240]}… (date found: {day.isoformat()})", tool="paperless_reminder",
                             args={"text": f"{d.get('title')}: {day.isoformat()} (Paperless #{d['id']})", "due_at": due},
                             wait=7 * 86400)
            asked += 1
    _write_json("paperless-dates.json", seen)


def _paperless_reminder_decided(args, ok):
    if ok:
        CHATS.add_reminder(args.get("text") or "Document date", int(args.get("due_at") or 0))


APPROVAL_HANDLERS["paperless_reminder"] = _paperless_reminder_decided
FEATURES_DEFAULT.setdefault("paperless_reminders", True)
FEATURE_LABELS.setdefault("paperless_reminders", "Reminders for dates in new Paperless documents")


# ---- firmware history in your Git server -------------------------------------------------------------------------------
FIRMWARE_BRANCH = "stella/firmware"


def firmware_to_git(name, board, code):
    if not svc_ready("forgejo"):
        return None
    c = svc_conf("forgejo")
    repo = (c.get("firmware_repo") or "").strip().strip("/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return None
    main = (forge(c, "GET", f"/repos/{repo}") or {}).get("default_branch") or "main"
    try:
        forge(c, "GET", f"/repos/{repo}/branches/{urllib.parse.quote(FIRMWARE_BRANCH, safe='')}")
        have_branch = True
    except RuntimeError:
        have_branch = False
    path = f"firmware/{name}/{name}.ino"
    ref = FIRMWARE_BRANCH if have_branch else main
    try:
        cur = forge(c, "GET", f"/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(ref)}")
    except RuntimeError:
        cur = None
    body = {"content": base64.b64encode(code.encode()).decode(), "message": f"Flashed {name} to {board}"}
    body.update({"branch": FIRMWARE_BRANCH} if have_branch else {"branch": main, "new_branch": FIRMWARE_BRANCH})
    if isinstance(cur, dict) and cur.get("sha"):
        forge(c, "PUT", f"/repos/{repo}/contents/{urllib.parse.quote(path)}", {**body, "sha": cur["sha"]})
    else:
        forge(c, "POST", f"/repos/{repo}/contents/{urllib.parse.quote(path)}", body)
    open_prs = forge(c, "GET", f"/repos/{repo}/pulls?state=open&limit=50") or []
    if not any(((p.get("head") or {}).get("ref") == FIRMWARE_BRANCH) for p in open_prs):
        forge(c, "POST", f"/repos/{repo}/pulls", {"title": "Firmware flashed by Stella", "head": FIRMWARE_BRANCH, "base": main,
                                                  "body": "Each commit is a version that was flashed to a board. Merge "
                                                          "when you like; Stella keeps adding to this branch."})
    timeline_add("forge", f"Saved {name} firmware to {repo}", FIRMWARE_BRANCH)
    return path


FIRMWARE_FLASHED.append(lambda name, board, code: firmware_to_git(name, board, code))


# ---- safety sensors: the arms stop and stay still while one is on ----------------------------------------------------
SAFETY = {"blocked_by": "", "active": {}, "thread": None}
SAFE_STATES = ("off", "closed", "clear", "false", "0", "no", "unavailable", "unknown", "none", "")


def safety_sensors():
    return [str(x) for x in devices_settings().get("safety_sensors") or []][:10]


def _sensor_state(name):
    if HA_LIVE["connected"]:           # Home Assistant's live states (no request per check)
        eid = name if name in HA_LIVE["states"] else HA_LIVE["names"].get(name.lower())
        if eid:
            return str(HA_LIVE["states"].get(eid, ""))
    if re.fullmatch(r"[a-z_]+\.[\w]+", name) and "ha_configured" in globals() and ha_configured():
        try:
            return str((ha_get(f"/api/states/{name}") or {}).get("state", ""))
        except Exception:   # noqa: BLE001
            return ""
    if svc_ready("mqtt"):
        e = next((x for x in mqtt_entities() if x["name"].lower() == name.lower()), None)
        return str(e["state"]) if e else ""
    return ""


def safety_tick():
    names = safety_sensors()
    if not names:
        SAFETY.update(blocked_by="", active={})
        return
    with HW["lock"]:
        connected = [l for l in HW["links"].values() if l.alive]
    if not connected:
        SAFETY["blocked_by"] = ""
        return
    active = [n for n in names if _sensor_state(n).lower() not in SAFE_STATES]
    newly = [n for n in active if not SAFETY["active"].get(n)]
    SAFETY["active"] = {n: True for n in active}
    SAFETY["blocked_by"] = active[0] if active else ""
    if newly:
        with HW["lock"]:
            links = [l for l in HW["links"].values() if l.alive]
        for l in links:
            _safe_send(l, "stop")
        timeline_add("device", f"Arms stopped: {newly[0]} is on", "they stay still until it's off")


def _safety_loop():
    while True:
        try:
            safety_tick()
        except Exception as e:   # noqa: BLE001
            log(f"safety sensors: {e}")
        time.sleep(1)


def safety_start(cfg=None):
    if not (SAFETY["thread"] and SAFETY["thread"].is_alive()):
        SAFETY["thread"] = threading.Thread(target=_safety_loop, daemon=True, name="safety-sensors")
        SAFETY["thread"].start()


EXTRA_STARTUP.append(safety_start)


# ---- Home Assistant, live (0.50): its websocket, so changes arrive the moment they happen --------------------------
# Safety sensors stop the arms at once instead of on the next once-a-second check, and event jobs ("when the front
# door opens…") hear Home Assistant devices too. A small websocket client is built in (no extra programs).
HA_LIVE = {"thread": None, "states": {}, "names": {}, "connected": False, "error": ""}
HA_EVENT_DOMAINS = ("binary_sensor", "switch", "light", "lock", "cover", "person", "device_tracker", "input_boolean",
                    "alarm_control_panel", "media_player", "fan", "siren", "vacuum", "valve", "climate")


class MiniWebSocket:
    """Just enough of RFC 6455 for one JSON conversation (text frames, pings, closing)."""

    def __init__(self, url, timeout=20):
        import base64 as _b64
        import ssl
        u = urlparse(url)
        secure = u.scheme in ("https", "wss")
        port = u.port or (443 if secure else 80)
        sock = socket.create_connection((u.hostname, port), timeout=timeout)
        if secure:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
        key = _b64.b64encode(os.urandom(16)).decode()
        path = (u.path.rstrip("/") or "") + "/api/websocket"
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(1024)
            if not chunk:
                raise OSError("the websocket closed while connecting")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise OSError("Home Assistant refused the websocket: " + head.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.sock, self.buf, self.lock = sock, head.split(b"\r\n\r\n", 1)[1], threading.Lock()

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError("the websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, obj, opcode=1):
        import struct
        data = json.dumps(obj).encode() if opcode == 1 else (obj or b"")
        n = len(data)
        head = bytes([0x80 | opcode])
        head += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack("!H", n) if n < 65536 else
                                                   bytes([0x80 | 127]) + struct.pack("!Q", n))
        mask = os.urandom(4)
        with self.lock:
            self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        """The next text message, as JSON (answers pings on the way)."""
        import struct
        parts = b""
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 9:
                self.send(data, opcode=10)
                continue
            if op == 8:
                raise OSError("Home Assistant closed the websocket")
            if op in (0, 1):
                parts += data
                if b0 & 0x80:
                    return json.loads(parts.decode("utf-8", "replace"))

    def close(self):
        try:
            self.send(b"", opcode=8)
            self.sock.close()
        except OSError:
            pass


def _ha_live_state(st):
    eid = st.get("entity_id", "")
    name = (st.get("attributes") or {}).get("friendly_name") or eid
    HA_LIVE["states"][eid] = st.get("state", "")
    HA_LIVE["names"][name.lower()] = eid
    return eid, name


def _ha_live_loop():
    delay = 5
    while True:
        if not ha_configured():
            HA_LIVE["connected"] = False
            time.sleep(30)
            continue
        ws = None
        try:
            ws = MiniWebSocket(ha_settings()["url"])
            if ws.recv().get("type") != "auth_required":
                raise OSError("not a Home Assistant websocket")
            ws.send({"type": "auth", "access_token": ha_token()})
            ok = ws.recv()
            if ok.get("type") != "auth_ok":
                raise OSError("Home Assistant refused the token")
            ws.send({"id": 1, "type": "get_states"})
            ws.send({"id": 2, "type": "subscribe_events", "event_type": "state_changed"})
            HA_LIVE.update(connected=True, error="")
            delay = 5
            ws.sock.settimeout(90)
            while True:
                msg = ws.recv()
                if msg.get("id") == 1 and msg.get("type") == "result":
                    for st in msg.get("result") or []:
                        _ha_live_state(st)
                    continue
                ev = (msg.get("event") or {}).get("data") or {}
                new, old = ev.get("new_state") or {}, ev.get("old_state") or {}
                if not new:
                    continue
                eid, name = _ha_live_state(new)
                if new.get("state") != old.get("state") and eid.split(".")[0] in HA_EVENT_DOMAINS:
                    emit_event("device", name, str(new.get("state", "")).lower(), eid)
        except Exception as e:   # noqa: BLE001 - Home Assistant restarting, the network dropping: try again
            HA_LIVE.update(connected=False, error=str(e)[:200])
        finally:
            if ws:
                ws.close()
        time.sleep(delay)
        delay = min(300, delay * 2)


def ha_live_start(cfg=None):
    if not (HA_LIVE["thread"] and HA_LIVE["thread"].is_alive()):
        HA_LIVE["thread"] = threading.Thread(target=_ha_live_loop, daemon=True, name="ha-live")
        HA_LIVE["thread"].start()


EXTRA_STARTUP.append(ha_live_start)


def _safety_event(kind, name, state, detail):
    """A device changed: if it's a safety sensor, act now rather than on the next check."""
    if kind != "device":
        return
    names = {n.lower() for n in safety_sensors()}
    if name.lower() in names or detail.lower() in names:
        safety_tick()


EVENT_LISTENERS.append(_safety_event)


# ---- how big each request is (0.50): instructions, tool descriptions and history, in tokens ------------------------
# Each reply sends Stella's instructions, the descriptions of the tools offered and the chat so far. Fewer tool
# tokens means a faster first word, mostly on smaller models. Settings → Speed shows the averages.
PROMPT_METER = {"lock": threading.Lock(), "items": []}


def _approx_tokens(text):
    return max(1, len(text) // 4)          # close enough for English and JSON, and never a request to the model


def prompt_meter_note(system, tools, hist):
    tools_json = json.dumps(tools or [])
    item = {"ts": _now_ms(), "system": _approx_tokens(system or ""), "tools": _approx_tokens(tools_json),
            "tool_count": len(tools or []), "history": _approx_tokens(json.dumps(hist or []))}
    with PROMPT_METER["lock"]:
        PROMPT_METER["items"] = (PROMPT_METER["items"] + [item])[-200:]


def prompt_meter():
    with PROMPT_METER["lock"]:
        items = list(PROMPT_METER["items"])
    if not items:
        return {"replies": 0}
    avg = lambda k: round(sum(i[k] for i in items) / len(items))   # noqa: E731
    biggest = sorted(((name, _approx_tokens(json.dumps(defn))) for name, (_fn_, defn) in SERVER_TOOLS.items()),
                     key=lambda x: -x[1])[:8]
    return {"replies": len(items), "avg_system": avg("system"), "avg_tools": avg("tools"), "avg_tool_count": avg("tool_count"),
            "avg_history": avg("history"), "last": items[-1], "biggest_tools": [{"tool": n, "tokens": t} for n, t in biggest]}


def _meter_routes(routes, cfg, chats):
    @routes.add("GET", "/stats/prompt")
    def get_prompt_meter(self, path, m):
        return self.send_json(200, prompt_meter())


EXTRA_ROUTES.append(_meter_routes)
