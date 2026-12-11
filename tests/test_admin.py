"""0.60: the admin page for a server with no screen: owner only, your network and Tailscale only; how the computer
is doing, what's running (with Restart), every log (with keys hidden), updates."""
import json
import os
import subprocess
import time

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()

# ---- who may open it ---------------------------------------------------------------------------------------------
for a, want in [("127.0.0.1", True), ("192.168.1.5", True), ("10.1.2.3", True), ("100.90.1.2", True), ("::1", True),
                ("8.8.8.8", False), ("203.0.113.9", False), ("100.200.0.1", False)]:
    check(h.admin_address_ok(a) == want, f"{a}: {'allowed' if want else 'refused'}")
import urllib.request
with urllib.request.urlopen(f"http://127.0.0.1:{port}/admin", timeout=10) as r:
    page = r.read().decode()
check("<title>StellAI admin</title>" in page, "the page opens (it asks for the key itself)")
st, r = call(port, "GET", "/admin/overview", key="")
check(st == 401, "its data needs the key", st)

# ---- what it shows -----------------------------------------------------------------------------------------------
llm = os.path.join(tmp, "llm")
os.makedirs(os.path.join(llm, "logs"))


class Control:
    conf = os.path.join(llm, "model.conf")
    pid_file = os.path.join(llm, "llama.pid")

    def status(self):
        return {"file": "Qwen3.5-9B-Q4_K_M.gguf"}

    def catalog(self):
        return []

    def _read_conf(self):
        return {}


h.SERVER_CONTROL = Control()
open(os.path.join(llm, "logs", "server-1.log"), "w").write(
    f"StellAI Server starting\nhub: key {h.API_KEY or 's'}\nAuthorization: Bearer secret123\nmodel loaded\n")
open(os.path.join(llm, "logs", "last-exit"), "w").write("crashed 139")
st, o = call(port, "GET", "/admin/overview")
check(st == 200 and o["system"]["cpus"] and o["system"]["disk"] and "memory" in o["system"], "how the computer is doing", o.get("system"))
check(o["services"]["hub"]["running"] and o["services"]["model"]["last_exit"] == "crashed 139" and
      o["services"]["model"]["can_restart"], "what's running, and why the model last stopped", o["services"]["model"])
check("server-1.log" in o["logs"] and "last-exit" in o["logs"], "every log is listed", o["logs"])
st, lg = call(port, "GET", "/admin/log?name=server-1.log&lines=50")
text = "\n".join(lg["lines"])
check(st == 200 and "model loaded" in text and "secret123" not in text and "[hidden]" in text, "logs, with keys hidden", text)
if len(h.API_KEY or "") > 6:
    check(h.API_KEY not in text, "the API key never shows")
st, r = call(port, "GET", "/admin/log?name=../../etc/passwd")
check(st == 404, "only logs on the list can be read")

# ---- restarting ---------------------------------------------------------------------------------------------------
p = subprocess.Popen(["sleep", "60"])
open(Control.pid_file, "w").write(str(p.pid))
st, r = call(port, "POST", "/admin/restart", {"what": "model"})
check(st == 200 and "reloading" in r["message"] and os.path.exists(os.path.join(llm, ".switch-model")),
      "restart her model: the launcher loads it again", r)
check(p.wait(5) is not None, "its process was stopped")
st, r = call(port, "POST", "/admin/restart", {"what": "everything"})
check(st == 400, "only known parts restart", r)
h.SERVER_CONTROL = None
st, r = call(port, "POST", "/admin/restart", {"what": "model"})
check(st == 400 and "Linux server" in r["error"], "without StellAI's launcher it says where to restart instead", r)
h.SERVER_CONTROL = Control()

# ---- the engine update -------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/admin/engine-update", {})
check(st == 400 and "isn't on this server" in r["error"], "no engine script: it says so", r)
open(os.path.join(llm, "stellai-engine.sh"), "w").write('echo "building llama.cpp b9999"; echo "done"\n')
st, r = call(port, "POST", "/admin/engine-update", {})
check(st == 200 and "keeps running" in r["message"], "the engine updates beside the running one", r)
for _ in range(50):
    if h.ADMIN["engine"] and not h.ADMIN["engine"]["running"]:
        break
    time.sleep(0.1)
check(h.ADMIN["engine"]["code"] == 0, "and finishes", h.ADMIN["engine"])
st, lg = call(port, "GET", "/admin/log?name=engine-update.log")
check(st == 200 and any("b9999" in ln for ln in lg["lines"]), "its log is on the page", lg)

# ---- owner only ---------------------------------------------------------------------------------------------------
owner_dev = h.device_add("Laptop", "owner")
st, r = call(port, "GET", "/admin/overview", key=owner_dev["key"])
check(st == 200, "an owner's device opens it")
h.profile_save({"name": "Sam", "role": "adult"})
sam = next(x for x in h.people_settings()["profiles"] if x["name"] == "Sam")
member = h.device_add("Sam's tablet", sam["id"])
st, r = call(port, "GET", "/admin/overview", key=member["key"])
check(st == 403, "a household member's device can't", st)

h.SERVER_CONTROL = None
web.shutdown()
done()
