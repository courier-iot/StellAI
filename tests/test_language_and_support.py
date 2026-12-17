"""0.44: languages (the translation files, the server's language, Stella answering in it, speech recognition),
the first-run welcome, what to expect from the hardware, bug reports by email and the legal pages."""
import base64
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

from helpers import call, check, done, start_hub

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "server"))
import stellai_tune as tune   # noqa: E402

# ---- the translation files -------------------------------------------------------------------------------------------
I18N = os.path.join(ROOT, "server", "i18n")
files = {f[:-5]: json.load(open(os.path.join(I18N, f), encoding="utf-8")) for f in os.listdir(I18N) if f.endswith(".json")}
check(set(files) == {"es", "fr", "de", "pt", "ja", "zh"}, "Spanish, French, German, Portuguese, Japanese and Chinese",
      sorted(files))
keys = set(files["es"])
for code, d in files.items():
    check(set(d) == keys, f"{code} has the same lines as the others", sorted(keys ^ set(d))[:5])
    check(all(isinstance(v, str) and v.strip() for v in d.values()), f"{code} has no empty line")
    check(d["Settings"] != "Settings" or code == "de", f"{code} really is translated", d.get("Settings"))
check("en" not in files, "English is the source: no file for it")
# every web chat text that's translated really appears there (a typo would silently stay English)
web = "".join(open(os.path.join(ROOT, "server", "webchat", f), encoding="utf-8").read()
              for f in os.listdir(os.path.join(ROOT, "server", "webchat")))
app = "".join(open(os.path.join(dp, f), encoding="utf-8").read() for dp, _, fs in
              os.walk(os.path.join(ROOT, "app", "src", "main", "java")) for f in fs if f.endswith(".kt"))
panel = open(os.path.join(ROOT, "server", "stellai_panel.py"), encoding="utf-8").read()
panel += open(os.path.join(ROOT, "windows", "stellai_app.py"), encoding="utf-8").read()
panel += open(os.path.join(ROOT, "server", "stellai-setup.sh"), encoding="utf-8").read()
app = app.replace('\\"', '"')
panel = re.sub(r'"\s*\n\s*"', "", panel).replace('\\"', '"')      # joined "…" "…" literals
tiers = " ".join(t[2] + " " + t[3] for t in tune.TIERS)
# the integration cards' labels come from the server's list (0.50): translated where they're shown
import stellai_hub as _hub   # noqa: E402
cards = " ".join([s["label"] + " " + s["about"] + " " + " ".join(f["label"] for f in s["fields"]) for s in _hub.SERVICES.values()] +
                 [p["about"] for p in _hub.PROGRAM_LIST.values()] + [x[2] for x in _hub.FOUND_ADD.values()])
missing = [k for k in keys if not k.startswith("_") and k not in web and k not in app and k not in panel and k not in tiers
           and k not in cards]
check(not missing, "every translated text is used somewhere", missing[:10])

# ---- hardware expectations, for every kind of computer ---------------------------------------------------------------
t4 = {"ram_gb": 64, "cores": 16, "avx2": True, "disk_ssd": True, "disk_free_gb": 500,
      "gpus": [{"index": 0, "name": "Tesla T4", "vram_gb": 15, "free_gb": 15, "vendor": "nvidia"}]}
weak = {"ram_gb": 4, "cores": 2, "avx2": False, "disk_ssd": False, "disk_free_gb": 20, "gpus": []}
cpu = {"ram_gb": 32, "cores": 8, "avx2": True, "disk_ssd": True, "disk_free_gb": 200, "gpus": []}
a, b, c = tune.assess(t4), tune.assess(weak), tune.assess(cpu)
order = [t[1] for t in tune.TIERS]
check(order.index(a["tier"]) < order.index(c["tier"]) <= order.index(b["tier"]),
      "a graphics card rates above the processor alone, and that above a weak laptop", (a["tier"], c["tier"], b["tier"]))
check(b["tier"] in ("slow", "poor") and any("hard drive" in n for n in b["notes"]) and any("AVX2" in n for n in b["notes"])
      and any("RAM" in n for n in b["notes"]), "a weak computer is told plainly why", b)
check(any("graphics card" in n for n in c["notes"]), "no graphics card: says what one would bring", c["notes"])
check(a["model"] and a["words_per_s"] > 0 and "words a second" in tune.assess_text(a), "names the model and its speed",
      tune.assess_text(a))

# ---- the hub ---------------------------------------------------------------------------------------------------------
h, web_srv, tmp, port = start_hub(extra=["--language", "es"])
st, r = call(port, "GET", "/i18n", key="")
check(st == 200 and r["current"] == "es" and r["default"] == "en" and len(r["languages"]) == 7,
      "the server's language starts as the setup's (no key needed to read it)", r)
st, es = call(port, "GET", "/i18n/es.json", key="")
check(st == 200 and es["Settings"] == "Ajustes", "the Spanish file is served", st)
st, en = call(port, "GET", "/i18n/en.json", key="")
check(st == 200 and en == {"_language": "English"}, "English needs no file")
check(call(port, "GET", "/i18n/xx.json", key="")[0] == 404, "an unknown language is a 404")

stable, _ = h._language_context({})
check("answer in Spanish" in stable, "Stella answers in the server's language", stable)
stable, _ = h._language_context({"lang": "en"})
check("Spanish" not in stable, "unless the device asks for English", stable)
plan = h.plan_context({"chat_id": "n1", "query": "hola", "fixed": "x", "split": True, "mode": "general",
                       "mode_tools": "all", "lang": "ja", "messages": [{"role": "user", "content": "hola"}]})
check("answer in Japanese" in plan["memory_context"], "a device's own language rides along with its messages")
check(call(port, "POST", "/language", {"lang": "zz"})[0] == 400, "only known languages")
st, r = call(port, "POST", "/language", {"lang": "en"})
check(st == 200 and h.hub_language() == "en" and not h._language_context({})[0], "back to English: nothing added")
check(call(port, "POST", "/language", {"lang": "fr"}, key="")[0] == 401, "changing it needs the key")

# speech recognition follows, unless only English speech models are installed
md = os.path.join(tmp, "models")
os.makedirs(md, exist_ok=True)
h.DEEP["models_dir"] = md
call(port, "POST", "/language", {"lang": "de"})
open(os.path.join(md, "ggml-small.en.bin"), "w").close()
check(h.speech_language("en") == "en", "English-only speech models keep recognising English")
rep = h.run_doctor()
sp = [x for x in rep["checks"] if x["name"] == "Speech language"]
check(sp and sp[0]["state"] == "warn" and "setup again" in sp[0]["fix"], "and the health check says how to fix it", sp)
open(os.path.join(md, "ggml-small.bin"), "w").close()
check(h.speech_language("en") == "de", "a multilingual model listens in German")
check(h.speech_language("") == "", "an empty --language still means 'detect it'")
check(any(x["name"] == "What to expect" for x in rep["checks"]), "the health check says what to expect from this hardware")

# ---- welcome ---------------------------------------------------------------------------------------------------------
st, w = call(port, "GET", "/welcome")
check(st == 200 and not w["done"] and w["language"] == "de" and "summary" in w["rating"] and len(w["legal"]) == 3
      and w["support_email"] == "stellai.blank036@passfwd.com", "the first run gets its welcome", w)
st, w = call(port, "POST", "/welcome", {"done": True, "language": "pt", "owner_name": "  Alex   Morgan "})
check(st == 200 and w["done"] and w["language"] == "pt" and w["owner_name"] == "Alex Morgan",
      "the welcome saves the language and the owner's name", w)
check("Alex Morgan" in h._language_context({})[0], "and Stella knows who she belongs to")
check(call(port, "GET", "/welcome")[1]["done"], "it's shown only once")

# ---- legal pages -------------------------------------------------------------------------------------------------------
st, lg = call(port, "GET", "/legal", key="")
check(st == 200 and [d["id"] for d in lg["docs"]] == ["privacy", "terms", "licences"], "three legal pages, no key needed", lg)
for name, must in (("privacy", "stellai.blank036@passfwd.com"), ("terms", "as is"), ("licences", "CC BY-NC-SA")):
    st, d = call(port, "GET", f"/legal/{name}", key="")
    check(st == 200 and must in d["text"], f"{name} is served from the docs", (st, str(d)[:200]))
with urllib.request.urlopen(f"http://127.0.0.1:{port}/legal/privacy.md") as f:
    check(f.headers["Content-Type"].startswith("text/plain") and b"# StellAI privacy note" in f.read(), "and as plain text")
for doc, path in (("privacy", "docs/PRIVACY.md"), ("terms", "docs/TERMS.md"), ("licences", "THIRD_PARTY_NOTICES.md")):
    check(h.LEGAL[doc] == open(os.path.join(ROOT, path), encoding="utf-8").read(), f"the hub carries the current {path}")

# ---- bug reports ---------------------------------------------------------------------------------------------------------
png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 100).decode()
h.log("test: my key is sk-ABCDEFGHIJKLMNOPQRSTUV and token=abcdefgh123456")
st, r = call(port, "POST", "/support/report", {"description": "The avatar froze\nafter I said hello", "format": "json",
                                               "shots": [{"name": "../../etc/passwd", "data": "data:image/png;base64," + png},
                                                         {"name": "screen.jpg", "data": png}],
                                               "device": "Pixel 8a", "version": "0.44.0"})
check(st == 200 and r["email"] == "stellai.blank036@passfwd.com" and r["subject"].startswith("StellAI bug: The avatar froze"),
      "a report is made, addressed to the StellAI team", {k: v for k, v in r.items() if k != "zip"} if st == 200 else r)
z = zipfile.ZipFile(io.BytesIO(base64.b64decode(r["zip"])))
names = z.namelist()
check("description.txt" in names and "diagnostics.txt" in names and len([n for n in names if n.startswith("screenshots/")]) == 2,
      "with the description, the screenshots and the diagnostics", names)
check(not any(".." in n or n.startswith("/") or "passwd" == os.path.basename(n) for n in names),
      "screenshot names can't climb out of the zip", names)
desc = z.read("description.txt").decode()
check("Pixel 8a" in desc and "0.44.0" in desc and "after I said hello" in desc, "the description says where it came from", desc)
diag = z.read("diagnostics.txt").decode()
check("sk-ABCDEFGHIJKLMNOPQRSTUV" not in diag and "abcdefgh123456" not in diag, "keys and tokens are removed", diag[-600:])
st, r2 = call(port, "POST", "/support/report", {"description": "no diag", "diagnostics": False, "format": "json"})
check("diagnostics.txt" not in zipfile.ZipFile(io.BytesIO(base64.b64decode(r2["zip"]))).namelist(), "diagnostics can be left out")
check(call(port, "POST", "/support/report", {"description": " "})[0] == 400, "an empty report is refused")
check(call(port, "POST", "/support/report", {"description": "x", "shots": [{"data": png}] * 7})[0] == 400, "six screenshots at most")
check(call(port, "POST", "/support/report", {"description": "x"}, key="")[0] == 401, "making one needs the key")
req = urllib.request.Request(f"http://127.0.0.1:{port}/support/report", data=json.dumps({"description": "web"}).encode(),
                             headers={"Authorization": "Bearer s", "Content-Type": "application/json"}, method="POST")
with urllib.request.urlopen(req) as f:
    check(f.headers["Content-Type"] == "application/zip" and "stellai-report.zip" in f.headers["Content-Disposition"]
          and f.headers["X-Report-Email"] == "stellai.blank036@passfwd.com", "the web chat gets a zip to download")

# ---- the web chat --------------------------------------------------------------------------------------------------------
page = h.WEBCHAT_HTML
for needle in ("function openBugReport", "function openWelcome", "function openLanguage", "function openLegal",
               'id="langBtn"', 'id="bugBtn"', 'id="legalBtn"', "lang: uiLang()", "maybeWelcome()", "mailto:"):
    check(needle in page, f"the web chat has {needle}")
check("Regina" not in page and "-104.61" not in page, "no one's home town in the placeholders")
check(not re.search(r'value="\$\{esc\(store\.get\("room", ""\)\)\}"[^>]*Kitchen', page), "rooms start empty")
done()
