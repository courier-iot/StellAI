"""0.58: Sites she visits (one gate for every web page she reads) and the trainer's new choices (the faster engine,
tone pairs)."""
import threading
import time

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()


def refused(url, tool="fetch_page", wait=0):
    try:
        h.site_check(url, tool, wait)
        return ""
    except ValueError as e:
        return str(e)


# ---- open by default, every visit logged ----------------------------------------------------------------------------
st, r = call(port, "GET", "/sites")
check(st == 200 and r["mode"] == "open" and r["allow"] == [] and r["block"] == [], "open by default", r)
check(h.site_check("https://www.example.com/a", "fetch_page") == "example.com", "an open gate lets a site through")
st, r = call(port, "GET", "/sites")
check(r["log"] and r["log"][0]["host"] == "example.com" and r["log"][0]["outcome"] == "allowed", "the visit is logged", r)

# ---- blocked sites, always ----------------------------------------------------------------------------------------
st, r = call(port, "POST", "/sites", {"block": ["https://Bad.example.org/path", "www.tracker.net"]})
check(st == 200 and r["block"] == ["bad.example.org", "tracker.net"], "site names are cleaned up", r)
check("blocked" in refused("https://bad.example.org/x"), "a blocked site is refused")
check("blocked" in refused("https://ads.tracker.net/x"), "and its subdomains")
check(not refused("https://example.org/"), "but not the domain above it")
st, r = call(port, "POST", "/sites", {"allow": ["not a site!"]})
check(st == 400, "a bad site name is refused", r)
st, r = call(port, "POST", "/sites", {"mode": "sometimes"})
check(st == 400, "an unknown mode is refused", r)

# ---- list only ------------------------------------------------------------------------------------------------------
call(port, "POST", "/sites", {"mode": "list", "allow": ["wikipedia.org"], "block": []})
check(not refused("https://en.wikipedia.org/wiki/Star"), "list only: a listed site (and its subdomains) opens")
check("isn't on your allowed sites list" in refused("https://example.com/"), "list only: anything else is refused")

# ---- ask: the approval inbox decides ----------------------------------------------------------------------------------
call(port, "POST", "/sites", {"mode": "ask"})
check("approval inbox" in refused("https://news.example.net/", "monitor", wait=0),
      "ask, in the background: it asks and moves on")
pending = [a for a in h.approvals_list("pending") if a.get("kind") == "site"]
check(len(pending) == 1 and "news.example.net" in pending[0]["title"], "the request is in the inbox", pending)
check("approval inbox" in refused("https://news.example.net/other", "monitor", wait=0) and
      len([a for a in h.approvals_list("pending") if a.get("kind") == "site"]) == 1, "one request per site, not one per visit")
h.approval_decide(pending[0]["id"], True)
time.sleep(0.3)
check("news.example.net" in h.sites_settings()["allow"], "yes adds the site to the list")
check(not refused("https://news.example.net/today"), "and it opens from then on")

out = {}
t = threading.Thread(target=lambda: out.update(r=refused("https://shop.example.io/", "browse_page", wait=10)))
t.start()
for _ in range(50):
    waiting = [a for a in h.approvals_list("pending") if a.get("kind") == "site" and "shop.example.io" in a["title"]]
    if waiting:
        break
    time.sleep(0.1)
h.approval_decide(waiting[0]["id"], False)
t.join(5)
check("you didn't allow shop.example.io" in out.get("r", ""), "in a chat she waits, and no is no", out)
check("shop.example.io" not in h.sites_settings()["allow"], "a no isn't added to the list")

call(port, "POST", "/sites", {"mode": "open", "allow": [], "block": []})

# ---- the trainer: engine and tone pairs ---------------------------------------------------------------------------
st, r = call(port, "GET", "/training")
check(st == 200 and r["engine"] == "standard" and r["tone_pairs"] is True and "fast_installed" in r and "pairs" in r,
      "the trainer settings show the engine and tone pairs", {k: r.get(k) for k in ("engine", "tone_pairs", "pairs")})
st, r = call(port, "POST", "/training", {"engine": "fast", "tone_pairs": False})
check(st == 200 and r["engine"] == "fast" and r["tone_pairs"] is False, "the faster engine and tone pairs can be chosen")
st, r = call(port, "POST", "/training", {"engine": "turbo"})
check(st == 400, "an unknown engine is refused", r)
check(h._engine_python({"engine": "fast"})[1] == "standard" or h.fast_trainer_python(),
      "the faster engine is used only once it's installed")
src = h.TRAIN_SCRIPT
compile(src, "train_lora.py", "exec")
check("from unsloth import FastLanguageModel" in src and "disable_adapter" in src and "logsigmoid" in src
      and src.index("from unsloth") < src.index("import torch"), "the trainer script has both engines and the tone pass")
check("trainer_fast" in h.DEPS and h.DEPS["trainer_fast"]["label"].startswith("Faster"), "the faster trainer installs "
      "from the setup checklist")

done()
