"""0.53: the seeing arm. A camera above the desk finds things, taught spots turn a place in that picture into where
the arm hovers, the wrist camera lines up the grab, and checks it's holding it. The world here is simulated: the arm
simulator moves, and the "cameras" report what they'd see from where the arm really is."""
import io
import json
import os
import socket
import sys
import threading
import time

from helpers import ROOT, call, check, done, start_hub

sys.path.insert(0, os.path.join(ROOT, "tools"))
import stellai_device_sim as sim   # noqa: E402

h, web, tmp, port = start_hub()

# ---- the pure pieces ------------------------------------------------------------------------------------------------
check(h.parse_location('{"found": true, "x": 620, "y": 550}') == (0.62, 0.55), "reads the model's 0–1000 answer")
check(h.parse_location('Sure! ```json\n{"x": 0.3, "y": 0.4}\n```') == (0.3, 0.4), "and 0–1 answers wrapped in chatter")
check(h.parse_location('{"found": false}') is None and h.parse_location("I don't see it") is None,
      "not there is not there")
check(h.parse_location('{"x": 5000, "y": 10}') is None, "off the picture is not a place")
spots = [{"x": 0.2, "y": 0.2, "joints": {"base": -30, "shoulder": 40}}, {"x": 0.8, "y": 0.2, "joints": {"base": 30, "shoulder": 40}},
         {"x": 0.5, "y": 0.7, "joints": {"base": 0, "shoulder": 100}}]
check(h.pose_for_pixel(spots, 0.8, 0.2) == {"base": 30, "shoulder": 40}, "a taught spot gives its own pose")
mid = h.pose_for_pixel(spots, 0.5, 0.35)
check(-5 < mid["base"] < 5 and 40 < mid["shoulder"] < 100, "between spots, a blend of the nearest", mid)
for bad, why in ((spots[:2], "at least 3"), (spots, "outside the area")):
    try:
        h.pose_for_pixel(bad, 0.05, 0.95)
        check(False, why)
    except ValueError as e:
        check(why in str(e), f"says so: {why}", str(e))

# the quick tracker follows a patch from one picture to the next
from PIL import Image, ImageDraw   # noqa: E402


def picture(cx, cy):
    im = Image.new("RGB", (320, 240), (90, 90, 90))
    d = ImageDraw.Draw(im)
    for i in range(0, 320, 40):
        d.line([(i, 0), (i, 240)], fill=(110, 110, 110))
    d.ellipse([cx - 18, cy - 18, cx + 18, cy + 18], fill=(220, 40, 40))
    d.rectangle([cx - 6, cy - 30, cx + 6, cy - 18], fill=(40, 40, 220))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return b.getvalue()


t = h.track(picture(160, 120), 0.5, 0.5, picture(190, 100))
check(t and abs(t[0] - 190 / 320) < 0.03 and abs(t[1] - 100 / 240) < 0.04, "the tracker follows it without the model", t)
check(h.track(b"not a picture", 0.5, 0.5, b"nor this") is None, "and steps aside when it can't")

# ---- a simulated desk ------------------------------------------------------------------------------------------------
arm = sim.Arm()
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(2)


def accept():
    while True:
        c, _ = srv.accept()
        threading.Thread(target=sim.serve, args=(c, arm, "Desk arm"), daemon=True).start()


threading.Thread(target=accept, daemon=True).start()
link = h.connect_device(f"127.0.0.1:{srv.getsockname()[1]}")
link = h.find_device(kind="arm")
call(port, "POST", "/peripherals/settings", {"speed_cap": 100})
THINGS = {"the red screwdriver": (0.62, 0.55), "the blue box": (0.3, 0.42)}
LOOKS = []


def gripper_at():
    return 0.5 + arm.pos["base"] / 200, 0.15 + arm.pos["shoulder"] / 200


def snapshot(cam):
    LOOKS.append(cam["name"])
    return f"{cam['name']}|{time.time()}".encode()


def describe(jpeg, q=""):
    cam = jpeg.decode().split("|")[0]
    what = next((k for k in THINGS if k in q), None)
    if not what:
        return '{"found": false}'
    ox, oy = THINGS[what]
    if cam == "Desk top":
        return f'{{"found": true, "x": {ox * 1000:.0f}, "y": {oy * 1000:.0f}}}'
    gx, gy = gripper_at()
    wx, wy = 0.5 + (ox - gx) * 4, 0.5 + (oy - gy) * 4
    return f'{{"found": true, "x": {wx * 1000:.0f}, "y": {wy * 1000:.0f}}}' if 0 <= wx <= 1 and 0 <= wy <= 1 else '{"found": false}'


h.camera_snapshot = snapshot
h.find_camera = lambda want="", room="": {"name": want or "Desk top", "on": True}
h.all_cameras = lambda: [{"name": "Desk top", "on": True}, {"name": "Gripper cam", "on": True}]
h.describe_image = describe
GRIPPED = []


def look_for(camera, what, room=""):
    gx, gy = gripper_at()
    ox, oy = THINGS["the red screwdriver"]
    ok = arm.grip < 50 and abs(gx - ox) < 0.02 and abs(gy - oy) < 0.02
    GRIPPED.append(ok)
    return ok, "a screwdriver in the gripper" if ok else "an empty gripper", b""


h.look_for = look_for

try:
    h.tool_arm({"action": "pick", "what": "the red screwdriver"})
    check(False, "she needs to know which camera is above the desk")
except ValueError as e:
    check("camera above the desk" in str(e), "she needs to know which camera is above the desk", str(e))

aid = link.id
v = call(port, "POST", f"/arms/{aid}/vision", {"overhead": "Desk top", "wrist": "Gripper cam"})[1]
check(v["overhead"] == "Desk top" and v["wrist"] == "Gripper cam", "the two cameras are linked to the arm", v)
check(call(port, "GET", f"/arms/{aid}/vision")[1]["cameras"] == ["Desk top", "Gripper cam"], "the settings list the cameras")

# teaching: move above a spot, click where the gripper is in the overhead picture
for b in (-40, 0, 40):
    for s in (40, 80, 120):
        h.arm_move(link, {"base": b, "shoulder": s}, wait=20)
        gx, gy = gripper_at()
        call(port, "POST", f"/arms/{aid}/spot", {"x": round(gx, 4), "y": round(gy, 4)})
code, r = call(port, "POST", f"/arms/{aid}/spot", {"down": True})
check(code == 400 and "hasn't moved down" in r["error"], "down needs the arm to go down first", r)
h.arm_move(link, {"elbow": 30}, relative=True, wait=20)
v = call(port, "POST", f"/arms/{aid}/spot", {"down": True})[1]
check(len(v["spots"]) == 9 and v["down"] == {"elbow": 30.0}, "nine spots and how far down the desk is", v)
h.arm_move(link, {"elbow": 90}, wait=20)

lines = []
h._seeing_arm_doctor(lambda *a: lines.append(a))
check(lines and lines[0][1] == "ok" and "9 spots" in lines[0][2], "the health check rates the teaching", lines)
r, said = h.tool_arm({"action": "find", "what": "the red screwdriver"})
check(r["found"] and r["reachable"] and "(image:" in said, "find: it's there, within reach, with the picture", said)
r, said = h.tool_arm({"action": "find", "what": "a unicorn"})
check(r == {"found": False} and "can't see" in said, "and says when it isn't", said)

LOOKS.clear()
r, said = h.tool_arm({"action": "pick", "what": "the red screwdriver"})
gx, gy = gripper_at()
check(r["centred_within"] is not None and r["centred_within"] < 0.15, "the wrist camera lined it up", r)
check(abs(gx - 0.62) < 0.02 and abs(gy - 0.55) < 0.02, "right above it", (gx, gy))
check(arm.grip < 50 and r["holding"] is True and said == "Picked up the red screwdriver", "grabbed, and checked", said)
check(LOOKS[0] == "Desk top" and "Gripper cam" in LOOKS, "overhead first, then the wrist", LOOKS)
check(abs(arm.pos["elbow"] - 90) < 1, "lifted back up after the grab", arm.pos)

r, said = h.tool_arm({"action": "place", "what": "the blue box"})
gx, gy = gripper_at()
check(abs(gx - 0.3) < 0.03 and abs(gy - 0.42) < 0.03 and arm.grip > 50, "put it in the box and let go", (gx, gy, arm.grip))

# a failed grab is said plainly
THINGS["the red screwdriver"] = (0.4, 0.5)
h.look_for = lambda *a, **k: (False, "an empty gripper", b"")
r, said = h.tool_arm({"action": "pick", "what": "the red screwdriver"})
check(r["holding"] is False and "not holding it" in said, "a missed grab is reported, not claimed", said)

# safety: the emergency stop holds the seeing arm too
h.estop("test")
try:
    h.tool_arm({"action": "pick", "what": "the red screwdriver"})
    check(False, "the stop holds it")
except RuntimeError:
    check(True, "the emergency stop holds the seeing arm")
h.estop_release("test")

# forgetting a spot, starting over
v = call(port, "POST", f"/arms/{aid}/vision", {"remove": 0})[1]
check(len(v["spots"]) == 8, "one spot can be removed", len(v["spots"]))
v = call(port, "POST", f"/arms/{aid}/vision", {"clear": True})[1]
lines = []
h._seeing_arm_doctor(lambda *a: lines.append(a))
check(lines and lines[0][1] == "warn" and "Teach 4 to 9" in lines[0][3], "and says when it's not enough", lines)
check(v["spots"] == [] and v["down"] == {} and v["overhead"] == "Desk top", "or all, keeping the cameras", v)
check("pick (what=" in json.dumps(h.SERVER_TOOLS["arm"][1]), "the arm tool knows find, pick and place")

# ---- the myCobot and xArm bridges, with stand-ins for their SDKs ----------------------------------------------------
import stellai_mycobot_bridge as mcb   # noqa: E402
import stellai_xarm_bridge as xab      # noqa: E402


class FakeCobot:
    def __init__(self):
        self.angles, self.calls = [0.0] * 6, []

    def get_angles(self):
        return list(self.angles)

    def send_angles(self, a, speed):
        self.calls.append(("send_angles", a, speed))
        self.angles = list(a)

    def set_gripper_value(self, v, speed):
        self.calls.append(("grip", v))

    def stop(self):
        self.calls.append(("stop",))

    def release_all_servos(self):
        self.calls.append(("limp",))

    def power_on(self):
        self.calls.append(("power_on",))


def settle(a):
    for _ in range(60):
        if not a.moving():
            return True
        time.sleep(0.05)
    return False


mc = FakeCobot()
cobot = mcb.MyCobotArm(mc)
hello = sim.hello("myCobot", cobot)
check([j["name"] for j in hello["joints"]] == ["base", "shoulder", "elbow", "wrist", "wrist_turn", "flange"]
      and hello["id"] == "mycobot" and hello["actions"][0]["name"] == "teach", "the myCobot describes itself", hello["joints"][0])
cobot.move({"base": 400, "elbow": 30}, 40)
check(mc.calls[-1] == ("send_angles", [165, 0.0, 30.0, 0.0, 0.0, 0.0], 40) and settle(cobot),
      "one call with every angle, within its limits, at the capped speed", mc.calls[-1])
cobot.set_grip(0)
check(("grip", 0) in mc.calls and settle(cobot), "the gripper closes, and it says when it's done")
cobot.stop()
cobot.release()
check(mc.calls[-2:] == [("stop",), ("power_on",)], "stop, and woken again by the release")
check(cobot.action("teach", {"on": True}).startswith("teach") and mc.calls[-1] == ("limp",), "teach mode goes limp")
check(len(mcb.joints_for("280", 4)) == 4, "myPalletizer: four joints")


class FakeXArm:
    def __init__(self):
        self.angles, self.calls, self.mode = [0.0] * 7, [], 0

    def get_servo_angle(self, is_radian=False):
        return 0, list(self.angles)

    def set_servo_angle(self, angle, speed, is_radian, wait):
        self.calls.append(("angles", angle, round(speed)))
        self.angles = list(angle) + [0.0]

    def set_gripper_enable(self, on):
        self.calls.append(("gripper_on",))

    def set_gripper_position(self, pos, wait=False):
        self.calls.append(("gripper", pos))

    def open_lite6_gripper(self):
        self.calls.append(("lite_open",))

    def close_lite6_gripper(self):
        self.calls.append(("lite_close",))

    def emergency_stop(self):
        self.calls.append(("estop",))

    def set_mode(self, m):
        self.mode = m

    def set_state(self, s):
        pass

    def clean_error(self):
        self.calls.append(("clean",))

    def motion_enable(self, enable=True):
        self.calls.append(("enable",))


xa = FakeXArm()
x6 = xab.XArm(xa, "xarm6")
check(len(x6.joints) == 6 and x6.joints[2]["min"] == -220 and x6.joints[2]["max"] == 8, "the xArm 6's joints and limits", x6.joints[2])
x6.move({"base": 90, "elbow": -300}, 50)
check(xa.calls[-1] == ("angles", [90, 0.0, -220, 0.0, 0.0, 0.0], 90) and settle(x6), "speed is a share of its top speed", xa.calls[-1])
x6.set_grip(50)
check(("gripper", 425) in xa.calls, "the gripper's 0–850 from a percentage")
x6.action("teach", {"on": True})
check(xa.mode == 2, "teach mode is the arm's own manual mode")
x6.action("teach", {"on": False})
x6.stop()
x6.release()
check(xa.calls[-3:] == [("estop",), ("clean",), ("enable",)] and xa.mode == 0,
      "its own emergency stop, then cleared and enabled again", xa.calls[-4:])
lite = xab.XArm(FakeXArm(), "lite6")
lite.set_grip(0)
check(lite.api.calls[-1] == ("lite_close",) and lite.joints[2]["home"] == 0, "the Lite 6's gripper closes")
done()
