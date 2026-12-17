# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- What do I have? (0.67) ------------------------------------------------------------------------------------------------
# One look at what already runs at home, from three places: the home network (each program's usual port, one harmless page,
# no passwords), Docker's own list of containers when Portainer is connected (it also knows unusual ports), and the
# programs on PCs with the helper. The answer is sorted by what you can do with it: connected, ready to connect, not
# supported yet, and worth adding, with whether it would fit on the computer.
# Only when you press the button, ask her, or say yes in the setup. The list stays on this server (programs-found.json).
# The setups use the same code before StellAI is installed: python3 stellai_hub.py --find-programs [--here] [--images FILE]

# Programs she knows by sight. image: the container's image; port: the program's own port inside it.
# The ones without "soon" are integrations; "soon" ones she can only name so far.
FOUND_KNOWN = {
    "frigate": {"image": r"/frigate\b", "port": 5000}, "docker": {"image": r"portainer/portainer", "port": 9443},
    "dns": {"image": r"\bpihole/pihole|adguard/adguardhome", "port": 80}, "grafana": {"image": r"grafana/grafana(-oss|-enterprise)?\b", "port": 3000},
    "mealie": {"image": r"\bmealie\b", "port": 9000}, "homebox": {"image": r"\bhomebox\b", "port": 7745},
    "uptime_kuma": {"image": r"uptime-kuma", "port": 3001}, "immich": {"image": r"immich-server", "port": 2283},
    "jellyfin": {"image": r"\bjellyfin(/jellyfin)?(:|$)", "port": 8096}, "navidrome": {"image": r"\bnavidrome\b", "port": 4533},
    "paperless": {"image": r"paperless-ng[x]?\b", "port": 8000}, "kiwix": {"image": r"kiwix-serve", "port": 8080},
    "forgejo": {"image": r"\bforgejo\b|\bgitea/gitea\b", "port": 3000}, "printer": {"image": r"\boctoprint\b|\bmoonraker\b", "port": 5000},
    "comfyui": {"image": r"comfyui", "port": 8188}, "mqtt": {"image": r"eclipse-mosquitto|\bemqx\b", "port": 1883}, "proxmox": {},
    "home_assistant": {"label": "Home Assistant", "image": r"home-assistant/home-assistant|homeassistant/", "port": 8123},
    "plex": {"label": "Plex", "soon": 1, "image": r"\bplex(inc)?/|/plex(:|$)", "port": 32400},
    "sonarr": {"label": "Sonarr", "soon": 1, "image": r"\bsonarr\b", "port": 8989}, "radarr": {"label": "Radarr", "soon": 1, "image": r"\bradarr\b", "port": 7878},
    "lidarr": {"label": "Lidarr", "soon": 1, "image": r"\blidarr\b", "port": 8686}, "prowlarr": {"label": "Prowlarr", "soon": 1, "image": r"\bprowlarr\b", "port": 9696},
    "qbittorrent": {"label": "qBittorrent", "soon": 1, "image": r"qbittorrent", "port": 8080},
    "nodered": {"label": "Node-RED", "soon": 1, "image": r"nodered/|node-red", "port": 1880}, "n8n": {"label": "n8n", "soon": 1, "image": r"\bn8n\b", "port": 5678},
    "nextcloud": {"label": "Nextcloud", "soon": 1, "image": r"\bnextcloud\b", "port": 80}, "vaultwarden": {"label": "Vaultwarden", "soon": 1, "image": r"vaultwarden", "port": 80},
    "syncthing": {"label": "Syncthing", "soon": 1, "image": r"\bsyncthing\b", "port": 8384}, "audiobookshelf": {"label": "Audiobookshelf", "soon": 1, "image": r"audiobookshelf", "port": 80},
    "calibre": {"label": "Calibre-Web", "soon": 1, "image": r"calibre-web", "port": 8083}, "npm": {"label": "Nginx Proxy Manager", "soon": 1, "image": r"nginx-proxy-manager", "port": 81},
    "traefik": {"label": "Traefik", "soon": 1, "image": r"\btraefik\b", "port": 8080}, "unifi": {"label": "UniFi", "soon": 1, "image": r"unifi", "port": 8443},
    "actual": {"label": "Actual Budget", "soon": 1, "image": r"actual(-|budget/)", "port": 5006}, "ollama": {"label": "Ollama", "soon": 1, "image": r"ollama/ollama", "port": 11434},
    "openwebui": {"label": "Open WebUI", "soon": 1, "image": r"open-webui", "port": 8080}, "go2rtc": {"label": "go2rtc", "soon": 1, "image": r"go2rtc", "port": 1984},
    "zigbee2mqtt": {"label": "Zigbee2MQTT", "image": r"zigbee2mqtt", "port": 8080, "through": "MQTT"},
}
# Looking by address: the page's own title, so a start page that only links to these isn't taken for them
for _port, _sid, _path, _want in (
        (8123, "home_assistant", "/manifest.json", r"Home Assistant"), (8000, "paperless", "/accounts/login/", r"<title>[^<]*Paperless"),
        (8080, "kiwix", "/", r"<title>[^<]*Kiwix"), (32400, "plex", "/identity", r"<MediaContainer[^>]*machineIdentifier"),
        (8989, "sonarr", "/", r"<title>[^<]*Sonarr"), (7878, "radarr", "/", r"<title>[^<]*Radarr"), (8686, "lidarr", "/", r"<title>[^<]*Lidarr"),
        (9696, "prowlarr", "/", r"<title>[^<]*Prowlarr"), (8080, "qbittorrent", "/", r"<title>[^<]*qBittorrent"), (1880, "nodered", "/", r"<title>[^<]*Node-RED"),
        (5678, "n8n", "/", r"<title>[^<]*n8n"), (8384, "syncthing", "/", r"<title>[^<]*Syncthing"), (81, "npm", "/", r"<title>[^<]*Nginx Proxy Manager"),
        (11434, "ollama", "/", r"^Ollama is running")):
    HOMELAB_PORTS.setdefault(_port, []).append((_sid, "http", _path, _want))
# Containers that only serve another program
FOUND_HELPERS = re.compile(r"postgres|redis|valkey|mariadb|mysql|mongo|memcached|machine-learning|tika|gotenberg|pgvecto|vectorchord|watchtower|cloudflared|"
                           r"tailscale|socket-proxy|portainer/agent", re.I)
# Worth adding: what she can work with, and roughly what each needs (memory in MB, disk in GB without your own files)
FOUND_ADD = {
    "mealie": (1000, 2, "Recipes, the meal plan and the shopping list"), "homebox": (300, 1, "Where things are: tools, boxes, shelves, papers"),
    "uptime_kuma": (300, 1, "Tells you when something at home is down"), "jellyfin": (1500, 3, "Your own films and shows"),
    "navidrome": (300, 1, "Your own music"), "immich": (6000, 15, "Your photos, with search by what's in them"),
    "paperless": (2000, 5, "Scanned papers and bills, searchable"), "grafana": (300, 1, "Graphs and alerts"),
    "frigate": (2000, 20, "Security cameras that know people from cats"), "dns": (200, 1, "Blocks ads for the whole house"),
}
FOUND_APPS = re.compile(r"^(blender|freecad|kicad|arduino ide|prusaslicer|orcaslicer|ultimaker cura|obs( studio)?|steam|docker desktop|plex media server|"
                        r"jellyfin( server)?|jellyfin media player|vlc( media player)?|gimp|inkscape|audacity|libreoffice|visual studio code|virtualbox|"
                        r"oracle virtualbox|discord|thunderbird|firefox|lm studio|ollama|syncthing|virtual machine manager)\b", re.I)
FOUND = {"lock": threading.Lock()}
FEATURES_DEFAULT["what_runs"] = True
FEATURE_LABELS["what_runs"] = "What do I have? (looking for programs when you ask)"
FOUND_FRESH_S = 3600


def _found_label(sid):
    return SERVICES[sid]["label"] if sid in SERVICES else (FOUND_KNOWN.get(sid) or {}).get("label", sid)


def _found_connected(sid):
    if sid == "home_assistant":
        return bool(ha_configured())
    return sid in SERVICES and svc_configured(sid)


def found_by_image(image):
    """The program a container's image is, or None."""
    name = str(image or "").split("@")[0].lower()
    if FOUND_HELPERS.search(name):
        return None
    return next((sid for sid, k in FOUND_KNOWN.items() if k.get("image") and re.search(k["image"], name)), None)


def _found_row(sid, host, port, url="", kind="", where="", running=True):
    return {"id": sid, "label": _found_label(sid), "host": host, "port": port, "url": url, "kind": kind, "where": where, "running": running,
            "configured": _found_connected(sid), "supported": not (FOUND_KNOWN.get(sid) or {}).get("soon"),
            **({"through": FOUND_KNOWN[sid]["through"]} if (FOUND_KNOWN.get(sid) or {}).get("through") else {})}


def _found_network(hosts, task=None):
    from concurrent.futures import ThreadPoolExecutor
    jobs, out, n = [(h, p) for p in HOMELAB_PORTS for h in hosts], [], 0
    with ThreadPoolExecutor(max_workers=min(256, len(jobs) or 1)) as ex:
        for (host, port), r in zip(jobs, ex.map(lambda j: _homelab_probe(*j), jobs)):
            n += 1
            if r:
                out.append(_found_row(r["id"], host, port, r["url"], r["kind"]))
            if task and n % 200 == 0:
                task_check(task, 0.8 * n / len(jobs), f"Looking on your network… {len(out)} found")
    return out


def _found_docker():
    """Containers from the connected Docker: (known programs, names of the rest, the computers they're on)."""
    if not svc_configured("docker"):
        return [], [], []
    c, rows, rest, hosts = svc_need("docker"), [], [], []
    if c.get("kind") == "Docker API":
        places = [{"id": 0, "name": "Docker", "addr": urlparse(c["url"]).hostname}]
    else:
        places = _prog_hosts(c, make=False)
    for h in places:
        try:
            info = _docker_call(c, "GET", "/info", h["id"]) or {}
            hosts.append({"name": h["name"], "addr": h["addr"], "memory_mb": int((info.get("MemTotal") or 0) / 2**20)})
            for x in _docker_call(c, "GET", "/containers/json?all=1", h["id"]) or []:
                name, sid = (x.get("Names") or ["?"])[0].lstrip("/"), found_by_image(x.get("Image"))
                if not sid:
                    if x.get("State") == "running" and not FOUND_HELPERS.search(str(x.get("Image"))):
                        rest.append(name)
                    continue
                inner = FOUND_KNOWN[sid].get("port")
                ports = [p for p in x.get("Ports") or [] if p.get("PublicPort")]
                port = next((p["PublicPort"] for p in ports if p.get("PrivatePort") == inner), None)
                if not port and (x.get("HostConfig") or {}).get("NetworkMode") == "host":
                    port = inner
                running, url, kind = x.get("State") == "running", "", ""
                if port and running:
                    for p2, probes in HOMELAB_PORTS.items():             # the same page, at the port Docker says
                        for sid2, scheme, path, want in probes:
                            if sid2 == sid and not url:
                                r = _homelab_ask(h["addr"], port, sid2, scheme, path, want, p2)
                                url, kind = (r["url"], r["kind"]) if r else ("", "")
                rows.append(_found_row(sid, h["addr"], port or 0, url, kind, f"{name} · {h['name']}", running))
        except RuntimeError as e:
            log(f"what do I have: {h['name']}: {e}")
    return rows, sorted(set(rest), key=str.lower), hosts


def _found_pcs():
    """The programs on the PCs that are on right now."""
    out = []
    for p in computers_list():
        if not p["online"] or p["stopped"]:
            out.append({"name": p["name"], "on": False})
            continue
        try:
            r = pc_send(p["id"], "programs", timeout=25, find="")
            names = [str(x.get("name") or "") for x in r.get("programs") or []] if r.get("ok") else []
        except (RuntimeError, ValueError):
            names = []
        out.append({"name": p["name"], "on": True, "count": len(names), "known": sorted({n for n in names if FOUND_APPS.search(n)}, key=str.lower)[:30]})
    return out


def _found_memory():
    """(total, free for programs) of this computer, in MB; zeros when unknown."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            d = dict(re.findall(r"^(\w+):\s+(\d+) kB", f.read(), re.M))
        return int(d["MemTotal"]) // 1024, int(d["MemAvailable"]) // 1024
    except (OSError, KeyError, ValueError):
        pass
    if os.name == "nt":
        import ctypes

        class Mem(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in "total avail pt pa vt va ve".split()]
        m = Mem()
        m.size = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.total >> 20, m.avail >> 20
    return 0, 0


def _found_disk():
    """Free disk space here in GB, where Docker keeps its data if that can be seen."""
    for p in ("/var/lib/docker", MOVE["base"] or "."):
        try:
            return shutil.disk_usage(p).free / 2**30
        except OSError:
            continue
    return 0


def _found_is_here(addr):
    return addr in ("127.0.0.1", "localhost", "::1") or bool(addr) and addr == _homelab_ip()


def found_fit(mem_mb, disk_gb, host):
    """Would a program fit on this computer? {verdict: fits | tight | no, why}. Free memory and disk are only known for
    the computer StellAI runs on; for another one it goes by its total memory and says so."""
    if _found_is_here(host["addr"]):
        _, free = _found_memory()
        disk = _found_disk()
        if disk and disk < disk_gb + 2:
            return {"verdict": "no", "why": f"needs about {disk_gb} GB of disk; {disk:.0f} GB is free"}
        if free and free < mem_mb:
            return {"verdict": "no", "why": f"needs about {mem_mb / 1000:g} GB of memory; {free / 1000:.1f} GB is free right now"}
        if free and free < mem_mb + 1000:
            return {"verdict": "tight", "why": f"it would use most of the {free / 1000:.1f} GB of memory that's free"}
        return {"verdict": "fits", "why": f"{free / 1000:.1f} GB of memory and {disk:.0f} GB of disk are free" if free else ""}
    total = host.get("memory_mb") or 0
    if total and total < mem_mb + 1000:
        return {"verdict": "no", "why": f"needs about {mem_mb / 1000:g} GB of memory; that computer has {total / 1000:.0f} GB in all"}
    return {"verdict": "fits" if total >= mem_mb * 3 + 1000 else "tight", "why": f"{total / 1000:.0f} GB of memory in all; what's free there isn't known"}


def _found_worth(rows, hosts):
    have = {r["id"] for r in rows}
    places = hosts or [{"name": "this computer", "addr": "127.0.0.1", "memory_mb": _found_memory()[0]}]
    out, order = [], {"fits": 0, "tight": 1, "no": 2}
    for sid, (mem, disk, about) in FOUND_ADD.items():
        if sid in have or _found_connected(sid):
            continue
        best = min(({"on": h["name"], **found_fit(mem, disk, h)} for h in places), key=lambda f: order[f["verdict"]])
        out.append({"id": sid, "label": PROGRAM_LIST[sid]["label"] if sid in PROGRAM_LIST else _found_label(sid), "about": about, "can_install": sid in PROGRAM_LIST, **best})
    return sorted(out, key=lambda x: (order[x["verdict"]], not x["can_install"]))


def _found_merge(net, docker):
    """One row per program and address. This server's 127.0.0.1 and its network address are the same place."""
    here, out = _homelab_ip(), {}
    for r in docker + net:
        host = here if here and _found_is_here(r["host"]) else r["host"]
        k = (r["id"], host, r["port"] or r["where"])
        old = out.get(k)
        if not old:
            out[k] = r
        else:                                           # an address that also works from other computers is the better one
            if r["url"] and (not old["url"] or "//127.0.0.1" in old["url"]):
                old["url"], old["kind"] = r["url"], r["kind"] or old["kind"]
            old["where"] = old["where"] or r["where"]
    return list(out.values())


def _found_hosts(net):
    import ipaddress
    hosts = ["127.0.0.1"] + [str(h) for h in net.hosts()] if net else ["127.0.0.1"]
    for link in list(PC["links"].values()):                 # PCs with the helper may be on Tailscale or another network
        try:
            ip = ipaddress.ip_address(link.get("ip") or "")
        except ValueError:
            continue
        if (ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")) and ip.version == 4 and str(ip) not in hosts:
            hosts.append(str(ip))
    return hosts


def homelab_scan(task=None, hosts=None):
    """The whole look. Returns (what was found, one line about it)."""
    if not FOUND["lock"].acquire(timeout=120):
        raise RuntimeError("still looking; try again in a moment")
    try:
        net = _homelab_net()
        rows = _found_network(hosts or _found_hosts(net), task)
        if task:
            task_check(task, 0.85, "Asking Docker and your computers…")
        docker, rest, places, problem = [], [], [], ""
        try:
            docker, rest, places = _found_docker()
        except RuntimeError as e:                          # the rest of the look still counts
            problem = str(e)[:200]
        rows = sorted(_found_merge(rows, docker), key=lambda r: (not r["running"], r["label"].lower()))
        known = [r for r in rows if r["supported"]]
        out = {"at": _now_ms(), "network": str(net) if net else "", "found": known, "unsupported": [r for r in rows if not r["supported"]],
               "other_containers": rest[:60], "pcs": _found_pcs(), "could_add": _found_worth(rows, places), "docker": svc_configured("docker"), "docker_problem": problem}
        _write_json("programs-found.json", out)
        HOMELAB["scan"] = out
    finally:
        FOUND["lock"].release()
    on = sorted({r["label"] for r in rows if r["running"]})
    return out, (", ".join(on) if on else "nothing found")


def found_last():
    if HOMELAB["scan"] is None:
        d = _read_json("programs-found.json", {})
        HOMELAB["scan"] = d if isinstance(d, dict) and "could_add" in d else None
    last = HOMELAB["scan"]
    if last:                                             # connected since then?
        last = {**last, "found": [{**r, "configured": _found_connected(r["id"])} for r in last["found"]],
                "could_add": [x for x in last["could_add"] if not _found_connected(x["id"])]}
    return last


# ---- her tool -------------------------------------------------------------------------------------------------------------------
def tool_what_runs(args):
    last = found_last()
    if str(args.get("action") or "list").lower() == "look" or not last or _now_ms() - last["at"] > FOUND_FRESH_S * 1000:
        homelab_scan()
        last = found_last()

    def row(r):
        return {"program": r["label"], **({"address": r["url"]} if r["url"] else {}), **({"container": r["where"]} if r["where"] else {}),
                **({} if r["running"] else {"stopped": True}), **({"works_through": r["through"]} if r.get("through") else {})}
    out = {"looked": _when_text(last["at"]), "connected": [row(r) for r in last["found"] if r["configured"]],
           "ready_to_connect": [row(r) for r in last["found"] if not r["configured"]],
           "found_but_not_supported_yet": [row(r) for r in last["unsupported"]], "other_containers": last["other_containers"], "computers": last["pcs"],
           "could_add": [{k: x[k] for k in ("label", "about", "can_install", "on", "verdict", "why")} for x in last["could_add"]],
           "note": "Connecting needs the user's key: Settings → Integrations → What do I have?. You can set up the ones with can_install yourself "
                   "(home_programs); the others the user installs." + ("" if last["docker"] else " Docker isn't connected, so containers couldn't be listed.") +
                   (f" Docker didn't answer: {last['docker_problem']}" if last.get("docker_problem") else "")}
    return out, f"{len(out['connected'])} connected, {len(out['ready_to_connect'])} ready to connect, {len(out['found_but_not_supported_yet'])} not supported yet"


def _when_text(ms):
    mins = max(0, (_now_ms() - ms) // 60000)
    return "just now" if mins < 2 else f"{mins} minutes ago"


OWNER_ONLY.add("what_runs_here")
TOOL_FILTERS.append(lambda data, name: feature_on("what_runs") if name == "what_runs_here" else True)
SERVER_TOOLS["what_runs_here"] = (tool_what_runs, _fn(
    "what_runs_here", "Which programs and services run at the user's home (network, Docker, their PCs), which are connected to you, and what could be added and "
                      "would fit. action=list (the last look, or a new one when it's old), look (look again now, up to a minute).",
    {"action": _p("list | look")}, []))
TOOL_GROUPS["what_runs_here"] = ["what_runs_here"]
TOOL_TRIGGERS["what_runs_here"] = re.compile(r"\b(what('?s| is| else)? (is |do we have |do i have )?(running|installed)|what (programs|services|apps|containers)|which (programs|services|apps|containers)|"
                                             r"what (could|can|should) (i|we|you) (add|install|set ?up|connect)|what do (i|we) have|self-?host\w*|home ?lab)\b", re.I)
TOOL_GROUP_LABELS["what_runs_here"] = "what runs at home and what could be added"


# ---- for the setups, before StellAI is installed ------------------------------------------------------------------------------------
def find_programs_cli(argv):
    """--find-programs [--here] [--images FILE]: the ids of what's found, one per line. --here: only this computer.
    FILE: `docker ps` image names, one per line, from the setup (it may ask Docker, StellAI can't yet)."""
    ids = set()
    if "--images" in argv:
        try:
            with open(argv[argv.index("--images") + 1], encoding="utf-8", errors="replace") as f:
                ids |= {found_by_image(line.strip()) for line in f if line.strip()}
        except (OSError, IndexError):
            pass
    ids |= find_programs(here="--here" in argv)
    return sorted(i for i in ids if i in SERVICES)


def find_programs(here=False):
    net = None if here else _homelab_net()
    return {r["id"] for r in _found_network(["127.0.0.1"] + ([str(h) for h in net.hosts()] if net else []))}
