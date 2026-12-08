# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Helper programs (Node.js, REA, Java, Ghidra, uv, Agent Reach) and the Reverse Engineer mode ----------------
# Everything here installs into the "tools" folder next to the chat database, never into the rest of the computer,
# and every download is checked against the checksum its publisher lists. Installing is always the user's choice:
# Settings → Setup checklist shows what a feature needs, and Install puts a request in the approval inbox.
#
# Reverse Engineer mode: files to look at go into a sandbox folder (reverse/<case>/). REA reads them; nothing in
# the sandbox is ever run by StellAI itself. Tools that would run a program or change a device ask first.
import shutil
import tarfile
import zipfile

REA_DEFAULT = "rea-agents@7.0.0"          # the version this release was tested with; Update offers newer ones
NODE_MIN = (22, 23, 4)                    # REA's minimum (its package.json "engines")
ADOPTIUM = os.environ.get("STELLAI_ADOPTIUM", "https://api.adoptium.net/v3")
NODE_DIST = os.environ.get("STELLAI_NODE_DIST", "https://nodejs.org/dist/latest-v22.x/")
GH_API = os.environ.get("STELLAI_GITHUB_RELEASES_API", "https://api.github.com")
REVERSE_MAX_BYTES = 2 * 1024 ** 3        # 2 GB per uploaded file
TOOL_STATE = {"installing": {}}


def tools_dir(*parts):
    d = os.path.join(MOVE["base"] or ".", "tools", *parts)
    return d


def _arch():
    import platform
    m = platform.machine().lower()
    return "arm64" if m in ("aarch64", "arm64") else "x64"


def _win():
    return os.name == "nt"


def _http_json(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "StellAI", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def download_checked(url, dest, sha256="", task=None, label=""):
    """Downloads url to dest, checking its SHA-256 when one is given. Shows progress on the task."""
    import hashlib
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    h = hashlib.sha256()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "StellAI"})
        with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if task is not None:
                    task_check(task, done / total if total else None,
                               f"Downloading {label or os.path.basename(dest)}: {done // 1048576} MB" +
                               (f" of {total // 1048576} MB" if total else ""))
    except urllib.error.URLError as e:
        if _win() and _is_cert_error(e):
            _windows_download(url, part)
            with open(part, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
        else:
            raise
    if sha256 and h.hexdigest().lower() != sha256.lower().replace("sha256:", ""):
        os.remove(part)
        raise RuntimeError(f"{os.path.basename(dest)} didn't match its published checksum; not using it")
    os.replace(part, dest)
    return dest


def extract_into(archive, dest, strip_top=True):
    """Unpacks a .zip or .tar.* into dest (replacing it), dropping the archive's single top folder."""
    tmp = dest + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                target = os.path.realpath(os.path.join(tmp, n))
                if not target.startswith(os.path.realpath(tmp) + os.sep) and target != os.path.realpath(tmp):
                    raise RuntimeError("the archive tries to write outside its folder")
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            for mbr in t.getmembers():
                target = os.path.realpath(os.path.join(tmp, mbr.name))
                if not target.startswith(os.path.realpath(tmp) + os.sep) and target != os.path.realpath(tmp):
                    raise RuntimeError("the archive tries to write outside its folder")
                if mbr.issym() or mbr.islnk():
                    link = os.path.realpath(os.path.join(os.path.dirname(target), mbr.linkname))
                    if not link.startswith(os.path.realpath(tmp) + os.sep):
                        raise RuntimeError("the archive has a link pointing outside its folder")
            t.extractall(tmp)
    inner = os.listdir(tmp)
    src = os.path.join(tmp, inner[0]) if strip_top and len(inner) == 1 and os.path.isdir(os.path.join(tmp, inner[0])) \
        else tmp
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(src, dest)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest


def _run(cmd, timeout=900, env=None, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                       env=dict(os.environ, **(env or {})), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError(f"{os.path.basename(cmd[0])} failed: {(r.stderr or r.stdout).strip()[-400:]}")
    return r.stdout


# ---- Node.js ---------------------------------------------------------------------------------------------------
def _node_candidates():
    exe = "node.exe" if _win() else "node"
    dirs = [tools_dir("node") if _win() else tools_dir("node", "bin"),
            os.path.join(MOVE["base"] or ".", "node") if _win() else os.path.join(MOVE["base"] or ".", "node", "bin")]
    out = [os.path.join(d, exe) for d in dirs]
    found = shutil.which("node")
    if found:
        out.append(found)
    return [p for p in out if os.path.isfile(p)]


def _node_version(path):
    try:
        v = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().lstrip("v")
        return tuple(int(x) for x in v.split(".")[:3])
    except (OSError, ValueError, subprocess.SubprocessError):
        return ()


def node_exe(minimum=NODE_MIN):
    """The newest usable node on this computer (ours first), or ''."""
    best = ""
    for p in _node_candidates():
        if _node_version(p) >= minimum:
            return p
        best = best or ""
    return best


def npm_cmd(node):
    d = os.path.dirname(node)
    cand = os.path.join(d, "npm.cmd") if _win() else os.path.join(d, "npm")
    return cand if os.path.isfile(cand) else (shutil.which("npm") or "npm")


def install_node(task=None):
    """Node.js 22 into tools/node (checked against nodejs.org's SHASUMS256.txt)."""
    sums = urllib.request.urlopen(urllib.request.Request(NODE_DIST + "SHASUMS256.txt",
                                                         headers={"User-Agent": "StellAI"}), timeout=60).read().decode()
    want = (r"node-v[\d.]+-win-x64\.zip" if _win() else
            rf"node-v[\d.]+-linux-{'arm64' if _arch() == 'arm64' else 'x64'}\.tar\.xz")
    line = next((l.split() for l in sums.splitlines() if len(l.split()) == 2 and re.fullmatch(want, l.split()[1])), None)
    if not line:
        raise RuntimeError("couldn't find a Node.js download for this computer")
    digest, name = line
    arc = download_checked(NODE_DIST + name, tools_dir("downloads", name), digest, task, "Node.js")
    extract_into(arc, tools_dir("node"))
    os.remove(arc)
    exe = node_exe()
    if not exe:
        raise RuntimeError("Node.js was unpacked but doesn't run")
    return exe


# ---- REA -------------------------------------------------------------------------------------------------------
def rea_script():
    p = tools_dir("rea", "node_modules", "rea-agents", "scripts", "rea.mjs")
    return p if os.path.isfile(p) else ""


def rea_installed_version():
    try:
        with open(tools_dir("rea", "node_modules", "rea-agents", "package.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


def install_rea(spec=REA_DEFAULT, task=None):
    """REA (pinned version) into tools/rea with npm, using our Node.js."""
    spec = spec if re.fullmatch(r"rea-agents@\d+\.\d+\.\d+(?:-[\w.]+)?", spec or "") else REA_DEFAULT
    node = node_exe() or install_node(task)
    if task is not None:
        task_check(task, None, f"Installing {spec}…")
    os.makedirs(tools_dir("rea"), exist_ok=True)
    env = {"PATH": os.path.dirname(node) + os.pathsep + os.environ.get("PATH", "")}
    _run([npm_cmd(node), "install", "--prefix", tools_dir("rea"), "--no-fund", "--no-audit", "--omit=dev",
          "--save-exact", spec], timeout=1800, env=env)
    if not rea_script():
        raise RuntimeError("npm finished but REA isn't there")
    return rea_installed_version()


# ---- Java and Ghidra (REA's free engine for native programs) ---------------------------------------------------
def java_home():
    """A JDK 21+ (ours in tools/jdk first, then JAVA_HOME, then the system's), or ''."""
    cands = [tools_dir("jdk"), os.environ.get("JAVA_HOME", "")]
    javac = shutil.which("javac")
    if javac:
        cands.append(os.path.dirname(os.path.dirname(os.path.realpath(javac))))
    for home in cands:
        exe = os.path.join(home, "bin", "javac.exe" if _win() else "javac") if home else ""
        if exe and os.path.isfile(exe):
            try:
                out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=20,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                m = re.search(r"javac (\d+)", out.stdout + out.stderr)
                if m and int(m.group(1)) >= 21:
                    return home
            except (OSError, subprocess.SubprocessError):
                continue
    return ""


def install_jdk(task=None):
    """Eclipse Temurin JDK 21 into tools/jdk (checksum from Adoptium)."""
    osname = "windows" if _win() else "linux"
    arch = "aarch64" if _arch() == "arm64" else "x64"
    info = _http_json(f"{ADOPTIUM}/assets/latest/21/hotspot?os={osname}&architecture={arch}&image_type=jdk"
                      "&vendor=eclipse")
    pkg = (info[0].get("binary") or {}).get("package") if info else None
    if not pkg or not pkg.get("link"):
        raise RuntimeError("Adoptium didn't list a JDK 21 for this computer")
    arc = download_checked(pkg["link"], tools_dir("downloads", pkg["name"]), pkg.get("checksum", ""), task, "Java 21")
    extract_into(arc, tools_dir("jdk"))
    os.remove(arc)
    if not java_home():
        raise RuntimeError("Java was unpacked but doesn't run")
    return tools_dir("jdk")


def ghidra_dir():
    d = tools_dir("ghidra")
    launcher = os.path.join(d, "support", "analyzeHeadless.bat" if _win() else "analyzeHeadless")
    return d if os.path.isfile(launcher) else ""


def install_ghidra(task=None):
    """The newest Ghidra release from github.com/NationalSecurityAgency/ghidra into tools/ghidra."""
    if not java_home():
        install_jdk(task)
    rel = _http_json(f"{GH_API}/repos/NationalSecurityAgency/ghidra/releases/latest")
    asset = next((a for a in rel.get("assets") or [] if re.fullmatch(r"ghidra_[\d.]+_PUBLIC_\d+\.zip", a.get("name", ""))),
                 None)
    if not asset:
        raise RuntimeError("couldn't find Ghidra's download in its newest release")
    digest = str(asset.get("digest") or "")
    if not digest:   # older API answers: Ghidra lists the SHA-256 in the release notes
        m = re.search(r"\b([0-9a-f]{64})\b", rel.get("body") or "")
        digest = m.group(1) if m else ""
    if not digest:
        raise RuntimeError("Ghidra's release doesn't list a checksum, so it wasn't installed")
    arc = download_checked(asset["browser_download_url"], tools_dir("downloads", asset["name"]), digest, task, "Ghidra")
    if task is not None:
        task_check(task, None, "Unpacking Ghidra…")
    extract_into(arc, tools_dir("ghidra"))
    os.remove(arc)
    if not _win():
        for root, _, files in os.walk(tools_dir("ghidra", "support")):
            for f in files:
                if "." not in f or f.endswith(".sh"):
                    p = os.path.join(root, f)
                    os.chmod(p, os.stat(p).st_mode | 0o111)
    if not ghidra_dir():
        raise RuntimeError("Ghidra was unpacked but its launcher is missing")
    return rel.get("tag_name", "")


def rea_env():
    """What REA needs to find our Node.js, Java and Ghidra."""
    env = {}
    node = node_exe()
    jh = java_home()
    path = [os.path.dirname(node)] if node else []
    if jh:
        env["JAVA_HOME"] = jh
        path.append(os.path.join(jh, "bin"))
    gd = ghidra_dir()
    if gd:
        env["GHIDRA_INSTALL_DIR"] = gd
        env["REA_ANALYSIS_PROVIDER"] = "ghidra"
    if path:
        env["PATH"] = os.pathsep.join(path + [os.environ.get("PATH", "")])
    return env


def _rea_command(latest=False):
    node = node_exe() or ("node.exe" if _win() else "node")
    if latest:
        spec = _npm_pin("rea-agents") if node_exe() else REA_DEFAULT
    else:
        v = rea_installed_version()
        spec = f"rea-agents@{v}" if v else REA_DEFAULT
    script = tools_dir("rea", "node_modules", "rea-agents", "scripts", "rea.mjs")
    return [node, script, "mcp"], spec


def _rea_install(pinned):
    if rea_script() and pinned == f"rea-agents@{rea_installed_version()}":
        return

    def work(task):
        v = install_rea(pinned, task)
        return {"version": v}, f"REA {v} installed"
    t = task_start("Installing REA", work, kind="install")
    while t["state"] == "running":
        time.sleep(1)
    if t["state"] != "done":
        raise RuntimeError(t.get("error") or "REA wasn't installed")
    servers = mcp_config()
    for s in servers:     # the command points at the copy that's really there now
        if s.get("preset") == "rea":
            s["command"], s["pinned"] = _rea_command()
    _mcp_save(servers)


MCP_PRESETS["rea"] = {
    "label": "REA (reverse engineering)",
    "about": "Looks inside apps and programs: Android apps, Windows programs, Electron and .NET apps, firmware, "
             "websites. Native code needs Ghidra (free; installed from the setup checklist).",
    "command": _rea_command, "install": _rea_install, "env": rea_env,
    "modes": ["reverse"], "ask_first": "destructive",
    "triggers": r"\b(reverse[- ]engineer\w*|decompil\w*|disassembl\w*|apk|\.exe\b|firmware|binary|ghidra|rea)\b",
}


# ---- uv and Agent Reach ------------------------------------------------------------------------------------------
def uv_exe():
    p = tools_dir("uv", "uv.exe" if _win() else "uv")
    if os.path.isfile(p):
        return p
    return shutil.which("uv") or ""


def install_uv(task=None):
    rel = _http_json(f"{GH_API}/repos/astral-sh/uv/releases/latest")
    triple = ("x86_64-pc-windows-msvc.zip" if _win() else
              ("aarch64" if _arch() == "arm64" else "x86_64") + "-unknown-linux-gnu.tar.gz")
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == f"uv-{triple}"), None)
    if not asset:
        raise RuntimeError("couldn't find uv for this computer")
    digest = str(asset.get("digest") or "")
    if not digest:
        sha = next((a for a in rel["assets"] if a.get("name") == f"uv-{triple}.sha256"), None)
        if sha:
            digest = urllib.request.urlopen(sha["browser_download_url"], timeout=60).read().decode().split()[0]
    if not digest:
        raise RuntimeError("uv's release doesn't list a checksum, so it wasn't installed")
    arc = download_checked(asset["browser_download_url"], tools_dir("downloads", asset["name"]), digest, task, "uv")
    extract_into(arc, tools_dir("uv"))
    os.remove(arc)
    if not _win():
        os.chmod(tools_dir("uv", "uv"), 0o755)
    return uv_exe()


def reach_env():
    """Agent Reach keeps its settings, its browser and its copy of ffmpeg in our tools folder (HOME points there), so
    it never writes into your own home folder or other AI tools' settings."""
    home = tools_dir("agent-reach-home")
    os.makedirs(home, exist_ok=True)
    return {"HOME": home, "USERPROFILE": home, "AGENT_REACH_LANG": "en", "UV_TOOL_DIR": tools_dir("uv-tools"),
            "UV_TOOL_BIN_DIR": tools_dir("bin"), "UV_PYTHON_INSTALL_DIR": tools_dir("python"),
            "UV_CACHE_DIR": tools_dir("uv-cache"), "PYTHONIOENCODING": "utf-8",
            "PATH": tools_dir("bin") + os.pathsep + os.environ.get("PATH", "")}


def reach_exe():
    p = tools_dir("bin", "agent-reach.exe" if _win() else "agent-reach")
    return p if os.path.isfile(p) else ""


def install_agent_reach(task=None):
    """Agent Reach from its newest GitHub release (never PyPI: the package called agent-reach there is someone
    else's), checksum-checked, installed with uv into tools/."""
    uv = uv_exe() or install_uv(task)
    rel = _http_json(f"{GH_API}/repos/Panniantong/Agent-Reach/releases/latest")
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == "agent-reach.zip"), None)
    if not asset:
        raise RuntimeError("Agent Reach's newest release has no agent-reach.zip")
    digest = str(asset.get("digest") or "")
    if not digest:
        raise RuntimeError("Agent Reach's release doesn't list a checksum, so it wasn't installed")
    arc = download_checked(asset["browser_download_url"], tools_dir("downloads", "agent-reach.zip"), digest, task,
                           "Agent Reach")
    if task is not None:
        task_check(task, None, "Installing Agent Reach (and its own Python)…")
    _run([uv, "tool", "install", "--force", "--python", "3.12", arc], timeout=1800, env=reach_env())
    os.remove(arc)
    if not reach_exe():
        raise RuntimeError("uv finished but agent-reach isn't there")
    if task is not None:
        task_check(task, None, "Turning on the default channels…")
    try:
        _reach_json(["setup"], timeout=900)
    except RuntimeError as e:
        log(f"agent reach: setup reported a problem ({e})")
    _write_json("agent-reach.json", {"tag": rel.get("tag_name", ""), "installed_at": _now_ms()})
    return rel.get("tag_name", "")


def _reach_json(args, timeout=180):
    exe = reach_exe()
    if not exe:
        raise RuntimeError("Agent Reach isn't installed (Settings → Setup checklist)")
    r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=timeout, env=dict(os.environ, **reach_env()),
                       encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (r.stdout or "").strip()
    line = next((l for l in reversed(out.splitlines()) if l.strip().startswith("{")), "")
    if not line:
        raise RuntimeError((r.stderr or out or "no answer").strip()[-400:])
    return json.loads(line)


# ---- the setup checklist: what each feature needs, with an Install button --------------------------------------
DEPS = {
    "node": {"label": "Node.js 22", "for": "REA and other MCP servers", "size": "about 30 MB",
             "check": lambda: (bool(node_exe()), ".".join(map(str, _node_version(node_exe()))) if node_exe() else ""),
             "install": install_node},
    "rea": {"label": "REA", "for": "Reverse Engineer mode", "size": "about 150 MB", "needs": ["node"],
            "check": lambda: (bool(rea_script()), rea_installed_version()),
            "install": lambda task: install_rea(f"rea-agents@{rea_installed_version()}" if rea_installed_version()
                                                else REA_DEFAULT, task)},
    "jdk": {"label": "Java 21", "for": "Ghidra", "size": "about 200 MB",
            "check": lambda: (bool(java_home()), java_home()), "install": install_jdk},
    "ghidra": {"label": "Ghidra", "for": "REA on native programs (.exe, .so, firmware)", "size": "about 500 MB",
               "needs": ["jdk"], "check": lambda: (bool(ghidra_dir()), ghidra_dir()), "install": install_ghidra},
    "uv": {"label": "uv", "for": "Agent Reach", "size": "about 40 MB", "check": lambda: (bool(uv_exe()), uv_exe()),
           "install": install_uv},
    "agent_reach": {"label": "Agent Reach", "for": "reading YouTube, Reddit, X, LinkedIn…", "size": "about 150 MB",
                    "needs": ["uv"], "check": lambda: (bool(reach_exe()), _read_json("agent-reach.json", {}).get("tag", "")),
                    "install": install_agent_reach},
}


def setup_checklist():
    out = []
    for k, d in DEPS.items():
        try:
            ok, detail = d["check"]()
        except Exception as e:   # noqa: BLE001 - a check that fails shows as missing
            ok, detail = False, str(e)[:120]
        t = TOOL_STATE["installing"].get(k)
        out.append({"id": k, "label": d["label"], "for": d["for"], "size": d.get("size", ""), "installed": ok,
                    "detail": detail or "", "needs": d.get("needs", []),
                    "installing": bool(t and t["state"] == "running"),
                    "progress": t["progress"] if t else None, "status": t["status"] if t else "",
                    "error": t["error"] if t and t["state"] == "failed" else ""})
    return {"items": out, "enabled": feature_on("setup_checklist")}


def setup_request_install(dep, by="settings"):
    if dep not in DEPS:
        raise ValueError("unknown item")
    d = DEPS[dep]
    chain = [n for n in d.get("needs", []) if not DEPS[n]["check"]()[0]] + [dep]
    labels = ", ".join(DEPS[n]["label"] for n in chain)
    approval_request("install", f"Install {labels}",
                     f"For {d['for']}. Downloads from the publisher's own site, checks the checksum and installs into "
                     f"StellAI's tools folder only ({tools_dir()}).", tool="setup_install", args={"chain": chain},
                     risk="high", wait=7 * 86400)
    return {"waiting_for_approval": True, "items": chain}


def _setup_install_decided(args, ok):
    if not ok:
        return
    chain = [c for c in args.get("chain") or [] if c in DEPS]

    def work(task):
        done = []
        for i, dep in enumerate(chain):
            if DEPS[dep]["check"]()[0]:
                continue
            TOOL_STATE["installing"][dep] = task
            task_check(task, i / max(1, len(chain)), f"Installing {DEPS[dep]['label']}…")
            DEPS[dep]["install"](task)
            done.append(DEPS[dep]["label"])
        return {"installed": done}, ("Installed " + ", ".join(done)) if done else "Already installed"
    task_start("Installing " + ", ".join(DEPS[c]["label"] for c in chain), work, kind="install")


APPROVAL_HANDLERS["setup_install"] = _setup_install_decided


# ---- Reverse Engineer mode: the sandbox folder ---------------------------------------------------------------------
def reverse_dir(case=""):
    d = os.path.join(MOVE["base"] or ".", "reverse", re.sub(r"[^\w.-]", "_", case)[:60] if case else "")
    os.makedirs(d, exist_ok=True)
    return d


def reverse_save(name, stream, size, case="inbox"):
    """Stores an uploaded file in the sandbox (never run). Returns its full path."""
    if size <= 0 or size > REVERSE_MAX_BYTES:
        raise ValueError("files up to 2 GB")
    base = os.path.basename(str(name or "file")).strip() or "file"
    base = re.sub(r"[^\w.\- ()]", "_", base)[:120]
    folder = reverse_dir(case)
    dest = os.path.join(folder, base)
    stem, ext = os.path.splitext(base)
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(folder, f"{stem} ({n}){ext}")
    left = size
    with open(dest + ".part", "wb") as out:
        while left > 0:
            chunk = stream.read(min(1 << 20, left))
            if not chunk:
                break
            out.write(chunk)
            left -= len(chunk)
    if left:
        os.remove(dest + ".part")
        raise ValueError("the upload was cut off")
    os.replace(dest + ".part", dest)
    if not _win():
        os.chmod(dest, 0o644)    # never executable
    timeline_add("file", f"Received {os.path.basename(dest)} for Reverse Engineer mode", dest, why="upload")
    return dest


def reverse_files():
    root = reverse_dir()
    out = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(".part"):
                continue
            p = os.path.join(dirpath, f)
            out.append({"file": os.path.relpath(p, root).replace(os.sep, "/"), "path": p, "size": os.path.getsize(p),
                        "added": int(os.path.getmtime(p) * 1000)})
    return sorted(out, key=lambda x: -x["added"])


def tool_reverse_files(args):
    files = reverse_files()[:50]
    rea = _mcp_server("rea")
    return {"files": files, "sandbox": reverse_dir(),
            "rea": (MCP["status"].get("rea") or {}).get("state") or ("not added" if not rea else "not started"),
            "ghidra": bool(ghidra_dir()),
            "note": "Give REA's tools the full path. These files are only read, never run."}, \
        f"{len(files)} file(s) in the Reverse Engineer sandbox"


SERVER_TOOLS["reverse_files"] = (tool_reverse_files, _fn(
    "reverse_files", "List the files waiting in the Reverse Engineer sandbox (apps, programs, firmware the user "
                     "shared), with full paths for REA's tools, and whether REA and Ghidra are ready.", {}, []))
TOOL_GROUPS["reverse"] = ["reverse_files", "task_result", "task_status"]
MODE_GROUPS["reverse"] = ["reverse", "mcp-rea"]
TOOL_TRIGGERS["reverse"] = re.compile(r"\b(reverse[- ]engineer\w*|decompil\w*|disassembl\w*|sandbox)\b", re.I)


def _tools_routes(routes, cfg, chats):
    @routes.add("GET", "/setup")
    def get_setup(self, path, m):
        return self.send_json(200, setup_checklist())

    @routes.add("POST", R(r"/setup/([a-z_]{2,20})/install"))
    def post_setup_install(self, path, m):
        try:
            return self.send_json(200, setup_request_install(m.group(1)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("PUT", "/reverse/files")   # ?name=app.apk  (the file itself is the body)
    def put_reverse_file(self, path, m):
        if not feature_on("reverse_engineer"):
            return self.send_json(403, {"error": "Reverse Engineer mode is switched off (Settings → Features)"})
        q = parse_qs(urlparse(self.path).query)
        try:
            dest = reverse_save(q.get("name", ["file"])[0], self.rfile, int(self.headers.get("Content-Length") or 0))
        except (ValueError, OSError) as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"path": dest, "file": os.path.basename(dest)})

    @routes.add("GET", "/reverse/files")
    def get_reverse_files(self, path, m):
        return self.send_json(200, {"files": reverse_files()})


EXTRA_ROUTES.append(_tools_routes)
