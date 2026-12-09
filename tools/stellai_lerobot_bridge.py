#!/usr/bin/env python3
"""Bridge: a LeRobot SO-100 / SO-101 follower arm (Feetech bus servos) as a StellAI device.

Run it on the computer the arm is plugged into (with LeRobot installed: pip install "lerobot[feetech]"), after
calibrating the arm with LeRobot's own tools:

    python3 tools/stellai_lerobot_bridge.py --port /dev/ttyACM0 --id my_arm
    python3 tools/stellai_lerobot_bridge.py --robot so100 --port COM5 --listen 7777

Then in the web chat: Settings → Hardware → Add by address → that-computer:7777. Stella drives it like any other arm
(limits, speed cap, poses, the emergency stop).

Teaching by demonstration: ask Stella to turn on "teach" (or run the action from Settings → Hardware). The motors go
limp, you move the arm by hand, and "save this pose" remembers where it is. Teach off makes it hold again.
Bus servos report where they really are, so Stella sees the true position, also while you move it.
"""
import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stellai_device_sim as proto   # noqa: E402 - the protocol side is shared with the simulator

SO_JOINTS = [   # LeRobot's names; degrees, with the limits kept a little inside the mechanical ones
    {"name": "shoulder_pan", "min": -110, "max": 110, "home": 0, "max_speed": 90, "description": "turns left/right"},
    {"name": "shoulder_lift", "min": -100, "max": 100, "home": 0, "max_speed": 70},
    {"name": "elbow_flex", "min": -95, "max": 95, "home": 0, "max_speed": 70},
    {"name": "wrist_flex", "min": -95, "max": 95, "home": 0, "max_speed": 120},
    {"name": "wrist_roll", "min": -150, "max": 150, "home": 0, "max_speed": 150},
]


def load_robot(kind, port, robot_id):
    """LeRobot's follower arm, connected (the import paths of LeRobot 0.3 and later)."""
    if kind == "so100":
        from lerobot.robots.so100_follower import SO100Follower as Robot, SO100FollowerConfig as Config
    else:
        from lerobot.robots.so101_follower import SO101Follower as Robot, SO101FollowerConfig as Config
    try:
        cfg = Config(port=port, id=robot_id, use_degrees=True)
    except TypeError:            # older LeRobot: no use_degrees (positions are -100..100 then)
        cfg = Config(port=port, id=robot_id)
    robot = Robot(cfg)
    robot.connect()
    return robot


class LeRobotArm:
    firmware = "stellai-lerobot-bridge 1.0"
    joints = SO_JOINTS
    gripper = {"min": 0, "max": 100, "unit": "%", "open": 100, "closed": 0}
    actions = [{"name": "teach", "description": "motors go limp so you can move the arm by hand (on), or hold again (off)",
                "params": {"on": "boolean"}}]
    sensors = [{"name": "teaching", "unit": ""}]
    poses = {}

    def __init__(self, robot, device_id="lerobot-arm"):
        self.robot = robot
        self.device_id = device_id
        self.lock = threading.Lock()
        self.pos = {j["name"]: 0.0 for j in self.joints}
        self.grip = 0.0
        self.target = None
        self.grip_target = None
        self.speed = {j["name"]: j["max_speed"] * 0.5 for j in self.joints}
        self.stopped = False
        self.teaching = False
        self.read()
        threading.Thread(target=self._drive, daemon=True).start()

    def read(self):
        obs = self.robot.get_observation()
        with self.lock:
            for j in self.joints:
                v = obs.get(f"{j['name']}.pos")
                if v is not None:
                    self.pos[j["name"]] = float(v)
            if obs.get("gripper.pos") is not None:
                self.grip = float(obs["gripper.pos"])

    def move(self, joints, speed_pct):
        with self.lock:
            self.target = dict(self.target or self.pos)
            for name, v in joints.items():
                j = next(x for x in self.joints if x["name"] == name)
                self.target[name] = max(j["min"], min(j["max"], float(v)))
                self.speed[name] = j["max_speed"] * max(1, min(100, speed_pct)) / 100

    def set_grip(self, value):
        with self.lock:
            self.grip_target = max(0.0, min(100.0, float(value)))

    def stop(self):
        with self.lock:
            self.stopped = True
            self.target = None
            self.grip_target = None

    def moving(self):
        with self.lock:
            t, g = self.target, self.grip_target
            return bool((t and any(abs(t[k] - self.pos[k]) > 0.5 for k in t)) or (g is not None and abs(g - self.grip) > 1))

    def step(self, dt):
        pass                     # the drive thread does it (a real arm moves in real time)

    def action(self, name, params):
        if name != "teach":
            raise ValueError("unknown action")
        on = bool(params.get("on", True))
        bus = getattr(self.robot, "bus", None)
        if on:
            self.stop()
            bus.disable_torque() if bus else None
        else:
            self.read()
            bus.enable_torque() if bus else None
            self.stopped = False
        self.teaching = on
        return "teach mode on: move the arm by hand" if on else "holding again"

    def sensors_now(self):
        return {"teaching": self.teaching}

    def _drive(self):
        """30 times a second: read where it is; move a step toward the target at the capped speed."""
        last = time.time()
        while True:
            time.sleep(1 / 30)
            now = time.time()
            dt, last = now - last, now
            try:
                self.read()
                with self.lock:
                    if self.stopped or self.teaching or (self.target is None and self.grip_target is None):
                        continue
                    cmd = {}
                    for k, goal in (self.target or {}).items():
                        d = goal - self.pos[k]
                        stepmax = self.speed[k] * dt * 1.5
                        cmd[f"{k}.pos"] = self.pos[k] + max(-stepmax, min(stepmax, d))
                    if self.grip_target is not None:
                        d = self.grip_target - self.grip
                        cmd["gripper.pos"] = self.grip + max(-120 * dt, min(120 * dt, d))
                if cmd:
                    self.robot.send_action(cmd)
            except Exception as e:   # noqa: BLE001 - a bad read never kills the bridge
                print(f"bridge: {e}", flush=True)
                time.sleep(0.5)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--robot", choices=["so101", "so100"], default="so101")
    ap.add_argument("--port", required=True, help="the arm's USB port: /dev/ttyACM0, COM5…")
    ap.add_argument("--id", default="my_arm", help="the id you calibrated it under in LeRobot")
    ap.add_argument("--name", default="LeRobot arm")
    ap.add_argument("--listen", type=int, default=7777)
    a = ap.parse_args(argv)
    arm = LeRobotArm(load_robot(a.robot, a.port, a.id), f"lerobot-{a.id}")
    proto.run_server(arm, a.name, "0.0.0.0", a.listen)


if __name__ == "__main__":
    main()
