"""The shared part of the bridges for arms whose own controller plans the motion (myCobot, xArm / Lite 6).

The bridge sends the goal angles once with a speed; the arm's controller moves there smoothly. A reader thread asks
where the joints are a few times a second, so Stella sees the true position, also while you move the arm by hand in
teach mode. The emergency stop goes to the arm's own stop. Subclasses fill in the SDK calls marked SDK.
"""
import threading
import time


class SdkArm:
    firmware = "stellai-sdk-bridge 1.0"
    joints = []
    gripper = {"min": 0, "max": 100, "unit": "%", "open": 100, "closed": 0}
    actions = [{"name": "teach", "description": "motors go limp so you can move the arm by hand (on), or hold again (off)",
                "params": {"on": "boolean"}}]
    sensors = [{"name": "teaching", "unit": ""}]
    poses = {}
    tolerance = 1.0           # degrees: close enough to the goal counts as arrived
    poll = 0.1

    def __init__(self, device_id):
        self.device_id = device_id
        self.lock = threading.Lock()
        self.pos = {j["name"]: float(j["home"]) for j in self.joints}
        self.grip = float(self.gripper["open"])
        self.target = None
        self.grip_target = None
        self.grip_since = 0.0
        self.stopped = False
        self.teaching = False
        self.read()
        threading.Thread(target=self._reader, daemon=True).start()

    # ---- SDK: subclasses -------------------------------------------------------------------------------------------
    def sdk_angles(self):                 # -> list of degrees, in self.joints order (or None if it didn't answer)
        raise NotImplementedError

    def sdk_move(self, angles, speed_pct):
        raise NotImplementedError

    def sdk_grip(self, value):            # value in % (0 closed … 100 open)
        raise NotImplementedError

    def sdk_stop(self):
        raise NotImplementedError

    def sdk_limp(self, on):
        raise NotImplementedError

    def sdk_wake(self):                   # after an emergency stop
        pass

    # ---- the device-protocol side ----------------------------------------------------------------------------------
    def read(self):
        a = self.sdk_angles()
        if a and len(a) >= len(self.joints):
            with self.lock:
                for j, v in zip(self.joints, a):
                    self.pos[j["name"]] = float(v)

    def move(self, joints, speed_pct):
        with self.lock:
            goal = dict(self.target or self.pos)
            for name, v in joints.items():
                j = next(x for x in self.joints if x["name"] == name)
                goal[name] = max(j["min"], min(j["max"], float(v)))
            self.target = goal
            angles = [goal[j["name"]] for j in self.joints]
        self.sdk_move(angles, max(1, min(100, speed_pct)))

    def set_grip(self, value):
        v = max(self.gripper["min"], min(self.gripper["max"], float(value)))
        with self.lock:
            self.grip_target, self.grip_since = v, time.time()
        self.sdk_grip(v)

    def stop(self):
        with self.lock:
            self.stopped = True
            self.target = None
            self.grip_target = None
        self.sdk_stop()

    def release(self):
        self.sdk_wake()

    def moving(self):
        with self.lock:
            t = self.target
            if t and any(abs(t[k] - self.pos[k]) > self.tolerance for k in t):
                return True
            # grippers seldom report their position: give them a moment
            return self.grip_target is not None and time.time() - self.grip_since < 1.0

    def step(self, dt):
        pass                               # the arm's controller moves in real time

    def action(self, name, params):
        if name != "teach":
            raise ValueError("unknown action")
        on = bool(params.get("on", True))
        if on:
            with self.lock:
                self.target = None
            self.sdk_limp(True)
        else:
            self.read()
            self.sdk_limp(False)
        self.teaching = on
        return "teach mode on: move the arm by hand" if on else "holding again"

    def sensors_now(self):
        return {"teaching": self.teaching}

    def _reader(self):
        while True:
            time.sleep(self.poll)
            try:
                self.read()
                with self.lock:
                    if self.grip_target is not None and time.time() - self.grip_since >= 1.0:
                        self.grip, self.grip_target = self.grip_target, None
            except Exception as e:   # noqa: BLE001 - a bad read never kills the bridge
                print(f"bridge: {e}", flush=True)
                time.sleep(0.5)
