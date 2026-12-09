#!/usr/bin/env python3
"""Bridge: any ROS 2 arm (ros2_control) as a StellAI device.

Run it on a computer in the robot's ROS 2 network, with ROS 2 sourced (source /opt/ros/jazzy/setup.bash):

    python3 tools/stellai_ros2_bridge.py --joints base,shoulder,elbow,wrist \
        --controller /arm_controller/joint_trajectory --gripper-topic /gripper_controller/commands

It reads /joint_states (where the arm really is) and sends trajectories to the controller you name, so Stella
drives a MoveIt or ros2_control arm like any other StellAI arm: limits, speed cap, poses, the emergency stop.
Positions are in degrees on Stella's side and radians on the ROS side (the bridge converts).

Limits: --limits base=-170:170,shoulder=-90:90 (degrees). Joints without one get -180..180.
Gripper: --gripper-topic takes a Float64MultiArray position controller; --gripper-open/--gripper-closed are its
values for 100% and 0%.
"""
import argparse
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stellai_device_sim as proto   # noqa: E402


class Ros2Arm:
    firmware = "stellai-ros2-bridge 1.0"
    gripper = {"min": 0, "max": 100, "unit": "%", "open": 100, "closed": 0}
    actions = []
    sensors = [{"name": "ros_ok", "unit": ""}]
    poses = {}

    def __init__(self, node, joints, controller, gripper_topic="", grip_open=0.04, grip_closed=0.0, device_id="ros2-arm"):
        from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
        from sensor_msgs.msg import JointState
        from std_msgs.msg import Float64MultiArray
        self._JT, self._JTP, self._F64 = JointTrajectory, JointTrajectoryPoint, Float64MultiArray
        self.node, self.device_id = node, device_id
        self.joints = joints
        self.names = [j["name"] for j in joints]
        self.pos = {n: 0.0 for n in self.names}
        self.grip, self.grip_open, self.grip_closed = 0.0, grip_open, grip_closed
        self.target, self.until = None, 0.0
        self.stopped = False
        self.seen = 0.0
        self.lock = threading.Lock()
        self.pub = node.create_publisher(JointTrajectory, controller, 10)
        self.gpub = node.create_publisher(Float64MultiArray, gripper_topic, 10) if gripper_topic else None
        node.create_subscription(JointState, "/joint_states", self._states, 20)

    def _states(self, msg):
        with self.lock:
            for n, p in zip(msg.name, msg.position):
                if n in self.pos:
                    self.pos[n] = math.degrees(p)
            self.seen = time.time()

    def _send(self, goal, seconds):
        jt = self._JT()
        jt.joint_names = list(goal)
        pt = self._JTP()
        pt.positions = [math.radians(v) for v in goal.values()]
        pt.time_from_start.sec = int(seconds)
        pt.time_from_start.nanosec = int((seconds % 1) * 1e9)
        jt.points = [pt]
        self.pub.publish(jt)

    def move(self, joints, speed_pct):
        with self.lock:
            goal = {}
            secs = 0.5
            for n, v in joints.items():
                j = next(x for x in self.joints if x["name"] == n)
                goal[n] = max(j["min"], min(j["max"], float(v)))
                speed = j["max_speed"] * max(1, min(100, speed_pct)) / 100
                secs = max(secs, abs(goal[n] - self.pos[n]) / speed)
            self.target, self.until = goal, time.time() + secs
        self._send(goal, secs)

    def set_grip(self, value):
        if not self.gpub:
            raise RuntimeError("this arm has no gripper topic")
        v = max(0.0, min(100.0, float(value)))
        msg = self._F64()
        msg.data = [self.grip_closed + (self.grip_open - self.grip_closed) * v / 100]
        self.gpub.publish(msg)
        self.grip = v

    def stop(self):
        """Holds where it is now (an empty trajectory would let some controllers drift)."""
        with self.lock:
            self.stopped = True
            here = dict(self.pos)
            self.target = None
        self._send(here, 0.1)

    def moving(self):
        return self.target is not None and time.time() < self.until + 0.5

    def step(self, dt):
        pass

    def sensors_now(self):
        return {"ros_ok": time.time() - self.seen < 2}


def parse_joints(names, limits, max_speed):
    lim = {}
    for part in (limits or "").split(","):
        if "=" in part:
            n, rng = part.split("=", 1)
            lo, hi = rng.split(":")
            lim[n.strip()] = (float(lo), float(hi))
    out = []
    for n in [x.strip() for x in names.split(",") if x.strip()]:
        lo, hi = lim.get(n, (-180.0, 180.0))
        out.append({"name": n, "min": lo, "max": hi, "home": max(lo, min(hi, 0.0)), "max_speed": max_speed})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--joints", required=True, help="the arm's joint names, in order")
    ap.add_argument("--controller", default="/arm_controller/joint_trajectory")
    ap.add_argument("--limits", default="", help="name=min:max,… in degrees")
    ap.add_argument("--max-speed", type=float, default=60, help="degrees per second at 100%%")
    ap.add_argument("--gripper-topic", default="")
    ap.add_argument("--gripper-open", type=float, default=0.04)
    ap.add_argument("--gripper-closed", type=float, default=0.0)
    ap.add_argument("--name", default="ROS 2 arm")
    ap.add_argument("--listen", type=int, default=7777)
    a = ap.parse_args(argv)
    try:
        import rclpy
    except ImportError:
        sys.exit("ROS 2 isn't loaded here: source /opt/ros/<distro>/setup.bash first")
    rclpy.init()
    node = rclpy.create_node("stellai_bridge")
    arm = Ros2Arm(node, parse_joints(a.joints, a.limits, a.max_speed), a.controller, a.gripper_topic,
                  a.gripper_open, a.gripper_closed)
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()
    proto.run_server(arm, a.name, "0.0.0.0", a.listen)


if __name__ == "__main__":
    main()
