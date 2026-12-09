"""0.45: showing things on the avatar screens, and hardware (a robot arm) through the StellAI device protocol: limits,
speed cap, poses, the emergency stop, the watchdog, who may use it, and the arm firmware's protocol."""
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.request

from helpers import call, check, done, start_hub

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import stellai_device_sim as sim   # noqa: E402

h, web, tmp, port = start_hub()


def events(since=0):
    return call(port, "GET", f"/avatar/events?since={since}")[1]


# ---- show on screen ---------------------------------------------------------------------------------------------------
seq = events()["seq"]
r, said = h.tool_show_on_screen({"what": "chart", "title": "Watts this week", "labels": ["Mon", "Tue", "Wed"],
                                 "series": [{"name": "server", "values": [120, 140, 95]}], "unit": "W", "room": "Living room"})
check(r["showing"] == "chart" and r["room"] == "Living room" and "Living room" in said, "a chart goes to one room's screen", said)
ev = [e for e in events(seq)["events"] if e["state"] == "show"]
check(ev and ev[-1]["room"] == "Living room" and ev[-1]["show"]["series"][0]["values"] == [120, 140, 95]
      and ev[-1]["show"]["chart_type"] == "bar", "screens hear about it with everything needed to draw it", ev)
check(call(port, "GET", "/screens")[1]["showing"]["Living room"]["kind"] == "chart", "a screen that opens later catches up")
for bad, why in (({"what": "hologram"}, "what to show"), ({"what": "chart", "series": [{"values": ["x"]}]}, "numbers"),
                 ({"what": "web", "url": "file:///etc/passwd"}, "web address"), ({"what": "image", "image": "../x"}, "which picture"),
                 ({"what": "camera"}, "no cameras")):
    try:
        h.build_show(bad)
        check(False, f"refuses {bad}")
    except ValueError as e:
        check(why in str(e), f"says what's wrong with {bad['what']}", str(e))
s = h.build_show({"what": "video", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"})
check(s["kind"] == "web" and s["src"].startswith("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"), "YouTube plays embedded", s)
s = h.build_show({"what": "image", "image": "image:0123456789abcdef"})
check(s["src"] == "/images/0123456789abcdef.jpg", "a chat photo is shown from the server", s)
cid = "chat-notes"
did = h.CHATS.create_doc(cid, "Shopping", "# Shopping\n- milk", "text", "")
s = h.build_show({"what": "document", "document": "Shopping", "conversation_id": cid})
check(s["title"] == "Shopping" and "milk" in s["text"], "this chat's documents can be shown", s)
h.tool_show_on_screen({"what": "dashboard"})
check(set(call(port, "GET", "/screens")[1]["showing"]) == {""}, "showing on every screen replaces each room's")
d = call(port, "GET", "/screens/dashboard")[1]
check(re.fullmatch(r"\d\d:\d\d", d["time"]) and isinstance(d["sections"], list), "the dashboard has its data", d)
seq = events()["seq"]
h.tool_screen_back({})
check(any(e["state"] == "show_end" for e in events(seq)["events"]) and not call(port, "GET", "/screens")[1]["showing"],
      "back to Stella")
st, r = call(port, "POST", "/screens/show", {"what": "text", "text": "**Dinner at 7**", "seconds": 1})
check(st == 200 and r["show"]["seconds"] == 1, "the apps can show things too")
time.sleep(1.2)
check(not call(port, "GET", "/screens")[1]["showing"], "and it ends on time")
call(port, "POST", "/features", {"screens": False})
check(not h.tool_visible({}, "show_on_screen") and call(port, "POST", "/screens/show", {"what": "dashboard"})[0] == 400,
      "the feature switch turns it off")
call(port, "POST", "/features", {"screens": True})
# camera views are the owner's
st, r = call(port, "POST", "/people", {"name": "Robin", "role": "adult"})
robin = next(p for p in r["profiles"] if p["name"] == "Robin")
gate = h.tool_gate({"profile": robin["id"]}, "", "show_on_screen", {"what": "camera"})
check(gate and "owner" in gate[0]["error"], "an adult can't put the cameras on the TV", gate)
check(h.tool_gate({"profile": robin["id"]}, "", "show_on_screen", {"what": "dashboard"}) is None, "but can show the dashboard")

# ---- hardware: nothing connected --------------------------------------------------------------------------------------
check(not h.tool_visible({}, "arm") and not h.tool_visible({}, "device") and h._devices_context({}) == ("", ""),
      "no hardware: Stella isn't told about arm tools")

# ---- a (simulated) arm on the network -------------------------------------------------------------------------------
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(4)
sim_port = srv.getsockname()[1]
ARM = sim.Arm()


def accept():
    while True:
        try:
            c, _ = srv.accept()
        except OSError:
            return
        threading.Thread(target=sim.serve, args=(c, ARM, "Bench arm", 1.5), daemon=True).start()


threading.Thread(target=accept, daemon=True).start()
st, r = call(port, "POST", "/peripherals/connect", {"address": f"127.0.0.1:{sim_port}"})
check(st == 200 and r["info"]["kind"] == "arm" and len(r["info"]["joints"]) == 4 and r["info"]["gripper"],
      "an arm says what it is when it connects", r)
lst = call(port, "GET", "/peripherals")[1]
check(lst["devices"][0]["connected"] and f"127.0.0.1:{sim_port}" in lst["network"], "it's listed and remembered", lst)
check(h.tool_visible({}, "arm") and "Bench arm" in h._devices_context({})[0] and "base -90…90" in h._devices_context({})[0],
      "Stella is told what's connected, with each joint's limits")
check(any(a["kind"] == "device" for a in h.alerts_list(10)) if hasattr(h, "alerts_list") else True, "a new device is announced")

r, said = h.tool_arm({"action": "move", "joints": {"base": 150, "ELBOW": 40}, "speed": 100})
check(r["moved"] == {"base": 90.0, "elbow": 40.0} and r["clipped_to_limits"] and r["arrived"],
      "a move past a joint's limit stops at the limit, and she's told", r)
check(abs(ARM.pos["base"] - 90) < 0.2, "the arm really went there", ARM.pos)
check(max(ARM.speed.values()) <= 0.5 * 120 + 0.01, "never faster than the speed cap (50 %)", ARM.speed)
try:
    h.tool_arm({"action": "move", "joints": {"knee": 10}})
    check(False, "unknown joints are refused")
except ValueError as e:
    check("base" in str(e), "an unknown joint: she's told the real ones", str(e))
call(port, "POST", "/peripherals/bench-arm", {})
dev_id = lst["devices"][0]["id"]
st, _ = call(port, "POST", f"/peripherals/{dev_id}", {"limits": {"base": [-30, 30]}, "speed": 20})
r, _ = h.tool_arm({"action": "move", "joints": {"base": 60}})
check(st == 200 and r["moved"]["base"] == 30.0, "narrower limits from the settings win", r)
check(abs(ARM.speed["base"] - 90 * 0.2) < 0.01, "and so does the device's own speed cap", ARM.speed)
r, _ = h.tool_arm({"action": "move", "joints": {"base": -10}, "relative": True})
check(r["moved"]["base"] == 20.0, "small nudges from where it is", r)
r, _ = h.tool_arm({"action": "close"})
check(r["gripper"] == 0 and r["holding"], "the gripper closes", r)
h.tool_arm({"action": "save_pose", "pose": "hand off"})
h.tool_arm({"action": "home"})
check(abs(ARM.pos["base"]) < 0.2, "home", ARM.pos)
r, _ = h.tool_arm({"action": "pose", "pose": "Hand Off"})
check(abs(ARM.pos["base"] - 20) < 0.2 and abs(ARM.pos["elbow"] - 40) < 0.2, "saved poses come back", ARM.pos)
r, _ = h.tool_arm({"action": "pose", "pose": "rest"})
check(abs(ARM.pos["elbow"] - 140) < 0.5, "and the device's own poses", ARM.pos)
r, _ = h.tool_device({"action": "run", "device": "bench", "name": "led", "params": {"on": True, "evil": 1}})
check(r["ok"] and r["params"] == {"on": True}, "its own actions run, with only the parameters it declared", r)

# ---- the emergency stop -------------------------------------------------------------------------------------------------
seq = events()["seq"]
st, r = call(port, "POST", "/peripherals/stop", {})
check(st == 200 and r["stopped"] == 1 and ARM.stopped, "STOP reaches the arm at once")
check(any(e["state"] == "estop" and e["text"] == "on" for e in events(seq)["events"]), "every screen shows it")
for a in ({"action": "move", "joints": {"base": 0}}, {"action": "open"}, {"action": "home"}):
    try:
        h.tool_arm(a)
        check(False, f"nothing moves while stopped: {a}")
    except RuntimeError as e:
        check("a person" in str(e), f"{a['action']} is refused while stopped")
check("emergency stop is ON" in h._devices_context({})[0], "Stella knows it's on")
for tool in (h.tool_arm, h.tool_device):
    try:
        tool({"action": "release"})
        check(False, "Stella has no way to release it")
    except (ValueError, RuntimeError) as e:
        check(h.HW["estop"], f"Stella has no way to release it ({e})")
# a kid's tablet can press STOP, but not release it
st, r = call(port, "POST", "/people", {"name": "Sam", "role": "kid"})
sam = next(p for p in r["profiles"] if p["name"] == "Sam")
kid = call(port, "POST", "/devices", {"name": "Sam's tablet", "profile": sam["id"]})[1]["key"]


def as_key(key, method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, data=json.dumps(body or {}).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as f:
            return f.status
    except urllib.error.HTTPError as e:
        return e.code


check(as_key(kid, "POST", "/peripherals/stop") == 200, "a kid's tablet can press STOP")
check(as_key(kid, "POST", "/peripherals/release") == 403, "but not release it")
check(call(port, "POST", "/peripherals/stop", {}, key="")[0] == 401, "a stranger can't (it needs a key)")
st, r = call(port, "POST", "/peripherals/release", {"by": "test"})
check(st == 200 and not r["estop"] and not ARM.stopped, "a person releases it")
r, _ = h.tool_arm({"action": "stop"})
check(r["stopped"] and h.HW["estop"], "Stella can stop everything herself")
call(port, "POST", "/peripherals/release", {})

# ---- who may use it -------------------------------------------------------------------------------------------------------
check(not h.tool_visible({"profile": sam["id"]}, "arm") and not h.tool_visible({"profile": sam["id"]}, "device"),
      "kids and guests can't use hardware")
check("arm" in h.CHANGING_TOOLS and "device" in h.CHANGING_TOOLS, "after outside content, moves need an OK")

# ---- the watchdog ---------------------------------------------------------------------------------------------------------
link = h.find_device("bench")
ARM.speed = {k: 1.0 for k in ARM.speed}
link.t.write(b'{"id":99,"cmd":"move","joints":{"base":-30},"speed":1}\n')        # slow: still moving 2 s later
h.HW["links"] = {}            # the server "dies": no more pings
time.sleep(2.5)
check(ARM.stopped, "the arm stops on its own when the server goes quiet")
ARM.stopped = False
link.close()

# ---- a device that isn't one ---------------------------------------------------------------------------------------------
junk = socket.socket()
junk.bind(("127.0.0.1", 0))
junk.listen(1)
threading.Thread(target=lambda: (junk.accept()[0].sendall(b"HTTP/1.0 200 OK\r\n\r\nhello"), time.sleep(9)), daemon=True).start()
st, r = call(port, "POST", "/peripherals/connect", {"address": f"127.0.0.1:{junk.getsockname()[1]}", "remember": False})
check(st == 400 and "protocol" in r["error"], "something else on that port is refused", r)
bad = h._clean_hello({"name": "x" * 500, "kind": "rocket", "joints": [{"name": "a b;c", "min": 90, "max": -90}] * 30})
check(len(bad["name"]) == 40 and bad["kind"] == "other" and len(bad["joints"]) == 12 and bad["joints"][0]["min"] == -90
      and bad["joints"][0]["name"] == "a_b_c", "what a device says about itself is checked", bad["joints"][0])

# ---- the firmware speaks the same protocol ------------------------------------------------------------------------------
ino = open(os.path.join(ROOT, "firmware", "stellai-arm", "stellai-arm.ino")).read()
for cmd in ("hello", "state", "move", "grip", "home", "stop", "release", "action", "ping"):
    check(f'"{cmd}"' in ino, f"the arm firmware handles {cmd}")
check("WATCHDOG_MS" in ino and 'stopNow("watchdog")' in ino and "clampf(v, JOINTS[i].minDeg, JOINTS[i].maxDeg)" in ino,
      "the firmware has its own watchdog and limits")
check(ino.count("{") == ino.count("}"), "the firmware's braces balance")

# ---- the web chat and the docs --------------------------------------------------------------------------------------------
page = h.WEBCHAT_HTML
for needle in ("function showOpen", "function drawChart", "function hwStopShow", "function openHardware", 'id="hwBtn"',
               "screenShowEvent(ev", "/peripherals/stop"):
    check(needle in page, f"the web chat has {needle}")
doc = open(os.path.join(ROOT, "docs", "devices.md")).read()
check("## The protocol" in doc and "Proxmox" in doc and "BRIDGE" in doc, "docs/devices.md explains it")
done()
