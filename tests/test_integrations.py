"""0.46 integrations: firmware with arduino-cli (fake), Proxmox (fake API), ntfy (fake server) and Immich (fake API)."""
import base64
import json
import os
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, start_hub

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOG = os.path.join(tempfile.mkdtemp(), "arduino.log")
os.environ["FAKE_ARDUINO_LOG"] = LOG
h, web, tmp, port = start_hub()


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


# ---- firmware -----------------------------------------------------------------------------------------------------------
check(h.ARM_FIRMWARE == open(os.path.join(ROOT, "firmware", "stellai-arm", "stellai-arm.ino")).read(),
      "the hub carries the arm firmware")
check(h.arduino_cli_exe() and h.arduino_version() == "1.3.1", "arduino-cli is found and asked its version")
r, _ = h.tool_firmware({"action": "new_arm", "name": "desk arm"})
check(r["saved"] == "desk-arm.ino" and os.path.exists(h.sketch_path("desk arm")), "a new sketch starts from the arm firmware")
code = h.tool_firmware({"action": "read", "name": "desk-arm"})[0]["code"]
check("JOINTS[]" in code, "Stella can read it back")
for bad in ("hello", "x" * 30):
    try:
        h.tool_firmware({"action": "write", "name": "bad", "code": bad})
        check(False, "half a sketch is refused")
    except ValueError as e:
        check("setup()" in str(e), "half a sketch is refused", str(e))
try:
    h.sketch_path("../../etc")
    check(os.path.dirname(h.sketch_path("../../etc")).startswith(h.firmware_dir()), "sketch names can't climb out")
except ValueError:
    pass
check(".." not in h.sketch_path("../../etc"), "sketch names can't climb out", h.sketch_path("../../etc"))
r, said = h.tool_firmware({"action": "compile", "name": "desk-arm", "board": "esp32"})
check(r["ok"] and "Sketch uses" in r["size"] and r["fqbn"] == "esp32:esp32:esp32", "it compiles for the ESP32", r)
calls = [json.loads(x)["args"] for x in open(LOG)]
check(["core", "install", "esp32:esp32"] in calls and ["lib", "install", "ESP32Servo"] in calls,
      "the board family and the firmware's libraries are installed the first time", calls[:6])
check(all(json.loads(x)["data"].startswith(h.tools_dir()) for x in open(LOG)), "in StellAI's own tools folder")
n_install = sum(1 for c in calls if c[:2] == ["core", "install"])
h.tool_firmware({"action": "compile", "name": "desk-arm", "board": "esp32"})
check(sum(1 for x in open(LOG) if '"core", "install"' in x) == n_install, "and not again")
h.tool_firmware({"action": "write", "name": "desk-arm", "code": code.replace("void loop() {", "void loop() {\n  STELLAI_FAKE_ERROR;")})
check(os.path.exists(h.sketch_path("desk-arm") + ".bak"), "the previous version is kept")
r, said = h.tool_firmware({"action": "compile", "name": "desk-arm", "board": "esp32"})
check(not r["ok"] and "was not declared" in r["errors"][0] and "errors" in said.lower(), "compile errors come back to fix", r)
check(h.tool_firmware({"action": "boards"})[0]["boards"] == [{"port": "/dev/ttyUSB7", "name": "ESP32 Dev Module",
                                                              "fqbn": "esp32:esp32:esp32"}], "it sees the plugged-in board")
check(h.extra_ok_needed("firmware", {"action": "upload"}) and not h.extra_ok_needed("firmware", {"action": "compile"}),
      "flashing asks first; compiling doesn't")
r = h.firmware_upload("desk-arm", "esp32")
check(not r["uploaded"] and r["errors"], "it won't flash code that doesn't compile")
h.tool_firmware({"action": "write", "name": "desk-arm", "code": code})
r = h.firmware_upload("desk-arm", "esp32")
check(r["uploaded"] and r["port"] == "/dev/ttyUSB7", "and flashes the board it finds", r)
check(any(c[:3] == ["upload", "-p", "/dev/ttyUSB7"] for c in (json.loads(x)["args"] for x in open(LOG))), "with arduino-cli upload")
try:
    h.tool_firmware({"action": "compile", "name": "desk-arm", "board": "toaster"})
    check(False, "unknown boards")
except ValueError as e:
    check("esp32" in str(e), "an unknown board: she's told the ones it knows")
fw = call(port, "GET", "/firmware")[1]
check(fw["installed"] and fw["sketches"][0]["name"] == "desk-arm", "the web chat sees it", fw)

# ---- Proxmox ------------------------------------------------------------------------------------------------------------
PVE = {"calls": [], "status": {101: "running", 102: "stopped"}}


class FakePVE(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _out(self, code, data):
        body = json.dumps({"data": data}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        if self.headers.get("Authorization") != "PVEAPIToken=stellai@pve!stella=s3cret":
            self._out(401, None)
            return False
        return True

    def do_GET(self):
        if not self._auth():
            return
        p = self.path.replace("/api2/json", "")
        if p == "/version":
            return self._out(200, {"version": "9.1.2"})
        if p == "/nodes":
            return self._out(200, [{"node": "dl380p", "status": "online", "cpu": 0.12, "mem": 40 * 2**30,
                                    "maxmem": 128 * 2**30, "uptime": 864000}])
        if p.startswith("/cluster/resources?type=vm"):
            return self._out(200, [{"vmid": 101, "name": "stellai-test-host", "node": "dl380p", "type": "lxc",
                                    "status": PVE["status"][101], "cpu": 0.3, "mem": 20 * 2**30, "maxmem": 100 * 2**30},
                                   {"vmid": 102, "name": "jellyfin", "node": "dl380p", "type": "qemu",
                                    "status": PVE["status"][102], "maxmem": 8 * 2**30}])
        if p.startswith("/cluster/resources?type=storage"):
            return self._out(200, [{"storage": "local-lvm", "node": "dl380p", "disk": 95, "maxdisk": 100}])
        return self._out(404, None)

    def do_POST(self):
        if not self._auth():
            return
        n = int(self.headers.get("Content-Length") or 0)
        PVE["calls"].append((self.path.replace("/api2/json", ""), self.rfile.read(n).decode()))
        if "/status/start" in self.path:
            PVE["status"][102] = "running"
        return self._out(200, "UPID:dl380p:0001:task")


pve = serve(FakePVE)
st, r = call(port, "POST", "/integrations/proxmox", {"url": f"http://127.0.0.1:{pve}", "token_id": "stellai@pve!stella",
                                                     "secret": "wrong"})
check(st == 400 and "token" in r["error"], "a wrong token is caught before it's saved", r)
check(not h.tool_visible({}, "proxmox"), "Proxmox isn't offered until it's set up")
st, r = call(port, "POST", "/integrations/proxmox", {"url": f"http://127.0.0.1:{pve}/", "token_id": "stellai@pve!stella",
                                                     "secret": "s3cret"})
check(st == 200 and r["version"] == "9.1.2", "Proxmox is tested and saved", r)
check(b"s3cret" not in open(h._ext_path("proxmox-secrets.json"), "rb").read(), "the secret is stored encrypted")
check(h.tool_visible({}, "proxmox"), "then Stella gets the tool")
r, _ = h.tool_proxmox({"action": "status"})
check(r["nodes"][0]["maxmem_gb"] == 128 and len(r["guests"]) == 2 and r["running"] == 1, "she sees the host and its guests", r)
check(h.extra_ok_needed("proxmox", {"action": "start"}) and h.extra_ok_needed("proxmox", {"action": "backup"})
      and not h.extra_ok_needed("proxmox", {"action": "status"}), "changes ask first, looking doesn't")
r, said = h.tool_proxmox({"action": "start", "guest": "jellyfin"})
check(PVE["calls"][-1][0] == "/nodes/dl380p/qemu/102/status/start" and "jellyfin" in said, "a guest starts by name", PVE["calls"])
h.tool_proxmox({"action": "snapshot", "guest": "102", "snapshot": "before update"})
check(PVE["calls"][-1][0].endswith("/qemu/102/snapshot") and "snapname=before_update" in PVE["calls"][-1][1],
      "snapshots get a safe name", PVE["calls"][-1])
h.tool_proxmox({"action": "backup", "guest": "102"})
check(PVE["calls"][-1][0] == "/nodes/dl380p/vzdump" and "mode=snapshot" in PVE["calls"][-1][1], "and backups", PVE["calls"][-1])
import socket as _s   # noqa: E402
real = _s.gethostname
h.socket.gethostname = lambda: "stellai-test-host"
try:
    h.tool_proxmox({"action": "shutdown", "guest": "101"})
    check(False, "she won't shut herself down")
except RuntimeError as e:
    check("where I'm running" in str(e), "she won't shut down the container she runs in", str(e))
h.socket.gethostname = real
rep = h.run_doctor()
px = [c for c in rep["checks"] if c["name"] == "Proxmox"]
check(px and px[0]["state"] == "warn" and "local-lvm 95" in px[0]["detail"], "the health check warns about full storage", px)

# ---- ntfy -------------------------------------------------------------------------------------------------------------------
NT = []


class FakeNtfy(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        NT.append({"body": json.loads(self.rfile.read(n)), "auth": self.headers.get("Authorization", "")})
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


nt = serve(FakeNtfy)
st, r = call(port, "GET", "/integrations/ntfy")
check(st == 200 and r["topic"].startswith("stellai-") and len(r["topic"]) > 20 and not r["on"],
      "a long random topic is made; nothing is sent until it's switched on", r)
check(call(port, "POST", "/integrations/ntfy", {"topic": "a b"})[0] == 400, "topics are checked")
st, r = call(port, "POST", "/integrations/ntfy", {"on": True, "server": f"http://127.0.0.1:{nt}", "token": "tk_abc", "test": True})
check(st == 200 and NT and NT[-1]["body"]["title"] == "StellAI test" and NT[-1]["auth"] == "Bearer tk_abc",
      "a test notification arrives, with the access token", NT[-1:])
check(r["subscribe"]["app"].startswith("ntfy://127.0.0.1:") and r["subscribe"]["app"].endswith("?secure=false"),
      "the phone gets a subscribe link", r["subscribe"])


def wait_ntfy(n):
    end = time.time() + 5
    while len(NT) < n and time.time() < end:
        time.sleep(0.05)
    return len(NT) >= n


n = len(NT)
h.alert_add("Backup failed", "The disk is full", kind="error", urgent=True)
check(wait_ntfy(n + 1) and NT[-1]["body"]["priority"] == 5 and NT[-1]["body"]["message"] == "The disk is full",
      "urgent alerts ring loudly", NT[-1:])
n = len(NT)
h.approval_request("action", "Turn off the heater", "the living room", risk="normal", wait=5)
check(wait_ntfy(n + 1) and NT[-1]["body"]["title"].startswith("Needs your OK"), "requests for your OK ring too", NT[-1:])
n = len(NT)
h.task_start("quick job", lambda t: ({}, "done"))
time.sleep(0.5)
check(len(NT) == n, "finished background jobs don't ring")
call(port, "POST", "/integrations/ntfy", {"detail": "short"})
n = len(NT)
h.alert_add("Front door", "Someone is at the door: a person in a red coat", kind="camera")
check(wait_ntfy(n + 1) and "red coat" not in json.dumps(NT[-1]["body"]), "short notifications keep details off the lock screen",
      NT[-1:])
call(port, "POST", "/integrations/ntfy", {"detail": "full"})
h.CHATS.add_reminder("Take the bread out", int(time.time() * 1000) - 5000)
n = len(NT)
h._ntfy_reminders(time.time())
h._ntfy_reminders(time.time())
check(len(NT) == n + 1 and "bread" in NT[-1]["body"]["title"], "a reminder that comes due rings once", NT[-2:])
r, _ = h.tool_notify_phone({"text": "Your print is done", "title": "Printer"})
check(NT[-1]["body"]["message"] == "Your print is done", "Stella can send one herself")

# ---- Immich -------------------------------------------------------------------------------------------------------------------
IM = {"calls": []}
AID = "0a1b2c3d-0000-4000-8000-000000000001"
JPEG = b"\xff\xd8\xff\xe0fakejpeg"


class FakeImmich(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _out(self, data, ctype="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ok(self):
        if self.headers.get("x-api-key") != "imm-key":
            self.send_response(401)
            self.end_headers()
            return False
        return True

    def do_GET(self):
        if not self._ok():
            return
        IM["calls"].append(("GET", self.path, None))
        if self.path == "/api/server/ping":
            return self._out({"res": "pong"})
        if self.path == "/api/albums":
            return self._out([{"id": "al1", "albumName": "Lake trip 2025", "assetCount": 2}])
        if self.path == "/api/albums/al1":
            return self._out({"assets": [{"id": AID, "type": "IMAGE"}, {"id": AID.replace("1", "2"), "type": "IMAGE"}]})
        if self.path == "/api/people":
            return self._out({"people": [{"id": "p1", "name": "Mom"}]})
        if self.path.startswith(f"/api/assets/{AID}/thumbnail"):
            return self._out(JPEG, "image/jpeg")
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if not self._ok():
            return
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        IM["calls"].append(("POST", self.path, body))
        items = [{"id": AID, "type": "IMAGE", "localDateTime": "2025-07-04T18:20:00", "originalFileName": "lake.jpg",
                  "exifInfo": {"city": "Regina", "country": "Canada"}, "people": [{"name": "Mom"}]},
                 {"id": "vid-0000-0000-0000-000000000000", "type": "VIDEO"}]
        return self._out({"assets": {"items": items, "total": 2}})


imp = serve(FakeImmich)
check(call(port, "POST", "/integrations/immich", {"url": f"http://127.0.0.1:{imp}", "key": "nope"})[0] == 400,
      "a wrong Immich key is caught")
st, r = call(port, "POST", "/integrations/immich", {"url": f"http://127.0.0.1:{imp}", "key": "imm-key"})
check(st == 200 and r["ping"] == {"res": "pong"}, "Immich is tested and saved", r)
r, _ = h.tool_photos_library({"action": "search", "query": "sunset at the lake"})
check(r["found"] == 2 and r["photos"][0]["place"] == "Regina, Canada" and r["photos"][0]["when"] == "2025-07-04 18:20"
      and IM["calls"][-1][1] == "/api/search/smart" and IM["calls"][-1][2]["query"] == "sunset at the lake",
      "smart search finds photos by what's in them", r)
h.tool_photos_library({"action": "search", "person": "mom", "after": "2024-01-01"})
check(IM["calls"][-1][1] == "/api/search/metadata" and IM["calls"][-1][2]["personIds"] == ["p1"]
      and IM["calls"][-1][2]["takenAfter"] == "2024-01-01", "and by person and date", IM["calls"][-1])
r, said = h.tool_photos_library({"action": "show", "album": "lake", "room": "Living room", "interval": 5})
sh = call(port, "GET", "/screens")[1]["showing"]["Living room"]
check(sh["kind"] == "slideshow" and sh["srcs"][0] == f"/immich/asset/{AID}.jpg" and sh["interval"] == 5 and len(sh["srcs"]) == 2,
      "an album becomes a slideshow on the TV", sh)
r, _ = h.tool_photos_library({"action": "show", "query": "lake"})
check(r["showing"] == 1, "videos are left out of slideshows", r)
with urllib.request.urlopen(f"http://127.0.0.1:{port}/immich/asset/{AID}.jpg?key=s") as f:
    check(f.read() == JPEG and f.headers["Content-Type"] == "image/jpeg", "the screens get the pictures through this server")
check(call(port, "GET", f"/immich/asset/{AID}.jpg", key="")[0] == 401, "only with a key")
st, r = call(port, "POST", "/people", {"name": "Robin", "role": "adult"})
robin = next(p for p in r["profiles"] if p["name"] == "Robin")
g = h.tool_gate({"profile": robin["id"]}, "", "photos_library", {"action": "search"})
check(g and "owner" in g[0]["error"], "the photo library is the owner's", g)

# ---- the web chat ---------------------------------------------------------------------------------------------------------------
page = h.WEBCHAT_HTML
for needle in ("function openIntegrations", 'id="intBtn"', 's.kind === "slideshow"', "/integrations/ntfy"):
    check(needle in page, f"the web chat has {needle}")
check(all(f in h.FEATURES_DEFAULT for f in ("firmware", "proxmox", "ntfy", "immich")), "each has a feature switch")
done()
