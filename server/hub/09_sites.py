# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Sites she visits (0.58): one gate for every web page she reads -----------------------------------------------
# fetch_page, browse_page, the crew's scouts and website monitors all go through site_check() before connecting
# (private addresses stay blocked as before). Settings → Sites she visits:
#   · Open (the default): any public site; each visit is logged.
#   · Ask: a site she hasn't been allowed yet goes to the approval inbox (phones too). Yes adds it to the list.
#   · List only: only the sites on your list; anything else is refused.
# Sites on the blocked list are always refused. A listed domain covers its subdomains (example.com → docs.example.com).
# Web search itself (DuckDuckGo, or your SearXNG) isn't gated: it only returns links, and opening one is a visit.
# The browser checks the page you open; the pictures and scripts that page loads aren't checked one by one.
SITES_MODES = ("open", "ask", "list")
SITES_LOG_MAX = 300
SITES_ASK_WAIT = 300          # seconds a chat waits for your answer before she's told no
SITES = {"lock": threading.Lock(), "log": [], "pending": {}}


def _host_clean(host):
    h = str(host or "").strip().lower().rstrip(".")
    if "://" in h:
        h = urlparse(h).hostname or ""
    h = h.split("/")[0].split(":")[0]
    if h.startswith("www."):
        h = h[4:]
    if not h or len(h) > 253 or not re.fullmatch(r"[a-z0-9.-]+", h) or ".." in h:
        raise ValueError(f"'{host}' isn't a site name like example.com")
    return h


def _host_matches(host, listed):
    host = host[4:] if host.startswith("www.") else host
    return any(host == d or host.endswith("." + d) for d in listed)


def sites_settings():
    d = _read_json("sites.json", {})
    clean = lambda items: sorted({h for h in (_safe_host(x) for x in items or []) if h})   # noqa: E731
    return {"mode": d.get("mode") if d.get("mode") in SITES_MODES else "open",
            "allow": clean(d.get("allow")), "block": clean(d.get("block"))}


def _safe_host(x):
    try:
        return _host_clean(x)
    except ValueError:
        return ""


def save_sites(data):
    cur = sites_settings()
    if "mode" in data:
        if data["mode"] not in SITES_MODES:
            raise ValueError("the mode is open, ask or list")
        cur["mode"] = data["mode"]
    for k in ("allow", "block"):
        if k in data:
            if not isinstance(data[k], list) or len(data[k]) > 2000:
                raise ValueError(f"{k} is a list of up to 2000 site names")
            cur[k] = sorted({_host_clean(x) for x in data[k] if str(x).strip()})
    _write_json("sites.json", cur)
    return sites_payload()


def _sites_add(kind, host):
    cur = sites_settings()
    if host not in cur[kind]:
        cur[kind] = sorted(set(cur[kind]) | {host})
        other = "block" if kind == "allow" else "allow"
        cur[other] = [h for h in cur[other] if h != host]
        _write_json("sites.json", cur)


def _sites_log(host, tool, outcome):
    with SITES["lock"]:
        SITES["log"] = (SITES["log"] + [{"at": _now_ms(), "host": host, "tool": tool, "outcome": outcome}])[-SITES_LOG_MAX:]


def sites_payload():
    with SITES["lock"]:
        log_rows = list(reversed(SITES["log"][-100:]))
    return {**sites_settings(), "log": log_rows, "modes": list(SITES_MODES)}


def _site_allow_handler(args, approved):
    host = _safe_host(args.get("host"))
    if host and approved:
        _sites_add("allow", host)


APPROVAL_HANDLERS["site_allow"] = _site_allow_handler


def site_check(url, tool="fetch_page", wait=SITES_ASK_WAIT):
    """Raises ValueError when she may not open this address now. wait=0: ask, but don't wait (background work)."""
    host = _safe_host(urlparse(str(url)).hostname or "")
    if not host:
        raise ValueError("that address has no site name")
    s = sites_settings()
    if _host_matches(host, s["block"]):
        _sites_log(host, tool, "blocked")
        raise ValueError(f"{host} is on your blocked sites list (Settings → Sites she visits)")
    if s["mode"] == "open" or _host_matches(host, s["allow"]):
        _sites_log(host, tool, "allowed")
        return host
    if s["mode"] == "list":
        _sites_log(host, tool, "not on the list")
        raise ValueError(f"{host} isn't on your allowed sites list, so she can't open it "
                         "(add it in Settings → Sites she visits)")
    # ask: one request per site at a time
    with SITES["lock"]:
        aid = SITES["pending"].get(host)
    if not aid or aid not in INBOX["waiting"]:
        aid = approval_request("site", f"Let her visit {host}?", f"She wants to open {str(url)[:300]}",
                               tool="site_allow", args={"host": host}, wait=max(wait, SITES_ASK_WAIT))
        with SITES["lock"]:
            SITES["pending"][host] = aid
    if wait <= 0:
        _sites_log(host, tool, "asked")
        raise ValueError(f"{host} needs your OK first; it's in your approval inbox")
    ok = approval_wait(aid, wait)
    with SITES["lock"]:
        SITES["pending"].pop(host, None)
    if ok:
        _sites_add("allow", host)
        _sites_log(host, tool, "allowed by you")
        return host
    _sites_log(host, tool, "declined" if ok is False else "no answer")
    raise ValueError(f"you didn't allow {host}" + ("" if ok is False else " (no answer in time)"))


def _sites_routes(routes, cfg, chats):
    @routes.add("GET", "/sites")
    def get_sites(self, path, m):
        return self.send_json(200, sites_payload())

    @routes.add("POST", "/sites")   # {mode, allow, block}
    def post_sites(self, path, m):
        try:
            return self.send_json(200, save_sites(json_body(self, 200_000)))
        except (ValueError, TypeError, AttributeError) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_sites_routes)
