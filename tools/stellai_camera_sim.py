#!/usr/bin/env python3
"""A pretend StellAI camera, to try Stella's seeing without hardware (and for the tests).

    python3 tools/stellai_camera_sim.py                     # a camera on port 7778, with pan/tilt and a motion sensor
    python3 tools/stellai_camera_sim.py --motion-every 30   # it "sees motion" every 30 seconds
    python3 tools/stellai_camera_sim.py --picture photo.jpg # sends your own picture instead of the test card

Then in the web chat: Settings → Hardware → Add by address → this-computer:7778, and turn the camera on there.
It speaks the same protocol as firmware/stellai-cam (docs/devices.md): hello, snapshot (a JPEG as base64), move
(pan/tilt), action (light, flash), state, stop, release, ping; and it sends {"event": "motion"} by itself.
"""
import argparse
import base64
import json
import socket
import threading
import time

TEST_CARD = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7"
    "Pj4+JS5ESUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7"
    "Ozs7Ozs7Ozv/wAARCAB4AKADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDziKKSeVYoY2kkc4VEGSx9AKfPaXNq7JcW8sLoQGWRCpUkZGc9MirWhytDqsbo9uhKSLi5"
    "JEbgoQVJBGNwJGcjGc5HWustbjSls3s55rYx7oHa2kuIpBGwW4AVJCDld5iJ67Q7A5G6upuxBwyRSSLIyRsyxLucqMhRkDJ9Bkgf"
    "UipDZXam4BtZgbU4nBjP7rnb8393njnvXRXk1lt1NIRawSSaWissc8bB5BcRtgFFVC2wdFHbuc1euL7TItY1GGSZJV1jUZ8zRXKe"
    "XHG25Y3bg5GZGbGR90Gi4HFyRSQsFljaNioYBhg4IBB+hBBHsaZXTPJazavKyyWjzLpdstsZmQxeasUIYEt8uQBIOeMj1qxeR6d/"
    "wjt8WbSjcGPev2UoCsvnIpVc/Ofk3HjCYPAOM0XA5GnIjyOERSzNwFUZJrtNQu9ImuLyJItKWJrjUo0aKKNf3aRBrcqQOMuTgj73"
    "TkDFQaCNLey0z7Z/ZsapdRGXzTGzSDzxu3Zw64Q85yhUdjRcDkKK6i3vrG20GMLDpzzx6d5oMkMbuZ/tZXByMk+UT8p7YOOBWLri"
    "2ya9qCWRQ2q3UohMZyuzcduD3GMUXAo0UUUwCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKA"
    "CiiigAooooAKKKKACiiigAooooAKKK3fDX/Lz/wD+tZ1Z+zg5HRhaH1isqd7X/yMKiu6orj+vf3fx/4B7P8AYf8A08/D/gnC0V3V"
    "FH17+7+P/AD+w/8Ap5+H/BOForpPEX/IPj/66j+Rrm666NT2keax5GLw31ar7O9wooorU5QooooAKKKKACiiigAooooAKKKKACt3"
    "w1/y8/8AAP61hVu+Gv8Al5/4B/WufFfwn/XU9HK/97h8/wAmbtFFFeMfZBRRRQBk+Iv+QfH/ANdR/I1zddJ4i/5B8f8A11H8jXN1"
    "6+E/hHyOb/7y/RBRRRXUeUFFFFABRRRQAUUUUAFFFFABRRRQAVu+Gv8Al5/4B/WsKt3w1/y8/wDAP61z4r+E/wCup6OV/wC9w+f5"
    "M3aKKK8Y+yCiiigDJ8Rf8g+P/rqP5GubrpPEX/IPj/66j+Rrm69fCfwj5HN/95fogooorqPKCiiigAooooAKKKKACiiigAooooAK"
    "3fDX/Lz/AMA/rWFVux1GbT9/lKjb8Z3gnpn396yrwc6bijrwVaNHERqT2V/yOvorm/8AhIrz/nnB/wB8n/Gj/hIrz/nnB/3yf8a8"
    "76pVPo/7Xw3d/cdJRXN/8JFef884P++T/jR/wkV5/wA84P8Avk/40fVKof2vhu7+4veIv+QfH/11H8jXN1evdWnvoRFKkYUNu+UH"
    "P8/eqNd+Hg4Qsz5/MK8K9fnhsFFFFbnCFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFF"
    "ABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAH//2Q=="
)


class Cam:
    def __init__(self, picture=None, turns=True, motion=True):
        self.picture = picture or TEST_CARD
        self.turns, self.motion = turns, motion
        self.pos = {"pan": 0.0, "tilt": 0.0}
        self.stopped = False
        self.light = False
        self.snapshots = 0
        self.clients = []

    def hello(self):
        h = {"protocol": 1, "id": "sim-cam", "name": "Sim camera", "kind": "camera", "firmware": "stellai-camera-sim 1.0",
             "camera": {"width": 160, "height": 120, "night": False, "motion": self.motion},
             "joints": [], "actions": [{"name": "light", "description": "the status light", "params": {"on": "boolean"}}],
             "sensors": [{"name": "motion", "unit": ""}] if self.motion else [],
             "poses": {"door": {"pan": -60, "tilt": 0}, "desk": {"pan": 20, "tilt": -30}}}
        if self.turns:
            h["joints"] = [{"name": "pan", "min": -80, "max": 80, "home": 0, "max_speed": 90},
                           {"name": "tilt", "min": -40, "max": 50, "home": 0, "max_speed": 90}]
        return h

    def handle(self, msg):
        mid, cmd = msg.get("id"), msg.get("cmd")
        if cmd == "hello":
            return [{"id": mid, "ok": True, "hello": self.hello()}]
        if cmd == "ping":
            return [{"id": mid, "ok": True}]
        if cmd == "state":
            return [{"id": mid, "ok": True, "state": {"joints": dict(self.pos), "moving": False, "stopped": self.stopped}}]
        if cmd == "snapshot":
            self.snapshots += 1
            return [{"id": mid, "ok": True, "width": 160, "height": 120, "jpeg": base64.b64encode(self.picture).decode()}]
        if cmd in ("move", "home"):
            if self.stopped:
                return [{"id": mid, "ok": False, "error": "stopped"}]
            if not self.turns:
                return [{"id": mid, "ok": False, "error": "this camera has no pan/tilt"}]
            for k, v in ((msg.get("joints") or {}) if cmd == "move" else {"pan": 0, "tilt": 0}).items():
                if k in self.pos:
                    self.pos[k] = float(v)
            return [{"id": mid, "ok": True}, {"event": "done", "id": mid}]
        if cmd == "stop":
            self.stopped = True
            return [{"id": mid, "ok": True}]
        if cmd == "release":
            self.stopped = False
            return [{"id": mid, "ok": True}]
        if cmd == "action":
            self.light = bool((msg.get("params") or {}).get("on", True))
            return [{"id": mid, "ok": True, "result": "light " + ("on" if self.light else "off")}]
        return [{"id": mid, "ok": False, "error": "unknown command"}]

    def motion_now(self):
        """Tells every connected server that it saw motion."""
        for c in list(self.clients):
            try:
                c.sendall(b'{"event":"motion"}\n')
            except OSError:
                self.clients.remove(c)


def serve(conn, cam):
    cam.clients.append(conn)
    buf = b""
    try:
        conn.sendall((json.dumps({"hello": cam.hello()}) + "\n").encode())
        while True:
            data = conn.recv(4096)
            if not data:
                break
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                for out in cam.handle(msg):
                    conn.sendall((json.dumps(out) + "\n").encode())
    except OSError:
        pass
    finally:
        if conn in cam.clients:
            cam.clients.remove(conn)
        conn.close()


def run(cam, host="0.0.0.0", port=7778, ready=None):
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(4)
    if ready:
        ready(srv.getsockname()[1])
    while True:
        c, _ = srv.accept()
        threading.Thread(target=serve, args=(c, cam), daemon=True).start()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=7778)
    ap.add_argument("--picture", help="a JPEG to send instead of the test card")
    ap.add_argument("--motion-every", type=float, default=0, help="seconds between pretend motion (0: never)")
    ap.add_argument("--no-turn", action="store_true", help="no pan/tilt")
    a = ap.parse_args(argv)
    cam = Cam(open(a.picture, "rb").read() if a.picture else None, turns=not a.no_turn)
    if a.motion_every:
        def tick():
            while True:
                time.sleep(a.motion_every)
                cam.motion_now()
        threading.Thread(target=tick, daemon=True).start()
    print(f"Sim camera on port {a.port}", flush=True)
    run(cam, port=a.port)


if __name__ == "__main__":
    main()
