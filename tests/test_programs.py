"""0.66: programs Stella sets up when asked (Mealie, Homebox) and looks after, and Homebox itself ("where's the
soldering iron?"). Everything runs against a stand-in Portainer whose programs really answer and keep their data
(tests/fakes/fake_portainer.py); tests/e2e/programs.py does it with the real ones."""
import json
import os
import re
import sys
import threading
import time

from helpers import ROOT, call, check, done, start_hub

sys.dont_write_bytecode = True                 # other tests copy that folder as it is
sys.path.insert(0, os.path.join(ROOT, "tests", "fakes"))
import fake_portainer   # noqa: E402

h, web, tmp, port = start_hub()
w = fake_portainer.World()
B = w.serve()
for i, p in enumerate(h.PROGRAM_LIST.values()):         # ports nothing else here uses (from 32768 on, Linux lends them to anyone)
    p["port"] = 20000 + os.getpid() % 250 * 50 + i * 25
real_sleep = time.sleep
h.time = type("T", (), {**{k: getattr(time, k) for k in dir(time) if not k.startswith("__")}, "sleep": staticmethod(lambda s: real_sleep(min(s, 0.1)))})

asked, say = [], {"yes": True}


def owner():
    while True:
        for a in h.approvals_list():
            if a["kind"] == "programs":
                asked.append((a["title"], a["detail"]))
                h.approval_decide(a["id"], say["yes"], "test")
        real_sleep(0.05)


threading.Thread(target=owner, daemon=True).start()


def use(tool="home_programs", **a):
    return h.run_server_tool(tool, {"conversation_id": "c1", **a})


def finish(tid, secs=40):
    for _ in range(secs * 10):
        t = h.TASKS["items"][tid]
        if t["state"] != "running":
            return t
        real_sleep(0.1)
    return t


def do(**a):
    r, s = use(**a)
    return finish(r["task"]) if r.get("task") else r


# ---- before Docker is connected ---------------------------------------------------------------------------------------------
r, s = use(action="install", program="mealie")
check(not r["ok"] and "one command" in r["error"] and "Set up Docker" in r["error"], "without Docker she says what to do", r)
check(call(port, "GET", "/programs/setup.sh", key="")[1] == open(os.path.join(ROOT, "server/programs/stellai-portainer.sh"), "rb").read(), "the Docker setup is handed out as it is in the repository")
check(call(port, "POST", "/programs/connect", {"code": "AAAA-BBBB-CCCC", "key": "x" * 20, "port": 1}, key="")[0] == 403, "a made-up code can't connect a Docker")
code = call(port, "POST", "/programs/code", {})[1]["code"]
st, r = call(port, "POST", "/programs/connect", {"code": code, "key": "x" * 20, "port": 1}, key="")
check(st == 400 and "can't reach" in r["error"].lower(), "a Portainer that isn't there", r)
check(not h.svc_configured("docker"), "nothing is saved then")
for bad in ({"code": code, "key": "a b", "port": 5}, {"code": code, "key": "x" * 20, "port": "no"}, {"code": code}):
    check(call(port, "POST", "/programs/connect", bad, key="")[0] == 400, f"nonsense is refused: {bad}")
check(call(port, "POST", "/integrations/docker", {"url": B, "key": "ptr-token-12345", "kind": "Portainer"})[0] == 200, "Portainer connected")

# ---- a body nobody reads mustn't spoil the next request on the same connection (the page's buttons send one) ----------------------
import http.client   # noqa: E402
k = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
got = []
for m, path, body, hd in (("POST", "/programs/code", b"{}", {"Authorization": "Bearer s"}), ("GET", "/health", None, {}), ("POST", "/programs/code", b"{}", {}),
                          ("POST", "/nothing/here", b"x" * 5000, {"Authorization": "Bearer s"}), ("GET", "/health", None, {})):
    k.request(m, path, body, hd)
    got.append(k.getresponse())
    got[-1].read()
check([x.status for x in got] == [200, 200, 401, 404, 200], "one connection, many requests", [x.status for x in got])

# ---- who, and only the list -----------------------------------------------------------------------------------------------------
t = h.permissions_table()["home_programs"]
check(t["owner"] and not any(t[k] for k in ("adult", "kid", "guest", "kiosk")), "only the owner can have programs installed", t)
for what in ("nextcloud", "ghcr.io/evil/miner:latest", "", "x"):
    r, s = use(action="install", program=what)
    check(not r["ok"] and "Mealie" in r["error"], f"not on the list: {what!r}", r)
check(not asked and not w.stacks, "nothing was asked or installed")

# ---- install --------------------------------------------------------------------------------------------------------------------------
say["yes"] = False
r, s = use(action="install", program="Mealie")
check(not r["ok"] and "said no" in r["error"] and not w.stacks, "a no: nothing happens", r)
check("ghcr.io/mealie-recipes/mealie:v" + h.PROGRAM_LIST["mealie"]["version"] in asked[0][1] and "mint" in asked[0][0] and "http://" in asked[0][1], "the question says exactly what and where", asked[0])
say["yes"] = True
h._write_json("services.json", {**h._read_json("services.json", {}), "docker": {**h._read_json("services.json", {})["docker"], "level": "without asking"}})
n = len(asked)
r, s = use(action="install", program="recipes mealie")
check(len(asked) == n + 1, "it asks on “without asking” too")
t = finish(r["task"])
check(t["state"] == "done" and "ready at http://" in t["summary"], "Mealie is set up", t)
sign = h._prog_sign("mealie")
check(sign["password"] not in json.dumps([t, r, asked]) and sign["password"] not in t["summary"], "its password is never in an answer")
c = next(iter(w.containers.values()))
db = json.load(open(os.path.join(w.volumes["stella-mealie-data"]["path"], "db.json")))
check(db["password"] == sign["password"] and db["user"] == "home@stellai.local" and db["password"] != "MyPassword" and len(sign["password"]) >= 20, "the sign-in everyone knows is gone", db)
check(db["lists"] == ["Groceries"], "with a shopping list to start")
check(h.svc_conf("mealie")["token"] in db["tokens"] and h.tool_visible({}, "recipes"), "and Stella is connected")
check('ALLOW_SIGNUP: "false"' in c["text"] and "/var/run" not in c["text"] and "privileged" not in c["text"], "nobody else can sign up; no special rights", c["text"])
check(call(port, "GET", "/programs/mealie/signin")[1]["password"] == sign["password"] and call(port, "GET", "/programs/mealie/signin", key="")[0] == 401, "Settings shows its sign-in, with the key")
raw = open(os.path.join(tmp, "programs-secrets.json")).read()
check(sign["password"] not in raw, "it's stored encrypted")
check("already set up" in use(action="install", program="mealie")[0]["error"], "not twice")
kid = call(port, "POST", "/people", {"name": "Sam", "role": "kid"})[1]["profiles"][-1]["id"]
dev = call(port, "POST", "/devices", {"name": "Tablet", "profile": kid})[1]
check(call(port, "GET", "/programs/mealie/signin", key=dev["key"])[0] == 403 and call(port, "POST", "/programs/mealie/remove", {}, key=dev["key"])[0] == 403, "a kid's tablet can't see or remove it")

# ---- Homebox: sign-up closes after hers; a taken port --------------------------------------------------------------------------------
import http.server   # noqa: E402
busy = http.server.HTTPServer(("127.0.0.1", h.PROGRAM_LIST["homebox"]["port"]), http.server.BaseHTTPRequestHandler)
st, r = call(port, "GET", "/programs/homebox/plan")
check(st == 200 and r["open"].endswith(str(h.PROGRAM_LIST["homebox"]["port"] + 1)), "a port that's in use: the next one", r)
st, r = call(port, "POST", "/programs/homebox/install", {})
t = finish(r["task"])
check(t["state"] == "done", "Homebox from the page", t)
hb = next(c for c in w.containers.values() if c["kind"] == "homebox")
check(hb["env"]["HBOX_SIGNUP"] == "false", "its sign-up is closed afterwards")
check(len(h._prog_sign("homebox")["HBOX_PEPPER"]) == 64 and h._prog_sign("homebox")["HBOX_PEPPER"] not in w.stacks[max(w.stacks)]["file"], "its secret isn't in the stack's file")


def inv(**a):
    return use("inventory", **a)


check(inv(action="add_place", place="Shelf 2", inside="garage")[0]["ok"], "a new place in another")
check(inv(action="add", item="Soldering iron", place="shelf 2", notes="Hakko")[0]["ok"], "a thing with its place")
r, s = inv(action="find", item="soldering irons")
check(r["found"][0]["where"] == "Garage › Shelf 2" and s == "Soldering iron: Garage › Shelf 2", "where's the soldering iron?", (r, s))
check(inv(action="move", item="soldering iron", place="garage")[1] == "Soldering iron is in Garage now" and inv(action="find", item="the iron")[1].endswith("Garage"), "put somewhere else", inv(action="find", item="the iron"))
check({x["name"] for x in inv(action="list", place="garage")[0]["things"]} == {"Shelf 2", "Soldering iron"}, "what's in the garage?")
check("no place called" in inv(action="move", item="soldering iron", place="moon")[0]["error"] and "Garage" in inv(action="move", item="soldering iron", place="moon")[0]["error"], "an unknown place: the ones there are")
check(inv(action="find", item="unicorn")[1] == "It isn't in Homebox", "something that isn't there")
inv(action="add", item="Drill", place="garage")
inv(action="add", item="Drill bits", place="garage")
check(inv(action="move", item="drill", place="shelf 2")[0]["ok"] and "which one?" in inv(action="move", item="dril", place="garage")[0]["error"], "the exact name wins; otherwise she asks")
check("already there" in inv(action="add_place", place="shelf 2", inside="garage")[0]["error"], "no double places")
check(h.permissions_table()["inventory"]["kid"] and not h.permissions_table()["inventory"]["guest"], "the household may ask, guests not")

# ---- backups ---------------------------------------------------------------------------------------------------------------------------------
t = do(action="backup", program="homebox")
b = h.program_backups("homebox")
check(t["state"] == "done" and len(b) == 1 and hb["State"] == "running", "a backup; the program runs again after it", (t, b))
check(oct(os.stat(os.path.join(h._prog_dir(), b[0]["file"])).st_mode & 0o777) == "0o600", "readable only by Stella's account")
inv(action="add", item="Mistake", place="garage")
real_sleep(1.1)
n = len(asked)
w.pruned = True                                # somebody cleaned up Docker's images
t = do(action="restore", program="homebox")
check(t["state"] == "done" and len(asked) == n + 1, "restoring asks and works", t)
check(inv(action="find", item="Mistake")[1] == "It isn't in Homebox" and "Garage" in inv(action="find", item="soldering iron")[1], "it's as it was at the backup, and she's still connected")
check(len(h.program_backups("homebox")) == 2 and not [f for f in os.listdir(h._prog_dir()) if "restoring" in f or f.endswith(".part")], "how it was just before is kept too", h.program_backups("homebox"))
for _ in range(3):
    real_sleep(1.1)
    do(action="backup", program="homebox")
check(len(h.program_backups("homebox")) == h.PROGRAM_BACKUPS_KEEP, "only the newest few are kept")
st, r = call(port, "POST", "/programs/homebox/restore", {"file": "../../api-key.txt"})
check(finish(r["task"])["state"] == "failed", "only its own backups can be put back")

# ---- updates: a good one, and one that doesn't work ----------------------------------------------------------------------------------------------
check("newest version tested" in use(action="update", program="homebox")[1], "nothing newer")
P = h.PROGRAM_LIST["homebox"]
old = P["version"]
P["version"] = "0.28.0"
check(next(x for x in call(port, "GET", "/programs")[1]["programs"] if x["id"] == "homebox")["update"], "a newer tested version shows")
real_sleep(1.1)
t = do(action="update", program="homebox")
check(t["state"] == "done" and h.programs_state()["homebox"]["version"] == "0.28.0" and "Garage" in inv(action="find", item="soldering iron")[1], "updated, with the data", t)
P["version"] = "0.29.0"
w.broken.add("0.29.0")
real_sleep(1.1)
t = do(action="update", program="homebox")
check(t["state"] == "failed" and "0.28.0 is back with your data" in t["error"] and "no such column" in t["error"], "a version that keeps stopping: the old one is back, and why", t)
hb = next(c for c in w.containers.values() if c["kind"] == "homebox")
check(hb["State"] == "running" and hb["Image"].endswith(":0.28.0") and "Garage" in inv(action="find", item="soldering iron")[1], "with everything in it")
check(not any("put-back" in c["Names"][0] for c in w.containers.values()), "no helper container left behind")
P["version"] = old

# ---- removing: the data stays unless you say so ----------------------------------------------------------------------------------------------------
t = do(action="remove", program="homebox")
check(t["state"] == "done" and not any(c["kind"] == "homebox" for c in w.containers.values()) and "stella-homebox-data" in w.volumes and not h.svc_configured("homebox"), "removed, its data kept", t)
P["version"] = "0.28.0"
t = do(action="install", program="homebox")
check(t["state"] == "done" and "Garage" in inv(action="find", item="soldering iron")[1], "set up again: everything is still there", t)
real_sleep(1.1)
t = do(action="remove", program="homebox", data="delete")
check("delete its data?" in asked[-1][0] and "stella-homebox-data" not in w.volumes and h.program_backups("homebox"), "delete the data: it says so first, and a backup stays", asked[-1])

# ---- what can go wrong ---------------------------------------------------------------------------------------------------------------------------------
before = (set(w.volumes), len(w.stacks))
w.missing.add(h._prog_image(P))
t = do(action="install", program="homebox")
check(t["state"] == "failed" and "not found" in t["error"] and (set(w.volumes), len(w.stacks)) == before and "homebox" not in h.programs_state(), "an image that can't be downloaded: nothing is left behind", t)
w.missing.clear()
w.mem = 600 * 2**20
check("MB of memory" in use(action="install", program="homebox")[0]["error"], "too little memory is said before anything starts")
w.mem = 16 * 2**30
h._prog_save("homebox", {"env": 3, "stack": "stella-homebox", "stack_id": 999, "installed": False, "version": "0.28.0", "host": "mint"})      # the server restarted halfway
w.volume("stella-homebox-data")
t = do(action="install", program="homebox")
check(t["state"] == "done", "a setup that was cut off is cleared away and starts again", t)
w.containers["f" * 64] = {"Id": "f" * 64, "Image": "x", "Names": ["/stella-mealie"], "Labels": {}, "State": "exited", "port": 0, "vol": "", "env": {}, "kind": ""}
do(action="remove", program="mealie", data="delete")
check("no record of" in use(action="install", program="mealie")[0]["error"], "she doesn't touch a container she didn't make")
h._write_json("services.json", {**h._read_json("services.json", {}), "docker": {**h._read_json("services.json", {})["docker"], "level": "look only"}})
check("look only" in use(action="backup", program="homebox")[0]["error"] and call(port, "POST", "/programs/homebox/remove", {})[0] == 400, "look only means it")
check("programs.json" in h.SETTINGS_IN_BACKUP and "programs-secrets.json" in h.NOT_IN_BACKUP, "in the backups; the sign-ins stay on the server")
check(not re.search(r"MyPassword|hunter", json.dumps(h.programs_list())), "no secrets in the list")
done()
