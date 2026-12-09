# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Self-hosted services, second burst (0.47): the shared parts, Uptime Kuma, Kiwix, Paperless-ngx, Forgejo/Gitea ---
# Every service here is set up the same way: Settings → Integrations shows a card for each (from SERVICES), the
# address and keys are tested before they're saved, secrets are stored encrypted (services-secrets.json) and never
# shown again, and each has a feature switch. Stella only gets a service's tool once it's set up.

SERVICES = {}           # id -> {label, about, fields: [{name, label, secret, placeholder}], test: fn(conf), feature}
SECRET_FILES.add("services-secrets.json")


def service(sid, label, about, fields, test, doc=""):
    SERVICES[sid] = {"label": label, "about": about, "fields": fields, "test": test, "doc": doc}
    FEATURES_DEFAULT.setdefault(sid, True)
    FEATURE_LABELS.setdefault(sid, label)


def svc_conf(sid):
    """The service's settings with its secrets ({} when it isn't set up)."""
    plain = _read_json("services.json", {}).get(sid) or {}
    secret = _read_json("services-secrets.json", {}).get(sid) or {}
    return {**plain, **secret} if plain else {}


def svc_ready(sid):
    return feature_on(sid) and bool(svc_conf(sid))


def svc_need(sid):
    c = svc_conf(sid)
    if not c:
        raise RuntimeError(f"{SERVICES[sid]['label']} isn't set up (web chat → Settings → Integrations)")
    if not feature_on(sid):
        raise RuntimeError(f"{SERVICES[sid]['label']} is switched off (Settings → Features)")
    return c


def svc_save(sid, values):
    """Tests the values, then saves them (secrets apart, encrypted). Returns the test's answer."""
    s = SERVICES[sid]
    old = svc_conf(sid)
    conf = {}
    for f in s["fields"]:
        v = str(values.get(f["name"]) if values.get(f["name"]) is not None else "").strip()
        if not v and f.get("secret"):
            v = old.get(f["name"], "")             # a secret left empty keeps the saved one
        if f["name"] == "url" and v:
            v = v.rstrip("/")
            if not re.match(r"https?://", v):
                raise ValueError(f"{s['label']}'s address starts with http:// or https://")
        if not v and not f.get("optional"):
            raise ValueError(f"{f['label']} is needed")
        conf[f["name"]] = v
    answer = s["test"](conf) or {}
    plain = _read_json("services.json", {})
    secret = _read_json("services-secrets.json", {})
    plain[sid] = {f["name"]: conf[f["name"]] for f in s["fields"] if not f.get("secret")}
    plain[sid]["_saved"] = _now_ms()
    secret[sid] = {f["name"]: conf[f["name"]] for f in s["fields"] if f.get("secret")}
    _write_json("services.json", plain)
    _write_json("services-secrets.json", secret, private=True)
    timeline_add("settings", f"Connected {s['label']}", "")
    return answer


def svc_forget(sid):
    for name in ("services.json", "services-secrets.json"):
        d = _read_json(name, {})
        d.pop(sid, None)
        _write_json(name, d, private=name.endswith("secrets.json"))


def svc_http(method, url, headers=None, body=None, raw=False, timeout=30, form=None, auth=None):
    """One HTTP call to a service; JSON in and out unless raw. Errors come back as plain sentences."""
    data = None
    h = {"User-Agent": "StellAI", "Accept": "application/json", **(headers or {})}
    if form is not None:
        data, ctype = form
        h["Content-Type"] = ctype
    elif body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if auth:
        h["Authorization"] = "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = r.read(50_000_000)
            if raw:
                return out, r.headers.get("Content-Type", "")
            return json.loads(out or b"null") if out.strip()[:1] in (b"{", b"[") else out.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError(f"{urlparse(url).netloc} refused the key or password ({e.code})")
        detail = e.read(300).decode("utf-8", "replace")
        raise RuntimeError(f"{urlparse(url).netloc} said {e.code} {detail[:160]}")
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"can't reach {urlparse(url).netloc} ({getattr(e, 'reason', e)})")


def multipart(fields, files):
    """(body, content type) for a form with files: files = [(field, filename, bytes, mime)]."""
    b = "stellai" + uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for field, fname, data, mime in files:
        out.write(f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{fname}"\r\n'
                  f"Content-Type: {mime}\r\n\r\n".encode())
        out.write(data)
        out.write(b"\r\n")
    out.write(f"--{b}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={b}"


def _svc_html_text(html, limit=12000):
    html = re.sub(r"(?is)<(script|style|nav|header|footer)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<(br|/p|/h[1-6]|/li|/tr|/div)\b[^>]*>", "\n", html)
    text = re.sub(r"<[^>]+>", " ", html)
    import html as _h
    text = _h.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()[:limit]


def _svc_filter(sid, *tools):
    TOOL_FILTERS.append(lambda data, name: svc_ready(sid) if name in tools else True)


def _svc_doctor(add):
    for sid, s in SERVICES.items():
        if not svc_ready(sid):
            continue
        try:
            s["test"](svc_conf(sid))
            add(s["label"], "ok", "Reachable")
        except Exception as e:   # noqa: BLE001
            add(s["label"], "warn", f"Can't reach it: {str(e)[:160]}", "Check Settings → Integrations.")


DOCTOR_EXTRAS.append(_svc_doctor)


def _services_routes(routes, cfg, chats):
    @routes.add("GET", "/integrations")
    def get_integrations(self, path, m):
        plain = _read_json("services.json", {})
        secret = _read_json("services-secrets.json", {})
        out = []
        for sid, s in SERVICES.items():
            vals = plain.get(sid) or {}
            out.append({"id": sid, "label": s["label"], "about": s["about"], "doc": s["doc"],
                        "configured": bool(vals), "on": feature_on(sid),
                        "fields": [{**{k: v for k, v in f.items()}, "value": "" if f.get("secret") else vals.get(f["name"], ""),
                                    "saved": bool((secret.get(sid) or {}).get(f["name"])) if f.get("secret") else None}
                                   for f in s["fields"]]})
        return self.send_json(200, {"services": out})

    @routes.add("POST", R(r"/integrations/([a-z_]{2,20})"))   # {field: value, …} or {"forget": true}
    def post_integration(self, path, m):
        sid = m.group(1)
        if sid not in SERVICES:
            return self.send_json(404, {"error": "no such integration"})
        d = json_body(self)
        if d.get("forget"):
            svc_forget(sid)
            return self.send_json(200, {"ok": True})
        try:
            answer = svc_save(sid, d)
        except (ValueError, RuntimeError) as e:
            return self.send_json(400, {"error": str(e)[:300]})
        return self.send_json(200, {"ok": True, **(answer if isinstance(answer, dict) else {})})


EXTRA_ROUTES.append(_services_routes)


# ---- Uptime Kuma: your services' up/down ---------------------------------------------------------------------------
KUMA = {"last": {}, "lock": threading.Lock()}
KUMA_STATES = {"1": "up", "0": "down", "2": "pending", "3": "maintenance"}


def kuma_monitors(conf=None):
    c = conf or svc_need("uptime_kuma")
    text = svc_http("GET", c["url"] + "/metrics", auth=("", c["key"]), headers={"Accept": "text/plain"})
    mons = {}
    for line in str(text).splitlines():
        m = re.match(r'(monitor_status|monitor_response_time)\{(.*)\}\s+([-\d.e+]+)', line)
        if not m:
            continue
        labels = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', m.group(2)))
        name = labels.get("monitor_name", "?")
        mon = mons.setdefault(name, {"name": name, "type": labels.get("monitor_type", ""),
                                     "url": labels.get("monitor_url") if labels.get("monitor_url") not in ("null", "https://") else ""})
        if m.group(1) == "monitor_status":
            mon["state"] = KUMA_STATES.get(m.group(3).split(".")[0], m.group(3))
        else:
            mon["ms"] = round(float(m.group(3)))
    return sorted(mons.values(), key=lambda x: (x.get("state") != "down", x["name"].lower()))


service("uptime_kuma", "Uptime Kuma", "Stella knows which of your services are up or down, and tells you (and your "
        "phone, with ntfy) when one goes down or comes back.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:3001"},
         {"name": "key", "label": "API key (Settings → API Keys)", "secret": True}],
        lambda c: {"monitors": len(kuma_monitors(c))}, "docs/integrations.md#uptime-kuma")


@upkeep_every(60, "uptime kuma")
def _kuma_watch(now):
    if not svc_ready("uptime_kuma"):
        return
    try:
        mons = kuma_monitors()
    except Exception as e:   # noqa: BLE001
        log(f"uptime kuma: {e}")
        return
    with KUMA["lock"]:
        first = not KUMA["last"]
        for mon in mons:
            was = KUMA["last"].get(mon["name"])
            KUMA["last"][mon["name"]] = mon.get("state")
            if first or was == mon.get("state"):
                continue
            if mon.get("state") == "down":
                alert_add(f"{mon['name']} is down", mon.get("url") or "Uptime Kuma says it's not answering.",
                          kind="monitor", urgent=True)
            elif mon.get("state") == "up" and was == "down":
                alert_add(f"{mon['name']} is back up", "", kind="monitor")


def tool_uptime(args):
    mons = kuma_monitors()
    down = [m["name"] for m in mons if m.get("state") == "down"]
    return {"monitors": mons, "down": down}, (f"{len(down)} down: " + ", ".join(down)) if down else "Everything is up"


_svc_filter("uptime_kuma", "uptime")
SERVER_TOOLS["uptime"] = (tool_uptime, _fn(
    "uptime", "Which of the user's services and websites are up or down right now, with response times (Uptime Kuma).",
    {}, []))
TOOL_GROUPS["uptime"] = ["uptime"]
TOOL_TRIGGERS["uptime"] = re.compile(r"\b(up|down|offline|online|outage|uptime|kuma|monitor(s|ing)?|status of|"
                                     r"is \w+ (working|running))\b", re.I)


# ---- Kiwix: Wikipedia and manuals offline ------------------------------------------------------------------------------
def kiwix_books(conf=None):
    c = conf or svc_need("kiwix")
    feed = str(svc_http("GET", c["url"] + "/catalog/v2/entries?count=200", headers={"Accept": "application/atom+xml"}))
    books = []
    for e in re.findall(r"(?s)<entry>(.*?)</entry>", feed):
        name = (re.search(r"<name>([^<]+)</name>", e) or re.search(r'href="/content/([^/"]+)', e))
        title = re.search(r"<title>([^<]+)</title>", e)
        if name:
            books.append({"name": name.group(1), "title": title.group(1) if title else name.group(1)})
    return books


def kiwix_search(query, book="", conf=None):
    c = conf or svc_need("kiwix")
    books = [book] if book else [b["name"] for b in kiwix_books(c)[:6]]
    out = []
    for b in books:
        q = urllib.parse.urlencode({"pattern": query, "books.name": b, "format": "xml", "pageLength": 8})
        try:
            rss = str(svc_http("GET", f"{c['url']}/search?{q}", headers={"Accept": "application/rss+xml"}))
        except RuntimeError:
            q = urllib.parse.urlencode({"pattern": query, "content": b, "format": "xml", "pageLength": 8})
            rss = str(svc_http("GET", f"{c['url']}/search?{q}", headers={"Accept": "application/rss+xml"}))
        for it in re.findall(r"(?s)<item>(.*?)</item>", rss)[:8]:
            title = re.search(r"<title>([^<]*)</title>", it)
            link = re.search(r"<link>([^<]*)</link>", it)
            desc = re.search(r"(?s)<description>(.*?)</description>", it)
            if title and link:
                import html as _h
                out.append({"title": _h.unescape(title.group(1)), "book": b, "path": link.group(1),
                            "snippet": _svc_html_text(_h.unescape(desc.group(1)), 300) if desc else ""})
    return out


def tool_offline_library(args):
    action = str(args.get("action") or "search").lower()
    c = svc_need("kiwix")
    if action == "books":
        return {"books": kiwix_books(c)}, "Listed the offline books"
    if action == "search":
        q = str(args.get("query") or "").strip()
        if not q:
            raise ValueError("search for what?")
        r = kiwix_search(q, args.get("book") or "", c)
        return {"results": r}, f"Found {len(r)} offline article(s)"
    if action == "read":
        path = str(args.get("path") or "")
        if not path.startswith("/content/") or ".." in path:
            raise ValueError("path: one from the search results (/content/…)")
        html = str(svc_http("GET", c["url"] + urllib.parse.quote(path, safe="/:?=&%"), headers={"Accept": "text/html"}))
        return {"text": _svc_html_text(html, int(args.get("max_chars") or 12000))}, "Read the offline article"
    raise ValueError("action: search, read, books")


service("kiwix", "Kiwix (offline Wikipedia)", "Stella reads Wikipedia, Wiktionary, manuals and anything else you "
        "have as Kiwix ZIM files, without the internet (from your kiwix-serve).",
        [{"name": "url", "label": "kiwix-serve address", "placeholder": "http://192.168.1.10:8888"}],
        lambda c: {"books": len(kiwix_books(c))}, "docs/integrations.md#kiwix")
_svc_filter("kiwix", "offline_library")
SERVER_TOOLS["offline_library"] = (tool_offline_library, _fn(
    "offline_library", "The user's offline library (Kiwix: Wikipedia, manuals, Stack Exchange… without the internet). "
                       "action=search (query, optional book), read (path from a result), books. Use it when the web "
                       "isn't reachable, or when the user asks for it.",
    {"action": _p("search | read | books"), "query": _p("For search"), "book": _p("Only this book (optional)"),
     "path": _p("For read: the result's path"), "max_chars": _p("For read: how much text", "integer")},
    ["action"]))
OUTSIDE_TOOLS.add("offline_library")
TOOL_GROUPS["offline_library"] = ["offline_library"]
TOOL_TRIGGERS["offline_library"] = re.compile(r"\b(wikipedia|wiki|kiwix|offline|encyclopedia|look (it )?up|what is|"
                                              r"who (was|is)|history of)\b", re.I)


# ---- Paperless-ngx: your scanned documents ------------------------------------------------------------------------------
def paperless(c, method, path, **kw):
    return svc_http(method, c["url"] + "/api" + path, headers={"Authorization": "Token " + c["token"],
                                                               "Accept": "application/json; version=5", **kw.pop("headers", {})}, **kw)


def tool_paperless(args):
    c = svc_need("paperless")
    action = str(args.get("action") or "search").lower()
    if action == "search":
        q = urllib.parse.urlencode({"query": str(args.get("query") or ""), "page_size": 10})
        r = paperless(c, "GET", f"/documents/?{q}") or {}
        docs = [{"id": d.get("id"), "title": d.get("title"), "created": str(d.get("created") or "")[:10],
                 "match": _svc_html_text(str((d.get("__search_hit__") or {}).get("highlights") or ""), 200)}
                for d in r.get("results", [])]
        return {"count": r.get("count", len(docs)), "documents": docs}, f"Found {len(docs)} document(s)"
    if action == "read":
        d = paperless(c, "GET", f"/documents/{int(args.get('id'))}/") or {}
        return {"id": d.get("id"), "title": d.get("title"), "created": str(d.get("created") or "")[:10],
                "text": str(d.get("content") or "")[:int(args.get("max_chars") or 12000)]}, f"Read “{d.get('title')}”"
    if action == "show":
        did = int(args.get("id"))
        show, room = show_on_screen({"what": "image", "image": f"/paperless/{did}.png", "title": args.get("title") or "",
                                     "room": args.get("room") or ""})
        return {"showing": did}, "Showing the document"
    if action == "upload":
        ref = str(args.get("image") or "")
        m = re.fullmatch(r"(?:image:)?([0-9a-f]{16})", ref)
        if not m or not IMAGE_DIR or not os.path.exists(os.path.join(IMAGE_DIR, m.group(1) + ".jpg")):
            raise ValueError("which photo? image:<id> from this chat")
        data = open(os.path.join(IMAGE_DIR, m.group(1) + ".jpg"), "rb").read()
        title = " ".join(str(args.get("title") or "Photo from Stella").split())[:120]
        task = paperless(c, "POST", "/documents/post_document/",
                         form=multipart({"title": title}, [("document", m.group(1) + ".jpg", data, "image/jpeg")]))
        return {"queued": True, "task": task}, f"Sent “{title}” to Paperless"
    raise ValueError("action: search, read, show, upload")


service("paperless", "Paperless-ngx", "Stella searches and reads your scanned letters, bills, manuals and receipts, "
        "and can file a photo from the chat into Paperless.",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:8000"},
         {"name": "token", "label": "API token (Paperless → your profile → API Auth Token)", "secret": True}],
        lambda c: {"documents": (paperless(c, "GET", "/documents/?page_size=1") or {}).get("count", 0)},
        "docs/integrations.md#paperless-ngx")
_svc_filter("paperless", "paperless")
TOOL_GATES.append(lambda data, conv_id, name, args: (
    {"ok": False, "error": "Your documents are the owner's."}, "✗ Documents are the owner's")
    if name == "paperless" and "profile_of" in globals() and profile_of(data)["role"] != "owner" else None)
SERVER_TOOLS["paperless"] = (tool_paperless, _fn(
    "paperless", "The user's scanned documents (Paperless-ngx): action=search (query: words in the text, e.g. 'furnace "
                 "warranty'), read (id: the document's text), show (id: on the TV/projector, room), upload (image=image:<id> "
                 "from this chat, title: files it into Paperless).",
    {"action": _p("search | read | show | upload"), "query": _p("For search"), "id": _p("For read/show", "integer"),
     "image": _p("For upload: image:<id>"), "title": _p("For upload/show"), "room": _p("For show"),
     "max_chars": _p("For read", "integer")},
    ["action"]))
CHANGING_TOOLS.add("paperless")
TOOL_GROUPS["paperless"] = ["paperless"]
TOOL_TRIGGERS["paperless"] = re.compile(r"\b(paperless|document|documents|bill|bills|invoice|receipt|letter|warranty|"
                                        r"manual|scan(ned)?|tax|contract|insurance)\b", re.I)


def _paperless_routes(routes, cfg, chats):
    @routes.add("GET", R(r"/paperless/(\d{1,9})\.png"))     # a document's preview, for the screens
    def get_doc_thumb(self, path, m):
        try:
            c = svc_need("paperless")
            data, ctype = paperless(c, "GET", f"/documents/{m.group(1)}/thumb/", raw=True)
        except Exception as e:   # noqa: BLE001
            return self.send_json(502, {"error": str(e)[:200]})
        self.send_response(200)
        self.send_header("Content-Type", ctype or "image/webp")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


EXTRA_ROUTES.append(_paperless_routes)


# ---- Forgejo / Gitea: your own Git server ------------------------------------------------------------------------------------
def forge(c, method, path, body=None):
    return svc_http(method, c["url"] + "/api/v1" + path, headers={"Authorization": "token " + c["token"]}, body=body)


def tool_forge(args):
    c = svc_need("forgejo")
    action = str(args.get("action") or "repos").lower()
    repo = str(args.get("repo") or "").strip().strip("/")
    if action == "repos":
        r = forge(c, "GET", "/user/repos?limit=50") or []
        return {"repos": [{"repo": x.get("full_name"), "private": x.get("private"), "updated": str(x.get("updated_at"))[:10]}
                          for x in r]}, f"{len(r)} repositories"
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("repo: owner/name")
    info = forge(c, "GET", f"/repos/{repo}") or {}
    main = info.get("default_branch") or "main"
    path = str(args.get("path") or "").strip("/")
    if action == "read":
        r = forge(c, "GET", f"/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(args.get('ref') or main)}")
        if isinstance(r, list):
            return {"folder": path or "/", "items": [{"name": x["name"], "type": x["type"]} for x in r]}, f"Listed {repo}/{path}"
        text = base64.b64decode(r.get("content") or "").decode("utf-8", "replace")
        return {"path": path, "text": text[:60000]}, f"Read {repo}/{path}"
    if action == "issues":
        r = forge(c, "GET", f"/repos/{repo}/issues?state=open&type=issues&limit=30") or []
        return {"issues": [{"number": i["number"], "title": i["title"], "by": (i.get("user") or {}).get("login")} for i in r]}, \
            f"{len(r)} open issue(s)"
    if action == "open_issue":
        r = forge(c, "POST", f"/repos/{repo}/issues", {"title": str(args.get("title") or "")[:200],
                                                        "body": str(args.get("body") or "")[:60000]})
        return {"number": r.get("number"), "url": r.get("html_url")}, f"Opened issue #{r.get('number')}"
    if action == "commit":
        # never straight to the main branch: a branch of Stella's own, then a pull request to review
        branch = "stella/" + re.sub(r"[^\w.-]+", "-", str(args.get("branch") or time.strftime("%Y%m%d-%H%M")))[:50]
        files = args.get("files") or ([{"path": path, "content": args.get("content")}] if path else [])
        if not files:
            raise ValueError("files: [{path, content}]")
        made = False
        for f in files[:30]:
            fp = str(f.get("path") or "").strip("/")
            body = {"content": base64.b64encode(str(f.get("content") or "").encode()).decode(),
                    "message": str(args.get("message") or "Changes by Stella")[:300]}
            try:
                cur = forge(c, "GET", f"/repos/{repo}/contents/{urllib.parse.quote(fp)}?ref={urllib.parse.quote(branch if made else main)}")
            except RuntimeError:
                cur = None
            if made:
                body["branch"] = branch
            else:
                body.update(branch=main, new_branch=branch)
            if isinstance(cur, dict) and cur.get("sha"):
                forge(c, "PUT", f"/repos/{repo}/contents/{urllib.parse.quote(fp)}", {**body, "sha": cur["sha"]})
            else:
                forge(c, "POST", f"/repos/{repo}/contents/{urllib.parse.quote(fp)}", body)
            made = True
        pr = forge(c, "POST", f"/repos/{repo}/pulls", {"title": str(args.get("message") or "Changes by Stella")[:200],
                                                        "head": branch, "base": main,
                                                        "body": str(args.get("body") or "Made by Stella. Review before merging.")})
        timeline_add("forge", f"Pull request on {repo}", f"#{pr.get('number')} {branch}")
        return {"branch": branch, "pull_request": pr.get("number"), "url": pr.get("html_url")}, \
            f"Opened pull request #{pr.get('number')} on {repo}"
    raise ValueError("action: repos, read, issues, open_issue, commit")


service("forgejo", "Forgejo / Gitea", "Stella works with repositories on your own Git server: reads code, lists and "
        "opens issues, and proposes changes as a pull request on a branch of her own (never straight to your main "
        "branch).",
        [{"name": "url", "label": "Address", "placeholder": "http://192.168.1.10:3000"},
         {"name": "token", "label": "Access token (Settings → Applications; repository and issue read/write)", "secret": True}],
        lambda c: {"user": (forge(c, "GET", "/user") or {}).get("login", "")}, "docs/integrations.md#forgejo--gitea")
_svc_filter("forgejo", "forge")
SERVER_TOOLS["forge"] = (tool_forge, _fn(
    "forge", "The user's own Git server (Forgejo/Gitea). action=repos, read (repo=owner/name, path: a file or folder, "
             "optional ref), issues, open_issue (title, body), commit (files=[{path, content}] or path+content, message: "
             "goes to a new branch and opens a pull request; never to the main branch).",
    {"action": _p("repos | read | issues | open_issue | commit"), "repo": _p("owner/name"), "path": _p("A file or folder"),
     "ref": _p("Branch or tag (optional)"), "content": _p("For commit: the whole file"),
     "files": {"type": "array", "items": {"type": "object", "properties": {"path": {"type": "string"},
                                                                          "content": {"type": "string"}}}},
     "message": _p("For commit: what changed"), "title": _p("For open_issue"), "body": _p("For open_issue / the pull request"),
     "branch": _p("For commit: a name for the branch (optional)")},
    ["action"]))
CHANGING_TOOLS.add("forge")
OUTSIDE_TOOLS.add("forge")
TOOL_GROUPS["forge"] = ["forge"]
TOOL_TRIGGERS["forge"] = re.compile(r"\b(forgejo|gitea|git server|repo|repository|pull request|issue|commit|branch)\b", re.I)
