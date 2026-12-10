# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Background jobs: things Stella does on a schedule while you're away -------------------------------------------
# A job is a request run at set times ("every weekday at 7:30: summarize last night's GitHub builds"). Each run is a
# normal reply in the job's own chat (so you can read it and carry on there), and a reminder rings on your phones
# when it's done. Ask Stella ("every morning at 7, ...") or use Settings → Background jobs. Times are this server's.
# 0.50: "in 20 minutes", "every 15 minutes"; actions that run one tool straight away, with no AI in between ("turn the
# desk plug off at 23:00"); plain messages; and jobs that run when something happens ("when the print finishes, turn
# the workshop lights off"; "when the front door opens after 22:00, tell me").
JOB_REPEATS = ("once", "minutes", "hourly", "daily", "weekdays", "weekly", "event")
JOB_KINDS = ("ask", "action", "notify", "crew")   # Stella works on a request / one tool, straight / a message / her crew (0.55)
EVENT_KINDS = ("device", "print", "monitor", "camera")  # a device changes, a print ends, a service goes down or comes
# back, a camera notices something (its motion sensor; Frigate: person, car, dog…)
EVERY_MIN, EVERY_MAX = 5, 720                  # minutes
NO_SCHEDULED_TOOLS = {"schedule_job", "move_stella", "firmware", "estop", "estop_release"}
JOBS_MAX = 30
JOBS = {"lock": threading.Lock(), "running": set()}
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _jobs_path():
    return os.path.join(MOVE["base"] or ".", "jobs.json")


def jobs_list():
    try:
        with open(_jobs_path(), encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        items = []
    for j in items:
        j["running"] = j["id"] in JOBS["running"]
        j["next_run"] = job_next_run(j)
    return items


def _jobs_save(items):
    keep = [{k: v for k, v in j.items() if k not in ("running", "next_run")} for j in items]
    with open(_jobs_path() + ".tmp", "w", encoding="utf-8") as f:
        json.dump(keep, f, indent=1)
    os.replace(_jobs_path() + ".tmp", _jobs_path())


def job_next_run(job, now=None):
    """The next time (unix seconds, server's local time) this job is due: the first scheduled time after its last
    run (or after it was made). None when it's off or a one-off that has run."""
    if not job.get("enabled", True):
        return None
    rep = job.get("repeat", "daily")
    if rep == "event":
        return None                       # runs when its event happens (job_event)
    if rep == "once" and job.get("at"):   # "in 20 minutes": an exact time
        return None if job.get("last_run") else float(job["at"])
    if rep == "minutes":
        last = (job.get("last_run") or 0) / 1000
        every = max(EVERY_MIN, min(EVERY_MAX, int(job.get("every") or 15))) * 60
        return (last + every) if last else ((job.get("created_at") or 0) / 1000 + every)
    last = (job.get("last_run") or 0) / 1000
    ref = last or (job.get("created_at") or 0) / 1000 or (now or time.time())
    hh, mm = (int(x) for x in str(job.get("time") or "08:00").split(":")[:2])
    if rep == "once":
        if last:
            return None
        d = job.get("date") or time.strftime("%Y-%m-%d", time.localtime(ref))
        y, mo, da = (int(x) for x in d.split("-"))
        when = time.mktime((y, mo, da, hh, mm, 0, 0, 0, -1))
        return when if when > ref else time.mktime((y, mo, da + 1, hh, mm, 0, 0, 0, -1))
    t = time.localtime(ref)
    if rep == "hourly":
        minute = int(job.get("minute") or 0)
        when = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, minute, 0, 0, 0, -1))
        return when if when > ref else when + 3600
    for add in range(0, 9):
        when = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + add, hh, mm, 0, 0, 0, -1))
        wday = time.localtime(when).tm_wday
        if rep == "weekdays" and wday >= 5 or rep == "weekly" and wday != int(job.get("weekday") or 0):
            continue
        if when > ref:
            return when
    return None


def job_save(data):
    items = jobs_list()
    jid = str(data.get("id") or "")
    job = next((j for j in items if j["id"] == jid), None) if jid else None
    if not job:
        if len(items) >= JOBS_MAX:
            raise ValueError(f"there are already {JOBS_MAX} jobs: delete one first")
        job = {"id": uuid.uuid4().hex[:10], "created_at": int(time.time() * 1000), "enabled": True, "last_run": 0}
        items.append(job)
    name = " ".join(str(data.get("name") or job.get("name") or "").split())[:60]
    kind = str(data.get("kind") or job.get("kind") or "ask").lower()
    if kind not in JOB_KINDS:
        raise ValueError("kind is ask (Stella works on it), action (one tool, straight away), notify (a message) or "
                         "crew (a larger job for her crew; prompt is the goal)")
    prompt = str(data.get("prompt") or job.get("prompt") or "").strip()[:2000]
    if kind == "action":
        tool = str(data.get("tool") or job.get("tool") or "")
        targs = data.get("tool_args") if "tool_args" in data else (job.get("tool_args") or {})
        if isinstance(targs, str):
            try:
                targs = json.loads(targs or "{}")
            except ValueError:
                raise ValueError("tool_args must be JSON")
        if tool not in SERVER_TOOLS or tool in NO_SCHEDULED_TOOLS:
            raise ValueError(f"{tool or 'that'} can't run as a scheduled action")
        if not isinstance(targs, dict):
            raise ValueError("tool_args must be an object")
        job.update(tool=tool, tool_args=targs)
        prompt = (data.get("prompt") or f"{tool_label(tool)} {json.dumps(targs)}")[:300]
    if kind == "notify":
        prompt = str(data.get("text") or data.get("prompt") or job.get("prompt") or "").strip()[:500]
    if not name or not prompt:
        raise ValueError("a job needs a short name and what to do")
    job["kind"] = kind
    rep = str(data.get("repeat") or job.get("repeat") or "daily").lower()
    if data.get("in"):                     # "in 20 minutes", "in 2 hours"
        job["at"] = time.time() + _parse_in(data["in"])
        job["last_run"] = 0
        rep = "once"
    elif "repeat" in data:
        job.pop("at", None)
    if rep not in JOB_REPEATS:
        raise ValueError("repeat is once, minutes, hourly, daily, weekdays, weekly or event")
    if rep == "minutes":
        every = int(data.get("every") or job.get("every") or 15)
        if not EVERY_MIN <= every <= EVERY_MAX:
            raise ValueError(f"every is {EVERY_MIN} to {EVERY_MAX} minutes")
        job["every"] = every
    if rep == "event":
        job["on"] = _check_on(data.get("on") if "on" in data else job.get("on"))
    if "look" in data:                    # 0.52: take a look first, and only go on if it's there
        lk = data.get("look")
        if lk:
            if not isinstance(lk, dict) or not str(lk.get("for") or "").strip():
                raise ValueError("look is {camera, for}: what to look for, e.g. a person")
            job["look"] = {"camera": " ".join(str(lk.get("camera") or "").split())[:40],
                           "for": " ".join(str(lk["for"]).split())[:120]}
        else:
            job.pop("look", None)
    tm = str(data.get("time") or job.get("time") or "08:00").strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?", tm, re.I)
    if not m:
        raise ValueError("time is like 07:30")
    h = int(m.group(1)) % 12 + (12 if m.group(3) and m.group(3)[0].lower() == "p" else 0) if m.group(3) else int(m.group(1))
    if h > 23 or int(m.group(2)) > 59:
        raise ValueError("time is like 07:30")
    wd = data.get("weekday", job.get("weekday", 0))
    if isinstance(wd, str) and not wd.isdigit():
        wd = next((i for i, d in enumerate(DAYS) if d.startswith(wd.strip().lower()[:3])), 0)
    date = str(data.get("date") or job.get("date") or "")
    if rep == "once" and date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError("date is like 2026-12-24")
    job.update(name=name, prompt=prompt, repeat=rep, time=f"{h:02d}:{m.group(2)}", weekday=int(wd) % 7, date=date,
               minute=int(data.get("minute", job.get("minute", 0)) or 0) % 60,
               enabled=bool(data.get("enabled", job.get("enabled", True))), notify=bool(data.get("notify", job.get("notify", True))))
    _jobs_save(items)
    return next(j for j in jobs_list() if j["id"] == job["id"])


def _parse_in(text):
    """'20 minutes', '2 hours', '1h30m', '45 min', '90' (minutes) -> seconds."""
    total = 0.0
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", str(text).lower()):
        u = unit[:1]
        total += float(n) * {"d": 86400, "h": 3600, "s": 1}.get(u, 60)
    if not 60 <= total <= 30 * 86400:
        raise ValueError("'in' is a minute to 30 days, like 20 minutes or 2 hours")
    return int(total)


def _check_on(on):
    """What a job waits for: {kind: device|print|monitor, name, state, after, before}."""
    if not isinstance(on, dict):
        raise ValueError("an event job needs on: {kind, name, state}")
    kind = str(on.get("kind") or "").lower()
    if kind not in EVENT_KINDS:
        raise ValueError("on.kind is device, print, monitor or camera")
    out = {"kind": kind, "name": " ".join(str(on.get("name") or "").split())[:80],
           "state": " ".join(str(on.get("state") or "").split()).lower()[:40]}
    for k in ("after", "before"):
        v = str(on.get(k) or "").strip()
        if v:
            if not re.fullmatch(r"\d{1,2}:\d{2}", v):
                raise ValueError(f"on.{k} is a time like 22:00")
            out[k] = f"{int(v.split(':')[0]):02d}:{v.split(':')[1]}"
    return out


def _in_window(on, now=None):
    t = time.strftime("%H:%M", time.localtime(now or time.time()))
    a, b = on.get("after"), on.get("before")
    if a and b:
        return (a <= t < b) if a < b else (t >= a or t < b)      # 22:00-06:00 goes past midnight
    return (not a or t >= a) and (not b or t < b)


STATE_WORDS = {"on": {"on", "open", "opened", "detected", "true", "home", "unlocked", "playing"},
               "off": {"off", "closed", "clear", "false", "away", "locked", "idle"},
               "open": {"open", "opened", "on", "unlocked"}, "closed": {"closed", "off", "locked"},
               "finished": {"finished", "done", "complete"}, "failed": {"failed", "error"},
               "motion": {"motion", "person", "car", "dog", "cat", "bird"}, "animal": {"dog", "cat", "bird", "horse"}}


def job_matches(on, kind, name, state, now=None):
    if on.get("kind") != kind:
        return False
    if on.get("name") and on["name"].lower() not in name.lower():
        return False
    want, st = on.get("state"), state.lower()
    if want and st != want and st not in STATE_WORDS.get(want, set()):
        return False
    return _in_window(on, now)


def job_event(kind, name, state, detail=""):
    """Something happened: run every event job that waits for it (at most once a minute each)."""
    now = time.time()
    for j in jobs_list():
        if j.get("repeat") != "event" or not j.get("enabled", True) or j["running"]:
            continue
        if not job_matches(j.get("on") or {}, kind, name, state):
            continue
        if now - (j.get("last_run") or 0) / 1000 < 60:
            continue
        why = f"{name} {state}".strip()
        threading.Thread(target=run_job, args=(j["id"],), kwargs={"why": why}, daemon=True, name="job").start()


EVENT_LISTENERS.append(job_event)


def run_job_direct(job, why=""):
    """An action job runs its one tool straight away (no AI in between); a notify job just sends its message."""
    if job.get("kind") == "notify":
        text = job["prompt"] + (f" ({why})" if why else "")
        if job.get("_picture"):
            alert_with_picture(job["name"], text, job["_picture"], kind="job")
        else:
            alert_add(job["name"], text, kind="job")
        return text
    name, targs = job["tool"], job.get("tool_args") or {}
    if name not in SERVER_TOOLS:
        raise ValueError(f"the tool {name} isn't there any more")
    if name in APPROVAL_TOOLS or extra_ok_needed(name, targs):
        approval_request("job", f"{job['name']}: {tool_label(name)}?",
                         json.dumps(targs)[:300] + (f" (because {why})" if why else ""),
                         tool="job_action", args={"tool": name, "args": targs, "job": job["name"]}, wait=3600)
        return "asked for your OK first"
    result, summary = SERVER_TOOLS[name][0](dict(targs))
    timeline_add("job", f"{job['name']}: {summary}", why)
    return str(summary)[:200]


def _job_action_decided(args, ok):
    if ok and args.get("tool") in SERVER_TOOLS:
        try:
            result, summary = SERVER_TOOLS[args["tool"]][0](dict(args.get("args") or {}))
            timeline_add("job", f"{args.get('job')}: {summary}", "after your OK")
        except Exception as e:   # noqa: BLE001
            alert_add(f"{args.get('job')} didn't work", str(e)[:300], kind="job")


APPROVAL_HANDLERS["job_action"] = _job_action_decided


def job_delete(jid):
    items = jobs_list()
    keep = [j for j in items if j["id"] != str(jid)]
    if len(keep) == len(items):
        return False
    _jobs_save(keep)
    return True


def _job_chat(job):
    """The job's own chat (made on its first run, or again if you deleted it)."""
    cid = job.get("conv_id")
    if cid and _reply_conversation(cid) is not None:
        return cid
    cid = "job-" + job["id"]
    ts = int(time.time() * 1000)
    CHATS.sync(0, [{"id": cid, "title": "Job: " + job["name"], "created_at": ts, "updated_at": ts, "mode": ""}], [])
    return cid


def run_job(jid, name="Stella", why=""):
    """Runs one job now (in this thread). Returns its result text."""
    items = jobs_list()
    job = next((j for j in items if j["id"] == str(jid)), None)
    if not job:
        raise ValueError("no such job")
    with JOBS["lock"]:
        if job["id"] in JOBS["running"]:
            raise ValueError("that job is already running")
        JOBS["running"].add(job["id"])
    if job.get("look"):                    # 0.52: look first; nothing happens unless it's there
        try:
            seen, said, jpeg = look_for(job["look"].get("camera") or "", job["look"]["for"])
        except Exception as e:   # noqa: BLE001
            seen, said, jpeg = False, "couldn't look: " + str(e)[:150], None
        if not seen:
            items = jobs_list()
            for j in items:
                if j["id"] == job["id"]:
                    j.update(last_run=int(time.time() * 1000), last_result="looked: " + said[:160])
            _jobs_save(items)
            JOBS["running"].discard(job["id"])
            return "looked: " + said
        why = (why + "; " if why else "") + said
        job = dict(job, _picture=jpeg)
    if job.get("kind") == "crew":           # 0.55: a larger job, planned and handed to the crew
        try:
            try:
                cj = crew_start(job["prompt"], origin=f"job “{job['name']}”" + (f" ({why})" if why else ""))
                result = f"crew job {cj['id']}: {cj['state']}"
            except Exception as e:   # noqa: BLE001
                result = "✗ " + str(e)[:200]
                alert_add(f"{job['name']} didn't start", str(e)[:300], kind="job")
            items = jobs_list()
            for j in items:
                if j["id"] == job["id"]:
                    j.update(last_run=int(time.time() * 1000), last_result=result)
                    if j.get("repeat") == "once":
                        j["enabled"] = False
            _jobs_save(items)
            return result
        finally:
            JOBS["running"].discard(job["id"])
    if job.get("kind") in ("action", "notify"):
        try:
            try:
                result = run_job_direct(job, why)
            except Exception as e:   # noqa: BLE001
                result = "✗ " + str(e)[:200]
                alert_add(f"{job['name']} didn't work", str(e)[:300], kind="job")
            items = jobs_list()
            for j in items:
                if j["id"] == job["id"]:
                    j.update(last_run=int(time.time() * 1000), last_result=result)
                    if j.get("repeat") == "once":
                        j["enabled"] = False
            _jobs_save(items)
            return result
        finally:
            JOBS["running"].discard(job["id"])
    try:
        cid = _job_chat(job)
        ts = _reply_ts(cid)
        now = time.strftime("%Y-%m-%dT%H:%M:%S") + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
        text = (f"(Scheduled job “{job['name']}”, running by itself: nobody is watching, so don't ask questions; do "
                f"the work and give the result.{' It ran because: ' + why + '.' if why else ''})\n\n{job['prompt']}")
        CHATS.sync(0, [], [{"id": str(uuid.uuid4()), "conv_id": cid, "role": "user", "text": text, "created_at": ts,
                            "updated_at": ts, "deleted": False}])
        errors = []
        start_reply(cid, {"client": "web", "name": name, "fresh": True, "now": now, "auto_level": "auto", "unattended": True,
                          "now_line": "Current time: " + time.strftime("%A %Y-%m-%d %H:%M") + " (this server's time)"},
                    lambda ev: errors.append(ev.get("error")) if ev.get("type") == "done" and ev.get("error") else None)
        reply = next((m["text"] for m in reversed(_reply_messages(cid)) if m["role"] == "assistant"), "")
        result = ("✗ " + errors[0]) if errors else (reply.strip().splitlines() or [""])[0][:200]
        items = jobs_list()
        for j in items:
            if j["id"] == job["id"]:
                j.update(last_run=int(time.time() * 1000), last_result=result, conv_id=cid)
                if j.get("repeat") == "once":
                    j["enabled"] = False
        _jobs_save(items)
        if job.get("notify", True):
            try:
                CHATS.add_reminder(f"{job['name']} is ready" + (": couldn't finish" if errors else ""),
                                   int(time.time() * 1000) + 5000, "none")
            except (ValueError, sqlite3.Error) as e:
                log(f"job: couldn't add the reminder ({e})")
        log(f"job {job['name']}: {result[:80]}")
        return result
    finally:
        JOBS["running"].discard(job["id"])


def jobs_loop():
    """Runs due jobs (waiting a little if Stella is busy with a reply), and the test set at night."""
    time.sleep(60)
    night_done = ""
    while True:
        try:
            now = time.time()
            for j in jobs_list():
                nxt = j.get("next_run")
                if nxt and nxt <= now and not j["running"]:
                    late = now - nxt
                    with ACTIVITY["lock"]:
                        busy = ACTIVITY["active"] > 0
                    if busy and late < 600:
                        continue          # someone's mid-reply: try again shortly
                    if late > 6 * 3600 and j.get("repeat") != "once":
                        items = jobs_list()   # long missed (server was off): skip to the next time
                        for x in items:
                            if x["id"] == j["id"]:
                                x["last_run"] = int(now * 1000)
                        _jobs_save(items)
                        continue
                    threading.Thread(target=run_job, args=(j["id"],), daemon=True, name="job").start()
            day = time.strftime("%Y-%m-%d")
            if time.localtime().tm_hour in (2, 3, 4) and night_done != day and server_idle(600):
                night_done = day
                threading.Thread(target=nightly_evals, daemon=True, name="evals").start()
        except Exception as e:     # never stop the loop for one bad job
            log(f"jobs: {e}")
        time.sleep(30)


def tool_schedule_job(args):
    action = str(args.get("action") or "add").lower()
    if action == "list":
        items = jobs_list()
        return {"jobs": [{"id": j["id"], "name": j["name"], "repeat": j["repeat"], "time": j["time"],
                          "next_run": time.strftime("%a %Y-%m-%d %H:%M", time.localtime(j["next_run"])) if j.get("next_run") else "off",
                          "last_result": j.get("last_result", "")} for j in items]}, f"{len(items)} background jobs"
    if action in ("remove", "delete", "cancel", "run"):
        key = str(args.get("job") or args.get("name") or "").lower()
        hit = [j for j in jobs_list() if j["id"] == key or key and key in j["name"].lower()]
        if len(hit) != 1:
            raise ValueError("which job? " + ", ".join(j["name"] for j in jobs_list()) if not hit else
                             "more than one job matches: " + ", ".join(j["name"] for j in hit))
        if action == "run":
            threading.Thread(target=run_job, args=(hit[0]["id"],), daemon=True).start()
            return {"started": hit[0]["name"], "note": "It runs in its own chat; a reminder rings when it's done."}, \
                f"Started {hit[0]['name']}"
        job_delete(hit[0]["id"])
        return {"deleted": hit[0]["name"]}, f"Deleted the job {hit[0]['name']}"
    j = job_save(args)
    if j["repeat"] == "event":
        on = j["on"]
        when = f"when {on['kind']} {on['name'] or 'anything'} {on['state'] or 'changes'}" + \
            (f" (between {on.get('after', '00:00')} and {on.get('before', '24:00')})" if on.get("after") or on.get("before") else "")
    else:
        when = time.strftime("%a %Y-%m-%d %H:%M", time.localtime(j["next_run"])) if j.get("next_run") else "never"
    how = {"ask": f"The result goes into the chat 'Job: {j['name']}' and a reminder rings when it's done.",
           "action": f"It runs {tool_label(j.get('tool', ''))} straight away, no AI in between (asking first if that "
                     "tool always asks).",
           "notify": "It sends the message as an alert (and to your phone, if notifications are set up).",
           "crew": "Each time, Stella plans the job and hands it to her crew; you get the report when it's done."}[j.get("kind", "ask")]
    return {"saved": j["name"], "repeat": j["repeat"], "kind": j.get("kind", "ask"), "first_run": when,
            "note": "Times are the server's. " + how}, f"Scheduled {j['name']} ({when})"


SERVER_TOOLS["schedule_job"] = (tool_schedule_job, _fn(
    "schedule_job",
    "Things you do later, on a schedule, or when something happens, while the user is away. kind=ask: you work on a "
    "request (a morning summary, checking builds); kind=action: one of your tools runs straight away, no AI (tool + "
    "tool_args, e.g. 'turn the desk plug off at 23:00'); kind=notify: just a message (text). When: in ('20 minutes'), "
    "or repeat (once+date+time, minutes+every, hourly, daily, weekdays, weekly+weekday, event+on). Events: on={kind: "
    "device|print|monitor|camera, name, state (on/off/open/closed/finished/failed/down/up/motion/person…), "
    "after/before (22:00)}. look={camera, for}: take a picture first and only go on if it shows that ('a person', 'the "
    "print come loose'). For a plain reminder use set_reminder instead.",
    {"action": _p("add (default), list, remove or run"),
     "name": _p("Short name, e.g. Morning briefing"),
     "kind": {"type": "string", "enum": list(JOB_KINDS), "description": "ask (default), action, notify, or crew (a larger job for her crew)"},
     "prompt": _p("For ask: what to do each time, written as a full request to yourself"),
     "tool": _p("For action: the tool's name"), "tool_args": {"type": "object", "description": "For action: its arguments"},
     "text": _p("For notify: the message"),
     "in": _p("Once, after this long: '20 minutes', '2 hours'"),
     "repeat": {"type": "string", "enum": list(JOB_REPEATS), "description": "How often"},
     "every": {"type": "integer", "description": f"For minutes: every {EVERY_MIN}-{EVERY_MAX} minutes"},
     "time": _p("24-hour time, e.g. 07:30 (server time)"),
     "weekday": _p("For weekly: monday … sunday"),
     "date": _p("For once: YYYY-MM-DD"),
     "on": {"type": "object", "description": "For event: {kind, name, state, after, before}"},
     "look": {"type": "object", "description": "Optional: {camera, for}: look first, go on only if it's there"},
     "job": _p("For remove/run: its name or id")}, ["action"]))
TOOL_GROUPS["jobs"] = ["schedule_job"]
TOOL_TRIGGERS["jobs"] = re.compile(
    r"\b(every|each) (\d+ )?(day|morning|evening|night|week|weekday|hour|minutes?|monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday)\b|\bschedul|\bdaily\b|\bweekly\b|\bhourly\b|background jobs?|\bjobs?\b.*\b(list|cancel|"
    r"delete|stop)|\bin \d+ (minutes?|hours?|mins?)\b|\b(at|by) \d{1,2}(:\d\d)? ?(am|pm)?\b.*\b(turn|switch|"
    r"start|stop)\b|\bwhen(ever)? (the|my) .{1,40}\b(opens?|closes?|finish(es)?|fails?|goes down|comes back|turns? "
    r"(on|off)|detects?)\b", re.I)
TOOL_GROUP_LABELS["jobs"] = "background jobs that run on a schedule"
