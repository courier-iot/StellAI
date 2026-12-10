# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Making things (0.47): 3D printers (OctoPrint / Moonraker), images (ComfyUI), the Mocap Trainer S link ----------
#
# 3D printer: Stella checks the printer (state, temperatures, progress, time left), shows its camera on the screens,
# pauses, resumes or cancels, and prints. Printing a part she designed in CAD mode slices its STL first with
# PrusaSlicer (or SuperSlicer) on this server, using the slicer profile you exported for your printer. Starting a
# print always asks first (it heats up and moves); cancelling never does.
#
# ComfyUI: Stella makes pictures on your own graphics card (concept art, textures for the 3D Modeler, ideas) with
# the checkpoints you have in ComfyUI. The pictures land in the chat like photos and can go on the screens.
#
# Mocap Trainer S: your movement app sends the clips it records (.vrma) straight to Stella's avatar, with when to
# play them and which moods they fit (docs/mocap-link.md). Stella then plays them on every avatar screen.

# ---- 3D printer ----------------------------------------------------------------------------------------------------------
def _printer_get(c, path, **kw):
    if c["kind"] == "octoprint":
        return svc_http("GET", c["url"] + path, headers={"X-Api-Key": c.get("key", "")}, **kw)
    return svc_http("GET", c["url"] + path, headers={"X-Api-Key": c["key"]} if c.get("key") else {}, **kw)


def _printer_post(c, path, body=None, form=None):
    h = {"X-Api-Key": c["key"]} if c.get("key") else {}
    return svc_http("POST", c["url"] + path, headers=h, body=body if form is None else None, form=form)


def printer_status(c=None):
    c = c or svc_need("printer")
    if c["kind"] == "octoprint":
        try:
            p = _printer_get(c, "/api/printer") or {}
        except RuntimeError as e:
            if "409" in str(e):
                return {"state": "not connected to the printer", "printing": False}
            raise
        j = _printer_get(c, "/api/job") or {}
        t = p.get("temperature") or {}
        prog = j.get("progress") or {}
        left = prog.get("printTimeLeft")
        return {"state": (p.get("state") or {}).get("text", ""), "printing": bool(((p.get("state") or {}).get("flags") or {}).get("printing")),
                "file": ((j.get("job") or {}).get("file") or {}).get("name"),
                "progress_pct": round(prog.get("completion") or 0, 1), "minutes_left": round(left / 60) if left else None,
                "nozzle": {k: (t.get("tool0") or {}).get(k) for k in ("actual", "target")},
                "bed": {k: (t.get("bed") or {}).get(k) for k in ("actual", "target")}}
    r = (_printer_get(c, "/printer/objects/query?print_stats&display_status&extruder&heater_bed&virtual_sdcard") or {})
    st = (r.get("result") or {}).get("status") or {}
    ps, ds = st.get("print_stats") or {}, st.get("display_status") or {}
    prog = ds.get("progress") or (st.get("virtual_sdcard") or {}).get("progress") or 0
    dur = ps.get("print_duration") or 0
    left = (dur / prog - dur) if prog > 0.02 else None
    return {"state": ps.get("state", ""), "printing": ps.get("state") == "printing", "file": ps.get("filename"),
            "progress_pct": round(prog * 100, 1), "minutes_left": round(left / 60) if left else None,
            "nozzle": {"actual": (st.get("extruder") or {}).get("temperature"), "target": (st.get("extruder") or {}).get("target")},
            "bed": {"actual": (st.get("heater_bed") or {}).get("temperature"), "target": (st.get("heater_bed") or {}).get("target")}}


def printer_files(c=None):
    c = c or svc_need("printer")
    if c["kind"] == "octoprint":
        r = _printer_get(c, "/api/files/local?recursive=true") or {}
        return [f["path"] for f in r.get("files", []) if f.get("type") == "machinecode"][:100]
    r = _printer_get(c, "/server/files/list?root=gcodes") or {}
    return [f["path"] for f in (r.get("result") or [])][:100]


def slicer_exe():
    for n in ("prusa-slicer", "PrusaSlicer", "superslicer", "SuperSlicer", "prusa-slicer-console.exe"):
        p = shutil.which(n)
        if p:
            return p
    return ""


def slicer_profile():
    p = _ext_path(os.path.join("printer", "profile.ini"))
    return p if os.path.exists(p) else ""


def slice_stl(stl):
    exe = slicer_exe()
    if not exe:
        raise RuntimeError("no slicer here: install PrusaSlicer on the server (Linux: sudo apt install prusa-slicer)")
    if not slicer_profile():
        raise RuntimeError("no slicer profile yet: in PrusaSlicer, File → Export → Export Config, then upload the .ini "
                           "in Settings → Integrations → 3D printer")
    out = os.path.splitext(stl)[0] + ".gcode"
    _run([exe, "--export-gcode", "--load", slicer_profile(), "--output", out, stl], timeout=900)
    return out


def _cad_stl(workspace):
    d = CAD.dir(workspace, "exports")
    stls = sorted(glob.glob(os.path.join(d, "*.stl")), key=os.path.getmtime)
    if not stls:
        raise ValueError(f"no STL of {workspace} yet: export it from CAD mode first (format stl)")
    return stls[-1]


def printer_print(c, file="", cad="", gcode_path=""):
    if cad:
        gcode_path = slice_stl(_cad_stl(cad))
    if gcode_path:
        data = open(gcode_path, "rb").read()
        name = os.path.basename(gcode_path)
        if c["kind"] == "octoprint":
            _printer_post(c, "/api/files/local", form=multipart({"select": "true", "print": "true"},
                                                                [("file", name, data, "application/octet-stream")]))
        else:
            _printer_post(c, "/server/files/upload", form=multipart({"print": "true"},
                                                                    [("file", name, data, "application/octet-stream")]))
        return name
    if not file:
        raise ValueError("which file? one on the printer (action=files), or cad=<workspace> to print a CAD part")
    if c["kind"] == "octoprint":
        _printer_post(c, "/api/files/local/" + urllib.parse.quote(file), {"command": "select", "print": True})
    else:
        _printer_post(c, "/printer/print/start?filename=" + urllib.parse.quote(file))
    return file


def tool_printer(args):
    c = svc_need("printer")
    action = str(args.get("action") or "status").lower()
    if action == "status":
        s = printer_status(c)
        return s, f"Printer: {s['state']}" + (f", {s['progress_pct']}%" if s.get("printing") else "")
    if action == "files":
        return {"files": printer_files(c)}, "Listed the printer's files"
    if action == "print":
        name = printer_print(c, str(args.get("file") or ""), str(args.get("cad") or ""))
        timeline_add("printer", f"Printing {name}")
        return {"printing": name}, f"Started printing {name}"
    if action in ("pause", "resume", "cancel"):
        if c["kind"] == "octoprint":
            body = {"command": "cancel"} if action == "cancel" else {"command": "pause", "action": action}
            _printer_post(c, "/api/job", body)
        else:
            _printer_post(c, f"/printer/print/{action}")
        timeline_add("printer", f"Print {action}")
        return {"done": action}, f"Print {action}d" if action != "cancel" else "Print cancelled"
    if action == "camera":
        show, room = show_on_screen({"what": "image", "image": "/printer/camera.jpg", "refresh": 2,
                                     "title": "3D printer", "room": args.get("room") or ""})
        return {"showing": "printer camera", "room": room or "all"}, "Showing the printer's camera"
    raise ValueError("action: status, files, print, pause, resume, cancel, camera")


service("printer", "3D printer (OctoPrint or Moonraker)", "Stella checks your 3D printer, shows its camera on the "
        "screens, pauses or cancels, and prints, including parts she designed in CAD mode (sliced here with PrusaSlicer). "
        "Starting a print asks you first.",
        [{"name": "kind", "label": "Printer software", "options": ["octoprint", "moonraker"]},
         {"name": "url", "label": "Address", "placeholder": "http://octopi.local or http://192.168.1.30:7125"},
         {"name": "key", "label": "API key (OctoPrint: Settings → Application Keys; Moonraker: only if it needs one)",
          "secret": True, "optional": True},
         {"name": "camera", "label": "Camera snapshot address (optional)", "optional": True,
          "placeholder": "http://octopi.local/webcam/?action=snapshot"}],
        lambda c: _printer_test(c), "docs/integrations.md#3d-printer")


def _printer_test(c):
    if c.get("kind") not in ("octoprint", "moonraker"):
        raise ValueError("printer software: octoprint or moonraker")
    if c["kind"] == "octoprint":
        v = _printer_get(c, "/api/version") or {}
        return {"version": v.get("server", "")}
    v = (_printer_get(c, "/server/info") or {}).get("result") or {}
    return {"version": v.get("moonraker_version", ""), "klippy": v.get("klippy_state", "")}


_svc_filter("printer", "printer")
APPROVAL_CHECKS.append(lambda name, args: name == "printer" and str((args or {}).get("action") or "").lower() == "print")
SERVER_TOOLS["printer"] = (tool_printer, _fn(
    "printer", "The user's 3D printer: action=status (state, temperatures, progress, minutes left), files, print (file "
               "on the printer, or cad=<CAD workspace> to slice its latest STL export and print it; the user is asked "
               "first), pause, resume, cancel, camera (its camera on the screens: room).",
    {"action": _p("status | files | print | pause | resume | cancel | camera"), "file": _p("For print: a file on the printer"),
     "cad": _p("For print: a CAD workspace to slice and print"), "room": _p("For camera")},
    ["action"]))
CHANGING_TOOLS.add("printer")
TOOL_GROUPS["printer"] = ["printer"]
TOOL_TRIGGERS["printer"] = re.compile(r"\b(printer|3d.?print\w*|print(ing)? (the|my|that) (part|bracket|case|model|enclosure|design)|print (it|this|that) (on the printer|in 3d)|"
                                     r"the print|octoprint|klipper|moonraker|nozzle|filament|bed temp\w*|benchy|g-?code)\b", re.I)


def _printer_routes(routes, cfg, chats):
    @routes.add("GET", "/printer/camera.jpg")
    def get_printer_cam(self, path, m):
        c = svc_conf("printer")
        url = c.get("camera") or (c["url"] + "/webcam/?action=snapshot" if c.get("kind") == "octoprint" else "")
        if not url:
            return self.send_json(404, {"error": "the printer has no camera set"})
        try:
            data, ctype = svc_http("GET", url, raw=True, timeout=10)
        except RuntimeError as e:
            return self.send_json(502, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", ctype or "image/jpeg")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    @routes.add("POST", "/printer/profile")    # the slicer profile (.ini exported from PrusaSlicer)
    def post_profile(self, path, m):
        data = self.read_body(5_000_000) or b""
        if b"=" not in data[:5000] or b"\x00" in data:
            return self.send_json(400, {"error": "that isn't a slicer config (.ini)"})
        p = _ext_path(os.path.join("printer", "profile.ini"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return self.send_json(200, {"ok": True, "slicer": bool(slicer_exe())})


EXTRA_ROUTES.append(_printer_routes)


# ---- ComfyUI: pictures on your own graphics card ----------------------------------------------------------------------
COMFY_WORKFLOW = {      # a plain text-to-image graph (ComfyUI's API format); works with SD 1.5, SDXL and similar
    "3": {"class_type": "KSampler", "inputs": {"seed": 0, "steps": 25, "cfg": 7, "sampler_name": "euler", "scheduler": "normal",
                                               "denoise": 1, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0],
                                               "latent_image": ["5", 0]}},
    "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ""}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
    "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["4", 1]}},
    "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["4", 1]}},
    "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
    "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "stellai", "images": ["8", 0]}},
}
COMFY_NEGATIVE = "blurry, low quality, watermark, text, deformed"


def comfy_checkpoints(c=None):
    c = c or svc_need("comfyui")
    info = svc_http("GET", c["url"] + "/object_info/CheckpointLoaderSimple") or {}
    req = (((info.get("CheckpointLoaderSimple") or {}).get("input") or {}).get("required") or {}).get("ckpt_name") or [[]]
    return list(req[0]) if req and isinstance(req[0], list) else []


# ---- one graphics card, shared (0.50) -------------------------------------------------------------------------------------
# The chat model and ComfyUI share the card's memory (a T4 has 16 GB). Pictures wait their turn, one at a time, and
# don't start while the chat model is in the middle of writing; with "Free the graphics card after each picture",
# ComfyUI lets go of its models afterwards so the chat model keeps its room. When this computer's card is short of
# the memory a picture needs, Stella waits a little, then says so instead of crashing something.
GPU_QUEUE = {"cond": threading.Condition(), "line": [], "busy": "", "since": 0.0}
GPU_VRAM_WAIT = 90          # seconds to wait for enough free graphics memory before saying so


def gpu_free_mb():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        out = subprocess.run([smi, "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True,
                             text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return max(int(x) for x in out.split() if x.strip().isdigit())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class gpu_turn:
    """with gpu_turn("a picture", need_mb, task): waits for the card, then holds it until the block ends."""

    def __init__(self, label, need_mb=0, task=None, wait_max=600):
        self.label, self.need, self.task, self.wait_max = label, int(need_mb or 0), task, wait_max
        self.ticket = uuid.uuid4().hex
        self.waited = 0.0

    def __enter__(self):
        start = time.time()
        with GPU_QUEUE["cond"]:
            GPU_QUEUE["line"].append(self.ticket)
            try:
                while True:
                    ahead = GPU_QUEUE["line"].index(self.ticket)
                    chat_busy = llama_busy() and time.time() - start < 120   # a reply mid-sentence: let it finish
                    if ahead == 0 and not GPU_QUEUE["busy"] and not chat_busy:
                        free = gpu_free_mb() if self.need else None
                        if free is None or free >= self.need:
                            break
                        if time.time() - start > GPU_VRAM_WAIT:
                            raise RuntimeError(f"the graphics card has {free / 1024:.1f} GB free and a picture needs about "
                                               f"{self.need / 1024:.1f} GB: try a smaller picture, or again in a minute")
                    if time.time() - start > self.wait_max:
                        raise RuntimeError("the graphics card stayed busy for too long; try again later")
                    if self.task:
                        task_check(self.task, None, f"Waiting for the graphics card ({ahead} ahead)" if ahead else
                                   "Waiting for the graphics card")
                    GPU_QUEUE["cond"].wait(2)
            except BaseException:
                GPU_QUEUE["line"].remove(self.ticket)
                GPU_QUEUE["cond"].notify_all()
                raise
            GPU_QUEUE["line"].remove(self.ticket)
            GPU_QUEUE.update(busy=self.label, since=time.time())
        self.waited = time.time() - start
        return self

    def __exit__(self, *exc):
        with GPU_QUEUE["cond"]:
            GPU_QUEUE.update(busy="", since=0.0)
            GPU_QUEUE["cond"].notify_all()
        return False


def gpu_status():
    with GPU_QUEUE["cond"]:
        return {"busy": GPU_QUEUE["busy"], "for_s": round(time.time() - GPU_QUEUE["since"]) if GPU_QUEUE["busy"] else 0,
                "waiting": len(GPU_QUEUE["line"]), "free_mb": gpu_free_mb()}


def comfy_free(c):
    try:
        svc_http("POST", c["url"] + "/free", body={"unload_models": True, "free_memory": True}, timeout=20)
        return True
    except RuntimeError as e:
        log(f"comfyui: couldn't free the graphics card ({e})")
        return False


def comfy_generate(prompt, negative="", width=1024, height=1024, steps=25, seed=None, checkpoint="", task=None):
    import copy
    c = svc_need("comfyui")
    ckpts = comfy_checkpoints(c)
    if not ckpts:
        raise RuntimeError("ComfyUI has no checkpoints (put a model in ComfyUI/models/checkpoints)")
    ck = next((x for x in ckpts if checkpoint and checkpoint.lower() in x.lower()), None) or \
        next((x for x in ckpts if c.get("checkpoint") and c["checkpoint"].lower() in x.lower()), None) or ckpts[0]
    wf = copy.deepcopy(COMFY_WORKFLOW)
    wf["4"]["inputs"]["ckpt_name"] = ck
    wf["6"]["inputs"]["text"] = str(prompt)[:2000]
    wf["7"]["inputs"]["text"] = str(negative or COMFY_NEGATIVE)[:1000]
    wf["5"]["inputs"].update(width=max(256, min(2048, int(width) // 64 * 64)), height=max(256, min(2048, int(height) // 64 * 64)))
    wf["3"]["inputs"].update(steps=max(1, min(80, int(steps))), seed=int(seed if seed is not None else uuid.uuid4().int % 2**31))
    try:
        need = int(float(c.get("need_gb") or 0) * 1024)
    except ValueError:
        need = 0
    with gpu_turn("a picture", need, task):
        try:
            return _comfy_run(c, wf, ck, task)
        finally:
            if (c.get("free_after") or "yes") == "yes":
                comfy_free(c)


def _comfy_run(c, wf, ck, task):
    pid = (svc_http("POST", c["url"] + "/prompt", body={"prompt": wf, "client_id": "stellai"}) or {}).get("prompt_id")
    if not pid:
        raise RuntimeError("ComfyUI didn't take the job")
    end = time.time() + 900
    while time.time() < end:
        h = (svc_http("GET", f"{c['url']}/history/{pid}") or {}).get(pid)
        if h:
            if (h.get("status") or {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI couldn't make it: " + json.dumps((h.get("status") or {}).get("messages", ""))[:200])
            imgs = [im for out in (h.get("outputs") or {}).values() for im in out.get("images", [])]
            if imgs:
                im = imgs[0]
                q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                            "type": im.get("type", "output")})
                data, _ = svc_http("GET", f"{c['url']}/view?{q}", raw=True, timeout=60)
                iid = uuid.uuid4().hex[:16]
                if IMAGE_DIR:
                    with open(os.path.join(IMAGE_DIR, iid + ".jpg"), "wb") as f:
                        f.write(data)          # a PNG under the photos' name: browsers show it all the same
                return iid, ck
        if task:
            task_check(task, None, "Drawing…")
        time.sleep(1.5)
    raise RuntimeError("ComfyUI took too long")


def tool_generate_image(args):
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("what should the picture show?")
    iid, ck = comfy_generate(prompt, args.get("negative") or "", args.get("width") or 1024, args.get("height") or 1024,
                             args.get("steps") or 25, args.get("seed"), args.get("checkpoint") or "")
    timeline_add("image", "Made a picture", prompt[:200])
    texture = ""
    if args.get("for_model"):            # straight into a 3D Modeler workspace, for Stella to put on a model
        ws = re.sub(r"[^\w .-]+", "", str(args["for_model"])).strip()[:60]
        if not ws or not os.path.isdir(_ws_dir(ws)):
            raise ValueError(f"no 3D Modeler workspace called {args['for_model']}")
        os.makedirs(_ws_dir(ws, "textures"), exist_ok=True)
        texture = _ws_dir(ws, "textures", re.sub(r"[^\w-]+", "_", prompt[:40]).strip("_").lower() + f"_{iid[:6]}.png")
        shutil.copy(os.path.join(IMAGE_DIR, iid + ".jpg"), texture)
    if args.get("show_on_screen"):
        show_on_screen({"what": "image", "image": f"image:{iid}", "title": prompt[:80], "room": args.get("room") or ""})
    out = {"image": f"image:{iid}", "checkpoint": ck}
    if texture:
        out["texture"] = texture
        out["next"] = "use this file as an image texture in blender_step (it's in the workspace's textures folder)"
    return out, f"Made a picture" + (" for the 3D model" if texture else "") + f"\n![{prompt[:60]}](image:{iid})"


service("comfyui", "ComfyUI (pictures)", "Stella makes pictures on your own graphics card (concept art, textures, "
        "ideas) with the checkpoints in your ComfyUI. They land in the chat and can go on the screens.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:8188"},
         {"name": "checkpoint", "label": "Preferred checkpoint (part of its name, optional)", "optional": True},
         {"name": "free_after", "label": "Free the graphics card after each picture (the chat model keeps its room)",
          "options": ["yes", "no"]},
         {"name": "need_gb", "label": "Graphics memory a picture needs, in GB (optional: checked when ComfyUI runs on this computer)",
          "optional": True, "placeholder": "6"}],
        lambda c: {"checkpoints": len(comfy_checkpoints(c))}, "docs/integrations.md#comfyui")
_svc_filter("comfyui", "generate_image")
SERVER_TOOLS["generate_image"] = (tool_generate_image, _fn(
    "generate_image", "Make a picture with ComfyUI on the user's graphics card. Write the prompt in English, as a short "
                      "description with style words (e.g. 'a cozy cyberpunk workshop at night, neon, detailed, digital "
                      "painting'). It takes from seconds to a few minutes. The picture appears in the chat; "
                      "show_on_screen=true also puts it on the screens.",
    {"prompt": _p("What the picture shows, in English"), "negative": _p("What to avoid (optional)"),
     "width": _p("Pixels (default 1024)", "integer"), "height": _p("Pixels (default 1024)", "integer"),
     "steps": _p("Quality vs. time, 10-50 (default 25)", "integer"), "seed": _p("Same seed = same picture", "integer"),
     "checkpoint": _p("Which model (part of its name, optional)"), "show_on_screen": _p("Also put it on the screens", "boolean"),
     "for_model": _p("A 3D Modeler workspace: saves it there as a texture (ask for a seamless/tileable texture)"),
     "room": _p("Which room's screen")},
    ["prompt"]))
TOOL_GROUPS["generate_image"] = ["generate_image"]
TOOL_TRIGGERS["generate_image"] = re.compile(r"\b(draw|paint|picture of|image of|illustrat\w*|render|concept art|"
                                             r"texture|generate (an? )?(image|picture)|make (me )?(an? )?(image|picture))\b", re.I)


# ---- Mocap Trainer S: movements recorded on the PC, played by Stella's avatar ----------------------------------------
MOCAP_MOODS = ("calm", "happy", "excited", "sad", "angry", "shy", "playful", "thinking", "tired", "surprised", "proud",
               "confused", "loving")


def mocap_add(data, name, when, moods, source="Mocap Trainer S"):
    before = set(_anim_meta())
    add_animation(data, name, when or "idle", "vrma")
    meta = _anim_meta()
    fname = next(iter(set(meta) - before), None) or _clean_name(name or "animation", "vrma")
    m = meta.get(fname, {})
    m["moods"] = [x for x in re.split(r"[+,\s]+", str(moods or "").lower()) if x in MOCAP_MOODS]
    m["source"] = str(source)[:40]
    m["added"] = _now_ms()
    meta[fname] = m
    _save_anim_meta(meta)
    timeline_add("avatar", f"New movement from {source}: {fname}", ", ".join(m["moods"]))
    return fname, m


def _mocap_context(data):
    """Stella knows which of her movements fit which moods, so she can pick one that matches how she feels."""
    try:
        meta = _anim_meta()
    except Exception:   # noqa: BLE001
        return "", ""
    tagged = [f"{os.path.splitext(k)[0].split('@')[0]} ({', '.join(v['moods'])})" for k, v in meta.items() if v.get("moods")]
    if not tagged:
        return "", ""
    return ("Movements you can play with avatar_gesture, by mood: " + "; ".join(tagged[:40]) +
            ". Now and then, pick one that fits how you feel about what you're saying."), ""


CONTEXT_EXTRAS.append(_mocap_context)


def _mocap_routes(routes, cfg, chats):
    @routes.add("GET", "/mocap")        # what Mocap Trainer S needs to know (docs/mocap-link.md)
    def get_mocap(self, path, m):
        meta = _anim_meta()
        return self.send_json(200, {"link": 1, "accepts": ["vrma"], "max_mb": 60, "when": list(ANIM_WHEN), "moods": list(MOCAP_MOODS),
                                    "clips": [{"file": k, "when": v.get("when"), "moods": v.get("moods", []),
                                               "source": v.get("source", "")} for k, v in sorted(meta.items())]})

    @routes.add("POST", "/mocap/clips")  # raw .vrma; ?name=Wave_hello&when=greeting&moods=happy+playful
    def post_mocap_clip(self, path, m):
        q = parse_qs(urlparse(self.path).query)
        try:
            fname, meta = mocap_add(self.read_body(60_000_000) or b"", q.get("name", ["clip"])[0], q.get("when", [""])[0],
                                    q.get("moods", [""])[0], q.get("source", ["Mocap Trainer S"])[0])
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"file": fname, **meta})

    @routes.add("POST", "/mocap/play")   # {"name": "Wave_hello"}: try a clip on every avatar screen right away
    def post_mocap_play(self, path, m):
        name = " ".join(str(json_body(self).get("name") or "").split())[:60]
        if not name:
            return self.send_json(400, {"error": "which clip?"})
        AVATAR_BUS.post({"state": "gesture", "text": name, "source": "mocap", "device": "mocap"})
        return self.send_json(200, {"playing": name})


EXTRA_ROUTES.append(_mocap_routes)


def _gpu_routes(routes, cfg, chats):
    @routes.add("GET", "/gpu")
    def get_gpu(self, path, m):
        return self.send_json(200, gpu_status())


EXTRA_ROUTES.append(_gpu_routes)
