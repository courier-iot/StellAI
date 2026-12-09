# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Problems page and the monthly "what's outdated" check (0.43) -------------------------------------------------
# Problems: one list of what went wrong and when, so it's seen before it's felt: crashes the phone app reports (it
# saves them and sends them on its next start), tools that failed, health-check warnings as they appear and clear,
# failed backups and off-site copies, failed database steps. Settings → Problems (web chat); "Copy for a bug report"
# puts the list (keys removed) into a Programmer chat like Report a problem does.
#
# What's outdated: once a month (or on request) the server compares what it runs with what's out: llama.cpp and
# whisper.cpp (GitHub releases), StellAI itself, and the Python packages in its own environment. It changes nothing;
# the result is a list with what each update would bring, and one alert when something is behind.

PROBLEMS = {"tables": False, "doctor_seen": {}}
PROBLEMS_KEEP = 500


def _problem_tables():
    if PROBLEMS["tables"]:
        return
    with CHATS.lock:
        CHATS.db.execute("CREATE TABLE IF NOT EXISTS problems(id TEXT PRIMARY KEY, at INTEGER, source TEXT, title TEXT, "
                         "detail TEXT, count INTEGER DEFAULT 1, cleared INTEGER DEFAULT 0)")
        CHATS.db.commit()
    PROBLEMS["tables"] = True


def problem_note(source, title, detail="", cleared=False):
    """Records a problem; the same one again within a day counts up instead of filling the list."""
    if not EXT["ready"]:
        return ""
    try:
        _problem_tables()
        detail = redact_secrets(str(detail or ""))[:2000]
        now = _now_ms()
        with CHATS.lock:
            row = CHATS.db.execute("SELECT id FROM problems WHERE source=? AND title=? AND cleared=0 AND at>?",
                                   (source, title[:200], now - 86400_000)).fetchone()
            if cleared:
                CHATS.db.execute("UPDATE problems SET cleared=1 WHERE source=? AND title=? AND cleared=0",
                                 (source, title[:200]))
                CHATS.db.commit()
                return ""
            if row:
                CHATS.db.execute("UPDATE problems SET count=count+1, at=?, detail=? WHERE id=?", (now, detail, row[0]))
                pid = row[0]
            else:
                pid = uuid.uuid4().hex[:10]
                CHATS.db.execute("INSERT INTO problems VALUES(?,?,?,?,?,1,0)", (pid, now, source, title[:200], detail))
            CHATS.db.execute("DELETE FROM problems WHERE id NOT IN (SELECT id FROM problems ORDER BY at DESC LIMIT ?)",
                             (PROBLEMS_KEEP,))
            CHATS.db.commit()
        return pid
    except sqlite3.Error as e:
        log(f"problems: {e}")
        return ""


def redact_secrets(text):
    """Keys and tokens out of anything that may be shared (the same idea as Report a problem)."""
    text = re.sub(r"(?i)(bearer\s+|api[_-]?key[\"'=:\s]+|token[\"'=:\s]+|password[\"'=:\s]+)[\w\-.~+/=]{6,}",
                  r"\1[removed]", text)
    text = re.sub(r"\b(sk-[\w-]{10,}|gh[pousr]_[\w]{20,}|github_pat_[\w]{20,})", "[removed]", text)
    if API_KEY:
        text = text.replace(API_KEY, "[removed]")
    return text


def problems_list(days=30, include_cleared=False):
    _problem_tables()
    since = _now_ms() - days * 86400_000
    with CHATS.lock:
        rows = CHATS.db.execute("SELECT id, at, source, title, detail, count, cleared FROM problems WHERE at>? " +
                                ("" if include_cleared else "AND cleared=0 ") + "ORDER BY at DESC LIMIT 300",
                                (since,)).fetchall()
        fails = CHATS.db.execute("SELECT ts, title, detail FROM timeline WHERE kind='tool_failed' AND ts>? "
                                 "ORDER BY ts DESC LIMIT 100", (since,)).fetchall() \
            if CHATS.db.execute("SELECT name FROM sqlite_master WHERE name='timeline'").fetchone() else []
    out = [{"id": r[0], "at": r[1], "source": r[2], "title": r[3], "detail": r[4], "count": r[5],
            "cleared": bool(r[6])} for r in rows]
    out += [{"id": "", "at": f[0], "source": "tool", "title": f[1], "detail": f[2], "count": 1, "cleared": False}
            for f in fails]
    out.sort(key=lambda p: -p["at"])
    by_day = {}
    for p in out:
        day = time.strftime("%Y-%m-%d", time.localtime(p["at"] / 1000))
        by_day[day] = by_day.get(day, 0) + p["count"]
    return {"problems": out[:300], "by_day": by_day, "days": days}


@upkeep_every(6 * 3600, "doctor-problems")
def _doctor_tick(now):
    """Health-check warnings and failures become problems when they appear, and are cleared when they go."""
    try:
        checks = run_doctor()["checks"]
    except Exception as e:   # noqa: BLE001
        problem_note("doctor", "The health check couldn't run", str(e))
        return
    seen = PROBLEMS["doctor_seen"]
    now_bad = {}
    for c in checks:
        if c.get("state") in ("warn", "fail"):
            now_bad[c["name"]] = c
            if c["name"] not in seen:
                problem_note("doctor", f"{c['name']}: {c['state']}", f"{c.get('detail', '')} — {c.get('fix', '')}")
    for name in set(seen) - set(now_bad):
        problem_note("doctor", f"{name}: {seen[name].get('state')}", cleared=True)
    PROBLEMS["doctor_seen"] = now_bad


# ---- what's outdated ------------------------------------------------------------------------------------------------
OUTDATED_EVERY_MS = 30 * 86400_000


def _gh_latest(repo):
    info = json.loads(_fetch(f"{API_BASE}/repos/{repo}/releases/latest", timeout=30))
    return str(info.get("tag_name") or ""), str(info.get("html_url") or ""), str(info.get("published_at") or "")[:10]


def _llama_build_number():
    """llama.cpp's build number of the running server (b1234 tags), from /props or the binary."""
    try:
        v = _llama("/props", timeout=5).get("build_info") or ""
        m = re.search(r"b?(\d{4,6})", str(v))
        if m:
            return int(m.group(1))
    except (urllib.error.URLError, OSError, ValueError):
        pass
    d = _llm_dir()
    exe = os.path.join(d, "llama.cpp", "build", "bin", "llama-server") if d else ""
    if exe and os.path.isfile(exe):
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20)
            m = re.search(r"version:\s*(\d+)", out.stdout + out.stderr)
            if m:
                return int(m.group(1))
        except (OSError, subprocess.SubprocessError):
            pass
    return 0


def check_outdated():
    """-> {"at", "items": [{name, have, latest, behind (bool), note, url}], "errors": [...]}. Changes nothing."""
    items, errors = [], []
    try:
        tag, url, when = _gh_latest("ggml-org/llama.cpp")
        latest = int(re.sub(r"\D", "", tag) or 0)
        have = _llama_build_number()
        items.append({"name": "llama.cpp (her model server)", "have": f"b{have}" if have else "unknown",
                      "latest": tag, "behind": bool(have and latest - have >= 200), "url": url,
                      "note": f"{latest - have} builds behind (released {when}); StellAI window → Update engine"
                      if have and latest > have else "up to date"})
    except Exception as e:   # noqa: BLE001
        errors.append(f"llama.cpp: {e}")
    try:
        tag, url, when = _gh_latest("ggml-org/whisper.cpp")
        items.append({"name": "whisper.cpp (speech recognition)", "have": "", "latest": tag, "behind": False,
                      "url": url, "note": f"newest release {tag} ({when}); updated with the engine"})
    except Exception as e:   # noqa: BLE001
        errors.append(f"whisper.cpp: {e}")
    if UPDATER.get("release"):
        items.append({"name": "StellAI", "have": UPDATER.get("last_result", ""), "latest": UPDATER["release"],
                      "behind": False, "url": "", "note": "updates itself"})
    if not getattr(sys, "frozen", False) and sys.prefix != sys.base_prefix:     # its own Python environment
        try:
            out = subprocess.run([sys.executable, "-m", "pip", "list", "--outdated", "--format", "json"],
                                 capture_output=True, text=True, timeout=300)
            pk = json.loads(out.stdout or "[]")
            if pk:
                items.append({"name": "Python packages", "have": f"{len(pk)} outdated", "latest": "",
                              "behind": len(pk) >= 5, "url": "",
                              "note": ", ".join(f"{p['name']} {p['version']}→{p['latest_version']}" for p in pk[:12])})
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            errors.append(f"python packages: {e}")
    res = {"at": _now_ms(), "items": items, "errors": errors}
    _write_json("outdated.json", res)
    behind = [i["name"] for i in items if i["behind"]]
    if behind:
        alert_add("Some parts are behind", ", ".join(behind) + " (Settings → Problems → What's outdated)", "outdated")
    return res


@upkeep_every(6 * 3600, "outdated-check")
def _outdated_tick(now):
    if not feature_on("problems"):
        return
    last = _read_json("outdated.json", {})
    if _now_ms() - int(last.get("at") or 0) > OUTDATED_EVERY_MS:
        check_outdated()


def _problems_routes(routes, cfg, chats):
    @routes.add("GET", "/problems")
    def get_problems(self, path, m):
        q = parse_qs(urlparse(self.path).query)
        return self.send_json(200, problems_list(int((q.get("days") or ["30"])[0]),
                                                 (q.get("all") or ["0"])[0] == "1"))

    @routes.add("POST", "/problems/crash")   # the phone app's saved crash, sent on its next start
    def post_crash(self, path, m):
        try:
            b = json_body(self, 100_000)
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        title = f"App crash: {str(b.get('error') or 'unknown')[:120]}"
        detail = f"version {b.get('version', '?')} on {b.get('device', '?')}, Android {b.get('android', '?')}\n" + \
                 str(b.get('stack') or '')[:6000]
        return self.send_json(200, {"id": problem_note("app", title, detail)})

    @routes.add("POST", R(r"/problems/([0-9a-f]{10})/clear"))
    def post_problem_clear(self, path, m):
        _problem_tables()
        with CHATS.lock:
            CHATS.db.execute("UPDATE problems SET cleared=1 WHERE id=?", (m.group(1),))
            CHATS.db.commit()
        return self.send_json(200, {"ok": True})

    @routes.add("GET", "/outdated")
    def get_outdated(self, path, m):
        return self.send_json(200, _read_json("outdated.json", {}))

    @routes.add("POST", "/outdated/check")
    def post_outdated(self, path, m):
        return self.send_json(200, check_outdated())


EXTRA_ROUTES.append(_problems_routes)
