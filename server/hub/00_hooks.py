# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Extension hooks -----------------------------------------------------------------------------------------------
# Later parts plug into the hub by appending to these lists (or adding to these dicts) when they load, instead of
# editing the core. Everything a feature adds can be found by searching for its hook here. Each hook is called at
# run time, so a part may use names defined after this file.

# Start-up, health and checks
EXTRA_STARTUP = []         # fn(cfg), run once the hub is set up (not on a signpost left after a move)
EXTRA_ROUTES = []          # fn(routes, cfg, chats), adding web addresses (see 60_http.py)
EXTRA_SELF_TESTS = []      # fn(), run by --self-test after the built-in checks
DOCTOR_EXTRAS = []         # fn(add), adding health-check lines: add(name, "ok"|"warn"|"fail", detail, fix)
HEALTH_EXTRAS = []         # fn() -> dict merged into GET /health (game mode says whether it's busy there)

# Approvals and alerts
APPROVAL_CHECKS = []       # fn(tool name, args) -> True when this call must ask first (Home security devices)
APPROVAL_HANDLERS = {}     # tool name -> fn(args, approved), for requests nobody waits on (installs)
ALERT_HOLDERS = []         # fn(title, text, kind, conv_id, urgent) -> True to hold an alert for later (quiet hours, games)
NOTIFY_SENDERS = []        # fn(title, text, kind, urgent) -> push it to phones outside StellAI (ntfy, 0.46)

# Replies: who they're for, which tools, which model
REPLY_STARTERS = []        # fn(run), before each server reply (who is talking)
CONTEXT_EXTRAS = []        # fn(plan data) -> (stable text, per-message text) added to the instructions
PLAN_PROFILE = []          # fn(plan data) -> None, or {"allow": fn(name), "memory": (stable, turn), "no_project": bool}
TOOL_FILTERS = []          # fn(data, name) -> False hides a tool from this reply (profiles)
TOOL_GATES = []            # fn(data, conv_id, name, args) -> None, or (result, summary) used instead of running it
REPLY_URL_HOOKS = []       # fn(run) -> another model address for the quick lane, or "" (the small model while gaming)

# Voice, MCP, the morning briefing
TRANSCRIBE_EXTRAS = []     # fn(pcm, rate) -> dict added to /transcribe's answer (who spoke)
MCP_TOKEN_REFRESH = []     # fn(name, force) -> a fresh access token, or "" (OAuth sign-ins)
BRIEFING_EXTRA = {}        # briefing section id -> fn() returning its text (email)
CALENDAR_EXTRA = []        # fn() -> today's events [{title, start | all_day}] (CalDAV)


def tool_visible(data, name):
    for f in TOOL_FILTERS:
        try:
            if f(data or {}, name) is False:
                return False
        except Exception as e:   # noqa: BLE001 - a broken filter never hides everything
            log(f"tool filter failed ({e})")
    return True


def tool_gate(data, conv_id, name, args):
    for g in TOOL_GATES:
        r = g(data or {}, conv_id, name, args)
        if r is not None:
            return r
    return None


def json_body(handler, limit=100_000):
    """A request's JSON body (an empty object when there is none). Raises ValueError on bad JSON."""
    return json.loads(handler.read_body(limit) or b"{}")
FIRMWARE_FLASHED = []      # fn(sketch name, board, code) after a board was flashed (0.48)
EVENT_LISTENERS = []       # fn(kind, name, state, detail): things that happen (0.50): a device changes, a print ends…


EVENT_QUEUE = {"q": None, "thread": None, "lock": threading.Lock()}


def emit_event(kind, name, state="", detail=""):
    """Something happened (a device changed, a print finished, a service went down): tell whoever listens, on one
    background worker, so the part that noticed it never waits and a chatty sensor can't start a thread a second."""
    import queue as _queue
    with EVENT_QUEUE["lock"]:
        if EVENT_QUEUE["q"] is None:
            EVENT_QUEUE["q"] = _queue.Queue(maxsize=2000)

            def work():
                while True:
                    k, n, st, d = EVENT_QUEUE["q"].get()
                    for fn in list(EVENT_LISTENERS):
                        try:
                            fn(k, n, st, d)
                        except Exception as e:   # noqa: BLE001
                            log(f"event listener: {e}")
            EVENT_QUEUE["thread"] = threading.Thread(target=work, daemon=True, name="events")
            EVENT_QUEUE["thread"].start()
    try:
        EVENT_QUEUE["q"].put_nowait((kind, str(name or ""), str(state or ""), str(detail or "")))
    except Exception:   # noqa: BLE001 - a full queue drops the event rather than blocking a sensor
        pass
