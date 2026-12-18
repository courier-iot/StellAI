# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Rollback, backup servers (failover), Report a problem, and the web addresses of the inbox, timeline and tasks --
import collections

RECENT_LOG = collections.deque(maxlen=400)     # the hub's newest log lines, for Report a problem
SETTINGS_IN_BACKUP = ("personality.json", "memory-settings.json", "self-check.json", "lessons.json", "jobs.json",
                      "deep.json", "features.json", "mcp-servers.json", "skill-imports.json", "game-mode.json",
                      "agent-reach.json", "auto-modes.json", "retention.json", "energy.json", "monitors.json",
                      "quiet-hours.json", "briefing.json", "home.json", "mode-tips.json", "home-assistant.json",
                      "routines.json", "cameras.json", "people.json", "profile-memory.json", "kiosk-customers.json", "mail.json",
                      "language.json", "welcome.json", "hardware.json",
                      # 0.51: everything added since, so a restore brings it all back
                      "offsite.json", "training.json", "sites.json", "starseed.json", "devices.json", "services.json", "immich.json",
                      "proxmox.json", "ntfy.json", "chat-bridges.json", "paperless-dates.json", "release-key.json",
                      "speed-tests.json", "backup.json", "crew.json",
                      # 0.62: her packs and character sheet (the pack files themselves are large and stay on the server)
                      "packs.json", "character.json",
                      "pcs.json",        # 0.64: your computers and what she may do there
                      "programs.json",   # 0.66: what she installed, where, and which version
                      "dns-timers.json", "homelab-wanted.json",   # 0.65: "block that site for an hour"; programs picked in the setup
                      "membrane.json",   # 0.68: Stellar Membrane handoff (its token is kept out, in membrane-secrets.json)
                      # sign-ins: copied still encrypted, so they come back on this server (elsewhere: set them again)
                      "accounts.json")

# Files in the data folder that are left out of backups on purpose (tests/test_backups.py checks that every file the
# server writes is in one list or the other, so a new one can't be forgotten).
NOT_IN_BACKUP = {
    # passwords, tokens and voiceprints stay on this server (they're encrypted with its own key anyway)
    "mail-secrets.json": "secret", "mcp-secrets.json": "secret", "mcp-oauth.json": "secret", "immich-secrets.json": "secret",
    "ntfy-secrets.json": "secret", "proxmox-secrets.json": "secret", "services-secrets.json": "secret",
    "membrane-secrets.json": "secret",
    "offsite-secrets.json": "secret", "voiceprints.json": "secret", "starseed-secrets.json": "secret",
    "programs-secrets.json": "secret",
    "programs-found.json": "found again with one press",
    "github.json": "written into the backup without its token",
    "failover.json": "secret (the backup servers' keys)",
    # records that fill up again by themselves
    "energy-log.json": "log", "outdated.json": "log", "engine-status.json": "log (the engine script writes it)", "restore-check.json": "log", "quiet-held.json": "log",
    "calendar-today.json": "cache", "presence.json": "cache", "mode-tips-run.json": "log", "problems.json": "log",
    # moving Stella and the backup itself
    "move.json": "move", "moved.json": "move", "pending-move.json": "move", "arrived.json": "move",
    "backup-info.json": "inside the backup",
}

def _doctor_new_parts(add):
    for srv in mcp_status()["servers"]:
        state = srv["state"]
        if state == "running":
            add(f"MCP: {srv['label']}", "ok", f"{len(srv['tools'])} tools ({srv['pinned']})")
        elif state == "failed":
            add(f"MCP: {srv['label']}", "warn", srv["error"] or "didn't start",
                "Settings → MCP servers → Restart; if it keeps failing, Report a problem.")
        elif not srv["approved"]:
            add(f"MCP: {srv['label']}", "warn", "waiting for your OK", "Approve or decline it in the inbox.")
    items = {i["id"]: i for i in setup_checklist()["items"]}
    rea = _mcp_server("rea")
    if rea:
        if not items["rea"]["installed"]:
            add("REA", "warn", "added but not installed", "Settings → Setup checklist → REA → Install.")
        if not items["ghidra"]["installed"]:
            add("Ghidra", "warn", "not installed: REA can't decompile native programs (.exe, .so, firmware)",
                "Settings → Setup checklist → Ghidra → Install (about 500 MB, with Java).")
    if feature_on("agent_reach") and reach_exe():
        add("Agent Reach", "ok", _read_json("agent-reach.json", {}).get("tag", "installed"))
    base = MOVE["base"] or "."
    try:
        free = shutil.disk_usage(base).free / 2**30
        logs = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(os.path.join(base, "task-results"))
                   for f in fs) / 2**20 if os.path.isdir(os.path.join(base, "task-results")) else 0
        tools_gb = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(tools_dir()) for f in fs
                       if not os.path.islink(os.path.join(dp, f))) / 2**30 if os.path.isdir(tools_dir()) else 0
        add("Disk", "ok" if free > 5 else "warn", f"{free:.0f} GB free; helper programs {tools_gb:.1f} GB, task "
            f"results {logs:.0f} MB", "" if free > 5 else "Free some space: big models and backups use the most.")
    except OSError:
        pass
    pend = approvals_list()
    if pend:
        add("Approvals", "warn", f"{len(pend)} waiting: " + "; ".join(a["title"] for a in pend[:3]),
            "Answer them in the inbox (phone notification or Settings → Approvals).")


DOCTOR_EXTRAS.append(_doctor_new_parts)


# ---- one-tap rollback ------------------------------------------------------------------------------------------
def rollback_info():
    me = os.path.abspath(sys.argv[0] if sys.argv[0].endswith(".py") else __file__)
    if getattr(sys, "frozen", False):
        ctl = SERVER_CONTROL
        info = ctl.rollback_info() if ctl is not None and hasattr(ctl, "rollback_info") else {}
        return {"possible": bool(info.get("possible")), "previous": info.get("previous", ""), "how": "windows",
                "note": info.get("note", "")}
    bak = me + ".bak"
    if not os.path.isfile(bak):
        return {"possible": False, "previous": "", "how": "hub",
                "note": "There's no earlier version kept here yet (one is kept from the next update on)."}
    return {"possible": True, "previous": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(bak))),
            "how": "hub", "note": "Goes back to the version that ran before the last update. Chats and settings stay."}


def rollback_now(by="settings"):
    """Puts the previous hub back, marks the current one as bad (so it isn't installed again) and restarts."""
    import hashlib
    info = rollback_info()
    if not info["possible"]:
        raise ValueError(info["note"] or "nothing to go back to")
    if info["how"] == "windows":
        SERVER_CONTROL.rollback()
        timeline_add("update", "Went back to the previous version", info.get("previous", ""), why=by)
        return {"ok": True, "note": "The previous version is being installed; StellAI restarts in a minute."}
    me = os.path.abspath(sys.argv[0] if sys.argv[0].endswith(".py") else __file__)
    with open(me, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(os.path.dirname(me), "stellai_hub.bad"), "a") as f:
        f.write(digest + "\n")
    compile(open(me + ".bak", "rb").read(), "stellai_hub.py", "exec")
    shutil.copy2(me, me + ".rolled-back")
    os.replace(me + ".bak", me)
    timeline_add("update", "Went back to the previous version", info.get("previous", ""), why=by)
    log("rollback: the previous version is back; restarting")

    def restart():
        time.sleep(1.5)
        global EXIT_CODE
        EXIT_CODE = RESTART_CODE
        if WEB:
            WEB.shutdown()
    threading.Thread(target=restart, daemon=True).start()
    return {"ok": True, "note": "Restarting with the previous version (about a minute). This version is skipped "
                               "until a newer one comes out."}


# ---- backup servers: where phones and screens go when this one is down or busy ------------------------------------
def failover_config():
    return {"servers": [s for s in _read_json("failover.json", {}).get("servers", []) if isinstance(s, dict)]}


def save_failover(data):
    servers = []
    for s in (data or {}).get("servers") or []:
        url = str(s.get("url") or "").strip().rstrip("/")
        if not re.match(r"https?://[^\s/]+$", url):
            raise ValueError(f"'{url}' isn't a server address like http://100.64.0.7:8080")
        servers.append({"name": str(s.get("name") or url)[:40], "url": url, "key": str(s.get("key") or "").strip()})
    _write_json("failover.json", {"servers": servers[:5]}, private=True)
    return failover_config()


def failover_test():
    out = []
    for s in failover_config()["servers"]:
        try:
            host = urlparse(s["url"]).hostname
            with urllib.request.urlopen(f"http://{'[' + host + ']' if ':' in host else host}:8092/health",
                                        timeout=5) as r:
                h = json.loads(r.read() or b"{}")
            out.append({"name": s["name"], "ok": bool(h.get("ok")), "busy": h.get("busy", "")})
        except (urllib.error.URLError, OSError, ValueError, TypeError) as e:
            out.append({"name": s["name"], "ok": False, "error": str(e)[:120]})
    return {"results": out}


# ---- Report a problem ------------------------------------------------------------------------------------------
SECRET_WORDS = re.compile(r"(?i)\b(bearer|token|api[_ -]?key|password|secret)(\b[\"':= ]+)[^\s\"',]{6,}")
SECRET_SHAPES = [re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
                 re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")]


def strip_secrets(text):
    """Takes keys, tokens and passwords out of text that's about to be shown or shared."""
    secrets = [API_KEY, github_config().get("token", "")] + list(_mcp_secrets().values()) + \
        [s.get("key", "") for s in failover_config()["servers"]]
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, "[hidden]")
    text = SECRET_WORDS.sub(lambda m: m.group(1) + m.group(2) + "[hidden]", text)
    for rx in SECRET_SHAPES:
        text = rx.sub("[hidden]", text)
    return text


def problem_bundle(note=""):
    parts = [f"# StellAI problem report {time.strftime('%Y-%m-%d %H:%M')}"]
    if note:
        parts.append("What the user saw:\n" + str(note)[:2000])
    try:
        parts.append("## Health check\n" + doctor_text(run_doctor()))
    except Exception as e:   # noqa: BLE001
        parts.append(f"## Health check\n(couldn't run: {e})")
    try:
        st = server_status()
        parts.append("## Server\n" + json.dumps({k: st.get(k) for k in ("model", "model_path", "context", "loaded",
                                                                        "backend", "ram_gb", "vram_gb", "uptime_s")}))
    except Exception as e:   # noqa: BLE001
        parts.append(f"## Server\n(unavailable: {e})")
    parts.append("## Updates\n" + json.dumps({"release": UPDATER.get("release"), "last": UPDATER.get("last_result")}))
    parts.append("## Features\n" + ", ".join(f"{k}={'on' if v else 'off'}" for k, v in features().items()))
    mcp = [f"{s['name']}: {s['state']} {s['error']}".strip() for s in mcp_status()["servers"]]
    if mcp:
        parts.append("## MCP servers\n" + "\n".join(mcp))
    failed = [t for t in tasks_list() if t["state"] == "failed"][:5]
    if failed:
        parts.append("## Failed background tasks\n" + "\n".join(f"{t['title']}: {t['error']}" for t in failed))
    repo = github_config().get("default_repo") or UPDATER.get("repo") or ""
    if repo and github_config().get("token"):
        try:
            res, _ = tool_github_builds({"repo": repo})
            parts.append("## Last GitHub build\n" + json.dumps(res)[:6000])
        except Exception as e:   # noqa: BLE001
            parts.append(f"## Last GitHub build\n(couldn't read: {e})")
    parts.append("## Recent log\n" + "\n".join(list(RECENT_LOG)[-120:]))
    return strip_secrets("\n\n".join(parts))[:60000]


def report_problem(note="", name="Stella"):
    """Makes a Programmer-mode chat with the report and asks Stella to work out the cause. Returns the chat id."""
    if not feature_on("report_problem"):
        raise ValueError("Report a problem is switched off (Settings → Features)")
    bundle = problem_bundle(note)
    cid = "report-" + uuid.uuid4().hex[:10]
    ts = _now_ms()
    CHATS.sync(0, [{"id": cid, "title": "Problem report " + time.strftime("%b %d %H:%M"), "created_at": ts,
                    "updated_at": ts, "mode": "programmer"}],
               [{"id": str(uuid.uuid4()), "conv_id": cid, "role": "user", "created_at": ts + 1, "updated_at": ts + 1,
                 "deleted": False, "text": "Something isn't working in StellAI. Here's the automatic report (keys and "
                                           "tokens removed). Find the most likely cause and tell me how to fix it, "
                                           "step by step.\n\n```\n" + bundle + "\n```"}])
    now = time.strftime("%Y-%m-%dT%H:%M:%S") + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
    threading.Thread(target=start_reply, args=(cid, {"client": "web", "name": name, "fresh": True, "now": now,
                                                     "now_line": "Current time: " + time.strftime("%A %Y-%m-%d %H:%M")},
                                               lambda ev: None), daemon=True).start()
    timeline_add("report", "Problem report made", note[:200], cid, why="Report a problem")
    return {"conversation_id": cid, "size": len(bundle)}


def _reliability_routes(routes, cfg, chats):
    @routes.add("GET", "/features")
    def get_features(self, path, m):
        return self.send_json(200, features_payload())

    @routes.add("POST", "/features")   # {"mcp": false, …}
    def post_features(self, path, m):
        try:
            out = save_features(json_body(self, 200_000))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        timeline_add("settings", "Features changed")
        return self.send_json(200, out)

    @routes.add("GET", "/inbox")   # ?since=<ms>&wait=<s>&seq=<n>: long poll for phones (approvals, alerts, tasks)
    def get_inbox(self, path, m):
        q = parse_qs(urlparse(self.path).query)
        try:
            since, wait = int(q.get("since", ["0"])[0] or 0), int(q.get("wait", ["0"])[0] or 0)
            seq = q.get("seq", [None])[0]
            return self.send_json(200, inbox_wait(since, wait, int(seq) if seq not in (None, "") else None))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/approvals")   # ?status=pending|all
    def get_approvals(self, path, m):
        st = parse_qs(urlparse(self.path).query).get("status", ["pending"])[0]
        return self.send_json(200, {"approvals": approvals_list(st if st in ("pending", "all") else "pending")})

    @routes.add("POST", R(r"/approvals/([0-9a-f]{10})"))   # {"approved": true|false, "by": "phone"}
    def post_approval(self, path, m):
        try:
            d = json_body(self, 200_000)
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        ok = approval_decide(m.group(1), bool(d.get("approved")), str(d.get("by") or "app"))
        return self.send_json(200 if ok else 409, {"ok": ok} if ok else {"error": "already answered or expired"})

    @routes.add("GET", "/timeline")   # ?before=<ms>&limit=n
    def get_timeline(self, path, m):
        q = parse_qs(urlparse(self.path).query)
        return self.send_json(200, {"items": timeline_list(int(q.get("limit", ["100"])[0] or 100),
                                                           int(q.get("before", ["0"])[0] or 0) or None),
                                    "enabled": feature_on("timeline")})

    @routes.add("POST", R(r"/timeline/([0-9a-f]{10})/undo"))
    def post_timeline_undo(self, path, m):
        try:
            return self.send_json(200, timeline_undo(m.group(1)))
        except (ValueError, KeyError, OSError, sqlite3.Error) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/tasks")
    def get_tasks(self, path, m):
        return self.send_json(200, {"tasks": tasks_list()})

    @routes.add("POST", R(r"/tasks/([0-9a-f]{8})/cancel"))
    def post_task_cancel(self, path, m):
        return self.send_json(200, {"ok": task_cancel(m.group(1))})

    @routes.add("GET", R(r"/tasks/([0-9a-f]{8})"))
    def get_task(self, path, m):
        try:
            return self.send_json(200, task_result(m.group(1)))
        except ValueError as e:
            return self.send_json(404, {"error": str(e)})

    @routes.add("GET", "/rollback")
    def get_rollback(self, path, m):
        return self.send_json(200, rollback_info())

    @routes.add("POST", "/rollback")
    def post_rollback(self, path, m):
        try:
            return self.send_json(200, rollback_now())
        except (ValueError, OSError, SyntaxError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/failover")
    def get_failover(self, path, m):
        return self.send_json(200, {**failover_config(), "enabled": feature_on("failover")})

    @routes.add("POST", "/failover")   # {"servers": [{name, url, key}]} or {"test": true}
    def post_failover(self, path, m):
        try:
            d = json_body(self, 200_000)
            return self.send_json(200, failover_test() if d.get("test") else save_failover(d))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/report")   # {"note": "what went wrong", "name": "Stella"}
    def post_report(self, path, m):
        try:
            d = json_body(self, 200_000)
            return self.send_json(200, report_problem(str(d.get("note") or ""), str(d.get("name") or "Stella")))
        except (ValueError, sqlite3.Error) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_reliability_routes)
