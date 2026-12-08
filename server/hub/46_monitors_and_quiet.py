# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Monitors (watchers that alert on change) and quiet hours --------------------------------------------------
# A monitor checks one thing every few minutes without using the AI model, and alerts the phones when it changes:
#   github_build  a repository's newest GitHub Actions run finished and failed (or recovered)
#   web_page      a web page's text changed (optionally only the part after some words)
#   ha_state      a Home Assistant entity changed state (a sensor, a door, the washing machine…)
# Ask Stella ("tell me when the build fails", "watch this page") or Settings → Monitors.
#
# Quiet hours: between the times set, alerts that can wait (monitor alerts, finished tasks) are held and come in the
# morning briefing, or all together when quiet hours end. Urgent ones, reminders, alarms and approvals still come.
MONITOR_KINDS = ("github_build", "web_page", "ha_state")
MONITORS_MAX = 30


def monitors():
    return [m for m in _read_json("monitors.json", []) if isinstance(m, dict)]


def _monitors_save(items):
    _write_json("monitors.json", items)


def monitor_save(data):
    items = monitors()
    mid = str(data.get("id") or "")
    m = next((x for x in items if x["id"] == mid), None) if mid else None
    if not m:
        if len(items) >= MONITORS_MAX:
            raise ValueError(f"there are already {MONITORS_MAX} monitors: delete one first")
        m = {"id": uuid.uuid4().hex[:10], "created_at": _now_ms(), "enabled": True, "last_check": 0, "value": None}
        items.append(m)
    kind = str(data.get("kind") or m.get("kind") or "")
    if kind not in MONITOR_KINDS:
        raise ValueError("kind is github_build, web_page or ha_state")
    target = str(data.get("target") or m.get("target") or "").strip()
    if kind == "github_build":
        target = _repo({"repo": target})
    elif kind == "web_page" and not re.match(r"https?://", target):
        raise ValueError("give the page's full address (https://…)")
    elif kind == "ha_state" and not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", target):
        raise ValueError("give a Home Assistant entity, like binary_sensor.garage_door")
    if target != m.get("target") or kind != m.get("kind"):
        m["value"] = None
    m.update(kind=kind, target=target,
             name=" ".join(str(data.get("name") or m.get("name") or target).split())[:60],
             every_min=max(2, min(1440, int(data.get("every_min") or m.get("every_min") or 10))),
             urgent=bool(data.get("urgent", m.get("urgent", False))),
             after=str(data.get("after") if "after" in data else m.get("after") or "")[:100],
             enabled=bool(data.get("enabled", m.get("enabled", True))))
    _monitors_save(items)
    return m


def monitor_delete(mid):
    items = monitors()
    keep = [m for m in items if m["id"] != str(mid)]
    _monitors_save(keep)
    return len(keep) != len(items)


def _check_monitor(m):
    """(new value, message when it's worth an alert or '')."""
    if m["kind"] == "github_build":
        runs = _gh("GET", f"/repos/{m['target']}/actions/runs?per_page=5").get("workflow_runs") or []
        done = [r for r in runs if r.get("status") == "completed"]
        if not done:
            return m.get("value"), ""
        r = done[0]
        value = {"id": r["id"], "ok": r.get("conclusion") == "success"}
        old = m.get("value")
        if old and old.get("id") != r["id"]:
            if not value["ok"]:
                return value, f"{r.get('name') or 'Build'} failed on {m['target']} ({r.get('head_branch')}): " \
                              f"{(r.get('display_title') or '')[:80]}"
            if not old.get("ok"):
                return value, f"{r.get('name') or 'Build'} on {m['target']} works again"
        return value, ""
    if m["kind"] == "web_page":
        body, ctype, _ = _open_public(m["target"], max_bytes=2_000_000)
        text = _html_text(body.decode("utf-8", "replace"))[1] if "html" in ctype else body.decode("utf-8", "replace")
        if m.get("after") and m["after"].lower() in text.lower():
            text = text[text.lower().index(m["after"].lower()):]
        text = " ".join(text.split())[:20000]
        import hashlib
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        old = m.get("value")
        if old and old.get("hash") != digest:
            before, now = set(old.get("words") or []), set(re.findall(r"\w{4,}", text.lower()))
            new_words = [w for w in re.findall(r"\w{4,}", text.lower()) if w not in before][:12]
            return {"hash": digest, "words": sorted(now)[:3000]}, \
                f"{m['name']} changed" + (f" (new: {', '.join(dict.fromkeys(new_words))})" if new_words else "")
        return {"hash": digest, "words": sorted(set(re.findall(r"\w{4,}", text.lower())))[:3000]}, ""
    st = ha_get(f"/api/states/{m['target']}")
    value = {"state": st.get("state")}
    old = m.get("value")
    if old and old.get("state") != value["state"]:
        name = (st.get("attributes") or {}).get("friendly_name") or m["target"]
        return value, f"{name}: {old.get('state')} → {value['state']}"
    return value, ""


@upkeep_every(60, "monitors")
def monitors_tick(now=None, force=False):
    if not feature_on("monitors"):
        return []
    items = monitors()
    fired, changed = [], False
    for m in items:
        if not m.get("enabled") or (not force and time.time() - m.get("last_check", 0) / 1000 < m["every_min"] * 60):
            continue
        m["last_check"] = _now_ms()
        changed = True
        try:
            value, msg = _check_monitor(m)
            m["value"], m["error"] = value, ""
            if msg:
                m["last_alert"] = _now_ms()
                alert_add(msg, m["name"], kind="monitor", urgent=bool(m.get("urgent")))
                timeline_add("monitor", msg, m["target"], why=f"monitor “{m['name']}”")
                fired.append(msg)
        except Exception as e:   # noqa: BLE001 - shown on the monitor; it tries again next time
            m["error"] = str(e)[:200]
    if changed:
        _monitors_save(items)
    return fired


def tool_monitor(args):
    action = str(args.get("action") or "add").lower()
    if action == "list":
        return {"monitors": [{k: m.get(k) for k in ("id", "name", "kind", "target", "every_min", "urgent", "enabled",
                                                     "error")} for m in monitors()]}, f"{len(monitors())} monitors"
    if action == "delete":
        ok = monitor_delete(args.get("id"))
        return {"deleted": ok}, "Deleted a monitor" if ok else "No such monitor"
    m = monitor_save(args)
    return {"saved": m["name"], "id": m["id"], "every_min": m["every_min"]}, \
        f"Watching {m['name']} every {m['every_min']} min"


SERVER_TOOLS["monitor"] = (tool_monitor, _fn(
    "monitor", "Watch something and alert the user's phones when it changes (no AI needed for the checks): a "
               "GitHub repository's builds (kind github_build, target owner/repo), a web page's text (web_page, "
               "target URL; 'after' = only the part after these words), or a Home Assistant entity (ha_state). "
               "action: add (default), list, delete (id).",
    {"action": _p("add, list or delete"), "kind": _p("github_build, web_page or ha_state"),
     "target": _p("owner/repo, https://… or entity id"), "name": _p("Short name"),
     "every_min": _p("Minutes between checks (default 10)", "integer"),
     "urgent": _p("true: alert even in quiet hours", "boolean"), "after": _p("web_page: only watch after these words"),
     "id": _p("For delete")}, []))
CHANGING_TOOLS.add("monitor")
TOOL_GROUPS["monitor"] = ["monitor"]
TOOL_TRIGGERS["monitor"] = re.compile(r"\b(tell|let|alert|notify|ping) me (when|if)|\bwatch\b|\bmonitor|keep an eye|"
                                      r"when (it|the build|the page) (changes|fails|breaks)", re.I)


# ---- quiet hours -----------------------------------------------------------------------------------------------
def quiet_settings():
    d = _read_json("quiet-hours.json", {})
    return {"enabled": bool(d.get("enabled", False)), "start": str(d.get("start") or "22:00"),
            "end": str(d.get("end") or "07:00")}


def save_quiet_settings(data):
    cur = quiet_settings()
    for k in ("start", "end"):
        if k in data:
            v = str(data[k]).strip()
            if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", v):
                raise ValueError("times are like 22:00")
            cur[k] = v.zfill(5)
    if "enabled" in data:
        cur["enabled"] = bool(data["enabled"])
    _write_json("quiet-hours.json", cur)
    return quiet_status()


def _minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_quiet_hours(t=None):
    q = quiet_settings()
    if not (q["enabled"] and feature_on("quiet_hours")):
        return False
    lt = time.localtime(t or time.time())
    now, a, b = lt.tm_hour * 60 + lt.tm_min, _minutes(q["start"]), _minutes(q["end"])
    return a <= now < b if a < b else (now >= a or now < b)


def quiet_held():
    return _read_json("quiet-held.json", [])


def _quiet_hold(title, text, kind, conv_id, urgent):
    if urgent or kind in ("error",) or not in_quiet_hours():
        return False
    items = quiet_held()
    items.append({"title": title, "text": text, "kind": kind, "conv_id": conv_id, "ts": _now_ms()})
    _write_json("quiet-held.json", items[-100:])
    return True


ALERT_HOLDERS.append(_quiet_hold)


def quiet_take():
    """The held alerts, emptied (the briefing reads them)."""
    items = quiet_held()
    _write_json("quiet-held.json", [])
    return items


@upkeep_every(60, "quiet-release")
def _quiet_release(now):
    """After quiet hours end: send what was held, unless the briefing is about to include it."""
    if in_quiet_hours() or not quiet_held():
        return
    b = briefing_settings()
    soon = b["enabled"] and feature_on("briefing") and 0 <= (briefing_next_run() or 0) - time.time() < 2 * 3600
    if soon:
        return
    for a in quiet_take():
        alert_add(a["title"], a["text"], a["kind"], a.get("conv_id", ""))


def quiet_status():
    return {**quiet_settings(), "active": in_quiet_hours(), "held": len(quiet_held()), "enabled_feature": feature_on("quiet_hours")}


def _monitor_routes(routes, cfg, chats):
    @routes.add("GET", "/monitors")
    def get_monitors(self, path, m):
        return self.send_json(200, {"monitors": monitors(), "enabled": feature_on("monitors")})

    @routes.add("POST", "/monitors")   # add or change: {id?, kind, target, name, every_min, urgent, after, enabled}
    def post_monitor(self, path, m):
        try:
            return self.send_json(200, monitor_save(json.loads(self.read_body(20_000) or b"{}")))
        except (ValueError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/monitors/check")
    def post_monitors_check(self, path, m):
        return self.send_json(200, {"alerts": monitors_tick(force=True)})

    @routes.add("DELETE", R(r"/monitors/([0-9a-f]{10})"))
    def delete_monitor(self, path, m):
        return self.send_json(200, {"ok": monitor_delete(m.group(1))})

    @routes.add("GET", "/quiet")
    def get_quiet(self, path, m):
        return self.send_json(200, quiet_status())

    @routes.add("POST", "/quiet")   # {enabled, start, end}
    def post_quiet(self, path, m):
        try:
            return self.send_json(200, save_quiet_settings(json.loads(self.read_body(10_000) or b"{}")))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_monitor_routes)
