# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Signing in to network MCP servers with OAuth (0.42) -----------------------------------------------------------
# For MCP servers that want a sign-in instead of a token (the MCP authorization spec: OAuth 2.1 with PKCE). Settings →
# MCP servers → Sign in: the hub finds the server's sign-in service (protected-resource metadata, then the
# authorization server's metadata), registers itself as a client when the service allows that (or uses a client id
# you give), and opens the sign-in page in your browser. The page comes back to this hub (/mcp/oauth/callback), which
# swaps the code for tokens, keeps them with the other MCP secrets (never in backups), and renews them when they run
# out. Nothing here is used for servers that take a plain token.
import hashlib
import secrets as _secrets

OAUTH_PENDING = {}       # state -> {name, verifier, redirect, token_url, client_id, client_secret, resource, at}
OAUTH_PENDING_S = 900


def _oauth_store():
    return _read_json("mcp-oauth.json", {})


def _oauth_save(d):
    _write_json("mcp-oauth.json", d, private=True)


def _http_json_any(url, data=None, headers=None, form=False, timeout=30):
    h = {"Accept": "application/json", **(headers or {})}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _well_known(base, suffix, path=""):
    p = urllib.parse.urlparse(base)
    root = f"{p.scheme}://{p.netloc}"
    tries = [f"{root}/.well-known/{suffix}{path.rstrip('/')}"] if path and path != "/" else []
    tries.append(f"{root}/.well-known/{suffix}")
    for url in tries:
        try:
            return _http_json_any(url)
        except (urllib.error.URLError, OSError, ValueError):
            continue
    return None


def oauth_discover(server_url):
    """{authorization_endpoint, token_endpoint, registration_endpoint, resource, scopes} for an MCP server."""
    meta_url = ""
    try:      # an unsigned request: the 401 names where the server's metadata is
        req = urllib.request.Request(server_url, data=json.dumps({"jsonrpc": "2.0", "id": 0, "method": "ping"}).encode(),
                                     headers={"Content-Type": "application/json",
                                              "Accept": "application/json, text/event-stream"}, method="POST")
        urllib.request.urlopen(req, timeout=20).close()
    except urllib.error.HTTPError as e:
        m = re.search(r'resource_metadata="([^"]+)"', e.headers.get("WWW-Authenticate") or "")
        meta_url = m.group(1) if m else ""
    except (urllib.error.URLError, OSError):
        pass
    prm = None
    if meta_url:
        try:
            prm = _http_json_any(meta_url)
        except (urllib.error.URLError, OSError, ValueError):
            prm = None
    if prm is None:
        prm = _well_known(server_url, "oauth-protected-resource", urllib.parse.urlparse(server_url).path)
    issuer = ((prm or {}).get("authorization_servers") or [""])[0]
    if not issuer:   # older servers: the MCP server's own address hosts the sign-in service
        p = urllib.parse.urlparse(server_url)
        issuer = f"{p.scheme}://{p.netloc}"
    ip = urllib.parse.urlparse(issuer)
    asm = (_well_known(issuer, "oauth-authorization-server", ip.path) or
           _well_known(issuer, "openid-configuration", ip.path))
    if not asm or not asm.get("authorization_endpoint") or not asm.get("token_endpoint"):
        raise ValueError("this server doesn't describe an OAuth sign-in; use a token instead")
    if "S256" not in (asm.get("code_challenge_methods_supported") or ["S256"]):
        raise ValueError("this server's sign-in doesn't support PKCE (S256), so StellAI won't use it")
    return {"authorization_endpoint": asm["authorization_endpoint"], "token_endpoint": asm["token_endpoint"],
            "registration_endpoint": asm.get("registration_endpoint") or "",
            "resource": (prm or {}).get("resource") or server_url,
            "scopes": (prm or {}).get("scopes_supported") or []}


def oauth_start(name, redirect, client_id="", client_secret=""):
    """Returns the sign-in page's address. redirect: this hub's /mcp/oauth/callback as the browser sees it."""
    s = _mcp_server(name)
    if not s or s.get("transport") not in ("http", "sse"):
        raise ValueError("only network MCP servers sign in")
    if not re.match(r"https?://[^\s]+/mcp/oauth/callback$", redirect or ""):
        raise ValueError("redirect must be this hub's /mcp/oauth/callback address")
    d = oauth_discover(s["url"])
    store = _oauth_store()
    prev = store.get(name) or {}
    if not client_id:
        if prev.get("client_id") and prev.get("redirect") == redirect:
            client_id, client_secret = prev["client_id"], prev.get("client_secret", "")
        elif d["registration_endpoint"]:
            reg = _http_json_any(d["registration_endpoint"], {
                "client_name": "StellAI (Stella)", "redirect_uris": [redirect], "grant_types":
                ["authorization_code", "refresh_token"], "response_types": ["code"],
                "token_endpoint_auth_method": "none"})
            client_id, client_secret = reg.get("client_id", ""), reg.get("client_secret", "")
        if not client_id:
            raise ValueError("this server needs a client id (register StellAI with it, then give the id here)")
    verifier = _secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = _secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, v in OAUTH_PENDING.items() if now - v["at"] > OAUTH_PENDING_S]:
        OAUTH_PENDING.pop(k)
    OAUTH_PENDING[state] = {"name": name, "verifier": verifier, "redirect": redirect, "token_url": d["token_endpoint"],
                            "client_id": client_id, "client_secret": client_secret, "resource": d["resource"], "at": now}
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": d["resource"]}
    if d["scopes"]:
        q["scope"] = " ".join(d["scopes"])
    sep = "&" if "?" in d["authorization_endpoint"] else "?"
    return {"url": d["authorization_endpoint"] + sep + urllib.parse.urlencode(q), "client_id": client_id}


def _oauth_keep(name, tok, base):
    store = _oauth_store()
    store[name] = {**{k: base.get(k, "") for k in ("token_url", "client_id", "client_secret", "resource", "redirect")},
                   "refresh_token": tok.get("refresh_token") or (store.get(name) or {}).get("refresh_token", ""),
                   "expires_at": int(time.time() + int(tok.get("expires_in") or 3600) - 60)}
    _oauth_save(store)
    sec = _mcp_secrets()
    sec[name] = tok["access_token"]
    _write_json("mcp-secrets.json", sec, private=True)


def oauth_finish(state, code):
    p = OAUTH_PENDING.pop(state or "", None)
    if not p or time.time() - p["at"] > OAUTH_PENDING_S:
        raise ValueError("this sign-in link has expired; start again from Settings → MCP servers")
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect"], "client_id": p["client_id"],
            "code_verifier": p["verifier"], "resource": p["resource"]}
    if p["client_secret"]:
        form["client_secret"] = p["client_secret"]
    tok = _http_json_any(p["token_url"], form, form=True)
    if not tok.get("access_token"):
        raise ValueError("the sign-in service didn't give a token")
    _oauth_keep(p["name"], tok, {**p, "token_url": p["token_url"]})
    timeline_add("settings", f"Signed in to the MCP server {p['name']}")
    s = _mcp_server(p["name"])
    if s and s.get("approved"):
        threading.Thread(target=lambda: _safe_connect(p["name"]), daemon=True).start()
    return p["name"]


def _safe_connect(name):
    try:
        mcp_connect(name)
    except Exception as e:   # noqa: BLE001
        log(f"mcp: {name}: {e}")


def oauth_refresh(name, force=False):
    """A valid access token for a signed-in server ('' when it doesn't use OAuth or can't be renewed)."""
    o = _oauth_store().get(name)
    if not o or not o.get("refresh_token"):
        return ""
    if not force and time.time() < o.get("expires_at", 0):
        return ""            # still good: the stored token is used as usual
    form = {"grant_type": "refresh_token", "refresh_token": o["refresh_token"], "client_id": o["client_id"],
            "resource": o.get("resource", "")}
    if o.get("client_secret"):
        form["client_secret"] = o["client_secret"]
    tok = _http_json_any(o["token_url"], form, form=True)
    if not tok.get("access_token"):
        return ""
    _oauth_keep(name, tok, o)
    return tok["access_token"]


MCP_TOKEN_REFRESH.append(oauth_refresh)


def oauth_forget(name):
    store = _oauth_store()
    had = store.pop(name, None) is not None
    _oauth_save(store)
    return had


OAUTH_DONE_PAGE = ("<!DOCTYPE html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
                   "<title>StellAI</title><body style='font-family:system-ui;background:#070b1a;color:#cfe6ff;"
                   "display:grid;place-items:center;height:90vh'><div><h2 style='color:#33e1ff'>{title}</h2>"
                   "<p>{text}</p></div></body>")


def _oauth_routes(routes, cfg, chats):
    @routes.add("POST", R(r"/mcp/([a-z][a-z0-9-]{1,23})/oauth"))   # {redirect, client_id?, client_secret?} -> {url}
    def post_oauth(self, path, m):
        try:
            b = json.loads(self.read_body(20_000) or b"{}")
            return self.send_json(200, oauth_start(m.group(1), str(b.get("redirect") or ""),
                                                   str(b.get("client_id") or ""), str(b.get("client_secret") or "")))
        except (ValueError, urllib.error.URLError, OSError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/mcp/([a-z][a-z0-9-]{1,23})/oauth"))
    def delete_oauth(self, path, m):
        return self.send_json(200, {"signed_out": oauth_forget(m.group(1))})

    @routes.add("GET", "/mcp/oauth/callback", access="open")   # the browser comes back here
    def get_oauth_callback(self, path, m):
        import html as _html
        q = parse_qs(urlparse(self.path).query)
        try:
            if q.get("error"):
                raise ValueError(q.get("error_description", q["error"])[0])
            name = oauth_finish(q.get("state", [""])[0], q.get("code", [""])[0])
            page = OAUTH_DONE_PAGE.format(title="Signed in", text=f"Stella can use <b>{_html.escape(name)}</b> now. "
                                                                   "You can close this page.")
            code = 200
        except (ValueError, urllib.error.URLError, OSError) as e:
            page = OAUTH_DONE_PAGE.format(title="Sign-in didn't work", text=_html.escape(str(e)[:300]))
            code = 400
        data = page.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


EXTRA_ROUTES.append(_oauth_routes)
