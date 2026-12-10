#!/usr/bin/env python3
"""Bridge: an Elephant Robotics myCobot 280 / 320 (or mechArm, myPalletizer with --joints 4) as a StellAI device.

Run it on the computer the arm is plugged into (pip install pymycobot):

    python3 tools/stellai_mycobot_bridge.py --port /dev/ttyUSB0
    python3 tools/stellai_mycobot_bridge.py --port COM5 --model 320 --listen 7777

Then in the web chat: Settings → Hardware → Add by address → that-computer:7777. Stella drives it like any other arm
(limits, speed cap, poses, the emergency stop), and with a camera above the desk and one on the gripper she can pick
things up by sight (Settings → Hardware → the arm → Teach the camera).

Teach mode: the servos go limp, you move the arm by hand, "save this pose" remembers where it is.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stellai_device_sim as proto   # noqa: E402 - the protocol side is shared with the simulator
from stellai_sdk_arm import SdkArm   # noqa: E402

NAMES = ["base", "shoulder", "elbow", "wrist", "wrist_turn", "flange"]
LIMITS = {   # degrees, kept a little inside the makers' ranges
    "280": [(-165, 165), (-130, 130), (-145, 145), (-140, 140), (-160, 160), (-175, 175)],
    "320": [(-165, 165), (-130, 130), (-145, 145), (-140, 140), (-160, 160), (-175, 175)],
}


def joints_for(model="280", count=6):
    return [{"name": NAMES[i], "min": lo, "max": hi, "home": 0, "max_speed": 100,
             **({"description": "turns left/right"} if i == 0 else {})}
            for i, (lo, hi) in enumerate(LIMITS.get(model, LIMITS["280"])[:count])]


def load_mycobot(model, port, baud):
    if model == "320":
        from pymycobot import MyCobot320 as Cobot
    else:
        try:
            from pymycobot import MyCobot280 as Cobot
        except ImportError:                  # older pymycobot
            from pymycobot import MyCobot as Cobot
    return Cobot(port, baud)


class MyCobotArm(SdkArm):
    firmware = "stellai-mycobot-bridge 1.0"

    def __init__(self, mc, model="280", count=6, device_id="mycobot"):
        self.mc = mc
        self.joints = joints_for(model, count)
        super().__init__(device_id)

    def sdk_angles(self):
        a = self.mc.get_angles()
        return a if isinstance(a, list) and a else None     # it answers -1 or [] when busy

    def sdk_move(self, angles, speed_pct):
        self.mc.send_angles([round(a, 2) for a in angles], int(speed_pct))

    def sdk_grip(self, value):
        self.mc.set_gripper_value(int(value), 50)

    def sdk_stop(self):
        self.mc.stop()

    def sdk_limp(self, on):
        self.mc.release_all_servos() if on else self.mc.power_on()

    def sdk_wake(self):
        self.mc.power_on()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", required=True, help="the arm's USB port: /dev/ttyUSB0, /dev/ttyAMA0, COM5…")
    ap.add_argument("--model", choices=["280", "320"], default="280")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--joints", type=int, default=6, help="4 for myPalletizer, 6 for myCobot")
    ap.add_argument("--name", default="myCobot")
    ap.add_argument("--listen", type=int, default=7777)
    a = ap.parse_args(argv)
    arm = MyCobotArm(load_mycobot(a.model, a.port, a.baud), a.model, a.joints, f"mycobot-{a.model}")
    proto.run_server(arm, a.name, "0.0.0.0", a.listen)


if __name__ == "__main__":
    main()
