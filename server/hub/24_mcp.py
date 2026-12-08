# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- MCP client: tools from MCP servers (REA now; Home Assistant and anything else later) --------------------------
# The Model Context Protocol lets a program offer tools to an AI. The hub is the client: it starts local servers
# (stdio: a program it runs, talking JSON-RPC over stdin/stdout) or connects to network ones (streamable HTTP, or the
# older SSE transport), lists their tools and offers them to Stella like her own: mcp__<server>__<tool>.
#
# Safety, because a server is someone else's code:
#  · adding one is a request in the approval inbox, showing exactly what will run; nothing starts before it's approved
#  · local servers run a pinned version (npm package@x.y.z, or a script's checksum); a different version needs a new OK
#  · each server's tools load by mode or trigger words (or load_tools), so they don't fill every message's context
#  · tools that can change things ask first (per server: all / changes / none); results count as outside content
MCP_PROTOCOL = "2025-06-18"
MCP = {"lock": threading.Lock(), "clients": {}, "status": {}}
MCP_NAME = re.compile(r"[a-z][a-z0-9-]{1,23}")
MCP_CALL_TIMEOUT = 1800          # one tool call may run this long (reverse-engineering a big binary takes a while)
MCP_FOREGROUND_WAIT = 45         # after this the call carries on as a background task and the chat moves on
MCP_DESC_MAX = 400


def _mcp_tool_name(server, tool):
    t = re.sub(r"[^A-Za-z0-9_-]", "_", tool)
    return f"mcp__{server.replace('-', '_')}__{t}"[:64]


def mcp_config():
    servers = _read_json("mcp-servers.json", [])
    return [s for s in servers if isinstance(s, dict) and MCP_NAME.fullmatch(str(s.get("name", "")))]


def _mcp_save(servers):
    _write_json("mcp-servers.json", servers)


MCP_TOKEN_REFRESH = []   # functions(name, force) -> a new access token or "" (OAuth, 53_mcp_oauth.py)


def _mcp_fresh_token(name, force=False):
    for f in MCP_TOKEN_REFRESH:
        try:
            t = f(name, force)
            if t:
                return t
        except Exception as e:   # noqa: BLE001
            log(f"mcp: {name}: couldn't refresh the sign-in ({e})")
    return ""


def _mcp_secrets():
    return _read_json("mcp-secrets.json", {})


def _mcp_server(name):
    return next((s for s in mcp_config() if s["name"] == name), None)


# ---- transports ------------------------------------------------------------------------------------------------
class McpStdio:
    """A local MCP server: a program the hub starts; newline-delimited JSON-RPC on stdin/stdout."""

    def __init__(self, name, command, env=None, cwd=None):
        self.name, self.command = name, command
        self.env, self.cwd = env, cwd
        self.proc = None
        self.next_id = 0
        self.pending = {}
        self.lock = threading.Lock()
        self.stderr_tail = []

    def start(self):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        exe = self.command[0]
        if os.name == "nt" and not os.path.splitext(exe)[1]:
            import shutil
            exe = shutil.which(exe) or exe      # npx → npx.cmd
        self.proc = subprocess.Popen([exe] + list(self.command[1:]), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=self.cwd or None, creationflags=flags,
                                     env=dict(os.environ, **(self.env or {})))
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{self.name}").start()
        threading.Thread(target=self._read_err, daemon=True, name=f"mcp-{self.name}-err").start()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _read(self):
        for raw in self.proc.stdout:
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue    # a log line printed to stdout by mistake
            self._dispatch(msg)
        for slot in list(self.pending.values()):
            slot["error"] = "the MCP server stopped"
            slot["event"].set()

    def _read_err(self):
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                self.stderr_tail = (self.stderr_tail + [line])[-20:]

    def _dispatch(self, msg):
        if "id" in msg and ("result" in msg or "error" in msg):
            slot = self.pending.pop(msg["id"], None)
            if slot:
                slot["msg"] = msg
                slot["event"].set()
        elif "id" in msg and "method" in msg:      # the server asks us something
            self._send(_mcp_answer_request(msg))

    def _send(self, obj):
        data = (json.dumps(obj) + "\n").encode()
        with self.lock:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def request(self, method, params=None, timeout=60):
        with self.lock:
            self.next_id += 1
            rid = self.next_id
        slot = {"event": threading.Event(), "msg": None, "error": None}
        self.pending[rid] = slot
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, **({"params": params} if params is not None else {})})
        if not slot["event"].wait(timeout):
            self.pending.pop(rid, None)
            raise TimeoutError(f"{self.name} didn't answer {method} within {timeout} s")
        if slot["error"]:
            raise RuntimeError(slot["error"] + (": " + self.stderr_tail[-1] if self.stderr_tail else ""))
        return _mcp_result(slot["msg"])

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})})

    def close(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()


class McpHttp:
    """A network MCP server. Streamable HTTP (one URL, POST; answers as JSON or an event stream), or the older SSE
    transport (GET opens an event stream that names where to POST; answers arrive on the stream)."""

    def __init__(self, name, url, headers=None, sse=False):
        self.name, self.url, self.headers, self.sse = name, url, dict(headers or {}), sse
        self.session = ""
        self.next_id = 0
        self.lock = threading.Lock()
        self.post_url = url
        self.pending = {}
        self.stream = None
        self.up = True

    def start(self):
        if self.sse:
            ready = threading.Event()
            threading.Thread(target=self._sse_loop, args=(ready,), daemon=True, name=f"mcp-{self.name}").start()
            if not ready.wait(20):
                raise RuntimeError(f"{self.name}: the event stream didn't say where to send requests")

    def alive(self):
        return self.up

    def _sse_loop(self, ready):
        req = urllib.request.Request(self.url, headers={"Accept": "text/event-stream", **self.headers})
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                self.stream = r
                for event, data in _sse_events(r):
                    if event == "endpoint":
                        self.post_url = urllib.parse.urljoin(self.url, data.strip())
                        ready.set()
                    elif data.strip():
                        try:
                            msg = json.loads(data)
                        except ValueError:
                            continue
                        slot = self.pending.pop(msg.get("id"), None) if isinstance(msg, dict) else None
                        if slot:
                            slot["msg"] = msg
                            slot["event"].set()
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"mcp {self.name}: event stream closed ({e})")
        self.up = False
        for slot in list(self.pending.values()):
            slot["event"].set()

    def _post(self, obj, timeout):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": MCP_PROTOCOL, **self.headers}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        req = urllib.request.Request(self.post_url, data=json.dumps(obj).encode(), headers=headers, method="POST")
        return urllib.request.urlopen(req, timeout=timeout)

    def request(self, method, params=None, timeout=60):
        with self.lock:
            self.next_id += 1
            rid = self.next_id
        obj = {"jsonrpc": "2.0", "id": rid, "method": method, **({"params": params} if params is not None else {})}
        if self.sse:
            slot = {"event": threading.Event(), "msg": None}
            self.pending[rid] = slot
            with self._post(obj, timeout):
                pass
            if not slot["event"].wait(timeout) or slot["msg"] is None:
                self.pending.pop(rid, None)
                raise TimeoutError(f"{self.name} didn't answer {method}")
            return _mcp_result(slot["msg"])
        try:
            with self._post(obj, timeout) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.session = sid
                if "text/event-stream" in (r.headers.get("Content-Type") or ""):
                    for _event, data in _sse_events(r):
                        try:
                            msg = json.loads(data)
                        except ValueError:
                            continue
                        if isinstance(msg, dict) and msg.get("id") == rid:
                            return _mcp_result(msg)
                    raise RuntimeError(f"{self.name} closed the stream without answering {method}")
                return _mcp_result(json.loads(r.read() or b"{}"))
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace")
            if e.code == 401:
                fresh = "" if getattr(self, "_retried", False) else _mcp_fresh_token(self.name, True)
                if fresh:            # an OAuth sign-in that expired: renewed, then once more
                    self.headers["Authorization"] = f"Bearer {fresh}"
                    self._retried = True
                    try:
                        return self.request(method, params, timeout)
                    finally:
                        self._retried = False
                raise RuntimeError(f"{self.name} refused the token (HTTP 401); check it in Settings → MCP servers")
            raise RuntimeError(f"{self.name}: HTTP {e.code} {detail}")

    def notify(self, method, params=None):
        try:
            with self._post({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}, 30):
                pass
        except (urllib.error.URLError, OSError):
            pass

    def close(self):
        self.up = False
        if self.stream is not None:
            try:
                self.stream.close()
            except OSError:
                pass


def _sse_events(resp):
    """(event, data) pairs from a text/event-stream response."""
    event, data = "message", []
    for raw in resp:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if data:
        yield event, "\n".join(data)


def _mcp_result(msg):
    if msg.get("error"):
        err = msg["error"]
        raise RuntimeError(str(err.get("message") if isinstance(err, dict) else err)[:500])
    return msg.get("result") or {}


def _mcp_answer_request(msg):
    """Requests a server sends to the client: ping and roots are answered; anything else politely refused."""
    m = msg.get("method")
    if m == "ping":
        return {"jsonrpc": "2.0", "id": msg["id"], "result": {}}
    if m == "roots/list":
        return {"jsonrpc": "2.0", "id": msg["id"], "result": {"roots": []}}
    return {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"{m} isn't supported by StellAI"}}


# ---- connecting and registering tools ---------------------------------------------------------------------------
def _mcp_transport(s):
    if s.get("transport") in ("http", "sse"):
        headers = dict(s.get("headers") or {})
        token = _mcp_fresh_token(s["name"]) or _mcp_secrets().get(s["name"], "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return McpHttp(s["name"], s["url"], headers, sse=s.get("transport") == "sse")
    cmd = [str(x) for x in (s.get("command") or [])]
    if not cmd:
        raise ValueError("no command to start")
    env = {k: str(v) for k, v in (s.get("env") or {}).items()}
    env.update(_mcp_env_extra(s))
    return McpStdio(s["name"], cmd, env, s.get("cwd") or None)


def _mcp_env_extra(s):
    """Extra settings a preset needs (REA: where Ghidra and Java are)."""
    hook = MCP_PRESETS.get(s.get("preset") or "", {}).get("env")
    return hook() if hook else {}


def mcp_connect(name):
    """Starts (or restarts) one server and registers its tools. Raises with a readable message on failure."""
    s = _mcp_server(name)
    if not s:
        raise ValueError(f"no MCP server called {name}")
    if not s.get("approved"):
        raise ValueError(f"{name} hasn't been approved yet")
    mcp_disconnect(name, keep_status=True)
    MCP["status"][name] = {"state": "starting", "error": "", "tools": 0}
    client = _mcp_transport(s)
    try:
        client.start()
        info = client.request("initialize", {"protocolVersion": MCP_PROTOCOL, "capabilities": {},
                                             "clientInfo": {"name": "StellAI", "version": "0.40.0"}}, timeout=90)
        client.notify("notifications/initialized")
        tools, cursor = [], None
        for _ in range(20):
            page = client.request("tools/list", {"cursor": cursor} if cursor else {}, timeout=60)
            tools += [t for t in page.get("tools") or [] if isinstance(t, dict) and t.get("name")]
            cursor = page.get("nextCursor")
            if not cursor:
                break
    except Exception as e:
        client.close()
        tail = getattr(client, "stderr_tail", [])
        MCP["status"][name] = {"state": "failed", "error": (str(e) or type(e).__name__)[:300]
                               + (f" ({tail[-1][:200]})" if tail else ""), "tools": 0}
        raise RuntimeError(MCP["status"][name]["error"])
    with MCP["lock"]:
        MCP["clients"][name] = {"client": client, "tools": tools, "info": info.get("serverInfo") or {}}
    _mcp_register(s, tools)
    MCP["status"][name] = {"state": "running", "error": "", "tools": len(tools),
                           "server": (info.get("serverInfo") or {}).get("name", ""),
                           "version": (info.get("serverInfo") or {}).get("version", "")}
    log(f"mcp: {name} connected ({len(tools)} tools)")
    return MCP["status"][name]


def mcp_disconnect(name, keep_status=False):
    with MCP["lock"]:
        entry = MCP["clients"].pop(name, None)
    if entry:
        entry["client"].close()
    _mcp_unregister(name)
    if not keep_status:
        MCP["status"].pop(name, None)


def _mcp_schema(tool):
    schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
    schema = {k: v for k, v in schema.items() if k not in ("$schema", "$id", "title")}
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    if len(json.dumps(schema)) > 6000:   # very long schemas cost a lot of context: keep names, types and required
        schema = {"type": "object", "required": schema.get("required") or [],
                  "properties": {k: {"type": (v or {}).get("type", "string")} for k, v in schema["properties"].items()}}
    return schema


def _mcp_register(s, tools):
    """Offers a server's tools: one SERVER_TOOLS entry each, a tool group, its modes and trigger words. The tables are
    replaced (not changed in place), so a reply that's reading them at the same moment isn't disturbed."""
    global SERVER_TOOLS, TOOL_GROUPS, TOOL_TRIGGERS, APPROVAL_TOOLS, MODE_GROUPS, OUTSIDE_TOOLS
    srv = s["name"]
    names, new_tools, ask, read_only = [], dict(SERVER_TOOLS), set(APPROVAL_TOOLS), set()
    disabled = set(s.get("disabled_tools") or [])
    for t in tools:
        if t["name"] in disabled:
            continue
        name = _mcp_tool_name(srv, t["name"])
        desc = " ".join(str(t.get("description") or t.get("title") or t["name"]).split())
        if len(desc) > MCP_DESC_MAX:
            desc = desc[:MCP_DESC_MAX - 1] + "…"
        ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
        ro = bool(ann.get("readOnlyHint")) or t["name"] in (s.get("read_only_tools") or [])
        policy = (s.get("ask_tools") or {}).get(t["name"]) or s.get("ask_first", "changes")
        risky = bool(ann.get("destructiveHint")) if "destructiveHint" in ann else not ro
        if policy == "destructive":   # tools that only record or read: treated as safe; the rest ask
            ro = ro or not risky
        if ro:
            read_only.add(name)
        if policy == "security":      # decided per call (49_home.py): only security devices ask
            ro = ro or bool(ann.get("readOnlyHint"))
        if policy == "all" or policy in ("changes", "destructive") and not ro:
            ask.add(name)
        else:
            ask.discard(name)
        fn = {"type": "function", "function": {"name": name, "description": f"[{srv}] {desc}",
                                                "parameters": _mcp_schema(t)}}
        new_tools[name] = (_mcp_caller(srv, t["name"]), fn)
        names.append(name)
    group = "mcp-" + srv
    groups = {**TOOL_GROUPS, group: names}
    triggers = dict(TOOL_TRIGGERS)
    words = s.get("triggers") or ""
    if words:
        try:
            triggers[group] = re.compile(words if re.search(r"[|\\()\[\]]", words) else
                                         r"\b(" + "|".join(re.escape(w) for w in re.split(r"\s*,\s*", words) if w) + r")\b",
                                         re.I)
        except re.error:
            triggers.pop(group, None)
    else:
        triggers.pop(group, None)
    modes = {k: [g for g in v if g != group] for k, v in MODE_GROUPS.items()}
    for m in s.get("modes") or []:
        modes.setdefault(m, []).append(group)
    MCP_READ_ONLY.update(read_only)
    SERVER_TOOLS, TOOL_GROUPS, TOOL_TRIGGERS, APPROVAL_TOOLS, MODE_GROUPS = new_tools, groups, triggers, ask, modes
    TOOL_GROUP_LABELS[group] = s.get("label") or f"tools from the {srv} MCP server"
    if not s.get("trusted"):
        OUTSIDE_TOOLS = OUTSIDE_TOOLS | set(names)


def _mcp_unregister(srv):
    global SERVER_TOOLS, TOOL_GROUPS, TOOL_TRIGGERS, APPROVAL_TOOLS, MODE_GROUPS
    prefix = f"mcp__{srv.replace('-', '_')}__"
    group = "mcp-" + srv
    SERVER_TOOLS = {k: v for k, v in SERVER_TOOLS.items() if not k.startswith(prefix)}
    APPROVAL_TOOLS = {k for k in APPROVAL_TOOLS if not k.startswith(prefix)}
    TOOL_GROUPS = {k: v for k, v in TOOL_GROUPS.items() if k != group}
    TOOL_TRIGGERS = {k: v for k, v in TOOL_TRIGGERS.items() if k != group}
    MODE_GROUPS = {k: [g for g in v if g != group] for k, v in MODE_GROUPS.items()}
    TOOL_GROUP_LABELS.pop(group, None)
    for k in [k for k in REPLY_STICKY]:
        REPLY_STICKY[k] = {n for n in REPLY_STICKY[k] if not n.startswith(prefix)}


MCP_READ_ONLY = set()


def mcp_tool_read_only(name):
    return name in MCP_READ_ONLY


def _mcp_text(result):
    """A tool result as text (plus a note about pictures or files it returned)."""
    parts, other = [], 0
    for c in result.get("content") or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "text":
            parts.append(str(c.get("text", "")))
        elif c.get("type") == "resource" and isinstance(c.get("resource"), dict) and c["resource"].get("text"):
            parts.append(str(c["resource"]["text"]))
        else:
            other += 1
    text = "\n".join(parts).strip()
    if not text and isinstance(result.get("structuredContent"), (dict, list)):
        text = json.dumps(result["structuredContent"])[:60000]
    if other:
        text += f"\n({other} picture(s) or file(s) not shown here)"
    return text


def mcp_call(srv, tool, args, task=None):
    with MCP["lock"]:
        entry = MCP["clients"].get(srv)
    if not entry or not entry["client"].alive():
        mcp_connect(srv)        # it stopped: start it again once
        with MCP["lock"]:
            entry = MCP["clients"].get(srv)
    res = entry["client"].request("tools/call", {"name": tool, "arguments": args}, timeout=MCP_CALL_TIMEOUT)
    text = _mcp_text(res)
    if res.get("isError"):
        raise RuntimeError(text[:2000] or f"{tool} reported an error")
    return text


def _mcp_caller(srv, tool):
    def call(args):
        if not feature_on("mcp"):
            raise RuntimeError("MCP servers are switched off (Settings → Features)")
        conv = str(args.pop("conversation_id", "") or "")
        args.pop("_max_chars", None)
        clean = {k: v for k, v in args.items() if not k.startswith("_") and k != "approved"}
        box = {}

        def work(task=None):
            box["text"] = mcp_call(srv, tool, clean, task)
            return {"output": box["text"][:200_000]}, f"{tool} on {srv}: {len(box['text'])} characters"
        th = threading.Thread(target=lambda: box.update(r=_safe(work)), daemon=True)
        th.start()
        th.join(MCP_FOREGROUND_WAIT)
        if not th.is_alive():
            r = box["r"]
            if isinstance(r, Exception):
                raise r if isinstance(r, (RuntimeError, ValueError, TimeoutError)) else RuntimeError(str(r))
            return {"output": box["text"][:60000]}, f"{tool} ({srv})"
        # still working: the chat moves on; the result arrives later as a background task
        def wait_for_it(task):
            while th.is_alive():
                task_check(task, status=f"{tool} on {srv} still working…")
                th.join(2)
            r = box["r"]
            if isinstance(r, Exception):
                raise r
            return {"output": box["text"]}, f"{tool} finished ({len(box['text'])} characters)"
        t = task_start(f"{tool} ({srv})", wait_for_it, conv, kind="mcp")
        return {"background_task": t["id"], "note": "This takes a while, so it carries on in the background. Tell "
                "the user it's running; when it finishes a line [task:" + t["id"] + "] appears in the chat and "
                "task_result reads what it found."}, f"{tool} ({srv}) continues in the background [task:{t['id']}]"
    return call


def _safe(fn):
    try:
        return fn()
    except Exception as e:   # noqa: BLE001 - handed back to the caller
        return e


# ---- adding, approving and removing servers ----------------------------------------------------------------------
ASK_POLICIES = {"all": "every tool", "changes": "tools that can change things",
                "destructive": "tools that run programs, change devices or delete data",
                "security": "locks, garage doors, gates, alarms and sirens", "none": "nothing"}
MCP_PRESETS = {}    # name -> {"label", "about", "command"(fn), "modes", "triggers", "ask_first", "env"(fn)} (25_…)


def _npm_pin(spec):
    """'pkg' or 'pkg@latest' → 'pkg@1.2.3' (asks npm which version that is right now)."""
    import shutil
    m = re.fullmatch(r"(@?[a-z0-9][\w.-]*(?:/[\w.-]+)?)(?:@([\w.^~<>=*-]+))?", spec.strip(), re.I)
    if not m:
        raise ValueError(f"'{spec}' doesn't look like an npm package")
    pkg, ver = m.group(1), m.group(2) or "latest"
    if re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.]+)?", ver):
        return f"{pkg}@{ver}"
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        raise ValueError("Node.js (npm) isn't installed here; install it from Settings → Setup checklist first")
    r = subprocess.run([npm, "view", f"{pkg}@{ver}", "version", "--json"], capture_output=True, text=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        v = json.loads(r.stdout or "null")
    except ValueError:
        v = None
    v = v[-1] if isinstance(v, list) and v else v
    if not isinstance(v, str):
        raise ValueError(f"npm couldn't find {pkg}@{ver}: {(r.stderr or '').strip()[-200:]}")
    return f"{pkg}@{v}"


def _pin_command(cmd):
    """(command with versions pinned, what was pinned). npx/uvx packages get an exact version; a script file gets its
    checksum recorded (checked again before every start)."""
    import hashlib
    cmd = [str(c) for c in cmd]
    if not cmd:
        raise ValueError("no command")
    exe = os.path.basename(cmd[0]).lower().replace(".cmd", "").replace(".exe", "")
    pins = []
    if exe == "npx":
        i = next((i for i, a in enumerate(cmd[1:], 1) if not a.startswith("-")), None)
        if i is None:
            raise ValueError("which package should npx run?")
        cmd[i] = _npm_pin(cmd[i])
        pins.append(cmd[i])
    elif exe == "uvx":
        i = next((i for i, a in enumerate(cmd[1:], 1) if not a.startswith("-")), None)
        if i is None or not re.search(r"==\d", cmd[i]):
            raise ValueError("give uvx an exact version, e.g. some-server==1.2.0")
        pins.append(cmd[i])
    for a in cmd[1:]:
        if os.path.isfile(a) and a.endswith((".py", ".js", ".mjs", ".cjs", ".sh")):
            with open(a, "rb") as f:
                pins.append(f"{os.path.basename(a)} sha256:{hashlib.sha256(f.read()).hexdigest()[:16]}")
    return cmd, ", ".join(pins) or "local program (no version to pin)"


def _pins_still_match(s):
    import hashlib
    for a in s.get("command") or []:
        a = str(a)
        if os.path.isfile(a) and a.endswith((".py", ".js", ".mjs", ".cjs", ".sh")):
            with open(a, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()[:16]
            if f"sha256:{digest}" not in (s.get("pinned") or ""):
                return False
    return True


def mcp_add(data, by="settings"):
    """Adds a server, waiting for approval in the inbox. data: {name, preset?, transport, command|url, token?, modes,
    triggers, ask_first, label}. Returns the server entry."""
    if not feature_on("mcp"):
        raise ValueError("MCP servers are switched off (Settings → Features)")
    preset = MCP_PRESETS.get(str(data.get("preset") or ""))
    name = str(data.get("name") or (data.get("preset") if preset else "")).strip().lower()
    if not MCP_NAME.fullmatch(name):
        raise ValueError("a server name is 2-24 lowercase letters, digits and dashes, e.g. home-assistant")
    servers = [s for s in mcp_config() if s["name"] != name]
    s = {"name": name, "label": str(data.get("label") or (preset or {}).get("label") or name)[:60],
         "preset": data.get("preset") if preset else "", "added_at": _now_ms(), "approved": False, "enabled": True,
         "ask_first": data.get("ask_first") if data.get("ask_first") in ASK_POLICIES else
         (preset or {}).get("ask_first", "changes"),
         "modes": [m for m in (data.get("modes") or (preset or {}).get("modes") or []) if isinstance(m, str)][:6],
         "triggers": str(data.get("triggers") or (preset or {}).get("triggers") or "")[:300],
         "trusted": False}
    if preset:
        s["transport"] = "stdio"
        s["command"], s["pinned"] = preset["command"]()
        s["about"] = preset.get("about", "")
    elif data.get("transport") in ("http", "sse") or str(data.get("url") or "").startswith(("http://", "https://")):
        url = str(data.get("url") or "").strip()
        if not re.match(r"https?://[^\s/]+", url):
            raise ValueError("give the server's address, e.g. http://homeassistant.local:8123/api/mcp")
        s["transport"] = "sse" if data.get("transport") == "sse" or url.rstrip("/").endswith("/sse") else "http"
        s["url"] = url
        s["pinned"] = "network server (runs elsewhere; nothing to pin)"
    else:
        cmd = data.get("command")
        if isinstance(cmd, str):
            import shlex
            cmd = shlex.split(cmd, posix=os.name != "nt")
        s["transport"] = "stdio"
        s["command"], s["pinned"] = _pin_command(cmd or [])
        s["env"] = {str(k): str(v) for k, v in (data.get("env") or {}).items()}
    if data.get("token"):
        sec = _mcp_secrets()
        sec[name] = str(data["token"]).strip()
        _write_json("mcp-secrets.json", sec, private=True)
    servers.append(s)
    _mcp_save(servers)
    what = " ".join(s["command"]) if s["transport"] == "stdio" else s["url"]
    approval_request("install", f"Add the MCP server “{s['label']}”",
                     f"Runs: {what}\nVersion: {s['pinned']}\nAsks before: {ASK_POLICIES[s['ask_first']]}"
                     + (f"\n{s.get('about')}" if s.get("about") else ""),
                     tool="mcp_install", args={"name": name}, risk="high", wait=7 * 86400)
    timeline_add("install", f"MCP server {s['label']} waiting for your OK", what, why=by)
    return s


def _mcp_install_decided(name, approved):
    servers = mcp_config()
    s = next((x for x in servers if x["name"] == name), None)
    if not s:
        return
    if not approved:
        _mcp_save([x for x in servers if x["name"] != name])
        return
    s["approved"] = True
    s["approved_at"] = _now_ms()
    _mcp_save(servers)
    timeline_add("install", f"Added the MCP server {s['label']}", s.get("pinned", ""),
                 undo={"kind": "mcp_server", "name": name})
    preset = MCP_PRESETS.get(s.get("preset") or "")
    try:
        if preset and preset.get("install"):
            preset["install"](s.get("pinned", ""))
    except Exception as e:   # noqa: BLE001
        alert_add(f"{s['label']} couldn't be installed", str(e)[:300], kind="error")
        MCP["status"][name] = {"state": "failed", "error": str(e)[:300], "tools": 0}
        return
    try:
        st = mcp_connect(name)
        alert_add(f"{s['label']} is ready", f"{st['tools']} tools", kind="task")
    except Exception as e:   # noqa: BLE001
        alert_add(f"{s['label']} couldn't start", str(e)[:300], kind="error")


def mcp_update(name, data):
    """Changes settings that don't need a new approval (modes, trigger words, ask-first, on/off, hidden tools)."""
    servers = mcp_config()
    s = next((x for x in servers if x["name"] == name), None)
    if not s:
        raise ValueError(f"no MCP server called {name}")
    if "enabled" in data:
        s["enabled"] = bool(data["enabled"])
    if data.get("ask_first") in ASK_POLICIES:
        s["ask_first"] = data["ask_first"]
    if isinstance(data.get("ask_tools"), dict):
        s["ask_tools"] = {str(k): v for k, v in data["ask_tools"].items() if v in ASK_POLICIES}
    if isinstance(data.get("modes"), list):
        s["modes"] = [str(m) for m in data["modes"]][:6]
    if "triggers" in data:
        s["triggers"] = str(data.get("triggers") or "")[:300]
    if isinstance(data.get("disabled_tools"), list):
        s["disabled_tools"] = [str(t) for t in data["disabled_tools"]][:200]
    if data.get("token"):
        sec = _mcp_secrets()
        sec[name] = str(data["token"]).strip()
        _write_json("mcp-secrets.json", sec, private=True)
    _mcp_save(servers)
    if s.get("approved") and s.get("enabled"):
        threading.Thread(target=lambda: _safe(lambda: mcp_connect(name)), daemon=True).start()
    else:
        mcp_disconnect(name)
    return mcp_status_one(s)


def mcp_upgrade(name):
    """A new version of a server needs a new approval (the old one keeps running until then)."""
    s = _mcp_server(name)
    if not s:
        raise ValueError(f"no MCP server called {name}")
    preset = MCP_PRESETS.get(s.get("preset") or "")
    if preset:
        cmd, pinned = preset["command"](latest=True)
    elif s.get("transport") == "stdio":
        unpinned = [re.sub(r"@\d+\.\d+\.\d+(?:-[\w.]+)?$", "", c) if i == next(
            (i for i, a in enumerate(s["command"][1:], 1) if not a.startswith("-")), -1) else c
            for i, c in enumerate(s["command"])]
        cmd, pinned = _pin_command(unpinned)
    else:
        raise ValueError("network servers update themselves")
    if pinned == s.get("pinned"):
        return {"up_to_date": True, "pinned": pinned}
    approval_request("install", f"Update the MCP server “{s['label']}”", f"From: {s.get('pinned')}\nTo: {pinned}",
                     tool="mcp_update", args={"name": name, "command": cmd, "pinned": pinned}, risk="high",
                     wait=7 * 86400)
    return {"waiting_for_approval": True, "pinned": pinned}


def _mcp_upgrade_decided(name, cmd, pinned, ok):
    if not ok:
        return
    servers = mcp_config()
    for s in servers:
        if s["name"] == name:
            s["command"], s["pinned"] = cmd, pinned
    _mcp_save(servers)
    preset = MCP_PRESETS.get((_mcp_server(name) or {}).get("preset") or "")
    if preset and preset.get("install"):
        preset["install"](pinned)
    _safe(lambda: mcp_connect(name))


APPROVAL_HANDLERS["mcp_install"] = lambda a, ok: _mcp_install_decided(a.get("name", ""), ok)
APPROVAL_HANDLERS["mcp_update"] = lambda a, ok: _mcp_upgrade_decided(a.get("name", ""), a.get("command") or [],
                                                                     a.get("pinned", ""), ok)


def mcp_remove(name):
    mcp_disconnect(name)
    _mcp_save([s for s in mcp_config() if s["name"] != name])
    sec = _mcp_secrets()
    if sec.pop(name, None) is not None:
        _write_json("mcp-secrets.json", sec, private=True)
    timeline_add("install", f"Removed the MCP server {name}")
    return True


def mcp_status_one(s):
    st = MCP["status"].get(s["name"], {})
    state = st.get("state") or ("waiting for your OK" if not s.get("approved") else "off" if not s.get("enabled")
                                else "not started")
    with MCP["lock"]:
        entry = MCP["clients"].get(s["name"])
    return {"name": s["name"], "label": s.get("label", s["name"]), "preset": s.get("preset", ""),
            "transport": s.get("transport"), "where": " ".join(s.get("command") or []) or s.get("url", ""),
            "pinned": s.get("pinned", ""), "approved": bool(s.get("approved")), "enabled": bool(s.get("enabled")),
            "ask_first": s.get("ask_first", "changes"), "modes": s.get("modes") or [], "triggers": s.get("triggers", ""),
            "state": state, "error": st.get("error", ""), "token_set": bool(_mcp_secrets().get(s["name"])),
            "tools": [{"name": t["name"], "description": " ".join(str(t.get("description", "")).split())[:160],
                       "read_only": _mcp_tool_name(s["name"], t["name"]) in MCP_READ_ONLY,
                       "hidden": t["name"] in (s.get("disabled_tools") or [])}
                      for t in (entry["tools"] if entry else [])]}


def mcp_status():
    return {"servers": [mcp_status_one(s) for s in mcp_config()], "enabled": feature_on("mcp"),
            "presets": [{"id": k, "label": v["label"], "about": v.get("about", ""),
                         "added": any(s.get("preset") == k for s in mcp_config())} for k, v in MCP_PRESETS.items()]}


def mcp_start_all(cfg=None):
    """At start-up: connect every approved, enabled server (in the background; each one on its own)."""
    if not feature_on("mcp"):
        return

    def go(s):
        if not _pins_still_match(s):
            MCP["status"][s["name"]] = {"state": "failed", "tools": 0,
                                        "error": "its script changed since you approved it; approve it again"}
            log(f"mcp: {s['name']} not started: its script changed since it was approved")
            return
        for attempt in range(3):
            try:
                mcp_connect(s["name"])
                return
            except Exception as e:   # noqa: BLE001
                log(f"mcp: {s['name']} didn't start ({e})")
                time.sleep(20 * (attempt + 1))
    for s in mcp_config():
        if s.get("approved") and s.get("enabled"):
            threading.Thread(target=go, args=(s,), daemon=True, name=f"mcp-start-{s['name']}").start()


EXTRA_STARTUP.append(mcp_start_all)


def _mcp_routes(routes, cfg, chats):
    @routes.add("GET", "/mcp")
    def get_mcp(self, path, m):
        return self.send_json(200, mcp_status())

    @routes.add("POST", "/mcp")   # add a server: {name, preset | command | url, token, modes, triggers, ask_first}
    def post_mcp(self, path, m):
        try:
            s = mcp_add(json.loads(self.read_body(100_000) or b"{}"))
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"server": mcp_status_one(s), "note": "Approve it in the inbox to start it."})

    @routes.add("POST", R(r"/mcp/([a-z][a-z0-9-]{1,23})"))   # change settings: {enabled, modes, triggers, ask_first …}
    def post_mcp_one(self, path, m):
        try:
            return self.send_json(200, mcp_update(m.group(1), json.loads(self.read_body(100_000) or b"{}")))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", R(r"/mcp/([a-z][a-z0-9-]{1,23})/(restart|upgrade)"))
    def post_mcp_action(self, path, m):
        try:
            if m.group(2) == "upgrade":
                return self.send_json(200, mcp_upgrade(m.group(1)))
            return self.send_json(200, mcp_connect(m.group(1)))
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/mcp/([a-z][a-z0-9-]{1,23})"))
    def delete_mcp(self, path, m):
        return self.send_json(200, {"ok": mcp_remove(m.group(1))})


EXTRA_ROUTES.append(_mcp_routes)
