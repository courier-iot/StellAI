# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Private chats, the "recent work" index, the coding work log, and tidying up old records --------------------
# Private chats: a chat marked private is never learned from (memories, lessons, ratings, the work log, learning
# from history) and never shows in the recent-work index.
#
# Recent-work index: a new chat starts with a short list of recent chats (date, title, one line), not their text;
# Stella opens one with recall_past_chat when it's relevant. Costs ~200 tokens instead of re-explaining.
#
# Coding work log: in Programmer mode, once a chat goes quiet, the local model writes "where we left off" from what
# was read, changed and run (the activity timeline) plus the last messages. The next coding session (same project,
# or the last one) starts with it.
#
# Upkeep: one loop runs the time-based parts added in 0.41 (briefing, monitors, routines, quiet hours, clean-up).
UPKEEP = {"tickers": [], "thread": None, "last": {}}
INDEX_CHATS = 12
WORKLOG_QUIET_MIN = 20
RETENTION_DEFAULT = {"timeline_days": 30, "alerts_days": 14, "worklog_days": 90, "snapshots_days": 7,
                     "task_results": 60, "briefings_days": 30}


def upkeep_every(seconds, name):
    """Decorator: run fn(now) about every `seconds` from the upkeep loop."""
    def wrap(fn):
        UPKEEP["tickers"].append((seconds, name, fn))
        return fn
    return wrap


def upkeep_loop():
    time.sleep(20)
    while True:
        now = time.time()
        for every, name, fn in list(UPKEEP["tickers"]):
            if now - UPKEEP["last"].get(name, 0) >= every:
                UPKEEP["last"][name] = now
                try:
                    fn(now)
                except Exception as e:   # noqa: BLE001 - one part failing never stops the others
                    log(f"upkeep: {name} failed ({e})")
        time.sleep(UPKEEP_TICK)


UPKEEP_TICK = float(os.environ.get("STELLAI_UPKEEP_TICK", "15"))


def _upkeep_start(cfg):
    if not UPKEEP["thread"]:
        UPKEEP["thread"] = threading.Thread(target=upkeep_loop, daemon=True, name="upkeep")
        UPKEEP["thread"].start()


EXTRA_STARTUP.append(_upkeep_start)


_CARE_READY = set()


def care_schema():
    if id(CHATS) in _CARE_READY:
        return
    with CHATS.lock:
        CHATS.db.executescript("""
            CREATE TABLE IF NOT EXISTS private_chats(conv_id TEXT PRIMARY KEY, at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS worklog(id TEXT PRIMARY KEY, conv_id TEXT NOT NULL, project_id TEXT NOT NULL
                DEFAULT '', ts INTEGER NOT NULL, text TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS worklog_ts ON worklog(ts);
        """)
        CHATS.db.commit()
    _CARE_READY.add(id(CHATS))


EXTRA_STARTUP.insert(0, lambda cfg: care_schema())


# ---- private chats ---------------------------------------------------------------------------------------------
def chat_private(conv_id):
    if not conv_id:
        return False
    try:
        with CHATS.lock:
            return CHATS.db.execute("SELECT 1 FROM private_chats WHERE conv_id=?", (conv_id,)).fetchone() is not None
    except sqlite3.Error:
        return False


def set_chat_private(conv_id, private):
    care_schema()
    with CHATS.lock:
        if private:
            CHATS.db.execute("INSERT OR REPLACE INTO private_chats VALUES(?,?)", (conv_id, _now_ms()))
            CHATS.db.execute("DELETE FROM worklog WHERE conv_id=?", (conv_id,))
        else:
            CHATS.db.execute("DELETE FROM private_chats WHERE conv_id=?", (conv_id,))
        CHATS.db.commit()
    timeline_add("settings", ("Marked a chat private" if private else "A chat is no longer private"), "", conv_id)
    return {"conversation_id": conv_id, "private": bool(private)}


def private_chats():
    care_schema()
    with CHATS.lock:
        return [r[0] for r in CHATS.db.execute("SELECT conv_id FROM private_chats").fetchall()]


# ---- recent-work index -----------------------------------------------------------------------------------------
def recent_work_index(exclude=""):
    """'## Recent work' lines: newest chats first, one line each (title + where it got to), private ones left out."""
    with CHATS.lock:
        rows = CHATS.db.execute(
            "SELECT c.id, c.title, c.updated_at, c.mode FROM conversations c WHERE c.deleted=0 AND c.id<>? "
            "AND c.id NOT IN (SELECT conv_id FROM private_chats) AND c.id NOT LIKE 'job-%' "
            "ORDER BY c.updated_at DESC LIMIT ?", (exclude or "", INDEX_CHATS)).fetchall()
        lines = []
        for cid, title, upd, mode in rows:
            s = CHATS.db.execute("SELECT text FROM messages WHERE conv_id=? AND role='summary' AND deleted=0 "
                                 "ORDER BY created_at DESC LIMIT 1", (cid,)).fetchone()
            if s:
                gist = " ".join(s[0].split())[:110]
            else:
                last = CHATS.db.execute("SELECT text FROM messages WHERE conv_id=? AND role='user' AND deleted=0 "
                                        "ORDER BY created_at DESC LIMIT 1", (cid,)).fetchone()
                gist = " ".join(REPLY_PHOTO.sub("", last[0]).split())[:90] if last else ""
            day = time.strftime("%b %d", time.localtime((upd or 0) / 1000))
            lines.append(f"- {day} · {title or 'Untitled'}{' (' + mode + ')' if mode else ''} [chat:{cid}]"
                         + (f": {gist}" if gist else ""))
    if not lines:
        return ""
    return ("## Recent work (index only)\nEarlier chats, newest first. Don't bring them up unprompted; when the user "
            "refers to earlier work, call recall_past_chat with the chat id for the details.\n" + "\n".join(lines))


def tool_recall_past_chat(args):
    cid = re.sub(r"[^\w-]", "", str(args.get("chat") or args.get("chat_id") or ""))[:80]
    if not cid:
        raise ValueError("which chat? (its id is in the recent-work index: [chat:…])")
    if chat_private(cid):
        raise ValueError("that chat is private")
    query = str(args.get("query") or "").strip()
    with CHATS.lock:
        conv = CHATS.db.execute("SELECT title, mode FROM conversations WHERE id=? AND deleted=0", (cid,)).fetchone()
        if not conv:
            raise ValueError("no such chat")
        summary = CHATS.db.execute("SELECT text FROM messages WHERE conv_id=? AND role='summary' AND deleted=0 "
                                   "ORDER BY created_at DESC LIMIT 1", (cid,)).fetchone()
        recent = CHATS.db.execute("SELECT role, text FROM messages WHERE conv_id=? AND deleted=0 AND role IN "
                                  "('user','assistant') ORDER BY created_at DESC LIMIT 8", (cid,)).fetchall()
    passages = []
    if query:
        CHAT_SEARCH.index_now(cid)
        passages = [{"when": h["date"], "text": h["excerpt"]} for h in CHAT_SEARCH.search(query, k=4, only=cid)]
    log_row = worklog_latest(conv_id=cid)
    return {"title": conv[0], "mode": conv[1], "summary": summary[0][:4000] if summary else "",
            "work_log": log_row["text"] if log_row else "",
            "last_messages": [{"role": r, "text": t[:1500]} for r, t in reversed(recent)], "passages": passages}, \
        f"Looked at the earlier chat “{conv[0]}”"


SERVER_TOOLS["recall_past_chat"] = (tool_recall_past_chat, _fn(
    "recall_past_chat", "Open an earlier chat from the recent-work index (or search inside it): its summary, work "
                        "log and last messages.",
    {"chat": _p("The chat id from [chat:…]"), "query": _p("Words to look for in it (optional)")}, ["chat"]))
TOOL_GROUPS["recall"] = ["recall_past_chat"]
TOOL_TRIGGERS["recall"] = re.compile(r"\[chat:|\b(last time|earlier|before|yesterday|we (did|made|talked|discussed|"
                                     r"worked)|you (said|made|wrote)|that (project|thing|chat)|where (were|was) we|"
                                     r"pick up|carry on|continue)\b", re.I)


# ---- coding work log -----------------------------------------------------------------------------------------------
def worklog_latest(project_id=None, conv_id=None):
    care_schema()
    q, a = "SELECT conv_id, project_id, ts, text FROM worklog", ()
    if conv_id:
        q, a = q + " WHERE conv_id=?", (conv_id,)
    elif project_id:
        q, a = q + " WHERE project_id=?", (project_id,)
    with CHATS.lock:
        r = CHATS.db.execute(q + " ORDER BY ts DESC LIMIT 1", a).fetchone()
    return {"conv_id": r[0], "project_id": r[1], "ts": r[2], "text": r[3]} if r else None


WORKLOG_PROMPT = ("You keep a coding work log. From what was done in this session (tools used, files read or "
                  "changed, commands run) and the last messages, write 'where we left off' for next time: at most 6 "
                  "short bullet points (what was being built, what changed, what works, what's broken or unfinished, "
                  "the next step). Facts only, no greetings.")


def write_worklog(conv_id):
    """Summarizes one quiet Programmer chat into the work log (local model). Returns the text or ''."""
    if chat_private(conv_id):
        return ""
    since = (worklog_latest(conv_id=conv_id) or {}).get("ts", 0)
    with CHATS.lock:
        conv = CHATS.db.execute("SELECT project_id, title FROM conversations WHERE id=?", (conv_id,)).fetchone()
        msgs = CHATS.db.execute("SELECT role, text FROM messages WHERE conv_id=? AND deleted=0 AND role IN "
                                "('user','assistant') ORDER BY created_at DESC LIMIT 8", (conv_id,)).fetchall()
        acts = CHATS.db.execute("SELECT title, detail FROM timeline WHERE conv_id=? AND ts>? AND kind IN "
                                "('tool','phone','task','file') ORDER BY ts", (conv_id, since)).fetchall()
    if not acts and not msgs:
        return ""
    body = (f"Chat: {conv[1] if conv else ''}\n\nWhat was done:\n" + "\n".join(f"- {t} {d[:160]}" for t, d in acts[-40:])
            + "\n\nLast messages:\n" + "\n".join(f"{r}: {' '.join(t.split())[:600]}" for r, t in reversed(msgs)))
    text = _model_once(LLAMA_URL, [{"role": "system", "content": WORKLOG_PROMPT}, {"role": "user", "content": body}],
                       500, timeout=300).strip()
    if not text:
        return ""
    with CHATS.lock:
        CHATS.db.execute("INSERT INTO worklog VALUES(?,?,?,?,?)",
                         (uuid.uuid4().hex[:10], conv_id, conv[0] if conv else "", _now_ms(), text[:3000]))
        CHATS.db.commit()
    return text


@upkeep_every(300, "worklog")
def _worklog_tick(now):
    if not feature_on("work_log") or not server_idle(120) or not _llama_up():
        return
    quiet = int((now - WORKLOG_QUIET_MIN * 60) * 1000)
    with CHATS.lock:
        rows = CHATS.db.execute(
            "SELECT t.conv_id, MAX(t.ts) FROM timeline t JOIN conversations c ON c.id=t.conv_id WHERE c.mode='programmer' "
            "AND t.kind IN ('tool','phone','file') GROUP BY t.conv_id HAVING MAX(t.ts) BETWEEN ? AND ? LIMIT 5",
            (quiet - 3 * 86400_000, quiet)).fetchall()
    for cid, last in rows:
        done = worklog_latest(conv_id=cid)
        if done and done["ts"] >= last:
            continue
        write_worklog(cid)


def _context_index_and_worklog(data):
    """Extra context for a reply: the recent-work index (new chats) and the last coding session (Programmer)."""
    chat_id = str(data.get("chat_id") or "")
    msgs = data.get("messages") or []
    fresh = sum(1 for m in msgs if m.get("role") == "user") <= 1
    stable, turn = [], []
    if fresh and feature_on("memory_index") and not chat_private(chat_id):
        idx = recent_work_index(chat_id)
        if idx:
            stable.append(idx)
    if str(data.get("mode") or "") == "programmer" and feature_on("work_log") and fresh:
        w = worklog_latest(project_id=str(data.get("project_id") or "")) if data.get("project_id") else worklog_latest()
        if w and w["conv_id"] != chat_id:
            day = time.strftime("%b %d %H:%M", time.localtime(w["ts"] / 1000))
            stable.append(f"## Last coding session ({day})\nWhere it was left (from the work log; check before "
                          f"relying on it):\n{w['text']}")
    return "\n\n".join(stable), "\n\n".join(turn)


CONTEXT_EXTRAS.append(_context_index_and_worklog)


# ---- tidying up -------------------------------------------------------------------------------------------------
def retention():
    saved = _read_json("retention.json", {})
    return {k: max(1, int(saved.get(k, v))) for k, v in RETENTION_DEFAULT.items()}


def save_retention(data):
    cur = retention()
    for k in RETENTION_DEFAULT:
        if k in (data or {}):
            cur[k] = max(1, min(3650, int(data[k])))
    _write_json("retention.json", cur)
    return cur


@upkeep_every(3600, "retention")
def cleanup(now=None):
    """Deletes records older than their limit (Settings → Keep records). Returns what was removed."""
    r = retention()
    ms = lambda days: _now_ms() - days * 86400_000   # noqa: E731
    gone = {}
    care_schema()
    with CHATS.lock:
        for table, col, key in (("timeline", "ts", "timeline_days"), ("alerts", "ts", "alerts_days"),
                                ("worklog", "ts", "worklog_days")):
            try:
                gone[table] = CHATS.db.execute(f"DELETE FROM {table} WHERE {col}<?", (ms(r[key]),)).rowcount
            except sqlite3.Error:
                pass
        CHATS.db.commit()
    for folder, key in (("camera-snapshots", "snapshots_days"), ("briefings", "briefings_days")):
        d = _ext_path(folder)
        if os.path.isdir(d):
            n = 0
            for f in os.listdir(d):
                p = os.path.join(d, f)
                if os.path.getmtime(p) < time.time() - r[key] * 86400:
                    os.remove(p)
                    n += 1
            gone[folder] = n
    d = _ext_path("task-results")
    if os.path.isdir(d):
        files = sorted(os.listdir(d), key=lambda n: os.path.getmtime(os.path.join(d, n)))
        for f in files[:-r["task_results"]]:
            os.remove(os.path.join(d, f))
    return gone


def _care_routes(routes, cfg, chats):
    @routes.add("GET", "/private")
    def get_private(self, path, m):
        return self.send_json(200, {"private": private_chats()})

    @routes.add("POST", R(r"/chats/([\w-]{1,80})/private"))   # {"private": true}
    def post_private(self, path, m):
        d = json.loads(self.read_body(10_000) or b"{}")
        return self.send_json(200, set_chat_private(m.group(1), bool(d.get("private", True))))

    @routes.add("GET", "/retention")
    def get_retention(self, path, m):
        return self.send_json(200, retention())

    @routes.add("POST", "/retention")
    def post_retention(self, path, m):
        try:
            out = save_retention(json.loads(self.read_body(10_000) or b"{}"))
            cleanup()
            return self.send_json(200, out)
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/worklog")
    def get_worklog(self, path, m):
        care_schema()
        with CHATS.lock:
            rows = CHATS.db.execute("SELECT conv_id, project_id, ts, text FROM worklog ORDER BY ts DESC LIMIT 20").fetchall()
        return self.send_json(200, {"items": [{"conv_id": a, "project_id": b, "ts": c, "text": d} for a, b, c, d in rows]})


EXTRA_ROUTES.append(_care_routes)
