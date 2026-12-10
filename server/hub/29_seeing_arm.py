# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- The seeing arm (0.53): an overhead camera finds things, a wrist camera lines up the grab -------------------------
#
# "Pick up the red screwdriver": the overhead camera (one of Stella's cameras, above the desk) finds it; taught spots
# turn where it is in the picture into where the arm should hover; the wrist camera (a small camera on the gripper)
# nudges the arm until the thing is centred; the arm goes down by the taught amount, grips, lifts, and the wrist camera
# checks it's really holding it. "Put it in the blue box" works the same way, opening instead of gripping.
#
# Teaching (once, Settings → Hardware → the arm → Teach the camera): move the arm above a spot on the desk with the
# sliders, click where the gripper is in the overhead picture, save; do that for 4–9 spots spread over the area she
# should reach. Then lower it to the desk from the last spot and save "down". Between taught spots the arm's angles are
# blended from the nearest ones, which suits the small area of a desk; outside it she says so instead of guessing.
#
# Speed: each proper look is a few seconds on the vision model. While centring, a quick tracker (when this computer's
# Python has numpy and Pillow) follows the thing between looks, so only the first look needs the model.
# Safety: every move goes through the arm's limits, the speed cap, the emergency stop and the safety sensors.

ARM_EYES_MAX_SPOTS = 30
CENTRED = 0.06            # within 6 % of the picture's middle counts as centred
NUDGE_MAX = 10.0          # degrees per correction


def arm_vision(link_id):
    v = (devices_settings()["known"].get(link_id) or {}).get("vision") or {}
    return {"overhead": v.get("overhead", ""), "wrist": v.get("wrist", ""), "spots": v.get("spots") or [],
            "down": v.get("down") or {}, "reach_joint": v.get("reach_joint", ""), "check_grip": v.get("check_grip", True)}


def save_arm_vision(link_id, **changes):
    s = devices_settings()
    k = s["known"].setdefault(link_id, {})
    v = k.setdefault("vision", {})
    for key, val in changes.items():
        if val is not None:
            v[key] = val
    save_devices_settings(s)
    return arm_vision(link_id)


def _arm_link(name=""):
    return find_device(name, "arm")


def _joints_now(link):
    link.send("state", timeout=3)
    pos = (link.state or {}).get("joints") or {}
    if not pos:
        raise RuntimeError(f"{link.info['name']} didn't say where its joints are")
    return {k: _num(v) for k, v in pos.items()}


# ---- finding things in a picture ------------------------------------------------------------------------------------
LOCATE_PROMPT = ("Find {what} in this picture. Answer only with JSON: {{\"found\": true, \"x\": X, \"y\": Y}} where X and "
                 "Y are the centre of it, from 0 (left/top) to 1000 (right/bottom); or {{\"found\": false}} if it isn't "
                 "there. If there are several, pick the clearest one.")


def parse_location(text):
    """(x, y) as 0..1 from the vision model's answer, or None."""
    t = str(text or "")
    if re.search(r'"found"\s*:\s*false', t, re.I):
        return None
    m = re.search(r'"x"\s*:\s*(-?[\d.]+)\D+?"y"\s*:\s*(-?[\d.]+)', t) or \
        re.search(r"\(\s*(\d{1,4}(?:\.\d+)?)\s*,\s*(\d{1,4}(?:\.\d+)?)\s*\)", t)
    if not m:
        return None
    x, y = float(m.group(1)), float(m.group(2))
    if x > 1 or y > 1:                    # 0..1000 (as asked), or pixels of a 1000-ish image
        x, y = x / 1000, y / 1000
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return None
    return round(x, 4), round(y, 4)


def locate(camera, what):
    """Where something is in a camera's picture: (x, y, jpeg) with x, y from 0 to 1, or (None, None, jpeg)."""
    cam = find_camera(camera)
    jpeg = camera_snapshot(cam)
    loc = parse_location(describe_image(jpeg, LOCATE_PROMPT.format(what=what)))
    return (loc[0], loc[1], jpeg) if loc else (None, None, jpeg)


# ---- the quick tracker (numpy + Pillow, when this Python has them) ----------------------------------------------------
def _gray(jpeg, width=160):
    import io
    import numpy as np
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg)).convert("L")
    h = max(1, round(im.height * width / im.width))
    return np.asarray(im.resize((width, h)), dtype="float32")


def track(prev_jpeg, x, y, new_jpeg, size=0.18):
    """Follows a small patch around (x, y) from one picture to the next (normalised cross-correlation); returns the new
    (x, y), or None when it can't (no numpy/Pillow, or the patch is lost)."""
    try:
        import numpy as np
        a, b = _gray(prev_jpeg), _gray(new_jpeg)
    except Exception:   # noqa: BLE001 - no numpy/Pillow, or not a picture: the vision model does it instead
        return None
    h, w = a.shape
    r = max(4, int(min(w, h) * size / 2))
    cx, cy = int(x * w), int(y * h)
    if cx - r < 0 or cy - r < 0 or cx + r > w or cy + r > h or b.shape != a.shape:
        return None
    t = a[cy - r:cy + r, cx - r:cx + r]
    t = (t - t.mean()) / (t.std() + 1e-6)
    best, at = -2.0, None
    for yy in range(r, h - r, 2):
        for xx in range(r, w - r, 2):
            p = b[yy - r:yy + r, xx - r:xx + r]
            score = float(((p - p.mean()) / (p.std() + 1e-6) * t).mean())
            if score > best:
                best, at = score, (xx, yy)
    if not at or best < 0.6:
        return None
    return at[0] / w, at[1] / h


# ---- taught spots: picture position -> arm angles ----------------------------------------------------------------------
def pose_for_pixel(spots, x, y, reach=0.22):
    """The arm's angles for a spot in the overhead picture, blended from the nearest taught spots (inverse distance)."""
    if len(spots) < 3:
        raise ValueError("teach the camera at least 3 spots first (Settings → Hardware → the arm → Teach the camera)")
    dist = sorted(((math.hypot(s["x"] - x, s["y"] - y), s) for s in spots), key=lambda d: d[0])
    if dist[0][0] < 1e-6:
        return dict(dist[0][1]["joints"])
    spacing = max(min(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for b in spots if b is not a) for a in spots)
    if dist[0][0] > max(reach, 0.6 * spacing):    # sparse spots reach a little further than tight ones
        raise ValueError("that's outside the area I was taught to reach (teach a spot near it, or move it closer)")
    near = dist[:4]
    weights = [1 / (d * d) for d, _ in near]
    total = sum(weights)
    names = set().union(*(s["joints"].keys() for _, s in near))
    return {n: round(sum(w * s["joints"].get(n, 0) for w, (_, s) in zip(weights, near)) / total, 2) for n in names}


# ---- the moves ---------------------------------------------------------------------------------------------------------
def _reach_joint(link, v):
    names = [j["name"] for j in link.info["joints"]]
    if v["reach_joint"] in names:
        return v["reach_joint"]
    return names[1] if len(names) > 1 else names[0]


def centre_with_wrist(link, wrist, what, v, tries=4):
    """Nudges the arm until <what> is in the middle of the wrist camera's picture. Returns how far off it ended."""
    base = link.info["joints"][0]["name"]
    reach = _reach_joint(link, v)
    _joints_now(link)                    # relative nudges start from where it really is
    x, y, jpeg = locate(wrist, what)
    if x is None:
        raise RuntimeError(f"the wrist camera can't see {what}")
    gains = {}
    for joint, axis in ((base, 0), (reach, 1)):     # how far does the picture move per degree? (measured, not assumed)
        arm_move(link, {joint: 3}, relative=True, wait=8)
        x2, y2, jpeg2 = _follow(wrist, what, jpeg, x, y)
        if x2 is None:
            raise RuntimeError(f"lost sight of {what} while lining up")
        moved = (x2 - x) if axis == 0 else (y2 - y)
        gains[joint] = moved / 3 if abs(moved) > 0.003 else None
        x, y, jpeg = x2, y2, jpeg2
    for _ in range(tries):
        ex, ey = x - 0.5, y - 0.5
        if abs(ex) < CENTRED and abs(ey) < CENTRED:
            break
        step = {}
        if gains.get(base):
            step[base] = max(-NUDGE_MAX, min(NUDGE_MAX, -ex / gains[base]))
        if gains.get(reach):
            step[reach] = max(-NUDGE_MAX, min(NUDGE_MAX, -ey / gains[reach]))
        if not step:
            break
        arm_move(link, step, relative=True, wait=8)
        x2, y2, jpeg2 = _follow(wrist, what, jpeg, x, y)
        if x2 is None:
            raise RuntimeError(f"lost sight of {what} while lining up")
        x, y, jpeg = x2, y2, jpeg2
    return round(abs(x - 0.5) + abs(y - 0.5), 3)


def _follow(wrist, what, prev_jpeg, x, y):
    """The next position: the quick tracker when it can, otherwise a proper look."""
    jpeg = camera_snapshot(find_camera(wrist))
    t = track(prev_jpeg, x, y, jpeg)
    if t:
        return t[0], t[1], jpeg
    loc = parse_location(describe_image(jpeg, LOCATE_PROMPT.format(what=what)))
    return (loc[0], loc[1], jpeg) if loc else (None, None, jpeg)


def _down(link, v, sign=1):
    if not v["down"]:
        raise ValueError("teach how far down the desk is first (Settings → Hardware → the arm → Teach the camera → Save down)")
    return arm_move(link, {k: sign * _num(d) for k, d in v["down"].items()}, relative=True, wait=12)


def arm_find(link, what):
    v = arm_vision(link.id)
    if not v["overhead"]:
        raise ValueError("choose the camera above the desk first (Settings → Hardware → the arm → Teach the camera)")
    x, y, jpeg = locate(v["overhead"], what)
    pid = _keep_snapshot(jpeg)
    if x is None:
        return {"found": False}, f"I can't see {what} from above\n![overhead](image:{pid})"
    try:
        pose = pose_for_pixel(v["spots"], x, y)
        reachable = True
    except ValueError:
        pose, reachable = None, False
    return {"found": True, "x": x, "y": y, "reachable": reachable, "hover": pose}, \
        f"Found {what}" + ("" if reachable else " (outside the taught area)") + f"\n![overhead](image:{pid})"


def arm_pick(link, what):
    v = arm_vision(link.id)
    if not v["overhead"]:
        raise ValueError("choose the camera above the desk first (Settings → Hardware → the arm → Teach the camera)")
    _check_stop()
    x, y, jpeg = locate(v["overhead"], what)
    if x is None:
        raise RuntimeError(f"I can't see {what} on the desk")
    hover = pose_for_pixel(v["spots"], x, y)
    arm_move(link, hover, wait=20)
    if link.info.get("gripper"):
        arm_grip(link, "open")
    off = centre_with_wrist(link, v["wrist"], what, v) if v["wrist"] else None
    _down(link, v, 1)
    if link.info.get("gripper"):
        arm_grip(link, "close")
    _down(link, v, -1)
    holding, said = None, ""
    if v["wrist"] and v["check_grip"]:
        holding, said, _ = look_for(v["wrist"], f"{what} held in the gripper")
    timeline_add("device", f"{link.info['name']} picked up {what}", said or "")
    out = {"picked": what, "hover": hover, "centred_within": off, "holding": holding}
    if holding is False:
        return out, f"I tried to pick up {what}, but the wrist camera says I'm not holding it ({said})"
    return out, f"Picked up {what}"


def arm_place(link, where):
    v = arm_vision(link.id)
    _check_stop()
    x, y, jpeg = locate(v["overhead"], where)
    if x is None:
        raise RuntimeError(f"I can't see {where} on the desk")
    arm_move(link, pose_for_pixel(v["spots"], x, y), wait=20)
    if v["wrist"]:
        try:
            centre_with_wrist(link, v["wrist"], where, v, tries=2)
        except RuntimeError:
            pass                           # a big target (a box): close enough from above
    _down(link, v, 1)
    if link.info.get("gripper"):
        arm_grip(link, "open")
    _down(link, v, -1)
    timeline_add("device", f"{link.info['name']} put it on/in {where}")
    return {"placed": where}, f"Put it in {where}"


# ---- teaching -------------------------------------------------------------------------------------------------------------
def teach_spot(link, x, y):
    v = arm_vision(link.id)
    x, y = float(x), float(y)
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("x and y are from 0 to 1 across the picture")
    spots = (v["spots"] + [{"x": round(x, 4), "y": round(y, 4), "joints": _joints_now(link)}])[-ARM_EYES_MAX_SPOTS:]
    return save_arm_vision(link.id, spots=spots)


def teach_down(link):
    """The arm was lowered to the desk from the last taught spot: remember by how much."""
    v = arm_vision(link.id)
    if not v["spots"]:
        raise ValueError("save a spot first, then lower the arm from there and save down")
    now = _joints_now(link)
    last = v["spots"][-1]["joints"]
    down = {k: round(now[k] - last[k], 2) for k in now if k in last and abs(now[k] - last[k]) > 0.2}
    if not down:
        raise ValueError("the arm hasn't moved down from the last spot")
    return save_arm_vision(link.id, down=down)


def _arm_vision_routes(routes, cfg, chats):
    @routes.add("GET", R(r"/arms/([a-z0-9-]{1,40})/vision"))
    def get_arm_vision(self, path, m):
        return self.send_json(200, {**arm_vision(m.group(1)), "cameras": [c["name"] for c in all_cameras() if c.get("on")]})

    @routes.add("POST", R(r"/arms/([a-z0-9-]{1,40})/vision"))   # {overhead, wrist, reach_joint, check_grip, clear, remove}
    def post_arm_vision(self, path, m):
        d = json_body(self)
        aid = m.group(1)
        if d.get("clear"):
            return self.send_json(200, save_arm_vision(aid, spots=[], down={}))
        if "remove" in d:
            spots = arm_vision(aid)["spots"]
            i = int(d["remove"])
            return self.send_json(200, save_arm_vision(aid, spots=[s for n, s in enumerate(spots) if n != i]))
        return self.send_json(200, save_arm_vision(
            aid, overhead=d.get("overhead"), wrist=d.get("wrist"), reach_joint=d.get("reach_joint"),
            check_grip=bool(d["check_grip"]) if "check_grip" in d else None))

    @routes.add("GET", R(r"/arms/([a-z0-9-]{1,40})/overhead\.jpg"))
    def get_overhead(self, path, m):
        v = arm_vision(m.group(1))
        try:
            jpeg = camera_snapshot(find_camera(v["overhead"]))
        except (ValueError, RuntimeError) as e:
            return self.send_json(404, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(jpeg)))
        self.end_headers()
        self.wfile.write(jpeg)

    @routes.add("POST", R(r"/arms/([a-z0-9-]{1,40})/spot"))   # {x, y}: the gripper is there in the overhead picture
    def post_spot(self, path, m):
        try:
            d = json_body(self)
            link = find_device(m.group(1), "arm")
            return self.send_json(200, teach_down(link) if d.get("down") else teach_spot(link, d.get("x"), d.get("y")))
        except (ValueError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_arm_vision_routes)


def _seeing_arm_doctor(add):
    """For each arm that was given cameras: are they there and on, and is the teaching enough?"""
    if not feature_on("hardware"):
        return
    try:
        on = {c["name"] for c in all_cameras() if c.get("on")}
    except Exception:   # noqa: BLE001 - the health check never fails on this
        on = set()
    for aid, k in devices_settings()["known"].items():
        v = k.get("vision") or {}
        if not (v.get("overhead") or v.get("wrist") or v.get("spots")):
            continue
        name = k.get("name") or aid
        missing = [c for c in (v.get("overhead"), v.get("wrist")) if c and c not in on]
        spots = len(v.get("spots") or [])
        if missing:
            add(f"{name}: cameras", "warn", "not on or not connected: " + ", ".join(missing),
                "Turn them on in Settings → Hardware → Cameras (or Home → Cameras).")
        elif not v.get("overhead"):
            add(f"{name}: cameras", "warn", "no camera above the desk", "Choose one in Teach the camera.")
        elif spots < 4 or not v.get("down"):
            add(f"{name}: picking by sight", "warn", f"{spots} spots taught" + ("" if v.get("down") else ", down not taught"),
                "Teach 4 to 9 spots spread over the desk, then Save down (Settings → Hardware → the arm → Teach the camera).")
        else:
            add(f"{name}: picking by sight", "ok", f"{spots} spots · " +
                ("wrist camera lines up the grab" if v.get("wrist") else "no wrist camera: grabs are less exact"),
                "" if v.get("wrist") else "A small camera on the gripper (XIAO ESP32-S3 Sense with stellai-cam) makes grabs exact.")


DOCTOR_EXTRAS.append(_seeing_arm_doctor)
