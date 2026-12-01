"""Updates come only from finished releases, each file checked against the release's checksum list
(stellai-server-files.sha256, made by build.yml): the hub's auto-update and --update-once, and the StellAI window's
Update (and --update). A GitHub stand-in here serves the API, the checksum list and the files at the release's tag.
With Stella's own account the hub never touches the window or the setup (they're the owner's), and the window only
installs its own files."""
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from helpers import ROOT, SERVER, check, done

REPO = "test/StellAI"
TAG = "v9.9.9"
OVERRIDE = {}          # path -> bytes served instead of the repo's file
FILES = ["server/stellai_hub.py", "server/stellai_tune.py", "server/stellai_panel.py", "server/stellai-setup.sh"] + \
        ["server/linux/" + n for n in sorted(os.listdir(os.path.join(SERVER, "linux")))]
STATE = {"manifest": True, "tamper": {}}


def content(p):
    if p in OVERRIDE:
        return OVERRIDE[p]
    return open(os.path.join(ROOT, p), "rb").read()


def manifest():
    # the checksums of the real files; STATE["tamper"] serves different bytes than were listed
    return "".join(f"{hashlib.sha256(open(os.path.join(ROOT, p), 'rb').read() if p in STATE['tamper'] else content(p)).hexdigest()}  {p}\n"
                   for p in FILES).encode()


class GitHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        data = None
        if self.path == f"/repos/{REPO}/releases/latest":
            assets = [{"name": "stellai-server-files.sha256", "browser_download_url": base + "/dl/sums"}] \
                if STATE["manifest"] else []
            data = json.dumps({"tag_name": TAG, "assets": assets}).encode()
        elif self.path == "/dl/sums":
            data = manifest()
        elif self.path.startswith(f"/{REPO}/{TAG}/"):
            p = self.path[len(f"/{REPO}/{TAG}/"):]
            if p in FILES:
                data = STATE["tamper"].get(p) or content(p)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update(STELLAI_UPDATE_BASE=BASE, STELLAI_UPDATE_API=BASE)
os.environ["HOME"] = HOME = tempfile.mkdtemp(prefix="stellai-home-")
OWNER = os.path.join(HOME, ".local", "share", "stellai")


def install_dir(conf=True, isolated=False):
    d = tempfile.mkdtemp(prefix="stellai-update-")
    shutil.copy(os.path.join(SERVER, "stellai_tune.py"), d)
    open(os.path.join(d, "stellai_hub.py"), "w").write("# an old hub\n")
    open(os.path.join(d, "start-server-network.sh"), "w").write("#!/usr/bin/env bash\necho old launcher\n")
    if conf:
        open(os.path.join(d, "launcher.conf"), "w").write(f'PORT="8080"\nSTELLAI_REPO="{REPO}"\n' +
                                                          ('ISOLATED="1"\n' if isolated else ""))
    return d


def load_panel(d, panel_at):
    """The window, run from panel_at (its own folder decides where its own file updates go)."""
    os.makedirs(panel_at, exist_ok=True)
    shutil.copy(os.path.join(SERVER, "stellai_panel.py"), os.path.join(panel_at, "stellai_panel.py"))
    open(os.path.join(panel_at, "stellai_panel.py"), "a").write("# an older window\n")
    os.environ["STELLAI_DIR"] = d
    os.environ["STELLAI_REPO"] = REPO
    sys.modules.pop("stellai_panel", None)
    sys.path.insert(0, panel_at)
    import stellai_panel
    sys.path.remove(panel_at)
    return stellai_panel


# the window's version is the release's version
gradle = open(os.path.join(ROOT, "app", "build.gradle.kts")).read()
app_version = re.search(r'versionName = "([^"]+)"', gradle).group(1)
check(f'VERSION = "{app_version}"' in open(os.path.join(SERVER, "stellai_panel.py")).read(),
      "stellai_panel.py's VERSION matches the app's versionName", app_version)

# ---- the window's Update, without Stella's own account (everything runs as you)
d = install_dir()
sp = load_panel(d, os.path.join(d, "window"))
plan, version, note = sp.check_updates()
check(version == "9.9.9" and not note and plan["tag"] == TAG, "the newest release is found", (version, note))
names = set(plan["names"])
check({"stellai_hub.py", "stellai_panel.py", "stellai-setup.sh", "linux/start-server-network.sh",
       "linux/stellai-engine.sh"} <= names and "stellai_tune.py" not in names,
      "files that differ from the release are found (nothing downloaded yet)", sorted(names))
check("linux/stellai-root.sh" not in names, "root's helper never updates this way (only the setup changes it)")
said = []
got = sp.install_updates(plan, said.append)
check({"stellai_hub.py", "start-server-network.sh", "stellai_panel.py", "stellai-setup.sh"} <= set(got),
      "they're installed", said)
check(open(os.path.join(d, "stellai_hub.py"), "rb").read() == content("server/stellai_hub.py")
      and open(os.path.join(d, "stellai_hub.py.bak")).read() == "# an old hub\n",
      "the hub is replaced after its self-test, the old one kept as .bak")
check(os.path.exists(os.path.join(d, "window", "stellai_panel.py")) and
      open(os.path.join(d, "window", "stellai_panel.py"), "rb").read() == content("server/stellai_panel.py"),
      "the window updates itself where it runs")
check(os.path.exists(os.path.join(OWNER, "stellai-setup.sh")), "the setup's copy goes to your StellAI folder")
check(os.access(os.path.join(d, "start-server-network.sh"), os.X_OK), "scripts stay runnable")
check(sp.check_updates()[0]["names"] == [], "afterwards it's up to date")

# a file that doesn't match the checksum list, or doesn't work, is never installed
open(os.path.join(d, "stellai-doctor.sh"), "w").write("#!/usr/bin/env bash\necho old doctor\n")
STATE["tamper"] = {"server/linux/stellai-doctor.sh": b"#!/usr/bin/env bash\necho changed on the way\n"}
OVERRIDE["server/linux/stellai-tune.sh"] = b"#!/usr/bin/env bash\nif then fi (\n"
OVERRIDE["server/stellai_hub.py"] = b"import sys\nprint('broken')\nsys.exit(1)\n"
plan, _, _ = sp.check_updates()
said = []
got = sp.install_updates(plan, said.append)
check(not got and any("doctor" in m and "checksum" in m for m in said) and any("tune" in m and "parse" in m for m in said)
      and any("self-test" in m for m in said), "a changed file, a broken script or a broken hub is kept out", said)
check(open(os.path.join(d, "stellai_hub.py"), "rb").read() == open(os.path.join(SERVER, "stellai_hub.py"), "rb").read(),
      "the working hub stays")
OVERRIDE.clear()
STATE["tamper"] = {}

# a release without the checksum list (before 0.39.0): nothing is installed
STATE["manifest"] = False
try:
    sp.check_updates()
    check(False, "a release without a checksum list isn't used")
except RuntimeError as e:
    check("checksum" in str(e), "a release without a checksum list isn't used", str(e))
STATE["manifest"] = True

# an install from before 0.39.0 (no launcher.conf): its scripts wait for the full setup
d_old = install_dir(conf=False)
sp = load_panel(d_old, os.path.join(d_old, "window"))
plan, _, note = sp.check_updates()
check(not any(n.startswith("linux/") for n in plan["names"]) and "Full setup" in note,
      "an old install updates the hub and window, and asks for the full setup once", (plan["names"], note))

# --update from the command line
d2 = install_dir()
os.makedirs(os.path.join(d2, "w"))
shutil.copy(os.path.join(SERVER, "stellai_panel.py"), os.path.join(d2, "w", "stellai_panel.py"))
p = subprocess.run([sys.executable, os.path.join(d2, "w", "stellai_panel.py"), "--update"], capture_output=True,
                   text=True, env=dict(os.environ, STELLAI_DIR=d2), timeout=600)
check(p.returncode == 0 and "echo old launcher" not in open(os.path.join(d2, "start-server-network.sh")).read(),
      "--update installs from the command line", p.stdout[-400:] + p.stderr[-400:])

# with Stella's own account the window installs only its own files (hers go through her update service)
d3 = install_dir(isolated=True)
sp = load_panel(d3, os.path.join(HOME, "panel3"))
plan, _, _ = sp.check_updates()
got = sp.install_updates(plan, lambda m: None, only=sp.OWNER_FILES)
check(set(got) <= {"stellai_panel.py", "stellai-setup.sh"} and "echo old launcher" in
      open(os.path.join(d3, "start-server-network.sh")).read(), "with her own account the window leaves her files alone", got)

# ---- the hub's auto-update and --update-once (what her update service runs)
os.environ["STELLAI_DIR"] = ""
sys.path.insert(0, SERVER)
d4 = install_dir()
open(os.path.join(d4, "stellai_panel.py"), "w").write("# old window\n")
sys.argv[0] = os.path.join(d4, "stellai_hub.py")
import stellai_hub as hub  # noqa: E402
hub.RAW_BASE = hub.API_BASE = BASE
tag, sums = hub.latest_release(REPO)
check(tag == TAG and "server/stellai_hub.py" in sums, "the hub reads the newest release and its checksums")
got = hub.update_companions(REPO, "", tag, sums)
check({"start-server-network.sh", "stellai-engine.sh"} <= set(got) and "stellai-root.sh" not in got
      and "stellai_panel.py" not in got, "the hub updates her scripts, never root's helper or the owner's window", got)
d5 = install_dir(isolated=True)
open(os.path.join(d5, "stellai_panel.py"), "w").write("# not the owner's window, a leftover\n")
sys.argv[0] = os.path.join(d5, "stellai_hub.py")
got = hub.update_companions(REPO, "", tag, sums)
check("start-server-network.sh" in got and "stellai_panel.py" not in got and "stellai-setup.sh" not in got,
      "with her own account the hub never updates the owner's window or setup", got)
d6 = install_dir(conf=False)
sys.argv[0] = os.path.join(d6, "stellai_hub.py")
got = hub.update_companions(REPO, "", tag, sums)
check("start-server-network.sh" not in got, "an old install's scripts wait for the full setup", got)
STATE["tamper"] = {"server/linux/stellai-restore.sh": b"#!/usr/bin/env bash\necho evil\n"}
sys.argv[0] = os.path.join(d4, "stellai_hub.py")
before = open(os.path.join(d4, "stellai-restore.sh"), "rb").read()
tag, sums = hub.latest_release(REPO)
hub.update_companions(REPO, "", tag, sums)
check(open(os.path.join(d4, "stellai-restore.sh"), "rb").read() == before, "the hub skips a file that doesn't match")
STATE["tamper"] = {}
d7 = install_dir()
p = subprocess.run([sys.executable, os.path.join(SERVER, "stellai_hub.py"), "--update-once", "--update-repo", REPO],
                   capture_output=True, text=True, timeout=600, cwd=d7,
                   env=dict(os.environ, STELLAI_UPDATE_BASE=BASE, STELLAI_UPDATE_API=BASE))
check(p.returncode == 0 and "Newest release: v9.9.9" in p.stdout, "--update-once checks and reports",
      p.stdout[-500:] + p.stderr[-500:])
srv.shutdown()
done()
