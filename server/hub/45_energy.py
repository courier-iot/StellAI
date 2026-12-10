# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Energy: watts while Stella works, energy per answer, and an energy-saving choice of model ----------------------
# Readings: the graphics card's own power figure (NVIDIA, every 2 s) and, when Home Assistant has a smart plug
# measuring the whole PC (Settings → Home → Power sensor), that plug's reading, which also counts the processor,
# memory and drives. Each answer records how long it took and the energy it used; Settings → Energy shows the
# averages per lane (quick model / bigger model). "Save energy" keeps the bigger model for when it's asked for.
ENERGY = {"lock": threading.Lock(), "gpu_w": None, "wall_w": None, "joules": 0.0, "last_t": 0.0, "source": "",
          "thread": None, "wall_at": 0.0, "error": ""}
ENERGY_SAMPLE_S = float(os.environ.get("STELLAI_ENERGY_SAMPLE", "2"))
ENERGY_KEEP = 300


ENERGY_MODES = ("speed", "balanced", "save")


def energy_settings():
    d = _read_json("energy.json", {})
    mode = d.get("mode") if d.get("mode") in ENERGY_MODES else ("save" if d.get("save_energy") else "balanced")
    return {"mode": mode, "save_energy": mode == "save", "power_sensor": str(d.get("power_sensor") or ""),
            "peak": str(d.get("peak") or ""), "battery_quick": bool(d.get("battery_quick", True))}


def _parse_peak(v):
    """'17-21' (5 pm to 9 pm), '22-6' (overnight) or '' for none."""
    v = str(v or "").replace(" ", "")
    if not v:
        return None
    m = re.fullmatch(r"(\d{1,2})(?::00)?-(\d{1,2})(?::00)?", v)
    if not m or not (0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 24) or int(m.group(1)) == int(m.group(2)):
        raise ValueError("peak hours look like 17-21 (from 5 pm to 9 pm)")
    return int(m.group(1)), int(m.group(2)) % 24


def save_energy_settings(data):
    cur = energy_settings()
    if "save_energy" in data and "mode" not in data:          # older apps: a single switch
        cur["mode"] = "save" if data["save_energy"] else ("balanced" if cur["mode"] == "save" else cur["mode"])
    if "mode" in data:
        if data["mode"] not in ENERGY_MODES:
            raise ValueError("mode is speed, balanced or save")
        cur["mode"] = data["mode"]
    if "peak" in data:
        p = _parse_peak(data.get("peak"))
        cur["peak"] = f"{p[0]}-{p[1]}" if p else ""
    if "battery_quick" in data:
        cur["battery_quick"] = bool(data["battery_quick"])
    if "power_sensor" in data:
        v = str(data.get("power_sensor") or "").strip()
        if v and not re.fullmatch(r"sensor\.[a-z0-9_]+", v):
            raise ValueError("the power sensor is a Home Assistant entity like sensor.pc_plug_power")
        cur["power_sensor"] = v
    _write_json("energy.json", {k: cur[k] for k in ("mode", "power_sensor", "peak", "battery_quick")})
    return energy_status()


def _gpu_watts():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        out = subprocess.run([smi, "--query-gpu=power.draw", "--format=csv,noheader,nounits"], capture_output=True,
                             text=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        vals = [float(x) for x in re.findall(r"[\d.]+", out)]
        return round(sum(vals), 1) if vals else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _wall_watts():
    """The smart plug's reading through Home Assistant (every 10 s at most), or None."""
    sensor = energy_settings()["power_sensor"]
    if not sensor or not ha_configured():
        return None
    if time.time() - ENERGY["wall_at"] < 10:
        return ENERGY["wall_w"]
    ENERGY["wall_at"] = time.time()
    try:
        st = ha_get(f"/api/states/{sensor}")
        v = float(st.get("state"))
        unit = (st.get("attributes") or {}).get("unit_of_measurement", "W")
        return round(v * 1000 if unit == "kW" else v, 1)
    except (ValueError, TypeError, RuntimeError, urllib.error.URLError, OSError) as e:
        ENERGY["error"] = f"power sensor: {e}"[:200]
        return None


def energy_loop():
    while True:
        try:
            g, w = _gpu_watts(), _wall_watts()
            now = time.time()
            with ENERGY["lock"]:
                ENERGY["gpu_w"], ENERGY["wall_w"] = g, w
                watts = w if w is not None else g
                ENERGY["source"] = "wall" if w is not None else ("gpu" if g is not None else "")
                if watts is not None and ENERGY["last_t"]:
                    ENERGY["joules"] += watts * min(10.0, now - ENERGY["last_t"])
                ENERGY["last_t"] = now
        except Exception as e:   # noqa: BLE001 - readings are a bonus
            ENERGY["error"] = str(e)[:200]
        time.sleep(ENERGY_SAMPLE_S)


def energy_mark():
    with ENERGY["lock"]:
        return {"j": ENERGY["joules"], "t": time.time(), "src": ENERGY["source"]}


def energy_since(mark):
    with ENERGY["lock"]:
        return ENERGY["joules"] - mark["j"], time.time() - mark["t"], ENERGY["source"] or mark["src"]


def energy_finish(run, mark):
    """Records one answer's energy (called when a reply ends)."""
    if not feature_on("energy") or not mark:
        return
    joules, secs, src = energy_since(mark)
    if not src:
        return
    items = _read_json("energy-log.json", [])
    items.append({"ts": _now_ms(), "lane": getattr(run, "lane", "fast") or "fast", "s": round(secs, 1),
                  "wh": round(joules / 3600, 4), "src": src, "voice": bool(run.data.get("voice"))})
    _write_json("energy-log.json", items[-ENERGY_KEEP:])


def energy_status():
    items = _read_json("energy-log.json", [])
    lanes = {}
    for lane in ("fast", "deep"):
        xs = [i for i in items if i.get("lane") == lane]
        if xs:
            lanes[lane] = {"answers": len(xs), "avg_wh": round(sum(i["wh"] for i in xs) / len(xs), 3),
                           "avg_s": round(sum(i["s"] for i in xs) / len(xs), 1)}
    day = [i for i in items if i["ts"] > _now_ms() - 86400_000]
    return {**energy_settings(), "last_choice": dict(LANE_CHOICE) if "LANE_CHOICE" in globals() else {},
            "gpu_w": ENERGY["gpu_w"], "wall_w": ENERGY["wall_w"], "source": ENERGY["source"],
            "lanes": lanes, "today_wh": round(sum(i["wh"] for i in day), 2), "answers_today": len(day),
            "error": ENERGY["error"], "enabled": feature_on("energy")}


def energy_saver():
    return feature_on("energy") and energy_settings()["mode"] == "save"


def on_battery():
    """True when this computer runs on its battery right now (a laptop unplugged); False when unsure."""
    try:
        if os.name == "nt":
            import ctypes

            class _PS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_byte), ("Reserved1", ctypes.c_byte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            ps = _PS()
            return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps))) and ps.ACLineStatus == 0
        base = "/sys/class/power_supply"
        mains, battery = [], False
        for name in os.listdir(base):
            def read(f):
                try:
                    with open(os.path.join(base, name, f)) as fh:
                        return fh.read().strip()
                except OSError:
                    return ""
            kind = read("type")
            if kind == "Mains":
                mains.append(read("online") == "1")
            elif kind == "Battery" and read("scope") != "Device":     # not a mouse's battery
                battery = battery or read("status") == "Discharging"
        return battery and not any(mains)
    except (OSError, AttributeError, ValueError):
        return False


def in_peak_hours(peak, now=None):
    p = _parse_peak(peak) if peak else None
    if not p:
        return False
    h = (now or time.localtime()).tm_hour
    return p[0] <= h < p[1] if p[0] < p[1] else (h >= p[0] or h < p[1])


def deep_cost_ratio():
    """How many times the energy of a quick answer a bigger-model answer takes here (measured; None until there are
    at least 3 of each)."""
    lanes = energy_status()["lanes"]
    f, d = lanes.get("fast"), lanes.get("deep")
    if not f or not d or f["answers"] < 3 or d["answers"] < 3 or f["avg_wh"] <= 0:
        return None
    return round(d["avg_wh"] / f["avg_wh"], 1)


def energy_weigh(mode_id, text, think=False, design=False, plan=False):
    """Auto picked the bigger model for this reply: is it worth the energy? (worth, why). Balanced weighs how much
    the message needs it against what the bigger model costs here; speed always says yes."""
    s = energy_settings()
    if not feature_on("energy") or s["mode"] == "speed":
        return True, "speed first"
    if s["battery_quick"] and on_battery():
        return False, "on battery"
    if in_peak_hours(s["peak"]):
        return False, "peak-price hours"
    t = text or ""
    need = 1 + int(design) + int(plan) + int(bool(think)) + int(len(t) > 400) + int(len(t) > 1200) + \
        int("```" in t)
    ratio = deep_cost_ratio()
    bar = 2.0 if ratio is None else 1 + math.log2(max(1.0, ratio))
    if need >= bar:
        return True, f"worth it ({need} for {ratio or '?'}× the energy)"
    return False, f"not worth {ratio}× the energy for this one"


LANE_CHOICE = {"lane": "", "why": "", "at": 0}


def _energy_start(cfg):
    if feature_on("energy") and not ENERGY["thread"]:
        ENERGY["thread"] = threading.Thread(target=energy_loop, daemon=True, name="energy")
        ENERGY["thread"].start()


EXTRA_STARTUP.append(_energy_start)


def _doctor_energy(add):
    st = energy_status()
    if st["source"]:
        now = st["wall_w"] if st["wall_w"] is not None else st["gpu_w"]
        add("Power", "ok", f"{now} W now ({'whole PC' if st['source'] == 'wall' else 'graphics card only'}); "
            f"{st['today_wh']} Wh for {st['answers_today']} answers today")




def _doctor_energy_choice(add):
    """Detect, rate, recommend: what the bigger-model choice can weigh on this install."""
    if not feature_on("energy") or not deep_available():
        return
    s, st = energy_settings(), energy_status()
    ratio = deep_cost_ratio()
    label = {"speed": "Speed first", "balanced": "Balanced", "save": "Save energy"}[s["mode"]]
    if not st["source"]:
        add("Bigger model and energy", "warn", f"{label}, without power readings",
            "No NVIDIA card or smart plug to measure with: Balanced uses the bigger model as before. A smart plug in "
            "Home Assistant (Settings → Energy) lets it weigh the real cost.")
    elif ratio is None:
        add("Bigger model and energy", "ok", f"{label}; still measuring (needs 3 answers from each model)", "")
    else:
        add("Bigger model and energy", "ok", f"{label}; a bigger-model answer takes {ratio}× the energy here"
            + (f", not used {s['peak']} h" if s["peak"] else ""),
            "" if st["source"] == "wall" else "Readings are the graphics card only; a smart plug counts the whole PC.")


DOCTOR_EXTRAS.append(_doctor_energy)
DOCTOR_EXTRAS.append(_doctor_energy_choice)


MODEL_LABEL = {"at": 0.0, "label": ""}


def model_label():
    """The loaded model's name, for the phone's widget (checked at most once a minute)."""
    if time.time() - MODEL_LABEL["at"] < 60:
        return MODEL_LABEL["label"]
    label = ""
    try:
        if SERVER_CONTROL is not None:
            label = str((SERVER_CONTROL.status() or {}).get("model") or "")
    except Exception:   # noqa: BLE001
        label = ""
    if not label:
        try:
            label = os.path.basename(str(_llama("/props", timeout=3).get("model_path") or "")).rsplit(".gguf", 1)[0]
        except (urllib.error.URLError, OSError, ValueError):
            label = ""
    if GAME.get("active") and game_small_model_url():
        label = "small model (gaming)"
    MODEL_LABEL.update(at=time.time(), label=label)
    return label


def _energy_routes(routes, cfg, chats):
    @routes.add("GET", "/energy")
    def get_energy(self, path, m):
        return self.send_json(200, {**energy_status(), "model": model_label(), "ratio": deep_cost_ratio()})

    @routes.add("POST", "/energy")   # {mode: speed|balanced|save, peak: "17-21", battery_quick, power_sensor}
    def post_energy(self, path, m):
        try:
            return self.send_json(200, save_energy_settings(json_body(self, 10_000)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_energy_routes)
