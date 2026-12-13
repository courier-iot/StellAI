"""0.59: Starseed, her own small model. Shadow (compares quietly), Router (answers its kind of message, hands the rest
and anything it's unsure of to her main model), the voice rewrite and its fact check, and starting Starseed."""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, fake_model, start_hub

fl = fake_model(18995, 8192)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18995")
SEED = {"confidence": -0.8, "text": "Doing great, thanks for asking! ✨", "calls": [], "down": False}


class FakeStarseed(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"ok": True, "params": 91_000_000, "step": 4000, "device": "cpu", "loaded_at": "now"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEED["calls"].append(body)
        if SEED["down"]:
            return self._send(500, {"error": "boom"})
        text = SEED["text"]
        if "Say this in your own words" in body["messages"][-1]["content"]:
            text = SEED.get("reword", text)
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": text}}],
                         "starseed": {"confidence": SEED["confidence"], "tokens": 9}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeStarseed)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SEED_URL = f"http://127.0.0.1:{srv.server_address[1]}"


def chat(cid, text, mode=""):
    ts = int(time.time() * 1000)
    h.CHATS.sync(0, [{"id": cid, "title": cid, "created_at": ts, "updated_at": ts, "mode": mode}],
                 [{"id": f"{cid}-u{ts}", "conv_id": cid, "role": "user", "text": text, "created_at": ts + 5,
                   "updated_at": ts + 5}])


def reply(cid):
    body = {"client": "web", "name": "Stella", "fresh": True, "now": "2026-12-10T21:30:00-06:00"}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/chats/{cid}/reply", data=json.dumps(body).encode(),
                                 method="POST", headers={"Authorization": "Bearer s", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as f:
        return [json.loads(line) for line in f]


def said(cid):
    return [(m["role"], m["text"]) for m in h._reply_messages(cid) if m["role"] != "user"]


# ---- settings ------------------------------------------------------------------------------------------------------
st, r = call(port, "GET", "/starseed")
check(st == 200 and r["mode"] == "off" and r["url"] == "http://127.0.0.1:8093" and r["health"] is None,
      "off by default", r)
st, r = call(port, "POST", "/starseed", {"mode": "router", "url": SEED_URL, "key": "seedkey", "autostart": False})
check(st == 200 and r["mode"] == "router" and r["has_key"] and "key" not in r and r["health"]["params"] == 91_000_000,
      "router mode saved; the key isn't shown back; its health is read", r)
check(h.starseed_settings()["key"] == "seedkey", "the key is kept")
for bad in ({"mode": "sometimes"}, {"url": "not a url"}, {"device": "tpu"}, {"folder": "/no/such/folder"}):
    st, r = call(port, "POST", "/starseed", bad)
    check(st == 400, f"refused: {bad}", r)

# ---- which messages are Starseed's -------------------------------------------------------------------------------
for text, want in [("hey stella, how are you doing?", True), ("thanks, that was lovely", True),
                   ("I'm tired today", True), ("what is a capacitor?", False), ("remind me at 5 to call mom", False),
                   ("what's the weather tomorrow", False), ("write a python function", False),
                   ("how many moons does Mars have", False), ("word " * 40, False)]:
    ok, why = h.starseed_eligible(text)
    check(ok == want, f"“{text[:30]}” is {'Starseed' if want else 'the main model'}'s", why)

# ---- router: Starseed answers its kind of message ---------------------------------------------------------------
chat("r1", "hey stella, how are you doing?")
ev = reply("r1")
check(said("r1") == [("tool", h.STARSEED_LINE), ("assistant", SEED["text"])],
      "Starseed answers, marked ⇄ Starseed answered", said("r1"))
check(SEED["calls"][-1]["messages"][-1] == {"role": "user", "content": "hey stella, how are you doing?"},
      "it gets the conversation", SEED["calls"][-1])
check(any(e["type"] == "delta" and e["text"] == SEED["text"] for e in ev), "the reply streams to the app")
hist = h._reply_history(h._reply_messages("r1"))
check(all(h.STARSEED_LINE not in str(x["content"]) for x in hist), "the ⇄ line is never shown to the models")

chat("r2", "what is a capacitor?")
n = len(SEED["calls"])
reply("r2")
check(len(SEED["calls"]) == n and said("r2")[-1] == ("assistant", "Hello from the model."),
      "a factual question goes straight to her main model", said("r2"))

SEED["confidence"] = -4.0
chat("r3", "good morning!")
reply("r3")
check(said("r3")[-1] == ("assistant", "Hello from the model.") and h.STARSEED_LINE not in [t for _, t in said("r3")],
      "when Starseed is unsure, her main model answers", said("r3"))
SEED["confidence"], SEED["down"] = -0.8, True
chat("r4", "good evening!")
reply("r4")
check(said("r4")[-1] == ("assistant", "Hello from the model."), "when Starseed is down, her main model answers")
SEED["down"] = False
log = call(port, "GET", "/starseed/log?kind=router")[1]
outcomes = [e["outcome"].split(":")[0] for e in log["entries"]]
check("answered" in outcomes and "unsure" in outcomes and "unreachable" in outcomes, "each try is logged", outcomes)

# ---- voice rewrite ------------------------------------------------------------------------------------------------
check(h.starseed_reword_ok("The ESP32 runs at 240 MHz.", "Your ESP32 hums along at 240 MHz!"), "kept facts: fine")
check(not h.starseed_reword_ok("The ESP32 runs at 240 MHz.", "Your board runs at 240 MHz!"), "a lost name: refused")
check(not h.starseed_reword_ok("Mars has 2 moons.", "Mars has two moons."), "a changed number: refused")
check(not h.starseed_reword_ok("Hello there, friend.", "Hi"), "much shorter: refused")
call(port, "POST", "/starseed", {"rewrite": True})
SEED["reword"] = "Well hello from the model!"
chat("w1", "what is a capacitor?")
reply("w1")
check(said("w1")[-2:] == [("tool", h.STARSEED_REWORD_LINE), ("assistant", SEED["reword"])],
      "a short plain answer is reworded in her voice", said("w1"))
SEED["reword"] = "Hi."
chat("w2", "what is a capacitor?")
reply("w2")
check(said("w2")[-1] == ("assistant", "Hello from the model.") and h.STARSEED_REWORD_LINE not in [t for _, t in said("w2")],
      "a rewrite that fails the check keeps the original", said("w2"))
chat("w3", "calc 6*7 please")
reply("w3")
check(h.STARSEED_REWORD_LINE not in [t for _, t in said("w3")], "answers after tools are never reworded", said("w3"))
call(port, "POST", "/starseed", {"rewrite": False})

# ---- shadow: compares quietly ------------------------------------------------------------------------------------
call(port, "POST", "/starseed", {"mode": "shadow"})
chat("s1", "hi there, how's your day?")
reply("s1")
check(said("s1") == [("assistant", "Hello from the model.")], "in shadow mode you only see her main model", said("s1"))
for _ in range(50):
    log = call(port, "GET", "/starseed/log?kind=shadow")[1]
    if log["entries"]:
        break
    time.sleep(0.1)
e = log["entries"][0] if log["entries"] else {}
check(e.get("starseed") == SEED["text"] and e.get("main") == "Hello from the model." and e.get("outcome") == "would answer",
      "both replies are kept side by side", e)
chat("s2", "what is a capacitor?")
reply("s2")
time.sleep(0.5)
e = call(port, "GET", "/starseed/log?kind=shadow")[1]["entries"][0]
check(e["outcome"].startswith("would pass on"), "and it notes what it would have passed on", e)

# ---- starting Starseed beside StellAI ----------------------------------------------------------------------------
folder = os.path.join(tmp, "Starseed")
os.makedirs(os.path.join(folder, ".venv", "bin"))
s = dict(h.starseed_settings(), folder=folder, url="http://127.0.0.1:8093", threads=4, key="")
cmd, why = h.starseed_command(s)
check(cmd is None and ".venv" in why, "no Python environment yet: it says so", why)
os.symlink(sys.executable, os.path.join(folder, ".venv", "bin", "python"))
cmd, why = h.starseed_command(s)
check(cmd and cmd[1:4] == ["-m", "starseed", "serve"] and "--port" in cmd and "8093" in cmd and "--threads" in cmd,
      "the command runs Starseed's server from its folder", cmd)
cmd, why = h.starseed_command(dict(s, url="http://192.168.1.50:8093"))
check(cmd is None and "isn't on this computer" in why, "a Starseed on another computer isn't started here", why)
os.makedirs(os.path.join(folder, "starseed"))
open(os.path.join(folder, "starseed", "__init__.py"), "w").close()
open(os.path.join(folder, "starseed", "__main__.py"), "w").write(
    "import http.server, sys\n"
    "port = int(sys.argv[sys.argv.index('--port') + 1])\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def log_message(self, *a): pass\n"
    "    def do_GET(self):\n"
    "        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()\n"
    "        self.wfile.write(b'{\"ok\": true, \"params\": 1, \"step\": 1, \"device\": \"cpu\", \"loaded_at\": \"x\"}')\n"
    "import json, os\n"
    "json.dump({k: os.environ.get(k, '') for k in ('STARSEED_HUB', 'STARSEED_HUB_KEY')}, open('env.json', 'w'))\n"
    "http.server.HTTPServer(('127.0.0.1', port), H).serve_forever()\n")
st, r = call(port, "POST", "/starseed", {"folder": folder, "url": "http://127.0.0.1:18994", "autostart": True,
                                         "mode": "shadow"})
for _ in range(60):
    r = call(port, "GET", "/starseed")[1]
    if r["health"]:
        break
    time.sleep(0.2)
check(r["process"]["status"] == "running" and r["health"] and r["health"]["ok"],
      "StellAI starts Starseed and it answers", r["process"])
# 0.60: it's started with its page on the network, its own key, and a service key for the nightly sync
check("--network" in h.starseed_command(h.starseed_settings())[0], "its page is reachable on your network")
env = json.load(open(os.path.join(folder, "env.json")))
check(env["STARSEED_HUB"].startswith("http://127.0.0.1:") and env["STARSEED_HUB_KEY"].startswith(h.DEVICE_KEY_PREFIX),
      "StellAI tells Starseed where it is and gives it a key", env)
dev = h.device_for_key(env["STARSEED_HUB_KEY"])
check(dev and dev["scope"] == "starseed" and dev["name"].startswith("Starseed"), "the key is Starseed's own service key", dev)
sk = env["STARSEED_HUB_KEY"]
st, raw = call(port, "GET", "/training/export?format=starseed", key=sk)
check(st == 200, "with it Starseed can read her training set", st)
for path in ("/starseed", "/admin/overview", "/memories", "/devices"):
    st, r = call(port, "GET", path, key=sk)
    check(st == 403, f"and nothing else ({path})", (st, r))
st, r = call(port, "POST", "/training", {"base": "x/y"}, key=sk)
check(st == 403, "and it can't change anything", st)
r = call(port, "GET", "/starseed")[1]
check(r["open"] and r["open"]["port"] == 18994 and r["open"]["key"] == h.starseed_settings()["key"] and r["open"]["key"],
      "Open Starseed: its port and its own key (made by itself)", r["open"])
h.STARSEED["proc"].kill()
for _ in range(80):
    r = call(port, "GET", "/starseed")[1]
    if r["process"]["restarts"] >= 1 and r["health"]:
        break
    time.sleep(0.2)
check(r["process"]["restarts"] >= 1 and r["health"], "if it stops, it's started again", r["process"])
call(port, "POST", "/starseed", {"mode": "off"})
time.sleep(0.5)
check(h.STARSEED["proc"] is None and call(port, "GET", "/starseed")[1]["process"]["status"] == "stopped",
      "switched off, it's stopped")

# ---- installing: an update keeps your data, runs, ladder and environment ----------------------------------------
dest = os.path.join(tmp, "ss-install")
for d in ("data/stella", "ladder", ".venv/bin", "configs", "starseed"):
    os.makedirs(os.path.join(dest, d))
open(os.path.join(dest, "data/stella/stella.txt"), "w").write("mine")
open(os.path.join(dest, "configs/my-run.toml"), "w").write("[train]\n")
open(os.path.join(dest, "configs/ember-2060.toml"), "w").write("# edited by me\n")
open(os.path.join(dest, "starseed/old.py"), "w").write("old")
new = os.path.join(tmp, "ss-new")
for d in ("starseed", "configs", "scripts"):
    os.makedirs(os.path.join(new, d))
open(os.path.join(new, "starseed/__init__.py"), "w").write("")
open(os.path.join(new, "configs/ember-2060.toml"), "w").write("# new default\n")
open(os.path.join(new, "configs/knowledge-ada.toml"), "w").write("# new\n")
open(os.path.join(new, "VERSION"), "w").write("0.6.0\n")
h._starseed_merge(new, dest)
check(open(os.path.join(dest, "data/stella/stella.txt")).read() == "mine" and os.path.isdir(os.path.join(dest, ".venv"))
      and os.path.isdir(os.path.join(dest, "ladder")), "your data, ladder and environment stay")
check(not os.path.exists(os.path.join(dest, "starseed/old.py")) and os.path.isfile(os.path.join(dest, "starseed/__init__.py")),
      "Starseed's own code is replaced")
check(open(os.path.join(dest, "configs/ember-2060.toml")).read() == "# edited by me\n" and
      os.path.isfile(os.path.join(dest, "configs/knowledge-ada.toml")) and os.path.isfile(os.path.join(dest, "configs/my-run.toml")),
      "your configs stay as you left them; new ones are added")
check("starseed" in h.DEPS and h.DEPS["starseed"]["label"].startswith("Starseed"), "Starseed installs from the setup checklist")

# ---- 0.61: installing and updating from everywhere (admin page, StellAI windows, setup, terminal) ----------------
class FakeGitHub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        data = json.dumps({"tag_name": "v0.7.0", "assets": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


gh = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
threading.Thread(target=gh.serve_forever, daemon=True).start()
h.GH_API = f"http://127.0.0.1:{gh.server_address[1]}"
check(h.starseed_latest(force=True) == "0.7.0", "the newest release is read from GitHub")
inst = h.starseed_dir()
os.makedirs(os.path.join(inst, "starseed"), exist_ok=True)
os.makedirs(os.path.join(inst, ".venv", "bin"), exist_ok=True)
open(os.path.join(inst, "starseed", "__init__.py"), "w").close()
open(os.path.join(inst, "VERSION"), "w").write("0.6.0\n")
if not os.path.exists(os.path.join(inst, ".venv", "bin", "python")):
    os.symlink(sys.executable, os.path.join(inst, ".venv", "bin", "python"))
st = h.starseed_install_state()
check(st["installed"] == "0.6.0" and st["latest"] == "0.7.0" and st["update"], "an update is noticed", st)
check("0.7.0 is out" in h.DEPS["starseed"]["check"]()[1], "the Setup checklist says so too")
calls = []
real_install = h.DEPS["starseed"]["install"]


def fake_install(task=None):
    calls.append(1)
    h.task_check(task, 0.5, "Installing PyTorch…") if task else None
    time.sleep(0.3)
    open(os.path.join(inst, "VERSION"), "w").write("0.7.0\n")
    return "Starseed 0.7.0"


h.DEPS["starseed"]["install"] = fake_install
# uv (which makes Starseed's Python) is faked too: whether this computer has it mustn't matter (GitHub's doesn't)
real_uv = dict(h.DEPS["uv"])
uv_state = {"have": False}


def fake_uv_install(task=None):
    calls.append("uv")
    uv_state["have"] = True
    return "uv (test)"


h.DEPS["uv"]["check"] = lambda: (uv_state["have"], "uv (test)")
h.DEPS["uv"]["install"] = fake_uv_install
st, r = call(port, "POST", "/starseed/install", {"by": "test"})
check(st == 200 and r["task"] and r["task"]["state"] == "running", "an update starts straight away", r)
st, r2 = call(port, "POST", "/starseed/install", {})
check(st == 200 and calls.count(1) <= 1, "pressing it twice doesn't start two installs", calls)
for _ in range(50):
    r = call(port, "GET", "/starseed/install")[1]
    if r["task"] and r["task"]["state"] != "running":
        break
    time.sleep(0.1)
check(r["installed"] == "0.7.0" and not r["update"] and r["task"]["state"] == "done", "and finishes", r)
check(calls[:2] == ["uv", 1], "uv is installed first when it's missing", calls)
calls[:] = [c for c in calls if c != "uv"]
st, r = call(port, "POST", "/starseed/install", {}, key=sk)
check(st == 403, "Starseed's own service key can't start installs", st)
marker = os.path.join(h.MOVE["base"], h.STARSEED_MARKER)
open(marker, "w").write("setup")
n = len(calls)
h._starseed_marker_check()
time.sleep(0.6)
check(not os.path.exists(marker) and len(calls) == n + 1, "the setup's note installs Starseed once StellAI runs")
h.DEPS["starseed"]["install"] = real_install
h.DEPS["uv"].update(real_uv)
ov = call(port, "GET", "/admin/overview")[1]
check(ov["services"]["starseed"]["install"]["installed"] == "0.7.0", "the admin page shows Starseed's install")
gh.shutdown()

srv.shutdown()
fl.terminate()
web.shutdown()
done()
