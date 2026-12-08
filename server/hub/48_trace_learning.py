# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Learning from history: tips per mode, each one approved by the user -------------------------------------------
# Once a week (or Settings → Learning → Look now), Stella looks back over the last 30 days: thumbs down and their
# notes, corrections, and tools that failed, per mode. Where a mode keeps going wrong in the same way, the local model
# proposes up to three short tips for it. Each proposal goes into the approval inbox; approved tips ride along with
# that mode from then on (Settings → Learning lists them, and any can be deleted). Private chats are never read.
TRACE_DAYS = 30
TRACE_MIN_SIGNALS = 3
TIPS_MAX_PER_MODE = 6


def mode_tips():
    d = _read_json("mode-tips.json", {})
    return {k: [t for t in v if isinstance(t, dict)] for k, v in d.items() if isinstance(v, list)}


def _save_tips(d):
    _write_json("mode-tips.json", d)


def delete_tip(mode, tid):
    d = mode_tips()
    before = len(d.get(mode, []))
    d[mode] = [t for t in d.get(mode, []) if t.get("id") != tid]
    _save_tips(d)
    return len(d[mode]) != before


def trace_signals(days=TRACE_DAYS):
    """{mode: {"bad": n, "good": n, "notes": [...], "failures": {tool: [errors]}}} from recent history."""
    since = _now_ms() - days * 86400_000
    out = {}
    priv = set(private_chats())
    _learn_tables()
    with CHATS.lock:
        rows = CHATS.db.execute(
            "SELECT c.mode, r.rating, r.note, r.conv_id FROM ratings r JOIN conversations c ON c.id=r.conv_id "
            "WHERE r.created_at>?", (since,)).fetchall()
        corr = CHATS.db.execute("SELECT mode, note, conv_id FROM eval_cases WHERE kind='correction' AND created_at>?",
                                (since,)).fetchall()
        fails = CHATS.db.execute(
            "SELECT c.mode, t.title, t.detail, t.conv_id FROM timeline t JOIN conversations c ON c.id=t.conv_id "
            "WHERE t.kind='tool_failed' AND t.ts>?", (since,)).fetchall()
    for mode, rating, note, cid in rows:
        if cid in priv:
            continue
        o = out.setdefault(mode or "general", {"bad": 0, "good": 0, "notes": [], "failures": {}})
        if rating < 0:
            o["bad"] += 1
            if note:
                o["notes"].append("Thumbs down: " + note)
        elif rating > 0:
            o["good"] += 1
    for mode, note, cid in corr:
        if cid in priv:
            continue
        o = out.setdefault(mode or "general", {"bad": 0, "good": 0, "notes": [], "failures": {}})
        o["bad"] += 1
        o["notes"].append("Correction: " + (note or "")[:300])
    for mode, title, detail, cid in fails:
        if cid in priv:
            continue
        o = out.setdefault(mode or "general", {"bad": 0, "good": 0, "notes": [], "failures": {}})
        tool = title.split(":")[0].replace("✗", "").strip()[:40]
        o["failures"].setdefault(tool, []).append(detail[:200])
    return out


TIPS_PROMPT = ("You improve an AI assistant called {name}. Below is what went wrong in its {mode} mode lately "
               "(thumbs down with the user's notes, corrections, tools that failed). Write at most 3 short, concrete "
               "tips (one sentence each) that would have avoided these problems next time. Only tips the evidence "
               "supports; no generic advice; never anything that makes it less careful or less honest. JSON only.")
TIPS_SCHEMA = {"type": "object", "properties": {"tips": {"type": "array", "items": {"type": "string"}, "maxItems": 3}},
               "required": ["tips"]}


def propose_tips(name="Stella"):
    """Looks over recent history and puts tip proposals in the approval inbox. Returns how many modes got some."""
    if not feature_on("trace_learning"):
        return 0
    sig = trace_signals()
    made = 0
    for mode, o in sig.items():
        n = o["bad"] + sum(len(v) for v in o["failures"].values() if len(v) >= 2)
        if n < TRACE_MIN_SIGNALS:
            continue
        evidence = "\n".join(o["notes"][-15:])
        for tool, errs in o["failures"].items():
            if len(errs) >= 2:
                evidence += f"\nTool {tool} failed {len(errs)} times, e.g.: " + " | ".join(errs[:3])
        known = "\n".join(t["text"] for t in mode_tips().get(mode, []))
        try:
            raw = _model_once(LLAMA_URL, [
                {"role": "system", "content": TIPS_PROMPT.replace("{name}", name).replace("{mode}", mode)},
                {"role": "user", "content": evidence + (f"\n\nTips it already has:\n{known}" if known else "")}],
                400, schema=TIPS_SCHEMA, timeout=240)
            tips = [" ".join(str(t).split())[:240] for t in json.loads(re.search(r"\{[\s\S]*\}", raw).group(0))["tips"]
                    if str(t).strip()][:3]
        except (ValueError, KeyError, AttributeError, TypeError, urllib.error.URLError, OSError) as e:
            log(f"learning: no tips for {mode} ({e})")
            continue
        tips = [t for t in tips if t not in known]
        if not tips:
            continue
        approval_request("learning", f"New tips for {mode} mode",
                         "From the last 30 days (" + f"{o['bad']} thumbs down or corrections" +
                         (f", failing tools: {', '.join(k for k, v in o['failures'].items() if len(v) >= 2)}" if
                          any(len(v) >= 2 for v in o["failures"].values()) else "") + "):\n" +
                         "\n".join("- " + t for t in tips), tool="mode_tips", args={"mode": mode, "tips": tips},
                         risk="normal", wait=14 * 86400)
        made += 1
    return made


def _tips_decided(args, ok):
    if not ok:
        return
    d = mode_tips()
    items = d.setdefault(str(args.get("mode") or "general"), [])
    for t in args.get("tips") or []:
        items.append({"id": uuid.uuid4().hex[:8], "text": str(t)[:240], "at": _now_ms()})
    d[args["mode"]] = items[-TIPS_MAX_PER_MODE:]
    _save_tips(d)
    timeline_add("learning", f"Learned tips for {args['mode']} mode", "; ".join(args.get("tips") or [])[:300])


APPROVAL_HANDLERS["mode_tips"] = _tips_decided


@upkeep_every(3600, "trace-learning")
def _trace_tick(now):
    last = _read_json("mode-tips-run.json", {}).get("at", 0)
    if now - last / 1000 < 7 * 86400 or not server_idle(600) or not _llama_up():
        return
    _write_json("mode-tips-run.json", {"at": _now_ms()})
    propose_tips()


def _context_tips(data):
    tips = mode_tips().get(str(data.get("mode") or "general") or "general", [])
    if not tips or not feature_on("trace_learning"):
        return "", ""
    return "## Learned for this mode (the user approved these)\n" + "\n".join("- " + t["text"] for t in tips), ""


CONTEXT_EXTRAS.append(_context_tips)


def _learning_routes(routes, cfg, chats):
    @routes.add("GET", "/learning/tips")
    def get_tips(self, path, m):
        return self.send_json(200, {"tips": mode_tips(), "signals": {k: {"bad": v["bad"], "good": v["good"]} for k, v
                                                                     in trace_signals().items()}})

    @routes.add("POST", "/learning/tips/propose")
    def post_tips_propose(self, path, m):
        return self.send_json(200, {"proposals": propose_tips()})

    @routes.add("DELETE", R(r"/learning/tips/([\w-]{1,40})/([0-9a-f]{8})"))
    def delete_tip_route(self, path, m):
        return self.send_json(200, {"ok": delete_tip(m.group(1), m.group(2))})


EXTRA_ROUTES.append(_learning_routes)
