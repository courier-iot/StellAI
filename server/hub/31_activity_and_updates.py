# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ----------------------------------------------------------------------------- activity + updates
ACTIVITY = {"active": 0, "last": time.time(), "lock": threading.Lock()}
WEB = None            # the running HTTP server, set in start()
RESTART_CODE = 75     # exit code that tells the launcher "start me again" (after an update)
EXIT_CODE = 0


def _tracked(fn):
    """Counts requests in progress, so updates wait until nobody is using Stella."""
    def wrapper(self):
        p = urlparse(self.path).path
        if p == "/health" or p == "/avatar/events" or p.startswith("/avatar/lib/"):
            return fn(self)     # health checks and avatar screens polling don't count as using Stella
        with ACTIVITY["lock"]:
            ACTIVITY["active"] += 1
        try:
            return fn(self)
        finally:
            with ACTIVITY["lock"]:
                ACTIVITY["active"] -= 1
                ACTIVITY["last"] = time.time()
    return wrapper


def llama_busy():
    """True while llama-server is generating (phones talk to it directly, not through the hub)."""
    try:
        slots = _llama("/slots", timeout=5)
        return any(s.get("is_processing") for s in slots) if isinstance(slots, list) else False
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return False


def server_idle(quiet=120):
    with ACTIVITY["lock"]:
        busy = ACTIVITY["active"] > 0 or time.time() - ACTIVITY["last"] < quiet
    return not busy and not llama_busy()


def wait_until_idle(max_wait=6 * 3600, quiet=120):
    waited, step = 0, min(30, max(1, quiet))
    while not server_idle(quiet):
        time.sleep(step)
        waited += step
        if waited >= max_wait:
            return False
    return True


def _fetch(url, token="", timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "StellAI-updater"})
    if token:      # not passed on to the download servers GitHub redirects to
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def self_test():
    """Quick check that this file works, run on a downloaded update before it replaces the old one."""
    with tempfile.TemporaryDirectory() as tmp:
        db = ChatDB(os.path.join(tmp, "t.db"))
        db.sync(0, [{"id": "c", "title": "t", "created_at": 1, "updated_at": 1}], [])
        p = db.save_project({"name": "Test"})
        db.add_project_note(p["id"], "note")
        assert db.save_mode({"name": "Test mode", "temperature": 0.7})["id"].startswith("c-")
        r = db.add_reminder("test", int(time.time() * 1000) + 60_000, "daily")
        db.update_reminder(r["id"], done=True)
        db.add_items("Shopping list", ["flux"])
        assert db.lists()["shopping"][0]["text"] == "flux"
        assert "web_search" in SERVER_TOOLS and "github_commit" in APPROVAL_TOOLS
        assert ChatSearch._pieces([("user", "hi", 1), ("assistant", "hello", 2)])
        assert model_file_for("35b", 20, 6)[0].endswith("IQ3_S.gguf")
        assert db.project(p["id"])["notes"]
        assert chunk_text("a\n" * 3000)
        assert "render_diagram" in SERVER_TOOLS
        assert {"blender_project", "blender_step", "blender_inspect"} <= set(SERVER_TOOLS)
        assert not check_bpy_code("import bmesh\nbm = bmesh.new()\nbmesh.ops.create_cube(bm, size=0.1)\n"
                                  "o = new_object('Box', bm)\no.location.z = getattr(o, 'location').z + 1")
        assert check_bpy_code("import os") and check_bpy_code("open('x')") and check_bpy_code("bpy.ops.wm.quit_blender()")
        assert check_bpy_code("o.__class__") and check_bpy_code("bpy.data.texts.new('a')")
        compile(BLENDER_WORKER_PY, "worker", "exec")
        compile(SHAPE_PY, "shape", "exec")
        assert "blender_generate" in SERVER_TOOLS
        assert {"cad_project", "cad_step", "cad_inspect", "pcb_project", "pcb_check", "pcb_step", "pcb_circuit",
                "pcb_library"} <= set(SERVER_TOOLS)
        assert _skidl_check("generate_netlist(file_='/etc/x')") and _skidl_check("import os")
        assert not _skidl_check("r = Part('Device', 'R', value='1k', footprint='Resistor_THT:R')\nNet('VCC') += r[1]"
                                .replace("Net('VCC') += r[1]", "v = Net('VCC')\nv += r[1]"))
        compile(CAD_RUNNER_PY, "cad", "exec")
        assert "switch_mode" in SERVER_TOOLS and _mode_by_name("PCB designer") == "pcb"
        compile(PCB_RUNNER_PY, "pcb", "exec")
        compile(SKIDL_RUNNER_PY, "skidl", "exec")
        if TUNE:
            hw = {"cores": 8, "ram_gb": 32, "avx2": True,
                  "gpus": [{"index": 0, "name": "RTX 3060", "vram_gb": 12, "vendor": "nvidia"}]}
            assert TUNE.rank(hw, 26)["picks"] and TUNE.library(hw, 26, tmp)
        assert not helper_up() and _helper_mode("x", "general", "pcb") == ""
        assert "move_stella" in SERVER_TOOLS and resolve_move_target("http://100.64.0.5:8080/x") == ("100.64.0.5",
                                                                                                  "100.64.0.5")
        assert TOOL_TRIGGERS["move"].search("Stella, move yourself to the server")
        assert check_python_code("import subprocess") and check_python_code("open('/etc/passwd')")
        did = db.create_doc("t1", "Ch 1", "# One\nAlpha\n# Two\nBeta")
        assert db.save_doc(did, "# One\nAlpha!\n# Two\nBeta") == 2 and _find_section(db.doc(did)["text"], "text", "two") == (2, 4) and _find_section("# A\nx\n\n# B\ny", "text", "a") == (0, 2)
        assert not check_python_code("import numpy as np\nprint(np.sqrt(2))\nopen('out.csv', 'w')")
        db.sync(0, [{"id": "t1", "title": "t", "created_at": 1, "updated_at": 1}], [])
        n = db.add_chat_note("t1", "The bracket is 70 mm")
        assert db.chat_notes("t1")[0]["text"] == "The bracket is 70 mm" and db.delete_chat_note("t1", n["id"])
        assert not check_bpy_code("import Part\nadd('Base', box(40, 20, 5).cut(hole(3.2, 10, (5, 10, 6))))",
                                  allowed=CAD_IMPORTS, extra_bad=CAD_BAD_ATTRS)
        assert check_bpy_code("Part.read('/etc/x')", allowed=CAD_IMPORTS, extra_bad=CAD_BAD_ATTRS)
        assert check_bpy_code("import os", allowed=CAD_IMPORTS)
        assert check_bpy_code("pcbnew.SaveBoard('x', board)", allowed=PCB_IMPORTS, extra_bad=PCB_BAD_ATTRS)
        assert check_bpy_code("board.ExportSpecctraDSN('x')", allowed=PCB_IMPORTS, bad_prefixes=("Export",))
        assert not check_bpy_code("move('R1', 10, 5, 90)", allowed=PCB_IMPORTS, extra_bad=PCB_BAD_ATTRS)
        db.db.close()
    pp = prompts_payload()
    assert "{name}" in pp["instructions"]["phone"] and "Android phone" not in pp["instructions"]["web"]
    assert [x["id"] for x in pp["modes"]][:2] == ["general", "programmer"] and len(pp["version"]) == 12
    h = make_http_handler(argparse.Namespace(), None).routes
    assert h.find("GET", "/docs/0123456789/versions/3", "key")[1].group(2) == "3"
    assert h.find("POST", "/tools/web_search", "key")[0] and not h.find("GET", "/nope", "key")[0]
    assert h.find("GET", "/health", "first")[0] and h.find("GET", "/chat", "open")[0]
    started, msg = request_update_check()
    assert not started and msg and not UPDATE_WAKE.is_set()
    for check in EXTRA_SELF_TESTS:
        check()
    print("self-test ok")


RAW_BASE = os.environ.get("STELLAI_UPDATE_BASE", "https://raw.githubusercontent.com")
API_BASE = os.environ.get("STELLAI_UPDATE_API", "https://api.github.com")
MANIFEST_NAME = "stellai-server-files.sha256"


# Updates come only from finished releases (GitHub builds one after a successful upload to main), never from the
# newest upload, so a server can't pick up half an upload. Each release carries stellai-server-files.sha256 (made
# by build.yml); every file is checked against it before it's used.
def latest_release(repo, token=""):
    """(tag, {path: sha256}) of the newest release. Raises when it has no file list (releases before 0.39.0)."""
    info = json.loads(_fetch(f"{API_BASE}/repos/{repo}/releases/latest", token))
    tag = info["tag_name"]
    url = next((a.get("browser_download_url") for a in info.get("assets") or [] if a.get("name") == MANIFEST_NAME), "")
    if not url:
        raise RuntimeError(f"release {tag} has no {MANIFEST_NAME} (made before 0.39.0); waiting for a newer release")
    manifest = _fetch(url, token)
    if release_public_key():            # signed releases (0.43): the checksum list must carry our key's signature
        sig_url = next((a.get("browser_download_url") for a in info.get("assets") or []
                        if a.get("name") == SIGNATURE_NAME), "")
        check_release_signature(tag, manifest, _fetch(sig_url, token).decode("ascii", "replace") if sig_url else "")
    sums = {}
    for line in manifest.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            sums[parts[1].lstrip("*")] = parts[0]
    return tag, sums


def fetch_verified(repo, tag, sums, path, token=""):
    """A file of that release, checked against its checksum."""
    import hashlib
    want = sums.get(path)
    if not want:
        raise RuntimeError(f"{path} isn't in release {tag}'s file list")
    data = _fetch(f"{RAW_BASE}/{repo}/{tag}/{path}", token)
    if hashlib.sha256(data).hexdigest() != want:
        raise RuntimeError(f"{path} doesn't match release {tag}'s checksum; not using it")
    return data


def check_for_update(repo, token="", path="server/stellai_hub.py", tag=None, sums=None):
    """Downloads the hub of the newest release; if it differs from this file and passes its self-test, installs it.

    Returns True when a new version was installed (the caller restarts)."""
    import hashlib
    me = os.path.abspath(sys.argv[0] if sys.argv[0].endswith(".py") else __file__)
    if tag is None:
        tag, sums = latest_release(repo, token)
    new = fetch_verified(repo, tag, sums, path, token)
    with open(me, "rb") as f:
        cur = f.read()
    digest = hashlib.sha256(new).hexdigest()
    if digest == hashlib.sha256(cur).hexdigest():
        return False
    try:
        with open(os.path.join(os.path.dirname(me), "stellai_hub.bad")) as f:
            if digest in f.read().split():
                return False   # this version already failed to start here; wait for a newer one
    except OSError:
        pass
    compile(new, "stellai_hub.py", "exec")                       # must at least be valid Python
    staged = me + ".new"
    with open(staged, "wb") as f:
        f.write(new)
    p = subprocess.run([sys.executable, staged, "--self-test"], capture_output=True, text=True, timeout=120)
    if p.returncode != 0 or "self-test ok" not in p.stdout:
        os.remove(staged)
        detail = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["no output"]
        raise RuntimeError(f"the new version failed its self-test ({detail[0][:200]}); keeping this one")
    log(f"update to {tag} downloaded and checked; installing when Stella is idle")
    if not wait_until_idle(quiet=IDLE_QUIET):
        os.remove(staged)
        return False
    import shutil
    shutil.copy2(me, me + ".bak")                               # the launcher restores this if the update fails
    os.replace(staged, me)
    return True


# Linux installs from 0.39.0 on (they have launcher.conf): the scripts in server/linux update together with the
# hub; running scripts keep their old copy until they're started again. The StellAI window and the setup's copy live
# in the owner's own folder and update themselves there (the hub mustn't change what the owner runs); root's helper
# only changes with the setup.
LINUX_COMPANIONS = ("linux/start-server-network.sh", "linux/stellai-firewall.sh", "linux/stellai-tune.sh",
                    "linux/stellai-doctor.sh", "linux/stellai-new-key.sh", "linux/stellai-restore.sh",
                    "linux/stellai-engine.sh", "linux/stellai-starseed.sh")


def companion_ok(name, data):
    """A downloaded companion must at least parse: Python compiles, shell scripts pass bash -n."""
    if name.endswith(".py"):
        compile(data, name, "exec")
        return
    import shutil
    import tempfile
    bash = shutil.which("bash")
    if not bash:
        raise RuntimeError("no bash to check it with")
    with tempfile.NamedTemporaryFile(suffix=".sh", delete=False) as t:
        t.write(data)
    try:
        p = subprocess.run([bash, "-n", t.name], capture_output=True, text=True, timeout=30)
    finally:
        os.remove(t.name)
    if p.returncode != 0:
        raise RuntimeError(f"it doesn't parse: {p.stderr.strip()[:200]}")


def update_companions(repo, token="", tag=None, sums=None):
    """Files that live next to the hub and update with it: the model catalog (stellai_tune.py), and on Linux
    installs the StellAI window, the setup and the launcher scripts. Best effort; returns the names updated."""
    if getattr(sys, "frozen", False):
        return []
    if tag is None:
        tag, sums = latest_release(repo, token)
    here = os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv[0].endswith(".py") else __file__))
    names = ["stellai_tune.py"]
    if os.path.exists(os.path.join(here, "launcher.conf")):
        names += LINUX_COMPANIONS
    updated = []
    for name in names:
        try:
            new = fetch_verified(repo, tag, sums, f"server/{name}", token)
            dest = os.path.join(here, os.path.basename(name))
            try:
                with open(dest, "rb") as f:
                    if f.read() == new:
                        continue
            except OSError:
                pass
            companion_ok(name, new)
            with open(dest + ".tmp", "wb") as f:
                f.write(new)
            if name.endswith(".sh") or name == "stellai_panel.py":
                os.chmod(dest + ".tmp", 0o755)
            os.replace(dest + ".tmp", dest)
            updated.append(os.path.basename(name))
            log(f"updated {os.path.basename(name)}")
        except Exception as e:
            log(f"couldn't update {name}: {e}")
    return updated


def update_once(repo, token_file=""):
    """One check and install, for the stellai-update service; the running hub (if any) uses it after a restart."""
    token = ""
    if token_file:
        try:
            with open(token_file) as f:
                token = f.read().strip()
        except OSError:
            pass
    print(f"=== Update  {time.strftime('%Y-%m-%d %H:%M:%S')} ===", flush=True)
    try:
        tag, sums = latest_release(repo, token)
    except Exception as e:
        print(f"Couldn't check github.com/{repo}: {e}")
        return 1
    print(f"Newest release: {tag}")
    ACTIVITY["last"] = 0          # nothing else runs in this process: no waiting for a quiet moment
    names = update_companions(repo, token, tag, sums)
    try:
        hub = check_for_update(repo, token, tag=tag, sums=sums)
    except Exception as e:
        print(f"The hub wasn't updated: {e}")
        hub = False
    if hub:
        names.append("stellai_hub.py")
    print(("Updated: " + ", ".join(names) + ". Restart Stella to use them.") if names else "Everything is up to date.")
    return 0


UPDATE_INTERVAL = int(os.environ.get("STELLAI_UPDATE_INTERVAL", "43200"))   # 12 hours ("Check for updates" checks at once)
IDLE_QUIET = int(os.environ.get("STELLAI_IDLE_QUIET", "120"))             # no requests for 2 minutes


# The update check runs every UPDATE_INTERVAL; "Check for updates" in the apps (POST /server/update) wakes it early.
UPDATER = {"repo": "", "last_check": 0, "last_result": "", "release": ""}
UPDATE_WAKE = threading.Event()


def request_update_check():
    """Asks the update loop to check GitHub now. Returns (started, message for the user)."""
    if not UPDATER["repo"]:
        if getattr(sys, "frozen", False):
            return False, "The Windows app updates itself; use its Check for updates."
        return False, "This server isn't set to update from GitHub (re-run the setup and turn updates on)."
    UPDATE_WAKE.set()
    return True, "Checking GitHub now. If there's a new version, Stella restarts in about a minute (chats are kept)."


def updater_loop(repo, token="", interval=None):
    interval = interval or UPDATE_INTERVAL
    UPDATER["repo"] = repo
    UPDATE_WAKE.wait(min(90, interval))
    while True:
        UPDATE_WAKE.clear()
        UPDATER["last_check"] = int(time.time() * 1000)
        try:
            tag, sums = latest_release(repo, token)
            UPDATER["release"] = tag
            update_companions(repo, token, tag, sums)
            UPDATER["last_result"] = f"up to date ({tag})"
            if check_for_update(repo, token, tag=tag, sums=sums):
                log("installed an update from GitHub; restarting the hub (chats and settings are kept)")
                global EXIT_CODE
                EXIT_CODE = RESTART_CODE
                if WEB:
                    WEB.shutdown()
                return
        except Exception as e:  # never let a failed check stop the hub
            UPDATER["last_result"] = f"check failed: {e}"
            log(f"update check failed: {e}")
        UPDATE_WAKE.wait(interval)


OPTIONAL_PACKAGES = {"pypdf": "pypdf"}   # import name -> pip package; installed into the hub's venv if missing


def ensure_packages():
    import importlib.util
    if getattr(sys, "frozen", False) or sys.prefix == getattr(sys, "base_prefix", sys.prefix):
        return   # only inside our own virtualenv
    for mod, pkg in OPTIONAL_PACKAGES.items():
        if importlib.util.find_spec(mod) is None:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", pkg], capture_output=True, timeout=600)
            log(f"installed {pkg}" if r.returncode == 0 else f"couldn't install {pkg}")


