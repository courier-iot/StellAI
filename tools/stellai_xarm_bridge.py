#!/usr/bin/env python3
"""Bridge: a UFACTORY xArm 5 / 6 / 7 or Lite 6 as a StellAI device, over the network.

Run it on any computer that can reach the arm's control box (pip install xarm-python-sdk):

    python3 tools/stellai_xarm_bridge.py --ip 192.168.1.185 --model lite6
    python3 tools/stellai_xarm_bridge.py --ip 192.168.1.185 --model xarm6 --listen 7777

Then in the web chat: Settings → Hardware → Add by address → that-computer:7777. Stella drives it like any other arm
(limits, speed cap, poses, the emergency stop), and can pick things up by sight with a camera above the desk and one
on the gripper (Settings → Hardware → the arm → Teach the camera).

These are strong arms: keep the speed cap low while you try things, and set safety sensors for the space around it.
Teach mode is the arm's own manual mode: you move it by hand.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stellai_device_sim as proto   # noqa: E402 - the protocol side is shared with the simulator
from stellai_sdk_arm import SdkArm   # noqa: E402

MODELS = {   # degrees, kept inside the makers' ranges (and away from the full-turn joints' wrap-around)
    "xarm5": [(-170, 170), (-115, 118), (-220, 8), (-95, 178), (-170, 170)],
    "xarm6": [(-170, 170), (-115, 118), (-220, 8), (-170, 170), (-95, 178), (-170, 170)],
    "xarm7": [(-170, 170), (-115, 118), (-170, 170), (-3, 220), (-170, 170), (-95, 178), (-170, 170)],
    "lite6": [(-170, 170), (-148, 148), (0, 295), (-170, 170), (-120, 120), (-170, 170)],
}
NAMES = {5: ["base", "shoulder", "elbow", "wrist", "wrist_turn"],
         6: ["base", "shoulder", "elbow", "forearm_turn", "wrist", "wrist_turn"],
         7: ["base", "shoulder", "upper_turn", "elbow", "forearm_turn", "wrist", "wrist_turn"]}
TOP_SPEED = 180     # °/s, the SDK's joint speed limit


def joints_for(model):
    lims = MODELS[model]
    names = NAMES[len(lims)]
    return [{"name": n, "min": lo, "max": hi, "home": 0 if lo <= 0 <= hi else lo, "max_speed": TOP_SPEED,
             **({"description": "turns left/right"} if i == 0 else {})} for i, (n, (lo, hi)) in enumerate(zip(names, lims))]


def load_xarm(ip):
    from xarm.wrapper import XArmAPI
    arm = XArmAPI(ip)
    arm.motion_enable(enable=True)
    arm.set_mode(0)
    arm.set_state(0)
    return arm


class XArm(SdkArm):
    firmware = "stellai-xarm-bridge 1.0"

    def __init__(self, api, model="xarm6", device_id="xarm"):
        self.api = api
        self.model = model
        self.joints = joints_for(model)
        if model != "lite6":
            try:
                api.set_gripper_enable(True)
            except Exception:   # noqa: BLE001 - no gripper fitted
                pass
        super().__init__(device_id)

    def sdk_angles(self):
        code, a = self.api.get_servo_angle(is_radian=False)
        return list(a)[:len(self.joints)] if code == 0 and a else None

    def sdk_move(self, angles, speed_pct):
        self.api.set_servo_angle(angle=[round(a, 2) for a in angles], speed=TOP_SPEED * speed_pct / 100,
                                 is_radian=False, wait=False)

    def sdk_grip(self, value):
        if self.model == "lite6":
            self.api.open_lite6_gripper() if value >= 50 else self.api.close_lite6_gripper()
        else:
            self.api.set_gripper_position(round(850 * value / 100), wait=False)

    def sdk_stop(self):
        self.api.emergency_stop()

    def sdk_limp(self, on):
        self.api.set_mode(2 if on else 0)
        self.api.set_state(0)

    def sdk_wake(self):
        self.api.clean_error()
        self.api.motion_enable(enable=True)
        self.api.set_mode(0)
        self.api.set_state(0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ip", required=True, help="the control box's address")
    ap.add_argument("--model", choices=sorted(MODELS), default="xarm6")
    ap.add_argument("--name", default="")
    ap.add_argument("--listen", type=int, default=7777)
    a = ap.parse_args(argv)
    name = a.name or {"lite6": "Lite 6"}.get(a.model, a.model.replace("xarm", "xArm "))
    arm = XArm(load_xarm(a.ip), a.model, f"{a.model}-{a.ip.replace('.', '-')}")
    proto.run_server(arm, name, "0.0.0.0", a.listen)


if __name__ == "__main__":
    main()
