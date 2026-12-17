"""0.67: "What do I have?": programs found on the network, in Docker (a stand-in Portainer) and on PCs, sorted by what can
be done with them, whether more would fit, and the same look from the setups."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import ROOT, call, check, done, start_hub

h, web, tmp, port = start_hub()


def serve(pages):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            code, body = pages.get(self.path.partition("?")[0], (404, "no"))
            if callable(body):
                body = body()
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


# ---- images ----------------------------------------------------------------------------------------------------------------------
for image, want in {"lscr.io/linuxserver/jellyfin:latest": "jellyfin", "jellyfin/jellyfin": "jellyfin", "ghcr.io/immich-app/immich-server:v2": "immich",
                    "ghcr.io/immich-app/immich-machine-learning:v2": None, "postgres:16": None, "linuxserver/sonarr@sha256:abc": "sonarr",
                    "ghcr.io/home-assistant/home-assistant:stable": "home_assistant", "portainer/portainer-ce:lts": "docker", "portainer/agent": None,
                    "plexinc/pms-docker": "plex", "lscr.io/linuxserver/plex": "plex", "fallenbagel/jellyseerr": None, "codeberg.org/forgejo/forgejo:11": "forgejo",
                    "louislam/uptime-kuma:1": "uptime_kuma", "grafana/loki:3": None, "grafana/grafana-oss": "grafana", "my/own-thing": None, "": None}.items():
    check(h.found_by_image(image) == want, f"{image!r} is {want}", h.found_by_image(image))
check(all(s in h.SERVICES or s == "home_assistant" or k.get("soon") or k.get("through") for s, k in h.FOUND_KNOWN.items()), "what isn't marked “soon” really is an integration",
      [s for s in h.FOUND_KNOWN if s not in h.SERVICES])
check(all(p[0] in h.FOUND_KNOWN for v in h.HOMELAB_PORTS.values() for p in v), "everything looked for has a name")
check(set(h.PROGRAM_LIST) <= set(h.FOUND_ADD), "what she can set up can be suggested")

# ---- the network, Docker and the PCs ---------------------------------------------------------------------------------------------------
jelly = serve({"/System/Info/Public": (200, {"ServerName": "x"})})
sonarr = serve({"/": (200, "<html><title>Login - Sonarr</title>")})
start = serve({"/": (200, "<title>My start page</title> <a>Sonarr</a>")})          # links to it, isn't it
odd = serve({"/api/server/ping": (200, {"res": "pong"})})                         # Immich at a port nobody would guess
BOX = [{"Names": ["/photos"], "Image": "ghcr.io/immich-app/immich-server:v2", "State": "running", "Ports": [{"PrivatePort": 2283, "PublicPort": odd}]},
       {"Names": ["/photos-db"], "Image": "postgres:16", "State": "running", "Ports": []},
       {"Names": ["/jf"], "Image": "jellyfin/jellyfin", "State": "running", "Ports": [{"PrivatePort": 8096, "PublicPort": jelly}]},
       {"Names": ["/kuma"], "Image": "louislam/uptime-kuma:1", "State": "exited", "Ports": []},
       {"Names": ["/my-bot"], "Image": "me/bot", "State": "running", "Ports": []}]
MEM = {"gb": 64}
asked = []
ptr = serve({"/api/endpoints": (200, lambda: asked.append(1) or [{"Id": 1, "Name": "mint", "Type": 1, "URL": "unix:///var/run/docker.sock"}]),
             "/api/endpoints/1/docker/info": (200, lambda: {"MemTotal": MEM["gb"] * 2**30, "OSType": "linux", "Architecture": "x86_64"}),
             "/api/endpoints/1/docker/containers/json": (200, BOX)})
h.HOMELAB_PORTS = {jelly: [("jellyfin", "http", "/System/Info/Public", r'"ServerName"')], sonarr: [("sonarr", "http", "/", r"<title>[^<]*Sonarr")],
                   start: [("sonarr", "http", "/", r"<title>[^<]*Sonarr")], 2283: [("immich", "http", "/api/server/ping", r'"pong"')]}
h._homelab_net = lambda: None                    # only this computer in the test
check(call(port, "POST", "/integrations/docker", {"url": f"http://127.0.0.1:{ptr}", "key": "k" * 12, "kind": "Portainer"})[0] == 200, "Docker connected")
h.computers_list = lambda: [{"id": "a", "name": "Mint", "online": True, "stopped": False}, {"id": "b", "name": "Laptop", "online": False, "stopped": False}]
h.pc_send = lambda pid, cmd, timeout=60, **kw: {"ok": True, "programs": [{"name": "Blender"}, {"name": "Calculator"}, {"name": "Steam"}]}
h._found_memory, h._found_disk = (lambda: (32000, 20000)), (lambda: 100)
check(call(port, "GET", "/integrations/scan")[1]["last"] is None, "nothing is looked at by itself")
st, r = call(port, "POST", "/integrations/scan", {})
for _ in range(100):
    s = call(port, "GET", "/integrations/scan")[1]
    if not s["running"]:
        break
    time.sleep(0.1)
last = s["last"]
check(last, "the look finishes", (st, r, s))
F = {f["id"]: f for f in last["found"]}
check(set(F) == {"jellyfin", "immich", "uptime_kuma"} and len(last["found"]) == 3, "found once each, from both places", last["found"])
check(F["immich"]["url"].endswith(f":{odd}") and F["immich"]["where"] == "photos · mint", "Docker knows the unusual port", F["immich"])
check(F["jellyfin"]["url"].endswith(f":{jelly}") and F["jellyfin"]["where"], "seen on the network and in Docker: one row", F["jellyfin"])
check(not F["uptime_kuma"]["running"] and not F["uptime_kuma"]["url"], "a stopped one says so")
check([x["id"] for x in last["unsupported"]] == ["sonarr"], "a start page that only links to Sonarr isn't Sonarr", last["unsupported"])
check(last["other_containers"] == ["my-bot"], "the rest by name, without helpers like databases", last["other_containers"])
check(last["pcs"] == [{"name": "Mint", "on": True, "count": 3, "known": ["Blender", "Steam"]}, {"name": "Laptop", "on": False}], "the PCs' programs", last["pcs"])
A = {x["id"]: x for x in last["could_add"]}
check("immich" not in A and "dns" in A and A["mealie"]["can_install"] and not A["frigate"]["can_install"] and A["mealie"]["verdict"] == "fits", "worth adding: what isn't there yet", A)
check(os.path.exists(os.path.join(tmp, "programs-found.json")) and "programs-found.json" in h.NOT_IN_BACKUP, "kept on this server, not in backups")
h.HOMELAB["scan"] = None
check(call(port, "GET", "/integrations/scan")[1]["last"]["at"] == last["at"], "still there after a restart")

# ---- would it fit? ---------------------------------------------------------------------------------------------------------------------------
here, there = {"addr": "127.0.0.1"}, {"addr": "10.9.9.9", "memory_mb": 4000}
h._found_memory = lambda: (8000, 1500)
check(h.found_fit(1000, 2, here)["verdict"] == "tight" and h.found_fit(6000, 2, here)["verdict"] == "no" and h.found_fit(200, 2, here)["verdict"] == "fits", "by the memory that's free here")
h._found_disk = lambda: 3
check("disk" in h.found_fit(200, 5, here)["why"], "and the disk")
check(h.found_fit(6000, 1, there)["verdict"] == "no" and "isn't known" in h.found_fit(1000, 1, there)["why"], "another computer: by its total, and it says so")
r, _ = h.run_server_tool("home_programs", {"action": "install", "program": "mealie", "conversation_id": "c"})
check(not r["ok"] and "doesn't fit" in r["error"] and "disk" in r["error"], "setting one up checks it too", r)
h._found_memory, h._found_disk = (lambda: (0, 0)), (lambda: 0)
check(h.found_fit(1000, 2, here)["verdict"] == "fits", "unknown numbers don't block anything")

# ---- asking her -----------------------------------------------------------------------------------------------------------------------------------
n = len(asked)
r, s = h.run_server_tool("what_runs_here", {})
check(r["ok"] and [x["program"] for x in r["found_but_not_supported_yet"]] == ["Sonarr"] and len(asked) == n, "the last look is used while it's fresh", r)
h.run_server_tool("what_runs_here", {"action": "look"})
check(len(asked) > n, "“look again” looks again")
real_hosts, h._prog_hosts = h._prog_hosts, lambda c, make=True: (_ for _ in ()).throw(RuntimeError("can't reach Portainer"))
r2, _ = h.run_server_tool("what_runs_here", {"action": "look"})
check(r2["ok"] and "Sonarr" in json.dumps(r2) and "can't reach Portainer" in r2["note"], "Docker away: the rest is still found, and it says so", r2)
h._prog_hosts = real_hosts
h.run_server_tool("what_runs_here", {"action": "look"})
call(port, "POST", "/features", {"what_runs": False})
check(not h.feature_on("what_runs") and not h.tool_visible({}, "what_runs_here") and call(port, "POST", "/integrations/scan", {})[0] == 400, "it can be switched off")
call(port, "POST", "/features", {"what_runs": True})
check("k" * 12 not in json.dumps(r), "no keys in it")
t = h.permissions_table()["what_runs_here"]
check(t["owner"] and not any(t[k] for k in ("adult", "kid", "guest", "kiosk")), "only for the owner", t)
for say in ("what's running here?", "what could I add?", "which programs do I have on the server?", "what do I have running at home"):
    check(h.TOOL_TRIGGERS["what_runs_here"].search(say), f"understood: {say}")

# ---- the setups, before anything is installed --------------------------------------------------------------------------------------------------
empty = os.path.join(tmp, "empty")
os.makedirs(empty)
open(os.path.join(tmp, "images"), "w").write("jellyfin/jellyfin:10\npostgres:16\nlinuxserver/sonarr\nghcr.io/paperless-ngx/paperless-ngx\n")
p = subprocess.run([sys.executable, os.path.join(ROOT, "server", "stellai_hub.py"), "--find-programs", "--here", "--images", os.path.join(tmp, "images")],
                   capture_output=True, text=True, cwd=empty, timeout=60)
check(p.returncode == 0 and {"jellyfin", "paperless"} <= set(p.stdout.split()) and "sonarr" not in p.stdout, "the setup gets the ones it can tick", p)
check(os.listdir(empty) == [], "and nothing is left behind", os.listdir(empty))
done()
