# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- The admin page (0.60): http://SERVER:8092/admin, for a server with no screen ---------------------------------
# Everything the Linux StellAI window does that the web chat couldn't, in a browser: how the computer is doing
# (processor, memory, graphics cards, disk, temperature), which parts are running with Restart buttons, every log
# (live, searchable), updates for StellAI and the engine, and links to the settings that already exist.
# Owner only (the main key, or an owner's device or sign-in), and only from your own network and Tailscale.
import ipaddress as _ipaddress
import platform as _platform

ADMIN_NETS = [_ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10")]
ADMIN = {"engine": None}


def admin_address_ok(addr):
    try:
        ip = _ipaddress.ip_address(str(addr).split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in n for n in ADMIN_NETS if n.version == ip.version)


def _admin_cpu_percent():
    def snap():
        with open("/proc/stat") as f:
            v = [int(x) for x in f.readline().split()[1:]]
        return sum(v), v[3] + (v[4] if len(v) > 4 else 0)
    try:
        t1, i1 = snap()
        time.sleep(0.25)
        t2, i2 = snap()
        return round(100 * (1 - (i2 - i1) / max(1, t2 - t1)), 1)
    except (OSError, ValueError, IndexError):
        return None


def _admin_meminfo():
    try:
        with open("/proc/meminfo") as f:
            m = {ln.split(":")[0]: int(ln.split()[1]) for ln in f if ":" in ln}
        return {"total_gb": round(m["MemTotal"] / 1048576, 1),
                "used_gb": round((m["MemTotal"] - m.get("MemAvailable", m["MemFree"])) / 1048576, 1)}
    except (OSError, KeyError, ValueError):
        ram, _ = detect_memory()
        return {"total_gb": ram, "used_gb": None}


def _admin_cpu_temp():
    best = None
    for p in glob.glob("/sys/class/thermal/thermal_zone*/temp") + glob.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        try:
            with open(p) as f:
                t = int(f.read().strip()) / 1000
            if 0 < t < 130:
                best = max(best or 0, t)
        except (OSError, ValueError):
            continue
    return round(best, 1) if best else None


def admin_gpus():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--query-gpu=index,name,memory.used,memory.total,utilization.gpu,temperature.gpu,"
                              "power.draw", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    cards = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) < 6:
            continue
        num = lambda x: float(x) if re.fullmatch(r"[\d.]+", x or "") else None   # noqa: E731
        cards.append({"index": p[0], "name": p[1], "mem_used_mb": num(p[2]), "mem_total_mb": num(p[3]),
                      "util": num(p[4]), "temp": num(p[5]), "power_w": num(p[6]) if len(p) > 6 else None})
    return cards


def admin_system():
    base = MOVE["base"] or "."
    try:
        du = shutil.disk_usage(base)
        disk = {"total_gb": round(du.total / 2**30, 1), "used_gb": round(du.used / 2**30, 1),
                "free_gb": round(du.free / 2**30, 1)}
    except OSError:
        disk = None
    try:
        with open("/proc/uptime") as f:
            up = int(float(f.read().split()[0]))
    except (OSError, ValueError):
        up = None
    try:
        load = [round(x, 2) for x in os.getloadavg()]
    except (OSError, AttributeError):
        load = None
    return {"host": socket.gethostname(), "os": _platform.platform(terse=True), "python": _platform.python_version(),
            "cpus": os.cpu_count(), "cpu_percent": _admin_cpu_percent(), "load": load, "memory": _admin_meminfo(),
            "cpu_temp": _admin_cpu_temp(), "disk": disk, "uptime_s": up, "gpus": admin_gpus()}


def admin_log_dir():
    d = _llm_dir()
    return os.path.join(d, "logs") if d else ""


def admin_logs():
    """{name: path} for every log there is: the launcher's runs, the engine's, Starseed's."""
    out = {}
    d = admin_log_dir()
    if d and os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if os.path.isfile(p) and (f.endswith(".log") or f in ("last-exit", "engine-rollback")):
                out[f] = p
    sl = tools_dir("starseed.log")
    if os.path.isfile(sl):
        out["starseed.log"] = sl
    return out


def _admin_redact(text):
    for secret in {API_KEY, starseed_settings().get("key", ""), _starseed_secrets().get("device_key", "")}:
        if secret and len(secret) > 6:
            text = text.replace(secret, "[key hidden]")
    return re.sub(r"(Bearer\s+)\S+", r"\1[hidden]", text)


def admin_log_tail(name, lines=400):
    logs = admin_logs()
    if name not in logs:
        raise KeyError(name)
    p = logs[name]
    size = os.path.getsize(p)
    with open(p, "rb") as f:
        f.seek(max(0, size - 600_000))
        text = f.read().decode("utf-8", "replace")
    rows = text.replace("\r", "\n").splitlines()
    return {"name": name, "size": size, "modified": int(os.path.getmtime(p)),
            "lines": [_admin_redact(r) for r in rows[-max(10, min(5000, lines)):]]}


def admin_last_exit():
    d = admin_log_dir()
    try:
        with open(os.path.join(d, "last-exit")) as f:
            return f.read().strip()
    except (OSError, TypeError):
        return ""


def _admin_linux_launcher():
    return bool(SERVER_CONTROL) and hasattr(SERVER_CONTROL, "pid_file") and bool(_llm_dir())


def admin_services():
    st = server_status()
    ss = starseed_settings()
    eng = None
    try:
        with open(os.path.join(admin_log_dir(), "engine-status.json")) as f:
            eng = json.load(f)
    except (OSError, ValueError, TypeError):
        pass
    return {
        "hub": {"running": True, "uptime_s": int(time.time() - STARTED_AT), "can_restart": _admin_linux_launcher()},
        "model": {"running": bool(st.get("loaded")), "sleeping": bool(st.get("sleeping")),
                  "name": st.get("model_path") or st.get("file") or "", "context": st.get("context"),
                  "can_restart": _admin_linux_launcher(), "last_exit": admin_last_exit()},
        "starseed": {"mode": ss["mode"], "status": STARSEED["status"], "error": STARSEED["error"],
                     "restarts": STARSEED["restarts"], "health": starseed_health(ss) if ss["mode"] != "off" else None,
                     "open": starseed_payload()["open"], "install": starseed_install_state()},
        "engine": {"status": eng, "job": ADMIN["engine"], "can_update": bool(_admin_engine_script())},
        "updates": {k: UPDATER.get(k) for k in ("repo", "last_check", "last_result", "release")},
    }


def _admin_engine_script():
    p = os.path.join(_llm_dir(), "stellai-engine.sh") if _llm_dir() else ""
    return p if p and os.path.isfile(p) and not _win() else ""


def admin_restart(what):
    if what == "starseed":
        starseed_supervise(restart=True)
        return "Starseed is restarting."
    if not _admin_linux_launcher():
        raise ValueError("restarting this part is only possible on a Linux server started by StellAI's launcher; "
                         "on Windows, use the StellAI window")
    if what == "model":
        open(os.path.join(_llm_dir(), ".switch-model"), "w").close()     # the launcher loads it again right away
        try:
            with open(SERVER_CONTROL.pid_file) as f:
                os.kill(int(f.read().strip()), 15)
        except (OSError, ValueError):
            os.remove(os.path.join(_llm_dir(), ".switch-model"))
            raise ValueError("couldn't find the model's process (is it running?)")
        timeline_add("settings", "Restarted her model from the admin page")
        return "Her model is reloading (a minute or so)."
    if what == "hub":
        timeline_add("settings", "Restarted the hub from the admin page")
        log("admin: restarting the hub (the launcher starts it again)")
        threading.Timer(1.0, lambda: os._exit(1)).start()
        return "The hub restarts now and is back in a few seconds."
    raise ValueError("restart the model, the hub or starseed")


def admin_engine_update():
    script = _admin_engine_script()
    if not script:
        raise ValueError("the engine's update script isn't on this server (Linux servers set up by stellai-setup.sh)")
    job = ADMIN["engine"]
    if job and job.get("running"):
        raise ValueError("the engine is already being updated")
    log_path = os.path.join(admin_log_dir(), "engine-update.log")
    logf = open(log_path, "ab")
    p = subprocess.Popen(["nice", "-n", "15", "bash", script, "update"], stdout=logf, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True)   # carries on even if the hub restarts
    ADMIN["engine"] = {"running": True, "started": _now_ms(), "log": "engine-update.log"}

    def watch():
        code = p.wait()
        logf.close()
        ADMIN["engine"].update(running=False, code=code, ended=_now_ms())
        alert_add("The engine update finished" if code == 0 else "The engine update didn't finish",
                  "See logs/engine-update.log on the admin page.", kind="info" if code == 0 else "error")
    threading.Thread(target=watch, daemon=True).start()
    timeline_add("settings", "Started an engine update from the admin page")
    return "Building the newest engine next to the current one; Stella keeps running. Follow it in engine-update.log."


def _admin_allowed(handler):
    if not admin_address_ok(handler.client_address[0]):
        handler.send_json(403, {"error": "the admin page only answers your own network and Tailscale"})
        return False
    dev = getattr(handler, "device", None)
    if dev and device_restricted(dev):
        handler.send_json(403, {"error": "only the owner can use the admin page"})
        return False
    return True


def _admin_routes(routes, cfg, chats):
    @routes.add("GET", "/admin", access="open")
    def get_admin_page(self, path, m):
        if not admin_address_ok(self.client_address[0]):
            return self.send_json(403, {"error": "the admin page only answers your own network and Tailscale"})
        body = ADMIN_PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    @routes.add("GET", "/admin/overview")
    def get_admin_overview(self, path, m):
        if not _admin_allowed(self):
            return
        return self.send_json(200, {"system": admin_system(), "services": admin_services(),
                                    "logs": sorted(admin_logs()), "version": UPDATER.get("release") or ""})

    @routes.add("GET", "/admin/log")      # ?name=server.log&lines=400
    def get_admin_log(self, path, m):
        if not _admin_allowed(self):
            return
        q = parse_qs(urlparse(self.path).query)
        try:
            return self.send_json(200, admin_log_tail((q.get("name") or [""])[0], int((q.get("lines") or [400])[0])))
        except KeyError:
            return self.send_json(404, {"error": "no such log"})

    @routes.add("POST", "/admin/restart")   # {what: model|hub|starseed}
    def post_admin_restart(self, path, m):
        if not _admin_allowed(self):
            return
        try:
            return self.send_json(200, {"message": admin_restart(str(json_body(self, 1000).get("what")))})
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/admin/engine-update")
    def post_admin_engine(self, path, m):
        if not _admin_allowed(self):
            return
        try:
            return self.send_json(200, {"message": admin_engine_update()})
        except (ValueError, OSError) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_admin_routes)

ADMIN_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>StellAI admin</title>
<style>
:root{--bg:#05070d;--card:#0a0e1a;--line:#1c2340;--ink:#e8ecff;--sub:#8e97c0;--cyan:#2be4ff;--purple:#8a7dff;--green:#2fdc8f;--gold:#ffc857;--red:#ff5c7a}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{display:flex;align-items:center;gap:14px;padding:18px 22px;border-bottom:1px solid var(--line);position:sticky;top:0;background:#05070dee;z-index:3}
header h1{margin:0;font-size:22px}header .sub{margin-left:auto}
main{padding:16px 22px 60px;max-width:1150px;margin:0 auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:16px 18px;margin-bottom:14px}
.card.cyan{border-color:#2be4ff88}.card.purple{border-color:#8a7dff88}.card.green{border-color:#2fdc8f77}.card.gold{border-color:#ffc85777}
.label{font:600 13px/1 ui-monospace,Consolas,monospace;letter-spacing:3px;text-transform:uppercase;color:var(--cyan);margin:0 0 10px}
.card.purple .label{color:var(--purple)}.card.green .label{color:var(--green)}.card.gold .label{color:var(--gold)}
.big{font-size:26px;font-weight:700}.sub{color:var(--sub);font-size:13.5px}
.bar{height:8px;border-radius:99px;background:#141a30;overflow:hidden;margin:6px 0 2px}.bar>i{display:block;height:100%;background:var(--cyan)}
.bar.hot>i{background:var(--gold)}.bar.red>i{background:var(--red)}
.pill{display:inline-block;border:1px solid currentColor;border-radius:99px;padding:2px 11px;font:600 12px ui-monospace,monospace;letter-spacing:1.5px;text-transform:uppercase}
.ok{color:var(--green)}.bad{color:var(--red)}.idle{color:var(--sub)}.run{color:var(--cyan)}
button,a.b{background:none;border:1px solid var(--cyan);color:var(--cyan);border-radius:99px;padding:7px 16px;font:600 13.5px inherit;cursor:pointer;text-decoration:none;display:inline-block}
button.red{border-color:var(--red);color:var(--red)}button:disabled{opacity:.4}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:6px 0}
input,select{background:#060912;border:1px solid var(--line);color:var(--ink);border-radius:12px;padding:8px 12px;font:inherit}
pre{background:#03050a;border:1px solid var(--line);border-radius:12px;padding:12px;height:420px;overflow:auto;font:12.5px/1.5 ui-monospace,Consolas,monospace;white-space:pre-wrap;margin:8px 0 0}
mark{background:#ffc85755;color:inherit}.overlay{position:fixed;inset:0;background:#000b;display:flex;align-items:center;justify-content:center;z-index:9}
</style></head><body>
<header><h1>StellAI admin</h1><span class="sub" id="who"></span></header>
<main id="main"><p class="sub">Loading…</p></main>
<script>
const $ = s => document.querySelector(s), esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let KEY = ""; try { const m = location.hash.match(/key=([^&]+)/); if (m) { KEY = decodeURIComponent(m[1]); localStorage.setItem("stellai-key", KEY); history.replaceState(null, "", location.pathname); } else KEY = localStorage.getItem("stellai-key") || ""; } catch {}
async function api(path, body) {
  const r = await fetch(path, { method: body === undefined ? "GET" : "POST", headers: { Authorization: "Bearer " + KEY, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const j = await r.json().catch(() => ({})); if (r.status === 401) { askKey(); throw new Error("needs the key"); }
  if (!r.ok) throw new Error(j.error || ("HTTP " + r.status)); return j;
}
function askKey() { if ($(".overlay")) return; const o = document.createElement("div"); o.className = "overlay";
  o.innerHTML = `<div class="card cyan" style="width:min(420px,92vw)"><p class="label">StellAI key</p><p class="sub">Your API key (the same one the web chat uses), or an owner's device key.</p><div class="row"><input id="k" type="password" style="flex:1" autofocus><button id="go">Open</button></div></div>`;
  document.body.append(o); const go = () => { KEY = $("#k").value.trim(); try { localStorage.setItem("stellai-key", KEY); } catch {} o.remove(); load(); };
  $("#go").onclick = go; $("#k").onkeydown = e => { if (e.key === "Enter") go(); }; }
const dur = s => s == null ? "–" : s < 3600 ? Math.round(s / 60) + " min" : s < 172800 ? Math.round(s / 3600) + " h" : Math.round(s / 86400) + " days";
const bar = (v, max) => { const p = max ? Math.min(100, 100 * v / max) : 0; return `<div class="bar ${p > 90 ? "red" : p > 75 ? "hot" : ""}"><i style="width:${p.toFixed(0)}%"></i></div>`; };
const pill = (on, a = "running", b = "stopped") => `<span class="pill ${on ? "ok" : "bad"}">${on ? a : b}</span>`;
let LOG = "server.log", LINES = 400, timer = 0, follow = true;
async function load() {
  let o; try { o = await api("/admin/overview"); } catch (e) { $("#main").innerHTML = `<div class="card"><p class="bad">${esc(e.message)}</p></div>`; return; }
  const s = o.system, v = o.services, m = s.memory || {};
  $("#who").textContent = `${s.host}${o.version ? " · StellAI " + o.version : ""} · up ${dur(s.uptime_s)}`;
  if (!o.logs.includes(LOG)) LOG = o.logs[0] || "";
  $("#main").innerHTML = `<div class="grid">
   <div class="card cyan"><p class="label">Processor</p><div class="big">${s.cpu_percent ?? "–"}%</div>${bar(s.cpu_percent || 0, 100)}<p class="sub">${s.cpus} threads${s.load ? " · load " + s.load.join(" / ") : ""}${s.cpu_temp ? " · " + s.cpu_temp + " °C" : ""}</p></div>
   <div class="card cyan"><p class="label">Memory</p><div class="big">${m.used_gb ?? "–"} / ${m.total_gb ?? "–"} GB</div>${bar(m.used_gb || 0, m.total_gb)}<p class="sub">${esc(s.os)}</p></div>
   <div class="card cyan"><p class="label">Disk</p>${s.disk ? `<div class="big">${s.disk.free_gb} GB free</div>${bar(s.disk.used_gb, s.disk.total_gb)}<p class="sub">${s.disk.used_gb} of ${s.disk.total_gb} GB used</p>` : "<p class='sub'>Unknown</p>"}</div>
   ${s.gpus.map(g => `<div class="card purple"><p class="label">GPU ${esc(g.index)}</p><div class="big">${g.util ?? "–"}%</div>${bar(g.util || 0, 100)}<p class="sub">${esc(g.name)} · ${Math.round((g.mem_used_mb || 0) / 1024 * 10) / 10} / ${Math.round((g.mem_total_mb || 0) / 1024)} GB${g.temp ? " · " + g.temp + " °C" : ""}${g.power_w ? " · " + Math.round(g.power_w) + " W" : ""}</p>${bar(g.mem_used_mb || 0, g.mem_total_mb)}</div>`).join("") || `<div class="card purple"><p class="label">GPU</p><p class="sub">No NVIDIA card found (nvidia-smi).</p></div>`}
  </div>
  <div class="card green"><p class="label">Running</p>
   <div class="row"><b style="min-width:150px">The hub</b>${pill(true)}<span class="sub">up ${dur(v.hub.uptime_s)}</span>${v.hub.can_restart ? `<button data-restart="hub">Restart</button>` : ""}</div>
   <div class="row"><b style="min-width:150px">Her model</b>${pill(v.model.running, v.model.sleeping ? "sleeping" : "running")}<span class="sub">${esc(v.model.name)}${v.model.context ? " · " + v.model.context.toLocaleString() + " tokens" : ""}${v.model.last_exit ? " · last stop: " + esc(v.model.last_exit) : ""}</span>${v.model.can_restart ? `<button data-restart="model">Restart</button>` : ""}</div>
   <div class="row"><b style="min-width:150px">Starseed</b>${v.starseed.mode === "off" ? `<span class="pill idle">off</span>` : pill(!!v.starseed.health)}<span class="sub">${esc(v.starseed.mode)}${v.starseed.error ? " · " + esc(v.starseed.error) : ""}${v.starseed.restarts ? " · restarted " + v.starseed.restarts + "×" : ""}</span>${v.starseed.mode !== "off" ? `<button data-restart="starseed">Restart</button>` : ""}${v.starseed.open ? `<a class="b" target="_blank" rel="noopener" href="http://${location.hostname}:${v.starseed.open.port}/#key=${encodeURIComponent(v.starseed.open.key)}">Open Starseed</a>` : ""}</div>
   ${(() => { const i = v.starseed.install || {}, t = i.task, run = t && t.state === "running";
      return `<div class="row"><b style="min-width:150px"></b>${run ? `<span class="pill run">${esc(t.status || "installing")}</span>` : !i.installed ? `<button id="ssInst">Install Starseed</button><span class="sub">her own trainable model, beside her main one (about 3 GB)</span>` : i.update ? `<button id="ssInst">Update Starseed to ${esc(i.latest)}</button><span class="sub">installed: ${esc(i.installed)} · your data, runs, ladder and configs stay</span>` : `<span class="sub">Starseed ${esc(i.installed)}${i.latest ? " (the newest)" : ""}</span>`}${t && t.state === "failed" ? `<span class="bad"> ${esc(t.error)}</span>` : ""}</div>`; })()}
   ${v.hub.can_restart ? "" : `<p class="sub">Restarting the hub and her model works on Linux servers started by StellAI's launcher; on Windows, use the StellAI window.</p>`}
  </div>
  <div class="card gold"><p class="label">Updates</p>
   <div class="row"><b style="min-width:150px">StellAI</b><span class="sub">${esc(v.updates.last_result || "not checked yet")}${v.updates.last_check ? " · " + new Date(v.updates.last_check * 1000).toLocaleString() : ""}</span><button id="upd">Check now</button></div>
   <div class="row"><b style="min-width:150px">The engine</b><span class="sub">${v.engine.status ? esc(v.engine.status.summary || v.engine.status.built || JSON.stringify(v.engine.status).slice(0, 120)) : "llama.cpp and whisper.cpp"}${v.engine.job ? (v.engine.job.running ? " · updating now…" : " · last update " + (v.engine.job.code === 0 ? "finished" : "failed")) : ""}</span>${v.engine.can_update ? `<button id="eng" ${v.engine.job && v.engine.job.running ? "disabled" : ""}>Update the engine</button>` : ""}</div>
   <p class="sub">Models, backups, devices, the setup checklist and problems live in the web chat: <a class="b" href="/">Open the web chat</a></p>
  </div>
  <div class="card"><p class="label">Logs</p><div class="row"><select id="lg">${o.logs.map(n => `<option ${n === LOG ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
   <select id="ln">${[200, 400, 1000, 3000].map(n => `<option ${n === LINES ? "selected" : ""}>${n}</option>`).join("")}</select>
   <input id="q" placeholder="Search" style="flex:1;min-width:140px"><label class="sub"><input type="checkbox" id="fol" ${follow ? "checked" : ""}> follow</label><button id="cp">Copy</button></div><pre id="out"></pre></div>`;
  $("#main").onclick = async e => { const b = e.target.closest("[data-restart]"); if (!b) return;
    if (!confirm(`Restart ${b.dataset.restart === "hub" ? "the hub" : b.dataset.restart === "model" ? "her model" : "Starseed"}?`)) return;
    try { alert((await api("/admin/restart", { what: b.dataset.restart })).message); } catch (er) { alert(er.message); } setTimeout(load, 4000); };
  const si = $("#ssInst"); if (si) si.onclick = async () => { if (!confirm(si.textContent + "? It downloads from github.com/courier-iot/Starseed (checksum checked) into StellAI's tools folder.")) return; try { await api("/starseed/install", { by: "the admin page" }); } catch (e) { alert(e.message); } setTimeout(load, 1500); };
  if (v.starseed.install && v.starseed.install.task && v.starseed.install.task.state === "running") setTimeout(load, 5000);
  $("#upd").onclick = async () => { try { await api("/server/update", {}); alert("Checking for updates…"); } catch (e) { alert(e.message); } setTimeout(load, 5000); };
  const eb = $("#eng"); if (eb) eb.onclick = async () => { if (!confirm("Build the newest engine next to the current one? Stella keeps running; only a build that works is switched in.")) return; try { alert((await api("/admin/engine-update", {})).message); LOG = "engine-update.log"; } catch (e) { alert(e.message); } load(); };
  $("#lg").onchange = e => { LOG = e.target.value; showLog(); }; $("#ln").onchange = e => { LINES = +e.target.value; showLog(); };
  $("#q").oninput = () => showLog(false); $("#fol").onchange = e => { follow = e.target.checked; };
  $("#cp").onclick = () => navigator.clipboard.writeText($("#out").innerText);
  showLog();
}
let LAST = [];
async function showLog(fetchIt = true) {
  clearTimeout(timer); if (!LOG) { $("#out").textContent = "No logs on this server yet."; return; }
  if (fetchIt) { try { LAST = (await api(`/admin/log?name=${encodeURIComponent(LOG)}&lines=${LINES}`)).lines; } catch (e) { $("#out").textContent = e.message; return; } }
  const q = ($("#q") || {}).value || "", out = $("#out"); if (!out) return;
  const rows = q ? LAST.filter(l => l.toLowerCase().includes(q.toLowerCase())) : LAST;
  out.innerHTML = rows.map(l => q ? esc(l).replace(new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), x => `<mark>${x}</mark>`) : esc(l)).join("\n");
  if (follow) out.scrollTop = out.scrollHeight;
  timer = setTimeout(() => follow && showLog(), 5000);
}
load();
</script></body></html>
"""
