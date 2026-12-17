"""The whole of "set up Mealie" with a real Docker (0.66): the one-command Docker and Portainer setup, then installing,
connecting, using, backing up, restoring, updating, a failing update, and removing Mealie and Homebox.

    python tests/e2e/programs.py            needs Docker, no Portainer yet, and ports 9443, 9925 and 3100 free

It makes and removes the containers portainer, stella-mealie and stella-homebox and their data, so it refuses to run
where any of them exist. .github/workflows/programs.yml runs it with the real programs every week."""
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helpers import ROOT, call, check, done, start_hub   # noqa: E402

OLDER = {"homebox": os.environ.get("OLDER_HOMEBOX", "0.27.0"), "mealie": os.environ.get("OLDER_MEALIE", "3.32.0")}
SUDO = [] if os.geteuid() == 0 else ["sudo"]


def docker(*a):
    return subprocess.run([*SUDO, "docker", *a], capture_output=True, text=True).stdout.split()


MINE = ("portainer", "stella-mealie", "stella-homebox")
VOLUMES = ("portainer_data", "stella-mealie-data", "stella-homebox-data")
if set(docker("ps", "-a", "--format", "{{.Names}}")) & set(MINE) or set(docker("volume", "ls", "-q")) & set(VOLUMES):
    sys.exit("This computer already has one of " + ", ".join(MINE + VOLUMES) + "; this check won't touch it.")

h, web, tmp, port = start_hub()


def owner():
    while True:
        for a in h.approvals_list():
            h.approval_decide(a["id"], True, "e2e")
        time.sleep(0.3)


threading.Thread(target=owner, daemon=True).start()


def use(tool, **a):
    return h.run_server_tool(tool, {"conversation_id": "e2e", **a})


def do(**a):
    t0 = time.time()
    r, s = use("home_programs", **a)
    if not r.get("task"):
        print(f"{time.time() - t0:6.1f} s  {a}: refused: {r.get('error') or s}", flush=True)
        return {"state": "refused", **r}
    while h.TASKS["items"][r["task"]]["state"] == "running":
        time.sleep(0.5)
    t = h.TASKS["items"][r["task"]]
    print(f"{time.time() - t0:6.1f} s  {a}: {t['state']} {t.get('summary') or t.get('error')}", flush=True)
    return t


def where(item):
    return use("inventory", action="find", item=item)[1]


try:
    code = call(port, "POST", "/programs/code", {})[1]["code"]
    script = os.path.join(tmp, "setup.sh")
    open(script, "wb").write(call(port, "GET", "/programs/setup.sh", key="")[1])
    r = subprocess.run(["bash", script, f"http://127.0.0.1:{port}", code], capture_output=True, text=True, timeout=900)
    print(r.stdout[-900:], r.stderr[-900:], flush=True)
    check(r.returncode == 0 and "Done. Ask Stella" in r.stdout, "Docker and Portainer with one command")
    check(h.svc_conf("docker")["url"].startswith("https://") and h.svc_conf("docker").get("cert"), "connected, its own certificate remembered")
    check(not [a for a in docker("inspect", "portainer", "--format", "{{json .Config.Cmd}}") if "admin-password" in a], "the password file is gone from it")
    r = subprocess.run(["bash", script, f"http://127.0.0.1:{port}", code], capture_output=True, text=True)
    check(r.returncode != 0 and "already here" in r.stderr and "portainer" in docker("ps", "--format", "{{.Names}}"), "a second run leaves the first alone", r.stderr)

    newest = {k: h.PROGRAM_LIST[k]["version"] for k in OLDER}
    for k, v in OLDER.items():
        h.PROGRAM_LIST[k]["version"] = v
    for k in OLDER:
        t = do(action="install", program=k)
        check(t["state"] == "done", f"{k} set up", t.get("error"))
        if t["state"] != "done":
            print(subprocess.run([*SUDO, "docker", "logs", "--tail", "40", "portainer"], capture_output=True, text=True).stderr[-3000:])
            done()                                  # the rest needs it
    check(use("inventory", action="add_place", place="Shelf 2", inside="Garage")[0].get("ok"), "a place in Homebox")
    check(use("inventory", action="add", item="Soldering iron", place="Shelf 2")[0].get("ok"), "a thing in it")
    check(where("soldering iron") == "Soldering iron: Garage › Shelf 2", "where's the soldering iron?", where("soldering iron"))
    st = h.svc_http("GET", h.programs_state()["homebox"]["base"] + "/api/v1/status")
    check(st.get("allowRegistration") is False, "nobody else can sign up at Homebox", st)
    try:
        h._mealie_login(h.programs_state()["mealie"]["base"], "changeme@example.com", "MyPassword")
        check(False, "Mealie's well-known sign-in is gone")
    except RuntimeError:
        check(True, "Mealie's well-known sign-in is gone")
    s = h._prog_sign("mealie")
    check(bool(h._mealie_login(h.programs_state()["mealie"]["base"], s["user"], s["password"])), "the shown sign-in works")
    house = h.svc_conf("mealie")
    h._mealie_house(house, "POST", "/shopping/lists", {"name": "E2E list"})

    def lists():
        return {x["name"] if isinstance(x, dict) else x for x in h._mealie_house(h.svc_conf("mealie"), "GET", "/shopping/lists?perPage=50")["items"]}
    check({"Groceries", "E2E list"} <= lists(), "Mealie answers with Stella's token", lists())

    check(do(action="backup", program="homebox")["state"] == "done", "backup")
    use("inventory", action="add", item="Mistake", place="Garage")
    time.sleep(1.1)
    check(do(action="restore", program="homebox")["state"] == "done" and "isn't in" in where("Mistake") and "Shelf 2" in where("soldering iron"), "restore", where("Mistake"))

    for k, v in newest.items():
        h.PROGRAM_LIST[k]["version"] = v
        time.sleep(1.1)
        check(do(action="update", program=k)["state"] == "done" and h.programs_state()[k]["version"] == v, f"{k} updated")
    check("Shelf 2" in where("soldering iron") and "E2E list" in lists(), "with everything still in them")

    h.PROGRAM_LIST["homebox"]["version"] = "99.0.0"
    time.sleep(1.1)
    t = do(action="update", program="homebox")
    check(t["state"] == "failed" and "is back with your data" in t["error"] and "Shelf 2" in where("soldering iron"), "an update that can't work is taken back", t.get("error"))
    h.PROGRAM_LIST["homebox"]["version"] = newest["homebox"]

    time.sleep(1.1)
    check(do(action="remove", program="homebox")["state"] == "done" and "stella-homebox-data" in docker("volume", "ls", "-q"), "removed, data kept")
    check(do(action="install", program="homebox")["state"] == "done" and "Shelf 2" in where("soldering iron"), "set up again with the data from before", where("soldering iron"))
    time.sleep(1.1)
    for k in OLDER:
        check(do(action="remove", program=k, data="delete")["state"] == "done", f"{k} removed with its data")
    left = set(docker("ps", "-a", "--format", "{{.Names}}")) | set(docker("volume", "ls", "-q"))
    check(not left & {*MINE[1:], *VOLUMES[1:], "stella-put-back"}, "nothing left behind", left)
finally:
    if "--keep" not in sys.argv:
        docker("rm", "-f", *MINE)
        docker("volume", "rm", *VOLUMES)
print(json.dumps({"programs": OLDER}))
done()
