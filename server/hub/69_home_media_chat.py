# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Home devices over MQTT, music and video, chatting from Matrix or Signal (0.47) ---------------------------------
#
# MQTT: sensors, switches and gadgets on your MQTT broker (Mosquitto), without Home Assistant in between. Devices
# that announce themselves the Home Assistant way (Zigbee2MQTT, ESPHome, Tasmota, Shelly and most others) show up by
# name, with their state, and Stella can switch, set or press them. Locks, garage doors, alarms and sirens always ask
# first, like they do through Home Assistant. A small MQTT client is built in (no extra programs).
#
# Music and video: Navidrome (or any Subsonic server) and Jellyfin. Stella finds songs, albums, films and episodes,
# and plays them on the avatar screens; the sound and pictures come through this server (your passwords stay here).
#
# Matrix and Signal: chat with Stella from Element or Signal. Only the people you list can talk to her; each one gets
# a chat of their own in StellAI, under a person's profile if you choose one (a kid stays a kid there too).

import struct as _struct


# ---- a small MQTT 3.1.1 client ------------------------------------------------------------------------------------------
class MQTT:
    def __init__(self, host, port=1883, user="", password="", client_id=""):
        self.host, self.port, self.user, self.password = host, int(port), user, password
        self.cid = client_id or "stellai-" + uuid.uuid4().hex[:8]
        self.sock, self.lock, self.pid = None, threading.Lock(), 0
        self.on_message = None
        self.alive = False

    @staticmethod
    def _len(n):
        out = bytearray()
        while True:
            b, n = n % 128, n // 128
            out.append(b | (0x80 if n else 0))
            if not n:
                return bytes(out)

    @staticmethod
    def _str(s):
        b = s.encode() if isinstance(s, str) else s
        return _struct.pack("!H", len(b)) + b

    def _send(self, kind, body):
        with self.lock:
            self.sock.sendall(bytes([kind]) + self._len(len(body)) + body)

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OSError("the MQTT broker closed the connection")
            buf += chunk
        return buf

    def _recv(self):
        head = self._recv_exact(1)[0]
        mult, n = 1, 0
        while True:
            b = self._recv_exact(1)[0]
            n += (b & 0x7F) * mult
            mult *= 128
            if not b & 0x80:
                break
        return head, self._recv_exact(n) if n else b""

    def connect(self, timeout=10):
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        flags = 0x02 | (0x80 if self.user else 0) | (0x40 if self.password else 0)
        body = self._str("MQTT") + bytes([4, flags]) + _struct.pack("!H", 60) + self._str(self.cid)
        if self.user:
            body += self._str(self.user)
        if self.password:
            body += self._str(self.password)
        self._send(0x10, body)
        head, rest = self._recv()
        if head >> 4 != 2 or len(rest) < 2 or rest[1] != 0:
            codes = {4: "wrong user name or password", 5: "not allowed"}
            raise RuntimeError("the MQTT broker refused: " + codes.get(rest[1] if len(rest) > 1 else -1, "connection refused"))
        self.alive = True

    def subscribe(self, *topics):
        self.pid = self.pid % 65000 + 1
        self._send(0x82, _struct.pack("!H", self.pid) + b"".join(self._str(t) + b"\x00" for t in topics))

    def publish(self, topic, payload, retain=False):
        p = payload if isinstance(payload, bytes) else str(payload).encode()
        self._send(0x30 | (1 if retain else 0), self._str(topic) + p)

    def loop(self):
        """Reads messages until the connection ends; pings the broker so it stays open."""
        self.sock.settimeout(30)
        while self.alive:
            try:
                head, body = self._recv()
            except socket.timeout:
                self._send(0xC0, b"")
                continue
            kind = head >> 4
            if kind == 3:
                tl = _struct.unpack("!H", body[:2])[0]
                topic = body[2:2 + tl].decode("utf-8", "replace")
                pos = 2 + tl + (2 if head & 0x06 else 0)
                if self.on_message:
                    self.on_message(topic, body[pos:], bool(head & 1))

    def close(self):
        self.alive = False
        try:
            self._send(0xE0, b"")
            self.sock.close()
        except (OSError, AttributeError):
            pass


MQ = {"client": None, "values": {}, "configs": {}, "lock": threading.Lock(), "thread": None, "error": ""}
HA_ABBR = {"~": "~", "stat_t": "state_topic", "cmd_t": "command_topic", "val_tpl": "value_template", "uniq_id": "unique_id",
           "dev_cla": "device_class", "unit_of_meas": "unit_of_measurement", "pl_on": "payload_on", "pl_off": "payload_off",
           "pl_prs": "payload_press", "pl_lock": "payload_lock", "pl_unlk": "payload_unlock", "pl_open": "payload_open",
           "pl_cls": "payload_close", "pl_stop": "payload_stop", "avty_t": "availability_topic", "json_attr_t":
           "json_attributes_topic", "stat_val_tpl": "state_value_template", "min": "min", "max": "max", "ops": "options",
           "bri_cmd_t": "brightness_command_topic", "dev": "device", "name": "name", "schema": "schema"}


def _ha_config(topic, raw):
    try:
        c = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(c, dict):
        return None
    c = {HA_ABBR.get(k, k): v for k, v in c.items()}
    base = c.get("~", "")
    for k, v in list(c.items()):
        if isinstance(v, str) and k.endswith("_topic"):
            c[k] = v.replace("~", base) if v.startswith("~") or v.endswith("~") else v
    parts = topic.split("/")
    c["_component"] = parts[1] if len(parts) > 2 else "sensor"
    dev = c.get("device") or {}
    devname = dev.get("name") if isinstance(dev, dict) else ""
    nm = c.get("name")
    c["_name"] = " ".join(x for x in (devname, nm) if x) if nm is not None else (devname or c.get("unique_id") or topic)
    return c


def _mq_message(topic, payload, retained):
    with MQ["lock"]:
        if topic.startswith("homeassistant/") and topic.endswith("/config"):
            if not payload:
                MQ["configs"].pop(topic, None)
            else:
                c = _ha_config(topic, payload.decode("utf-8", "replace"))
                if c:
                    MQ["configs"][topic] = c
            return
        if len(MQ["values"]) > 5000 and topic not in MQ["values"]:
            return
        before = MQ["values"].get(topic)
        value = payload[:2000].decode("utf-8", "replace")
        MQ["values"][topic] = value
        if before is None or before == value:
            return
        watchers = [c for c in MQ["configs"].values() if c.get("state_topic") == topic]
    for c in watchers:                  # a device changed: event jobs and safety sensors hear it at once (0.50)
        old_state = _template_value(c.get("value_template") or c.get("state_value_template"), before)
        new_state = _template_value(c.get("value_template") or c.get("state_value_template"), value)
        if old_state != new_state and not isinstance(new_state, (dict, list)):
            emit_event("device", c["_name"], str(new_state).lower(), "mqtt")


def mqtt_start():
    c = svc_conf("mqtt")
    if not c or not feature_on("mqtt"):
        return
    if MQ["client"] and MQ["client"].alive:
        return

    def run():
        delay = 5
        while svc_ready("mqtt"):
            conf = svc_conf("mqtt")
            cl = MQTT(conf["host"], conf.get("port") or 1883, conf.get("user", ""), conf.get("password", ""))
            cl.on_message = _mq_message
            try:
                cl.connect()
                MQ.update(client=cl, error="")
                cl.subscribe("#")
                delay = 5
                cl.loop()
            except Exception as e:   # noqa: BLE001 - the broker restarted, the network dropped: try again
                MQ["error"] = str(e)[:200]
            cl.close()
            time.sleep(delay)
            delay = min(300, delay * 2)
        MQ["client"] = None
    MQ["thread"] = threading.Thread(target=run, daemon=True, name="mqtt")
    MQ["thread"].start()


EXTRA_STARTUP.append(lambda cfg: mqtt_start())


def _template_value(tpl, raw):
    if not tpl:
        return raw
    m = re.search(r"value_json(?:\.(\w+)|\[['\"]([^'\"]+)['\"]\])", tpl)
    if not m:
        return raw
    try:
        v = json.loads(raw)
        return v.get(m.group(1) or m.group(2)) if isinstance(v, dict) else raw
    except ValueError:
        return raw


def mqtt_entities():
    with MQ["lock"]:
        configs, values = dict(MQ["configs"]), dict(MQ["values"])
    out = []
    for t, c in configs.items():
        st = c.get("state_topic")
        raw = values.get(st) if st else None
        state = _template_value(c.get("value_template") or c.get("state_value_template"), raw) if raw is not None else None
        if isinstance(state, (dict, list)):
            state = json.dumps(state)[:120]
        out.append({"name": c["_name"], "kind": c["_component"], "state": state, "unit": c.get("unit_of_measurement", ""),
                    "can_set": bool(c.get("command_topic")), "_topic": t})
    return sorted(out, key=lambda e: (e["kind"], e["name"].lower()))


def _mq_find(name):
    ents = mqtt_entities()
    want = str(name or "").lower().strip()
    e = next((x for x in ents if x["name"].lower() == want), None) or next((x for x in ents if want and want in x["name"].lower()), None)
    if not e:
        raise ValueError(f"no device called {name}: " + ", ".join(x["name"] for x in ents[:40]))
    return e, MQ["configs"][e["_topic"]]


def mqtt_set(name, value):
    e, c = _mq_find(name)
    topic = c.get("command_topic")
    if not topic:
        raise ValueError(f"{e['name']} can't be set (it only reports)")
    v = str(value if value is not None else "").strip()
    low = v.lower()
    kind = e["kind"]
    if kind in ("switch", "light", "fan", "siren", "humidifier"):
        on = low in ("on", "true", "1", "yes", "turn on")
        if c.get("schema") == "json":
            payload = json.dumps({"state": "ON" if on else "OFF"})
        else:
            payload = c.get("payload_on", "ON") if on else c.get("payload_off", "OFF")
    elif kind == "button":
        payload = c.get("payload_press", "PRESS")
    elif kind == "lock":
        payload = c.get("payload_lock", "LOCK") if low in ("lock", "on", "locked") else c.get("payload_unlock", "UNLOCK")
    elif kind == "cover":
        payload = {"open": c.get("payload_open", "OPEN"), "close": c.get("payload_close", "CLOSE"),
                   "stop": c.get("payload_stop", "STOP")}.get(low)
        if payload is None:
            raise ValueError("cover: open, close or stop")
    elif kind == "number":
        try:
            n = float(v)
        except ValueError:
            raise ValueError("a number")
        if "min" in c and n < float(c["min"]) or "max" in c and n > float(c["max"]):
            raise ValueError(f"between {c.get('min')} and {c.get('max')}")
        payload = v
    elif kind == "select":
        opts = c.get("options") or []
        if opts and v not in opts:
            raise ValueError("one of: " + ", ".join(opts))
        payload = v
    else:
        payload = v
    if not MQ["client"] or not MQ["client"].alive:
        raise RuntimeError("not connected to the MQTT broker" + (f" ({MQ['error']})" if MQ["error"] else ""))
    MQ["client"].publish(topic, payload)
    timeline_add("home", f"MQTT: {e['name']} → {payload}", topic)
    return {"device": e["name"], "sent": payload}


def tool_mqtt(args):
    svc_need("mqtt")
    action = str(args.get("action") or "list").lower()
    if action == "list":
        ents = [{k: v for k, v in e.items() if not k.startswith("_")} for e in mqtt_entities()]
        q = str(args.get("name") or "").lower()
        if q:
            ents = [e for e in ents if q in e["name"].lower()]
        return {"devices": ents[:150], "connected": bool(MQ["client"] and MQ["client"].alive)}, f"{len(ents)} MQTT device(s)"
    if action == "state":
        e, _ = _mq_find(args.get("name"))
        return {k: v for k, v in e.items() if not k.startswith("_")}, f"{e['name']}: {e['state']}"
    if action == "set":
        r = mqtt_set(args.get("name"), args.get("value"))
        return r, f"{r['device']}: {r['sent']}"
    raise ValueError("action: list, state, set")


def _mqtt_security(name, args):
    if name != "mqtt" or str((args or {}).get("action") or "") != "set":
        return False
    try:
        e, _ = _mq_find((args or {}).get("name"))
    except ValueError:
        return False
    return e["kind"] in ("lock", "alarm_control_panel", "siren", "cover") and bool(
        SECURITY_WORDS.search(e["name"]) or e["kind"] in ("lock", "alarm_control_panel"))


APPROVAL_CHECKS.append(_mqtt_security)


def _mqtt_test(c):
    cl = MQTT(c["host"], c.get("port") or 1883, c.get("user", ""), c.get("password", ""))
    cl.connect(timeout=8)
    cl.close()
    threading.Timer(1, mqtt_start).start()
    return {"connected": True}


service("mqtt", "MQTT (Zigbee2MQTT, ESPHome, Tasmota…)", "Stella sees and controls the devices on your MQTT broker "
        "that announce themselves (Zigbee2MQTT, ESPHome, Tasmota, Shelly…), without Home Assistant. Locks, garage doors "
        "and alarms ask you first.",
        [{"name": "host", "label": "Broker address (host name or IP)", "placeholder": "192.168.1.10"},
         {"name": "port", "label": "Port", "placeholder": "1883", "optional": True},
         {"name": "user", "label": "User name", "optional": True},
         {"name": "password", "label": "Password", "secret": True, "optional": True}],
        _mqtt_test, "docs/integrations.md#mqtt")
_svc_filter("mqtt", "mqtt")
SERVER_TOOLS["mqtt"] = (tool_mqtt, _fn(
    "mqtt", "Devices on the user's MQTT broker (Zigbee2MQTT, ESPHome, Tasmota, Shelly…). If a device is also in Home "
            "Assistant, use Home Assistant's tools for it instead. action=list (optional name to "
            "filter), state (name), set (name + value: on/off for switches and lights, a number, an option, "
            "open/close/stop for covers, press for buttons, lock/unlock).",
    {"action": _p("list | state | set"), "name": _p("The device's name (or part of it)"), "value": _p("For set")},
    ["action"]))
CHANGING_TOOLS.add("mqtt")
TOOL_GROUPS["mqtt"] = ["mqtt"]
TOOL_TRIGGERS["mqtt"] = re.compile(r"\b(mqtt|zigbee|esphome|tasmota|shelly|sensors?|temperature|humidity|switch|plugs?|"
                                   r"lights?|lamps?|fan|turn (on|off)|switch (on|off)|motion|doors?|windows?|locks?|unlock)\b", re.I)


# ---- music and video: Navidrome (Subsonic) and Jellyfin --------------------------------------------------------------
def _subsonic(c, method, **params):
    import hashlib
    salt = uuid.uuid4().hex[:10]
    q = {"u": c["user"], "t": hashlib.md5((c["password"] + salt).encode()).hexdigest(), "s": salt, "v": "1.16.1",
         "c": "stellai", "f": "json", **params}
    return f"{c['url']}/rest/{method}?" + urllib.parse.urlencode(q)


def subsonic(c, method, **params):
    r = svc_http("GET", _subsonic(c, method, **params)) or {}
    r = r.get("subsonic-response") or {}
    if r.get("status") != "ok":
        raise RuntimeError("the music server said: " + str((r.get("error") or {}).get("message") or "no"))
    return r


def _jf_headers(c):
    return {"Authorization": f'MediaBrowser Client="StellAI", Device="StellAI", DeviceId="stellai", Version="1", Token="{c["key"]}"'}


def jellyfin(c, path):
    return svc_http("GET", c["url"] + path, headers=_jf_headers(c))


def _jf_user(c):
    users = jellyfin(c, "/Users") or []
    u = next((x for x in users if c.get("user") and x.get("Name", "").lower() == c["user"].lower()), None) or \
        next((x for x in users if (x.get("Policy") or {}).get("IsAdministrator")), None) or (users[0] if users else None)
    if not u:
        raise RuntimeError("Jellyfin has no users")
    return u["Id"]


def media_search(query, kind="any", limit=20):
    out = []
    if svc_ready("navidrome") and kind in ("any", "music", "song", "album", "artist"):
        c = svc_conf("navidrome")
        r = (subsonic(c, "search3", query=query, songCount=limit, albumCount=8, artistCount=5).get("searchResult3") or {})
        for s in r.get("song", []):
            out.append({"id": f"navidrome:song:{s['id']}", "kind": "song", "title": s.get("title"), "by": s.get("artist"),
                        "album": s.get("album"), "seconds": s.get("duration")})
        for a in r.get("album", []):
            out.append({"id": f"navidrome:album:{a['id']}", "kind": "album", "title": a.get("name"), "by": a.get("artist"),
                        "songs": a.get("songCount")})
    if svc_ready("jellyfin") and kind in ("any", "video", "movie", "episode", "series", "music", "song"):
        c = svc_conf("jellyfin")
        types = {"movie": "Movie", "episode": "Episode", "series": "Series", "video": "Movie,Episode,Series",
                 "music": "Audio,MusicAlbum", "song": "Audio"}.get(kind, "Movie,Episode,Series,Audio,MusicAlbum")
        q = urllib.parse.urlencode({"searchTerm": query, "Recursive": "true", "IncludeItemTypes": types, "Limit": limit,
                                    "Fields": "ProductionYear"})
        for it in (jellyfin(c, f"/Users/{_jf_user(c)}/Items?{q}") or {}).get("Items", []):
            out.append({"id": f"jellyfin:{it['Type'].lower()}:{it['Id']}", "kind": it["Type"].lower(), "title": it.get("Name"),
                        "by": it.get("SeriesName") or it.get("AlbumArtist") or "", "year": it.get("ProductionYear")})
    return out


def media_playlist(ref, shuffle=False):
    """[{src, title, kind}] the screens can play for one search result (an album becomes its songs)."""
    m = re.fullmatch(r"(navidrome|jellyfin):(\w+):([\w-]{1,80})", str(ref or ""))
    if not m:
        raise ValueError("which one? an id from media search, like navidrome:album:…")
    svc, kind, mid = m.groups()
    items = []
    if svc == "navidrome":
        c = svc_need("navidrome")
        if kind == "album":
            for s in (subsonic(c, "getAlbum", id=mid).get("album") or {}).get("song", []):
                items.append({"src": f"/media/navidrome/{s['id']}", "title": f"{s.get('title')} · {s.get('artist')}", "kind": "audio",
                              "art": f"/media/art/navidrome/{s.get('coverArt') or s['id']}"})
        else:
            s = subsonic(c, "getSong", id=mid).get("song") or {}
            items.append({"src": f"/media/navidrome/{mid}", "title": f"{s.get('title', '')} · {s.get('artist', '')}", "kind": "audio",
                          "art": f"/media/art/navidrome/{s.get('coverArt') or mid}"})
    else:
        c = svc_need("jellyfin")
        uid = _jf_user(c)
        if kind in ("musicalbum", "series", "season"):
            q = urllib.parse.urlencode({"ParentId": mid, "Recursive": "true", "IncludeItemTypes": "Audio,Episode",
                                        "SortBy": "ParentIndexNumber,IndexNumber,SortName"})
            children = (jellyfin(c, f"/Users/{uid}/Items?{q}") or {}).get("Items", [])
        else:
            children = [jellyfin(c, f"/Users/{uid}/Items/{mid}") or {}]
        if kind in ("series", "season"):       # start at the first episode not watched yet
            first = next((n for n, it in enumerate(children) if not (it.get("UserData") or {}).get("Played")), 0)
            children = children[first:]
        for it in children[:200]:
            audio = it.get("Type") == "Audio"
            ud = it.get("UserData") or {}
            start = int((ud.get("PlaybackPositionTicks") or 0) / 10_000_000)
            items.append({"src": f"/media/jellyfin/{it['Id']}" + ("?audio=1" if audio else ""), "kind": "audio" if audio else "video",
                          "title": it.get("Name", "") + (f" · {it['SeriesName']}" if it.get("SeriesName") else ""),
                          "art": f"/media/art/jellyfin/{it['Id']}", "start": start if start > 30 and not ud.get("Played") else 0})
    if shuffle:
        import random
        random.shuffle(items)
    return items


def tool_media(args):
    action = str(args.get("action") or "search").lower()
    if not (svc_ready("navidrome") or svc_ready("jellyfin")):
        raise RuntimeError("no music or video server is set up (Settings → Integrations)")
    if action == "search":
        r = media_search(str(args.get("query") or ""), str(args.get("kind") or "any"))
        return {"results": r[:30]}, f"Found {len(r)}"
    if action == "play":
        ref = args.get("id")
        if not ref and args.get("query"):
            found = media_search(str(args["query"]), str(args.get("kind") or "any"))
            if not found:
                raise ValueError("nothing matched")
            ref = found[0]["id"]
        items = media_playlist(ref, bool(args.get("shuffle")))
        if not items:
            raise ValueError("that has nothing to play")
        show, room = show_on_screen({"what": "media", "items": items, "room": args.get("room") or "",
                                     "title": items[0]["title"] if len(items) == 1 else str(args.get("title") or "")})
        return {"playing": len(items), "first": items[0]["title"], "room": room or "all"}, f"Playing {items[0]['title']}"
    if action == "stop":
        screen_back(args.get("room") or "")
        return {"stopped": True}, "Stopped"
    if action in ("pause", "resume", "next", "previous", "volume"):
        room = " ".join(str(args.get("room") or "").split())[:40]
        value = ""
        if action == "volume":
            try:
                value = str(max(0, min(100, int(float(args.get("value"))))))
            except (TypeError, ValueError):
                raise ValueError("volume: a number from 0 to 100")
        AVATAR_BUS.post({"state": "media", "room": room, "text": f"{action} {value}".strip(), "source": "media",
                         "device": "server"})
        return {"sent": action, "room": room or "all"}, {"pause": "Paused", "resume": "Playing again", "next": "Next",
                                                         "previous": "Back one", "volume": f"Volume {value}%"}[action]
    if action == "now_playing":
        now = media_now()
        if not now:
            return {"playing": None}, "Nothing is playing"
        return {"playing": now}, "; ".join(f"{v['title']}" + (f" ({k})" if k else "") + (" (paused)" if v.get("paused") else "")
                                           for k, v in now.items())
    raise ValueError("action: search, play, stop, pause, resume, next, previous, volume, now_playing")


MEDIA_NOW = {"rooms": {}, "lock": threading.Lock()}


def media_now():
    """What each screen is playing, as the screens last said (within the last minute)."""
    with MEDIA_NOW["lock"]:
        return {k: {kk: vv for kk, vv in v.items() if kk != "at"} for k, v in MEDIA_NOW["rooms"].items()
                if time.time() - v["at"] < 60}


def media_progress(d):
    """A screen says what it's playing and where it is; Jellyfin hears it too, so films resume where you stopped."""
    src = str(d.get("src") or "")
    room = " ".join(str(d.get("room") or "").split())[:40]
    with MEDIA_NOW["lock"]:
        if d.get("ended") and not d.get("next"):
            MEDIA_NOW["rooms"].pop(room, None)
        else:
            MEDIA_NOW["rooms"][room] = {"title": str(d.get("title") or "")[:160], "index": int(d.get("index") or 0) + 1,
                                        "count": int(d.get("count") or 1), "seconds": int(d.get("seconds") or 0),
                                        "paused": bool(d.get("paused")), "at": time.time()}
    m = re.fullmatch(r"/media/jellyfin/([\w-]{1,80})(\?audio=1)?", src)
    if m and svc_ready("jellyfin"):
        c = svc_conf("jellyfin")
        body = {"ItemId": m.group(1), "PositionTicks": int(float(d.get("seconds") or 0) * 10_000_000),
                "IsPaused": bool(d.get("paused")), "CanSeek": True}
        try:
            svc_http("POST", c["url"] + ("/Sessions/Playing/Stopped" if d.get("ended") else "/Sessions/Playing/Progress"),
                     headers=_jf_headers(c), body=body, timeout=10)
        except RuntimeError as e:
            log(f"jellyfin progress: {e}")


service("navidrome", "Navidrome (music)", "Stella finds and plays your own music (Navidrome or any Subsonic server) "
        "on the avatar screens.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:4533"},
         {"name": "user", "label": "User name"}, {"name": "password", "label": "Password", "secret": True}],
        lambda c: {"ok": bool(subsonic(c, "ping"))}, "docs/integrations.md#navidrome-and-jellyfin")
service("jellyfin", "Jellyfin (films, shows, music)", "Stella finds and plays your films, episodes and music from "
        "Jellyfin on the TVs and projectors.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:8096"},
         {"name": "key", "label": "API key (Dashboard → API Keys)", "secret": True},
         {"name": "user", "label": "Whose library (user name, optional)", "optional": True}],
        lambda c: {"server": (jellyfin(c, "/System/Info") or {}).get("ServerName", "")}, "docs/integrations.md#navidrome-and-jellyfin")
TOOL_FILTERS.append(lambda data, name: (svc_ready("navidrome") or svc_ready("jellyfin")) if name == "media" else True)
SERVER_TOOLS["media"] = (tool_media, _fn(
    "media", "The user's own music and video (Navidrome, Jellyfin): action=search (query, kind: music, song, album, "
             "movie, episode, series, video), play (id from search, or query; on the avatar screens: room; shuffle; "
             "a series starts at the next unwatched episode and films resume where they were stopped), stop, pause, "
             "resume, next, previous, volume (value 0-100), now_playing (all take room).",
    {"action": _p("search | play | stop"), "query": _p("What to find"), "kind": _p("music | song | album | movie | episode | series | video"),
     "id": _p("For play: a search result's id"), "room": _p("Which room's screen"), "shuffle": _p("For play", "boolean"),
     "title": _p("For play: a title for the screen"), "value": _p("For volume: 0-100", "number")},
    ["action"]))
TOOL_GROUPS["media"] = ["media"]
TOOL_TRIGGERS["media"] = re.compile(r"\b(play(ing)?|music|songs?|album|artist|playlist|movie|film|episode|series|watch|"
                                    r"listen|jellyfin|navidrome|put on|pause|resume|skip|next (song|track|episode)|volume|"
                                    r"louder|quieter|turn (it )?(up|down))\b", re.I)


def _media_upstream(svc, mid, audio=False):
    if svc == "navidrome":
        c = svc_need("navidrome")
        return _subsonic(c, "stream", id=mid), {}
    c = svc_need("jellyfin")
    path = f"/Audio/{mid}/stream?static=true" if audio else f"/Videos/{mid}/stream?static=true"
    return c["url"] + path, _jf_headers(c)


def _media_routes(routes, cfg, chats):
    @routes.add("GET", R(r"/media/(navidrome|jellyfin)/([\w-]{1,80})"))   # streamed through (seeking works)
    def get_media(self, path, m):
        try:
            url, headers = _media_upstream(m.group(1), m.group(2), "audio=1" in (urlparse(self.path).query or ""))
        except RuntimeError as e:
            return self.send_json(404, {"error": str(e)})
        h = {"User-Agent": "StellAI", **headers}
        if self.headers.get("Range"):
            h["Range"] = self.headers["Range"]
        try:
            up = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30)
        except urllib.error.HTTPError as e:
            return self.send_json(e.code, {"error": "the media server said no"})
        except (urllib.error.URLError, OSError) as e:
            return self.send_json(502, {"error": str(e)})
        with up:
            self.send_response(up.status)
            for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                if up.headers.get(k):
                    self.send_header(k, up.headers[k])
            self.end_headers()
            try:
                while True:
                    chunk = up.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    @routes.add("GET", R(r"/media/art/(navidrome|jellyfin)/([\w-]{1,80})"))
    def get_art(self, path, m):
        try:
            if m.group(1) == "navidrome":
                data, ctype = svc_http("GET", _subsonic(svc_need("navidrome"), "getCoverArt", id=m.group(2), size=600), raw=True)
            else:
                c = svc_need("jellyfin")
                data, ctype = svc_http("GET", f"{c['url']}/Items/{m.group(2)}/Images/Primary?maxWidth=800",
                                       headers=_jf_headers(c), raw=True)
        except RuntimeError as e:
            return self.send_json(404, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", ctype or "image/jpeg")
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


    @routes.add("POST", "/media/now")    # the screens: {room, src, title, index, count, seconds, paused, ended}
    def post_media_now(self, path, m):
        threading.Thread(target=media_progress, args=(json_body(self),), daemon=True).start()
        return self.send_json(200, {"ok": True})


EXTRA_ROUTES.append(_media_routes)


# ---- chatting from Matrix and Signal -------------------------------------------------------------------------------------
CHAT_BRIDGES = {"threads": {}, "matrix_since": "", "seen": set()}


def bridge_reply(network, sender, text, people_map):
    """Runs Stella on one incoming message in that sender's own chat, and returns her answer."""
    cid = f"{network}-" + re.sub(r"[^\w]", "", hashlib_hex(sender))[:16]
    ts = _reply_ts(cid)
    if _reply_conversation(cid) is None:
        CHATS.sync(0, [{"id": cid, "title": f"{network.capitalize()}: {sender}"[:60], "created_at": ts, "updated_at": ts,
                        "mode": ""}], [])
    CHATS.sync(0, [], [{"id": str(uuid.uuid4()), "conv_id": cid, "role": "user", "text": str(text)[:8000], "created_at": ts,
                        "updated_at": ts, "deleted": False}])
    data = {"client": "web", "fresh": False, "auto_level": "auto", "via": network,
            "now_line": "Current time: " + time.strftime("%A %Y-%m-%d %H:%M") + f" (this server's time). The user is "
                        f"writing from {network.capitalize()}: answer in plain text, no pictures or buttons."}
    data["profile"] = people_map.get(sender) or "guest"
    errors = []
    start_reply(cid, data, lambda ev: errors.append(ev.get("error")) if ev.get("type") == "done" and ev.get("error") else None)
    reply = next((m["text"] for m in reversed(_reply_messages(cid)) if m["role"] == "assistant"), "")
    reply = re.sub(r"!\[[^\]]*\]\(image:[0-9a-f]+\)", "(a picture: open StellAI to see it)", reply)
    return ("Sorry, something went wrong: " + errors[0]) if errors and not reply else reply


def hashlib_hex(s):
    import hashlib
    return hashlib.sha256(str(s).encode()).hexdigest()


def _allowed(conf):
    """{sender: profile id} from '@you:example.org=owner, +15551234567=Sam, @friend:example.org'.
    =owner (or your name or user name) is you; =Name or =username ties one to a person; no name: a guest (0.49)."""
    out = {}
    people = people_settings()["profiles"]
    users = accounts_settings()["users"]
    for part in re.split(r"[,\n]", conf.get("allowed") or ""):
        part = part.strip()
        if not part:
            continue
        who, _, person = part.partition("=")
        want = person.strip().lower()
        pid = "guest"
        if want:
            p = next((x for x in people if x["name"].lower() == want or (x["role"] == "owner" and want == "owner")), None)
            uid = next((k for k, v in users.items() if v["username"] == want), None)
            pid = p["id"] if p else uid or "guest"
        out[who.strip()] = pid
    return out


def matrix(c, method, path, body=None, timeout=40):
    return svc_http(method, c["url"] + "/_matrix/client/v3" + path, headers={"Authorization": "Bearer " + c["token"]},
                    body=body, timeout=timeout)


def _matrix_loop():
    me = ""
    while svc_ready("matrix"):
        c = svc_conf("matrix")
        try:
            if not me:
                me = (matrix(c, "GET", "/account/whoami") or {}).get("user_id", "")
            since = CHAT_BRIDGES["matrix_since"]
            q = urllib.parse.urlencode({"timeout": 30000, **({"since": since} if since else
                                                              {"filter": json.dumps({"room": {"timeline": {"limit": 1}}})})})
            r = matrix(c, "GET", f"/sync?{q}", timeout=45) or {}
            first = not since
            CHAT_BRIDGES["matrix_since"] = r.get("next_batch", since)
            allowed = _allowed(c)
            rooms = r.get("rooms") or {}
            for rid, inv in (rooms.get("invite") or {}).items():
                inviter = next((e.get("sender") for e in (inv.get("invite_state") or {}).get("events", [])
                                if e.get("type") == "m.room.member" and (e.get("content") or {}).get("membership") == "invite"), "")
                if inviter in allowed:
                    matrix(c, "POST", f"/join/{urllib.parse.quote(rid)}", {})
            if first:
                continue                 # don't answer what was said before StellAI was listening
            for rid, room in (rooms.get("join") or {}).items():
                for ev in (room.get("timeline") or {}).get("events", []):
                    sender, content = ev.get("sender"), ev.get("content") or {}
                    if ev.get("type") == "m.room.encrypted" and sender in allowed and rid not in CHAT_BRIDGES.setdefault("e2e_warned", set()):
                        CHAT_BRIDGES["e2e_warned"].add(rid)     # she can't read it: say how, once per room (0.50)
                        alert_add("Stella can't read an encrypted Matrix room",
                                  "Run Pantalaimon and use its address as the homeserver in Settings → Integrations → "
                                  "Matrix, with her user name and password (docs/integrations.md#matrix-and-signal).",
                                  kind="integration")
                    if ev.get("type") != "m.room.message" or sender == me or content.get("msgtype") != "m.text":
                        continue
                    if sender not in allowed or ev.get("event_id") in CHAT_BRIDGES["seen"]:
                        continue
                    CHAT_BRIDGES["seen"].add(ev.get("event_id"))
                    _bridge_room(sender, rid)
                    bridge_handle("matrix", sender, content.get("body", ""), allowed,
                                  lambda text, rid=rid: matrix_send(rid, text))
        except Exception as e:   # noqa: BLE001
            log(f"matrix: {e}")
            time.sleep(15)


def _signal_loop():
    while svc_ready("signal"):
        c = svc_conf("signal")
        try:
            r = svc_http("GET", f"{c['url']}/v1/receive/{urllib.parse.quote(c['number'])}", timeout=40) or []
            allowed = _allowed(c)
            for item in r if isinstance(r, list) else []:
                env = item.get("envelope") or {}
                sender = env.get("sourceNumber") or env.get("source") or ""
                msg = (env.get("dataMessage") or {}).get("message")
                if not msg or sender not in allowed:
                    continue
                bridge_handle("signal", sender, msg, allowed, lambda text, to=sender: signal_send(to, text))
        except Exception as e:   # noqa: BLE001
            log(f"signal: {e}")
            time.sleep(15)
        time.sleep(2)


def matrix_send(room_id, text):
    c = svc_need("matrix")
    matrix(c, "PUT", f"/rooms/{urllib.parse.quote(room_id)}/send/m.room.message/{uuid.uuid4().hex}",
           {"msgtype": "m.text", "body": str(text)[:30000]})


def matrix_send_image(room_id, jpeg, name="picture"):
    c = svc_need("matrix")
    up = svc_http("POST", c["url"] + "/_matrix/media/v3/upload?filename=picture.jpg",
                  headers={"Authorization": "Bearer " + c["token"]}, form=(jpeg, "image/jpeg")) or {}
    if up.get("content_uri"):
        matrix(c, "PUT", f"/rooms/{urllib.parse.quote(room_id)}/send/m.room.message/{uuid.uuid4().hex}",
               {"msgtype": "m.image", "body": str(name)[:100] + ".jpg", "url": up["content_uri"],
                "info": {"mimetype": "image/jpeg", "size": len(jpeg)}})


def signal_send(number, text, image=None):
    c = svc_need("signal")
    body = {"message": str(text)[:6000], "number": c["number"], "recipients": [number]}
    if image:
        body["base64_attachments"] = ["data:image/jpeg;base64," + base64.b64encode(image).decode()]
    svc_http("POST", f"{c['url']}/v2/send", body=body)


def _bridge_room(sender, room_id):
    """The room each person talks to Stella in, so alerts can go back there."""
    rooms = _read_json("chat-bridges.json", {})
    if rooms.get(sender) != room_id:
        rooms[sender] = room_id
        _write_json("chat-bridges.json", rooms)


APPROVAL_REPLY = re.compile(r"^\s*(yes|yep|ok(ay)?|approve[d]?|go ahead|do it|no|nope|deny|denied|don'?t|stop)\b[\s,.!]*([0-9a-f]{4})?\s*[.!]?\s*$", re.I)


def pending_approvals():
    with CHATS.lock:
        return [{"id": r[0], "title": r[1]} for r in CHATS.db.execute(
            "SELECT id, title FROM approvals WHERE status='pending' AND expires_at>? ORDER BY created_at DESC", (_now_ms(),))]


def bridge_handle(network, sender, text, people_map, send):
    """One incoming message: a yes/no to a waiting request (owner only), or a reply from Stella in a thread of its
    own, so a reply that waits for your OK doesn't stop the next message (your "yes") from coming in."""
    m = APPROVAL_REPLY.match(str(text or ""))
    if m and people_map.get(sender) == "owner":    # only your own account answers requests for your OK
        pend = pending_approvals()
        code = (m.group(3) or "").lower()
        pick = [p for p in pend if p["id"].startswith(code)] if code else pend
        if pick and (code or len(pend) == 1):
            yes = m.group(1).lower() not in ("no", "nope", "deny", "denied", "don't", "dont", "stop")
            approval_decide(pick[0]["id"], yes, by=network)
            return send(("Approved: " if yes else "Declined: ") + pick[0]["title"])
        if len(pend) > 1 and not code:
            return send("Which one? Reply yes or no with its code:\n" + "\n".join(f"{p['id'][:4]}: {p['title']}" for p in pend[:6]))

    def run():
        try:
            send(bridge_reply(network, sender, text, people_map))
        except Exception as e:   # noqa: BLE001
            log(f"{network}: {e}")
    threading.Thread(target=run, daemon=True, name=f"{network}-reply").start()


def _bridges_notify(title, text, kind, urgent, image=None):
    """Alerts and requests for your OK also go to your own Matrix or Signal chat with Stella, if you chose one."""
    msg = title + (f"\n{text}" if text else "")
    if kind == "approval":
        pend = pending_approvals()
        if pend:
            msg += f"\nReply yes or no (code {pend[0]['id'][:4]})."
    image = image or NOTIFY_IMAGES.pop(title, None)
    if svc_ready("signal") and svc_conf("signal").get("alerts_to"):
        signal_send(svc_conf("signal")["alerts_to"], msg, image)
    if svc_ready("matrix") and svc_conf("matrix").get("alerts_to"):
        room = _read_json("chat-bridges.json", {}).get(svc_conf("matrix")["alerts_to"])
        if room:
            matrix_send(room, msg)
            if image:
                matrix_send_image(room, image, title)
        else:
            log("matrix: no room with the alerts person yet (they write to Stella once first)")


NOTIFY_SENDERS.append(lambda title, text, kind, urgent: threading.Thread(
    target=lambda: _safe_notify(title, text, kind, urgent), daemon=True).start())


def _safe_notify(*a):
    try:
        _bridges_notify(*a)
    except Exception as e:   # noqa: BLE001
        log(f"chat alerts: {e}")


def chat_bridges_start(cfg=None):
    for sid, fn in (("matrix", _matrix_loop), ("signal", _signal_loop)):
        t = CHAT_BRIDGES["threads"].get(sid)
        if svc_ready(sid) and not (t and t.is_alive()):
            CHAT_BRIDGES["threads"][sid] = threading.Thread(target=fn, daemon=True, name=sid)
            CHAT_BRIDGES["threads"][sid].start()


EXTRA_STARTUP.append(chat_bridges_start)


def _matrix_test(c):
    if not c.get("token"):              # sign in with her user name and password (through Pantalaimon for encrypted rooms)
        if not (c.get("user") and c.get("password")):
            raise ValueError("give Stella's access token, or her user name and password")
        r = svc_http("POST", c["url"] + "/_matrix/client/v3/login",
                     body={"type": "m.login.password", "identifier": {"type": "m.id.user", "user": c["user"]},
                           "password": c["password"], "initial_device_display_name": "StellAI"}) or {}
        if not r.get("access_token"):
            raise RuntimeError("the homeserver didn't sign her in")
        c["token"] = r["access_token"]
    c["password"] = ""                  # only the token is kept
    who = matrix(c, "GET", "/account/whoami") or {}
    if not who.get("user_id"):
        raise RuntimeError("the homeserver didn't say who this account is")
    threading.Timer(1, chat_bridges_start).start()
    return {"account": who["user_id"]}


def _signal_test(c):
    about = svc_http("GET", c["url"] + "/v1/about") or {}
    threading.Timer(1, chat_bridges_start).start()
    return {"version": about.get("version", "")}


service("matrix", "Matrix (Element)", "Chat with Stella from Element or any Matrix app. Make an account for her on "
        "your homeserver and invite her to a room from an allowed account. For encrypted rooms, run Pantalaimon and use "
        "its address as the homeserver, with her user name and password.",
        [{"name": "url", "label": "Homeserver address (or Pantalaimon's, for encrypted rooms)", "placeholder": "https://matrix.example.org"},
         {"name": "token", "label": "Stella's access token (or leave it empty and sign her in below)", "secret": True, "optional": True},
         {"name": "user", "label": "Stella's user name (to sign in)", "optional": True, "placeholder": "stella"},
         {"name": "password", "label": "Stella's password (used once to sign in, not kept)", "secret": True, "optional": True},
         {"name": "allowed", "label": "Who may talk to her (comma-separated: =owner is you, =Name ties one to a person, the rest are guests)",
          "placeholder": "@you:example.org=owner, @kid:example.org=Sam"},
         {"name": "alerts_to", "label": "Send alerts and requests for your OK to (your Matrix ID, optional)",
          "placeholder": "@you:example.org", "optional": True}],
        _matrix_test, "docs/integrations.md#matrix-and-signal")
service("signal", "Signal", "Chat with Stella from Signal, through a signal-cli REST API container with its own "
        "phone number.",
        [{"name": "url", "label": "signal-cli REST API address", "placeholder": "http://192.168.1.10:8080"},
         {"name": "number", "label": "Stella's Signal number", "placeholder": "+15551234567"},
         {"name": "allowed", "label": "Who may talk to her (numbers, comma-separated: =owner is you, =Name ties one to a person, the rest are guests)",
          "placeholder": "+15557654321=owner, +15550001111=Sam"},
         {"name": "alerts_to", "label": "Send alerts and requests for your OK to (your number, optional)",
          "placeholder": "+15557654321", "optional": True}],
        _signal_test, "docs/integrations.md#matrix-and-signal")
