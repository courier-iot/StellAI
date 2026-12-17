"""0.48: which tools go with which sentences, who may use what, one device list, and the tools working together
(chat alerts and approvals, the printer watch, Uptime Kuma → Proxmox, Paperless dates, firmware history, safety
sensors, media controls)."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()

# ---- which tools go with a sentence ---------------------------------------------------------------------------------
ROUTES = [  # sentence, tools that must be offered, tools that must not
    ("how was your day?", [], ["uptime", "media", "printer", "mqtt", "offline_library", "paperless", "generate_image",
                                "house_devices", "forge"]),
    ("set up a reminder for tomorrow at nine", ["set_reminder"], ["uptime"]),
    ("what is a capacitor?", [], ["offline_library", "uptime"]),
    ("turn on the desk lamp", ["mqtt"], ["printer", "media", "uptime"]),
    ("is the website down?", ["uptime"], ["printer"]),
    ("did Nextcloud go down again", ["uptime"], []),
    ("play some jazz in the kitchen", ["media"], ["printer"]),
    ("pause the music", ["media"], []),
    ("turn it down a bit", ["media"], []),
    ("print the bracket we designed", ["printer", "cad_project"], ["media"]),
    ("how is the 3D print going?", ["printer"], []),
    ("print this page for me", [], ["printer"]),
    ("when does the furnace warranty run out?", ["paperless"], []),
    ("is anything left on?", ["house_devices"], []),
    ("what devices do I have", ["house_devices"], []),
    ("draw a neon cat", ["generate_image"], []),
    ("who invented the transistor", ["offline_library"], []),
    ("open a pull request on my repo", ["github_pull_request"], []),
]
for text, want, avoid in ROUTES:
    got = set(h.select_tools(text))
    missing = [t for t in want if t in h.SERVER_TOOLS and t not in got]
    extra = [t for t in avoid if t in got]
    check(not missing and not extra, f"tools for “{text}”", {"missing": missing, "unwanted": extra})
casual = h.select_tools("thanks, that's all for now")
check(len(casual) <= len(h.TOOL_GROUPS["core"]) + 2, "small talk sends only the core tools", casual)

# ---- who may use what -------------------------------------------------------------------------------------------------
perm = call(port, "GET", "/people/permissions")[1]["tools"]
check(all(v["owner"] for k, v in perm.items() if k not in h.KIOSK_ONLY | h.ADULT_ONLY),
      "the owner may use everything (but a kiosk's and an adult's own switches)")
check(not any(v["kiosk"] for k, v in perm.items() if k not in h.KIOSK_TOOLS | {"web_search", "fetch_page"}),
      "a kiosk only what a kiosk needs")
for tool, role, ok in [("proxmox", "adult", False), ("forge", "adult", False), ("firmware", "adult", False),
                       ("paperless", "adult", False), ("photos_library", "adult", False), ("printer", "adult", True),
                       ("generate_image", "adult", True), ("mqtt", "adult", True),
                       ("media", "kid", True), ("offline_library", "kid", True), ("mqtt", "kid", True),
                       ("generate_image", "kid", False), ("printer", "kid", False), ("proxmox", "kid", False),
                       ("media", "guest", True), ("offline_library", "guest", False), ("paperless", "guest", False),
                       ("uptime", "guest", False)]:
    check(perm[tool][role] is ok, f"{role}: {tool} {'allowed' if ok else 'not allowed'}")

# ---- one device list --------------------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("ha_configured", "ha_get", "svc_ready", "mqtt_entities")}
h.ha_configured = lambda: True
h.ha_get = lambda path, **kw: [
    {"entity_id": "switch.desk_plug", "state": "on", "attributes": {"friendly_name": "Desk plug"}},
    {"entity_id": "sensor.office_temp", "state": "21", "attributes": {"friendly_name": "Office temp", "unit_of_measurement": "°C"}},
    {"entity_id": "automation.x", "state": "on", "attributes": {"friendly_name": "An automation"}}]
h.svc_ready = lambda sid: sid == "mqtt"
h.mqtt_entities = lambda: [{"name": "Desk Plug", "kind": "switch", "state": "ON", "unit": "", "can_set": True},
                           {"name": "Garden sensor", "kind": "sensor", "state": "12", "unit": "°C", "can_set": False}]
devs = {d["name"]: d for d in call(port, "GET", "/home/devices")[1]["devices"]}
check(set(devs) == {"Desk plug", "Office temp", "Garden sensor"}, "each device once, automations left out", list(devs))
check(devs["Desk plug"]["sources"] == ["home_assistant", "mqtt"] and devs["Desk plug"]["control"] == "home_assistant",
      "a device in both is controlled through Home Assistant", devs["Desk plug"])
r, said = h.tool_house_devices({})
check("Desk plug" in r["on_or_open"] and "Desk plug" in said, "what's on", said)
for k, v in real.items():
    setattr(h, k, v)

# ---- a stand-in Signal server, for alerts -----------------------------------------------------------------------------
SENT = []


class Sig(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        out = b"[]" if "/v1/receive/" in self.path else json.dumps({"version": "0.90"}).encode()
        if "/v1/receive/" in self.path:
            time.sleep(0.3)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        SENT.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(201)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


srv = ThreadingHTTPServer(("127.0.0.1", 0), Sig)
threading.Thread(target=srv.serve_forever, daemon=True).start()
st, r = call(port, "POST", "/integrations/signal", {"url": f"http://127.0.0.1:{srv.server_address[1]}", "number": "+1000",
                                                    "allowed": "+1555=owner, +1777=Sam", "alerts_to": "+1555"})
check(st == 200, "Signal set up with an alerts number", r)


def wait(n, what):
    for _ in range(50):
        if len(SENT) >= n:
            return True
        time.sleep(0.1)
    check(False, what, SENT)


# ---- requests for your OK, answered from the chat ------------------------------------------------------------------------
n = len(SENT)
aid = h.approval_request("test", "Unlock the shed", "for the delivery", risk="high")
wait(n + 1, "the request goes to Signal")
check("Unlock the shed" in SENT[-1]["message"] and f"code {aid[:4]}" in SENT[-1]["message"] and SENT[-1]["recipients"] == ["+1555"],
      "with a code to answer", SENT[-1])
replies = []
h.bridge_handle("signal", "+1777", "yes", {"+1777": "kid-1"}, replies.append)
time.sleep(0.3)
check(h.pending_approvals() and h.pending_approvals()[0]["id"] == aid, "a kid's yes doesn't approve anything")
aid2 = h.approval_request("test", "Start the furnace")
h.bridge_handle("signal", "+1555", "yes", {"+1555": "owner"}, replies.append)
check(replies and "Which one?" in replies[-1] and aid[:4] in replies[-1], "with two waiting, she asks which", replies)
h.bridge_handle("signal", "+1555", f"no {aid[:4]}", {"+1555": "owner"}, replies.append)
check(replies[-1] == "Declined: Unlock the shed", "a code picks one", replies[-1])
h.bridge_handle("signal", "+1555", "Yes!", {"+1555": "owner"}, replies.append)
check(replies[-1] == "Approved: Start the furnace" and not h.pending_approvals(), "and a plain yes answers the last one", replies)

# ---- the printer watch ------------------------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("svc_ready", "printer_status", "printer_snapshot")}
h.svc_ready = lambda sid: sid in ("printer", "signal")
states = iter([{"printing": True, "file": "benchy.gcode", "progress_pct": 97, "state": "Printing"},
               {"printing": False, "file": None, "progress_pct": 100, "state": "Operational"}])
h.printer_status = lambda c=None: next(states)
h.printer_snapshot = lambda: b"\xff\xd8SNAP"
n = len(SENT)
h._printer_watch(time.time())
h._printer_watch(time.time())
told = []
for _ in range(100):                           # a late message from the part above can come in between
    told = [x for x in SENT[n:] if x["message"].startswith("Print finished: benchy.gcode")]
    if told:
        break
    time.sleep(0.05)
check(len(told) == 1 and told[0].get("base64_attachments"), "a finished print is told, with the camera picture", SENT[n:])
for k, v in real.items():
    setattr(h, k, v)

# ---- Uptime Kuma → Proxmox ----------------------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("pve_settings", "pve_secret", "pve_guests", "pve_action")}
DONE = []
h.pve_settings = lambda: {"url": "https://pve:8006", "token_id": "x", "fingerprint": ""}
h.pve_secret = lambda: "s"
h.pve_guests = lambda: [{"vmid": 100, "name": "stellai", "status": "running", "type": "lxc", "template": False},
                        {"vmid": 101, "name": "nextcloud", "status": "stopped", "type": "lxc", "template": False}]
h.pve_action = lambda ref, action, **kw: DONE.append((ref, action))
h._kuma_proxmox({"name": "Nextcloud web", "url": "https://cloud.home.lan"})
p = h.pending_approvals()
check(p and "start lxc 101 (nextcloud)" in p[0]["title"], "a service that's down: she offers to start its container", p)
h.approval_decide(p[0]["id"], True)
time.sleep(0.2)
check(DONE == [("101", "start")], "and starts it once you say yes", DONE)
h._kuma_proxmox({"name": "Jellyfin", "url": "http://media.lan"})
check(not h.pending_approvals(), "no guess when nothing matches")
for k, v in real.items():
    setattr(h, k, v)

# ---- Paperless dates → reminders ------------------------------------------------------------------------------------------------
found = h.dates_in("Purchase date 2026-01-05. Limited warranty: coverage ends on March 3, 2031 for parts.")
check([d.isoformat() for d, _ in found] == ["2031-03-03"], "finds the warranty date, not the purchase date", found)
check(h.dates_in("Your policy renews 12/01/2030.")[0][0].isoformat() == "2030-12-01", "US dates")
real = {k: getattr(h, k) for k in ("svc_ready", "svc_conf", "paperless")}
h.svc_ready = lambda sid: sid == "paperless"
h.svc_conf = lambda sid: {"url": "http://pl", "token": "t"}
h.paperless = lambda c, method, path, **kw: {"results": [
    {"id": 4, "title": "Dishwasher receipt", "content": "Thank you. Warranty valid until 2032-06-30."},
    {"id": 3, "title": "Old bill", "content": "Payment due by 2020-01-01."}]}
h._paperless_dates(time.time())
p = h.pending_approvals()
check(len(p) == 1 and "Dishwasher receipt" in p[0]["title"] and "2032-06-16" in p[0]["title"],
      "offers a reminder two weeks before a future date only", p)
before = len(h.CHATS.reminders())
h.approval_decide(p[0]["id"], True)
time.sleep(0.2)
check(len(h.CHATS.reminders()) == before + 1, "and sets it when you agree")
h._paperless_dates(time.time())
check(not h.pending_approvals(), "the same documents aren't asked about twice")
for k, v in real.items():
    setattr(h, k, v)

# ---- flashed firmware goes to the Git server ------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("svc_ready", "svc_conf", "forge")}
GIT = {"branch": False, "calls": [], "pr": False}


def fake_forge(c, method, path, body=None):
    GIT["calls"].append((method, path, body))
    if path == "/repos/me/fw":
        return {"default_branch": "main"}
    if "/branches/" in path:
        if not GIT["branch"]:
            raise RuntimeError("404")
        return {}
    if "/contents/" in path and method == "GET":
        raise RuntimeError("404")
    if "/contents/" in path:
        GIT["branch"] = True
        return {}
    if path.startswith("/repos/me/fw/pulls?"):
        return [{"head": {"ref": "stella/firmware"}}] if GIT["pr"] else []
    if path == "/repos/me/fw/pulls":
        GIT["pr"] = True
    return {"number": 1}


h.svc_ready = lambda sid: sid == "forgejo"
h.svc_conf = lambda sid: {"url": "http://git", "token": "t", "firmware_repo": "me/fw"}
h.forge = fake_forge
h.firmware_to_git("desk-arm", "esp32", "void setup(){}\nvoid loop(){}\n")
w = [b for m, p, b in GIT["calls"] if m == "POST" and "/contents/" in p]
check(w and w[0]["new_branch"] == "stella/firmware" and w[0]["branch"] == "main", "the first flash starts the firmware branch", w)
check(sum(1 for m, p, _ in GIT["calls"] if m == "POST" and p == "/repos/me/fw/pulls") == 1, "with one pull request")
GIT["calls"].clear()
h.firmware_to_git("desk-arm", "esp32", "void setup(){}\nvoid loop(){ }\n")
w = [b for m, p, b in GIT["calls"] if m == "POST" and "/contents/" in p]
check(w and w[0]["branch"] == "stella/firmware" and "new_branch" not in w[0], "later flashes add to it", w)
check(not any(m == "POST" and p == "/repos/me/fw/pulls" for m, p, _ in GIT["calls"]), "without another pull request")
check(not any((b or {}).get("branch") == "main" and "new_branch" not in (b or {}) for _, _, b in GIT["calls"]), "never onto main")
check(h.FIRMWARE_FLASHED, "it runs after every flash")
for k, v in real.items():
    setattr(h, k, v)

# ---- safety sensors -----------------------------------------------------------------------------------------------------------------------


class Link:
    alive = True
    address = "fake"

    def __init__(self):
        self.sent = []


link = Link()
real = {k: getattr(h, k) for k in ("_sensor_state", "_safe_send")}
STATE = {"Workshop motion": "off"}
h._sensor_state = lambda name: STATE.get(name, "")
h._safe_send = lambda l, cmd: l.sent.append(cmd)
st, _ = call(port, "POST", "/peripherals/settings", {"safety_sensors": ["Workshop motion"]})
check(st == 200 and h.safety_sensors() == ["Workshop motion"], "safety sensors are saved")
with h.HW["lock"]:
    h.HW["links"]["fake"] = link
h.safety_tick()
check(not h.SAFETY["blocked_by"], "nothing on: the arms may move")
STATE["Workshop motion"] = "on"
h.safety_tick()
check(link.sent == ["stop"] and h.SAFETY["blocked_by"] == "Workshop motion", "motion: the arms stop", link.sent)
try:
    h._check_stop()
    check(False, "and won't move while it's on")
except RuntimeError as e:
    check("Workshop motion" in str(e), "and won't move while it's on", str(e))
h.safety_tick()
check(link.sent == ["stop"], "one stop, not one a second")
STATE["Workshop motion"] = "off"
h.safety_tick()
h._check_stop()
check(True, "they may move again once it's off")
check(call(port, "GET", "/peripherals")[1]["safety_sensors"] == ["Workshop motion"], "the settings show them")
with h.HW["lock"]:
    h.HW["links"].pop("fake")
for k, v in real.items():
    setattr(h, k, v)

# ---- media controls ------------------------------------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("svc_ready",)}
h.svc_ready = lambda sid: sid == "navidrome"
seq = h.AVATAR_BUS.since(0)["seq"]
r, said = h.tool_media({"action": "volume", "value": 140, "room": "Kitchen"})
ev = h.AVATAR_BUS.since(seq)["events"][-1]
check(ev["state"] == "media" and ev["text"] == "volume 100" and ev["room"] == "Kitchen", "volume goes to the kitchen screen", ev)
h.tool_media({"action": "next"})
check(h.AVATAR_BUS.since(seq)["events"][-1]["text"] == "next", "next")
check(h.tool_media({"action": "now_playing"})[1] == "Nothing is playing", "nothing playing yet")
call(port, "POST", "/media/now", {"room": "Kitchen", "src": "/media/navidrome/s1", "title": "Starlight · Nova", "index": 0,
                                  "count": 2, "seconds": 30})
time.sleep(0.3)
r, said = h.tool_media({"action": "now_playing"})
check("Starlight" in said and r["playing"]["Kitchen"]["index"] == 1, "what's playing, as the screen says", said)
for k, v in real.items():
    setattr(h, k, v)
check(h.DEVICE_ROUTES.match("/media/now") and h.DEVICE_ROUTES.match("/media/jellyfin/abc") and
      h.DEVICE_ROUTES.match("/printer/camera.jpg") and not h.DEVICE_ROUTES.match("/integrations"),
      "screens with a limited key can show what Stella sends them, and nothing more")

# ---- every integration in one list --------------------------------------------------------------------------------------------------
lst = {s["id"]: s for s in call(port, "GET", "/integrations")[1]["services"]}
check({"proxmox", "immich", "ntfy"} <= set(lst) and lst["ntfy"]["card"] == "ntfy" and not lst["proxmox"]["card"],
      "Proxmox, Immich and ntfy are in the shared list", list(lst))
check(any(f["name"] == "firmware_repo" for f in lst["forgejo"]["fields"]), "Forgejo has the firmware repo field")
check(any(f["name"] == "alerts_to" for f in lst["signal"]["fields"]) and lst["signal"]["configured"], "alerts number")
done()
