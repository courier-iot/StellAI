# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Firmware: Stella writes, compiles and flashes boards herself (0.46) ---------------------------------------------
# With arduino-cli (downloaded into StellAI's tools folder from Arduino's GitHub releases, checksum checked), Stella
# can work on firmware for the ESP32 and Arduino boards plugged into the server: start from the StellAI arm firmware
# (carried inside this file), change it, compile it (and read the compiler's errors to fix them), and flash it.
# Sketches live in the data folder (firmware/<name>/<name>.ino), with the previous version kept as <name>.ino.bak.
#
# Flashing always asks first (it replaces what the board runs, and an arm moves on the new code): the OK goes to the
# inbox like other actions. The board's device connection is closed for the upload and opened again afterwards, so
# Stella can test the new firmware straight away.

ARM_FIRMWARE = EMBED("stellai-arm.ino")  # end of the arm firmware  (build_hub.py puts stellai-arm.ino here)
CAM_FIRMWARE = EMBED("stellai-cam.ino")  # end of the camera firmware  (build_hub.py puts stellai-cam.ino here)
ESP32_INDEX = "https://espressif.github.io/arduino-esp32/package_esp32_index.json"
BOARD_FAMILIES = {          # what people call a board -> (core, fqbn)
    "esp32": ("esp32:esp32", "esp32:esp32:esp32"), "esp32-s3": ("esp32:esp32", "esp32:esp32:esp32s3"),
    "esp32-c3": ("esp32:esp32", "esp32:esp32:esp32c3"), "uno": ("arduino:avr", "arduino:avr:uno"),
    "nano": ("arduino:avr", "arduino:avr:nano"), "mega": ("arduino:avr", "arduino:avr:mega"),
    "pico": ("rp2040:rp2040", "rp2040:rp2040:rpipico"),
    # cameras (0.52): the AI-Thinker ESP32-CAM, and the Seeed XIAO ESP32-S3 Sense (PSRAM on for the camera)
    "esp32-cam": ("esp32:esp32", "esp32:esp32:esp32cam"),
    "xiao-s3": ("esp32:esp32", "esp32:esp32:XIAO_ESP32S3:PSRAM=opi"),
}
FIRMWARE_LIBS = {"esp32:esp32": ["ArduinoJson", "ESP32Servo", "Adafruit PWM Servo Driver Library"],
                 "arduino:avr": ["ArduinoJson", "Servo", "Adafruit PWM Servo Driver Library"]}


def arduino_cli_exe():
    exe = "arduino-cli.exe" if _win() else "arduino-cli"
    p = tools_dir("arduino-cli", exe)
    return p if os.path.exists(p) else shutil.which(exe) or ""


def arduino_env():
    """arduino-cli keeps its cores, libraries and downloads in StellAI's tools folder, not in your home folder."""
    base = tools_dir("arduino-cli")
    return {"ARDUINO_DIRECTORIES_DATA": os.path.join(base, "data"),
            "ARDUINO_DIRECTORIES_DOWNLOADS": os.path.join(base, "downloads"),
            "ARDUINO_DIRECTORIES_USER": os.path.join(base, "user"),
            "ARDUINO_BOARD_MANAGER_ADDITIONAL_URLS": ESP32_INDEX, "ARDUINO_UPDATER_ENABLE_NOTIFICATION": "false"}


def arduino(args, timeout=900):
    exe = arduino_cli_exe()
    if not exe:
        raise RuntimeError("arduino-cli isn't installed (Settings → Setup checklist → arduino-cli)")
    return _run([exe] + args, timeout=timeout, env=arduino_env())


def arduino_version():
    try:
        out = arduino(["version", "--json"], timeout=30)
        return str(json.loads(out).get("VersionString") or "")
    except Exception:   # noqa: BLE001
        return ""


def install_arduino_cli(task=None):
    rel = _http_json(f"{GH_API}/repos/arduino/arduino-cli/releases/latest")
    ver = str(rel.get("tag_name") or "").lstrip("v")
    plat = "Windows_64bit.zip" if _win() else ("Linux_ARM64.tar.gz" if _arch() == "arm64" else "Linux_64bit.tar.gz")
    name = f"arduino-cli_{ver}_{plat}"
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == name), None)
    if not asset:
        raise RuntimeError(f"couldn't find {name} in arduino-cli's latest release")
    digest = str(asset.get("digest") or "").replace("sha256:", "")
    if not digest:
        sums = next((a for a in rel["assets"] if a.get("name", "").endswith("checksums.txt")), None)
        if sums:
            for line in urllib.request.urlopen(sums["browser_download_url"], timeout=60).read().decode().splitlines():
                if line.strip().endswith(name):
                    digest = line.split()[0]
    if not digest:
        raise RuntimeError("arduino-cli's release doesn't list a checksum, so it wasn't installed")
    arc = download_checked(asset["browser_download_url"], tools_dir("downloads", name), digest, task, "arduino-cli")
    extract_into(arc, tools_dir("arduino-cli"))
    os.remove(arc)
    if not _win():
        os.chmod(tools_dir("arduino-cli", "arduino-cli"), 0o755)
    return arduino_cli_exe()


DEPS["arduino_cli"] = {"label": "arduino-cli", "for": "Stella writing and flashing board firmware (ESP32, Arduino)",
                       "size": "about 40 MB, plus 300 MB+ per board family",
                       "check": lambda: (bool(arduino_cli_exe()), arduino_version()), "install": install_arduino_cli}


# ---- sketches ---------------------------------------------------------------------------------------------------------
def firmware_dir(name=""):
    d = os.path.join(MOVE["base"] or ".", "firmware")
    if name:
        d = os.path.join(d, _sketch_name(name))
    return d


def _sketch_name(name):
    n = re.sub(r"[^A-Za-z0-9_-]+", "-", str(name or "").strip()).strip("-")[:40]
    if not n:
        raise ValueError("what's the sketch called?")
    return n


def sketch_path(name):
    n = _sketch_name(name)
    return os.path.join(firmware_dir(n), n + ".ino")


def sketches():
    d = firmware_dir()
    out = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        p = os.path.join(d, n, n + ".ino")
        if os.path.exists(p):
            out.append({"name": n, "size": os.path.getsize(p), "changed": int(os.path.getmtime(p) * 1000)})
    return out


def sketch_write(name, code):
    code = str(code or "")
    if len(code) < 20 or "setup" not in code or "loop" not in code:
        raise ValueError("that doesn't look like a whole Arduino sketch (it needs setup() and loop())")
    if len(code) > 400_000:
        raise ValueError("that sketch is too big")
    p = sketch_path(name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        shutil.copy2(p, p + ".bak")
    with open(p, "w", encoding="utf-8") as f:
        f.write(code)
    timeline_add("firmware", f"Saved the sketch {os.path.basename(p)}", f"{len(code)} characters")
    return p


def _fqbn(board):
    b = str(board or "").strip().lower()
    if ":" in b:
        return b, ":".join(b.split(":")[:2])
    if b in BOARD_FAMILIES:
        return BOARD_FAMILIES[b][1], BOARD_FAMILIES[b][0]
    raise ValueError("which board? " + ", ".join(BOARD_FAMILIES) + " (or a full FQBN like esp32:esp32:esp32)")


def boards_connected():
    """[{port, name, fqbn}] of the boards arduino-cli sees (old and new JSON layouts)."""
    out = arduino(["board", "list", "--json"], timeout=60)
    data = json.loads(out or "[]")
    rows = data.get("detected_ports", []) if isinstance(data, dict) else data
    found = []
    for r in rows:
        port = (r.get("port") or {}).get("address") or r.get("address") or ""
        boards = r.get("matching_boards") or r.get("boards") or []
        if not port or not (port.startswith(("/dev/tty", "COM")) or (r.get("port") or {}).get("protocol") == "serial"):
            continue
        found.append({"port": port, "name": boards[0]["name"] if boards else "unknown board",
                      "fqbn": boards[0].get("fqbn", "") if boards else ""})
    return found


def firmware_prepare(core, task=None):
    """The board family's core and the libraries the StellAI firmware uses (a few hundred MB the first time)."""
    if task:
        task_check(task, 0.05, "Updating the board list…")
    arduino(["core", "update-index"], timeout=600)
    if task:
        task_check(task, 0.2, f"Installing {core} (this can take a while)…")
    arduino(["core", "install", core], timeout=3600)
    for i, lib in enumerate(FIRMWARE_LIBS.get(core, ["ArduinoJson"])):
        if task:
            task_check(task, 0.7 + 0.1 * i, f"Installing the {lib} library…")
        try:
            arduino(["lib", "install", lib], timeout=600)
        except RuntimeError as e:
            log(f"firmware: {lib}: {e}")
    return True


def _core_installed(core):
    try:
        out = json.loads(arduino(["core", "list", "--json"], timeout=60) or "{}")
        items = out.get("platforms", []) if isinstance(out, dict) else out
        return any(str(p.get("id")) == core for p in items)
    except Exception:   # noqa: BLE001
        return False


def firmware_compile(name, board):
    fqbn, core = _fqbn(board)
    p = sketch_path(name)
    if not os.path.exists(p):
        raise ValueError(f"no sketch called {name}: " + (", ".join(s["name"] for s in sketches()) or "none yet"))
    if not _core_installed(core):
        firmware_prepare(core)
    build = os.path.join(os.path.dirname(p), "build", fqbn.replace(":", "_"))
    exe = arduino_cli_exe()
    r = subprocess.run([exe, "compile", "--fqbn", fqbn, "--build-path", build, "--warnings", "default",
                        os.path.dirname(p)], capture_output=True, text=True, timeout=1800,
                       env=dict(os.environ, **arduino_env()), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = (r.stdout + "\n" + r.stderr).strip()
    ok = r.returncode == 0
    errors = [ln for ln in text.splitlines() if re.search(r"\berror\b", ln, re.I)][:30]
    size = next((ln for ln in text.splitlines() if "Sketch uses" in ln), "")
    timeline_add("firmware", f"Compiled {name} for {fqbn}: {'ok' if ok else 'errors'}", size or (errors[0] if errors else ""))
    return {"ok": ok, "fqbn": fqbn, "size": size, "errors": errors, "output": text[-3000:] if not ok else "",
            "build": build}


def firmware_upload(name, board, port=""):
    c = firmware_compile(name, board)
    if not c["ok"]:
        return {"uploaded": False, **c}
    if not port:
        ports = [b["port"] for b in boards_connected()]
        if len(ports) != 1:
            raise ValueError("which port? " + (", ".join(ports) or "no boards are plugged in"))
        port = ports[0]
    released = None
    with HW["lock"]:
        for k, link in list(HW["links"].items()):
            if link.address == port:
                released = HW["links"].pop(k)
    if released:
        released.close()                 # the port has to be free for the upload
    try:
        out = arduino(["upload", "-p", port, "--fqbn", c["fqbn"], "--input-dir", c["build"],
                       os.path.dirname(sketch_path(name))], timeout=600)
    finally:
        HW["ports_seen"].discard(port)
    time.sleep(3)
    back = ""
    try:
        back = connect_device(port).info["name"]       # the new firmware says hello (if it speaks the protocol)
    except Exception:   # noqa: BLE001 - firmware that isn't a StellAI device is fine too
        pass
    timeline_add("firmware", f"Flashed {name} to {port}", back and f"{back} is back")
    for hook in FIRMWARE_FLASHED:        # e.g. a copy into your Git server (62_working_together)
        try:
            hook(name, board, open(sketch_path(name), encoding="utf-8").read())
        except Exception as e:   # noqa: BLE001 - a hook never fails a flash that worked
            log(f"after flashing: {e}")
    return {"uploaded": True, "port": port, "fqbn": c["fqbn"], "size": c["size"], "device_back": back,
            "output": out[-800:]}


def serial_read(port, seconds=5):
    """What a board prints on its USB serial (its boot messages, its logs), for a few seconds."""
    seconds = max(1, min(20, int(seconds or 5)))
    with HW["lock"]:
        busy = any(l.address == port and l.alive for l in HW["links"].values())
    if busy:
        link = next(l for l in HW["links"].values() if l.address == port)
        return "\n".join(link.log[-30:]) or "(it's connected as a StellAI device; its log is empty)"
    t = _SerialLink(port)
    buf = b""
    end = time.time() + seconds
    try:
        while time.time() < end and len(buf) < 20_000:
            buf += t.read()
    finally:
        t.close()
    return buf.decode("utf-8", "replace")[-6000:]


# ---- Stella's tool ------------------------------------------------------------------------------------------------------
def tool_firmware(args):
    action = str(args.get("action") or "list").lower()
    if action == "list":
        return {"sketches": sketches(), "families": list(BOARD_FAMILIES)}, "Listed the sketches"
    if action == "boards":
        b = boards_connected()
        return {"boards": b}, f"{len(b)} board(s) plugged in"
    if action == "new_arm":
        name = args.get("name") or "stellai-arm"
        p = sketch_write(name, ARM_FIRMWARE)
        return {"saved": os.path.basename(p), "note": "The StellAI arm firmware: edit the JOINTS table, pins and "
                                                      "limits at the top to match the arm."}, f"Started {name} from the arm firmware"
    if action == "new_camera":
        name = args.get("name") or "stellai-cam"
        p = sketch_write(name, CAM_FIRMWARE)
        return {"saved": os.path.basename(p), "note": "The StellAI camera firmware: pick the board (ESP32-CAM or XIAO "
                                                      "ESP32-S3 Sense), Wi-Fi name and password, and the optional pan/tilt, "
                                                      "motion sensor and LED pins at the top. Board for compile/upload: "
                                                      "esp32-cam or xiao-s3."}, f"Started {name} from the camera firmware"
    if action == "read":
        p = sketch_path(args.get("name") or "")
        if not os.path.exists(p):
            raise ValueError("no such sketch")
        return {"name": args.get("name"), "code": open(p, encoding="utf-8").read()}, "Read the sketch"
    if action == "write":
        code = args.get("code") or ""
        if not code and args.get("document"):
            code = _resolve_doc(str(args.get("conversation_id") or ""), args["document"])["text"]
        p = sketch_write(args.get("name") or "", code)
        return {"saved": os.path.basename(p)}, f"Saved {os.path.basename(p)}"
    if action == "compile":
        r = firmware_compile(args.get("name") or "", args.get("board") or "esp32")
        return r, ("Compiled " if r["ok"] else "Compile errors in ") + str(args.get("name"))
    if action == "upload":
        r = firmware_upload(args.get("name") or "", args.get("board") or "esp32", args.get("port") or "")
        return r, (f"Flashed {args.get('name')} to {r.get('port')}" if r.get("uploaded") else "Didn't flash: compile errors")
    if action == "serial":
        return {"output": serial_read(args.get("port") or "", args.get("seconds") or 5)}, "Read the board's output"
    raise ValueError("action: list, boards, new_arm, new_camera, read, write, compile, upload, serial")


def _firmware_ask(name, args):
    """Flashing always asks first."""
    return name == "firmware" and str((args or {}).get("action") or "").lower() == "upload"


APPROVAL_CHECKS.append(_firmware_ask)
TOOL_FILTERS.append(lambda data, name: feature_on("firmware") if name == "firmware" else True)
SERVER_TOOLS["firmware"] = (tool_firmware, _fn(
    "firmware", "Write, compile and flash firmware for ESP32/Arduino boards plugged into the server (arduino-cli). "
                "action: list (sketches), boards (what's plugged in), new_arm / new_camera (start a sketch from the "
                "StellAI arm or camera firmware), read, write (name + the WHOLE sketch as code, or document=a chat document), compile "
                "(name + board: esp32, esp32-s3, esp32-c3, uno, nano, mega, pico or an FQBN; read the errors and fix "
                "them), upload (compiles, then flashes; the user is asked first), serial (what the board prints).",
    {"action": _p("list | boards | new_arm | new_camera | read | write | compile | upload | serial"),
     "name": _p("The sketch's name"), "code": _p("For write: the whole .ino"),
     "document": _p("For write: a chat document holding the sketch"), "board": _p("esp32 (default), esp32-cam, xiao-s3, uno, nano…"),
     "port": _p("For upload/serial: /dev/ttyUSB0, COM3… (optional when one board is plugged in)"),
     "seconds": _p("For serial: how long to listen", "integer")},
    ["action"]))
CHANGING_TOOLS.add("firmware")
TOOL_GROUPS["firmware"] = ["firmware"]
TOOL_TRIGGERS["firmware"] = re.compile(r"\b(firmware|flash|sketch|arduino|esp32|esp-32|compile|upload|\.ino|"
                                       r"microcontroller|pca9685|servo)\b", re.I)


def _firmware_routes(routes, cfg, chats):
    @routes.add("GET", "/firmware")
    def get_firmware(self, path, m):
        info = {"installed": bool(arduino_cli_exe()), "version": arduino_version() if arduino_cli_exe() else "",
                "sketches": sketches(), "families": list(BOARD_FAMILIES), "boards": []}
        if info["installed"]:
            try:
                info["boards"] = boards_connected()
            except Exception as e:   # noqa: BLE001
                info["error"] = str(e)[:200]
        return self.send_json(200, info)


EXTRA_ROUTES.append(_firmware_routes)
