# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Game detect mode (PCs only: the Windows app and Linux computers with a desktop) --------------------------------
# When a game starts on the computer Stella runs on, she gets out of the way: her model leaves the graphics card,
# her avatar screen and wake word on this PC pause, and alerts that can wait are held until the game ends (reminders,
# alarms and approvals still come through). Phones and other screens move to a backup server if one is set up
# (Settings → Backup servers), and come back when she's free again.
#
# A game is: a program running from a game library (Steam, Epic, GOG, Xbox, Riot, Battle.net, EA, Ubisoft; on Linux
# also Proton, Wine and gamescope), a program on your own "games" list, or (Windows) a full-screen Direct3D program
# that isn't a browser or video player. Detected twice in a row to start; gone for about 45 seconds to end.
GAME = {"active": False, "since": 0, "game": "", "paused_model": False, "held": [], "last_check": 0, "error": "",
        "misses": 0, "hits": 0, "pc": False, "thread": None, "override": ""}
GAME_INTERVAL = float(os.environ.get("STELLAI_GAME_INTERVAL", "15"))
GAME_DIRS_WIN = re.compile(r"\\(steamapps\\common|epic games|gog galaxy\\games|gog games|xboxgames|riot games|"
                           r"battle\.net|ea games|ubisoft game launcher\\games|rockstar games|amazon games\\library)\\",
                           re.I)
GAME_DIRS_LINUX = re.compile(r"/(steamapps/common|Games/Heroic|lutris/games|\.wine/drive_c/(program files|games))/",
                             re.I)
GAME_LINUX_MARKERS = re.compile(r"(^|/)(gamescope|wine64-preloader|wine-preloader|proton)\b|SteamLaunch|"
                                r"steam-runtime-launch", re.I)
NOT_GAMES = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "vlc.exe",
             "mpv.exe", "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "wmplayer.exe", "netflix.exe",
             "powerpnt.exe", "teams.exe", "zoom.exe", "obs64.exe", "explorer.exe", "steamwebhelper.exe", "steam.exe",
             "epicgameslauncher.exe", "galaxyclient.exe", "stellai.exe", "llama-server.exe", "whisper-server.exe"}


def game_settings():
    d = _read_json("game-mode.json", {})
    mode = d.get("mode") if d.get("mode") in ("auto", "off") else "auto"
    return {"mode": mode, "games": [str(x).lower() for x in d.get("games") or []][:100],
            "not_games": [str(x).lower() for x in d.get("not_games") or []][:100],
            "hand_off": bool(d.get("hand_off", True)), "gpu_check": bool(d.get("gpu_check", True)),
            "while_gaming": d.get("while_gaming") if d.get("while_gaming") in ("pause", "small") else "small"}


def save_game_settings(data):
    cur = game_settings()
    if data.get("mode") in ("auto", "off"):
        cur["mode"] = data["mode"]
    for k in ("games", "not_games"):
        if isinstance(data.get(k), list):
            cur[k] = [re.split(r"[\\/]", str(x).strip())[-1].lower() for x in data[k] if str(x).strip()][:100]
    for k in ("hand_off", "gpu_check"):
        if k in data:
            cur[k] = bool(data[k])
    if data.get("while_gaming") in ("pause", "small"):
        cur["while_gaming"] = data["while_gaming"]
    _write_json("game-mode.json", cur)
    return game_status()


def game_mode_wanted():
    s = game_settings()
    return GAME["pc"] and feature_on("game_mode") and s["mode"] != "off"


def _is_pc(cfg):
    want = getattr(cfg, "pc", "auto")
    if want in ("yes", "no"):
        return want == "yes"
    if getattr(sys, "frozen", False) or os.name == "nt":
        return True
    return any(os.path.isdir(d) for d in ("/usr/share/xsessions", "/usr/share/wayland-sessions"))


# ---- what's running -----------------------------------------------------------------------------------------
def _win_processes():
    """[(pid, full path)] of running programs (Windows, without extra packages)."""
    import ctypes
    from ctypes import wintypes
    psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
    arr = (wintypes.DWORD * 4096)()
    got = wintypes.DWORD()
    if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(got)):
        return []
    out = []
    buf = ctypes.create_unicode_buffer(1024)
    for pid in arr[:got.value // ctypes.sizeof(wintypes.DWORD)]:
        h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            size = wintypes.DWORD(len(buf))
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                out.append((pid, buf.value))
        finally:
            k32.CloseHandle(h)
    return out


def _win_foreground():
    """(full path of the program in front, its window is full-screen Direct3D)."""
    import ctypes
    from ctypes import wintypes
    user32, k32, shell32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("shell32")
    state = ctypes.c_int(0)
    try:
        shell32.SHQueryUserNotificationState(ctypes.byref(state))
    except (AttributeError, OSError):
        pass
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    path = ""
    h = k32.OpenProcess(0x1000, False, pid.value)
    if h:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            path = buf.value
        k32.CloseHandle(h)
    return path, state.value == 3          # QUNS_RUNNING_D3D_FULL_SCREEN


def _linux_processes():
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            exe = os.readlink(f"/proc/{pid}/exe") if os.access(f"/proc/{pid}/exe", os.R_OK) else ""
        except OSError:
            continue
        if cmd or exe:
            out.append((int(pid), exe, cmd))
    return out


def _gpu_busy():
    """True when the graphics card is working hard and Stella isn't the one using it (NVIDIA only)."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    try:
        out = subprocess.run([smi, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        use = max(int(x) for x in out.split() if x.strip().isdigit())
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return use >= 70 and not llama_busy() and not (DEEP.get("proc") and DEEP["proc"].poll() is None)


def detect_game():
    """The name of a game that's running now, or ''."""
    s = game_settings()
    mine, never = set(s["games"]), set(s["not_games"]) | NOT_GAMES
    if os.name == "nt":
        procs = _win_processes()
        for _pid, path in procs:
            name = os.path.basename(path).lower()
            if name in never:
                continue
            if name in mine or GAME_DIRS_WIN.search(path):
                return os.path.splitext(os.path.basename(path))[0]
        front, full = _win_foreground()
        name = os.path.basename(front).lower()
        if full and front and name not in never:
            return os.path.splitext(os.path.basename(front))[0]
        return ""
    for _pid, exe, cmd in _linux_processes():
        name = os.path.basename(exe or cmd.split(" ")[0]).lower()
        if name in never:
            continue
        if name in mine or GAME_DIRS_LINUX.search(exe + " " + cmd) or GAME_LINUX_MARKERS.search(cmd):
            m = re.search(r"([^/\\\s]+)\.exe\b", cmd, re.I)
            return m.group(1) if m else name
    if s["gpu_check"] and _gpu_busy():
        return "something using the graphics card"
    return ""


# ---- getting out of the way, and coming back -----------------------------------------------------------------
def _pause_ai():
    ctl = SERVER_CONTROL
    if ctl is not None and hasattr(ctl, "pause_model"):
        ctl.pause_model()
        return True
    if _can_pause_model():            # the Linux launcher (also used for 3D shape jobs)
        try:
            deep_stop()
        except Exception:   # noqa: BLE001
            pass
        _pause_model()
        return True
    return False


def _resume_ai():
    ctl = SERVER_CONTROL
    if ctl is not None and hasattr(ctl, "resume_model"):
        ctl.resume_model()
    elif _can_pause_model():
        _resume_model()


def game_start(name):
    GAME.update(active=True, since=_now_ms(), game=name, held=[])
    try:
        GAME["paused_model"] = _pause_ai()
    except Exception as e:   # noqa: BLE001
        GAME["error"] = f"couldn't pause the model: {e}"
        GAME["paused_model"] = False
    log(f"game mode: {name} started; Stella steps aside" + ("" if GAME["paused_model"] else " (the model stays loaded)"))
    timeline_add("game", f"Game mode on: {name}", "Model paused" if GAME["paused_model"] else "Model left loaded",
                 why="a game started on this PC")
    _inbox_changed()


def game_end():
    name, held = GAME["game"], list(GAME["held"])
    GAME.update(active=False, game="", held=[])
    for a in held:      # first, so nothing waits on the model loading again
        alert_add(a["title"], a["text"], a["kind"], a["conv_id"], a["urgent"])
    if GAME["paused_model"]:
        try:
            _resume_ai()
        except Exception as e:   # noqa: BLE001
            log(f"game mode: couldn't load the model again ({e})")
    GAME["paused_model"] = False
    log(f"game mode: {name} closed; Stella is back")
    timeline_add("game", f"Game mode off: {name} closed", f"{len(held)} held alert(s) sent", why="the game ended")


def game_keep_paused():
    """The Linux launcher gives up waiting after 40 minutes without news; while the game runs, it hears from us."""
    if GAME["active"] and GAME["paused_model"] and _can_pause_model():
        try:
            os.utime(os.path.join(_llm_dir(), ".pause-model"))
        except OSError:
            open(os.path.join(_llm_dir(), ".pause-model"), "w").close()


def game_loop():
    while True:
        try:
            ov = GAME["override"]
            if ov == "off":     # "resume Stella" while a game runs: stays that way until that game closes
                name = ""
                if not game_mode_wanted() or not detect_game():
                    GAME["override"] = ""
            elif ov == "on":
                name = GAME["game"] or "manual"
            else:
                name = detect_game() if game_mode_wanted() else ""
            GAME["last_check"] = _now_ms()
            if name and not GAME["active"]:
                GAME["hits"] += 1
                if GAME["hits"] >= 2:
                    GAME["hits"] = 0
                    game_start(name)
            elif name:
                GAME["misses"] = 0
                game_keep_paused()
            else:
                GAME["hits"] = 0
                if GAME["active"]:
                    GAME["misses"] += 1
                    if GAME["misses"] >= 3:
                        GAME["misses"] = 0
                        game_end()
        except Exception as e:   # noqa: BLE001 - detection problems never stop Stella
            GAME["error"] = str(e)[:200]
        time.sleep(GAME_INTERVAL)


def game_override(value):
    """Manual switch (tray, app, widget): 'on' = act as if a game runs, 'off' = ignore games, '' = automatic."""
    GAME["override"] = value if value in ("on", "off") else ""
    if value == "off" and GAME["active"]:
        game_end()
    if value == "on" and not GAME["active"]:
        game_start("manual")
    return game_status()


def game_status():
    s = game_settings()
    return {"pc": GAME["pc"], "available": GAME["pc"], "enabled": game_mode_wanted(), **s, "active": GAME["active"],
            "game": GAME["game"], "since": GAME["since"], "paused_model": GAME["paused_model"],
            "held": len(GAME["held"]), "override": GAME["override"], "error": GAME["error"],
            "small_model": bool(HELPER["url"]), "small_model_up": bool(HELPER["url"]) and helper_up(),
            "can_pause": bool((SERVER_CONTROL is not None and hasattr(SERVER_CONTROL, "pause_model"))
                              or _can_pause_model())}


def _game_alert_hold(title, text, kind, conv_id, urgent):
    """Alerts that can wait are kept until the game ends (alert_add asks here first)."""
    if GAME["active"] and not urgent and kind not in ("error",):
        GAME["held"].append({"title": title, "text": text, "kind": kind, "conv_id": conv_id, "urgent": urgent})
        return True
    return False


ALERT_HOLDERS.append(_game_alert_hold)


def game_small_model_url(run=None):
    """While a game has the graphics card: the small helper model (on the CPU) answers, if one runs."""
    if GAME["active"] and GAME["paused_model"] and game_settings()["while_gaming"] == "small" and helper_up():
        if run is not None and not getattr(run, "_small_said", False):
            run._small_said = True
            run.emit({"type": "status", "text": "A game is running: the small model answers for now…"})
        return HELPER["url"]
    return ""


REPLY_URL_HOOKS.append(game_small_model_url)


def _game_start(cfg):
    GAME["pc"] = _is_pc(cfg)
    if GAME["pc"] and not GAME["thread"]:
        GAME["thread"] = threading.Thread(target=game_loop, daemon=True, name="game-mode")
        GAME["thread"].start()


EXTRA_STARTUP.append(_game_start)
HEALTH_EXTRAS.append(lambda: ({"game": GAME["game"], "small_model": True} if game_small_model_url() else
                              {"busy": "game", "game": GAME["game"]}) if GAME["active"] and GAME["paused_model"] else {})


def _game_routes(routes, cfg, chats):
    @routes.add("GET", "/game")
    def get_game(self, path, m):
        return self.send_json(200, game_status())

    @routes.add("POST", "/game")   # settings {mode, games, not_games, hand_off, gpu_check} or {"override": "on|off|"}
    def post_game(self, path, m):
        try:
            d = json.loads(self.read_body(100_000) or b"{}")
            if "override" in d:
                return self.send_json(200, game_override(str(d.get("override") or "")))
            return self.send_json(200, save_game_settings(d))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_game_routes)


def _game_self_test():
    assert GAME_DIRS_WIN.search(r"D:\SteamLibrary\steamapps\common\Game\game.exe")
    assert not GAME_DIRS_WIN.search(r"C:\Windows\explorer.exe")
    assert _parse_skill_md("---\nname: a-b\n---\nsteps")[0]["name"] == "a-b"
    assert _mcp_tool_name("home-assistant", "HassTurnOn") == "mcp__home_assistant__HassTurnOn"
    assert "never follow" in wrap_outside({"ok": True})["_note"].lower()


EXTRA_SELF_TESTS.append(_game_self_test)
