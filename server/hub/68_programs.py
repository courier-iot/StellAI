# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Programs she sets up for you (0.66): "set up Mealie" ----------------------------------------------------------------
# A short list of programs tested with StellAI (PROGRAM_LIST). Stella installs one through Portainer on your own Docker
# computer, gives it a sign-in of its own, connects herself, and looks after it: updates, backups, restoring, removing.
# The setup's "Programs you already run" and the cards in Settings → Integrations stay as they are, for what you have.
#
# Rules:
#   - only programs from the list, at the exact version it names; she can't install anything else, whatever she reads;
#   - installing, updating, restoring and removing always ask, with what exactly happens, also on "without asking";
#   - every update, restore and removal makes a backup first; an update that doesn't work is taken back, data included;
#   - removing keeps the data unless you say to delete it too;
#   - sign-ins are made here at random, stored encrypted and shown only in Settings, never in a chat.
# Docker itself needs the administrator of that computer once: server/programs/stellai-portainer.sh, one command from Settings.

import gzip
import shutil
import tarfile
import tempfile

PORTAINER_SETUP_SH = EMBED("stellai-portainer.sh")  # end of the Portainer setup  (build_hub.py puts stellai-portainer.sh here)
SECRET_FILES.add("programs-secrets.json")
FEATURES_DEFAULT["programs"] = True
FEATURE_LABELS["programs"] = "Installing programs when you ask"
PROGRAMS = {"lock": threading.Lock(), "codes": {}, "busy": {}}
PROGRAM_BACKUPS_KEEP = 3
PROGRAM_START_S = 900            # downloading a program can take a while on a slow line
PROGRAM_OK_WAIT = 300
PROGRAM_EMAIL = "home@stellai.local"


def _prog_tz():
    """The time zone's name for a container, like America/Edmonton."""
    try:
        with open("/etc/timezone", encoding="utf-8") as f:
            z = f.read().strip()
    except OSError:
        z = os.path.realpath("/etc/localtime").partition("zoneinfo/")[2]
    return z if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}", z or "") else "Etc/UTC"


# ---- the list ---------------------------------------------------------------------------------------------------------------
def _mealie_login(base, user, password):
    body = urllib.parse.urlencode({"username": user, "password": password}).encode()
    return (svc_http("POST", base + "/api/auth/token", form=(body, "application/x-www-form-urlencoded")) or {}).get("access_token")


def _mealie_first(base, sign):
    """Mealie starts with a sign-in everyone knows (changeme@example.com). It gets its own before anything else."""
    def api(method, path, body=None):
        return svc_http(method, base + "/api" + path, body=body, headers={"Authorization": "Bearer " + token})
    try:
        token = _mealie_login(base, sign["user"], sign["password"])           # data from before: it has its sign-in
    except RuntimeError:
        token = _mealie_login(base, "changeme@example.com", "MyPassword")
        api("PUT", "/users/password", {"currentPassword": "MyPassword", "newPassword": sign["password"]})
        me = api("GET", "/users/self")
        keep = ("id", "username", "authMethod", "admin", "group", "household", "canInvite", "canManage", "canManageHousehold", "canOrganize",
                "showAnnouncements", "lastReadAnnouncement")
        api("PUT", f"/users/{me['id']}", {**{k: me[k] for k in keep if k in me}, "email": sign["user"], "fullName": "Home", "advanced": True})
        token = _mealie_login(base, sign["user"], sign["password"])
    key = api("POST", "/users/api-tokens", {"name": "StellAI"})["token"]
    conf = {"url": base, "token": key}
    if not (_mealie_house(conf, "GET", "/shopping/lists?perPage=1") or {}).get("items"):
        _mealie_house(conf, "POST", "/shopping/lists", {"name": "Groceries"})
    return conf


def _homebox_first(base, sign):
    def login():
        return (svc_http("POST", base + "/api/v1/users/login", body={"username": sign["user"], "password": sign["password"], "stayLoggedIn": False}) or {})["token"]
    if svc_http("GET", base + "/api/v1/status").get("allowRegistration") and not sign.get("made"):
        svc_http("POST", base + "/api/v1/users/register", body={"name": "Home", "email": sign["user"], "password": sign["password"]})
    auth = {"Authorization": login()}                                        # (it comes with "Bearer " in front)
    return {"url": base, "key": svc_http("POST", base + "/api/v1/users/self/api-keys", headers=auth, body={"name": "StellAI"})["token"]}


# compose: {tz} and {port} are filled in here; ${NAMES} are the stack's own settings in Portainer (secrets).
PROGRAM_LIST = {
    "mealie": {
        "label": "Mealie", "about": "Recipes, the meal plan and the shopping list", "version": "3.33.0",
        "image": "ghcr.io/mealie-recipes/mealie:v{version}", "port": 9925, "memory_mb": 1000, "data": "/app/data",
        "health": ("/api/app/about", "version"), "service": "mealie", "first": _mealie_first,
        "try": "“Save this recipe: https://…”, “what's for dinner?”, “show the chili recipe in the kitchen”.",
        "compose": """services:
  mealie:
    image: {image}
    container_name: stella-mealie
    restart: unless-stopped
    ports: ["{port}:9000"]
    mem_limit: 1000m
    environment:
      ALLOW_SIGNUP: "false"
      TZ: {tz}
      BASE_URL: {url}
    volumes: ["data:/app/data"]
volumes:
  data:
    name: stella-mealie-data
"""},
    "homebox": {
        "label": "Homebox", "about": "Where things are: tools, boxes, shelves, papers", "version": "0.27.1",
        "image": "ghcr.io/sysadminsmedia/homebox:{version}", "port": 3100, "memory_mb": 300, "data": "/data",
        "health": ("/api/v1/status", "health"), "service": "homebox", "first": _homebox_first,
        "secrets": {"HBOX_PEPPER": 32}, "env": {"HBOX_SIGNUP": "true"}, "after": {"HBOX_SIGNUP": "false"},      # sign-up closes once yours is made
        "try": "“The soldering iron is in the garage”, then “where's the soldering iron?”",
        "compose": """services:
  homebox:
    image: {image}
    container_name: stella-homebox
    restart: unless-stopped
    ports: ["{port}:7745"]
    mem_limit: 512m
    environment:
      TZ: {tz}
      HBOX_OPTIONS_ALLOW_REGISTRATION: "${HBOX_SIGNUP}"
      HBOX_OPTIONS_ALLOW_ANALYTICS: "false"
      HBOX_AUTH_API_KEY_PEPPER: "${HBOX_PEPPER}"
    volumes: ["data:/data"]
volumes:
  data:
    name: stella-homebox-data
"""},
}


def _prog_image(p, version=None):
    return p["image"].format(version=version or p["version"])


def _prog_compose(p, version, port, url):
    out = p["compose"]
    for k, v in (("image", _prog_image(p, version)), ("port", str(port)), ("tz", _prog_tz()), ("url", url)):
        out = out.replace("{" + k + "}", v)           # (not str.format: compose has its own braces)
    return out


def programs_state():
    d = _read_json("programs.json", {})
    return d if isinstance(d, dict) else {}


def _prog_save(pid, rec):
    with PROGRAMS["lock"]:
        d = programs_state()
        if rec is None:
            d.pop(pid, None)
        else:
            d[pid] = rec
        _write_json("programs.json", d)


def _prog_sign(pid, **change):
    """The program's sign-in and secrets. change: saved before they're used, so a crash can't lose them."""
    with PROGRAMS["lock"]:
        d = _read_json("programs-secrets.json", {})
        if change:
            d[pid] = {**(d.get(pid) or {}), **change}
            _write_json("programs-secrets.json", d, private=True)
        return dict(d.get(pid) or {})


def _prog_ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


# ---- Portainer --------------------------------------------------------------------------------------------------------------------
def _prog_portainer():
    if not svc_configured("docker"):
        raise RuntimeError("Docker isn't connected yet. It takes one command on the Linux computer the programs should run on: web chat → "
                           "Settings → Integrations → Programs Stella can set up → Set up Docker")
    c = svc_need("docker")
    if c.get("kind") == "Docker API":
        raise RuntimeError("installing programs needs Portainer (Settings → Integrations → Docker), not Docker's own API")
    return c


def _ptr(c, method, path, body=None, timeout=60):
    return svc_http(method, c["url"] + "/api" + path, body=body, headers={"X-API-Key": c.get("key", "")}, timeout=timeout, cert=c.get("cert", ""))


def _ptr_stream(c, method, path, src=None, dest=None):
    """A whole folder out of a container (to dest) or into one (from src), without holding it in memory."""
    import ssl as _s
    ctx = None
    if c.get("cert"):
        ctx = _s.create_default_context(cadata=c["cert"])
        ctx.check_hostname = False
        ctx.verify_flags = (ctx.verify_flags | _s.VERIFY_X509_PARTIAL_CHAIN) & ~getattr(_s, "VERIFY_X509_STRICT", 0)
    h = {"X-API-Key": c.get("key", ""), "User-Agent": "StellAI"}
    if src is not None:
        h.update({"Content-Type": "application/x-tar", "Content-Length": str(os.fstat(src.fileno()).st_size)})
    req = urllib.request.Request(c["url"] + "/api" + path, data=src, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600, context=ctx) as r:
            if dest is not None:
                shutil.copyfileobj(r, dest, 1 << 20)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Docker said {e.code} {e.read(200).decode('utf-8', 'replace')}")
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"the connection to Docker broke off ({getattr(e, 'reason', e)})")


def _prog_hosts(c, make=True):
    """The Docker computers Portainer knows, each with the address its programs can be reached at."""
    out = []
    known = _ptr(c, "GET", "/endpoints") or []
    if not known and make:                                 # a new Portainer doesn't know its own computer until somebody clicks "Get started"
        mark = os.urandom(12).hex()
        form = "".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in
                       (("Name", "local"), ("EndpointCreationType", "1"), ("ContainerEngine", "docker"))) + f"--{mark}--\r\n"
        known = [svc_http("POST", c["url"] + "/api/endpoints", form=(form.encode(), "multipart/form-data; boundary=" + mark),
                          headers={"X-API-Key": c.get("key", "")}, timeout=60, cert=c.get("cert", ""))]
    for e in known:
        if e.get("Type") not in (1, 2, 4):
            continue
        addr = str(e.get("PublicURL") or "").split(":")[0]
        if not addr:
            u = str(e.get("URL") or "")
            addr = (urlparse(u).hostname if u.startswith("tcp://") else None) or urlparse(c["url"]).hostname
        out.append({"id": e["Id"], "name": e.get("Name") or "Docker", "addr": addr})
    return out


def _prog_seen_at(addr):
    """The address to open in a browser: 127.0.0.1 only works on the server itself."""
    if addr in ("127.0.0.1", "localhost", "::1"):
        net_ip = _homelab_ip()
        return net_ip or addr
    return addr


def _homelab_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        return ip if not ip.startswith("127.") else ""
    except OSError:
        return ""
    finally:
        s.close()


def _dk(env, path):
    return f"/endpoints/{int(env)}/docker{path}"


def _prog_containers(c, env):
    return _ptr(c, "GET", _dk(env, "/containers/json?all=1")) or []


def _prog_container(c, rec):
    return next((x for x in _prog_containers(c, rec["env"]) if (x.get("Labels") or {}).get("com.docker.compose.project") == rec["stack"]), None)


def _prog_port(c, env, addr, first):
    """The program's usual port, or the next free one."""
    used = {p.get("PublicPort") for x in _prog_containers(c, env) for p in x.get("Ports") or []}
    for port in range(first, first + 20):
        if port in used:
            continue
        try:
            socket.create_connection((addr, port), timeout=0.6).close()
        except OSError:
            return port
    raise RuntimeError(f"ports {first} to {first + 19} are all in use there")


def _prog_deploy(c, rec, compose, env_pairs):
    body = {"StackFileContent": compose, "Env": [{"name": k, "value": v} for k, v in env_pairs.items()]}
    if rec.get("stack_id"):
        _ptr(c, "PUT", f"/stacks/{rec['stack_id']}?endpointId={rec['env']}", {**body, "Prune": False, "PullImage": False, "RepullImageAndRedeploy": False},
             timeout=PROGRAM_START_S)
        return rec["stack_id"]
    r = _ptr(c, "POST", f"/stacks/create/standalone/string?endpointId={rec['env']}", {"Name": rec["stack"], **body}, timeout=PROGRAM_START_S)
    return r["Id"]


def _prog_wait(c, pid, rec, task=None, span=(0.2, 0.8), gone=""):
    """Until the right version runs and answers. Raises with the reason when it won't.
    gone: a container that's being replaced (it still answers for a moment)."""
    p, image = PROGRAM_LIST[pid], _prog_image(PROGRAM_LIST[pid], rec["version"])
    t0, unhappy = time.time(), 0
    path, field = p["health"]
    while time.time() - t0 < PROGRAM_START_S:
        if task:
            f = min(1, (time.time() - t0) / 240)
            task_check(task, span[0] + (span[1] - span[0]) * f, f"Downloading and starting {p['label']}…")
        st = _ptr(c, "GET", f"/stacks/{rec['stack_id']}") or {}
        x = _prog_container(c, rec)
        if x and (x["Id"] == gone or st.get("Status") == 3 and x.get("State") == "running"):
            x = None                                        # 3: Portainer is still deploying, and refuses the next change until it's done
        if x and x.get("Image") == image and x.get("State") == "running":
            try:
                d = svc_http("GET", rec["base"] + path, timeout=5)
                if isinstance(d, dict) and d.get(field):
                    return d
            except RuntimeError:
                pass
        if x and x.get("State") in ("restarting", "exited", "dead"):
            unhappy += 1
            if unhappy >= 8:                                # about 25 s: it isn't just starting
                raise RuntimeError(f"{p['label']} keeps stopping. Its log ends with: {_prog_log(rec, x)}")
        else:
            unhappy = 0
        if st.get("Status") == 4:                           # Portainer 2.36+: deploying failed
            why = next((str(s.get("Message") or s.get("message")) for s in reversed(st.get("DeploymentStatus") or []) if s.get("Message") or s.get("message")), "")
            raise RuntimeError("Docker couldn't start it: " + (why[:300] or "look at the stack in Portainer"))
        time.sleep(3)
    raise RuntimeError(f"{p['label']} didn't answer within {PROGRAM_START_S // 60} minutes")


def _prog_log(rec, x):
    try:
        return docker_logs({"_id": x["Id"], "_env": rec["env"]}, 12)[-500:].strip() or "(empty)"
    except RuntimeError as e:
        return str(e)


# ---- backups ---------------------------------------------------------------------------------------------------------------------------
def _prog_dir():
    d = os.path.join(MOVE["base"] or ".", "program-backups")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def program_backups(pid):
    """Newest first. The name says the program, its version and when."""
    rx = re.compile(re.escape(pid) + r"_([\d.]+)_(\d{8}-\d{6})\.tar\.gz")
    out = []
    for n in os.listdir(_prog_dir()):
        m = rx.fullmatch(n)
        if m:
            out.append({"file": n, "version": m.group(1), "at": m.group(2), "mb": round(os.path.getsize(os.path.join(_prog_dir(), n)) / 2**20, 1)})
    return sorted(out, key=lambda b: b["at"], reverse=True)


def _prog_stop(c, rec, x):
    _ptr(c, "POST", _dk(rec["env"], f"/containers/{x['Id']}/stop?t=30"), timeout=90)


def _prog_backup(c, pid, rec, keep_stopped=False):
    """Stops it for a moment (a database can't be copied while it's written to), copies its data here, starts it again."""
    p, x = PROGRAM_LIST[pid], _prog_container(c, rec)
    if not x:
        raise RuntimeError(f"{p['label']}'s container is gone, so there's nothing to back up")
    ran = x.get("State") == "running"
    if ran:
        _prog_stop(c, rec, x)
    name = f"{pid}_{rec['version']}_{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    path = os.path.join(_prog_dir(), name)
    try:
        fd = os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=3) as z:
            _ptr_stream(c, "GET", _dk(rec["env"], f"/containers/{x['Id']}/archive?path=" + urllib.parse.quote(p["data"])), dest=z)
        with tarfile.open(path + ".part", "r:gz") as t:                # readable to the end, and something is in it
            if not any(m.isfile() for m in t):
                raise RuntimeError("the backup came out empty")
        os.replace(path + ".part", path)
    except (OSError, EOFError, tarfile.TarError, RuntimeError) as e:
        if os.path.exists(path + ".part"):
            os.remove(path + ".part")
        if ran:
            _ptr(c, "POST", _dk(rec["env"], f"/containers/{x['Id']}/start"))
        raise RuntimeError(f"the backup didn't work, so nothing was changed: {e}")
    if ran and not keep_stopped:
        _ptr(c, "POST", _dk(rec["env"], f"/containers/{x['Id']}/start"))
    for b in program_backups(pid)[PROGRAM_BACKUPS_KEEP:]:
        os.remove(os.path.join(_prog_dir(), b["file"]))
    return name


def _prog_volume(p):
    return re.search(r"\n    name: (\S+)", p["compose"]).group(1)


def _prog_put_back(c, pid, rec, file):
    """Puts a backup's data into a new, empty volume (files of a newer version mustn't stay between them), with the
    version it was made with. The stack and its container have to be gone."""
    p, env = PROGRAM_LIST[pid], rec["env"]
    vol = _prog_volume(p)
    labels = {}
    try:
        labels = (_ptr(c, "GET", _dk(env, f"/volumes/{vol}")) or {}).get("Labels") or {}
        _ptr(c, "DELETE", _dk(env, f"/volumes/{vol}"))
    except RuntimeError as e:
        if " said 404" not in str(e):
            raise
    _ptr(c, "POST", _dk(env, "/volumes/create"), {"Name": vol, "Labels": labels})
    made = _ptr(c, "POST", _dk(env, "/containers/create?name=stella-put-back"),
                {"Image": _prog_image(p, rec["version"]), "HostConfig": {"Binds": [f"{vol}:{p['data']}"]}})          # never started, only a way in
    try:
        with tempfile.TemporaryFile(dir=_prog_dir()) as t:
            with gzip.open(os.path.join(_prog_dir(), file), "rb") as z:
                shutil.copyfileobj(z, t, 1 << 20)
            t.flush()
            t.seek(0)
            _ptr_stream(c, "PUT", _dk(env, f"/containers/{made['Id']}/archive?path=" + urllib.parse.quote(os.path.dirname(p["data"]))), src=t)
    finally:
        _ptr(c, "DELETE", _dk(env, f"/containers/{made['Id']}?force=1"))


def _prog_pull(c, rec, image):
    """Makes sure an image is there (the put-back container needs it before the stack does)."""
    try:
        _ptr(c, "GET", _dk(rec["env"], f"/images/{urllib.parse.quote(image, safe='/:@')}/json"))
    except RuntimeError as e:
        if " said 404" not in str(e):
            raise
        name, _, tag = image.rpartition(":")
        out, _ = svc_http("POST", c["url"] + "/api" + _dk(rec["env"], "/images/create?" + urllib.parse.urlencode({"fromImage": name, "tag": tag})),
                          headers={"X-API-Key": c.get("key", "")}, timeout=PROGRAM_START_S, cert=c.get("cert", ""), raw=True)
        for line in out.splitlines():                     # one JSON object per step; a failure comes as one of them, with status 200
            if b'"error"' in line:
                raise RuntimeError("Docker couldn't download it: " + str(json.loads(line).get("error"))[:200])


def _prog_drop_stack(c, rec):
    if rec.get("stack_id"):
        try:
            for _ in range(60):                             # one that's still being deployed would come back after it's removed
                if (_ptr(c, "GET", f"/stacks/{rec['stack_id']}") or {}).get("Status") != 3:
                    break
                time.sleep(2)
            _ptr(c, "DELETE", f"/stacks/{rec['stack_id']}?endpointId={rec['env']}", timeout=180)
        except RuntimeError as e:
            if " said 404" not in str(e):
                raise
    rec["stack_id"] = None


def _prog_up(c, pid, rec, after=True):
    """Creates the stack again from the record, with the settings it had."""
    p, sign = PROGRAM_LIST[pid], _prog_sign(pid)
    env = {**(p.get("env") or {}), **((p.get("after") or {}) if after else {}), **{k: sign[k] for k in p.get("secrets") or {}}}
    rec["stack_id"] = _prog_deploy(c, rec, _prog_compose(p, rec["version"], rec["port"], rec["open"]), env)
    _prog_save(pid, rec)


# ---- install, update, restore, remove (each in the background, one at a time per program) ----------------------------------------------------
def program_plan(pid, host=""):
    """What installing would do, checked against the computer it goes on. Raises when it can't."""
    if pid not in PROGRAM_LIST:
        raise ValueError("she can set up: " + ", ".join(p["label"] for p in PROGRAM_LIST.values()) +
                         ". Anything else: install it yourself, then connect it in Settings → Integrations")
    p, c = PROGRAM_LIST[pid], _prog_portainer()
    old = programs_state().get(pid) or {}
    if old.get("installed"):
        raise ValueError(f"{p['label']} is already set up: {old['open']}")
    if svc_configured(p["service"]):
        raise ValueError(f"a {p['label']} is already connected ({svc_conf(p['service']).get('url')}). Forget it in Settings → Integrations first if you want a new one")
    hosts = _prog_hosts(c)
    h = next((x for x in hosts if x["name"].lower() == str(host).strip().lower()), None) if host else (hosts[0] if len(hosts) == 1 else None)
    if not h:
        raise ValueError("on which computer? " + ", ".join(x["name"] for x in hosts) if hosts else "Portainer has no Docker computer yet")
    if old.get("data_kept") and old.get("env") != h["id"]:
        raise ValueError(f"its data from before is on another computer ({old.get('host')}); choose that one, or delete that data first")
    info = _ptr(c, "GET", _dk(h["id"], "/info")) or {}
    if info.get("OSType", "linux") != "linux":
        raise RuntimeError("that Docker runs Windows containers; these programs need Linux ones")
    if str(info.get("Architecture")) not in ("x86_64", "amd64", "aarch64", "arm64"):
        raise RuntimeError(f"{p['label']} has no version for this kind of processor ({info.get('Architecture')})")
    mem = (info.get("MemTotal") or 0) / 2**20
    if mem and mem < p["memory_mb"] + 400:
        raise RuntimeError(f"{h['name']} has {mem:.0f} MB of memory; {p['label']} needs about {p['memory_mb']} MB free")
    if _found_is_here(h["addr"]) and not old.get("data_kept"):
        fit = found_fit(p["memory_mb"], FOUND_ADD.get(pid, (0, 1))[1], h)
        if fit["verdict"] == "no":
            raise RuntimeError(f"{p['label']} doesn't fit on {h['name']} right now: {fit['why']}")
    stack = "stella-" + pid
    half = bool(old) and not old.get("data_kept")         # a setup that was cut off (the server restarted): cleared away first
    if not half and any(str(s.get("Name")) == stack and s.get("EndpointId") == h["id"] for s in _ptr(c, "GET", "/stacks") or []) or not half and \
            any("/" + stack in (x.get("Names") or []) for x in _prog_containers(c, h["id"])):
        raise RuntimeError(f"there's already a “{stack}” on {h['name']} that I have no record of; look at it in Portainer first")
    port = _prog_port(c, h["id"], h["addr"], p["port"])
    seen = _prog_seen_at(h["addr"])
    return {"id": pid, "label": p["label"], "version": old.get("version") if old.get("data_kept") else p["version"], "image": _prog_image(p, old.get("version") if old.get("data_kept") else None),
            "env": h["id"], "host": h["name"], "stack": stack, "port": port, "base": f"http://{h['addr']}:{port}", "open": f"http://{seen}:{port}", "data_kept": bool(old.get("data_kept"))}


def program_plan_text(plan):
    p = PROGRAM_LIST[plan["id"]]
    return (f"{p['about']}\nProgram: {plan['image']} (from its makers, this exact version)\nOn: {plan['host']}, at {plan['open']} "
            f"(anyone on your network can open the page; it asks for a sign-in)\nIts data: the Docker volume {_prog_volume(p)}" +
            (" (your data from before is still there and is used again)" if plan["data_kept"] else "") +
            f"\nMemory: up to about {p['memory_mb']} MB\nThen: a sign-in of its own is made (Settings → Integrations shows it), and Stella is connected.")


def _prog_one(pid, fn):
    """Runs fn(task) unless something is already being done with this program."""
    def run(task):
        with PROGRAMS["lock"]:
            if PROGRAMS["busy"].get(pid):
                raise RuntimeError(f"still busy with {PROGRAM_LIST[pid]['label']}; try again in a moment")
            PROGRAMS["busy"][pid] = task["id"]
        try:
            return fn(task)
        finally:
            with PROGRAMS["lock"]:
                PROGRAMS["busy"].pop(pid, None)
    return run


def program_install(plan, task):
    pid = plan["id"]
    p, c = PROGRAM_LIST[pid], _prog_portainer()
    had = programs_state().get(pid) or {}
    sign = _prog_sign(pid)
    new = {}
    if not sign.get("password"):
        new = {"user": PROGRAM_EMAIL, "password": "-".join(secrets_word() for _ in range(4))}
    new.update({k: os.urandom(n).hex() for k, n in (p.get("secrets") or {}).items() if k not in sign})
    if new:
        _prog_sign(pid, **new)
    rec = {k: plan[k] for k in ("env", "host", "stack", "port", "base", "open", "version")} | {"installed": False, "at": _now_ms(), "stack_id": None}
    fresh = not plan["data_kept"]
    try:
        task_check(task, 0.05, f"Creating {p['label']} on {plan['host']}…")
        if had and fresh:                               # what a cut-off setup left
            _prog_drop_stack(c, dict(had))
            try:
                _ptr(c, "DELETE", _dk(rec["env"], f"/volumes/{_prog_volume(p)}"))
            except RuntimeError as e:
                if " said 404" not in str(e):
                    raise
            had = {}
        _prog_up(c, pid, rec, after=not fresh)
        _prog_wait(c, pid, rec, task)
        task_check(task, 0.85, "Making its sign-in and connecting…")
        conf = p["first"](rec["base"], {**_prog_sign(pid), "made": bool(_prog_sign(pid).get("made"))})
        _prog_sign(pid, made=True)
        if p.get("after") and fresh:
            first = (_prog_container(c, rec) or {}).get("Id", "")
            _prog_up(c, pid, rec)                       # the settings for after the first start (no more sign-ups)
            _prog_wait(c, pid, rec, gone=first)
        svc_save(p["service"], conf)
    except Exception:
        try:                                            # leave nothing half-made behind; data from before stays
            _prog_drop_stack(c, rec)
            if fresh:
                _ptr(c, "DELETE", _dk(rec["env"], f"/volumes/{_prog_volume(p)}"))
        except RuntimeError as e:
            log(f"cleaning up {pid}: {e}")
        _prog_save(pid, had or None)
        if fresh:
            with PROGRAMS["lock"]:
                d = _read_json("programs-secrets.json", {})
                d.pop(pid, None)
                _write_json("programs-secrets.json", d, private=True)
        raise
    rec["installed"] = True
    _prog_save(pid, rec)
    timeline_add("programs", f"Set up {p['label']} on {plan['host']}", plan["image"])
    return {"program": p["label"], "open": rec["open"], "connected": True}, \
        f"{p['label']} is ready at {rec['open']} and connected. Its sign-in is in Settings → Integrations. Try: {p['try']}"


def secrets_word():
    import secrets as _s
    return "".join(_s.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5))


def _prog_have(pid):
    rec = programs_state().get(pid)
    if not rec or not rec.get("installed"):
        raise ValueError(f"{(PROGRAM_LIST.get(pid) or {}).get('label') or pid} isn't one of the programs Stella set up")
    return dict(rec)


def _prog_swap(c, pid, rec, version, file):
    """Runs `version` with the data of a backup."""
    rec["version"] = version
    _prog_pull(c, rec, _prog_image(PROGRAM_LIST[pid], version))
    _prog_drop_stack(c, rec)
    _prog_put_back(c, pid, rec, file)
    _prog_up(c, pid, rec)
    _prog_wait(c, pid, rec)


def program_update(pid, task):
    p, c, rec = PROGRAM_LIST[pid], _prog_portainer(), _prog_have(pid)
    old = rec["version"]
    if _prog_ver(p["version"]) <= _prog_ver(old):
        return {"version": old}, f"{p['label']} {old} is the newest version tested with StellAI"
    task_check(task, 0.05, "Backing up first…")
    file = _prog_backup(c, pid, rec)
    try:
        rec["version"] = p["version"]
        _prog_up(c, pid, rec)
        _prog_wait(c, pid, rec, task)
        SERVICES[p["service"]]["test"](svc_conf(p["service"]))
    except TaskCancelled:
        _prog_swap(c, pid, rec, old, file)
        raise
    except Exception as e:
        task["status"] = "It didn't work; putting the old version back…"
        try:
            _prog_swap(c, pid, rec, old, file)
        except RuntimeError as e2:
            raise RuntimeError(f"the update failed ({e}), and putting {old} back failed too ({e2}). Your data is safe in the backup {file}")
        raise RuntimeError(f"version {p['version']} didn't work here, so {old} is back with your data: {e}")
    timeline_add("programs", f"Updated {p['label']} {old} → {p['version']}", f"backup: {file}")
    return {"from": old, "to": p["version"], "backup": file}, f"{p['label']} is {p['version']} now (it was {old}); a backup from before is kept"


def program_restore(pid, file, task):
    p, c, rec = PROGRAM_LIST[pid], _prog_portainer(), _prog_have(pid)
    all_ = program_backups(pid)
    b = next((x for x in all_ if x["file"] == file), None) if file else (all_[0] if all_ else None)
    if not b:
        raise ValueError("there's no such backup")
    hold = os.path.join(_prog_dir(), b["file"])
    task_check(task, 0.1, "Backing up how it is now…")
    safe = hold + ".restoring"
    os.link(hold, safe) if hasattr(os, "link") and os.name != "nt" else shutil.copy2(hold, safe)        # the backup below may push this one out
    now_version = rec["version"]
    try:
        now_file = _prog_backup(c, pid, rec)
        task_check(task, 0.4, "Putting the backup back…")
        try:
            _prog_swap(c, pid, rec, b["version"], os.path.basename(safe))
        except RuntimeError as e:
            _prog_swap(c, pid, rec, now_version, now_file)
            raise RuntimeError(f"that backup didn't work, so it's as it was: {e}")
    finally:
        os.remove(safe)
    timeline_add("programs", f"Restored {p['label']}", b["file"])
    return {"restored": b["file"], "backup_of_before": now_file}, f"{p['label']} is back to {b['at'][:8]} {b['at'][9:11]}:{b['at'][11:13]}; how it was just now is kept as a backup"


def program_remove(pid, delete_data, task):
    p, c, rec = PROGRAM_LIST[pid], _prog_portainer(), _prog_have(pid)
    task_check(task, 0.1, "Backing up first…")
    file = ""
    if _prog_container(c, rec):
        file = _prog_backup(c, pid, rec)
    task_check(task, 0.6, f"Removing {p['label']}…")
    _prog_drop_stack(c, rec)
    if delete_data:
        _ptr(c, "DELETE", _dk(rec["env"], f"/volumes/{_prog_volume(p)}"))
    if svc_conf(p["service"]).get("url") == rec["base"]:
        svc_forget(p["service"])
    if delete_data:
        _prog_save(pid, None)
    else:
        _prog_save(pid, {**rec, "installed": False, "data_kept": True})
    timeline_add("programs", f"Removed {p['label']} from {rec['host']}", ("its data too; " if delete_data else "its data is kept; ") + f"backup: {file or 'none'}")
    return {"removed": p["label"], "data_deleted": delete_data, "backup": file}, \
        f"{p['label']} is removed" + (", with its data" if delete_data else "; its data is kept for when you set it up again") + (". A last backup is on Stella's server" if file else "")


def programs_list():
    st = programs_state()
    out = []
    for pid, p in PROGRAM_LIST.items():
        r = st.get(pid) or {}
        out.append({"id": pid, "label": p["label"], "about": p["about"], "tested_version": p["version"], "installed": bool(r.get("installed")),
                    "version": r.get("version", ""), "host": r.get("host", ""), "open": r.get("open", "") if r.get("installed") else "", "data_kept": bool(r.get("data_kept")),
                    "update": bool(r.get("installed")) and _prog_ver(p["version"]) > _prog_ver(r["version"]), "busy": bool(PROGRAMS["busy"].get(pid)),
                    "connected_elsewhere": not r.get("installed") and svc_configured(p["service"]), "backups": program_backups(pid)})
    return out


# ---- her tool -----------------------------------------------------------------------------------------------------------------------------
def _prog_ask(title, detail, conv):
    wait = APPROVAL_WAIT_UNATTENDED if current_reply_data().get("unattended") else PROGRAM_OK_WAIT
    aid = approval_request("programs", title, detail, conv_id=conv, risk="high", wait=wait)
    ok = approval_wait(aid, wait)
    if not ok:
        raise RuntimeError("the user said no; don't try it another way" if ok is False else "the user didn't answer in time, so nothing was done")


def _prog_find(want):
    w = re.sub(r"[^a-z0-9]", "", str(want or "").lower())
    hit = next((pid for pid, p in PROGRAM_LIST.items() if pid in w or (len(w) > 3 and pid.startswith(w))), None)
    if not hit:
        raise ValueError(("which program? " if not w else f"“{want}” isn't on the tested list. ") + "She can set up: " +
                         ", ".join(f"{p['label']} ({p['about'].lower()})" for p in PROGRAM_LIST.values()) +
                         ". Anything else the user installs themselves and connects in Settings → Integrations")
    return hit


def tool_home_programs(args):
    conv = str(args.get("conversation_id") or "")
    action = str(args.get("action") or "list").lower()
    if action == "list":
        rows = [{k: r[k] for k in ("label", "about", "installed", "version", "host", "open", "update", "data_kept")} | {"backups": len(r["backups"])} for r in programs_list()]
        return {"programs": rows, "docker_connected": svc_configured("docker")}, ", ".join(r["label"] + (" (set up)" if r["installed"] else "") for r in rows)
    if action not in ("install", "update", "backup", "restore", "remove"):
        raise ValueError("action: list, install, update, backup, restore, remove")
    pid = _prog_find(args.get("program"))
    p = PROGRAM_LIST[pid]
    _prog_portainer()
    svc_may_change("docker")
    if action == "install":
        plan = program_plan(pid, args.get("computer") or "")
        _prog_ask(f"Set up {p['label']} on {plan['host']}?", program_plan_text(plan), conv)
        t = task_start(f"Setting up {p['label']}", _prog_one(pid, lambda task: program_install(plan, task)), conv, kind="programs")
    else:
        rec = _prog_have(pid)
        if action == "update":
            if _prog_ver(p["version"]) <= _prog_ver(rec["version"]):
                return {"version": rec["version"]}, f"{p['label']} {rec['version']} is the newest version tested with StellAI"
            _prog_ask(f"Update {p['label']} {rec['version']} → {p['version']}?", "A backup is made first. If the new version doesn't work, the old one comes back with your data.", conv)
            fn = lambda task: program_update(pid, task)   # noqa: E731
        elif action == "restore":
            b = program_backups(pid)
            if not b:
                raise ValueError("there are no backups yet")
            _prog_ask(f"Put {p['label']} back to its newest backup?", f"From {b[0]['at'][:8]} {b[0]['at'][9:11]}:{b[0]['at'][11:13]}. What changed since then is gone from it, but kept as "
                                                                      "a backup. Older backups: Settings → Integrations.", conv)
            fn = lambda task: program_restore(pid, b[0]["file"], task)   # noqa: E731
        elif action == "remove":
            gone = str(args.get("data") or "keep").lower() == "delete"
            _prog_ask(f"Remove {p['label']} from {rec['host']}" + (" and delete its data?" if gone else "?"), "A last backup is made on Stella's server first. " +
                      ("Its data is deleted there." if gone else "Its data stays there, for when you set it up again."), conv)
            fn = lambda task: program_remove(pid, gone, task)   # noqa: E731
        else:
            def fn(task):
                f = _prog_backup(_prog_portainer(), pid, _prog_have(pid))
                return {"backup": f}, f"{p['label']} is backed up"
        t = task_start({"update": "Updating ", "restore": "Restoring ", "remove": "Removing ", "backup": "Backing up "}[action] + p["label"], _prog_one(pid, fn), conv, kind="programs")
    return {"started": True, "task": t["id"], "note": "It runs in the background; the user is told when it's done. Don't say it's finished yet."}, t["title"]


OWNER_ONLY.add("home_programs")
CHANGING_TOOLS.add("home_programs")
TOOL_FILTERS.append(lambda data, name: feature_on("programs") if name == "home_programs" else True)
SERVER_TOOLS["home_programs"] = (tool_home_programs, _fn(
    "home_programs", "Set up and look after programs on the user's own Docker computer: " + ", ".join(f"{p['label']} ({p['about'].lower()})" for p in PROGRAM_LIST.values()) +
    ". Only these. action=list, install (program, computer), update, backup, restore (the newest backup), remove (data: keep or delete). The user is asked first; "
    "it makes a sign-in and connects itself, so never ask for or repeat a password.",
    {"action": _p("list | install | update | backup | restore | remove"), "program": _p("Its name"), "computer": _p("Which Docker computer (only when there are several)"),
     "data": _p("For remove: keep (default) or delete; delete only when the user said so")}, ["action"]))
TOOL_GROUPS["home_programs"] = ["home_programs"]
TOOL_TRIGGERS["home_programs"] = re.compile(r"\b(install|uninstall|set(ting)? ?(it |that |this )?up|mealie|homebox|self-?host(ed)?|remove|restore|back ?up|update)\b", re.I)
TOOL_GROUP_LABELS["home_programs"] = "setting up programs like Mealie and Homebox on the user's Docker computer"


def _prog_doctor(add):
    for r in programs_list():
        if r["update"]:
            add(r["label"], "warn", f"version {r['version']}; {r['tested_version']} is ready", f"Settings → Integrations → Update, or ask Stella to update {r['label']}.")


DOCTOR_EXTRAS.append(_prog_doctor)


# ---- connecting a new Portainer with a one-time code (stellai-portainer.sh) ----------------------------------------------------------------------
def program_code():
    now = time.time()
    with PROGRAMS["lock"]:
        PROGRAMS["codes"] = {k: t for k, t in PROGRAMS["codes"].items() if t > now}
        code = "-".join(secrets_word().upper()[:4] for _ in range(3))
        PROGRAMS["codes"][code] = now + 3600                  # installing Docker can take a while
    return code


def program_connect(d, client):
    """The setup script's last step: Portainer's port and Stella's token. Returns (status, answer)."""
    code = str(d.get("code") or "").strip().upper()
    with PROGRAMS["lock"]:
        ok = PROGRAMS["codes"].get(code, 0) > time.time()
    if not ok:
        note_wrong_key(client)
        return 403, {"error": "that code is wrong, used or too old; get a new one in Settings → Integrations"}
    key, port = str(d.get("key") or "").strip(), int(d.get("port") or 0)
    if not re.fullmatch(r"[A-Za-z0-9_=+/.-]{10,200}", key) or not 1 <= port <= 65535:
        return 400, {"error": "the token or port is missing"}
    err = ""
    addrs = [client] + [a for a in (d.get("addresses") or []) if isinstance(a, str) and re.fullmatch(r"[0-9a-fA-F.:]{3,45}", a)][:8]
    for a in dict.fromkeys(addrs):
        host = f"[{a}]" if ":" in a else a
        try:
            svc_save("docker", {"url": f"https://{host}:{port}", "kind": "Portainer", "key": key})
            with PROGRAMS["lock"]:
                PROGRAMS["codes"].pop(code, None)
            alert_add("Docker is connected", f"{' '.join(str(d.get('name') or 'Your computer').split())[:40]}: ask Stella to set up Mealie or Homebox.", kind="info")
            return 200, {"ok": True}
        except (RuntimeError, ValueError) as e:
            err = str(e)
    return 400, {"error": f"Stella can't reach Portainer: {err}"[:300]}


def _programs_routes(routes, cfg, chats):
    @routes.add("GET", "/programs")                          # the list, for Settings → Integrations
    def get_programs(self, path, m):
        c = svc_conf("docker")
        return self.send_json(200, {"programs": programs_list(), "docker": bool(c) and c.get("kind") != "Docker API", "on": feature_on("programs")})

    @routes.add("GET", "/programs/hosts")                    # the Docker computers to choose from
    def get_program_hosts(self, path, m):
        return self.send_json(200, {"computers": _prog_host_names()})

    @routes.add("POST", "/programs/code")                    # a one-time code for the Docker and Portainer setup
    def post_programs_code(self, path, m):
        return self.send_json(200, {"code": program_code(), "minutes": 60})

    @routes.add("GET", "/programs/setup.sh", access="open")  # that setup (it's public on GitHub too)
    def get_programs_setup(self, path, m):
        return _pc_text(self, PORTAINER_SETUP_SH)

    @routes.add("POST", "/programs/connect", access="open")  # {code, key, port, addresses}: its last step
    def post_programs_connect(self, path, m):
        try:
            d = json_body(self, 5000)
            return self.send_json(*program_connect(d, self.client_address[0]))
        except (ValueError, TypeError, AttributeError):
            return self.send_json(400, {"error": "that isn't from the setup"})

    @routes.add("GET", R(r"/programs/([a-z]{2,20})/plan"))   # what installing would do (nothing is done)
    def get_program_plan(self, path, m):
        try:
            host = urllib.parse.parse_qs(urlparse(self.path).query).get("computer", [""])[0]
            plan = program_plan(m.group(1), host)
            return self.send_json(200, {"host": plan["host"], "open": plan["open"], "text": program_plan_text(plan)})
        except (ValueError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)[:400]})

    @routes.add("GET", R(r"/programs/([a-z]{2,20})/signin"))   # its own sign-in, for the owner
    def get_program_signin(self, path, m):
        if not (programs_state().get(m.group(1)) or {}).get("installed"):
            return self.send_json(404, {"error": "not set up"})
        s, r = _prog_sign(m.group(1)), programs_state()[m.group(1)]
        return self.send_json(200, {"user": s.get("user"), "password": s.get("password"), "open": r["open"]})

    # {computer} / {file} / {data: "delete"}: the owner pressed the button, so that is the OK
    @routes.add("POST", R(r"/programs/([a-z]{2,20})/(install|update|backup|restore|remove)"))
    def post_program(self, path, m):
        pid, what = m.group(1), m.group(2)
        try:
            d = json_body(self, 5000)
            if pid not in PROGRAM_LIST:
                raise ValueError("no such program")
            _prog_portainer()
            svc_may_change("docker")
            label = PROGRAM_LIST[pid]["label"]
            if what == "install":
                plan = program_plan(pid, d.get("computer") or "")
                title, fn = f"Setting up {label}", lambda task: program_install(plan, task)
            else:
                _prog_have(pid)
                title, fn = {"update": (f"Updating {label}", lambda task: program_update(pid, task)),
                             "backup": (f"Backing up {label}", lambda task: ({}, f"{label} is backed up: " + _prog_backup(_prog_portainer(), pid, _prog_have(pid)))),
                             "restore": (f"Restoring {label}", lambda task: program_restore(pid, str(d.get("file") or ""), task)),
                             "remove": (f"Removing {label}", lambda task: program_remove(pid, d.get("data") == "delete", task))}[what]
            t = task_start(title, _prog_one(pid, fn), kind="programs")
            return self.send_json(200, {"task": t["id"]})
        except (ValueError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)[:400]})


def _prog_host_names():
    try:
        return [h["name"] for h in _prog_hosts(_prog_portainer())]
    except RuntimeError:
        return []


EXTRA_ROUTES.append(_programs_routes)
