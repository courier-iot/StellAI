#!/usr/bin/env python3
"""A pretend robot arm that speaks the StellAI device protocol (docs/devices.md), for trying Stella's arm control
without hardware, and the starting point of a bridge for a commercial arm.

    python3 tools/stellai_device_sim.py                 # listens on port 7777
    python3 tools/stellai_device_sim.py --port 7778 --name "Test arm"

Then in the web chat: Settings → Hardware → Add by address → 127.0.0.1:7777.

Bridge for a commercial arm (myCobot, xArm, a LeRobot SO-101, anything with a Python SDK): copy this file, keep the
protocol part as it is, and replace the four methods marked BRIDGE with calls to the arm's SDK. StellAI then drives
it like any other arm: limits, speed cap, poses, the emergency stop. Uses only the standard library.
"""
import argparse
import json
import socket
import threading
import time

JOINTS = [
    {"name": "base", "min": -90, "max": 90, "home": 0, "max_speed": 90, "description": "turns left/right"},
    {"name": "shoulder", "min": 0, "max": 150, "home": 90, "max_speed": 60},
    {"name": "elbow", "min": 0, "max": 150, "home": 90, "max_speed": 60},
    {"name": "wrist", "min": -90, "max": 90, "home": 0, "max_speed": 120},
]
GRIPPER = {"min": 0, "max": 100, "unit": "%", "open": 100, "closed": 0}


class Arm:
    """The simulated hardware. BRIDGE: replace these methods with your arm's SDK."""

    def __init__(self):
        self.pos = {j["name"]: float(j["home"]) for j in JOINTS}
        self.target = dict(self.pos)
        self.speed = {j["name"]: j["max_speed"] * 0.5 for j in JOINTS}
        self.grip = 100.0
        self.grip_target = 100.0
        self.stopped = False
        self.lock = threading.Lock()

    def move(self, joints, speed_pct):            # BRIDGE: e.g. mc.send_angles([...], speed)
        with self.lock:
            for name, v in joints.items():
                j = next(x for x in JOINTS if x["name"] == name)
                self.target[name] = max(j["min"], min(j["max"], float(v)))
                self.speed[name] = j["max_speed"] * max(1, min(100, speed_pct)) / 100

    def set_grip(self, value):                     # BRIDGE: e.g. mc.set_gripper_value(value, 50)
        with self.lock:
            self.grip_target = max(GRIPPER["min"], min(GRIPPER["max"], float(value)))

    def stop(self):                                # BRIDGE: e.g. mc.stop() / arm.emergency_stop()
        with self.lock:
            self.stopped = True
            self.target = dict(self.pos)
            self.grip_target = self.grip

    def moving(self):                              # BRIDGE: e.g. mc.is_moving()
        with self.lock:
            return any(abs(self.target[k] - self.pos[k]) > 0.05 for k in self.pos) or abs(self.grip - self.grip_target) > 0.05

    def step(self, dt):                            # the simulation; a bridge doesn't need it
        with self.lock:
            for k in self.pos:
                d = self.target[k] - self.pos[k]
                stepmax = self.speed[k] * dt
                self.pos[k] += max(-stepmax, min(stepmax, d))
            d = self.grip_target - self.grip
            self.grip += max(-200 * dt, min(200 * dt, d))


def hello(name, arm=None):
    """What the arm says about itself. A bridge's arm can bring its own joints, gripper, poses and actions."""
    joints = getattr(arm, "joints", None) or JOINTS
    return {"protocol": 1, "id": getattr(arm, "device_id", "") or "sim-" + name.lower().replace(" ", "-"), "name": name,
            "kind": "arm", "firmware": getattr(arm, "firmware", "stellai-device-sim 1.0"), "joints": joints,
            "gripper": getattr(arm, "gripper", GRIPPER),
            "poses": getattr(arm, "poses", None) if arm is not None and hasattr(arm, "poses") else
            {"rest": {"base": 0, "shoulder": 20, "elbow": 140, "wrist": 0}},
            "actions": getattr(arm, "actions", None) or
            [{"name": "led", "description": "the status light", "params": {"on": "boolean"}}],
            "sensors": getattr(arm, "sensors", None) or [{"name": "load", "unit": "%"}]}


def serve(conn, arm, name, watchdog=3.0):
    f = conn.makefile("rwb", buffering=0)
    lock = threading.Lock()
    last = {"t": time.time()}
    waiting = []          # ids waiting for "done"
    alive = {"on": True}

    def send(obj):
        with lock:
            try:
                f.write((json.dumps(obj) + "\n").encode())
            except OSError:
                alive["on"] = False

    def ticker():
        while alive["on"]:
            arm.step(0.02)
            if waiting and not arm.moving():
                for i in waiting[:]:
                    send({"event": "done", "id": i})
                    waiting.remove(i)
            if arm.moving() and time.time() - last["t"] > watchdog:     # the host went quiet: stop
                arm.stop()
                send({"event": "stopped", "why": "watchdog"})
            time.sleep(0.02)
    threading.Thread(target=ticker, daemon=True).start()
    send({"hello": hello(name, arm)})
    try:
        for raw in f:
            last["t"] = time.time()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            cmd, mid = msg.get("cmd"), msg.get("id")
            if cmd == "ping":
                continue
            if cmd == "hello":
                send({"id": mid, "ok": True, "hello": hello(name, arm)})
            elif cmd == "state":
                send({"id": mid, "ok": True, "state": {"joints": {k: round(v, 2) for k, v in arm.pos.items()},
                                                       "gripper": round(arm.grip, 1), "moving": arm.moving(),
                                                       "stopped": arm.stopped,
                                                       "sensors": arm.sensors_now() if hasattr(arm, "sensors_now") else {"load": 12}}})
            elif cmd == "move":
                if arm.stopped:
                    send({"id": mid, "ok": False, "error": "stopped"})
                    continue
                arm.move(msg.get("joints") or {}, float(msg.get("speed") or 50))
                send({"id": mid, "ok": True})
                waiting.append(mid)
            elif cmd == "grip":
                if arm.stopped:
                    send({"id": mid, "ok": False, "error": "stopped"})
                    continue
                arm.set_grip(msg.get("value", 0))
                send({"id": mid, "ok": True, "holding": float(msg.get("value", 0)) < 30})
                waiting.append(mid)
            elif cmd == "home":
                arm.move({j["name"]: j["home"] for j in (getattr(arm, "joints", None) or JOINTS)}, float(msg.get("speed") or 50))
                send({"id": mid, "ok": True})
                waiting.append(mid)
            elif cmd == "stop":
                arm.stop()
                if mid:
                    send({"id": mid, "ok": True})
            elif cmd == "release":
                if hasattr(arm, "release"):        # a real arm may need waking after an emergency stop
                    arm.release()
                arm.stopped = False
                if mid:
                    send({"id": mid, "ok": True})
            elif cmd == "action":
                if hasattr(arm, "action"):          # a bridge's own actions (teach mode…)
                    try:
                        send({"id": mid, "ok": True, "result": arm.action(msg.get("name"), msg.get("params") or {})})
                    except Exception as e:   # noqa: BLE001
                        send({"id": mid, "ok": False, "error": str(e)[:200]})
                else:
                    send({"id": mid, "ok": True, "result": f"{msg.get('name')} done", "params": msg.get("params")})
            else:
                send({"id": mid, "ok": False, "error": f"unknown command {cmd}"})
    except OSError:
        pass
    finally:
        alive["on"] = False
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=7777)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--name", default="Simulated arm")
    a = ap.parse_args(argv)
    run_server(Arm(), a.name, a.host, a.port)


def run_server(arm, name, host="0.0.0.0", port=7777):
    """Serves the StellAI device protocol for this arm until stopped (bridges call this too)."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(4)
    print(f"{name}: listening on {host}:{port}", flush=True)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve, args=(conn, arm, name), daemon=True).start()


if __name__ == "__main__":
    main()
