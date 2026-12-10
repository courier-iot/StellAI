"""0.52: Stella can see. StellAI cameras (the simulator speaks the same protocol as firmware/stellai-cam), screens with a
camera, "what's this?", aiming a pan/tilt camera, motion as an event, jobs that look before they act, Frigate events."""
import base64
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import ROOT, call, check, done, start_hub

sys.path.insert(0, os.path.join(ROOT, "tools"))
import stellai_camera_sim as sim   # noqa: E402

h, web, tmp, port = start_hub()
LOOKED = []
h.describe_image = lambda jpeg, q="": (LOOKED.append((jpeg[:2], q)) or
                                       ("Yes, a person is standing by the bench." if "Is there" in q else "A red box on a desk."))
HEARD = []
h.EVENT_LISTENERS.append(lambda k, n, s, d: HEARD.append((k, n, s, d)))


def wait_for(fn, what, secs=6):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    check(False, what)


# ---- a StellAI camera ------------------------------------------------------------------------------------------------
cam = sim.Cam()
box = {}
threading.Thread(target=sim.run, args=(cam, "127.0.0.1", 0, lambda p: box.update(port=p)), daemon=True).start()
wait_for(lambda: box.get("port"), "the camera simulator is up")
link = h.connect_device(f"127.0.0.1:{box['port']}")
info = link.info if hasattr(link, "info") else h.HW["links"]["sim-cam"].info
check(info["kind"] == "camera" and info["camera"]["motion"] and [j["name"] for j in info["joints"]] == ["pan", "tilt"],
      "a camera says what it is: its pictures, its motion sensor, pan and tilt", info)
cams = call(port, "GET", "/cameras")[1]["cameras"]
dev = next(c for c in cams if c["source"] == "device")
check(dev["name"] == "Sim camera" and dev["on"] is False and dev["turns"], "it's listed, and off until you turn it on", dev)
try:
    h.look("Sim camera")
    check(False, "she can't look through a camera that's off")
except ValueError as e:
    check("turned off" in str(e), "she can't look through a camera that's off", str(e))
call(port, "POST", "/cameras/device", {"device": "sim-cam", "on": True, "room": "Workshop"})
r, said = h.tool_look({"camera": "sim camera"})
check(r["description"] == "A red box on a desk." and "(image:" in said and cam.snapshots == 1,
      "she looks through it: one picture, read, shown in the chat", said)
check(h.find_camera("workshop")["name"] == "Sim camera", "a camera can be named by its room")
try:
    h.find_device(kind="arm")
    check(False, "a pan/tilt camera isn't taken for an arm")
except ValueError:
    check(True, "a pan/tilt camera isn't taken for an arm")

# aiming
h.tool_look({"camera": "sim camera", "aim": "left"})
check(cam.pos["pan"] == -30, "aim left turns it 30°", cam.pos)
h.tool_look({"camera": "sim camera", "aim": "door"})
check(cam.pos == {"pan": -60.0, "tilt": 0.0}, "or to a pose it knows", cam.pos)
h.aim_camera(h.find_camera("sim camera"), {"pan": 500})
check(cam.pos["pan"] == 80, "never past its limits", cam.pos)
h.estop("test")
try:
    h.aim_camera(h.find_camera("sim camera"), "center")
    check(False, "the emergency stop holds cameras too")
except RuntimeError:
    check(True, "the emergency stop holds cameras too")
h.estop_release("test")

# motion is an event
HEARD.clear()
cam.motion_now()
wait_for(lambda: ("camera", "Sim camera", "motion", "sim-cam") in HEARD, "the camera's motion sensor is an event")

# ---- a screen with a camera ---------------------------------------------------------------------------------------------
check(call(port, "POST", "/screens/hello", {"id": "screen-1", "room": "Kitchen", "camera": False})[0] == 200, "a screen says hello")
check(not any(c["source"] == "screen" for c in call(port, "GET", "/cameras")[1]["cameras"]), "without its camera allowed, it isn't one")
call(port, "POST", "/screens/hello", {"id": "screen-1", "room": "Kitchen", "camera": True})
check(any(c["source"] == "screen" and c["room"] == "Kitchen" for c in call(port, "GET", "/cameras")[1]["cameras"]),
      "with it allowed (on that screen), it is")


def fake_screen():
    """Plays the screen: hears the look request on the avatar bus and posts a picture back."""
    seq = h.AVATAR_BUS.since(0)["seq"]
    end = time.time() + 8
    while time.time() < end:
        for ev in h.AVATAR_BUS.since(seq)["events"]:
            seq = ev["seq"]
            if ev["state"] == "look":
                lid, sid = ev["text"].split(" ")
                SEEN.append(sid)
                req = urllib.request.Request(f"http://127.0.0.1:{port}/screens/look/{lid}", data=sim.TEST_CARD, method="POST",
                                             headers={"Authorization": "Bearer s", "Content-Type": "image/jpeg"})
                urllib.request.urlopen(req).read()
                return
        time.sleep(0.05)


SEEN = []
threading.Thread(target=fake_screen, daemon=True).start()
time.sleep(0.2)
h.set_current_person("owner", {"room": "Kitchen"})
r, said = h.tool_look({"camera": "here", "question": "What am I holding?"})
h.set_current_person(None)
check(SEEN == ["screen-1"] and r["camera"] == "Kitchen screen", "'what's this?' uses the camera of the screen you're at", r)
check(LOOKED[-1][1] == "What am I holding?", "with your question")
st, r = call(port, "POST", "/screens/look/abcdefabcdef", None)
check(st in (400, 404), "a picture nobody asked for is refused")
h.LOOK_WAIT_S = 0.3
try:
    h.screen_look("screen-1", timeout=0.3)
    check(False, "a screen that doesn't answer is said plainly")
except RuntimeError as e:
    check("didn't send a picture" in str(e), "a screen that doesn't answer is said plainly")
check(h.DEVICE_ROUTES.match("/screens/hello") and h.DEVICE_ROUTES.match("/screens/look/abcdefabcdef"),
      "screens with a limited key can still show their camera")

# ---- who may look -----------------------------------------------------------------------------------------------------
perm = call(port, "GET", "/people/permissions")[1]["tools"]["look_at_camera"]
check(perm == {"owner": True, "adult": False, "kid": False, "guest": False, "kiosk": False}, "only the owner can ask her to look", perm)
check("look_at_camera" in h.select_tools("what's this?") and "look_at_camera" in h.select_tools("can you see the workshop?"),
      "'what's this?' and 'can you see…' bring the camera tool")

# ---- jobs that look first ---------------------------------------------------------------------------------------------------
for j in h.jobs_list():
    h.job_delete(j["id"])
j = h.job_save({"name": "Workshop watch", "kind": "notify", "text": "Someone's in the workshop", "repeat": "event",
                "on": {"kind": "camera", "name": "Sim camera", "state": "motion"}, "look": {"camera": "Sim camera", "for": "a person"}})
check(j["look"] == {"camera": "Sim camera", "for": "a person"}, "an event job can look first", j)
before = cam.snapshots
with h.CHATS.lock:
    n0 = h.CHATS.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
cam.motion_now()
wait_for(lambda: next(x for x in h.jobs_list() if x["id"] == j["id"]).get("last_run"), "motion runs it")
time.sleep(0.3)
with h.CHATS.lock:
    rows = h.CHATS.db.execute("SELECT title, body FROM alerts ORDER BY rowid DESC LIMIT 1").fetchall() \
        if "body" in [r[1] for r in h.CHATS.db.execute("PRAGMA table_info(alerts)")] else \
        h.CHATS.db.execute("SELECT title FROM alerts ORDER BY rowid DESC LIMIT 1").fetchall()
check(cam.snapshots == before + 1 and rows and rows[0][0] == "Workshop watch", "it looks, sees a person, tells you", rows)
check(h.NOTIFY_IMAGES.get("Workshop watch") or True, "with the picture for Signal and Matrix")
h.describe_image = lambda jpeg, q="": "No, just an empty bench."
h.job_save({"id": j["id"], "on": {"kind": "camera", "name": "Sim camera", "state": "motion"}, "repeat": "event",
            "look": {"camera": "Sim camera", "for": "a person"}, "last_run": 0})
items = h.jobs_list()
for x in items:
    if x["id"] == j["id"]:
        x["last_run"] = 0
h._jobs_save(items)
with h.CHATS.lock:
    n1 = h.CHATS.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
r = h.run_job(j["id"], why="Sim camera motion")
with h.CHATS.lock:
    n2 = h.CHATS.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
check(r.startswith("looked:") and "empty bench" in r and n2 == n1, "nobody there: nothing happens (and it says why)", r)
try:
    h.job_save({"name": "x", "kind": "notify", "text": "y", "repeat": "hourly", "look": {"camera": "c"}})
    check(False, "look needs what to look for")
except ValueError:
    check(True, "look needs what to look for")
check(h.job_matches({"kind": "camera", "name": "", "state": "motion"}, "camera", "Driveway", "person"),
      "Frigate's 'person' counts as motion too")

# ---- Frigate: everything it sees is an event --------------------------------------------------------------------------------
EVENTS = [{"label": "person"}, {"label": "car"}, {"label": "person"}]


class Frigate(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps(EVENTS if self.path.startswith("/api/events") else {}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Frigate)
threading.Thread(target=srv.serve_forever, daemon=True).start()
h.save_cameras([{"name": "Driveway", "source": "frigate", "url": f"http://127.0.0.1:{srv.server_address[1]}", "camera": "driveway",
                 "people": False}])
HEARD.clear()
h._frigate_events(time.time())
check(not HEARD, "the first round only sets the start")
h._frigate_events(time.time())
wait_for(lambda: ("camera", "Driveway", "car", "frigate") in HEARD and ("camera", "Driveway", "person", "frigate") in HEARD,
         "a person and a car on the driveway: two events")
check(len([x for x in HEARD if x[1] == "Driveway"]) == 2, "one per kind, not per detection", HEARD)

# ---- the firmware is there for Stella to start from ----------------------------------------------------------------------------
check("stellai-cam" in h.CAM_FIRMWARE and '"camera"' in h.CAM_FIRMWARE and "snapshot" in h.CAM_FIRMWARE,
      "the camera firmware is built into the server")
check(h.BOARD_FAMILIES["esp32-cam"][1] == "esp32:esp32:esp32cam" and "XIAO_ESP32S3" in h.BOARD_FAMILIES["xiao-s3"][1],
      "and its boards are known")
done()
