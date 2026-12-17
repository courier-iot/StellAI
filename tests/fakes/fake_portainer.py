"""A stand-in Portainer with a Docker behind it, for tests/test_programs.py: stacks, containers, volumes (real folders),
archives, and stand-in Mealie and Homebox programs that really answer on their ports. They follow the programs' own
source (Portainer 2.45, Mealie 3.33, Homebox 0.27): first sign-ins, tokens, sign-up, data kept in the volume.
tests/e2e/programs.py does the same with the real ones."""
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Quiet(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


class Base(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def any(self):
        u = urllib.parse.urlparse(self.path)
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.route(self.command, u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}, raw)
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = any


def program(kind, version, folder, env):
    """The handler for one running stand-in program; its data is <folder>/db.json, like a database in the volume."""
    db = os.path.join(folder, "db.json")

    def load():
        return json.load(open(db)) if os.path.exists(db) else None

    def save(d):
        json.dump(d, open(db, "w"))
    if load() is None:
        save({"mealie": {"user": "changeme@example.com", "password": "MyPassword", "tokens": [], "lists": [], "version": version},
              "homebox": {"users": {}, "keys": [], "things": {}, "version": version}}[kind])
    d = load()
    if tuple(map(int, d["version"].split("."))) > tuple(map(int, version.split("."))):
        return None                       # an old version can't read a newer database
    d["version"] = version
    save(d)

    class Mealie(Base):
        def route(self, m, p, q, raw):
            d, auth = load(), (self.headers.get("Authorization") or "").replace("Bearer ", "")
            if p == "/api/app/about":
                return self.reply(200, {"version": "v" + version, "allowSignup": False})
            if p == "/api/auth/token":
                f = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                if f.get("username") != d["user"] or f.get("password") != d["password"]:
                    return self.reply(401, {})
                return self.reply(200, {"access_token": "jwt-" + d["password"]})
            if auth != "jwt-" + d["password"] and auth not in d["tokens"] and auth != d.get("was"):
                return self.reply(401, {})
            b = json.loads(raw or b"{}")
            if p == "/api/users/password":
                if b["currentPassword"] != d["password"] or len(b["newPassword"]) < 8:
                    return self.reply(400, {})
                d.update(was="jwt-" + d["password"], password=b["newPassword"])
                save(d)
                return self.reply(200, {})
            if p == "/api/users/self":
                return self.reply(200, {"id": "u1", "username": "admin", "email": d["user"], "admin": True, "group": "Home", "household": "Family", "tokens": []})
            if p == "/api/users/u1" and m == "PUT":
                if not b.get("admin") or b.get("group") != "Home":
                    return self.reply(403, {})
                d["user"] = b["email"]
                save(d)
                return self.reply(200, {})
            if p == "/api/users/api-tokens":
                d["tokens"].append("llt-" + uuid.uuid4().hex)
                save(d)
                return self.reply(201, {"token": d["tokens"][-1]})
            if p == "/api/households/shopping/lists":
                if m == "POST":
                    d["lists"].append(b["name"])
                    save(d)
                return self.reply(200, {"items": d["lists"]})
            if p == "/api/recipes":
                return self.reply(200, {"total": 0, "items": []})
            return self.reply(404, {})

    class Homebox(Base):
        def route(self, m, p, q, raw):
            d, auth, b = load(), self.headers.get("Authorization") or "", json.loads(raw or b"{}")
            p = p.replace("/api/v1", "", 1)
            if p == "/status":
                return self.reply(200, {"health": True, "allowRegistration": env["HBOX_SIGNUP"] == "true"})
            if p == "/users/register":
                if env["HBOX_SIGNUP"] != "true":
                    return self.reply(403, {})
                d["users"][b["email"]] = b["password"]
                g, i, k = "loc-garage", "type-item", "type-loc"
                d["things"] = {g: {"id": g, "name": "Garage", "parentId": None, "entityTypeId": k, "quantity": 1, "description": ""}}
                save(d)
                return self.reply(204)
            if p == "/users/login":
                return self.reply(200, {"token": "Bearer sess"}) if d["users"].get(b["username"]) == b["password"] else self.reply(401, {})
            if auth != "Bearer sess" and auth.replace("Bearer ", "") not in d["keys"]:
                return self.reply(401, {})
            if p == "/users/self/api-keys":
                d["keys"].append("hb_" + uuid.uuid4().hex)
                save(d)
                return self.reply(201, {"token": d["keys"][-1]})
            T = d["things"]

            def out(e):
                return {**e, "entityType": {"isLocation": e["entityTypeId"] == "type-loc"}, "parent": {"id": e["parentId"], "name": T[e["parentId"]]["name"]} if e["parentId"] else None}
            if p == "/entity-types":
                return self.reply(200, [{"id": "type-item", "isLocation": False}, {"id": "type-loc", "isLocation": True}])
            if p == "/entities" and m == "GET":
                rows = [out(e) for e in T.values() if q.get("q", "").lower() in e["name"].lower() and
                        ("isLocation" not in q or (q["isLocation"] == "true") == (e["entityTypeId"] == "type-loc")) and q.get("parentIds", e["parentId"]) == e["parentId"]]
                return self.reply(200, {"total": len(rows), "items": rows[:int(q["pageSize"])]})
            if p == "/entities":
                i = uuid.uuid4().hex
                T[i] = {"id": i, "name": b["name"], "parentId": b.get("parentId"), "entityTypeId": b["entityTypeId"], "quantity": b["quantity"], "description": b["description"]}
                save(d)
                return self.reply(201, out(T[i]))
            x = re.fullmatch(r"/entities/([\w-]+)(/path)?", p)
            if x and x.group(1) in T:
                e = T[x.group(1)]
                if x.group(2):
                    path = []
                    while e:
                        path.insert(0, {"id": e["id"], "name": e["name"]})
                        e = T.get(e["parentId"])
                    return self.reply(200, path)
                if m == "PATCH":
                    e["parentId"] = b["parentId"]
                    save(d)
                    return self.reply(200, out(e))
            return self.reply(404, {})
    return {"mealie": Mealie, "homebox": Homebox}[kind]


class World:
    """What this Docker has: stacks, containers, volumes."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="fake-docker-")
        self.volumes, self.stacks, self.containers, self.calls = {}, {}, {}, []
        self.started = False
        self.broken, self.missing, self.pruned = set(), set(), False            # versions that crash; images that don't exist
        self.n = 0
        self.lock = threading.RLock()

    def start(self, c):
        ver = c["Image"].rpartition(":")[2].lstrip("v")
        h = None if ver in self.broken else program(c["kind"], ver, self.volumes[c["vol"]]["path"], c["env"])
        if h is None:
            c["State"] = "restarting"
            return
        c["srv"] = Quiet(("127.0.0.1", c["port"]), h)
        threading.Thread(target=c["srv"].serve_forever, daemon=True).start()
        c["State"] = "running"

    def stop(self, c):
        if c.get("srv"):
            c["srv"].shutdown()
            c["srv"].server_close()
            c["srv"] = None
        c["State"] = "exited"

    def volume(self, name, labels=None):
        if name not in self.volumes:
            p = os.path.join(self.dir, uuid.uuid4().hex)
            os.makedirs(p)
            self.volumes[name] = {"path": p, "Labels": labels or {}}
        return self.volumes[name]

    def deploy(self, s):
        text = s["file"]
        for e in s["Env"]:
            text = text.replace("${" + e["name"] + "}", e["value"])
        image = re.search(r"image: (\S+)", text).group(1)
        s["Status"] = 3
        if image in self.missing:
            s.update(Status=4, DeploymentStatus=[{"Status": 4, "Message": f"manifest for {image} not found"}])
            return
        for k in [k for k, c in self.containers.items() if c["Labels"].get("com.docker.compose.project") == s["Name"]]:
            self.stop(self.containers[k])
            del self.containers[k]
        vol = re.search(r"\n    name: (\S+)", text).group(1)
        self.volume(vol, {"com.docker.compose.project": s["Name"]})
        cid = uuid.uuid4().hex * 2
        c = self.containers[cid] = {"Id": cid, "Image": image, "Names": ["/" + re.search(r"container_name: (\S+)", text).group(1)], "Labels": {"com.docker.compose.project": s["Name"]},
                                    "vol": vol, "kind": "mealie" if "mealie" in image else "homebox", "port": int(re.search(r'ports: \["(\d+):', text).group(1)),
                                    "env": {"HBOX_SIGNUP": "true" if 'REGISTRATION: "true"' in text else "false"}, "text": text}
        self.start(c)
        threading.Timer(0.6, lambda: s.update(Status=1)).start()      # it answers before Portainer is finished

    def serve(self, key="ptr-token-12345"):
        w = self

        class H(Base):
            def route(self, m, p, q, raw):
                p = p.replace("/api", "", 1)
                w.calls.append((m, p, q, raw[:3000]))
                if self.headers.get("X-API-Key") != key:
                    return self.reply(401, {})
                with w.lock:
                    return self.inside(m, p, q, raw)

            def inside(self, m, p, q, raw):
                if "%2f" in self.path.partition("?")[0].lower():
                    return self.reply(403, {"message": "Access denied to resource"})                     # as the real one does
                if p == "/endpoints" and m == "POST":            # the "Get started" button; until then it knows no computer
                    if b'name="EndpointCreationType"\r\n\r\n1\r\n' not in raw or b'name="Name"' not in raw:
                        return self.reply(400, {"message": "Invalid request payload"})
                    w.started = True
                if p == "/endpoints":
                    e = {"Id": 3, "Name": "mint", "Type": 1, "URL": "unix:///var/run/docker.sock"}
                    return self.reply(200, e if m == "POST" else [e] if w.started else [])
                if p == "/stacks":
                    return self.reply(200, [{"Id": k, "Name": s["Name"], "EndpointId": 3} for k, s in w.stacks.items()])
                if p == "/stacks/create/standalone/string":
                    b = json.loads(raw)
                    w.n += 1
                    s = w.stacks[w.n] = {"Id": w.n, "Name": b["Name"], "Env": b["Env"], "file": b["StackFileContent"], "Status": 3}
                    threading.Timer(0.3, lambda: w.later(s)).start()           # like Portainer 2.36+: in the background
                    return self.reply(200, {"Id": w.n})
                x = re.fullmatch(r"/stacks/(\d+)", p)
                if x:
                    s = w.stacks.get(int(x.group(1)))
                    if not s:
                        return self.reply(404, {})
                    if m == "DELETE":
                        for k in [k for k, c in w.containers.items() if c["Labels"].get("com.docker.compose.project") == s["Name"]]:
                            w.stop(w.containers[k])
                            del w.containers[k]
                        del w.stacks[s["Id"]]
                        return self.reply(204)
                    if m == "PUT":
                        if s["Status"] == 3:
                            return self.reply(409, {"message": "Unable to update stack", "details": "Stack deployment is already in progress"})
                        b = json.loads(raw)
                        s.update(Env=b["Env"], file=b["StackFileContent"], Status=3)
                        threading.Timer(0.3, lambda: w.later(s)).start()
                    return self.reply(200, {k: v for k, v in s.items() if k != "file"})
                p = p.replace("/endpoints/3/docker", "", 1)
                if p == "/info":
                    return self.reply(200, {"Name": "mint", "OSType": "linux", "Architecture": "x86_64", "MemTotal": w.mem})
                if p == "/containers/json":
                    return self.reply(200, [{"Id": c["Id"], "Image": c["Image"], "Names": c["Names"], "Labels": c["Labels"], "State": c["State"], "Status": c["State"],
                                             "Ports": [{"PublicPort": c["port"]}] if c["State"] == "running" and c["port"] else []} for c in w.containers.values()])
                if p == "/containers/create":
                    b = json.loads(raw)
                    cid = uuid.uuid4().hex * 2
                    w.containers[cid] = {"Id": cid, "Image": b["Image"], "Names": ["/" + q["name"]], "Labels": {}, "State": "created", "port": 0,
                                         "vol": b["HostConfig"]["Binds"][0].split(":")[0], "env": {}, "kind": ""}
                    return self.reply(201, {"Id": cid})
                if p.startswith("/images/"):
                    if p.endswith("/json"):
                        return self.reply(404 if w.pruned else 200, {})
                    w.pruned = False                        # Docker's progress: one JSON object per line
                    return self.reply(200, b'{"status":"Pulling"}\r\n{"status":"Done"}\r\n')
                if p == "/volumes/create":
                    b = json.loads(raw)
                    w.volume(b["Name"], b["Labels"])
                    return self.reply(201, {"Name": b["Name"]})
                x = re.fullmatch(r"/volumes/(\S+)", p)
                if x:
                    v = w.volumes.get(x.group(1))
                    if not v:
                        return self.reply(404, {})
                    if m == "DELETE":
                        if any(c["vol"] == x.group(1) for c in w.containers.values()):
                            return self.reply(409, {"message": "volume is in use"})
                        shutil.rmtree(v["path"])
                        del w.volumes[x.group(1)]
                        return self.reply(204)
                    return self.reply(200, {"Labels": v["Labels"]})
                x = re.fullmatch(r"/containers/(\w+)(/\w+)?", p)
                c = w.containers.get(x.group(1)) if x else None
                if not c:
                    return self.reply(404, {"message": "no such container"})
                what, folder = (x.group(2) or "").strip("/"), w.volumes[c["vol"]]["path"]
                if what == "archive" and m == "GET":
                    f = io.BytesIO()
                    with tarfile.open(fileobj=f, mode="w") as t:
                        t.add(folder, arcname=os.path.basename(q["path"]))
                    return self.reply(200, f.getvalue(), "application/x-tar")
                if what == "archive":
                    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
                        for i in t.getmembers():
                            if i.isfile():
                                open(os.path.join(folder, os.path.basename(i.name)), "wb").write(t.extractfile(i).read())
                    return self.reply(200)
                if what == "logs":
                    return self.reply(200, b"sqlite: no such column: flavour\n", "text/plain")
                if what == "stop":
                    w.stop(c)
                    return self.reply(204)
                if what == "start":
                    w.start(c)
                    return self.reply(204)
                if m == "DELETE":
                    w.stop(c)
                    del w.containers[c["Id"]]
                    return self.reply(204)
                return self.reply(404, {})
        self.mem = 16 * 2**30
        self.srv = Quiet(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.srv.server_address[1]}"

    def later(self, s):
        with self.lock:
            if s["Id"] in self.stacks:
                self.deploy(s)
