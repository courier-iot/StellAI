#!/usr/bin/env python3
"""StellAI for Linux: one window to start and stop Stella, pair phones, open the chat and avatar, run the health
check and speed test, and read every log. Installed by stellai-setup.sh as ~/llm/stellai_panel.py; the menu entry
"StellAI" opens it.

    python3 stellai_panel.py             the window
    python3 stellai_panel.py --start     start StellAI Server in the background and exit (used at login)
    python3 stellai_panel.py --stop      stop it
    python3 stellai_panel.py --status    print what is running

The server itself is still start-server-network.sh (written by the setup). The window starts it in its own
session, so closing the window leaves Stella running, and reads its output from logs/server.log, which the
launcher writes with the API key and QR code left out. When the model crashes the window stays open with the
error in view, ready to copy.
"""
import json
import os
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

VERSION = "0.38.0"
LLM_DIR = os.path.abspath(os.environ.get("STELLAI_DIR") or os.path.dirname(os.path.abspath(__file__)))
HUB_PORT = 8092
LAUNCHER = "start-server-network.sh"
SERVICE_FILE = "/etc/systemd/system/stellai.service"
AUTOSTART = os.path.expanduser("~/.config/autostart/stellai-server.desktop")

BG, PANEL, LINE, TEXT, MUTED = "#070B1A", "#0E1530", "#1E2A55", "#E6ECFF", "#8A96C0"
ACCENT, GREEN, AMBER, RED = "#5CE1FF", "#4ADE80", "#FBBF24", "#F87171"


def path(*parts):
    return os.path.join(LLM_DIR, *parts)


# ---------------------------------------------------------------------------------------------- settings and files
def read_json(f, default):
    try:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def settings():
    """panel.json, written by the setup (port, role) and by this window (its options)."""
    d = {"port": 8080, "role": "both", "start_on_open": True}
    d.update(read_json(path("panel.json"), {}))
    return d


def save_settings(**kw):
    d = read_json(path("panel.json"), {})
    d.update(kw)
    tmp = path("panel.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, path("panel.json"))


def model_conf():
    """model.conf as a dict (lines like KEY="value")."""
    out = {}
    try:
        with open(path("model.conf"), encoding="utf-8") as f:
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


def api_key():
    try:
        with open(path("api-key.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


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
    pids = server_pids()
    top = [p for p in pids if _ppid(p) not in pids]
    return min(top) if top else None


def service_installed():
    return os.path.exists(SERVICE_FILE)


def service_active():
    if not service_installed() or not shutil.which("systemctl"):
        return False
    try:
        return subprocess.run(["systemctl", "is-active", "stellai"], capture_output=True, text=True,
                              timeout=5).stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False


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


def hub_request(method, route, timeout=90):
    req = urllib.request.Request(f"http://127.0.0.1:{HUB_PORT}{route}", method=method,
                                 headers={"Authorization": "Bearer " + api_key()}, data=b"{}" if method == "POST" else None)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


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
        self.port = int(self.cfg.get("port") or 8080)
        self.key = api_key()
        self.proc = None                 # the launcher, when this window started it
        self.was_running = None
        self.busy = False                # a stop/start/tool is under way
        self.qr_img = None
        self.tails = {}

        self.root = tk.Tk(className="StellAI")
        self.root.title("StellAI")
        self.root.configure(bg=BG)
        h = min(880, max(600, self.root.winfo_screenheight() - 90))
        self.root.geometry(f"900x{h}")
        self.root.minsize(700, 600)
        fams = set(tkfont.families())
        self.sans = next((f for f in ("Ubuntu", "Noto Sans", "Cantarell", "DejaVu Sans") if f in fams), "TkDefaultFont")
        self.mono = next((f for f in ("Ubuntu Mono", "DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono")
                          if f in fams), "TkFixedFont")
        self._style()
        self._icon()

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        self._header(body)
        self._server_panel(body)
        self._connect_panel(body)
        self._tools_panel(body)
        self._log_panel(body)

        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._status_loop, daemon=True).start()
        self.root.after(100, self._pump)
        self.root.after(200, self._tail_tick)
        if self.cfg.get("start_on_open", True) and not server_pid() and not service_installed():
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
        tk.Label(h, text=f"  server for Linux · {VERSION}", bg=BG, fg=MUTED, font=(self.sans, 10)).pack(
            side="left", pady=(6, 0))

    def panel(self, parent, title, expand=False):
        tk = self.tk
        f = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        f.pack(fill="both" if expand else "x", expand=expand, pady=5)
        tk.Label(f, text=title.upper(), bg=PANEL, fg=ACCENT, font=(self.mono, 9, "bold")).pack(
            anchor="w", padx=12, pady=(7, 1))
        inner = tk.Frame(f, bg=PANEL)
        inner.pack(fill="both", expand=expand, padx=12, pady=(2, 9))
        return inner

    def label(self, parent, text="", fg=TEXT, size=10, bold=False, **kw):
        return self.tk.Label(parent, text=text, bg=parent["bg"], fg=fg, justify="left", anchor="w",
                             font=(self.sans, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, text, cmd, accent=False, **pack):
        b = self.ttk.Button(parent, text=text, command=cmd, style="Accent.TButton" if accent else "TButton")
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
        mc = model_conf()
        self.model_label = self.label(btns, mc.get("MODEL_LABEL", ""), fg=MUTED, size=9)
        self.model_label.pack(side="left", padx=6)
        self.state_label = self.label(p, "Checking…", fg=MUTED, size=10, wraplength=820)
        self.state_label.pack(anchor="w", pady=(8, 0))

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
                         "address and key.", fg=MUTED, size=9, wraplength=520).pack(anchor="w")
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
        self.refresh_addresses()

    def _tools_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        p = self.panel(parent, "Open and tools")
        r1 = tk.Frame(p, bg=PANEL)
        r1.pack(fill="x")
        if self.cfg.get("role") != "server":
            self.button(r1, "Web chat", lambda: self.run_detached(path("open-web-chat.sh")))
            self.button(r1, "Avatar screen", lambda: self.run_detached(path("open-avatar.sh")))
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
        r3 = tk.Frame(p, bg=PANEL)
        r3.pack(fill="x", pady=(6, 0))
        self.open_var = tk.BooleanVar(value=bool(self.cfg.get("start_on_open", True)))
        ttk.Checkbutton(r3, text="Start Stella when this window opens", variable=self.open_var,
                        command=lambda: save_settings(start_on_open=self.open_var.get())).pack(side="left")
        self.login_var = tk.BooleanVar(value=os.path.exists(AUTOSTART))
        cb = ttk.Checkbutton(r3, text="Start Stella when I log in", variable=self.login_var,
                             command=lambda: set_autostart(self.login_var.get()))
        cb.pack(side="left", padx=(16, 0))
        if service_installed():
            cb.state(["disabled"])
            self.label(r3, "(the StellAI service already starts her at boot)", fg=MUTED, size=9).pack(side="left")

    def _log_panel(self, parent):
        tk, ttk = self.tk, self.ttk
        p = self.panel(parent, "Log", expand=True)
        top = tk.Frame(p, bg=PANEL)
        top.pack(fill="x", pady=(0, 6))
        self.sources = {"Server (Stella's model and the hub)": path("logs", "server.log"),
                        "Tools (health check, speed test, ...)": path("logs", "tools.log"),
                        "Voice (Whisper)": path("whisper.log"), "Helper model": path("helper.log"),
                        "File search": path("embed.log")}
        self.source_var = tk.StringVar(value=next(iter(self.sources)))
        box = ttk.Combobox(top, textvariable=self.source_var, values=list(self.sources), state="readonly", width=36)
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
        opts = [f"{u}   ({n})" for u, n in addresses(self.port)]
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
        tmp = path("logs", ".pair-qr.png")
        try:
            os.makedirs(path("logs"), exist_ok=True)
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
        if service_installed():
            return self._bg("Starting the StellAI service…", lambda: self._systemctl("start"), then)
        if not os.path.exists(path(LAUNCHER)):
            return self.note(f"{path(LAUNCHER)} is missing: run the setup again.", RED)

        def go():
            proc = start_server()
            if proc:
                self.proc = proc
                threading.Thread(target=proc.wait, daemon=True).start()     # no zombie when it ends
            self.q.put(lambda: self.show_source(next(iter(self.sources))))
        self._bg("Starting Stella…", go, then)

    def stop(self, then=None):
        if service_active():
            return self._bg("Stopping the StellAI service…", lambda: self._systemctl("stop"), then)
        self._bg("Stopping Stella…", stop_server, then)

    def restart(self):
        self.stop(then=self.start)

    def _systemctl(self, what):
        tool = shutil.which("pkexec")
        cmd = ([tool] if tool else ["sudo", "-n"]) + ["systemctl", what, "stellai"]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            self.q.put(lambda: self.note(f"systemctl {what} stellai didn't work: {(p.stderr or p.stdout).strip()[:200]}",
                                         RED))

    def _bg(self, msg, fn, then=None):
        """Runs fn off the window's thread, with the buttons disabled; then `then` (on the window's thread)."""
        self.busy = True
        self.note(msg)
        self._buttons()

        def run():
            try:
                fn()
            except Exception as e:
                self.q.put(lambda err=e: self.note(f"{msg.rstrip('…')} failed: {err}", RED))
            self.q.put(self._done_bg)
            if then:
                self.q.put(lambda: self.root.after(600, then))
        threading.Thread(target=run, daemon=True).start()

    def _done_bg(self):
        self.busy = False
        self.flash = None
        self._buttons()
        self._status_now()

    # ---------------------------------------------------------------- status
    running = False
    states = {}
    flash = None

    def _status_loop(self):
        while True:
            self._status_work()
            time.sleep(2)

    def _status_work(self):
        try:
            svc = service_active()
            running = bool(server_pid()) or svc
            st = part_states(self.port, running)
            self.q.put(lambda: self._apply_status(running, svc, st))
        except Exception as e:
            print("StellAI window: status:", e, file=sys.stderr)

    def _status_now(self):
        threading.Thread(target=self._status_work, daemon=True).start()

    def _apply_status(self, running, svc, st):
        crashed_now = self.was_running and not running
        self.running, self.service, self.states = running, svc, st
        self.was_running = running
        colors = {"on": GREEN, "loading": AMBER, "starting": AMBER, "off": MUTED}
        for name, (dot, lab, text) in self.dots.items():
            s = st.get(name, "off")
            dot.config(fg=colors[s])
            lab.config(text=f"{text}: {s}")
        mc = model_conf()
        self.model_label.config(text=mc.get("MODEL_LABEL", ""))
        if crashed_now:
            ex = last_exit()
            if ex and ex[0] == "crashed":
                # stay in view: show the server log at the error, come to the front
                self.show_source(next(iter(self.sources)))
                self.root.deiconify()
                self.root.lift()
                self.root.bell()
        self._buttons()
        self._show_state()

    def _show_state(self):
        if self.flash and time.time() - self.flash[2] < 6:
            return self.state_label.config(text=self.flash[0], fg=self.flash[1])
        if self.running:
            where = "as the StellAI system service (starts at boot)" if getattr(self, "service", False) else \
                "in the background: closing this window leaves Stella running"
            m = self.states.get("model")
            if m == "on":
                txt, fg = f"Running {where}.", GREEN
            elif m == "loading":
                txt, fg = f"Loading Stella's model… (running {where})", AMBER
            else:
                txt, fg = f"Starting… (running {where})", AMBER
            return self.state_label.config(text=txt, fg=fg)
        ex = last_exit()
        if ex:
            return self.state_label.config(text=describe_exit(ex[0], ex[1]), fg=RED if ex[0] == "crashed" else MUTED)
        self.state_label.config(text="Stopped. Press Start.", fg=MUTED)

    def _buttons(self):
        state = ["disabled"] if self.busy else ["!disabled"]
        self.start_btn.config(text="Stop" if self.running else "Start")
        self.start_btn.state(state)
        self.restart_btn.state(["disabled"] if self.busy or not self.running else ["!disabled"])
        for b in self.tool_btns:
            b.state(state)

    # ---------------------------------------------------------------- tools
    def tool_log(self, text):
        os.makedirs(path("logs"), exist_ok=True)
        with open(path("logs", "tools.log"), "a", encoding="utf-8") as f:
            f.write(clean_text(text, self.key))

    def _tool_start(self, title):
        self.tool_log(f"\n=== {title}  {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        name = [n for n in self.sources if n.startswith("Tools")][0]
        if self.source_var.get() != name:
            self.show_source(name)

    def run_tool(self, argv, stdin_text=None):
        """Runs a program and puts its output in the Tools log as it comes. -> exit code (call off the UI thread)."""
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

    def _while_stopped(self, title, fn):
        """Stops Stella if she runs, does fn, and starts her again if she was running."""
        was = self.running

        def work():
            if was:
                self.tool_log("Stopping Stella first…\n")
                stop_server() if not service_active() else self._systemctl("stop")
            fn()
        self._tool_start(title)
        self._bg(f"{title}…", work, self.start if was else None)

    def health_check(self):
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
        self._while_stopped("Speed test", lambda: self.run_tool(["bash", path("stellai-tune.sh")]))

    def new_key(self):
        from tkinter import messagebox
        if not messagebox.askyesno("StellAI", "Make a new API key?\n\nEvery phone, tablet and browser has to be "
                                              "paired again afterwards (scan the new QR code). Use it when a device "
                                              "is lost or the key may have been seen."):
            return

        def work():
            self.run_tool(["bash", path("stellai-new-key.sh")], "y\n")
            self.key = api_key()
            self.q.put(lambda: (self.key_var.set(self.key if self.key_shown else "•" * 12), self.refresh_qr()))
        self._while_stopped("New API key", work)

    def restore_backup(self):
        from tkinter import filedialog, messagebox
        f = filedialog.askopenfilename(title="Backup to restore", initialdir=path("backups"),
                                       filetypes=[("StellAI backups", "stellai-backup-*.zip"), ("Zip files", "*.zip")])
        if not f or not messagebox.askyesno("StellAI", f"Put this backup back?\n\n{os.path.basename(f)}\n\n"
                                                       "Chats and memories go back to how they were then."):
            return
        self._while_stopped("Restore backup", lambda: self.run_tool(["bash", path("stellai-restore.sh"), f]))

    def firewall(self):
        self._tool_start("Firewall")
        tool = shutil.which("pkexec")

        def work():
            if tool:
                self.tool_log("Asking for your password to update the firewall…\n")
                self.run_tool([tool, path("stellai-firewall.sh")])
            else:
                self.tool_log(f"pkexec isn't installed. In a terminal: sudo {path('stellai-firewall.sh')}\n")
        self._bg("Updating the firewall…", work)

    def run_detached(self, script):
        if not os.path.exists(script):
            return self.note(f"{script} is missing: run the setup again.", RED)
        subprocess.Popen(["bash", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    def open_folder(self, f):
        os.makedirs(f, exist_ok=True)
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


def _inside(x, y, pts):
    """Point in polygon (for the star icon)."""
    n, c = len(pts), False
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def main(argv):
    if "--status" in argv:
        pid = server_pid()
        running = bool(pid) or service_active()
        print(f"StellAI Server: {'running' if running else 'stopped'}" + (f" (pid {pid})" if pid else ""))
        for name, s in part_states(int(settings().get("port") or 8080), running).items():
            print(f"  {name}: {s}")
        ex = last_exit()
        if ex and not running:
            print(" ", describe_exit(ex[0], ex[1]))
        return 0
    if "--start" in argv:
        if service_installed():
            print("StellAI runs as a system service here: sudo systemctl start stellai")
            return 0
        p = start_server()
        print("StellAI Server started." if p else "StellAI Server is already running.")
        return 0
    if "--stop" in argv:
        return 0 if stop_server() else 1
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
