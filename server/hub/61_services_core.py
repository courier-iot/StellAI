# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Integrations, the shared parts (0.47; 0.48: every integration uses them) -------------------------------------------
# Every service here is set up the same way: Settings → Integrations shows a card for each (from SERVICES), the
# address and keys are tested before they're saved, secrets are stored encrypted (services-secrets.json) and never
# shown again, and each has a feature switch. Stella only gets a service's tool once it's set up.

SERVICES = {}           # id -> {label, about, fields: [{name, label, secret, placeholder}], test: fn(conf), feature}
SECRET_FILES.add("services-secrets.json")


def service(sid, label, about, fields, test, doc="", store=None, doctor=True, card=""):
    """store: (read() -> conf or {}, write(conf, test_answer), forget()) for an integration that keeps its own
    files (Proxmox, Immich, ntfy); doctor=False when it has a health check of its own; card: the name of a
    hand-made card in the web chat (ntfy) instead of the plain one."""
    SERVICES[sid] = {"label": label, "about": about, "fields": fields, "test": test, "doc": doc, "store": store,
                     "doctor": doctor, "card": card}
    FEATURES_DEFAULT.setdefault(sid, True)
    FEATURE_LABELS.setdefault(sid, label)


def svc_conf(sid):
    """The service's settings with its secrets ({} when it isn't set up)."""
    st = (SERVICES.get(sid) or {}).get("store")
    if st:
        return st[0]() or {}
    plain = _read_json("services.json", {}).get(sid) or {}
    secret = _read_json("services-secrets.json", {}).get(sid) or {}
    return {**plain, **secret} if plain else {}


def svc_ready(sid):
    return feature_on(sid) and svc_configured(sid)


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
        if f.get("options"):                       # a choice: the first one unless given
            v = v if v in f["options"] else (old.get(f["name"]) if old.get(f["name"]) in f["options"] else f["options"][0])
        if not v and not f.get("optional"):
            raise ValueError(f"{f['label']} is needed")
        conf[f["name"]] = v
    answer = s["test"](conf) or {}
    if s["store"]:
        s["store"][1](conf, answer)
        timeline_add("settings", f"Connected {s['label']}", "")
        return answer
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
    if SERVICES[sid]["store"]:
        return SERVICES[sid]["store"][2]()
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
        if not s["doctor"] or not svc_ready(sid):
            continue
        try:
            s["test"](svc_conf(sid))
            add(s["label"], "ok", "Reachable")
        except Exception as e:   # noqa: BLE001
            add(s["label"], "warn", f"Can't reach it: {str(e)[:160]}", "Check Settings → Integrations.")


DOCTOR_EXTRAS.append(_svc_doctor)


def services_list():
    """Every integration, for the web chat's and the phone's cards (secret values never leave the server)."""
    out = []
    for sid, s in SERVICES.items():
        vals = svc_conf(sid)
        out.append({"id": sid, "label": s["label"], "about": s["about"], "doc": s["doc"],
                    "configured": svc_configured(sid), "on": feature_on(sid), "card": s["card"],
                    "fields": [{**f, "value": "" if f.get("secret") else str(vals.get(f["name"], "") or ""),
                                "saved": bool(vals.get(f["name"])) if f.get("secret") else None}
                               for f in s["fields"]]})
    return out


def svc_configured(sid):
    c = svc_conf(sid)
    return bool(c.get("on")) if sid == "ntfy" else bool(c)


def _services_routes(routes, cfg, chats):
    @routes.add("GET", "/integrations")
    def get_integrations(self, path, m):
        return self.send_json(200, {"services": services_list()})

    # {field: value, …} or {"forget": true}; ntfy keeps its own (65_ntfy: topic, which events, short notifications)
    @routes.add("POST", R(r"/integrations/(?!ntfy$)([a-z_]{2,20})"))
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


