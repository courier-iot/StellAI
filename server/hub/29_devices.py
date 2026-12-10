# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Devices: plug-and-play hardware, robot arms first (0.45) --------------------------------------------------------
# Anything that speaks the StellAI device protocol (docs/devices.md) can be plugged into the server by USB or reached
# over the network, and Stella can use it: a robot arm and its gripper, switches, sensors, a display, a pump… The
# device says what it is and what it can do when it connects ("hello": its joints with their limits, its gripper,
# named poses, its own actions with their parameters, its sensors), so a home-made ESP32 arm and a commercial arm
# (through a small bridge program that speaks the same protocol) are driven the same way.
#
# Protocol: one JSON object per line, both ways, 115200 baud on USB serial or a TCP connection (port 7777 by default).
#   host → device: {"id": 7, "cmd": "hello" | "state" | "move" | "grip" | "home" | "stop" | "release" | "action" |
#                   "ping", …}
#   device → host: {"hello": {...}} · {"id": 7, "ok": true, …} · {"id": 7, "ok": false, "error": "…"} ·
#                  {"event": "done", "id": 7} · {"event": "state", "state": {...}} · {"event": "log", "text": "…"}
#
# Safety ("free within limits"): Stella moves things on her own, but never past each joint's limits (the device's,
# narrowed in Settings → Hardware), never faster than the speed cap, and never while the emergency stop is on. The
# stop is on every screen (web chat, avatar screens, phone, StellAI window) and works even when Stella is busy; only
# a person can release it, never Stella. While connected, the server pings each device every second, and the
# firmware stops on its own if the pings stop (the server or the network died). Kids and guests can't use devices,
# and moves after outside content (a web page, an email) need an OK like other actions that change things.

import socket as _socket

DEVICE_PORT = 7777
DEVICE_BAUD = 115200
HW = {"links": {}, "lock": threading.Lock(), "estop": False, "estop_at": 0, "estop_by": "", "ports_seen": set(),
           "seq": 0, "started": False}
DEVICE_KINDS = ("arm", "gripper", "switch", "sensor", "display", "motor", "camera", "other")
DEVICE_USB_VENDORS = {"10c4", "1a86", "0403", "303a", "2341", "2a03", "1b4f", "239a", "16c0", "2e8a"}   # CP210x, CH34x,
# FTDI, Espressif, Arduino, Arduino.org, SparkFun, Adafruit, Teensy, Raspberry Pi (Pico): the usual microcontroller USB


def devices_settings():
    s = _read_json("hardware.json", {})
    s.setdefault("known", {})            # id -> {name, address, limits: {joint: [min, max]}, speed, poses, off}
    s.setdefault("network", [])          # ["192.168.1.60:7777", "arm.local"]
    s.setdefault("speed_cap", 50)        # % of each joint's top speed
    s.setdefault("auto_usb", True)       # try microcontroller USB ports when they're plugged in
    return s


def save_devices_settings(s):
    _write_json("hardware.json", s)


# ---- links: USB serial and TCP ------------------------------------------------------------------------------------
class _SerialLink:
    """USB serial, standard library only on Linux/macOS (termios); pyserial on Windows when it's installed."""

    def __init__(self, path, baud=DEVICE_BAUD):
        self.path, self.fd, self.ser = path, None, None
        if os.name == "nt":
            import serial  # noqa: F401 - pyserial: windows/requirements.txt
            self.ser = serial.Serial(path, baud, timeout=0.2, write_timeout=1)
            return
        import termios
        import tty
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        attrs = termios.tcgetattr(self.fd)
        speed = getattr(termios, f"B{baud}", termios.B115200)
        attrs[4] = attrs[5] = speed
        attrs[2] |= termios.CLOCAL | termios.CREAD
        attrs[2] &= ~getattr(termios, "HUPCL", 0)        # don't reset boards each time the port closes
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        os.set_blocking(self.fd, False)

    def read(self):
        if self.ser:
            return self.ser.read(4096)
        import select
        r, _, _ = select.select([self.fd], [], [], 0.2)
        if not r:
            return b""
        data = os.read(self.fd, 4096)
        if not data:
            raise OSError("unplugged")
        return data

    def write(self, data):
        if self.ser:
            self.ser.write(data)
            return
        view = memoryview(data)
        end = time.time() + 2
        while view and time.time() < end:
            try:
                n = os.write(self.fd, view)
                view = view[n:]
            except BlockingIOError:
                time.sleep(0.01)
        if view:
            raise OSError("the device isn't reading")

    def close(self):
        try:
            if self.ser:
                self.ser.close()
            elif self.fd is not None:
                os.close(self.fd)
        except OSError:
            pass


class _TcpLink:
    def __init__(self, address):
        host, _, port = address.rpartition(":") if re.search(r":\d+$", address) else (address, "", str(DEVICE_PORT))
        self.path = address
        self.sock = _socket.create_connection((host.strip("[]"), int(port)), timeout=5)
        self.sock.settimeout(0.2)
        self.sock.setsockopt(_socket.IPPROTO_TCP, _socket.TCP_NODELAY, 1)

    def read(self):
        try:
            data = self.sock.recv(4096)
        except _socket.timeout:
            return b""
        if not data:
            raise OSError("disconnected")
        return data

    def write(self, data):
        self.sock.sendall(data)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class DeviceLink:
    """One connected device: reads its lines in a thread, matches answers to commands, keeps its last state."""

    def __init__(self, transport, address):
        self.t, self.address = transport, address
        self.info, self.state, self.log = {}, {}, []
        self.pending, self.done, self.lock = {}, {}, threading.Lock()
        self.alive, self.last_seen, self.hello_at = True, time.time(), 0
        self.buf = b""
        threading.Thread(target=self._reader, daemon=True, name=f"device {address}").start()

    @property
    def id(self):
        return device_id(self.info, self.address)

    def _reader(self):
        while self.alive:
            try:
                data = self.t.read()
            except OSError:
                break
            if not data:
                continue
            self.last_seen = time.time()
            self.buf += data
            if len(self.buf) > 2_000_000:          # a camera's picture is one long line (0.52)
                self.buf = self.buf[-20_000:]
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                self._line(line.strip())
        self.alive = False
        self.t.close()
        for ev in list(self.pending.values()):
            ev[0].set()

    def _line(self, line):
        if not line.startswith(b"{"):
            return                       # boot messages from the board
        try:
            msg = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return
        if isinstance(msg.get("hello"), dict):
            self.info = _clean_hello(msg["hello"])
            self.hello_at = time.time()
        if isinstance(msg.get("state"), dict):
            self.state = msg["state"]
        if msg.get("event") == "done" and "id" in msg:
            ev = self.done.pop(msg["id"], None)
            if ev:
                ev.set()
        if msg.get("event") == "log":
            self.log = (self.log + [str(msg.get("text", ""))[:300]])[-30:]
        if msg.get("event") == "stopped":            # its own stop button, or the watchdog
            self.state["stopped"] = True
        if msg.get("event") in ("motion", "person", "button", "sound"):   # something the device noticed (0.52)
            emit_event("camera" if self.info.get("kind") == "camera" else "device", self.info.get("name") or self.address,
                       msg["event"], self.id)
        if "id" in msg and "event" not in msg:
            with self.lock:
                p = self.pending.get(msg["id"])
            if p:
                p[1].update(msg)
                p[0].set()

    def send(self, cmd, timeout=3.0, wait_done=0.0, **kw):
        """Sends a command; returns the device's answer (and waits for "done" up to wait_done seconds)."""
        with HW["lock"]:
            HW["seq"] += 1
            mid = HW["seq"]
        ev, box = threading.Event(), {}
        done = threading.Event()
        with self.lock:
            self.pending[mid] = (ev, box)
            if wait_done:
                self.done[mid] = done
        try:
            try:
                self.t.write((json.dumps({"id": mid, "cmd": cmd, **kw}, separators=(",", ":")) + "\n").encode())
            except OSError as e:
                self.alive = False
                raise RuntimeError(f"{self.info.get('name') or self.address} isn't connected ({e.strerror or e})")
            if not ev.wait(timeout) or not box:
                raise RuntimeError(f"{self.info.get('name') or self.address} didn't answer")
            if box.get("ok") is False:
                raise RuntimeError(str(box.get("error") or "the device refused"))
            if wait_done:
                box["arrived"] = done.wait(wait_done)
            return box
        finally:
            with self.lock:
                self.pending.pop(mid, None)
                self.done.pop(mid, None)

    def close(self):
        self.alive = False
        self.t.close()


def device_id(info, address):
    raw = str(info.get("id") or info.get("name") or address)
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:40] or "device"


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _clean_hello(h):
    """What a device says about itself, checked and trimmed (a device can't make the server misbehave)."""
    kind = str(h.get("kind") or "other").lower()
    out = {"protocol": int(_num(h.get("protocol"), 1)), "id": str(h.get("id") or "")[:60],
           "name": " ".join(str(h.get("name") or "Device").split())[:40],
           "kind": kind if kind in DEVICE_KINDS else "other", "firmware": str(h.get("firmware") or "")[:60],
           "joints": [], "gripper": None, "poses": {}, "actions": [], "sensors": [], "camera": None}
    cam = h.get("camera")
    if isinstance(cam, dict):                       # 0.52: a camera says how big its pictures are and what it has
        out["camera"] = {"width": int(_num(cam.get("width"), 0)), "height": int(_num(cam.get("height"), 0)),
                         "night": bool(cam.get("night")), "motion": bool(cam.get("motion"))}
    for j in (h.get("joints") or [])[:12]:
        if not isinstance(j, dict) or not j.get("name"):
            continue
        lo, hi = _num(j.get("min"), -90), _num(j.get("max"), 90)
        if lo > hi:
            lo, hi = hi, lo
        out["joints"].append({"name": re.sub(r"[^\w-]", "_", str(j["name"]))[:24], "min": lo, "max": hi,
                              "home": max(lo, min(hi, _num(j.get("home"), (lo + hi) / 2))),
                              "unit": str(j.get("unit") or "deg")[:8], "max_speed": max(1.0, _num(j.get("max_speed"), 60)),
                              "description": str(j.get("description") or "")[:80]})
    g = h.get("gripper")
    if isinstance(g, dict):
        out["gripper"] = {"min": _num(g.get("min"), 0), "max": _num(g.get("max"), 100),
                          "unit": str(g.get("unit") or "%")[:8], "open": _num(g.get("open"), _num(g.get("max"), 100)),
                          "closed": _num(g.get("closed"), _num(g.get("min"), 0))}
    names = [j["name"] for j in out["joints"]]
    for name, pose in list((h.get("poses") or {}).items())[:20]:
        if isinstance(pose, dict):
            out["poses"][str(name)[:30]] = {k: _num(v) for k, v in pose.items() if k in names}
        elif isinstance(pose, list):
            out["poses"][str(name)[:30]] = {n: _num(v) for n, v in zip(names, pose)}
    for a in (h.get("actions") or [])[:20]:
        if isinstance(a, dict) and a.get("name"):
            params = a.get("params") if isinstance(a.get("params"), dict) else {}
            out["actions"].append({"name": re.sub(r"[^\w-]", "_", str(a["name"]))[:30],
                                   "description": str(a.get("description") or "")[:160],
                                   "params": {str(k)[:24]: str(v)[:60] for k, v in list(params.items())[:8]}})
    for s in (h.get("sensors") or [])[:20]:
        if isinstance(s, dict) and s.get("name"):
            out["sensors"].append({"name": str(s["name"])[:30], "unit": str(s.get("unit") or "")[:10]})
    return out


# ---- connecting -----------------------------------------------------------------------------------------------------
def _connect(transport, address, settle=0.0):
    link = DeviceLink(transport, address)
    if settle:
        time.sleep(settle)           # most boards restart when their USB port opens
    for _ in range(3):
        try:
            link.send("hello", timeout=2.5)
        except RuntimeError:
            pass
        if link.info:
            break
    if not link.info:
        link.close()
        raise RuntimeError(f"{address} doesn't speak the StellAI device protocol")
    try:
        link.send("state", timeout=2)
    except RuntimeError:
        pass
    with HW["lock"]:
        old = HW["links"].get(link.id)
        HW["links"][link.id] = link
    if old and old is not link:
        old.close()
    s = devices_settings()
    k = s["known"].setdefault(link.id, {})
    first = not k.get("address")
    k.update(name=k.get("name") or link.info["name"], address=address, kind=link.info["kind"])
    save_devices_settings(s)
    if HW["estop"]:
        _safe_send(link, "stop")
    timeline_add("device", f"{'New device' if first else 'Device back'}: {link.info['name']} ({link.info['kind']})",
                 address)
    if first:
        alert_add("New device", f"{link.info['name']} ({link.info['kind']}) is connected. Settings → Hardware to set "
                                "its limits.", kind="device")
    return link


def connect_device(address):
    address = str(address or "").strip()
    if not address:
        raise ValueError("which device? A USB port like /dev/ttyUSB0 (COM3 on Windows) or a network address like "
                         "192.168.1.60:7777")
    if address.startswith("/dev/") or re.fullmatch(r"COM\d+", address, re.I):
        return _connect(_SerialLink(address), address, settle=2.0)
    return _connect(_TcpLink(address), address)


def usb_ports():
    """[(path, vendor)] of serial ports that look like microcontrollers (Linux), or all COM ports (Windows)."""
    out = []
    if os.name == "nt":
        try:
            from serial.tools import list_ports
            return [(p.device, f"{p.vid:04x}" if p.vid else "") for p in list_ports.comports()]
        except ImportError:
            return []
    base = "/dev/serial/by-id"
    paths = sorted(set(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")))
    for p in paths:
        vendor = ""
        try:
            dev = os.path.realpath(f"/sys/class/tty/{os.path.basename(p)}/device")
            for d in (dev, os.path.dirname(dev), os.path.dirname(os.path.dirname(dev))):
                f = os.path.join(d, "idVendor")
                if os.path.exists(f):
                    vendor = open(f).read().strip().lower()
                    break
        except OSError:
            pass
        out.append((p, vendor))
    _ = base
    return out


def _port_busy(path):
    """Another program of ours has this port open (Zigbee and Z-Wave sticks, a 3D printer's server…)."""
    try:
        real = os.path.realpath(path)
        for fd_dir in glob.glob("/proc/[0-9]*/fd"):
            if fd_dir.startswith(f"/proc/{os.getpid()}/"):
                continue
            try:
                for fd in os.listdir(fd_dir):
                    if os.path.realpath(os.path.join(fd_dir, fd)) == real:
                        return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def scan_devices(all_ports=False):
    """Connects what's new: USB boards plugged in since the last look (all free ones with all_ports) and the
    network devices from the settings. Returns the names it found."""
    s = devices_settings()
    found = []
    with HW["lock"]:
        live = {l.address for l in HW["links"].values() if l.alive}
    known_addr = {k.get("address") for k in s["known"].values() if not k.get("off")}
    for path, vendor in usb_ports():
        new = path not in HW["ports_seen"]
        HW["ports_seen"].add(path)
        if path in live:
            continue
        wanted = path in known_addr or all_ports or (new and s["auto_usb"] and HW["started"] and
                                                     (vendor in DEVICE_USB_VENDORS or os.name == "nt"))
        if not wanted or (os.name != "nt" and _port_busy(path)):
            continue
        try:
            found.append(connect_device(path).info["name"])
        except (OSError, RuntimeError, ImportError) as e:
            if path in known_addr or all_ports:
                log(f"devices: {path}: {e}")
    for addr in s["network"]:
        if addr not in live:
            try:
                found.append(connect_device(addr).info["name"])
            except (OSError, RuntimeError, ValueError) as e:
                log(f"devices: {addr}: {e}")
    with HW["lock"]:
        for k in [k for k, l in HW["links"].items() if not l.alive]:
            HW["links"].pop(k)
    return found


def _device_loop():
    tick = 0
    while True:
        try:
            if feature_on("hardware"):
                if tick % 5 == 0:
                    scan_devices()
                    HW["started"] = True
                for link in list(HW["links"].values()):      # the watchdog's heartbeat
                    if link.alive:
                        try:
                            link.t.write(b'{"cmd":"ping"}\n')
                        except OSError:
                            link.alive = False
        except Exception as e:   # noqa: BLE001 - the loop never dies
            log(f"devices: {e}")
        tick += 1
        time.sleep(1)


def _devices_startup(cfg):
    if not HW.get("thread"):
        HW["thread"] = threading.Thread(target=_device_loop, daemon=True, name="devices")
        HW["thread"].start()


EXTRA_STARTUP.append(_devices_startup)


# ---- using them ------------------------------------------------------------------------------------------------------
def hw_devices_list():
    s = devices_settings()
    out = []
    with HW["lock"]:
        links = dict(HW["links"])
    for did, k in s["known"].items():
        link = links.get(did)
        on = bool(link and link.alive)
        info = link.info if on else {}
        out.append({"id": did, "name": k.get("name") or info.get("name") or did, "kind": k.get("kind") or info.get("kind"),
                    "address": k.get("address", ""), "connected": on, "state": "connected" if on else "not connected",
                    "info": info, "position": link.state if on else {}, "limits": k.get("limits") or {},
                    "speed": k.get("speed") or s["speed_cap"], "poses": {**info.get("poses", {}), **(k.get("poses") or {})},
                    "off": bool(k.get("off")), "log": link.log[-5:] if on else []})
    return out


def find_device(name="", kind=""):
    with HW["lock"]:
        links = [l for l in HW["links"].values() if l.alive]
    s = devices_settings()
    links = [l for l in links if not s["known"].get(l.id, {}).get("off")]
    want = str(name or "").lower().strip()
    if want:
        for l in links:
            label = (s["known"].get(l.id, {}).get("name") or l.info["name"]).lower()
            if want in (l.id, label) or want in label:
                return l
        raise ValueError(f"no connected device called {name}: " + (", ".join(l.info["name"] for l in links) or "none"))
    if kind:
        links = [l for l in links if l.info["kind"] == kind or
                 (kind == "arm" and l.info.get("joints") and l.info["kind"] != "camera")]   # a pan/tilt camera isn't an arm
    if len(links) == 1:
        return links[0]
    if not links:
        raise ValueError(f"no {kind or 'device'} is connected (Settings → Hardware)")
    raise ValueError("which one? " + ", ".join(l.info["name"] for l in links))


def joint_limits(link):
    """{joint: (min, max)}: the device's own, narrowed by the settings."""
    k = devices_settings()["known"].get(link.id, {})
    mine = k.get("limits") or {}
    out = {}
    for j in link.info["joints"]:
        lo, hi = j["min"], j["max"]
        if isinstance(mine.get(j["name"]), list) and len(mine[j["name"]]) == 2:
            lo, hi = max(lo, _num(mine[j["name"]][0], lo)), min(hi, _num(mine[j["name"]][1], hi))
        out[j["name"]] = (lo, hi)
    return out


def _check_stop():
    if HW["estop"]:
        raise RuntimeError("the emergency stop is on: a person has to release it (the STOP button on any screen) "
                           "before anything moves again")
    blocked = globals().get("SAFETY", {}).get("blocked_by")
    if blocked:                       # a safety sensor (62_working_together): someone may be near the arm
        raise RuntimeError(f"the safety sensor {blocked} is on, so the arms stay still until it's off")


def _speed(link, pct):
    s = devices_settings()
    cap = float((s["known"].get(link.id, {}).get("speed") or s["speed_cap"]))
    pct = cap if pct in (None, "") else max(1.0, min(cap, _num(pct, cap)))
    return round(pct, 1)


def arm_move(link, targets, speed=None, relative=False, wait=20.0):
    """Moves joints (in their units) within the limits; returns where they ended up."""
    _check_stop()
    if not link.info["joints"]:
        raise ValueError(f"{link.info['name']} has no joints")
    limits = joint_limits(link)
    here = (link.state or {}).get("joints") or {}
    out, clipped = {}, []
    for name, v in (targets or {}).items():
        jn = next((j["name"] for j in link.info["joints"] if j["name"].lower() == str(name).lower()), None)
        if not jn:
            raise ValueError(f"no joint called {name}: " + ", ".join(j["name"] for j in link.info["joints"]))
        val = _num(v) + (_num(here.get(jn)) if relative else 0)
        lo, hi = limits[jn]
        if not lo <= val <= hi:
            clipped.append(f"{jn} {val:g} → {max(lo, min(hi, val)):g} (limit {lo:g}…{hi:g})")
        out[jn] = round(max(lo, min(hi, val)), 2)
    if not out:
        raise ValueError("which joints, and where? e.g. {\"base\": 30, \"elbow\": 90}")
    r = link.send("move", timeout=3, wait_done=wait, joints=out, speed=_speed(link, speed))
    try:
        link.send("state", timeout=2)
    except RuntimeError:
        pass
    timeline_add("device", f"Moved {link.info['name']}: " + ", ".join(f"{k} {v:g}" for k, v in out.items()),
                 "; ".join(clipped))
    return {"moved": out, "arrived": r.get("arrived", True), "clipped_to_limits": clipped,
            "position": link.state.get("joints", {})}


def arm_grip(link, value):
    _check_stop()
    g = link.info.get("gripper")
    if not g:
        raise ValueError(f"{link.info['name']} has no gripper")
    v = {"open": g["open"], "close": g["closed"], "closed": g["closed"]}.get(str(value).lower().strip())
    v = _num(value, g["open"]) if v is None else v
    v = max(min(g["min"], g["max"]), min(max(g["min"], g["max"]), v))
    r = link.send("grip", timeout=3, wait_done=8, value=v)
    timeline_add("device", f"Gripper of {link.info['name']}: {v:g}{g['unit']}")
    return {"gripper": v, "unit": g["unit"], "arrived": r.get("arrived", True), "holding": r.get("holding")}


def estop(by="someone"):
    """Stops every device at once and keeps them stopped until a person releases it."""
    HW.update(estop=True, estop_at=time.time(), estop_by=str(by)[:40])
    with HW["lock"]:
        links = [l for l in HW["links"].values() if l.alive]
    for l in links:
        _safe_send(l, "stop")
    AVATAR_BUS.post({"state": "estop", "text": "on", "source": "devices", "device": "server"})
    timeline_add("device", f"EMERGENCY STOP ({by})", f"{len(links)} device(s) stopped")
    alert_add("Emergency stop", f"Every device was stopped ({by}). Release it on any screen when it's safe.",
              kind="device", urgent=True)
    return len(links)


def estop_release(by="someone"):
    HW.update(estop=False, estop_by="")
    with HW["lock"]:
        links = [l for l in HW["links"].values() if l.alive]
    for l in links:
        _safe_send(l, "release")
    AVATAR_BUS.post({"state": "estop", "text": "off", "source": "devices", "device": "server"})
    timeline_add("device", f"Emergency stop released ({by})")
    return True


def _safe_send(link, cmd):
    try:     # straight to the wire: a stop must not wait for anything
        link.t.write((json.dumps({"id": 0, "cmd": cmd}) + "\n").encode())
    except OSError:
        pass


# ---- Stella's tools --------------------------------------------------------------------------------------------------
def tool_arm(args):
    if not feature_on("hardware"):
        raise RuntimeError("devices are switched off (Settings → Features)")
    link = find_device(args.get("device") or "", "arm")
    action = str(args.get("action") or "state").lower()
    name = link.info["name"]
    if action == "state":
        link.send("state", timeout=2)
        k = devices_settings()["known"].get(link.id, {})
        return {"device": name, "position": link.state, "joints": link.info["joints"],
                "limits": {j: list(v) for j, v in joint_limits(link).items()}, "gripper": link.info["gripper"],
                "poses": sorted({**link.info["poses"], **(k.get("poses") or {})}), "stopped": HW["estop"]}, \
            f"Checked {name}"
    if action == "move":
        r = arm_move(link, args.get("joints") or {}, args.get("speed"), bool(args.get("relative")))
        return r, f"Moved {name}" + (" (kept within its limits)" if r["clipped_to_limits"] else "")
    if action in ("pose", "home"):
        poses = {**link.info["poses"], **(devices_settings()["known"].get(link.id, {}).get("poses") or {})}
        pname = "home" if action == "home" else str(args.get("pose") or "")
        target = poses.get(pname) or next((v for k, v in poses.items() if k.lower() == pname.lower()), None)
        if target is None and pname == "home":
            target = {j["name"]: j["home"] for j in link.info["joints"]}
        if target is None:
            raise ValueError(f"no pose called {pname}: " + (", ".join(sorted(poses)) or "none saved yet"))
        r = arm_move(link, target, args.get("speed"))
        return r, f"{name}: {pname}"
    if action == "save_pose":
        pname = " ".join(str(args.get("pose") or "").split())[:30]
        if not pname:
            raise ValueError("what should the pose be called?")
        link.send("state", timeout=2)
        pos = (link.state or {}).get("joints") or {}
        if not pos:
            raise RuntimeError(f"{name} didn't say where its joints are")
        s = devices_settings()
        s["known"].setdefault(link.id, {}).setdefault("poses", {})[pname] = {k: _num(v) for k, v in pos.items()}
        save_devices_settings(s)
        return {"saved": pname, "joints": pos}, f"Saved the pose “{pname}”"
    if action in ("grip", "open", "close"):
        v = args.get("value") if action == "grip" else action
        return arm_grip(link, "close" if v is None and action == "grip" else v), f"{name}: gripper {action}"
    if action in ("find", "pick", "place"):
        what = " ".join(str(args.get("what") or "").split())[:80]
        if not what:
            raise ValueError("what should I look for?")
        return {"find": arm_find, "pick": arm_pick, "place": arm_place}[action](link, what)
    if action == "stop":
        estop("Stella")
        return {"stopped": True, "note": "Only a person can release the stop."}, "Stopped every device"
    raise ValueError("action: state, move, pose, home, save_pose, grip, open, close, find, pick, place, stop")


def tool_device(args):
    if not feature_on("hardware"):
        raise RuntimeError("devices are switched off (Settings → Features)")
    action = str(args.get("action") or "list").lower()
    if action == "list":
        return {"devices": [{k: d[k] for k in ("name", "kind", "connected", "position")} |
                            {"actions": [a["name"] for a in d["info"].get("actions", [])],
                             "sensors": [x["name"] for x in d["info"].get("sensors", [])]}
                            for d in hw_devices_list() if not d["off"]], "emergency_stop": HW["estop"]}, \
            "Listed the devices"
    link = find_device(args.get("device") or "")
    if action == "state":
        link.send("state", timeout=2)
        return {"device": link.info["name"], "state": link.state, "actions": link.info["actions"],
                "sensors": link.info["sensors"]}, f"Checked {link.info['name']}"
    if action == "run":
        _check_stop()
        an = str(args.get("name") or "")
        a = next((x for x in link.info["actions"] if x["name"].lower() == an.lower()), None)
        if not a:
            raise ValueError(f"{link.info['name']} can: " + (", ".join(x["name"] for x in link.info["actions"]) or
                                                          "nothing beyond its joints"))
        params = args.get("params") if isinstance(args.get("params"), dict) else {}
        r = link.send("action", timeout=10, name=a["name"], params={k: params[k] for k in params if k in a["params"]})
        timeline_add("device", f"{link.info['name']}: {a['name']}", json.dumps(params)[:200])
        return {k: v for k, v in r.items() if k not in ("id",)}, f"{link.info['name']}: {a['name']}"
    if action in ("find", "pick", "place"):
        what = " ".join(str(args.get("what") or "").split())[:80]
        if not what:
            raise ValueError("what should I look for?")
        return {"find": arm_find, "pick": arm_pick, "place": arm_place}[action](link, what)
    if action == "stop":
        estop("Stella")
        return {"stopped": True, "note": "Only a person can release the stop."}, "Stopped every device"
    raise ValueError("action: list, state, run, stop")


def _devices_filter(data, name):
    if name in ("arm", "device"):
        if not feature_on("hardware"):
            return False
        with HW["lock"]:
            links = [l for l in HW["links"].values() if l.alive]
        if not links:
            return False                 # nothing connected: no need to tell Stella about it
        if name == "arm":
            return any(l.info.get("joints") or l.info.get("gripper") for l in links)
    return True


def _devices_context(data):
    with HW["lock"]:
        links = [l for l in HW["links"].values() if l.alive]
    if not links:
        return "", ""
    parts = []
    for l in links:
        bits = []
        if l.info["joints"]:
            bits.append("joints " + ", ".join(f"{j['name']} {j['min']:g}…{j['max']:g}{j['unit']}" for j in l.info["joints"]))
        if l.info["gripper"]:
            bits.append("a gripper")
        if l.info["actions"]:
            bits.append("actions " + ", ".join(a["name"] for a in l.info["actions"]))
        parts.append(f"{l.info['name']} ({l.info['kind']}: {'; '.join(bits) or 'no controls'})")
    text = ("Connected devices you can use (arm and device tools): " + "; ".join(parts) + ". Move in small, deliberate "
            "steps, say what you're about to do, and stop (action=stop) if anything looks wrong.")
    if HW["estop"]:
        text += " The emergency stop is ON: nothing moves until a person releases it."
    return text, ""


TOOL_FILTERS.append(_devices_filter)
CONTEXT_EXTRAS.append(_devices_context)
SERVER_TOOLS["arm"] = (tool_arm, _fn(
    "arm", "Control a connected robot arm and its gripper. action: state (where it is, its joints, limits and "
           "poses), move (joints={name: angle}, optional speed % and relative=true for small nudges), pose (a named "
           "pose), home, save_pose (remember where it is now as pose=name), grip (value), open, close, stop "
           "(emergency stop of every device; only a person can release it), find (what=a thing: is it on the desk, can I "
           "reach it), pick (what=a thing: find it with the camera above the desk, line up with the wrist camera, grab "
           "it and check), place (what=where to put what it's holding, e.g. 'the blue box'). Moves are kept within each "
           "joint's limits.",
    {"action": _p("state | move | pose | home | save_pose | grip | open | close | find | pick | place | stop"),
     "what": _p("For find/pick: the thing, described ('the red screwdriver'); for place: where ('the blue box')"),
     "device": _p("Which arm, when there's more than one"),
     "joints": {"type": "object", "description": "For move: {joint name: angle}", "additionalProperties": {"type": "number"}},
     "relative": _p("For move: angles are changes from where it is now", "boolean"),
     "speed": _p("For move/pose: % of top speed (capped in the settings)", "number"),
     "pose": _p("For pose/save_pose: its name"), "value": _p("For grip: how far open, in the gripper's unit")},
    ["action"]))
SERVER_TOOLS["device"] = (tool_device, _fn(
    "device", "Use other connected devices (switches, sensors, pumps, displays, anything plugged into the server). "
              "action: list, state (its readings), run (one of its actions: name + params), stop (emergency stop).",
    {"action": _p("list | state | run | stop"), "device": _p("Its name"), "name": _p("For run: the action's name"),
     "params": {"type": "object", "description": "For run: the action's parameters"}},
    ["action"]))
CHANGING_TOOLS.update({"arm", "device"})
TOOL_GROUPS["devices"] = ["arm", "device"]
TOOL_TRIGGERS["devices"] = re.compile(r"\b(arm|gripper|grab|grip|claw|pick (it )?up|put (it )?down|robot|servo|joint|"
                                      r"device|sensor|esp32|arduino|pose|put it (in|on|back)|place it|mycobot|xarm)\b", re.I)


def _devices_doctor(add):
    if not feature_on("hardware"):
        return
    ds = hw_devices_list()
    if not ds and not usb_ports():
        return
    on = [d for d in ds if d["connected"]]
    add("Devices", "warn" if HW["estop"] else "ok",
        f"{len(on)} of {len(ds)} connected" + (" · EMERGENCY STOP ON" if HW["estop"] else ""),
        "Release the stop on any screen when it's safe." if HW["estop"] else "")
    if os.name != "nt":
        denied = [p for p, _ in usb_ports() if not os.access(p, os.R_OK | os.W_OK)]
        if denied:
            add("USB devices", "warn", f"StellAI may not use {', '.join(denied)}",
                "Add StellAI's user to the dialout group (sudo usermod -aG dialout $USER), then restart the server.")


DOCTOR_EXTRAS.append(_devices_doctor)


def _devices_routes(routes, cfg, chats):
    @routes.add("GET", "/peripherals")
    def get_devices(self, path, m):
        s = devices_settings()
        return self.send_json(200, {"devices": hw_devices_list(), "estop": HW["estop"], "estop_by": HW["estop_by"],
                                    "network": s["network"], "speed_cap": s["speed_cap"], "auto_usb": s["auto_usb"],
                                    "usb_ports": [p for p, _ in usb_ports()], "safety_sensors": s.get("safety_sensors") or [],
                                    "safety_blocked_by": globals().get("SAFETY", {}).get("blocked_by", "")})

    # the emergency stop: from any paired screen or phone, even one tied to a kid or a guest (54_security)
    @routes.add("POST", "/peripherals/stop")
    def post_stop(self, path, m):
        n = estop(getattr(self, "device", None) and self.device.get("name") or "a screen")
        return self.send_json(200, {"estop": True, "stopped": n})

    @routes.add("POST", "/peripherals/release")
    def post_release(self, path, m):
        return self.send_json(200, {"estop": not estop_release(json_body(self).get("by") or "a person")})

    @routes.add("POST", "/peripherals/scan")
    def post_scan(self, path, m):
        return self.send_json(200, {"found": scan_devices(all_ports=True), "devices": hw_devices_list()})

    @routes.add("POST", "/peripherals/connect")     # {"address": "/dev/ttyUSB0" | "192.168.1.60:7777", "remember": true}
    def post_connect(self, path, m):
        d = json_body(self)
        try:
            link = connect_device(d.get("address"))
        except (OSError, RuntimeError, ValueError, ImportError) as e:
            return self.send_json(400, {"error": str(e)})
        if d.get("remember", True) and not str(d["address"]).startswith(("/dev/", "COM", "com")):
            s = devices_settings()
            if d["address"] not in s["network"]:
                s["network"].append(str(d["address"])[:80])
                save_devices_settings(s)
        return self.send_json(200, {"device": link.id, "info": link.info})

    @routes.add("POST", "/peripherals/settings")    # {speed_cap, auto_usb, network: [...], safety_sensors: [...]}
    def post_settings(self, path, m):
        d = json_body(self)
        s = devices_settings()
        if "speed_cap" in d:
            s["speed_cap"] = max(5, min(100, int(_num(d["speed_cap"], 50))))
        if "auto_usb" in d:
            s["auto_usb"] = bool(d["auto_usb"])
        if isinstance(d.get("network"), list):
            s["network"] = [str(a).strip()[:80] for a in d["network"] if str(a).strip()][:20]
        if isinstance(d.get("safety_sensors"), list):    # 0.48: names or Home Assistant entity ids
            s["safety_sensors"] = [str(a).strip()[:80] for a in d["safety_sensors"] if str(a).strip()][:10]
        save_devices_settings(s)
        return self.send_json(200, {"ok": True})

    @routes.add("POST", R(r"/peripherals/([a-z0-9-]{1,40})"))   # {name, limits: {joint: [min, max]}, speed, off, poses}
    def post_device(self, path, m):
        d = json_body(self)
        s = devices_settings()
        k = s["known"].get(m.group(1))
        if k is None:
            return self.send_json(404, {"error": "no such device"})
        if d.get("forget"):
            s["known"].pop(m.group(1))
            with HW["lock"]:
                link = HW["links"].pop(m.group(1), None)
            if link:
                link.close()
            save_devices_settings(s)
            return self.send_json(200, {"ok": True})
        if "name" in d:
            k["name"] = " ".join(str(d["name"]).split())[:40]
        if isinstance(d.get("limits"), dict):
            k["limits"] = {str(j)[:24]: [_num(v[0]), _num(v[1])] for j, v in d["limits"].items()
                           if isinstance(v, list) and len(v) == 2 and _num(v[0]) <= _num(v[1])}
        if "speed" in d:
            k["speed"] = max(5, min(100, int(_num(d["speed"], 50))))
        if "off" in d:
            k["off"] = bool(d["off"])
        if isinstance(d.get("poses"), dict):
            k["poses"] = {str(n)[:30]: {j: _num(v) for j, v in p.items()} for n, p in d["poses"].items()
                          if isinstance(p, dict)}
        save_devices_settings(s)
        return self.send_json(200, {"ok": True})

    @routes.add("POST", R(r"/peripherals/([a-z0-9-]{1,40})/(move|grip|home|state)"))   # jog buttons in the apps
    def post_device_cmd(self, path, m):
        d = json_body(self)
        try:
            link = find_device(m.group(1))
            if m.group(2) == "move":
                r = arm_move(link, d.get("joints") or {}, d.get("speed"), bool(d.get("relative")), wait=0)
            elif m.group(2) == "grip":
                r = arm_grip(link, d.get("value"))
            elif m.group(2) == "home":
                r = arm_move(link, {j["name"]: j["home"] for j in link.info["joints"]}, d.get("speed"), wait=0)
            else:
                link.send("state", timeout=2)
                r = {"position": link.state}
        except (ValueError, RuntimeError, OSError) as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, r)


EXTRA_ROUTES.append(_devices_routes)
