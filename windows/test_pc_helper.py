"""The PC helper on real Windows (GitHub's windows-latest runner): opens Notepad, reads its window by name, types, reads
the text back, takes a picture and checks the rules. Run: python windows/test_pc_helper.py
Writes what it saw to pc-helper-result.json. It ends only the Notepad it started."""
import json
import os
import subprocess
import sys
import tempfile
import time

os.environ["STELLAI_PC_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "pc_helper"))
import stellai_pc_helper as pc   # noqa: E402

out = {"check": pc.check_here(), "steps": {}}
d = pc.WinDesktop()
d.worker_thread()
h = pc.Helper(d, {"server": "http://127.0.0.1:9", "key": "x", "name": "test"})
h.sign.ok = True                      # the sign has its own line in "check"
before = {w["id"] for w in d.windows()}
pids = {w["pid"] for w in d.windows()}
name = os.path.join(tempfile.mkdtemp(), "stella-test.txt")
open(name, "w").write("")
subprocess.Popen(["notepad.exe", name])
win = None
for _ in range(60):
    win = next((w for w in d.windows() if w["id"] not in before and "stella-test" in w["title"].lower()), None)
    if win:
        break
    time.sleep(0.25)


def step(what, ok, seen=None):
    out["steps"][what] = {"ok": bool(ok), "seen": str(seen)[:600]}
    print("ok  " if ok else "FAIL", what, "" if ok else seen)


step("Notepad's window is found", win, [w["title"] for w in d.windows()])
if win:
    d.move(200, 200)
    step("no session, no typing", not h.handle({"cmd": "type", "window": win["id"], "text": "x"})["ok"])
    step("a session starts", h.handle({"cmd": "session", "seconds": 120, "goal": "test"})["ok"])
    r = h.handle({"cmd": "read", "window": win["id"]})
    step("its things are read by name", r.get("ok") and r.get("things"), r)
    r = h.handle({"cmd": "type", "window": win["id"], "app": win["app"], "text": "Hello Zoë, 5 €"})
    step("typing is accepted", r["ok"], r)
    time.sleep(0.5)
    r = h.handle({"cmd": "read", "window": win["id"]})
    step("and reads back the same", "Hello Zoë, 5 €" in json.dumps(r, ensure_ascii=False), r)
    r = h.handle({"cmd": "picture", "window": win["id"]})
    step("a picture of it", r.get("ok") and len(r.get("picture", "")) > 2000, {k: v for k, v in r.items() if k != "picture"})
    r = h.handle({"cmd": "run", "command": "echo hi"})
    step("a command needs an OK", r.get("needs_ok"), r)
    r = h.handle({"cmd": "run", "command": "echo hi", "token": r.get("token")})
    step("and runs with it", r.get("ok") and "hi" in r.get("output", ""), r)
    if win["pid"] not in pids:
        subprocess.run(["taskkill", "/F", "/PID", str(win["pid"])], capture_output=True)
json.dump(out, open("pc-helper-result.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
bad = [k for k, v in out["steps"].items() if not v["ok"]]
print(json.dumps(out["check"], indent=1))
sys.exit(1 if bad else 0)
