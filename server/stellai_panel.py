#!/usr/bin/env python3
"""StellAI for Linux: one window to start and stop Stella, pair phones, open the chat and avatar, run the health
check and speed test, update StellAI and its engine, add extras, change the model, and read every log.

Installed by stellai-setup.sh in your own folder (~/.local/share/stellai/stellai_panel.py); the menu entry "StellAI"
opens it. With Stella's own account (the setup's default since 0.39.0) the server runs as the user "stellai" in
/opt/stellai as a systemd service: this window starts and stops it and its tools through systemctl (allowed without
a password for you by /etc/polkit-1/rules.d/50-stellai.rules), and only reads her files. It never runs anything
from her folder, because her account could change those files.

    python3 stellai_panel.py             the window
    python3 stellai_panel.py --start     start StellAI Server (in the background) and exit
    python3 stellai_panel.py --stop      stop it
    python3 stellai_panel.py --status    print what is running
    python3 stellai_panel.py --update    install the newest release's files (no rebuild, no questions)

Without Stella's own account (older installs, SEPARATE_ACCOUNT=0, a Proxmox container) the window runs the
launcher (start-server-network.sh) itself, in its own session, so closing the window leaves Stella running.
Either way the launcher writes logs/server.log (API key and QR code left out); when the model crashes the window
stays open with the error in view, ready to copy.
"""
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "0.61.0"
HUB_PORT = 8092
LAUNCHER = "start-server-network.sh"
SERVICE_FILE = "/etc/systemd/system/stellai.service"
ROOT_HELPER = "/usr/local/lib/stellai/stellai-root.sh"
OWNER_DIR = os.path.expanduser("~/.local/share/stellai")       # this window and the setup's copy: yours
CONFIG = os.path.expanduser("~/.config/stellai/panel.json")    # this window's settings
WINDOW_LOG = os.path.expanduser("~/.local/state/stellai/window.log")
AUTOSTART = os.path.expanduser("~/.config/autostart/stellai-server.desktop")
HERE = os.path.dirname(os.path.abspath(__file__))

BG, PANEL, LINE, TEXT, MUTED = "#070B1A", "#0E1530", "#1E2A55", "#E6ECFF", "#8A96C0"
ACCENT, GREEN, AMBER, RED = "#5CE1FF", "#4ADE80", "#FBBF24", "#F87171"


def read_json(f, default):
    try:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _find_dir():
    """Stella's folder: STELLAI_DIR, the setup's note in ~/.config/stellai/panel.json, next to this file (older
    installs), /opt/stellai, ~/llm."""
    if os.environ.get("STELLAI_DIR"):
        return os.path.abspath(os.environ["STELLAI_DIR"])
    d = read_json(CONFIG, {}).get("dir")
    if d and os.path.isdir(d):
        return d
    if any(os.path.exists(os.path.join(HERE, n)) for n in ("launcher.conf", "model.conf", LAUNCHER)):
        return HERE
    for d in ("/opt/stellai", os.path.expanduser("~/llm")):
        if os.path.isdir(d):
            return d
    return HERE


LLM_DIR = _find_dir()


def path(*parts):
    return os.path.join(LLM_DIR, *parts)


# ---------------------------------------------------------------------------------------------- settings and files
def settings():
    """This window's settings (~/.config/stellai/panel.json, written by the setup and by this window); older
    installs kept them next to the window."""
    d = {"port": 8080, "role": "both", "start_on_open": True}
    d.update(read_json(path("panel.json"), {}))
    d.update(read_json(CONFIG, {}))
    return d


def save_settings(**kw):
    d = read_json(CONFIG, {})
    d.update(kw)
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(CONFIG + ".tmp", CONFIG)


def conf_file(name):
    """KEY="value" lines as a dict (model.conf, launcher.conf). Read as plain values: nothing in them is run."""
    out = {}
    try:
        with open(path(name), encoding="utf-8") as f:
            for line in f:
                m = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$', line)
                if m:
                    v = m.group(2).strip()
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                        v = v[1:-1]
                    out[m.group(1)] = v
    except OSError:
        pass
    return out


def model_conf():
    return conf_file("model.conf")


def launcher_conf():
    return conf_file("launcher.conf")


def api_key():
    try:
        with open(path("api-key.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def isolated():
    """Stella runs as her own account (the stellai service): this window controls her through systemctl."""
    return bool(settings().get("isolated")) or launcher_conf().get("ISOLATED") == "1"


def llama_port():
    """The port Stella's model listens on (the launcher moves it up from 8080 when another program has it)."""
    try:
        p = int(open(path("llama-port")).read().strip())
        if 1 <= p <= 65535:
            return p
    except (OSError, ValueError):
        pass
    return int(settings().get("port") or 8080)


def log_file(name):
    """logs/<name>.log, or the older place next to the other files."""
    new = path("logs", name + ".log")
    return new if os.path.exists(new) or not os.path.exists(path(name + ".log")) else path(name + ".log")


# ---------------------------------------------------------------------------------------------- log text
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][A-Za-z0-9]")
QR_CHARS = ("█", "▀", "▄")          # the blocks qrencode draws the pairing code with
ERROR_RX = re.compile(r"error|failed|fatal|exception|traceback|out of memory|segmentation|abort|cannot |can't |"
                      r"unable to|not found|denied|killed", re.I)


def clean_line(line, key=""):
    """One log line as the window shows and copies it: no colour codes, no API key."""
    line = ANSI.sub("", line).replace("\r", "")
    if key and len(key) >= 8:
        line = line.replace(key, "[API key hidden]")
    return line


def is_qr_line(line):
    return any(c in line for c in QR_CHARS)


def clean_text(text, key=""):
    lines = (clean_line(x, key) for x in text.split("\n"))
    return "\n".join(x for x in lines if not is_qr_line(x))


def line_kind(line):
    """'bad' for the launcher's own '!!' lines, 'warn' for lines that look like errors, '' otherwise."""
    s = line.lstrip()
    if s.startswith("!!"):
        return "bad"
    return "warn" if ERROR_RX.search(line) else ""


def pair_link(url, key):
    return f"stellai://pair?url={urllib.parse.quote(url, safe='')}&key={urllib.parse.quote(key, safe='')}"


def describe_exit(word, code):
    if word == "crashed":
        reason = {"134": "it aborted", "137": "it was killed, usually because the computer ran out of memory",
                  "139": "it crashed with a segmentation fault"}.get(str(code), f"exit code {code}")
        return f"Stopped: Stella's model kept stopping ({reason}). The log below shows why; Copy log to send it."
    if word == "stopped":
        return "Stopped."
    if word == "ended":
        return "StellAI Server ended."
    return "Stopped."


def last_exit():
    """(word, code, time) from logs/last-exit, which the launcher writes on its way out; None if there is none."""
    f = path("logs", "last-exit")
    try:
        parts = open(f, encoding="utf-8").read().split()
        return (parts[0] if parts else "", parts[1] if len(parts) > 1 else "", os.path.getmtime(f))
    except OSError:
        return None


class LogTail:
    """Follows a log file (or the file a symlink like logs/server.log points at) and returns what was added."""
    FIRST = 400_000          # bytes read when a file is first shown

    def __init__(self, f):
        self.f = f
        self.real = None
        self.pos = 0

    def poll(self):
        """-> (restart, text). restart: the view should be cleared first (new run, or file replaced)."""
        try:
            real = os.path.realpath(self.f)
            size = os.path.getsize(real)
        except OSError:
            if self.real is not None:
                self.real, self.pos = None, 0
                return True, ""
            return False, ""
        restart = False
        if real != self.real or size < self.pos:
            self.real, restart = real, True
            self.pos = max(0, size - self.FIRST)
        if size == self.pos:
            return restart, ""
        start = self.pos
        with open(real, "rb") as fh:
            fh.seek(start)
            data = fh.read(size - start)
        if restart and start > 0:                        # started mid-file: drop the partial first line
            skip = data.find(b"\n") + 1
            data, start = data[skip:], start + skip
        cut = data.rfind(b"\n")                          # only whole lines; the rest comes next time
        self.pos = start
        if cut < 0:
            return restart, ""
        self.pos = start + cut + 1
        return restart, data[:cut + 1].decode("utf-8", "replace")


def read_whole(f):
    try:
        with open(os.path.realpath(f), "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


# ---------------------------------------------------------------------------------------------- the server
# With Stella's own account: the stellai systemd service (and its tool services). systemctl works without a
# password for you (polkit rule from the setup); pkexec asks for it otherwise.
def systemctl(*args, timeout=None):
    try:
        return subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))


def svc_state(unit="stellai"):
    """(ActiveState, SubState): ('active', 'running'), ('activating', 'auto-restart'), ('failed', ...), ..."""
    p = systemctl("show", "-p", "ActiveState", "-p", "SubState", unit, timeout=10)
    d = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
    return d.get("ActiveState", "inactive"), d.get("SubState", "")


def svc_run(verb, unit, block=True):
    """systemctl VERB UNIT; asks for your password (pkexec) only if the setup's polkit rule doesn't cover it.
    -> (ok, message)"""
    args = [verb] + ([] if block else ["--no-block"]) + [unit]
    p = systemctl(*args)
    if p.returncode == 0:
        return True, ""
    err = (p.stderr or p.stdout).strip()
    if ("authentication" in err.lower() or "access denied" in err.lower()) and shutil.which("pkexec"):
        p = subprocess.run(["pkexec", "systemctl", *args], capture_output=True, text=True)
        if p.returncode == 0:
            return True, ""
        err = (p.stderr or p.stdout).strip()
    return False, err[:300]


def svc_main_pid(unit="stellai"):
    p = systemctl("show", "-p", "MainPID", "--value", unit, timeout=10)
    try:
        pid = int(p.stdout.strip() or 0)
    except ValueError:
        pid = 0
    return pid or None


def service_installed():
    return os.path.exists(SERVICE_FILE)


def service_active():
    if not service_installed() or not shutil.which("systemctl"):
        return False
    return svc_state()[0] in ("active", "activating", "reloading")


def boot_enabled():
    return systemctl("is-enabled", "stellai", timeout=10).stdout.strip() == "enabled"


def set_boot_enabled(on):
    """Start Stella when the computer starts (asks for your password: it changes the system's start-up)."""
    tool = shutil.which("pkexec")
    cmd = ([tool] if tool else ["sudo", "-n"]) + ["systemctl", "enable" if on else "disable", "stellai"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode == 0, (p.stderr or p.stdout).strip()[:200]


# Without Stella's own account: the launcher itself, started in its own session
def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def _ppid(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def server_pids():
    """Every process running this install's launcher (the launcher forks copies of itself for the hub loop)."""
    me = path(LAUNCHER)
    pids = []
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) != os.getpid():
            args = _cmdline(int(d))
            if args and args[0].endswith("bash") and me in args[1:3]:
                pids.append(int(d))
            elif args and args[0] == me:
                pids.append(int(d))
    return pids


def server_pid():
    """The launcher itself (not one of its forks), or None."""
    if isolated():
        return svc_main_pid()
    pids = server_pids()
    top = [p for p in pids if _ppid(p) not in pids]
    return min(top) if top else None


def start_server():
    """Starts the launcher in its own session (closing the window leaves it running). -> Popen, or None if running."""
    if server_pid():
        return None
    os.makedirs(path("logs"), exist_ok=True)
    log = path("logs", time.strftime("server-%Y%m%d-%H%M%S.log"))
    env = dict(os.environ, STELLAI_LOG=log, STELLAI_PANEL="1")
    try:
        os.remove(path("logs", "last-exit"))
    except OSError:
        pass
    return subprocess.Popen(["bash", path(LAUNCHER)], cwd=LLM_DIR, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def stop_server(timeout=25):
    """SIGTERM to the launcher: it stops the model, the hub and the rest itself. Forced after `timeout` s."""
    if isolated():
        return svc_run("stop", "stellai")[0]
    pid = server_pid()
    if not pid:
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return True
    end = time.time() + timeout
    while time.time() < end and _alive(pid):
        time.sleep(0.2)
    if _alive(pid):
        try:
            pg = os.getpgid(pid)
            os.killpg(pg, signal.SIGKILL) if pg == pid else os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    time.sleep(2)                                     # let the log writers finish
    for p in server_pids():                           # forks left behind (hub loop)
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    return not _alive(pid)


def server_running():
    if isolated() or service_installed():
        return service_active()
    return bool(server_pid())


def probe(url, timeout=1.5):
    """HTTP status of a GET, or None when nothing answers."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (OSError, ValueError):
        return None


PARTS = (("model", "Stella's model"), ("hub", "Sync & tools"), ("voice", "Voice"), ("helper", "Helper"),
         ("search", "File search"))


def part_states(port, running):
    """{part: 'on' | 'loading' | 'starting' | 'off'}"""
    urls = {"model": f"http://127.0.0.1:{port}/health", "hub": f"http://127.0.0.1:{HUB_PORT}/health",
            "voice": "http://127.0.0.1:8093/", "helper": "http://127.0.0.1:8095/health",
            "search": "http://127.0.0.1:8094/health"}
    out = {}
    for name, url in urls.items():
        code = probe(url)
        if code is None:
            out[name] = "starting" if running and name in ("model", "hub") else "off"
        elif name in ("model", "helper", "search") and code == 503:
            out[name] = "loading"
        else:
            out[name] = "on"
    return out


def addresses(port):
    """[(url, note)] for pairing: Tailscale first (home and away), then the home network."""
    def first(cmd):
        try:
            return (subprocess.run(cmd, capture_output=True, text=True, timeout=4).stdout.split() or [""])[0]
        except (OSError, subprocess.SubprocessError):
            return ""
    out = []
    ts = first(["tailscale", "ip", "-4"]) if shutil.which("tailscale") else ""
    if ts:
        out.append((f"http://{ts}:{port}", "Tailscale: home and away"))
    lan = first(["hostname", "-I"])
    if lan:
        out.append((f"http://{lan}:{port}", "home Wi-Fi only"))
    return out or [(f"http://127.0.0.1:{port}", "this computer only")]


def hub_request(method, route, timeout=90, body=None):
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    req = urllib.request.Request(f"http://127.0.0.1:{HUB_PORT}{route}", method=method, data=data,
                                 headers={"Authorization": "Bearer " + api_key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------------------------------------- languages (0.44)
# English is the default. The window's own texts can also be in the languages the hub carries (server/i18n/, inside
# stellai_hub.py): the choice in this window (panel.json "lang"), else the server's (model.conf LANGUAGE).
LANGS = {"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português", "ja": "日本語",
         "zh": "中文"}
SUPPORT_EMAIL = "stellai.blank036@passfwd.com"


def panel_language(cfg=None):
    lang = str((cfg or settings()).get("lang") or "").lower()
    if lang not in LANGS:
        lang = str(model_conf().get("LANGUAGE") or "en").lower()
    return lang if lang in LANGS else "en"


def load_catalog(lang, hub_file=None):
    """The language's texts from the installed hub file (it carries every translation); {} for English."""
    if lang == "en":
        return {}
    hub_file = hub_file or path("stellai_hub.py")
    try:
        with open(hub_file, encoding="utf-8") as f:
            src = f.read()
        m = re.search(r'^I18N_JSON = r"""(.*?)"""', src, re.M | re.S)
        return json.loads(m.group(1)).get(lang, {}) if m else {}
    except (OSError, ValueError):
        return {}


def mailto_url(to, subject, body):
    q = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{to}?{q}"


def send_report_email(zip_path, subject, body, to=SUPPORT_EMAIL, run=subprocess.Popen):
    """Opens the user's email app with the report: attached where xdg-email can (Thunderbird, Evolution), otherwise
    a pre-filled email and the zip's folder, to drag it in. Returns how ("attached" or "folder")."""
    if shutil.which("xdg-email"):
        try:
            run(["xdg-email", "--subject", subject, "--body", body, "--attach", zip_path, to],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return "attached"
        except OSError:
            pass
    run(["xdg-open", mailto_url(to, subject, body)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    run(["xdg-open", os.path.dirname(zip_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    return "folder"


def set_autostart(on):
    if on:
        os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
        with open(AUTOSTART, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=StellAI Server\n"
                    "Comment=Starts Stella in the background when you log in\n"
                    f"Exec=python3 \"{os.path.abspath(__file__)}\" --start\nX-GNOME-Autostart-enabled=true\n"
                    "NoDisplay=true\n")
    else:
        try:
            os.remove(AUTOSTART)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- updates
# The quick update: the files of the newest release (the hub, the model catalog, the Linux scripts, this window and
# the setup's copy), each checked against the release's checksum list. Nothing is rebuilt and nothing is asked; the
# engine has its own update (stellai-engine.sh), extras the setup. With Stella's own account this window installs
# only its own files (the window, the setup copy) and starts the stellai-update service for hers.
RAW_BASE = os.environ.get("STELLAI_UPDATE_BASE", "https://raw.githubusercontent.com")
API_BASE = os.environ.get("STELLAI_UPDATE_API", "https://api.github.com")
MANIFEST_NAME = "stellai-server-files.sha256"
OWNER_FILES = ("stellai_panel.py", "stellai-setup.sh")
SERVER_FILES = ("stellai_hub.py", "stellai_tune.py", "linux/start-server-network.sh", "linux/stellai-firewall.sh",
                "linux/stellai-tune.sh", "linux/stellai-doctor.sh", "linux/stellai-new-key.sh",
                "linux/stellai-restore.sh", "linux/stellai-engine.sh")
UPDATE_FILES = OWNER_FILES + SERVER_FILES


def update_repo():
    return launcher_conf().get("STELLAI_REPO") or os.environ.get("STELLAI_REPO") or "courier-iot/StellAI"


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "StellAI-window"})
    try:
        tok = open(path("github-token.txt"), encoding="utf-8").read().strip()
        if tok:
            req.add_unredirected_header("Authorization", "Bearer " + tok)
    except OSError:
        pass
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest_release():
    """(tag, {path: sha256}) of the newest release, from the checksum list GitHub publishes with it."""
    info = json.loads(_get(f"{API_BASE}/repos/{update_repo()}/releases/latest"))
    tag = info["tag_name"]
    url = next((a.get("browser_download_url") for a in info.get("assets") or [] if a.get("name") == MANIFEST_NAME), "")
    if not url:
        raise RuntimeError(f"release {tag} has no checksum list yet")
    manifest = _get(url)
    pub = str(read_json(path("release-key.json"), {}).get("public") or "")
    if pub:                     # this server only takes signed releases (Settings → Security in the web chat)
        sig = next((a.get("browser_download_url") for a in info.get("assets") or []
                    if a.get("name") == MANIFEST_NAME + ".sig"), "")
        if not sig:
            raise RuntimeError(f"release {tag} isn't signed, and this server only takes signed releases")
        if not _release_verifier()(pub, manifest, _get(sig).decode("ascii", "replace")):
            raise RuntimeError(f"release {tag}'s signature doesn't match this server's release key; not updating")
    sums = {}
    for line in manifest.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            sums[parts[1].lstrip("*")] = parts[0]
    return tag, sums


def _release_verifier():
    """release_signature_ok from the installed hub (one copy of the signature code, in server/hub/02_crypto.py)."""
    text = open(path("stellai_hub.py"), encoding="utf-8").read()
    start = text.index("# ---- release signatures")
    end = text.index("# ---- end release signatures", start)
    ns = {}
    exec(compile(text[start:end], "release-signatures", "exec"), ns)   # noqa: S102 - Stella's own, checked code
    return ns["release_signature_ok"]


def _sha256(f):
    import hashlib
    h = hashlib.sha256()
    try:
        with open(f, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def update_dest(name):
    """Where a file of the release lives on this computer."""
    base = os.path.basename(name)
    if name in OWNER_FILES:
        return os.path.join(HERE, base) if base == "stellai_panel.py" else os.path.join(OWNER_DIR, base)
    return path(base)


def check_updates():
    """-> (plan {tag, sums, names}, newest version, note). Nothing is downloaded yet. Installs from before 0.39.0
    (no launcher.conf) skip the Linux scripts until the full setup has run once."""
    tag, sums = latest_release()
    note = ""
    names = list(UPDATE_FILES)
    if not os.path.exists(path("launcher.conf")):
        names = [n for n in names if not n.startswith("linux/")]
        note = "This install is from before 0.39.0: run Full setup once so everything can update."
    changed = [n for n in names if f"server/{n}" in sums and _sha256(update_dest(n)) != sums[f"server/{n}"]]
    return {"tag": tag, "sums": sums, "names": changed}, tag.lstrip("v"), note


def _check_file(name, data):
    if name.endswith(".py"):
        compile(data, name, "exec")
        return
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".sh", delete=False) as t:
        t.write(data)
    try:
        p = subprocess.run(["bash", "-n", t.name], capture_output=True, text=True, timeout=30)
    finally:
        os.remove(t.name)
    if p.returncode != 0:
        raise RuntimeError(f"{name} doesn't parse: {p.stderr.strip()[:200]}")


def install_updates(plan, say=print, only=None):
    """Downloads the files check_updates found (only those in `only`, if given), checks each one (checksum,
    parses, the hub's self-test) and puts it in place. -> names installed."""
    import hashlib
    done_names = []
    tag, sums = plan["tag"], plan["sums"]
    for name in plan["names"]:
        if only is not None and name not in only:
            continue
        base = os.path.basename(name)
        dest = update_dest(name)
        try:
            data = _get(f"{RAW_BASE}/{update_repo()}/{tag}/server/{name}")
            if hashlib.sha256(data).hexdigest() != sums.get(f"server/{name}"):
                raise RuntimeError(f"it doesn't match release {tag}'s checksum")
            _check_file(name, data)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            staged = dest + ".new"
            with open(staged, "wb") as f:
                f.write(data)
            if base == "stellai_hub.py":
                py = path("venv", "bin", "python")
                py = py if os.access(py, os.X_OK) else sys.executable
                p = subprocess.run([py, staged, "--self-test"], capture_output=True, text=True, timeout=300)
                if "self-test ok" not in p.stdout:
                    os.remove(staged)
                    raise RuntimeError("the new hub failed its self-test; keeping this one")
                if os.path.exists(dest):
                    shutil.copy2(dest, dest + ".bak")       # the launcher goes back to it if the new one won't start
            if name.endswith(".sh") or base == "stellai_panel.py":
                os.chmod(staged, 0o755)
            os.replace(staged, dest)
            done_names.append(base)
            say(f"Updated {base} ({tag})")
        except Exception as e:
            say(f"Couldn't update {base}: {e}")
    return done_names


def auto_update_on():
    return not os.path.exists(path("no-auto-update"))


def set_auto_update(on):
    if on:
        try:
            os.remove(path("no-auto-update"))
        except OSError:
            pass
    else:
        open(path("no-auto-update"), "w").close()


def proc_start_time(pid):
    """When a process started (seconds since the epoch), or 0."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/stat", encoding="utf-8") as f:
            btime = next(int(x.split()[1]) for x in f if x.startswith("btime"))
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return 0


def launcher_newer_than(pid):
    """True when start-server-network.sh was updated after this server started (Restart uses the new one)."""
    start = proc_start_time(pid)
    try:
        return bool(start) and os.path.getmtime(path(LAUNCHER)) > start + 2
    except OSError:
        return False


# The engine (llama.cpp): what's built (logs/engine-status.json, written by stellai-engine.sh as Stella) and the
# newest release on GitHub
def engine_status():
    return read_json(path("logs", "engine-status.json"), {})


def engine_latest():
    try:
        tag = json.loads(_get(f"{API_BASE}/repos/ggml-org/llama.cpp/releases/latest", timeout=20))["tag_name"]
        return int(tag.lstrip("b"))
    except Exception:
        return None


TERMINALS = (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--"]), ("mate-terminal", ["--"]),
             ("xfce4-terminal", ["-x"]), ("konsole", ["-e"]), ("kgx", ["--"]), ("xterm", ["-e"]))


def open_in_terminal(command):
    """Runs a shell command in a new terminal window that stays open at the end. -> True if one opened."""
    cmd = command + '; echo; read -r -p "Press Enter to close this window. " _'
    for term, flag in TERMINALS:
        if shutil.which(term):
            subprocess.Popen([term] + flag + ["bash", "-c", cmd], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


def ufw_enabled():
    try:
        return re.search(r"^ENABLED=yes", open("/etc/ufw/ufw.conf").read(), re.M) is not None
    except OSError:
        return None


def pair_code():
    """A one-time code for this computer's browser (the hub swaps it for the key), or "" on older hubs."""
    try:
        return json.loads(hub_request("POST", "/pair/code", timeout=5)).get("code", "")
    except Exception:
        return ""


def browser_url(avatar=False):
    code = pair_code()
    frag = f"code={code}" if code else f"key={urllib.parse.quote(api_key())}"
    return f"http://127.0.0.1:{HUB_PORT}/{'avatar' if avatar else ''}#{frag}"


def open_avatar_screen():
    url = browser_url(avatar=True)
    for b in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser"):
        if shutil.which(b):
            subprocess.Popen([b, f"--app={url}", "--start-fullscreen", "--autoplay-policy=no-user-gesture-required",
                              f"--user-data-dir={os.path.join(OWNER_DIR, 'avatar-browser')}", "--no-first-run"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
    subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# ---------------------------------------------------------------------------------------------- one window only
SOCK_NAME = f"\0stellai-panel-{os.getuid()}"


def tell_running_window():
    """True when a StellAI window is already open (it is asked to come to the front)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(SOCK_NAME)
        s.sendall(b"show")
        return True
    except OSError:
        return False
    finally:
        s.close()


# ---------------------------------------------------------------------------------------------- the window
class Panel:
    def __init__(self):
        import queue
        import tkinter as tk
        from tkinter import font as tkfont, ttk
        self.tk, self.ttk = tk, ttk
        self.q = queue.Queue()
        self.cfg = settings()
        self.lang = panel_language(self.cfg)
        self.cat = load_catalog(self.lang)
        self.advanced = bool(self.cfg.get("advanced", False))     # "Show more": every tool and the log
        self.iso = isolated()
        self.key = api_key()
        self.proc = None                 # the launcher, when this window started it (without Stella's own account)
        self.was_running = None
        self.running = False
        self.svc = ("inactive", "")
        self.states = {}
        self.flash = None
        self.busy = False                # a stop/start/tool is under way
        self.qr_img = None
        self.tails = {}
        self.pending = {}
        self.engine_new = None
        self.model_win = None

        self.root = tk.Tk(className="StellAI")
        self.root.title("StellAI")
        self.root.configure(bg=BG)
        h = min(900, max(600, self.root.winfo_screenheight() - 90))
        self.root.geometry(f"920x{h}")
        self.root.minsize(720, 600)
        fams = set(tkfont.families())
        cjk = {"ja": ("Noto Sans CJK JP", "Noto Sans JP"), "zh": ("Noto Sans CJK SC", "Noto Sans SC")}.get(self.lang, ())
        self.sans = next((f for f in cjk + ("Ubuntu", "Noto Sans", "Cantarell", "DejaVu Sans") if f in fams),
                         "TkDefaultFont")
        self.mono = next((f for f in ("Ubuntu Mono", "DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono")
                          if f in fams), "TkFixedFont")
        self._style()
        self._icon()

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        self._header(body)
        self._server_panel(body)
        self._connect_panel(body)
        self.more = tk.Frame(body, bg=BG)          # the tools and the log: shown with "Show more"
        self._tools_panel(self.more)
        self._log_panel(self.more)
        self._apply_view()

        self.tray = None
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if self.cfg.get("tray", True):
            threading.Thread(target=self._tray_start, daemon=True).start()
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._status_loop, daemon=True).start()
        self.root.after(100, self._pump)
        self.root.after(200, self._tail_tick)
        self.root.after(5000, self._update_tick)
        if self.cfg.get("start_on_open", True) and not server_running():
            self.root.after(400, self.start)

    # ---------------------------------------------------------------- look
    def _style(self):
        s = self.ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE, font=(self.sans, 10))
        s.configure("TButton", background=PANEL, foreground=TEXT, padding=(10, 5), borderwidth=1)
        s.map("TButton", background=[("active", LINE), ("disabled", BG)], foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=ACCENT, foreground=BG, font=(self.sans, 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#9BEEFF"), ("disabled", LINE)])
        s.configure("TCheckbutton", background=PANEL, foreground=TEXT, indicatorcolor=BG)
        s.map("TCheckbutton", background=[("active", PANEL)], indicatorcolor=[("selected", ACCENT)],
              foreground=[("disabled", MUTED)])
        s.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=TEXT, arrowcolor=ACCENT)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        s.configure("Vertical.TScrollbar", background=PANEL, troughcolor=BG, bordercolor=LINE, arrowcolor=MUTED)
        s.configure("Treeview", background=BG, fieldbackground=BG, foreground=TEXT, bordercolor=LINE, rowheight=24)
        s.configure("Treeview.Heading", background=PANEL, foreground=ACCENT)
        s.map("Treeview", background=[("selected", LINE)])

    def _icon(self):
        try:      # Stella's star as the window icon
            img = self.tk.PhotoImage(width=32, height=32)
            pts = [(16, 2), (18.5, 13.5), (30, 16), (18.5, 18.5), (16, 30), (13.5, 18.5), (2, 16), (13.5, 13.5)]
            for y in range(32):
                for x in range(32):
                    if _inside(x + 0.5, y + 0.5, pts):
                        img.put(ACCENT, (x, y))
            self.root.iconphoto(True, img)
            self._icon_img = img
        except Exception:
            pass

    def _header(self, parent):
        tk = self.tk
        h = tk.Frame(parent, bg=BG)
        h.pack(fill="x", pady=(0, 6))
        mark = tk.Canvas(h, width=26, height=26, bg=BG, highlightthickness=0)
        mark.create_polygon(13, 2, 15, 11, 24, 13, 15, 15, 13, 24, 11, 15, 2, 13, 11, 11, outline=ACCENT, fill="",
                            width=1.6, joinstyle="round")
        mark.pack(side="left", padx=(0, 6))
        tk.Label(h, text="STELLAI", bg=BG, fg=ACCENT, font=(self.sans, 18, "bold")).pack(side="left")
        mode = "Stella's own account" if self.iso else "runs as you"
        tk.Label(h, text=f"  server for Linux · {VERSION} · {mode}", bg=BG, fg=MUTED, font=(self.sans, 10)).pack(
            side="left", pady=(6, 0))

    def panel(self, parent, title, expand=False):
        tk = self.tk
        f = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        f.pack(fill="both" if expand else "x", expand=expand, pady=5)
        tk.Label(f, text=self.t(title).upper(), bg=PANEL, fg=ACCENT, font=(self.mono, 9, "bold")).pack(
            anchor="w", padx=12, pady=(7, 1))
        inner = tk.Frame(f, bg=PANEL)
        inner.pack(fill="both", expand=expand, padx=12, pady=(2, 9))
        return inner

    def t(self, text):
        """The text in this window's language (English when there's no translation)."""
        return self.cat.get(text, text) if self.cat else text

    def label(self, parent, text="", fg=TEXT, size=10, bold=False, **kw):
        return self.tk.Label(parent, text=self.t(text), bg=parent["bg"], fg=fg, justify="left", anchor="w",
                             font=(self.sans, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, text, cmd, accent=False, **pack):
        b = self.ttk.Button(parent, text=self.t(text), command=cmd, style="Accent.TButton" if accent else "TButton")
        b.pack(side="left", padx=(0, 6), **pack)
        return b

    # ---------------------------------------------------------------- panels
    def _server_panel(self, parent):
        tk = self.tk
        p = self.panel(parent, "Server")
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x")
        self.dots = {}
        for name, text in PARTS:
            f = tk.Frame(row, bg=PANEL)
            f.pack(side="left", padx=(0, 16))
            dot = tk.Label(f, text="●", bg=PANEL, fg=MUTED, font=(self.sans, 11))
            dot.pack(side="left")
            lab = self.label(f, f"{text}: off", size=9)
            lab.pack(side="left", padx=3)
            self.dots[name] = (dot, lab, text)
        btns = tk.Frame(p, bg=PANEL)
        btns.pack(fill="x", pady=(8, 0))
        self.start_btn = self.button(btns, "Start", self.toggle, accent=True)
        self.restart_btn = self.button(btns, "Restart", self.restart)
        self.button(btns, "Change model…", self.change_model)
        self.model_label = self.label(btns, model_conf().get("MODEL_LABEL", ""), fg=MUTED, size=9)
        self.model_label.pack(side="left", padx=6)
        self.state_label = self.label(p, "Checking…", fg=MUTED, size=10, wraplength=840)
        self.state_label.pack(anchor="w", pady=(8, 0))
        # the everyday buttons; everything else is under "Show more"
        easy = tk.Frame(p, bg=PANEL)
        easy.pack(fill="x", pady=(8, 0))
        if self.cfg.get("role") != "server":
            self.button(easy, "Web chat", self.open_chat)
            self.button(easy, "Avatar screen", self.open_avatar)
        self.button(easy, "Health check", self.health_check)
        self.button(easy, "Report a bug", self.report_bug)
        self.lang_var = tk.StringVar(value=LANGS[self.lang])
        lb = self.ttk.Combobox(easy, textvariable=self.lang_var, values=list(LANGS.values()), state="readonly", width=10)
        lb.pack(side="left", padx=(0, 6))
        lb.bind("<<ComboboxSelected>>", lambda e: self.set_language(self.lang_var.get()))
        self.more_btn = self.button(easy, "Show less" if self.advanced else "Show more", self.toggle_more)

    def _connect_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        p = self.panel(parent, "Connect your phone")
        grid = tk.Frame(p, bg=PANEL)
        grid.pack(fill="x")
        left = tk.Frame(grid, bg=PANEL)
        left.pack(side="left", fill="both", expand=True)
        self.qr_label = tk.Label(grid, bg=PANEL, fg=MUTED, font=(self.sans, 9))
        self.qr_label.pack(side="right", padx=(10, 0))
        self.label(left, "In the StellAI app: Settings, then Scan to connect, and scan this code. Or type the "
                         "address and key.", fg=MUTED, size=9, wraplength=540).pack(anchor="w")
        arow = tk.Frame(left, bg=PANEL)
        arow.pack(anchor="w", pady=(8, 2))
        self.label(arow, "Address:").pack(side="left")
        self.addr_var = tk.StringVar()
        self.addr_box = ttk.Combobox(arow, textvariable=self.addr_var, state="readonly", width=44)
        self.addr_box.pack(side="left", padx=6)
        self.addr_box.bind("<<ComboboxSelected>>", lambda e: self.refresh_qr())
        krow = tk.Frame(left, bg=PANEL)
        krow.pack(anchor="w", pady=(6, 0))
        self.label(krow, "API key:").pack(side="left")
        self.key_var = tk.StringVar(value="•" * 12)
        tk.Entry(krow, textvariable=self.key_var, state="readonly", readonlybackground=BG, fg=TEXT, width=34,
                 relief="flat", font=(self.mono, 10)).pack(side="left", padx=6)
        self.key_shown = False
        self.button(krow, "Show", self.toggle_key)
        self.button(krow, "Copy", lambda: self.copy(self.key, "API key copied"))
        self.button(krow, "Copy address", lambda: self.copy(self.current_url(), "Address copied"))
        if not self.key:
            self.label(left, "Can't read Stella's key yet: run the setup, or open this window from the menu (it "
                             "opens with her group).", fg=AMBER, size=9, wraplength=540).pack(anchor="w", pady=(4, 0))
        self.port_shown = llama_port()
        self.refresh_addresses()

    def _tools_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        p = self.panel(parent, "Open and tools")
        r1 = tk.Frame(p, bg=PANEL)
        r1.pack(fill="x")
        self.hub_btns = []
        if self.cfg.get("role") != "server":
            self.hub_btns += [self.button(r1, "Web chat", self.open_chat),
                              self.button(r1, "Avatar screen", self.open_avatar)]
        self.button(r1, "Avatar files", lambda: self.open_folder(path("avatar", "bin")))
        self.button(r1, "Data folder", lambda: self.open_folder(LLM_DIR))
        self.button(r1, "Logs folder", lambda: self.open_folder(path("logs")))
        r2 = tk.Frame(p, bg=PANEL)
        r2.pack(fill="x", pady=(6, 0))
        self.tool_btns = [
            self.button(r2, "Health check", self.health_check),
            self.button(r2, "Speed test", self.speed_test),
            self.button(r2, "Back up now", self.backup_now),
            self.button(r2, "Restore backup…", self.restore_backup),
            self.button(r2, "New API key…", self.new_key),
            self.button(r2, "Firewall", self.firewall),
        ]
        r4 = tk.Frame(p, bg=PANEL)
        r4.pack(fill="x", pady=(8, 0))
        self.check_btn = self.button(r4, "Check for updates", lambda: self.check_for_updates(quiet=False))
        self.update_btn = self.button(r4, "Update now", self.update_now)
        self.update_btn.state(["disabled"])
        self.button(r4, "Extras…", self.extras)
        self.button(r4, "Full setup…", self.full_setup)
        self.update_label = self.label(r4, f"Version {VERSION}", fg=MUTED, size=9, wraplength=420)
        self.update_label.pack(side="left", padx=6)
        r5 = tk.Frame(p, bg=PANEL)
        r5.pack(fill="x", pady=(6, 0))
        self.engine_btn = self.button(r5, "Update engine", self.update_engine)
        self.engine_label = self.label(r5, "Engine: checking…", fg=MUTED, size=9, wraplength=640)
        self.engine_label.pack(side="left", padx=6)
        # Starseed (0.61): her own trainable model, installed and updated by StellAI itself
        r6 = tk.Frame(p, bg=PANEL)
        r6.pack(fill="x", pady=(6, 0))
        self.starseed_btn = self.button(r6, "Install Starseed", self.install_starseed)
        self.starseed_open = self.button(r6, "Open Starseed", self.open_starseed)
        self.starseed_open.state(["disabled"])
        self.starseed_label = self.label(r6, "Starseed: checking…", fg=MUTED, size=9, wraplength=560)
        self.starseed_label.pack(side="left", padx=6)
        self.root.after(4000, self.check_starseed)
        r3 = tk.Frame(p, bg=PANEL)
        r3.pack(fill="x", pady=(6, 0))
        self.open_var = tk.BooleanVar(value=bool(self.cfg.get("start_on_open", True)))
        ttk.Checkbutton(r3, text="Start Stella when this window opens", variable=self.open_var,
                        command=lambda: save_settings(start_on_open=self.open_var.get())).pack(side="left")
        if service_installed():
            self.boot_var = tk.BooleanVar(value=boot_enabled())
            ttk.Checkbutton(r3, text="Start Stella when the computer starts", variable=self.boot_var,
                            command=self.toggle_boot).pack(side="left", padx=(16, 0))
        else:
            self.login_var = tk.BooleanVar(value=os.path.exists(AUTOSTART))
            ttk.Checkbutton(r3, text="Start Stella when I log in", variable=self.login_var,
                            command=lambda: set_autostart(self.login_var.get())).pack(side="left", padx=(16, 0))
        self.auto_var = tk.BooleanVar(value=auto_update_on())
        cb = ttk.Checkbutton(r3, text="Install updates automatically", variable=self.auto_var,
                             command=lambda: set_auto_update(self.auto_var.get()))
        cb.pack(side="left", padx=(16, 0))
        if self.iso:
            cb.state(["disabled"])     # a file in her folder: the setup's Extras changes it (or touch no-auto-update)

    def _log_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        p = self.panel(parent, "Log", expand=True)
        top = tk.Frame(p, bg=PANEL)
        top.pack(fill="x", pady=(0, 6))
        self.sources = {"Server (Stella's model and the hub)": path("logs", "server.log"),
                        "Stella's tools (updates, engine, speed test)": path("logs", "tools.log"),
                        "This window (health check, backups)": WINDOW_LOG,
                        "Voice (Whisper)": log_file("whisper"), "Helper model": log_file("helper"),
                        "File search": log_file("embed")}
        if not self.iso:      # everything runs as you: one tools log
            self.sources.pop("Stella's tools (updates, engine, speed test)")
            self.sources["This window (tools, updates, health check)"] = self.sources.pop(
                "This window (health check, backups)")
        self.source_var = tk.StringVar(value=next(iter(self.sources)))
        box = ttk.Combobox(top, textvariable=self.source_var, values=list(self.sources), state="readonly", width=38)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self.show_source(self.source_var.get()))
        self.follow_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Follow", variable=self.follow_var).pack(side="left", padx=10)
        self.button(top, "Copy log", self.copy_log)
        self.button(top, "Copy last 200 lines", lambda: self.copy_log(200))
        self.button(top, "Copy selection", self.copy_selection)

        frame = tk.Frame(p, bg=BG)
        frame.pack(fill="both", expand=True)
        self.text = tk.Text(frame, bg=BG, fg=TEXT, relief="flat", font=(self.mono, 9), wrap="char",
                            insertbackground=TEXT, selectbackground=LINE, selectforeground=TEXT, height=14,
                            padx=6, pady=4, undo=False)
        bar = ttk.Scrollbar(frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("warn", foreground=AMBER)
        self.text.tag_configure("bad", foreground=RED)
        self.text.tag_configure("note", foreground=MUTED)
        # Read-only, but selectable and copyable with the mouse, Ctrl+C and the right-click menu
        self.text.bind("<Key>", self._text_key)
        self.text.bind("<Button-1>", lambda e: self.text.focus_set())
        self.text.bind("<Button-2>", lambda e: "break")               # no middle-click paste into the log
        menu = tk.Menu(self.root, tearoff=0, bg=PANEL, fg=TEXT, activebackground=LINE, activeforeground=TEXT)
        menu.add_command(label="Copy", command=self.copy_selection)
        menu.add_command(label="Select all", command=lambda: self.text.tag_add("sel", "1.0", "end-1c"))
        menu.add_command(label="Copy the whole log", command=self.copy_log)
        self.text.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.show_source(self.source_var.get())

    def source_named(self, start):
        return next(n for n in self.sources if n.startswith(start))

    # ---------------------------------------------------------------- log view
    def _text_key(self, e):
        ctrl = e.state & 0x4
        if ctrl and e.keysym.lower() == "c":
            self.copy_selection()
        elif ctrl and e.keysym.lower() == "a":
            self.text.tag_add("sel", "1.0", "end-1c")
        elif e.keysym in ("Up", "Down", "Prior", "Next", "Home", "End", "Left", "Right"):
            return None
        return "break"

    def show_source(self, name):
        self.source_var.set(name)
        self.tails[name] = LogTail(self.sources[name])
        self.text.delete("1.0", "end")
        if not os.path.exists(self.sources[name]):
            self.text.insert("end", "(nothing here yet)\n", "note")
        self._tail_once(force_end=True)

    def _tail_tick(self):
        self._tail_once()
        self.root.after(500, self._tail_tick)

    def _tail_once(self, force_end=False):
        name = self.source_var.get()
        tail = self.tails.get(name)
        if not tail:
            return
        restart, text = tail.poll()
        if restart:
            self.text.delete("1.0", "end")
        if text:
            at_end = self.text.yview()[1] > 0.999
            for line in text.split("\n")[:-1]:
                if is_qr_line(line):
                    continue
                line = clean_line(line, self.key)
                self.text.insert("end", line + "\n", line_kind(line))
            n = int(self.text.index("end-1c").split(".")[0])
            if n > 8000:
                self.text.delete("1.0", f"{n - 8000}.0")
            if force_end or (self.follow_var.get() and (at_end or restart)):
                self.text.see("end")
        elif force_end:
            self.text.see("end")

    def copy_log(self, last=None):
        f = self.sources[self.source_var.get()]
        text = clean_text(read_whole(f), self.key).rstrip("\n")
        if not text:
            return self.note("The log is empty.")
        if last:
            text = "\n".join(text.split("\n")[-last:])
        self.copy(text + "\n", f"Copied {'the last ' + str(last) + ' lines' if last else 'the whole log'} "
                               f"({len(text.splitlines())} lines). Paste it before closing this window.")

    def copy_selection(self):
        try:
            text = self.text.get("sel.first", "sel.last")
        except self.tk.TclError:
            return self.note("Select some lines first (or use Copy log).")
        self.copy(text, "Copied the selected lines.")

    def copy(self, text, msg):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.note(msg)

    def note(self, msg, color=MUTED):
        self.flash = (msg, color, time.time())
        self._show_state()

    # ---------------------------------------------------------------- connect
    def refresh_addresses(self):
        opts = [f"{u}   ({n})" for u, n in addresses(llama_port())]
        self.addr_box.config(values=opts)
        if self.addr_var.get() not in opts:
            self.addr_var.set(opts[0])
        self.refresh_qr()

    def current_url(self):
        return self.addr_var.get().split()[0] if self.addr_var.get() else ""

    def toggle_key(self):
        self.key_shown = not self.key_shown
        self.key_var.set(self.key if self.key_shown else "•" * 12)

    def refresh_qr(self):
        if not shutil.which("qrencode"):
            self.qr_label.config(text="No QR code:\ninstall qrencode", image="")
            return
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            subprocess.run(["qrencode", "-t", "PNG", "-s", "4", "-m", "2", "-o", tmp,
                            pair_link(self.current_url(), self.key)], check=True, timeout=10)
            self.qr_img = self.tk.PhotoImage(file=tmp)
            self.qr_label.config(image=self.qr_img, text="")
        except Exception as e:
            self.qr_label.config(text=f"QR code unavailable\n{e}"[:80], image="")
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    # ---------------------------------------------------------------- server control
    def toggle(self):
        if self.busy:
            return
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self, then=None):
        if self.busy:
            return
        if self.iso or service_installed():
            def go():
                ok, err = svc_run("start", "stellai", block=False)
                if not ok:
                    raise RuntimeError(err or "systemctl start stellai didn't work")
                self.q.put(lambda: self.show_source(self.source_named("Server")))
            return self._bg("Starting Stella…", go, then)
        if not os.path.exists(path(LAUNCHER)):
            return self.note(f"{path(LAUNCHER)} is missing: run the setup again.", RED)

        def go():
            proc = start_server()
            if proc:
                self.proc = proc
                threading.Thread(target=proc.wait, daemon=True).start()     # no zombie when it ends
            self.q.put(lambda: self.show_source(self.source_named("Server")))
        self._bg("Starting Stella…", go, then)

    def stop(self, then=None):
        def go():
            if self.iso or service_installed():
                ok, err = svc_run("stop", "stellai")
                if not ok:
                    raise RuntimeError(err or "systemctl stop stellai didn't work")
            else:
                stop_server()
        self._bg("Stopping Stella…", go, then)

    def restart(self):
        self.stop(then=self.start)

    def toggle_boot(self):
        want = self.boot_var.get()

        def go():
            ok, err = set_boot_enabled(want)
            if not ok:
                self.q.put(lambda: (self.boot_var.set(not want), self.note(f"Not changed: {err}", AMBER)))
        self._bg("Changing start-up…", go)

    def _bg(self, msg, fn, then=None):
        """Runs fn off the window's thread, with the buttons disabled; then `then` (on the window's thread)."""
        self.busy = True
        self.note(msg)
        self._buttons()

        def run():
            try:
                fn()
            except Exception as e:
                what = msg.rstrip("\u2026")
                self.q.put(lambda err=e: self.note(f"{what} didn't work: {err}", RED))
            self.q.put(self._done_bg)
            if then:
                self.q.put(lambda: self.root.after(600, then))
        threading.Thread(target=run, daemon=True).start()

    def _done_bg(self):
        self.busy = False
        if self.flash and self.flash[1] != RED:
            self.flash = None
        self._buttons()
        self._status_now()

    # ---------------------------------------------------------------- status
    def _status_loop(self):
        while True:
            self._status_work()
            time.sleep(2)

    def _status_work(self):
        try:
            svc = svc_state() if (self.iso or service_installed()) else ("", "")
            running = svc[0] in ("active", "activating", "reloading") if svc[0] else bool(server_pid())
            st = part_states(llama_port(), running)
            eng = svc_state("stellai-engine")[0] if self.iso else ""
            self.q.put(lambda: self._apply_status(running, svc, st, eng))
        except Exception as e:
            print("StellAI window: status:", e, file=sys.stderr)

    def _status_now(self):
        threading.Thread(target=self._status_work, daemon=True).start()

    def _apply_status(self, running, svc, st, eng=""):
        stopped_now = self.was_running and not running
        self.running, self.svc, self.states = running, svc, st
        self.was_running = running
        self.engine_running = eng in ("active", "activating")
        colors = {"on": GREEN, "loading": AMBER, "starting": AMBER, "off": MUTED}
        for name, (dot, lab, text) in self.dots.items():
            s = st.get(name, "off")
            dot.config(fg=colors[s])
            lab.config(text=f"{text}: {s}")
        self.model_label.config(text=model_conf().get("MODEL_LABEL", ""))
        if llama_port() != self.port_shown:            # the model moved to another port
            self.port_shown = llama_port()
            self.refresh_addresses()
        if not self.key:
            self.key = api_key()
        crashed = (svc[0] == "failed") or (svc[1] == "auto-restart")
        ex = last_exit()
        if (stopped_now or crashed) and ((ex and ex[0] == "crashed") or crashed) and not self.busy:
            if not getattr(self, "_told_crash", False):
                self._told_crash = True       # stay in view: the server log at the error, come to the front
                self.show_source(self.source_named("Server"))
                self.root.deiconify()
                self.root.lift()
                self.root.bell()
        elif running and st.get("model") == "on":
            self._told_crash = False
        self._buttons()
        self._show_state()
        self._show_engine()

    def _show_state(self):
        if self.flash and time.time() - self.flash[2] < (12 if self.flash[1] == RED else 6):
            return self.state_label.config(text=self.flash[0], fg=self.flash[1])
        svc = self.svc
        if svc[1] == "auto-restart":
            return self.state_label.config(text="Stella stopped and starts again in a moment (the log below shows "
                                                "why she stopped).", fg=AMBER)
        if self.running:
            if self.iso:
                where = "as Stella's own account (closing this window leaves her running)"
            elif service_installed():
                where = "as the StellAI service"
            else:
                where = "in the background: closing this window leaves Stella running"
            pid = server_pid()
            if pid and launcher_newer_than(pid):
                where += ". A newer launcher is installed: Restart to use it"
            m = self.states.get("model")
            if m == "on":
                txt, fg = f"Running {where}.", GREEN
            elif m == "loading":
                txt, fg = f"Loading Stella's model… (running {where})", AMBER
            else:
                txt, fg = f"Starting… (running {where})", AMBER
            return self.state_label.config(text=txt, fg=fg)
        ex = last_exit()
        if svc[0] == "failed" or (ex and ex[0] == "crashed"):
            word, code = (ex[0], ex[1]) if ex else ("crashed", "?")
            return self.state_label.config(text=describe_exit("crashed", code), fg=RED)
        if ex:
            return self.state_label.config(text=describe_exit(ex[0], ex[1]), fg=MUTED)
        self.state_label.config(text="Stopped. Press Start.", fg=MUTED)

    def _buttons(self):
        state = ["disabled"] if self.busy else ["!disabled"]
        self.start_btn.config(text="Stop" if self.running else "Start")
        self.start_btn.state(state)
        self.restart_btn.state(["disabled"] if self.busy or not self.running else ["!disabled"])
        for b in self.tool_btns:
            b.state(state)
        hub_on = self.states.get("hub") == "on"
        for b in self.hub_btns:                 # nothing to open while she's stopped
            b.state(["!disabled"] if hub_on else ["disabled"])

    # ---------------------------------------------------------------- tools
    def tool_log(self, text):
        os.makedirs(os.path.dirname(WINDOW_LOG), exist_ok=True)
        with open(WINDOW_LOG, "a", encoding="utf-8") as f:
            f.write(clean_text(text, self.key))

    def _tool_start(self, title, stellas=False):
        """A tool's heading in the window's log, and that log in view (Stella's tools log for her services)."""
        if stellas and self.iso:
            name = self.source_named("Stella's tools")
        else:
            self.tool_log(f"\n=== {title}  {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            name = self.source_named("This window")
        if self.source_var.get() != name:
            self.show_source(name)

    def run_tool(self, argv, stdin_text=None):
        """Runs a program and puts its output in the window's log as it comes. -> exit code (off the UI thread)."""
        try:
            p = subprocess.Popen(argv, cwd=LLM_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as e:
            self.tool_log(f"Couldn't run {argv[0]}: {e}\n")
            return 127
        if stdin_text:
            p.stdin.write(stdin_text)
        p.stdin.close()
        for line in p.stdout:
            self.tool_log(line)
        code = p.wait()
        self.tool_log(f"(finished: {'OK' if code == 0 else 'exit code ' + str(code)})\n")
        return code

    def run_stella_tool(self, unit, legacy_argv, stdin_text=None):
        """A tool of Stella's: her service (output in her tools log), or, without her own account, the script."""
        if self.iso:
            ok, err = svc_run("start", unit)
            if not ok:
                self.tool_log(f"{unit} didn't run: {err}\n")
                self.q.put(lambda: self.show_source(self.source_named("This window")))
            return 0 if ok else 1
        return self.run_tool(legacy_argv, stdin_text)

    def _while_stopped(self, title, fn):
        """Stops Stella if she runs, does fn, and starts her again if she was running."""
        was = self.running

        def work():
            if was:
                if self.iso or service_installed():
                    svc_run("stop", "stellai")
                else:
                    self.tool_log("Stopping Stella first…\n")
                    stop_server()
            fn()
        self._tool_start(title, stellas=True)
        self._bg(f"{title}…", work, self.start if was else None)

    # ---------------------------------------------------------------- simple view, language, bug reports (0.44)
    def _apply_view(self):
        if self.advanced:
            self.more.pack(fill="both", expand=True)
        else:
            self.more.pack_forget()
        if hasattr(self, "more_btn"):
            self.more_btn.config(text=self.t("Show less" if self.advanced else "Show more"))

    def toggle_more(self):
        self.advanced = not self.advanced
        save_settings(advanced=self.advanced)
        self._apply_view()

    def set_language(self, name):
        code = next((k for k, v in LANGS.items() if v == name), "en")
        save_settings(lang=code)
        if code != self.lang:
            try:     # Stella answers in it too (the server keeps its own choice; it's the same one here)
                hub_request("POST", "/language", timeout=10, body={"lang": code})
            except Exception:
                pass
            self.root.destroy()       # the window opens again in the new language (Stella keeps running)
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

    def report_bug(self):
        """Description and screenshots, made into a zip by the server, then your own email app sends it."""
        tk, ttk = self.tk, self.ttk
        from tkinter import filedialog
        w = tk.Toplevel(self.root, bg=BG)
        w.title(self.t("Report a bug"))
        w.geometry("620x520")
        f = tk.Frame(w, bg=BG)
        f.pack(fill="both", expand=True, padx=14, pady=12)
        self.label(f, "What happened?", bold=True).pack(anchor="w")
        self.label(f, "What did you do, what did you expect, and what happened instead?", fg=MUTED, size=9,
                   wraplength=580).pack(anchor="w")
        box = tk.Text(f, height=10, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", wrap="word",
                      font=(self.sans, 10))
        box.pack(fill="both", expand=True, pady=6)
        shots = []
        shots_label = self.label(f, "", fg=MUTED, size=9, wraplength=580)

        def add():
            for p in filedialog.askopenfilenames(parent=w, title=self.t("Add screenshots"),
                                                 initialdir=os.path.expanduser("~/Pictures"),
                                                 filetypes=[("Pictures", "*.png *.jpg *.jpeg *.webp"), ("All", "*")]):
                if len(shots) < 6:
                    shots.append(p)
            shots_label.config(text="\n".join(os.path.basename(s) for s in shots))
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        self.button(row, "Add screenshots", add)
        shots_label.pack(anchor="w", pady=(4, 0))
        diag = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text=self.t("Include diagnostics (health check and recent log, keys removed)"),
                        variable=diag).pack(anchor="w", pady=(6, 0))
        self.label(f, "Nothing is sent until you press Send in your email app.", fg=MUTED, size=9,
                   wraplength=580).pack(anchor="w", pady=(6, 0))
        status = self.label(f, "", fg=AMBER, size=9, wraplength=580)
        status.pack(anchor="w")
        go_row = tk.Frame(f, bg=BG)
        go_row.pack(fill="x", pady=(8, 0))

        def go():
            text = box.get("1.0", "end").strip()
            if not text and not shots:
                return status.config(text=self.t("What happened?"))

            def work():
                try:
                    import base64
                    body = {"description": text, "diagnostics": diag.get(), "format": "json",
                            "device": f"StellAI window {VERSION} on {platform.platform()}"[:120], "version": VERSION,
                            "shots": [{"name": os.path.basename(s), "data": base64.b64encode(open(s, "rb").read()).decode()}
                                      for s in shots]}
                    r = json.loads(hub_request("POST", "/support/report", timeout=120, body=body))
                    out = os.path.join(os.path.expanduser("~"), time.strftime("stellai-report-%Y%m%d-%H%M%S.zip"))
                    with open(out, "wb") as fh:
                        fh.write(base64.b64decode(r["zip"]))
                    how = send_report_email(out, r["subject"], r["body"] + f"\n(Attach: {out})\n", r.get("email") or SUPPORT_EMAIL)
                    msg = (f"Report saved: {out}. " + ("Your email app opened with it attached." if how == "attached" else
                           "Your email app opened: drag the report file from the folder that opened into the email."))
                    self.q.put(lambda: (status.config(text=msg, fg=GREEN), self.note(msg)))
                except Exception as e:      # the report is made by the server, with its health check and log
                    err = f"StellAI Server has to be running to make the report ({e})."
                    self.q.put(lambda: status.config(text=err, fg=RED))
            threading.Thread(target=work, daemon=True).start()
        self.button(go_row, "Make the report", go, accent=True)
        self.button(go_row, "Close", w.destroy)

    def health_check(self):
        if not self.advanced:          # its answer goes to the log, under "Show more"
            self.toggle_more()
        self._tool_start("Health check")

        def work():
            try:
                self.tool_log(hub_request("GET", "/doctor?format=text") + "\n")
            except Exception as e:
                self.tool_log(f"StellAI Server isn't answering on port {HUB_PORT} ({e}).\n"
                              "Start it with Start; if it stops again, the Server log says why.\n")
        self._bg("Running the health check…", work)

    def backup_now(self):
        self._tool_start("Back up now")

        def work():
            try:
                d = json.loads(hub_request("POST", "/backups", timeout=600))
                self.tool_log(f"Backup saved: {path('backups', d.get('file', '?'))}\n")
            except Exception as e:
                self.tool_log(f"Backup failed ({e}). StellAI Server has to be running.\n")
        self._bg("Backing up…", work)

    def speed_test(self):
        from tkinter import messagebox
        if not messagebox.askyesno("StellAI", "The speed test loads Stella's model a few times to find the fastest "
                                              "settings (a few minutes). Stella is stopped meanwhile and started "
                                              "again afterwards.\n\nRun it now?"):
            return
        self._while_stopped("Speed test", lambda: self.run_stella_tool("stellai-tune",
                                                                       ["bash", path("stellai-tune.sh")]))

    def new_key(self):
        from tkinter import messagebox
        if not messagebox.askyesno("StellAI", "Make a new API key?\n\nEvery phone, tablet and browser has to be "
                                              "paired again afterwards (scan the new QR code). Use it when a device "
                                              "is lost or the key may have been seen."):
            return

        def work():
            self.run_stella_tool("stellai-newkey", ["bash", path("stellai-new-key.sh"), "--yes"])
            self.key = api_key()
            self.q.put(lambda: (self.key_var.set(self.key if self.key_shown else "•" * 12), self.refresh_qr()))
        self._while_stopped("New API key", work)

    def restore_backup(self):
        from tkinter import filedialog, messagebox
        f = filedialog.askopenfilename(title="Backup to restore", initialdir=path("backups"),
                                       filetypes=[("StellAI backups", "stellai-backup-*.zip"), ("Zip files", "*.zip")])
        if not f:
            return
        if self.iso and os.path.dirname(os.path.abspath(f)) != os.path.abspath(path("backups")):
            return messagebox.showinfo("StellAI", f"Pick a backup in {path('backups')} (Stella's account can only "
                                                  "read her own folder). Copy other backups there first.")
        if not messagebox.askyesno("StellAI", f"Put this backup back?\n\n{os.path.basename(f)}\n\n"
                                              "Chats and memories go back to how they were then."):
            return
        if self.iso:
            unit = subprocess.run(["systemd-escape", "--template=stellai-restore@.service", os.path.basename(f)],
                                  capture_output=True, text=True).stdout.strip()
            self._while_stopped("Restore backup", lambda: self.run_stella_tool(unit, []))
        else:
            self._while_stopped("Restore backup", lambda: self.run_tool(["bash", path("stellai-restore.sh"), f]))

    def firewall(self):
        from tkinter import messagebox
        tool = shutil.which("pkexec")
        on = ufw_enabled()
        enable = on is False and messagebox.askyesno(
            "StellAI", "The firewall is off: every network this computer joins can reach Stella's ports (the API key "
                       "still protects her).\n\nTurn it on? Only your Tailscale devices, and Stella's ports and SSH "
                       "from your home network, can then reach this computer. (Asks for your password.)")
        self._tool_start("Firewall")

        def work():
            if not tool:
                self.tool_log("pkexec isn't installed. In a terminal: sudo " +
                              (ROOT_HELPER + " firewall" if os.path.exists(ROOT_HELPER) else path("stellai-firewall.sh")) + "\n")
                return
            self.tool_log("Asking for your password to update the firewall…\n")
            if os.path.exists(ROOT_HELPER):           # root's own copy (never a file in Stella's folder)
                self.run_tool([tool, ROOT_HELPER, "enable-firewall" if enable else "firewall"])
            elif not self.iso:
                self.run_tool([tool, path("stellai-firewall.sh")])
            else:
                self.tool_log("Root's helper is missing: run the full setup once.\n")
        self._bg("Updating the firewall…", work)

    # ---------------------------------------------------------------- change model
    def change_model(self):
        tk, ttk = self.tk, self.ttk
        if self.model_win is not None and self.model_win.winfo_exists():
            return self.model_win.lift()
        if self.states.get("hub") != "on":
            return self.note("Start Stella first: the model list comes from her.", AMBER)
        w = self.model_win = tk.Toplevel(self.root, bg=BG)
        w.title("Stella's model")
        w.geometry("820x480")
        info = self.label(w, "Models that fit this computer (the same list as the phone app's Server screen). "
                             "Switching takes about a minute; chats are kept.", fg=MUTED, size=9, wraplength=780)
        info.configure(bg=BG)
        info.pack(anchor="w", padx=12, pady=(10, 6))
        cols = ("model", "size", "state")
        tree = ttk.Treeview(w, columns=cols, show="headings", selectmode="browse", height=12)
        for c, t, wd in (("model", "Model", 470), ("size", "Size", 80), ("state", "", 220)):
            tree.heading(c, text=t)
            tree.column(c, width=wd, anchor="w")
        tree.pack(fill="both", expand=True, padx=12)
        about = self.label(w, "", fg=MUTED, size=9, wraplength=780)
        about.configure(bg=BG)
        about.pack(anchor="w", padx=12, pady=(6, 0))
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", padx=12, pady=10)
        rows = {}

        def act(kind):
            sel = tree.selection()
            if not sel:
                return
            key = sel[0]

            def go():
                try:
                    r = json.loads(self._hub_post("/server/model" if kind == "switch" else "/server/download",
                                                  {"key": key}))
                    msg = r.get("message") or r.get("error") or ""
                except Exception as e:
                    msg = str(e)
                self.q.put(lambda: about.config(text=msg))
            threading.Thread(target=go, daemon=True).start()
        sw = self.button(row, "Switch to it", lambda: act("switch"), accent=True)
        dl = self.button(row, "Download", lambda: act("download"))
        self.button(row, "Close", w.destroy)

        def on_select(_=None):
            sel = tree.selection()
            m = rows.get(sel[0]) if sel else None
            if not m:
                return
            about.config(text=m.get("about", ""))
            sw.state(["!disabled"] if m.get("installed") and not m.get("current") else ["disabled"])
            dl.state(["!disabled"] if not m.get("installed") and not (m.get("download") or {}).get("state") ==
                     "downloading" else ["disabled"])
        tree.bind("<<TreeviewSelect>>", on_select)

        def refresh():
            if not w.winfo_exists():
                return

            def get():
                try:
                    st = json.loads(hub_request("GET", "/server", timeout=20))
                except Exception as e:
                    st = {"error": str(e), "models": []}
                self.q.put(lambda: show(st))
            threading.Thread(target=get, daemon=True).start()
            w.after(3000, refresh)

        def show(st):
            if not w.winfo_exists():
                return
            sel = tree.selection()
            for m in st.get("models") or []:
                d = m.get("download") or {}
                if m.get("current"):
                    state = "in use"
                elif d.get("state") == "downloading":
                    state = f"downloading {int(100 * d.get('done', 0) / max(1, d.get('total', 0) or 1))}%"
                elif d.get("state") == "failed" or d.get("error"):
                    state = "download failed"
                elif m.get("installed"):
                    state = "downloaded"
                else:
                    state = ""
                vals = (m.get("label", m["key"]), f"{m.get('size_gb', 0):g} GB", state)
                rows[m["key"]] = m
                if tree.exists(m["key"]):
                    tree.item(m["key"], values=vals)
                else:
                    tree.insert("", "end", iid=m["key"], values=vals)
            if st.get("error") and not rows:
                about.config(text="Couldn't get the list: " + st["error"])
            if sel:
                on_select()
        refresh()

    def _hub_post(self, route, data):
        req = urllib.request.Request(f"http://127.0.0.1:{HUB_PORT}{route}", method="POST",
                                     data=json.dumps(data).encode(),
                                     headers={"Authorization": "Bearer " + api_key(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.read().decode("utf-8", "replace")

    # ---------------------------------------------------------------- updates
    def _update_tick(self):
        self.check_for_updates(quiet=True)
        self.check_engine()
        self.root.after(6 * 3600 * 1000, self._update_tick)

    def check_for_updates(self, quiet=True):
        if not quiet:
            self.update_label.config(text="Checking GitHub…", fg=MUTED)

        def work():
            try:
                plan, version, note = check_updates()
                self.q.put(lambda: self._show_updates(plan, version, note))
            except Exception as e:
                msg = f"Version {VERSION} · couldn't check for updates ({e})"[:160]
                self.q.put(lambda: self.update_label.config(text=msg, fg=MUTED if quiet else AMBER))
        threading.Thread(target=work, daemon=True).start()

    def _show_updates(self, plan, version, note):
        self.pending = plan
        names = plan.get("names", [])
        if names:
            newer = f"{version} is out" if version and version != VERSION else "newer files are out"
            text, fg = f"Version {VERSION} · {newer} ({len(names)} files): Update now takes a few seconds.", ACCENT
            self.update_btn.state(["!disabled"])
        else:
            text, fg = f"Version {VERSION} · up to date (checked {time.strftime('%H:%M')})", MUTED
            self.update_btn.state(["disabled"])
        if note:
            text, fg = text + "  " + note, AMBER
        self.update_label.config(text=text, fg=fg)

    def update_now(self):
        plan = self.pending
        if not plan or not plan.get("names"):
            return
        result = {}
        self._tool_start("Update")

        def work():
            self.tool_log(f"Release {plan['tag']} ({update_repo()})\n")
            if self.iso:      # yours here; hers through her update service
                result["mine"] = install_updates(plan, lambda m: self.tool_log(m + "\n"), only=OWNER_FILES)
                if any(n in SERVER_FILES for n in plan["names"]):
                    self.tool_log("Stella's files: her update service (see Stella's tools log)…\n")
                    ok, err = svc_run("start", "stellai-update")
                    self.tool_log("Done.\n" if ok else f"Her update service didn't run: {err}\n")
                    result["hers"] = ok
            else:
                result["mine"] = install_updates(plan, lambda m: self.tool_log(m + "\n"))
            self.tool_log("Finished.\n")

        def after():
            self.pending = {}
            self.update_btn.state(["disabled"])
            self.check_for_updates(quiet=True)
            names = set(result.get("mine", []))
            self._after_update(names, server=result.get("hers") or bool(names & {"stellai_hub.py", "stellai_tune.py",
                                                                                  LAUNCHER}))
        self._bg("Updating…", work, after)

    def _after_update(self, names, server=False):
        from tkinter import messagebox
        if self.running and server and messagebox.askyesno(
                "StellAI", "Updated. Restart Stella now to use the new version? (Chats are kept; phones reconnect "
                           "by themselves.)"):
            self.restart()
        if "stellai_panel.py" in names and messagebox.askyesno(
                "StellAI", "This window was updated too. Reopen it now? (Stella keeps running.)"):
            self.root.after(1500, self._reopen)

    def _reopen(self):
        self.root.destroy()
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

    # The engine
    def check_engine(self):
        def work():
            latest = engine_latest()
            self.q.put(lambda: (setattr(self, "engine_new", latest), self._show_engine()))
        threading.Thread(target=work, daemon=True).start()

    def _show_engine(self):
        st = engine_status()
        built = st.get("llama_built")
        latest = self.engine_new or st.get("llama_latest")
        rolled = os.path.exists(path("logs", "engine-rollback"))
        if getattr(self, "engine_running", False):
            text, fg = "Engine: building the new llama.cpp (Stella keeps running; Stella's tools log shows progress)", AMBER
            self.engine_btn.state(["disabled"])
        else:
            self.engine_btn.state(["!disabled"])
            if built and latest and latest > built:
                text, fg = f"Engine: llama.cpp b{built} · b{latest} is out (built here in the background, " \
                           f"10-30 minutes; switched in only if it works)", ACCENT
            elif built:
                text, fg = f"Engine: llama.cpp b{built} ({st.get('backend') or 'cpu'})" + \
                           (" · the newest" if latest and latest <= built else ""), MUTED
            else:
                text, fg = "Engine: llama.cpp (version not known yet: Update engine checks it)", MUTED
            if st.get("state") == "failed" and st.get("message"):
                text, fg = text + f" · last update: {st['message']}", AMBER
            elif rolled:
                text += " · an update was rolled back (see Stella's tools log)"
        self.engine_label.config(text=text, fg=fg)

    def update_engine(self):
        from tkinter import messagebox
        if not messagebox.askyesno("StellAI", "Build the newest llama.cpp (and whisper.cpp for voice) for this "
                                              "computer?\n\nIt builds next to the current engine while Stella keeps "
                                              "running (10-30 minutes, longer on a hard drive), then her model "
                                              "reloads on it. If it doesn't build or doesn't work, she keeps the "
                                              "current one by herself."):
            return
        if self.iso:
            self._tool_start("Update engine", stellas=True)
            ok, err = svc_run("start", "stellai-engine", block=False)
            if not ok:
                self.note(f"The engine update didn't start: {err}", RED)
            self._status_now()
        else:
            self._tool_start("Update engine")
            threading.Thread(target=lambda: (self.run_tool(["bash", path("stellai-engine.sh"), "update"]),
                                             self.q.put(self._show_engine)), daemon=True).start()

    # Starseed: her own model, installed by StellAI itself (the same install as the Setup checklist and admin page)
    def _hub_get(self, route):
        req = urllib.request.Request(f"http://127.0.0.1:{HUB_PORT}{route}",
                                     headers={"Authorization": "Bearer " + api_key()})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, OSError, ValueError):
            return None

    def check_starseed(self):
        def work():
            st = self._hub_get("/starseed")
            self.q.put(lambda: self._show_starseed(st))
        threading.Thread(target=work, daemon=True).start()

    def _show_starseed(self, st):
        self.starseed_info = st
        if not st:
            self.starseed_label.config(text="Starseed: start Stella to install or update it here", fg=MUTED)
            self.starseed_btn.state(["disabled"])
            self.root.after(30_000, self.check_starseed)
            return
        i = st.get("install") or {}
        t = i.get("task") or {}
        running = t.get("state") == "running"
        self.starseed_btn.config(text=self.t("Update Starseed" if i.get("installed") else "Install Starseed"))
        self.starseed_btn.state(["disabled"] if running or (i.get("installed") and not i.get("update")) else ["!disabled"])
        self.starseed_open.state(["!disabled"] if st.get("open") else ["disabled"])
        if running:
            text, fg = f"Starseed: {t.get('status') or 'installing'}", AMBER
        elif t.get("state") == "failed":
            text, fg = f"Starseed: the install didn't finish ({t.get('error')})", RED
        elif i.get("installed"):
            text = f"Starseed {i['installed']} · {st.get('mode', 'off')}" + (
                f" · {i['latest']} is out (your data, runs and ladder stay)" if i.get("update") else "")
            fg = ACCENT if i.get("update") else MUTED
        else:
            text, fg = "Starseed: her own model you train yourself (about 3 GB with PyTorch)", MUTED
        self.starseed_label.config(text=text, fg=fg)
        self.root.after(5000 if running else 600_000, self.check_starseed)

    def install_starseed(self):
        from tkinter import messagebox
        i = (getattr(self, "starseed_info", None) or {}).get("install") or {}
        verb = "Update" if i.get("installed") else "Install"
        if not messagebox.askyesno("StellAI", f"{verb} Starseed?\n\nIt downloads the newest release from "
                                              "github.com/courier-iot/Starseed (its checksum checked) into Stella's "
                                              "tools folder, with its own Python and PyTorch (about 3 GB), then "
                                              "connects and starts it." + ("\n\nYour data, runs, ladder and "
                                              "configs stay." if verb == "Update" else "")):
            return
        out = self._hub_post("/starseed/install", {"by": "the StellAI window"})
        if '"error"' in out:
            self.note("Starseed: " + out[:200], RED)
        self.check_starseed()

    def open_starseed(self):
        import webbrowser
        o = (getattr(self, "starseed_info", None) or {}).get("open")
        if o:
            webbrowser.open(f"http://127.0.0.1:{o['port']}/#key={urllib.parse.quote(o['key'])}")

    # Extras and the full setup: the setup in a terminal (it asks for your password for packages)
    def _setup_copy(self):
        for f in (os.path.join(OWNER_DIR, "stellai-setup.sh"), os.path.join(HERE, "stellai-setup.sh")):
            if os.path.exists(f) and (not self.iso or not f.startswith(LLM_DIR + os.sep)):
                return f
        return ""

    def extras(self):
        from tkinter import messagebox
        setup = self._setup_copy()
        if not setup:
            return self.note("The setup isn't in your StellAI folder yet: Check for updates, then Update now.", AMBER)
        if not messagebox.askyesno("StellAI", "Add or remove extras (3D Modeler, CAD, PCB, web search, photo-to-3D, "
                                              "Tailscale, firewall, start at boot)?\n\nThe setup opens in a terminal "
                                              "with just the extras list. Stella's model and engine aren't touched, "
                                              "and she keeps running."):
            return
        if not open_in_terminal(f'bash "{setup}" --extras'):
            self.note(f"No terminal program found. In a terminal, run: bash {setup} --extras", RED)

    def full_setup(self):
        from tkinter import messagebox
        setup = self._setup_copy()
        if not setup:
            return self.note("The setup isn't in your StellAI folder yet: Check for updates, then Update now.", AMBER)
        if not messagebox.askyesno("StellAI", "The full setup runs in a terminal: it detects this computer's hardware "
                                              "again, offers models ranked for it (or last time's choices), rebuilds "
                                              "the engine and checks everything (on a hard drive this can take half "
                                              "an hour). Your chats, memories and models are kept.\n\nStella is "
                                              "stopped while it runs. Start it now?"):
            return
        if not open_in_terminal(f'bash "{setup}"'):
            self.note(f"No terminal program found. In a terminal, run: bash {setup}", RED)

    # Web chat and the avatar screen: the browser gets a one-time code, not the key
    def open_chat(self):
        threading.Thread(target=lambda: subprocess.Popen(
            ["xdg-open", browser_url()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True), daemon=True).start()

    def open_avatar(self):
        threading.Thread(target=open_avatar_screen, daemon=True).start()

    def open_folder(self, f):
        if not os.path.isdir(f):
            return self.note(f"{f} doesn't exist yet.", AMBER)
        subprocess.Popen(["xdg-open", f], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    # ---------------------------------------------------------------- plumbing
    def _listen(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(SOCK_NAME)
            s.listen(2)
        except OSError:
            return
        while True:
            c, _ = s.accept()
            c.close()
            self.q.put(lambda: (self.root.deiconify(), self.root.lift(), self.root.focus_force()))

    def _pump(self):
        import queue
        while True:
            try:
                fn = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as e:
                print("StellAI window:", e, file=sys.stderr)
        self.root.after(100, self._pump)

    def run(self):
        self.root.mainloop()

    # ---------------------------------------------------------------- tray icon
    def _tray_start(self):
        try:
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--tray"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        actions = {"show": lambda: (self.root.deiconify(), self.root.lift(), self.root.focus_force()),
                   "chat": lambda: subprocess.Popen(["xdg-open", browser_url()], stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL, start_new_session=True),
                   "avatar": open_avatar_screen, "start": self.start, "stop": self.stop, "quit": self.quit}
        for line in p.stdout:
            word = line.strip()
            if word == "ready":
                self.tray = p
            elif word in actions:
                self.q.put(actions[word])
        self.tray = None

    def close(self):
        """The window's X: with the tray icon, Stella's window just hides (the star brings it back)."""
        if self.tray and self.tray.poll() is None:
            self.root.withdraw()
            if not self.cfg.get("tray_told"):
                save_settings(tray_told=True)
                self.cfg["tray_told"] = True
                try:
                    subprocess.Popen(["notify-send", "StellAI", self.t("StellAI is still here: the star in the tray brings "
                                                                       "the window back.")], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                except OSError:
                    pass
            return
        self.quit()

    def quit(self):
        if self.tray and self.tray.poll() is None:
            self.tray.terminate()
        self.root.destroy()


def _inside(x, y, pts):
    """Point in polygon (for the star icon)."""
    n, c = len(pts), False
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


# ---------------------------------------------------------------------------------------------- tray icon (0.51)
# The window keeps a star in the system tray (Cinnamon, MATE, KDE, XFCE; GNOME with the AppIndicator extension).
# Closing the window then only hides it. The tray runs as a small second process with GTK, because Tk and GTK can't
# share one; it tells the window what was clicked, one word per line.
TRAY_ITEMS = [("show", "Open StellAI"), ("chat", "Web chat"), ("avatar", "Avatar screen"), ("-", ""),
              ("start", "Start Stella"), ("stop", "Stop Stella"), ("-", ""), ("quit", "Quit (Stella keeps running)")]


def tray_png(size=64, color=ACCENT):
    """Stella's star as a PNG (no image libraries needed)."""
    import struct
    import zlib
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    k = size / 32
    pts = [(16 * k, 2 * k), (18.5 * k, 13.5 * k), (30 * k, 16 * k), (18.5 * k, 18.5 * k), (16 * k, 30 * k),
           (13.5 * k, 18.5 * k), (2 * k, 16 * k), (13.5 * k, 13.5 * k)]
    rows = b"".join(b"\0" + b"".join(bytes((r, g, b, 255)) if _inside(x + 0.5, y + 0.5, pts) else b"\0\0\0\0"
                                      for x in range(size)) for y in range(size))

    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def run_tray(lang=""):
    """The tray process: prints what was clicked. Exits when the window does."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    ind = None
    for name in ("AyatanaAppIndicator3", "AppIndicator3"):
        try:
            gi.require_version(name, "0.1")
            ind = __import__("gi.repository", fromlist=[name]).__dict__[name]
            break
        except (ValueError, ImportError, KeyError):
            continue
    icon = os.path.join(OWNER_DIR, "stellai-tray.png")
    os.makedirs(OWNER_DIR, exist_ok=True)
    with open(icon, "wb") as f:
        f.write(tray_png())
    cat = load_catalog(lang or panel_language())
    say = lambda word: (print(word, flush=True))   # noqa: E731
    menu = Gtk.Menu()
    for word, text in TRAY_ITEMS:
        item = Gtk.SeparatorMenuItem() if word == "-" else Gtk.MenuItem(label=cat.get(text, text))
        if word != "-":
            item.connect("activate", lambda _w, word=word: (say(word), Gtk.main_quit() if word == "quit" else None))
        menu.append(item)
    menu.show_all()
    if ind:
        tray = ind.Indicator.new("stellai", icon, ind.IndicatorCategory.APPLICATION_STATUS)
        tray.set_status(ind.IndicatorStatus.ACTIVE)
        tray.set_title("StellAI")
        tray.set_menu(menu)
    else:                                     # older desktops: the plain status icon
        tray = Gtk.StatusIcon.new_from_file(icon)
        tray.set_tooltip_text("StellAI")
        tray.connect("activate", lambda *_: say("show"))
        tray.connect("popup-menu", lambda _i, button, t: menu.popup(None, None, None, None, button, t))
    parent = os.getppid()
    GLib.timeout_add_seconds(2, lambda: (Gtk.main_quit() if os.getppid() != parent else True))
    say("ready")
    Gtk.main()
    return 0


def main(argv):
    if "--tray" in argv:
        try:
            return run_tray()
        except Exception as e:   # noqa: BLE001 - no GTK or no tray here: the window works without it
            print("no-tray", e, file=sys.stderr, flush=True)
            return 1
    if "--status" in argv:
        running = server_running()
        pid = server_pid()
        how = " (Stella's own account)" if isolated() else ""
        print(f"StellAI Server: {'running' if running else 'stopped'}{how}" + (f", pid {pid}" if pid else ""))
        for name, s in part_states(llama_port(), running).items():
            print(f"  {name}: {s}")
        ex = last_exit()
        if ex and not running:
            print(" ", describe_exit(ex[0], ex[1]))
        return 0
    if "--start" in argv:
        if isolated() or service_installed():
            ok, err = svc_run("start", "stellai", block=False)
            print("StellAI Server is starting." if ok else f"Couldn't start it: {err}")
            return 0 if ok else 1
        p = start_server()
        print("StellAI Server started." if p else "StellAI Server is already running.")
        return 0
    if "--stop" in argv:
        if isolated() or service_installed():
            ok, err = svc_run("stop", "stellai")
            print("Stopped." if ok else f"Couldn't stop it: {err}")
            return 0 if ok else 1
        return 0 if stop_server() else 1
    if "--update" in argv:
        plan, version, note = check_updates()
        if note:
            print(note)
        if not plan["names"]:
            print(f"Up to date (release {plan['tag']}).")
            return 0
        print(f"Updating {len(plan['names'])} files from release {plan['tag']}")
        if isolated():
            install_updates(plan, only=OWNER_FILES)
            if any(n in SERVER_FILES for n in plan["names"]):
                print("Stella's files: her update service (log: " + path("logs", "tools.log") + ")")
                ok, err = svc_run("start", "stellai-update")
                print("Done." if ok else f"Her update service didn't run: {err}")
        else:
            install_updates(plan)
        print("Restart Stella to use them: python3 stellai_panel.py --stop, then --start (or the window).")
        return 0
    if tell_running_window():
        return 0
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("The StellAI window needs Tk for Python: sudo apt install python3-tk (Fedora: python3-tkinter, "
              "Arch: tk). Meanwhile: python3 stellai_panel.py --start, and logs are in", path("logs"))
        return 1
    Panel().run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
