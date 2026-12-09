# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Proxmox: Stella looks after the server she runs on (0.46) -------------------------------------------------------
# Connects to a Proxmox VE host's API with an API token (Datacenter → Permissions → API Tokens). Stella can report
# the host and every VM and container (running or not, CPU, memory, disk, uptime), storage, recent tasks and backups,
# and on request start, shut down, stop, reboot, snapshot or back up a guest. Anything that changes something asks
# first. She won't stop, shut down or reboot the container or VM she's running in herself (do that in Proxmox).
#
# Proxmox uses its own (self-signed) certificate by default. Instead of switching checks off, the first successful
# test remembers the certificate's SHA-256 fingerprint and every later connection must present the same one.

import ssl as _ssl

PVE_CHANGES = {"start", "shutdown", "stop", "reboot", "snapshot", "backup"}


def pve_settings():
    s = _read_json("proxmox.json", {})
    s.setdefault("url", "")             # https://192.168.1.10:8006
    s.setdefault("token_id", "")        # stellai@pve!stella
    s.setdefault("fingerprint", "")     # pinned certificate (hex, no colons)
    return s


def pve_secret():
    return _read_json("proxmox-secrets.json", {}).get("secret", "")


SECRET_FILES.add("proxmox-secrets.json")


def pve_request(method, path, data=None, settings=None, secret=None, pin=True, timeout=20):
    import http.client
    import hashlib
    s = settings or pve_settings()
    secret = pve_secret() if secret is None else secret
    if not s["url"] or not s["token_id"] or not secret:
        raise RuntimeError("Proxmox isn't set up (web chat → Settings → Integrations → Proxmox)")
    u = urlparse(s["url"].rstrip("/"))
    if u.scheme == "https":
        ctx = _ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _ssl.CERT_NONE         # checked below against the pinned fingerprint instead
        conn = http.client.HTTPSConnection(u.hostname, u.port or 8006, timeout=timeout, context=ctx)
    else:
        conn = http.client.HTTPConnection(u.hostname, u.port or 8006, timeout=timeout)
    conn.connect()
    fp = ""
    if u.scheme == "https":
        fp = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if pin and s.get("fingerprint") and fp != s["fingerprint"]:
            conn.close()
            raise RuntimeError("Proxmox's certificate has changed since it was set up. If you renewed it, test the "
                               "connection again in Settings → Integrations to trust the new one.")
    body = urllib.parse.urlencode({k: v for k, v in (data or {}).items() if v not in (None, "")}) if data else None
    headers = {"Authorization": f"PVEAPIToken={s['token_id']}={secret}", "Accept": "application/json"}
    if body:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, "/api2/json" + path, body=body, headers=headers)
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    if r.status == 401:
        raise RuntimeError("Proxmox refused the API token (check the token ID and secret)")
    if r.status == 403:
        raise RuntimeError("the API token doesn't have permission for that (give it the PVEVMAdmin role, or "
                           "PVEAuditor for looking only)")
    if r.status >= 400:
        raise RuntimeError(f"Proxmox said {r.status}: {raw.decode('utf-8', 'replace')[:200]}")
    out = json.loads(raw or b"{}").get("data")
    return (out, fp) if not pin else out


def pve_test(url, token_id, secret):
    s = {"url": url.strip().rstrip("/"), "token_id": token_id.strip(), "fingerprint": ""}
    ver, fp = pve_request("GET", "/version", settings=s, secret=secret, pin=False)
    return {"version": (ver or {}).get("version", ""), "fingerprint": fp}


def pve_guests():
    rows = pve_request("GET", "/cluster/resources?type=vm") or []
    out = []
    for g in rows:
        out.append({"vmid": g.get("vmid"), "name": g.get("name", ""), "node": g.get("node"), "type": g.get("type"),
                    "status": g.get("status"), "cpu_pct": round(float(g.get("cpu") or 0) * 100, 1),
                    "mem_gb": round((g.get("mem") or 0) / 2**30, 1), "maxmem_gb": round((g.get("maxmem") or 0) / 2**30, 1),
                    "disk_gb": round((g.get("maxdisk") or 0) / 2**30, 1), "uptime_h": round((g.get("uptime") or 0) / 3600, 1),
                    "template": bool(g.get("template"))})
    return sorted(out, key=lambda g: g["vmid"] or 0)


def pve_nodes():
    out = []
    for n in pve_request("GET", "/nodes") or []:
        out.append({"node": n.get("node"), "status": n.get("status"), "cpu_pct": round(float(n.get("cpu") or 0) * 100, 1),
                    "mem_gb": round((n.get("mem") or 0) / 2**30, 1), "maxmem_gb": round((n.get("maxmem") or 0) / 2**30, 1),
                    "uptime_days": round((n.get("uptime") or 0) / 86400, 1)})
    return out


def pve_storage():
    out = []
    for st in pve_request("GET", "/cluster/resources?type=storage") or []:
        total, used = st.get("maxdisk") or 0, st.get("disk") or 0
        out.append({"storage": st.get("storage"), "node": st.get("node"), "used_gb": round(used / 2**30, 1),
                    "total_gb": round(total / 2**30, 1), "used_pct": round(100 * used / total, 1) if total else 0})
    return out


def _find_guest(ref):
    guests = pve_guests()
    ref = str(ref or "").strip().lower()
    g = next((x for x in guests if str(x["vmid"]) == ref), None) or \
        next((x for x in guests if x["name"].lower() == ref), None) or \
        next((x for x in guests if ref and ref in x["name"].lower()), None)
    if not g:
        raise ValueError("which VM or container? " + ", ".join(f"{x['vmid']} {x['name']}" for x in guests[:30]))
    return g


def _is_me(g):
    """The guest StellAI itself runs in: same hostname, inside a container or VM."""
    try:
        return g["name"].lower() == socket.gethostname().lower()
    except OSError:
        return False


def pve_action(ref, action, snapname="", storage=""):
    g = _find_guest(ref)
    base = f"/nodes/{g['node']}/{g['type']}/{g['vmid']}"
    if action in ("stop", "shutdown", "reboot") and _is_me(g):
        raise RuntimeError(f"{g['name']} is where I'm running; {action} it from Proxmox itself")
    if action in ("start", "stop", "shutdown", "reboot"):
        upid = pve_request("POST", f"{base}/status/{action}")
    elif action == "snapshot":
        name = re.sub(r"[^A-Za-z0-9_-]", "_", snapname or time.strftime("stellai_%Y%m%d_%H%M"))[:40]
        if not name[0].isalpha():
            name = "s" + name
        upid = pve_request("POST", f"{base}/snapshot", {"snapname": name, "description": "Made by Stella"})
    elif action == "backup":
        upid = pve_request("POST", f"/nodes/{g['node']}/vzdump", {"vmid": g["vmid"], "mode": "snapshot",
                                                                   "compress": "zstd", "storage": storage})
    else:
        raise ValueError("action: start, shutdown, stop, reboot, snapshot, backup")
    timeline_add("proxmox", f"{action.capitalize()} {g['type']} {g['vmid']} {g['name']}", str(upid)[:120])
    return {"guest": f"{g['vmid']} {g['name']}", "action": action, "task": upid}


def tool_proxmox(args):
    action = str(args.get("action") or "status").lower()
    if action == "status":
        guests = pve_guests()
        return {"nodes": pve_nodes(), "guests": [g for g in guests if not g["template"]],
                "running": sum(1 for g in guests if g["status"] == "running")}, "Checked Proxmox"
    if action == "storage":
        return {"storage": pve_storage()}, "Checked Proxmox storage"
    if action == "tasks":
        out = []
        for n in pve_nodes():
            for t in (pve_request("GET", f"/nodes/{n['node']}/tasks?limit=12") or [])[:12]:
                out.append({"node": n["node"], "type": t.get("type"), "id": t.get("id"), "status": t.get("status", "running"),
                            "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(t.get("starttime") or 0))})
        return {"tasks": out}, "Checked Proxmox tasks"
    if action == "snapshots":
        g = _find_guest(args.get("guest"))
        snaps = pve_request("GET", f"/nodes/{g['node']}/{g['type']}/{g['vmid']}/snapshot") or []
        return {"guest": g["name"], "snapshots": [{"name": s.get("name"), "description": s.get("description", ""),
                                                   "time": s.get("snaptime")} for s in snaps if s.get("name") != "current"]}, \
            f"Listed snapshots of {g['name']}"
    if action in PVE_CHANGES:
        r = pve_action(args.get("guest"), action, args.get("snapshot") or "", args.get("storage") or "")
        return r, f"Proxmox: {action} {r['guest']}"
    raise ValueError("action: status, storage, tasks, snapshots, start, shutdown, stop, reboot, snapshot, backup")


APPROVAL_CHECKS.append(lambda name, args: name == "proxmox" and str((args or {}).get("action") or "").lower() in PVE_CHANGES)
TOOL_FILTERS.append(lambda data, name: (feature_on("proxmox") and bool(pve_settings()["url"])) if name == "proxmox" else True)
SERVER_TOOLS["proxmox"] = (tool_proxmox, _fn(
    "proxmox", "The Proxmox VE host: action=status (the host and every VM/container: running, CPU, memory, disk, "
               "uptime), storage, tasks (recent jobs), snapshots (guest=…), and start | shutdown | stop | reboot | "
               "snapshot | backup a guest (guest = its ID or name; the user is asked first). Prefer shutdown over stop.",
    {"action": _p("status | storage | tasks | snapshots | start | shutdown | stop | reboot | snapshot | backup"),
     "guest": _p("The VM or container: its ID (101) or name"), "snapshot": _p("For snapshot: a name (optional)"),
     "storage": _p("For backup: which storage (optional)")},
    ["action"]))
CHANGING_TOOLS.add("proxmox")
TOOL_GROUPS["proxmox"] = ["proxmox"]
TOOL_TRIGGERS["proxmox"] = re.compile(r"\b(proxmox|pve|vm|vms|virtual machine|container|lxc|guest|snapshot|vzdump|"
                                      r"hypervisor|the host)\b", re.I)


def _pve_doctor(add):
    if not feature_on("proxmox") or not pve_settings()["url"]:
        return
    try:
        ver = pve_request("GET", "/version") or {}
        st = [x for x in pve_storage() if x["used_pct"] >= 90]
        add("Proxmox", "warn" if st else "ok", f"Proxmox VE {ver.get('version', '?')}" +
            ("; nearly full: " + ", ".join(f"{x['storage']} {x['used_pct']}%" for x in st) if st else ""),
            "Free space on that storage (old backups, unused disks)." if st else "")
    except Exception as e:   # noqa: BLE001
        add("Proxmox", "warn", f"Can't reach Proxmox: {e}", "Check Settings → Integrations → Proxmox.")


DOCTOR_EXTRAS.append(_pve_doctor)


def _pve_routes(routes, cfg, chats):
    @routes.add("GET", "/integrations/proxmox")
    def get_pve(self, path, m):
        s = pve_settings()
        out = {"url": s["url"], "token_id": s["token_id"], "has_secret": bool(pve_secret()), "fingerprint": s["fingerprint"]}
        if s["url"] and pve_secret():
            try:
                out.update(nodes=pve_nodes(), guests=pve_guests())
            except Exception as e:   # noqa: BLE001
                out["error"] = str(e)[:300]
        return self.send_json(200, out)


EXTRA_ROUTES.append(_pve_routes)


def _pve_store_read():
    s = pve_settings()
    return {"url": s["url"], "token_id": s["token_id"], "secret": pve_secret()} if s["url"] and pve_secret() else {}


def _pve_store_write(conf, answer):
    _write_json("proxmox.json", {"url": conf["url"], "token_id": conf["token_id"], "fingerprint": answer["fingerprint"]})
    _write_json("proxmox-secrets.json", {"secret": conf["secret"]}, private=True)


def _pve_store_forget():
    _write_json("proxmox.json", {})
    _write_json("proxmox-secrets.json", {}, private=True)


service("proxmox", "Proxmox", "Stella checks the Proxmox host and every VM and container, and starts, stops, "
        "snapshots or backs them up when you ask (every change asks first). Proxmox's certificate is pinned at the "
        "first test.",
        [{"name": "url", "label": "Address", "placeholder": "https://192.168.1.10:8006"},
         {"name": "token_id", "label": "API token ID (Datacenter → Permissions → API Tokens)", "placeholder": "stellai@pve!stella"},
         {"name": "secret", "label": "Token secret", "secret": True}],
        lambda c: pve_test(c["url"], c["token_id"], c["secret"]), "docs/integrations.md#proxmox",
        store=(_pve_store_read, _pve_store_write, _pve_store_forget), doctor=False)
