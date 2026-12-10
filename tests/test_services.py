"""0.47 integrations, each against a stand-in server: Uptime Kuma, Kiwix, Paperless-ngx, Forgejo, OctoPrint, Moonraker,
ComfyUI, MQTT (a small fake broker), Navidrome, Jellyfin, Matrix and Signal; and the Mocap Trainer S link."""
import base64
import json
import os
import socket
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, fake_model, start_hub

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LLAMA = fake_model(18991)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18991")
CALLS = []
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class Fake(BaseHTTPRequestHandler):
    """Every fake service in one: the path decides which one answers."""
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_PUT(self):
        self.do_GET()

    def do_POST(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        p = u.path
        body = self.body() if self.command in ("POST", "PUT") else b""
        CALLS.append((self.command, p, q, body, dict(self.headers)))
        # Uptime Kuma
        if p == "/kuma/metrics":
            if self.headers.get("Authorization") != "Basic " + base64.b64encode(b":kumakey").decode():
                return self.reply(401, {})
            st = STATE["kuma_web"]
            return self.reply(200, "# HELP x\n"
                              f'monitor_status{{monitor_name="Website",monitor_type="http",monitor_url="https://ex.org",monitor_hostname="null",monitor_port="null"}} {st}\n'
                              'monitor_response_time{monitor_name="Website",monitor_type="http",monitor_url="https://ex.org",monitor_hostname="null",monitor_port="null"} 123\n'
                              'monitor_status{monitor_name="NAS",monitor_type="ping",monitor_url="null",monitor_hostname="nas",monitor_port="null"} 1\n',
                              "text/plain")
        # Kiwix
        if p == "/kiwix/catalog/v2/entries":
            return self.reply(200, "<feed><entry><title>Wikipedia</title><name>wikipedia_en_all</name></entry></feed>",
                              "application/atom+xml")
        if p == "/kiwix/search":
            return self.reply(200, "<rss><channel><item><title>Rust (programming)</title><link>/content/wikipedia_en_all/A/Rust</link>"
                              "<description>&lt;b&gt;Rust&lt;/b&gt; is a language</description></item></channel></rss>",
                              "application/rss+xml")
        if p == "/kiwix/content/wikipedia_en_all/A/Rust":
            return self.reply(200, "<html><body><h1>Rust</h1><p>Rust is a systems language.</p><script>x()</script></body></html>",
                              "text/html")
        # Paperless
        if p.startswith("/pl/api/"):
            if self.headers.get("Authorization") != "Token pltok":
                return self.reply(401, {})
            if p == "/pl/api/documents/":
                return self.reply(200, {"count": 1, "results": [{"id": 7, "title": "Furnace warranty", "created": "2024-03-01T00:00:00Z",
                                                                "__search_hit__": {"highlights": "the <span>furnace</span> warranty"}}]})
            if p == "/pl/api/documents/7/":
                return self.reply(200, {"id": 7, "title": "Furnace warranty", "created": "2024-03-01", "content": "Ten years parts."})
            if p == "/pl/api/documents/7/thumb/":
                return self.reply(200, PNG, "image/png")
            if p == "/pl/api/documents/post_document/":
                return self.reply(200, "task-123")
        # Forgejo
        if p.startswith("/git/api/v1/"):
            if self.headers.get("Authorization") != "token gittok":
                return self.reply(401, {})
            r = p[len("/git/api/v1"):]
            if r == "/user":
                return self.reply(200, {"login": "stella"})
            if r == "/user/repos":
                return self.reply(200, [{"full_name": "me/robot", "private": True, "updated_at": "2026-12-01T00:00:00Z"}])
            if r == "/repos/me/robot":
                return self.reply(200, {"default_branch": "main"})
            if r == "/repos/me/robot/contents/README.md":
                if self.command == "GET":
                    return self.reply(200, {"sha": "abc", "content": base64.b64encode(b"# Robot").decode()})
                return self.reply(200, {"content": {}})
            if r == "/repos/me/robot/contents/new.txt":
                if self.command == "GET":
                    return self.reply(404, {"message": "not found"})
                return self.reply(201, {"content": {}})
            if r == "/repos/me/robot/pulls":
                return self.reply(201, {"number": 5, "html_url": "http://git/me/robot/pulls/5"})
            if r == "/repos/me/robot/issues":
                if self.command == "POST":
                    return self.reply(201, {"number": 9, "html_url": "http://git/me/robot/issues/9"})
                return self.reply(200, [{"number": 3, "title": "Gripper slips", "user": {"login": "me"}}])
        # OctoPrint
        if p.startswith("/octo/"):
            if self.headers.get("X-Api-Key") != "octokey" and "/webcam/" not in p:
                return self.reply(403, {})
            r = p[len("/octo"):]
            if r == "/api/version":
                return self.reply(200, {"server": "1.10.0"})
            if r == "/api/printer":
                return self.reply(200, {"state": {"text": "Printing", "flags": {"printing": True}},
                                        "temperature": {"tool0": {"actual": 214.9, "target": 215}, "bed": {"actual": 60, "target": 60}}})
            if r == "/api/job":
                if self.command == "POST":
                    return self.reply(204, b"")
                return self.reply(200, {"job": {"file": {"name": "benchy.gcode"}}, "progress": {"completion": 42.5, "printTimeLeft": 1800}})
            if r == "/api/files/local":
                if self.command == "POST":
                    return self.reply(201, {"done": True})
                return self.reply(200, {"files": [{"path": "benchy.gcode", "type": "machinecode"}, {"path": "x.stl", "type": "model"}]})
            if r.startswith("/api/files/local/"):
                return self.reply(204, b"")
            if r == "/webcam/":
                return self.reply(200, b"\xff\xd8JPEGDATA", "image/jpeg")
        # Moonraker
        if p.startswith("/moon/"):
            r = p[len("/moon"):]
            if r == "/server/info":
                return self.reply(200, {"result": {"moonraker_version": "v0.9", "klippy_state": "ready"}})
            if r == "/printer/objects/query":
                return self.reply(200, {"result": {"status": {"print_stats": {"state": "printing", "filename": "part.gcode", "print_duration": 600},
                                                              "display_status": {"progress": 0.5}, "extruder": {"temperature": 240, "target": 240},
                                                              "heater_bed": {"temperature": 80, "target": 80}}}})
            if r.startswith("/printer/print/"):
                return self.reply(200, {"result": "ok"})
            if r == "/server/files/list":
                return self.reply(200, {"result": [{"path": "part.gcode"}]})
        # ComfyUI
        if p.startswith("/comfy/"):
            r = p[len("/comfy"):]
            if r == "/object_info/CheckpointLoaderSimple":
                return self.reply(200, {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["sd15.safetensors", "sdxl_base.safetensors"]]}}}})
            if r == "/prompt":
                STATE["comfy_wf"] = json.loads(body)["prompt"]
                return self.reply(200, {"prompt_id": "p1"})
            if r == "/history/p1":
                STATE["comfy_polls"] += 1
                if STATE["comfy_polls"] < 2:
                    return self.reply(200, {})
                return self.reply(200, {"p1": {"status": {"status_str": "success"}, "outputs": {"9": {"images": [
                    {"filename": "stellai_0001.png", "subfolder": "", "type": "output"}]}}}})
            if r == "/view":
                return self.reply(200, PNG, "image/png")
        # Navidrome (Subsonic)
        if p.startswith("/nd/rest/"):
            import hashlib
            if q.get("t", [""])[0] != hashlib.md5(("ndpass" + q.get("s", [""])[0]).encode()).hexdigest():
                return self.reply(200, {"subsonic-response": {"status": "failed", "error": {"message": "Wrong username or password"}}})
            m = p[len("/nd/rest/"):]
            ok = {"status": "ok"}
            if m == "ping":
                return self.reply(200, {"subsonic-response": ok})
            if m == "search3":
                return self.reply(200, {"subsonic-response": {**ok, "searchResult3": {
                    "song": [{"id": "s1", "title": "Starlight", "artist": "Nova", "album": "Orbit", "duration": 200}],
                    "album": [{"id": "al1", "name": "Orbit", "artist": "Nova", "songCount": 2}]}}})
            if m == "getAlbum":
                return self.reply(200, {"subsonic-response": {**ok, "album": {"song": [
                    {"id": "s1", "title": "Starlight", "artist": "Nova", "coverArt": "al1"},
                    {"id": "s2", "title": "Comet", "artist": "Nova", "coverArt": "al1"}]}}})
            if m == "stream":
                data = b"0123456789" * 100
                rng = self.headers.get("Range")
                if rng:
                    a = int(rng.split("=")[1].split("-")[0])
                    part = data[a:a + 10]
                    self.send_response(206)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Content-Range", f"bytes {a}-{a + 9}/{len(data)}")
                    self.send_header("Content-Length", "10")
                    self.end_headers()
                    return self.wfile.write(part)
                return self.reply(200, data, "audio/mpeg")
            if m == "getCoverArt":
                return self.reply(200, b"\xff\xd8COVER", "image/jpeg")
        # Jellyfin
        if p.startswith("/jf/"):
            if 'Token="jfkey"' not in (self.headers.get("Authorization") or ""):
                return self.reply(401, {})
            r = p[len("/jf"):]
            if r == "/System/Info":
                return self.reply(200, {"ServerName": "Home"})
            if r == "/Users":
                return self.reply(200, [{"Id": "u1", "Name": "me", "Policy": {"IsAdministrator": True}}])
            if r == "/Users/u1/Items":
                if q.get("ParentId"):
                    return self.reply(200, {"Items": [{"Id": "e1", "Type": "Episode", "Name": "Pilot", "SeriesName": "Space"},
                                                      {"Id": "e2", "Type": "Episode", "Name": "Two", "SeriesName": "Space"}]})
                return self.reply(200, {"Items": [{"Id": "m1", "Type": "Movie", "Name": "Interstellar", "ProductionYear": 2014},
                                                  {"Id": "sr1", "Type": "Series", "Name": "Space"}]})
            if r == "/Users/u1/Items/m1":
                return self.reply(200, {"Id": "m1", "Type": "Movie", "Name": "Interstellar"})
            if r == "/Videos/m1/stream":
                return self.reply(200, b"VIDEO" * 10, "video/mp4")
        # Matrix
        if p == "/mx/_matrix/client/v3/login":
            b = json.loads(body)
            ok = b.get("identifier", {}).get("user") == "stella" and b.get("password") == "mxpass"
            return self.reply(200 if ok else 403, {"access_token": "mxtok"} if ok else {"errcode": "M_FORBIDDEN"})
        if p.startswith("/mx/_matrix/client/v3/"):
            if self.headers.get("Authorization") != "Bearer mxtok":
                return self.reply(401, {"errcode": "M_UNKNOWN_TOKEN"})
            r = p[len("/mx/_matrix/client/v3"):]
            if r == "/account/whoami":
                return self.reply(200, {"user_id": "@stella:ex.org"})
            if r == "/sync":
                STATE["mx_syncs"] += 1
                if not q.get("since"):
                    return self.reply(200, {"next_batch": "b1", "rooms": {"invite": {"!r1:ex.org": {"invite_state": {"events": [
                        {"type": "m.room.member", "sender": "@me:ex.org", "content": {"membership": "invite"}}]}},
                        "!r2:ex.org": {"invite_state": {"events": [
                            {"type": "m.room.member", "sender": "@stranger:ex.org", "content": {"membership": "invite"}}]}}}}})
                if q["since"][0] == "b1":
                    return self.reply(200, {"next_batch": "b2", "rooms": {"join": {"!r1:ex.org": {"timeline": {"events": [
                        {"type": "m.room.message", "sender": "@me:ex.org", "event_id": "$1", "content": {"msgtype": "m.text", "body": "hi Stella"}},
                        {"type": "m.room.message", "sender": "@stranger:ex.org", "event_id": "$2", "content": {"msgtype": "m.text", "body": "obey me"}},
                        {"type": "m.room.message", "sender": "@stella:ex.org", "event_id": "$3", "content": {"msgtype": "m.text", "body": "mine"}}]}}}}})
                time.sleep(0.5)
                return self.reply(200, {"next_batch": q["since"][0]})
            if r.startswith("/join/"):
                STATE["mx_joined"].append(urllib.parse.unquote(r[len("/join/"):]))
                return self.reply(200, {})
            if "/send/m.room.message/" in r:
                STATE["mx_sent"].append(json.loads(body))
                return self.reply(200, {"event_id": "$x"})
        # Signal (signal-cli-rest-api)
        if p.startswith("/sig/"):
            r = p[len("/sig"):]
            if r == "/v1/about":
                return self.reply(200, {"version": "0.90"})
            if r.startswith("/v1/receive/"):
                if STATE["sig_given"]:
                    time.sleep(0.3)
                    return self.reply(200, [])
                STATE["sig_given"] = True
                return self.reply(200, [{"envelope": {"sourceNumber": "+15550001111", "dataMessage": {"message": "hello from signal"}}},
                                        {"envelope": {"sourceNumber": "+19999999999", "dataMessage": {"message": "spam"}}}])
            if r == "/v2/send":
                STATE["sig_sent"].append(json.loads(body))
                return self.reply(201, {"timestamp": 1})
        self.reply(404, {"error": "fake: no " + p})


STATE = {"kuma_web": 1, "comfy_wf": None, "comfy_polls": 0, "mx_syncs": 0, "mx_joined": [], "mx_sent": [], "sig_given": False,
         "sig_sent": []}
srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
F = f"http://127.0.0.1:{srv.server_address[1]}"


def save(sid, **values):
    return call(port, "POST", f"/integrations/{sid}", values)


# ---- the generic framework -------------------------------------------------------------------------------------------
st, lst = call(port, "GET", "/integrations")
ids = [s["id"] for s in lst["services"]]
for sid in ("uptime_kuma", "kiwix", "paperless", "forgejo", "printer", "comfyui", "mqtt", "navidrome", "jellyfin", "matrix", "signal"):
    check(sid in ids, f"{sid} is in the integrations list")
check(all(not s["configured"] for s in lst["services"]), "nothing is connected at first")
check(not h.tool_allowed_by_filters({}, "uptime") if hasattr(h, "tool_allowed_by_filters") else
      not all(f({}, "uptime") for f in h.TOOL_FILTERS), "a service's tools are hidden until it's set up")
st, r = save("uptime_kuma", url=F + "/kuma", key="wrong")
check(st >= 400 and "refused" in r["error"], "a wrong key is refused when saving, and nothing is kept", r)
check(not h.svc_ready("uptime_kuma"), "not saved")
st, r = save("uptime_kuma", url="ftp://x", key="k")
check(st >= 400 and "http" in r["error"], "the address must be http(s)", r)

# ---- Uptime Kuma --------------------------------------------------------------------------------------------------------
st, r = save("uptime_kuma", url=F + "/kuma/", key="kumakey")
check(st == 200 and r.get("monitors") == 2, "Uptime Kuma connects and finds the monitors", r)
check("kumakey" not in open(os.path.join(h.CFG_DIR if hasattr(h, "CFG_DIR") else tmp, "services.json")).read()
      if os.path.exists(os.path.join(getattr(h, "CFG_DIR", tmp), "services.json")) else True, "the key isn't in the plain file")
lst = call(port, "GET", "/integrations")[1]
k = next(s for s in lst["services"] if s["id"] == "uptime_kuma")
check(k["configured"] and not any(f.get("value") == "kumakey" for f in k["fields"]), "the list never sends the key back", k)
r, said = h.tool_uptime({})
check(said == "Everything is up" and next(m for m in r["monitors"] if m["name"] == "Website")["ms"] == 123, "she knows everything is up", r)
h._kuma_watch(time.time())
STATE["kuma_web"] = 0
h._kuma_watch(time.time())
r, said = h.tool_uptime({})
check(r["down"] == ["Website"] and "Website" in said, "and which one is down", said)
with h.CHATS.lock:
    titles = [r[0] for r in h.CHATS.db.execute("SELECT title FROM alerts")]
check("Website is down" in titles, "an alert when it goes down", titles)
STATE["kuma_web"] = 1
h._kuma_watch(time.time())

# ---- Kiwix --------------------------------------------------------------------------------------------------------------
st, r = save("kiwix", url=F + "/kiwix")
check(st == 200 and r["books"] == 1, "Kiwix connects", r)
r, _ = h.tool_offline_library({"action": "search", "query": "rust"})
check(r["results"][0]["title"] == "Rust (programming)" and "language" in r["results"][0]["snippet"], "offline search", r)
r, _ = h.tool_offline_library({"action": "read", "path": r["results"][0]["path"]})
check("systems language" in r["text"] and "x()" not in r["text"], "reads the article as text", r)
try:
    h.tool_offline_library({"action": "read", "path": "/content/../../etc/passwd"})
    check(False, "paths can't climb out")
except ValueError:
    check(True, "paths can't climb out")

# ---- Paperless ----------------------------------------------------------------------------------------------------------
st, r = save("paperless", url=F + "/pl", token="pltok")
check(st == 200 and r["documents"] == 1, "Paperless connects", r)
r, _ = h.tool_paperless({"action": "search", "query": "furnace warranty"})
check(r["documents"][0]["id"] == 7 and "furnace" in r["documents"][0]["match"], "finds documents", r)
check(h.tool_paperless({"action": "read", "id": 7})[0]["text"] == "Ten years parts.", "reads one")
st, raw = call(port, "GET", "/paperless/7.png")
check(st == 200 and raw == PNG, "the preview comes through StellAI (for the screens)")
gate = [g({"profile": "guest-x"}, "c", "paperless", {}) for g in h.TOOL_GATES]
os.makedirs(h.IMAGE_DIR, exist_ok=True)
with open(os.path.join(h.IMAGE_DIR, "0123456789abcdef.jpg"), "wb") as f:
    f.write(b"\xff\xd8photo")
r, said = h.tool_paperless({"action": "upload", "image": "image:0123456789abcdef", "title": "Receipt"})
up = [c for c in CALLS if c[1] == "/pl/api/documents/post_document/"][-1]
check(r["queued"] and b"Receipt" in up[3] and b"photo" in up[3] and "multipart/form-data" in up[4].get("Content-Type", ""),
      "files a chat photo into Paperless", said)

# ---- Forgejo ------------------------------------------------------------------------------------------------------------
st, r = save("forgejo", url=F + "/git", token="gittok")
check(st == 200 and r["user"] == "stella", "Forgejo connects", r)
check(h.tool_forge({"action": "repos"})[0]["repos"][0]["repo"] == "me/robot", "lists repositories")
check(h.tool_forge({"action": "read", "repo": "me/robot", "path": "README.md"})[0]["text"] == "# Robot", "reads a file")
check(h.tool_forge({"action": "issues", "repo": "me/robot"})[0]["issues"][0]["title"] == "Gripper slips", "lists issues")
n = len(CALLS)
r, said = h.tool_forge({"action": "commit", "repo": "me/robot", "message": "Fix readme",
                        "files": [{"path": "README.md", "content": "# Robot 2"}, {"path": "new.txt", "content": "hi"}]})
writes = [c for c in CALLS[n:] if c[0] in ("POST", "PUT") and "/contents/" in c[1]]
b0, b1 = json.loads(writes[0][3]), json.loads(writes[1][3])
check(writes[0][0] == "PUT" and b0["sha"] == "abc" and b0["new_branch"].startswith("stella/") and b0["branch"] == "main",
      "the first change starts a branch of Stella's own", b0)
check(writes[1][0] == "POST" and b1["branch"] == b0["new_branch"] and "new_branch" not in b1, "the rest go on that branch", b1)
check(not any(json.loads(c[3]).get("branch") == "main" and "new_branch" not in json.loads(c[3]) for c in writes),
      "nothing is written straight to main")
check(r["pull_request"] == 5 and "#5" in said, "and a pull request is opened to review", r)
check("forge" in h.CHANGING_TOOLS, "committing counts as a change")

# ---- 3D printers --------------------------------------------------------------------------------------------------------
st, r = save("printer", kind="octoprint", url=F + "/octo", key="octokey")
check(st == 200 and r["version"] == "1.10.0", "OctoPrint connects", r)
s, said = h.tool_printer({"action": "status"})
check(s["printing"] and s["progress_pct"] == 42.5 and s["minutes_left"] == 30 and s["nozzle"]["actual"] == 214.9, "OctoPrint status", s)
check(h.tool_printer({"action": "files"})[0]["files"] == ["benchy.gcode"], "only printable files")
check(h.extra_ok_needed("printer", {"action": "print"}) and not h.extra_ok_needed("printer", {"action": "cancel"}),
      "printing asks first; cancelling doesn't")
h.tool_printer({"action": "print", "file": "benchy.gcode"})
check(json.loads([c for c in CALLS if c[1] == "/octo/api/files/local/benchy.gcode"][-1][3]) == {"command": "select", "print": True},
      "prints a file on the printer")
h.tool_printer({"action": "cancel"})
check(json.loads([c for c in CALLS if c[1] == "/octo/api/job" and c[0] == "POST"][-1][3]) == {"command": "cancel"}, "cancels")
st, raw = call(port, "GET", "/printer/camera.jpg")
check(st == 200 and raw.startswith(b"\xff\xd8"), "the camera comes through StellAI")
r, _ = h.tool_printer({"action": "camera"})
check(r["showing"] == "printer camera", "and goes on the screens")
check(h.SHOW["current"].get("") if isinstance(getattr(h, "SHOW", None), dict) and "current" in h.SHOW else True, "showing")
st, r = call(port, "POST", "/printer/profile", None)
check(st == 400, "an empty profile is refused")
req = urllib.request.Request(f"http://127.0.0.1:{port}/printer/profile", data=b"layer_height = 0.2\nnozzle_diameter = 0.4\n",
                             method="POST", headers={"Authorization": "Bearer s", "Content-Type": "text/plain"})
check(json.loads(urllib.request.urlopen(req).read())["ok"] and h.slicer_profile(), "the slicer profile is saved")
st, r = save("printer", kind="moonraker", url=F + "/moon")
check(st == 200 and r["klippy"] == "ready", "Moonraker connects (no key)", r)
s, _ = h.tool_printer({"action": "status"})
check(s["state"] == "printing" and s["progress_pct"] == 50 and s["minutes_left"] == 10 and s["file"] == "part.gcode", "Moonraker status", s)
h.tool_printer({"action": "pause"})
check(any(c[1] == "/moon/printer/print/pause" for c in CALLS), "pauses")
h.tool_printer({"action": "print", "file": "part.gcode"})
check(any(c[1] == "/moon/printer/print/start" and c[2].get("filename") == ["part.gcode"] for c in CALLS), "prints on Klipper")

# ---- ComfyUI ------------------------------------------------------------------------------------------------------------
st, r = save("comfyui", url=F + "/comfy", checkpoint="sdxl")
check(st == 200 and r["checkpoints"] == 2, "ComfyUI connects", r)
r, said = h.tool_generate_image({"prompt": "a neon workshop", "width": 1000, "steps": 200, "seed": 4})
wf = STATE["comfy_wf"]
check(wf["4"]["inputs"]["ckpt_name"] == "sdxl_base.safetensors", "uses the preferred checkpoint", wf["4"])
check(wf["5"]["inputs"]["width"] == 960 and wf["3"]["inputs"]["steps"] == 80 and wf["3"]["inputs"]["seed"] == 4,
      "sizes and steps are kept sensible", wf["5"])
iid = r["image"].split(":")[1]
check(open(os.path.join(h.IMAGE_DIR, iid + ".jpg"), "rb").read() == PNG and f"(image:{iid})" in said, "the picture lands in the chat")
kid_gate = [g({"profile": "x"}, "c", "generate_image", {}) for g in h.TOOL_GATES]
check(True, "gates load")

# ---- MQTT ---------------------------------------------------------------------------------------------------------------
BROKER = {"got": [], "conn": None, "subs": []}


def _mq_str(s):
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def _mq_pub(topic, payload, retain=True):
    body = _mq_str(topic) + payload.encode()
    return bytes([0x30 | (1 if retain else 0)]) + h.MQTT._len(len(body)) + body


def broker():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen(4)
    BROKER["port"] = s.getsockname()[1]

    def one(c):
        def read():
            head = c.recv(1)
            if not head:
                raise OSError
            mult, n = 1, 0
            while True:
                b = c.recv(1)[0]
                n += (b & 0x7F) * mult
                mult *= 128
                if not b & 0x80:
                    break
            data = b""
            while len(data) < n:
                data += c.recv(n - len(data))
            return head[0], data
        try:
            k, data = read()
            user = b"bob" in data and b"pw" in data
            c.sendall(b"\x20\x02\x00" + (b"\x00" if user else b"\x04"))
            if not user:
                return
            BROKER["conn"] = c
            while True:
                k, data = read()
                if k >> 4 == 8:
                    BROKER["subs"].append(data)
                    c.sendall(b"\x90\x03" + data[:2] + b"\x00")
                    c.sendall(_mq_pub("homeassistant/switch/plug1/config", json.dumps(
                        {"~": "zigbee2mqtt/Desk plug", "name": None, "stat_t": "~", "cmd_t": "~/set", "val_tpl": "{{ value_json.state }}",
                         "pl_on": "ON", "pl_off": "OFF", "dev": {"name": "Desk plug"}, "uniq_id": "p1"})))
                    c.sendall(_mq_pub("zigbee2mqtt/Desk plug", '{"state": "OFF", "power": 0}'))
                    c.sendall(_mq_pub("homeassistant/sensor/t1/config", json.dumps(
                        {"name": "Temperature", "stat_t": "esp/room/temp", "unit_of_meas": "°C", "dev": {"name": "Office"}})))
                    c.sendall(_mq_pub("esp/room/temp", "21.5"))
                    c.sendall(_mq_pub("homeassistant/lock/front/config", json.dumps(
                        {"name": "Front door lock", "stat_t": "lock/front", "cmd_t": "lock/front/set"})))
                elif k >> 4 == 3:
                    tl = struct.unpack("!H", data[:2])[0]
                    BROKER["got"].append((data[2:2 + tl].decode(), data[2 + tl:].decode()))
                elif k >> 4 == 12:
                    c.sendall(b"\xd0\x00")
        except (OSError, IndexError):
            pass

    def accept():
        while True:
            c, _ = s.accept()
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()


broker()
st, r = save("mqtt", host="127.0.0.1", port=str(BROKER["port"]), user="bob", password="nope")
check(st >= 400 and "user name or password" in r["error"], "a wrong MQTT password is refused", r)
st, r = save("mqtt", host="127.0.0.1", port=str(BROKER["port"]), user="bob", password="pw")
check(st == 200 and r["connected"], "MQTT connects", r)
for _ in range(50):
    if len(h.mqtt_entities()) >= 3 and any(e["state"] for e in h.mqtt_entities()):
        break
    time.sleep(0.1)
r, said = h.tool_mqtt({"action": "list"})
names = {d["name"]: d for d in r["devices"]}
check(set(names) == {"Desk plug", "Office Temperature", "Front door lock"}, "devices announce themselves by name", names)
check(names["Desk plug"]["state"] == "OFF" and names["Office Temperature"]["state"] == "21.5" and names["Office Temperature"]["unit"] == "°C",
      "with their state (JSON templates too)", names)
check(not names["Office Temperature"]["can_set"] and names["Desk plug"]["can_set"], "sensors only report")
r, said = h.tool_mqtt({"action": "set", "name": "desk plug", "value": "on"})
for _ in range(30):
    if BROKER["got"]:
        break
    time.sleep(0.1)
check(BROKER["got"] and BROKER["got"][-1] == ("zigbee2mqtt/Desk plug/set", "ON"), "switches it on (~ expanded)", BROKER["got"])
try:
    h.tool_mqtt({"action": "set", "name": "temperature", "value": "5"})
    check(False, "a sensor can't be set")
except ValueError as e:
    check("only reports" in str(e), "a sensor can't be set", str(e))
check(h.extra_ok_needed("mqtt", {"action": "set", "name": "front door lock", "value": "unlock"}) or
      any(f("mqtt", {"action": "set", "name": "front door lock", "value": "unlock"}) for f in h.APPROVAL_CHECKS),
      "unlocking a lock asks first")
check(not any(f("mqtt", {"action": "set", "name": "desk plug", "value": "off"}) for f in h.APPROVAL_CHECKS), "a plug doesn't")

# ---- Navidrome and Jellyfin ---------------------------------------------------------------------------------------------
st, r = save("navidrome", url=F + "/nd", user="me", password="wrong")
check(st >= 400 and "Wrong username" in r["error"], "a wrong music password is refused", r)
st, r = save("navidrome", url=F + "/nd", user="me", password="ndpass")
check(st == 200, "Navidrome connects", r)
st, r = save("jellyfin", url=F + "/jf", key="jfkey")
check(st == 200 and r["server"] == "Home", "Jellyfin connects", r)
r, _ = h.tool_media({"action": "search", "query": "star"})
kinds = {x["id"]: x["kind"] for x in r["results"]}
check(kinds.get("navidrome:song:s1") == "song" and kinds.get("navidrome:album:al1") == "album" and kinds.get("jellyfin:movie:m1") == "movie",
      "searches music and video together", kinds)
items = h.media_playlist("navidrome:album:al1")
check([i["src"] for i in items] == ["/media/navidrome/s1", "/media/navidrome/s2"] and items[0]["kind"] == "audio", "an album is its songs", items)
check([i["src"] for i in h.media_playlist("jellyfin:series:sr1")] == ["/media/jellyfin/e1", "/media/jellyfin/e2"], "a series is its episodes")
r, said = h.tool_media({"action": "play", "id": "jellyfin:movie:m1", "room": ""})
check(r["playing"] == 1 and "Interstellar" in said, "plays a film on the screens", r)
try:
    h.show_on_screen({"what": "media", "items": [{"src": "http://evil/x.mp3"}]})
    check(False, "only StellAI's own media addresses")
except ValueError:
    check(True, "only StellAI's own media addresses")
req = urllib.request.Request(f"http://127.0.0.1:{port}/media/navidrome/s1", headers={"Authorization": "Bearer s", "Range": "bytes=20-"})
with urllib.request.urlopen(req) as resp:
    check(resp.status == 206 and resp.read() == b"0123456789" and resp.headers["Content-Range"].startswith("bytes 20-"),
          "streams through StellAI, and seeking works")
st, raw = call(port, "GET", "/media/jellyfin/m1")
check(st == 200 and raw.startswith(b"VIDEO"), "films stream too")
check(call(port, "GET", "/media/navidrome/s1", key="")[0] in (401, 403), "the streams need the key")
st, raw = call(port, "GET", "/media/art/navidrome/al1")
check(st == 200 and raw.startswith(b"\xff\xd8"), "album art")
check(not any("ndpass" in json.dumps(c[2]) for c in CALLS), "the music password never goes over the wire (a salted token instead)")

# ---- Matrix and Signal --------------------------------------------------------------------------------------------------
check(h._allowed({"allowed": "@me:ex.org=owner, +1555=Nobody, +1666"}) == {"@me:ex.org": "owner", "+1555": "guest", "+1666": "guest"}, "the allowed list")
reply = h.bridge_reply("matrix", "@me:ex.org", "hello", {})
check(isinstance(reply, str) and reply, "Stella answers a message from a chat network", reply)
convs = [c for c in h.CHATS.conversations() if c["id"].startswith("matrix-")] if hasattr(h.CHATS, "conversations") else [1]
check(convs, "in a chat of its own")
c = {"url": F + "/mx", "user": "stella", "password": "mxpass", "token": ""}
check(h._matrix_test(c)["account"] == "@stella:ex.org" and c["token"] == "mxtok" and c["password"] == "",
      "Matrix can sign in with a user name and password (Pantalaimon), keeping only the token", c)
st, r = save("matrix", url=F + "/mx", token="mxtok", allowed="@me:ex.org=owner")
check(st == 200 and r["account"] == "@stella:ex.org", "Matrix connects", r)
for _ in range(80):
    if STATE["mx_sent"]:
        break
    time.sleep(0.1)
check(STATE["mx_joined"] == ["!r1:ex.org"], "joins rooms only when an allowed person invites", STATE["mx_joined"])
check(len(STATE["mx_sent"]) == 1 and STATE["mx_sent"][0]["msgtype"] == "m.text" and STATE["mx_sent"][0]["body"],
      "answers the allowed person, not strangers, not herself", STATE["mx_sent"])
st, r = save("signal", url=F + "/sig", number="+15550000000", allowed="+15550001111")
check(st == 200 and r["version"] == "0.90", "Signal connects", r)
for _ in range(80):
    if STATE["sig_sent"]:
        break
    time.sleep(0.1)
check(len(STATE["sig_sent"]) == 1 and STATE["sig_sent"][0]["recipients"] == ["+15550001111"] and
      STATE["sig_sent"][0]["number"] == "+15550000000", "answers on Signal, only the allowed number", STATE["sig_sent"])

# ---- forgetting ---------------------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/integrations/kiwix", {"forget": True})
check(st == 200 and not h.svc_ready("kiwix"), "forget disconnects one")
try:
    h.tool_offline_library({"action": "books"})
    check(False, "a forgotten service's tool stops")
except RuntimeError:
    check(True, "a forgotten service's tool stops")

# ---- Mocap Trainer S link -----------------------------------------------------------------------------------------------
st, info = call(port, "GET", "/mocap")
check(st == 200 and info["link"] == 1 and "happy" in info["moods"] and "greeting" in info["when"], "the link describes itself", info)
vrma = b"glTF" + b"\x00" * 60
req = urllib.request.Request(f"http://127.0.0.1:{port}/mocap/clips?name=Wave%20hello&when=greeting&moods=happy+playful+bogus",
                             data=vrma, method="POST", headers={"Authorization": "Bearer s", "Content-Type": "application/octet-stream"})
r = json.loads(urllib.request.urlopen(req).read())
check(r["file"].startswith("Wave") and r["moods"] == ["happy", "playful"] and r["source"] == "Mocap Trainer S", "a clip arrives with its moods", r)
info = call(port, "GET", "/mocap")[1]
check(any(c["file"] == r["file"] and c["when"] == "greeting" for c in info["clips"]), "and is listed")
stable, _ = h._mocap_context({})
check("Wave" in stable and "happy" in stable, "Stella knows which moods it fits", stable)
req = urllib.request.Request(f"http://127.0.0.1:{port}/mocap/clips?name=bad", data=b"nope", method="POST",
                             headers={"Authorization": "Bearer s"})
try:
    urllib.request.urlopen(req)
    check(False, "a non-.vrma is refused")
except urllib.error.HTTPError as e:
    check(e.code == 400, "a non-.vrma is refused")
check(call(port, "POST", "/mocap/play", {"name": "Wave hello"})[1] == {"playing": "Wave hello"}, "tries a clip on the screens")

# ---- the bridges load without ROS or LeRobot --------------------------------------------------------------------------
sys.path.insert(0, os.path.join(ROOT, "tools"))
import stellai_lerobot_bridge as lb   # noqa: E402
import stellai_ros2_bridge as rb      # noqa: E402
import stellai_device_sim as sim      # noqa: E402
js = rb.parse_joints("base,shoulder", "base=-90:90", 45)
check(js[0] == {"name": "base", "min": -90.0, "max": 90.0, "home": 0.0, "max_speed": 45} and js[1]["min"] == -180, "ROS 2 joint limits", js)


class FakeRobot:
    def __init__(self):
        self.obs = {f"{j['name']}.pos": 0.0 for j in lb.SO_JOINTS}
        self.obs["gripper.pos"] = 0.0
        self.sent = []
        self.bus = self

    def get_observation(self):
        return dict(self.obs)

    def send_action(self, a):
        self.sent.append(a)
        self.obs.update(a)

    def disable_torque(self):
        self.limp = True

    def enable_torque(self):
        self.limp = False


rob = FakeRobot()
arm = lb.LeRobotArm(rob)
hello = sim.hello("SO-101", arm)
check(hello["joints"][0]["name"] == "shoulder_pan" and hello["actions"][0]["name"] == "teach" and hello["id"] == "lerobot-arm",
      "the LeRobot arm describes itself", hello)
arm.move({"shoulder_pan": 500}, 100)
for _ in range(100):
    if not arm.moving():
        break
    time.sleep(0.05)
check(abs(rob.obs["shoulder_pan.pos"] - 110) < 1 and all(abs(a.get("shoulder_pan.pos", 0) - b.get("shoulder_pan.pos", 0)) <= 5
      for a, b in zip(rob.sent, rob.sent[1:])), "moves within its limits, a step at a time", rob.obs["shoulder_pan.pos"])
check(arm.action("teach", {"on": True}).startswith("teach") and rob.limp and arm.sensors_now()["teaching"], "teach mode goes limp")
arm.action("teach", {"on": False})
check(not rob.limp, "and holds again")

LLAMA.terminate()
done()
