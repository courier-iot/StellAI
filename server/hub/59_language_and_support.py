# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Languages, the first-run welcome, hardware expectations, bug reports and the legal pages (0.44) --------------
# Languages: English is the default and the source. The menus of the web chat, the phone app and the StellAI window
# can also be in Spanish, French, German, Portuguese, Japanese or Chinese (server/i18n/*.json, carried inside this
# file), and Stella then answers in that language too (unless you write to her in another one). The server's
# language starts as the setup's (the computer's language) and is changed in the web chat (Settings → Language).
# Each device may also pick its own; it sends it with each message ("lang").
#
# Welcome: the first time the web chat opens it walks through the language, names, what to expect from this
# hardware (stellai_tune.assess: the same speed estimates as the model list), pairing a phone and the privacy
# note. Bug reports: a zip made here (description, screenshots, a health check and the recent log with keys
# removed) that the device's own email app sends to the StellAI team; nothing is sent from this server.

LANGUAGES = {"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português",
             "ja": "日本語", "zh": "中文"}
LANGUAGE_ENGLISH_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "pt": "Portuguese",
                          "ja": "Japanese", "zh": "Chinese (simplified)"}
I18N_JSON = EMBED("i18n.json")  # end of translations  (build_hub.py puts i18n.json here)
LEGAL_JSON = EMBED("legal.json")  # end of legal pages  (build_hub.py puts legal.json here)
I18N = json.loads(I18N_JSON)
LEGAL = json.loads(LEGAL_JSON)
LEGAL_TITLES = {"privacy": "Privacy note", "terms": "Terms of use", "licences": "Third-party notices"}
SUPPORT_EMAIL = "stellai.blank036@passfwd.com"
LANG_STATE = {"setup": "en", "speech": "en"}
REPORT_MAX_SHOTS = 6
REPORT_MAX_BYTES = 12_000_000


def _lang_code(value):
    v = str(value or "").strip().lower().replace("_", "-").split("-")[0]
    return v if v in LANGUAGES else ""


def hub_language():
    """The server's language: the one picked in the web chat, else the setup's, else English."""
    return _lang_code(_read_json("language.json", {}).get("lang")) or LANG_STATE["setup"] or "en"


def set_hub_language(code):
    code = _lang_code(code)
    if not code:
        raise ValueError("unknown language; one of: " + ", ".join(LANGUAGES))
    _write_json("language.json", {"lang": code, "at": _now_ms()})
    timeline_add("settings", f"Language: {LANGUAGE_ENGLISH_NAMES[code]}", "", why="Settings → Language")
    return code


def translate(text, lang=None):
    """One English menu text in the given language (English when there's no translation)."""
    return (I18N.get(lang or hub_language()) or {}).get(text) or text


def speech_language(cfg_language="en"):
    """The language for speech recognition: the server's language, unless only English speech models are here."""
    lang = hub_language()
    if lang != "en" and _speech_models_english_only():
        return "en"
    return lang if cfg_language else ""      # an empty --language means "detect it" (kept as it was)


def _speech_models_english_only():
    d = DEEP.get("models_dir") or ""
    try:
        names = [n for n in os.listdir(d) if n.startswith("ggml-") and n.endswith(".bin")] if d else []
    except OSError:
        names = []
    return bool(names) and all(n.endswith(".en.bin") for n in names)


def _language_context(data):
    """Stella answers in the device's or the server's language."""
    lang = _lang_code((data or {}).get("lang")) or hub_language()
    parts = []
    if lang != "en":
        name = LANGUAGE_ENGLISH_NAMES[lang]
        parts.append(f"Language: answer in {name}, unless the user writes to you in another language (then answer "
                     f"in theirs). Keep code, commands, file names and quoted text as they are.")
    owner = people_settings().get("owner_name") if "people_settings" in globals() else ""
    if owner:
        parts.append(f"The person who owns this StellAI is called {owner}.")
    return "\n".join(parts), ""


CONTEXT_EXTRAS.append(_language_context)


# ---- what to expect from this hardware ------------------------------------------------------------------------------
HW_RATING = {"at": 0, "value": None}
HARDWARE_DETECT = None     # the Windows app sets its own detection here (stellai_tune.detect reads Linux's /proc)


def hardware_rating(fresh=False):
    """{tier, label, summary, model, words_per_s, notes, text}, refreshed every 10 minutes."""
    if not fresh and HW_RATING["value"] and time.time() - HW_RATING["at"] < 600:
        return HW_RATING["value"]
    if TUNE is None:
        return {"tier": "", "label": "", "summary": "The hardware check isn't available here.", "notes": [], "text": ""}
    try:
        hw = HARDWARE_DETECT() if HARDWARE_DETECT else TUNE.detect(DEEP.get("models_dir") or ".")
        budget = None
        try:
            budget = float(SERVER_CONTROL._read_conf().get("RAM_BUDGET_GB") or 0) or None     # what the setup gave StellAI
        except Exception:   # noqa: BLE001 - Windows and tests have no model.conf
            budget = None
        r = TUNE.assess(hw, budget)
        r["text"] = TUNE.assess_text(r)
        r["hardware"] = {"cpu": hw.get("cpu"), "cores": hw.get("cores"), "ram_gb": hw.get("ram_gb"),
                         "gpus": [f"{g['name']} ({g['vram_gb']:g} GB)" for g in hw.get("gpus") or []],
                         "ssd": hw.get("disk_ssd")}
    except Exception as e:   # noqa: BLE001
        r = {"tier": "", "label": "", "summary": f"Couldn't check this computer ({e}).", "notes": [], "text": ""}
    HW_RATING.update(at=time.time(), value=r)
    return r


def _language_doctor(add):
    r = hardware_rating()
    if r.get("tier"):
        state = "warn" if r["tier"] == "poor" else "ok"
        add("What to expect", state, f"{r['label']}: {r['summary']}" + (f" Best model here: {r['model']}, about "
                                                                          f"{r['words_per_s']:g} words a second."
                                                                          if r.get("model") else ""),
            "; ".join(r.get("notes") or []))
    lang = hub_language()
    if lang != "en" and _speech_models_english_only():
        add("Speech language", "warn", f"Stella's language is {LANGUAGE_ENGLISH_NAMES[lang]}, but the speech "
                                       "recognition installed here understands English only.",
            "Run the setup again (it picks a multilingual speech model for languages other than English).")


DOCTOR_EXTRAS.append(_language_doctor)


# ---- first-run welcome ----------------------------------------------------------------------------------------------
def welcome_state():
    w = _read_json("welcome.json", {})
    return {"done": bool(w.get("done")), "language": hub_language(),
            "languages": [{"code": k, "name": v} for k, v in LANGUAGES.items()],
            "owner_name": people_settings().get("owner_name", "") if "people_settings" in globals() else "",
            "rating": hardware_rating(), "legal": [{"id": k, "title": v} for k, v in LEGAL_TITLES.items()],
            "support_email": SUPPORT_EMAIL}


def welcome_save(data):
    if data.get("language"):
        set_hub_language(data["language"])
    if "owner_name" in data and "profile_save" in globals():
        profile_save({"owner_name": data.get("owner_name") or ""})
    w = _read_json("welcome.json", {})
    if data.get("done"):
        w.update(done=True, at=_now_ms())
    _write_json("welcome.json", w)
    return welcome_state()


# ---- bug reports ----------------------------------------------------------------------------------------------------
def _safe_name(name, i):
    base = re.sub(r"[^\w.-]+", "_", os.path.basename(str(name or "")))[:60].strip("._")
    ext = os.path.splitext(base)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt", ".log"):
        base, ext = f"screenshot-{i + 1}", ".png"
    return f"{i + 1:02d}-{base or 'file'}" if base.endswith(ext) else f"{i + 1:02d}-{base}{ext}"


def bug_report_zip(description, shots=(), diagnostics=True, device="", version=""):
    """The report as zip bytes, and the email's subject and body. shots: [{"name", "data" (base64)}]."""
    import base64
    import io
    import zipfile
    description = str(description or "").strip()[:20000]
    if not description and not shots:
        raise ValueError("describe what happened, or add a screenshot")
    if len(shots) > REPORT_MAX_SHOTS:
        raise ValueError(f"up to {REPORT_MAX_SHOTS} screenshots")
    stamp = time.strftime("%Y-%m-%d %H:%M")
    head = f"StellAI bug report, {stamp}\nDevice: {device or 'web chat'}\nVersion: {version or '?'}\n" \
           f"Language: {hub_language()}\n"
    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("description.txt", head + "\n" + description + "\n")
        for i, s in enumerate(shots):
            try:
                raw = base64.b64decode(str(s.get("data") or "").split(",")[-1], validate=False)
            except (ValueError, TypeError):
                raise ValueError(f"screenshot {i + 1} couldn't be read")
            total += len(raw)
            if total > REPORT_MAX_BYTES:
                raise ValueError("the screenshots are too big together (12 MB at most)")
            z.writestr("screenshots/" + _safe_name(s.get("name"), i), raw)
        if diagnostics:
            try:
                z.writestr("diagnostics.txt", problem_bundle(description))
            except Exception as e:   # noqa: BLE001 - a report without diagnostics still helps
                z.writestr("diagnostics.txt", f"(couldn't make the diagnostics: {e})")
            try:
                z.writestr("problems.json", strip_secrets(json.dumps(problems_list(14), indent=1)))
            except Exception:   # noqa: BLE001
                pass
    first = description.splitlines()[0][:70] if description else "screenshots"
    subject = f"StellAI bug: {first}"
    body = (head + "\n" + description[:1500] + ("…" if len(description) > 1500 else "") +
            "\n\n(The full report is attached: stellai-report.zip)\n")
    timeline_add("report", "Bug report made", first, why="Report a bug")
    return buf.getvalue(), subject, body


def _language_routes(routes, cfg, chats):
    LANG_STATE["setup"] = _lang_code(getattr(cfg, "language", "en")) or "en"

    @routes.add("GET", "/i18n", access="open")
    def get_i18n(self, path, m):
        return self.send_json(200, {"current": hub_language(), "default": "en",
                                    "languages": [{"code": k, "name": v} for k, v in LANGUAGES.items()]})

    @routes.add("GET", R(r"/i18n/([a-z]{2})\.json"), access="open")
    def get_i18n_lang(self, path, m):
        code = m.group(1)
        if code == "en":
            return self.send_json(200, {"_language": "English"})
        if code not in I18N:
            return self.send_json(404, {"error": "no such language"})
        return self.send_json(200, I18N[code])

    @routes.add("POST", "/language")    # {"lang": "es"}
    def post_language(self, path, m):
        try:
            return self.send_json(200, {"lang": set_hub_language(json_body(self).get("lang"))})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/legal", access="open")
    def get_legal_list(self, path, m):
        return self.send_json(200, {"docs": [{"id": k, "title": v} for k, v in LEGAL_TITLES.items()],
                                    "support_email": SUPPORT_EMAIL})

    @routes.add("GET", R(r"/legal/(privacy|terms|licences)(\.md|\.txt)?"), access="open")
    def get_legal(self, path, m):
        if m.group(2):
            body = LEGAL[m.group(1)].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        return self.send_json(200, {"id": m.group(1), "title": LEGAL_TITLES[m.group(1)], "text": LEGAL[m.group(1)]})

    @routes.add("GET", "/hardware")
    def get_hardware(self, path, m):
        fresh = "fresh=1" in (urlparse(self.path).query or "")
        return self.send_json(200, hardware_rating(fresh))

    @routes.add("GET", "/welcome")
    def get_welcome(self, path, m):
        return self.send_json(200, welcome_state())

    @routes.add("POST", "/welcome")     # {language, owner_name, done}
    def post_welcome(self, path, m):
        try:
            return self.send_json(200, welcome_save(json_body(self)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/support")
    def get_support(self, path, m):
        return self.send_json(200, {"email": SUPPORT_EMAIL})

    @routes.add("POST", "/support/report")   # {description, shots: [{name, data}], diagnostics, device, version}
    def post_report(self, path, m):
        try:
            b = json_body(self, REPORT_MAX_BYTES * 4 // 3 + 200_000)
            data, subject, body = bug_report_zip(b.get("description"), b.get("shots") or [],
                                                 b.get("diagnostics", True) is not False,
                                                 str(b.get("device") or "")[:120], str(b.get("version") or "")[:40])
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        if (b.get("format") or "") == "json":     # the phone app and the StellAI window: everything in one answer
            import base64
            return self.send_json(200, {"zip": base64.b64encode(data).decode(), "subject": subject, "body": body,
                                        "email": SUPPORT_EMAIL, "name": "stellai-report.zip"})
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="stellai-report.zip"')
        self.send_header("X-Report-Subject", urllib.parse.quote(subject))
        self.send_header("X-Report-Body", urllib.parse.quote(body))
        self.send_header("X-Report-Email", SUPPORT_EMAIL)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


EXTRA_ROUTES.append(_language_routes)
