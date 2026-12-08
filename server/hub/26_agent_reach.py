# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Agent Reach: reading sites the normal web tools can't (YouTube, Reddit, X, GitHub, LinkedIn, Bilibili…) -------
# github.com/Panniantong/Agent-Reach, run as a command (it has no MCP server). Read-only: it searches and reads, it
# never posts. Channels that need a login stay off until the user adds them in their own terminal. Everything it
# returns is outside content (see the guard in 18_safety_and_inbox.py).
#
# YouTube without captions: instead of Agent Reach's transcription (which sends the audio to Groq or OpenAI with a
# paid key), the audio goes through Stella's own speech recognition on this server.
REACH_TIMEOUT = 240
REACH_MAX_ITEMS = 10
WHISPER_CHUNK_S = 120


def _reach_items(res, limit=REACH_MAX_ITEMS, text_chars=6000):
    if not res.get("ok"):
        err = res.get("error") or {}
        hint = err.get("hint") or ""
        code = err.get("code") or "ERROR"
        msg = {"NEED_LOGIN": "this needs a login; the user can run `agent-reach login <channel>` on the server",
               "NEED_SETUP": "this channel isn't added; the user can add it on the server",
               "RATE_LIMITED": "the site is limiting requests; try later",
               "PLATFORM_BLOCKED": "the site asked for a human check; the user has to open it themselves"}.get(code, "")
        raise RuntimeError(f"{code}: {err.get('message') or msg or 'failed'}" + (f" ({hint})" if hint and not msg else
                                                                                 f" ({msg})" if msg else ""))
    items = res.get("items") or (res.get("result") or {}).get("items") or []
    out = []
    for it in items[:limit]:
        if not isinstance(it, dict):
            continue
        out.append({k: (str(it.get(k))[:text_chars] if k == "text" else it.get(k))
                    for k in ("title", "url", "author", "published_at", "text") if it.get(k)})
    return out, res.get("backend") or (res.get("meta") or {}).get("backend", "")


def _need_reach():
    if not feature_on("agent_reach"):
        raise RuntimeError("Agent Reach is switched off (Settings → Features)")
    if not reach_exe():
        raise RuntimeError("Agent Reach isn't installed yet: Settings → Setup checklist → Agent Reach → Install")


def tool_reach_read(args):
    _need_reach()
    url = str(args.get("url") or "").strip()
    if not re.match(r"https?://", url):
        raise ValueError("give a full link (https://…)")
    items, backend = _reach_items(_reach_json(["read", url], REACH_TIMEOUT), 5, 20000)
    return {"items": items, "backend": backend}, f"Read {url[:80]}"


def tool_reach_search(args):
    _need_reach()
    channel = re.sub(r"[^a-z0-9-]", "", str(args.get("channel") or "").lower())
    query = " ".join(str(args.get("query") or "").split())[:200]
    if not channel or not query:
        raise ValueError("give a channel (youtube, reddit, twitter, github, bilibili, v2ex, linkedin…) and a query")
    limit = max(1, min(int(args.get("limit") or 5), REACH_MAX_ITEMS))
    items, backend = _reach_items(_reach_json([channel, "search", query, "--limit", str(limit)], REACH_TIMEOUT), limit,
                                  1500)
    return {"items": items, "channel": channel, "backend": backend}, f"Searched {channel} for “{query}”: {len(items)}"


def tool_reach_channels(args):
    _need_reach()
    res = _reach_json(["channels"], 60)
    chans = (res.get("result") or {}).get("channels") or res.get("channels") or res.get("items") or []
    slim = []
    for c in chans[:40]:
        if isinstance(c, dict):
            slim.append({"channel": c.get("name") or c.get("channel"), "added": c.get("added", c.get("enabled")),
                         "actions": [a.get("name") if isinstance(a, dict) else a for a in c.get("actions") or []][:8]})
    return {"channels": slim}, f"{len(slim)} Agent Reach channels"


def _ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    for root in (tools_dir("agent-reach-home"), tools_dir()):
        for dirpath, _, files in os.walk(root):
            for f in files:
                if f in ("ffmpeg", "ffmpeg.exe"):
                    return os.path.join(dirpath, f)
    return ""


def _ytdlp():
    for d in (tools_dir("uv-tools", "agent-reach", "Scripts" if _win() else "bin"), tools_dir("bin")):
        p = os.path.join(d, "yt-dlp.exe" if _win() else "yt-dlp")
        if os.path.isfile(p):
            return p
    return shutil.which("yt-dlp") or ""


def transcribe_locally(url, task):
    """Downloads a video's sound and runs it through this server's own speech recognition, two minutes at a time."""
    ff, yt = _ffmpeg(), _ytdlp()
    if not (ff and yt):
        raise RuntimeError("local transcription needs yt-dlp and ffmpeg (Agent Reach installs both when its YouTube "
                           "channel is added)")
    if not DOCTOR.get("whisper"):
        raise RuntimeError("speech recognition isn't running on this server")
    with tempfile.TemporaryDirectory() as tmp:
        task_check(task, 0.02, "Downloading the audio…")
        _run([yt, "-f", "bestaudio/best", "--no-playlist", "--ffmpeg-location", os.path.dirname(ff), "-x",
              "--audio-format", "wav", "-o", os.path.join(tmp, "audio.%(ext)s"), url], timeout=1800, env=reach_env())
        wav = next((os.path.join(tmp, f) for f in os.listdir(tmp) if f.startswith("audio.")), "")
        if not wav:
            raise RuntimeError("yt-dlp didn't give any audio")
        task_check(task, 0.1, "Cutting it into pieces…")
        _run([ff, "-y", "-i", wav, "-ac", "1", "-ar", "16000", "-f", "segment", "-segment_time", str(WHISPER_CHUNK_S),
              os.path.join(tmp, "part%04d.wav")], timeout=1800)
        parts = sorted(f for f in os.listdir(tmp) if f.startswith("part"))
        text = []
        for i, f in enumerate(parts):
            task_check(task, 0.1 + 0.9 * i / max(1, len(parts)), f"Listening: part {i + 1} of {len(parts)}")
            with open(os.path.join(tmp, f), "rb") as fh:
                text.append(transcribe(DOCTOR["whisper"], fh.read(), "") or "")
        return " ".join(t.strip() for t in text if t.strip())


def tool_reach_youtube_transcript(args):
    _need_reach()
    url = str(args.get("url") or "").strip()
    if not re.search(r"(youtube\.com|youtu\.be)/", url):
        raise ValueError("give a YouTube link")
    try:   # captions first: instant and free
        items, _ = _reach_items(_reach_json(["youtube", "subtitle", url], REACH_TIMEOUT), 1, 60000)
        if items and items[0].get("text"):
            return {"source": "captions", "title": items[0].get("title", ""), "text": items[0]["text"]}, \
                "Read the video's captions"
    except RuntimeError as e:
        log(f"agent reach: no captions for {url[:60]} ({str(e)[:100]})")
    if not args.get("transcribe_if_needed", True):
        raise RuntimeError("this video has no captions")
    conv = str(args.get("conversation_id") or "")

    def work(task):
        text = transcribe_locally(url, task)
        return {"source": "local speech recognition", "text": text}, f"Transcribed the video ({len(text.split())} words)"
    t = task_start("Transcribing a YouTube video", work, conv, kind="transcribe")
    return {"background_task": t["id"], "note": "No captions, so Stella is listening to it on the server; this takes "
            "a few minutes. The result arrives as a [task:" + t["id"] + "] line; read it with task_result."}, \
        f"Transcribing the video in the background [task:{t['id']}]"


SERVER_TOOLS["reach_read"] = (tool_reach_read, _fn(
    "reach_read", "Read a post, thread, video page or profile from a site the normal web tools can't (YouTube, "
                  "Reddit, X/Twitter, GitHub, LinkedIn, Bilibili, V2EX, Xiaohongshu…). Read-only.",
    {"url": _p("The full link")}, ["url"]))
SERVER_TOOLS["reach_search"] = (tool_reach_search, _fn(
    "reach_search", "Search inside one site: youtube, reddit, twitter, github, bilibili, v2ex, linkedin, xiaohongshu, "
                    "xueqiu… Read-only.",
    {"channel": _p("Which site"), "query": _p("What to look for"), "limit": _p("1-10, default 5", "integer")},
    ["channel", "query"]))
SERVER_TOOLS["reach_channels"] = (tool_reach_channels, _fn(
    "reach_channels", "Which sites Agent Reach can read right now and what it can do on each.", {}, []))
SERVER_TOOLS["reach_youtube_transcript"] = (tool_reach_youtube_transcript, _fn(
    "reach_youtube_transcript", "The full text of a YouTube video: its captions, or (when it has none) a transcript "
                                "made on this server in the background.",
    {"url": _p("The video link"), "transcribe_if_needed": _p("false to skip the slow transcription", "boolean")},
    ["url"]))
OUTSIDE_TOOLS.update({"reach_read", "reach_search", "reach_youtube_transcript"})
TOOL_GROUPS["reach"] = ["reach_read", "reach_search", "reach_channels", "reach_youtube_transcript"]
TOOL_TRIGGERS["reach"] = re.compile(
    r"youtube|youtu\.be|reddit|\btwitter\b|\bx\.com\b|\btweet|linkedin|bilibili|v2ex|xiaohongshu|xueqiu|"
    r"\bsubreddit|\bthread\b|transcript|\bvideo\b", re.I)
