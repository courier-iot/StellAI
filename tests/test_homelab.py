"""0.65: the homelab programs, each against a stand-in server that checks keys and records what it was asked: Frigate,
Docker (Portainer with its own certificate, and Docker's API), Pi-hole 6, AdGuard Home, Grafana, Mealie; what asks first,
who may use what, timed blocking, finding programs on the network, and the setup's picks."""
import json
import os
import shutil
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, start_hub

NOW = time.time()
CALLS = []
S = {"blocking": True, "timer": None, "deny": [], "ag_on": True, "ag_rules": ["||old.example^"], "sid": 0, "auths": 0, "alerts": [], "households": True}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.do_GET()

    def do_DELETE(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p, q = u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.loads(raw) if raw[:1] == b"{" else {}
        CALLS.append((self.command, p, q, body))
        app, _, rest = p[1:].partition("/")
        fn = getattr(self, "app_" + app, None)
        if fn:
            return fn("/" + rest, q, body)
        return self.reply(404, {})

    def app_frigate(self, p, q, body):
        if p == "/api/config":
            return self.reply(200, {"cameras": {"driveway": {}, "front_door": {}}})
        if p == "/api/stats":
            return self.reply(200, {"cameras": {"driveway": {"camera_fps": 5}, "front_door": {"camera_fps": 0}}, "service": {"version": "0.16", "storage": {}}})
        ev = {"id": "1700.5-abc", "camera": "driveway", "label": "person", "start_time": NOW - 3600, "end_time": NOW - 3590, "has_clip": True, "has_snapshot": True,
              "data": {"top_score": 0.91}}
        if p == "/api/events":
            return self.reply(200, [ev, {**ev, "id": "1701.5-def", "label": "car", "has_clip": False}] if q.get("cameras", "driveway") == "driveway" else [])
        if p.endswith("/clip.mp4"):
            return self.reply(200, b"MP4" + p.encode(), "video/mp4")
        return self.reply(404, {})

    def app_dock(self, p, q, body, prefix=""):
        if p.endswith("/containers/json"):
            return self.reply(200, [{"Id": "a" * 64, "Names": ["/jellyfin"], "Image": "jf", "State": "running", "Status": "Up 2 days (unhealthy)", "Labels": {}},
                                    {"Id": "b" * 64, "Names": ["/mealie"], "Image": "m", "State": "exited", "Status": "Exited (1)", "Labels": {}}])
        if p.endswith("/logs"):
            line = b"\x1b[31merror: disk full\x1b[0m\n"
            return self.reply(200, b"\x02\0\0\0" + struct.pack(">I", len(line)) + line, "application/octet-stream")
        if p == "/info":
            return self.reply(200, {"Name": "box"})
        return self.reply(204, b"")

    def app_port(self, p, q, body):
        if self.headers.get("X-API-Key") != "ptr":
            return self.reply(401, {})
        if p == "/api/endpoints":
            return self.reply(200, [{"Id": 3, "Name": "nas", "Type": 1}, {"Id": 4, "Name": "kube", "Type": 5}])
        return self.app_dock(p.replace("/api/endpoints/3/docker", ""), q, body)

    def app_pi(self, p, q, body):
        if p == "/api/auth":
            S["auths"] += 1
            S["sid"] += 1
            ok = body.get("password") == "pw"
            return self.reply(200 if ok else 401, {"session": {"valid": ok, "sid": f"s{S['sid']}", "validity": 300}})
        if self.headers.get("X-FTL-SID") != f"s{S['sid']}":
            return self.reply(401, {})
        if p == "/api/dns/blocking":
            if self.command == "POST":
                S.update(blocking=body["blocking"], timer=body.get("timer"))
            return self.reply(200, {"blocking": "enabled" if S["blocking"] else "disabled", "timer": S["timer"]})
        if p == "/api/stats/summary":
            return self.reply(200, {"queries": {"total": 1000, "blocked": 250, "percent_blocked": 25.0}})
        if p == "/api/stats/top_domains":
            return self.reply(200, {"domains": [{"domain": "ads.example", "count": 9}]})
        if p == "/api/domains/deny/regex":
            if self.command == "POST":
                S["deny"].append(body["domain"])
            return self.reply(200, {"domains": [{"domain": d} for d in S["deny"]]})
        if p.startswith("/api/domains/deny/regex/") and self.command == "DELETE":
            S["deny"].remove(urllib.parse.unquote(p[len("/api/domains/deny/regex/"):]))
            return self.reply(204, b"")
        return self.reply(404, {})

    def app_ag(self, p, q, body):
        if self.headers.get("Authorization") != "Basic dTpw":
            return self.reply(401, "no")
        if p == "/control/status":
            return self.reply(200, {"protection_enabled": S["ag_on"], "protection_disabled_duration": 0})
        if p == "/control/stats":
            return self.reply(200, {"num_dns_queries": 10, "num_blocked_filtering": 5, "top_blocked_domains": [{"x.example": 3}]})
        if p == "/control/protection":
            S["ag_on"] = body["enabled"]
            return self.reply(200, "OK")
        if p == "/control/filtering/status":
            return self.reply(200, {"user_rules": S["ag_rules"]})
        if p == "/control/filtering/set_rules":
            S["ag_rules"] = body["rules"]
            return self.reply(200, "OK")
        return self.reply(404, {})

    def app_graf(self, p, q, body):
        if self.headers.get("Authorization") != "Bearer gt":
            return self.reply(401, {})
        if p == "/api/search":
            return self.reply(200, [{"uid": "u1", "title": "Server"}] if q.get("query", "").lower() in "server" else [])
        if p == "/api/dashboards/uid/u1":
            return self.reply(200, {"dashboard": {"title": "Server", "templating": {"list": [{"name": "host", "type": "query", "current": {"value": "dl380"}}]},
                                                  "panels": [{"type": "row", "panels": [{"id": 2, "type": "timeseries", "title": "CPU temperature", "datasource": {"uid": "p"},
                                                                                         "targets": [{"refId": "A", "expr": 'temp{h="$host"}'}]}]}, {"type": "text", "title": "Note"}]}})
        if p == "/api/ds/query":
            t = [int((NOW - 60 * i) * 1000) for i in (3, 2, 1)]
            return self.reply(200, {"results": {"A": {"frames": [{"schema": {"fields": [{"name": "Time", "type": "time"}, {"name": "Value", "type": "number", "labels": {"core": "0"}}]},
                                                                  "data": {"values": [t, [41.5, None, 47]]}}]}}})
        if p == "/api/alertmanager/grafana/api/v2/alerts":
            return self.reply(200, S["alerts"])
        return self.reply(404, {})

    def app_meal(self, p, q, body):
        if self.headers.get("Authorization") != "Bearer mt":
            return self.reply(401, {})
        if not S["households"] and p.startswith("/api/households"):
            return self.reply(404, {})
        p = p.replace("/api/households", "/api/groups")
        if p == "/api/recipes":
            rows = [{"id": "r1", "slug": "chili-con-carne", "name": "Chili con carne"}]
            return self.reply(200, {"total": 1, "items": rows if "chili" in q.get("search", "chili").lower() else []})
        if p == "/api/recipes/chili-con-carne":
            return self.reply(200, {"id": "r1", "slug": "chili-con-carne", "name": "Chili con carne", "recipeYield": "4 servings", "totalTime": "1 h",
                                    "recipeIngredient": [{"display": "500 g beef"}, {"quantity": 2, "unit": None, "food": {"name": "onions"}, "note": "chopped"}],
                                    "recipeInstructions": [{"text": "Brown the beef."}, {"text": "Simmer."}]})
        if p == "/api/groups/mealplans/today":
            return self.reply(200, [{"entryType": "dinner", "recipe": {"name": "Chili con carne"}}])
        if p == "/api/groups/shopping/lists":
            return self.reply(200, {"items": [{"id": "l1", "name": "Groceries"}]})
        return self.reply(201, {"ok": True}) if self.command == "POST" else self.reply(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_address[1]}"
h, web, tmp, port = start_hub()
shows = []
real_show = h.show_on_screen
h.show_on_screen = lambda a: (shows.append(h.build_show(a)), real_show(a))[1]
NEW = ("security_cameras", "docker", "network_blocking", "graphs", "recipes")


def save(sid, **f):
    return call(port, "POST", f"/integrations/{sid}", f)


def use(tool, **a):
    return h.run_server_tool(tool, a)


def asks(tool, **a):
    return h.extra_ok_needed(tool, a)


check(not any(h.tool_visible({}, t) for t in NEW), "nothing set up: none of the tools are offered")
asked_model = []
h._llama = lambda path, body=None, timeout=60: (asked_model.append(body), {"choices": [{"message": {"content": "a 555 timer"}}]})[1]
kind, text, _ = h.extract_text("board.png", b"\x89PNG....")
part = asked_model[0]["messages"][0]["content"] if asked_model else [{}]
check("part numbers" in str(part[0].get("text")) and part[1]["image_url"]["url"].startswith("data:image/png") and "555 timer" in text,
      "a project's picture is described in detail, as what it is", (part[0], text))
check(h._when.__code__.co_argcount == 1, "the email part's own _when is untouched")

# ---- times in words ---------------------------------------------------------------------------------------------------------
day = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
for t, want in (("last night", day - 10800), ("yesterday", day - 86400), ("3 hours", time.time() - 10800), ("2 days ago", time.time() - 172800), ("2026-12-15 08:00", time.mktime((2026, 12, 15, 8, 0, 0, 0, 0, -1)))):
    check(abs(h._since_when(t, 0) - want) < 5, f"“{t}”", h._since_when(t, 0) - want)
check(h._since_when("23:59", 0) <= time.time(), "a clock time is never in the future")
try:
    h._since_when("whenever", 0)
    check(False, "nonsense isn't guessed at")
except ValueError:
    pass

# ---- Frigate --------------------------------------------------------------------------------------------------------------------
st, r = save("frigate", url=B + "/frigate/")
check(st == 200 and r["cameras"] == 2, "Frigate connects", r)
r, s = use("security_cameras", action="events", since="last night", camera="the driveway"[4:])
check(r["ok"] and r["counts"] == {"driveway": {"person": 1, "car": 1}} and r["events"][0]["sure"] == 91, "what happened last night", r)
q = next(c[2] for c in reversed(CALLS) if c[1] == "/frigate/api/events")
check(int(q["before"]) - int(q["after"]) == 43200 and q["cameras"] == "driveway", "it asks for that night only", q)
r, s = use("security_cameras", action="show", room="Living room")
check(r["ok"] and shows[-1]["items"][0]["src"] == "/frigate/clip/1700.5-abc.mp4" and len(shows[-1]["items"]) == 1, "its clips go on the screen", (r, shows))
st, data = call(port, "GET", "/frigate/clip/1700.5-abc.mp4")
check(st == 200 and data.startswith(b"MP4"), "the clip streams through the server", (st, data[:40]))
check(call(port, "GET", "/frigate/clip/1700.5-abc.mp4", key="")[0] == 401, "only with a key")
r, s = use("security_cameras", action="recording", camera="front door", since="2 hours")
check(r["ok"] and shows[-1]["items"][0]["src"].startswith("/frigate/recording/front_door/") and r["minutes"] == 5, "any recorded time", r)
check("Not sending a picture: front_door" in use("security_cameras", action="status")[1], "a dead camera is noticed")

# ---- Docker ------------------------------------------------------------------------------------------------------------------------
st, r = save("docker", url=B + "/port", key="nope")
check(st == 400 and "refused the key" in r["error"], "a wrong Portainer token", r)
st, r = save("docker", url=B + "/port", key="ptr", kind="Portainer")
check(st == 200 and r["containers"] == 2 and "_keep" not in r, "Portainer connects", r)
r, s = use("docker", action="list")
check(sorted(r["not_running_or_unhealthy"]) == ["jellyfin", "mealie"] and r["running"] == 1, "stopped and unhealthy ones stand out", r)
check(use("docker", action="logs", container="mealie")[0]["log"] == "error: disk full\n", "a log, without Docker's frames and colours", use("docker", action="logs", container="mealie"))
check(asks("docker", action="restart") and not asks("docker", action="logs"), "a restart asks, reading doesn't")
r, s = use("docker", action="restart", container="jelly")
check(r["ok"] and CALLS[-1][:2] == ("POST", "/port/api/endpoints/3/docker/containers/" + "a" * 64 + "/restart"), "restart", (r, CALLS[-1]))
check("which one?" in use("docker", action="stop", container="e")[0]["error"], "never a guess between two")
save("docker", url=B + "/port", kind="Portainer", level="look only")
n = len(CALLS)
check("look only" in use("docker", action="stop", container="mealie")[0]["error"] and not any(c[0] == "POST" for c in CALLS[n:]), "look only means it")
save("docker", url=B + "/port", kind="Portainer", level="without asking")
check(not asks("docker", action="restart"), "without asking: as chosen")
check(save("docker", url=B + "/dock", kind="Docker API")[1].get("containers") == 2, "Docker's own API works too")
if shutil.which("openssl"):                   # Portainer's self-made certificate: remembered, not ignored
    d = tempfile.mkdtemp()

    def cert(n):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{d}/{n}.key", "-out", f"{d}/{n}.crt", "-days", "30", "-subj", f"/CN={n}"],
                       check=True, capture_output=True)
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.load_cert_chain(f"{d}/{n}.crt", f"{d}/{n}.key")
        return c
    tls = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    tls.socket = cert("portainer").wrap_socket(tls.socket, server_side=True)
    tls.handle_error = lambda *a: None
    threading.Thread(target=tls.serve_forever, daemon=True).start()
    url = f"https://127.0.0.1:{tls.server_address[1]}/port"
    st, r = save("docker", url=url, key="ptr", kind="Portainer")
    check(st == 200 and "BEGIN CERTIFICATE" in h.svc_conf("docker").get("cert", ""), "its own certificate is remembered", r)
    check(use("docker", action="list")[0]["ok"], "and accepted after that")
    other = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    other.socket = cert("impostor").wrap_socket(other.socket, server_side=True)
    other.handle_error = lambda *a: None          # (it's turned away, as it should be)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    d2 = h._read_json("services.json", {})
    d2["docker"]["url"] = f"https://127.0.0.1:{other.server_address[1]}/port"
    h._write_json("services.json", d2)
    check(not use("docker", action="list")[0]["ok"], "a different certificate isn't")

# ---- Pi-hole and AdGuard Home ----------------------------------------------------------------------------------------------------------
st, r = save("dns", url=B + "/pi", kind="Pi-hole", password="bad")
check(st == 400, "a wrong password", r)
st, r = save("dns", url=B + "/pi", kind="Pi-hole", password="pw")
check(st == 200 and r["blocking"] is True, "Pi-hole connects", r)
n = S["auths"]
r, s = use("network_blocking", action="status")
check(r["percent"] == 25 and S["auths"] == n, "numbers, with the same session used again", (r, S["auths"] - n))
S["sid"] = 99
check(use("network_blocking", action="status")[0]["ok"], "a session that ended early is renewed")
for a in ("pause", "block", "unblock", "resume"):
    check(asks("network_blocking", action=a), f"{a} asks first")
use("network_blocking", action="pause")
check(S["blocking"] is False and S["timer"] == 300, "a pause always ends by itself", S)
use("network_blocking", action="resume")
check(S["blocking"] is True, "back on")
r, s = use("network_blocking", action="block", site="https://www.TikTok.com/foo", minutes=60)
import re   # noqa: E402
check(r["ok"] and len(S["deny"]) == 1 and re.search(S["deny"][0], "m.tiktok.com") and re.search(S["deny"][0], "tiktok.com") and not re.search(S["deny"][0], "nottiktok.com"),
      "a site and everything under it, nothing else", S["deny"])
h._dns_timers(time.time() + 3500)
check(len(S["deny"]) == 1, "still blocked just before the hour")
h._dns_timers(time.time() + 3700)
check(not S["deny"] and not h._read_json("dns-timers.json", {}), "allowed again after it", S["deny"])
use("network_blocking", action="block", site="x.example")
use("network_blocking", action="block", site="x.example", minutes=5)
check(not h._read_json("dns-timers.json", {}), "a site you blocked for good doesn't get a timer")
for bad in ("com", "a b.com", "evil.com|.*", "", "*.com"):
    check(not use("network_blocking", action="block", site=bad)[0]["ok"], f"not a site: {bad!r}")
st, r = save("dns", url=B + "/ag", kind="AdGuard Home", user="u", password="p")
check(st == 200, "AdGuard Home connects", r)
use("network_blocking", action="block", site="tiktok.com")
check(S["ag_rules"] == ["||old.example^", "||tiktok.com^"], "a rule is added beside yours", S["ag_rules"])
use("network_blocking", action="unblock", site="tiktok.com")
check(S["ag_rules"] == ["||old.example^"], "and only that one is taken away", S["ag_rules"])
check(use("network_blocking", action="status")[0]["percent"] == 50, "its numbers")

# ---- Grafana -----------------------------------------------------------------------------------------------------------------------------
st, r = save("grafana", url=B + "/graf", token="gt")
check(st == 200 and r["dashboards"] == 1, "Grafana connects", r)
r, s = use("graphs", action="panel", panel="temperature", dashboard="server")
check(r["ok"] and r["series"][0] == {"name": "0", "now": 47.0, "lowest": 41.5, "highest": 47.0, "average": 44.25}, "a panel's numbers", r)
b = next(c[3] for c in reversed(CALLS) if c[1].endswith("/ds/query"))
check(b["queries"][0]["expr"] == 'temp{h="dl380"}' and b["queries"][0]["datasource"] == {"uid": "p"}, "with the dashboard's variables filled in", b)
r, s = use("graphs", action="show", panel="cpu", room="Office")
check(r["ok"] and shows[-1]["kind"] == "chart" and shows[-1]["series"][0]["values"] == [41.5, 47.0], "its chart on a screen", shows[-1])
check("which panel?" in use("graphs", action="panel", panel="nonsense")[0]["error"], "an unknown panel: the list")
h._grafana_watch(0)
S["alerts"] = [{"fingerprint": "f1", "labels": {"alertname": "Disk full"}, "annotations": {"summary": "/ is at 95%"}, "startsAt": "2026-12-15T06:00:00Z"}]
h._grafana_watch(0)
h._grafana_watch(0)
got = [a for a in h.alerts_since(0) if "Disk full" in a["title"]]
check(len(got) == 1 and got[0]["urgent"] and "95%" in got[0]["text"], "an alert that fires is told once", got)
S["alerts"] = []
h._grafana_watch(0)
check(any("is over" in a["title"] for a in h.alerts_since(0)), "and when it's over")

# ---- Mealie ---------------------------------------------------------------------------------------------------------------------------------
for hh in (True, False):                          # Mealie 2+ and Mealie 1 keep lists in different places
    S["households"] = hh
    st, r = save("mealie", url=B + "/meal", token="mt")
    check(st == 200 and r["recipes"] == 1, "Mealie connects", r)
    check(use("recipes", action="today")[1] == "dinner: Chili con carne", "the meal plan")
    n = len(CALLS)
    r, s = use("recipes", action="add_to_shopping", recipe="chili")
    posted = [c[3]["note"] for c in CALLS[n:] if c[0] == "POST" and c[1].endswith("/shopping/items") and (hh or "/groups/" in c[1])]
    check(posted == ["500 g beef", "2 onions chopped"], "ingredients onto the shopping list", posted)
r, s = use("recipes", action="show", recipe="chili", room="Kitchen")
check(r["ok"] and shows[-1]["kind"] == "text" and "- 500 g beef" in shows[-1]["text"] and "2. Simmer." in shows[-1]["text"] and shows[-1]["title"] == "Chili con carne", "a recipe on the kitchen screen", shows[-1])
check(not asks("recipes", action="add_to_shopping"), "the shopping list doesn't ask unless you say so")
save("mealie", url=B + "/meal", level="ask first")
check(asks("recipes", action="add_to_shopping"), "then it does")

# ---- who, secrets, backups --------------------------------------------------------------------------------------------------------------------
check(all(h.tool_visible({}, t) for t in NEW), "set up: the owner has them")
table = h.permissions_table()
check(all(not any(table[t][r] for r in ("adult", "kid", "guest", "kiosk")) for t in NEW[:4]), "cameras, Docker, blocking and graphs: only the owner", {t: table[t] for t in NEW})
check(table["recipes"]["adult"] and table["recipes"]["kid"] and not table["recipes"]["guest"], "recipes: the household")
lst = {s["id"]: s for s in call(port, "GET", "/integrations")[1]["services"]}
check("ptr" not in json.dumps(lst) and "BEGIN CERT" not in json.dumps(lst) and next(f for f in lst["docker"]["fields"] if f["name"] == "level")["options"] == h.SVC_LEVELS,
      "cards: the choices, never the secrets")
check({"pcs.json", "dns-timers.json", "homelab-wanted.json"} <= set(h.SETTINGS_IN_BACKUP), "in the backups")

# ---- finding programs, and the setup's picks ------------------------------------------------------------------------------------------------------
class Lone(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        text = {"/api/health": b'{"database": "ok"}'}.get(self.path, b"hello")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(text)


lone = ThreadingHTTPServer(("127.0.0.1", 0), Lone)
threading.Thread(target=lone.serve_forever, daemon=True).start()
lp = lone.server_address[1]
h.HOMELAB_PORTS = {lp: [("dns", "http", "/control/status", "AdGuard"), ("grafana", "http", "/api/health", r'"database"')]}
r, line = h.homelab_scan(hosts=["127.0.0.1"])
check([(f["id"], f["url"], f["configured"]) for f in r["found"]] == [("grafana", f"http://127.0.0.1:{lp}", True)], "a program is recognised by its own page", r)
net = h._homelab_net()
check(net is None or (net.is_private and net.num_addresses == 256), "only the home network", net)
open(os.path.join(tmp, ".homelab-wanted"), "w").write("immich frigate nonsense uptime_kuma\n")
h._homelab_marker()
check(call(port, "GET", "/integrations/scan")[1]["wanted"] == ["immich", "uptime_kuma"] and not os.path.exists(os.path.join(tmp, ".homelab-wanted")),
      "what was picked in the setup comes first, until it's connected", call(port, "GET", "/integrations/scan")[1])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sh = open(os.path.join(ROOT, "server", "stellai-setup.sh"), encoding="utf-8").read()
app = open(os.path.join(ROOT, "windows", "stellai_app.py"), encoding="utf-8").read()
ids = re.search(r'HOMELAB_IDS="([^"]+)"', sh).group(1).split()
win = re.findall(r'\("(\w+)", "', app[app.index("HOMELAB_PROGRAMS = "):app.index("SHOW_PORT = ")])
check(ids == win and all(i in h.SERVICES for i in ids), "both setups offer the same programs, and each one is a real integration", (ids, win))
done()
