"""0.43: the small cryptography (RFC test vectors), encrypted stored secrets, device keys (and a kid's tablet that
can only chat), signed releases (hub and StellAI window), personality training's examples, testing a new model before
keeping it, numbered database steps, the restore test, encrypted off-site copies (to a folder and to another server),
the problems page and the "what's outdated" check."""
import base64
import http.server
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from helpers import ROOT, SERVER, call, check, done, fake_model, start_hub

os.environ["STELLAI_UPKEEP_TICK"] = "3600"
fl = fake_model(18998, 8192)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18998")


def wait_for(cond, secs=20):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


def chat(cid, text, mode="", reply=None):
    ts = int(time.time() * 1000)
    msgs = [{"id": f"{cid}-u", "conv_id": cid, "role": "user", "text": text, "created_at": ts + 1, "updated_at": ts + 1}]
    if reply:
        msgs.append({"id": f"{cid}-a", "conv_id": cid, "role": "assistant", "text": reply, "created_at": ts + 2,
                     "updated_at": ts + 2})
    h.CHATS.sync(0, [{"id": cid, "title": cid, "created_at": ts, "updated_at": ts, "mode": mode}], msgs)


def as_key(key, method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw)
            except ValueError:
                return r.status, raw.decode()
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# ---- the cryptography matches the RFCs ------------------------------------------------------------------------------
seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
pub = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
sig = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b"
                    "d25bf5f0595bbe24655141438e7a100b")
check(h.ed25519_public(seed) == pub and h.ed25519_sign(seed, b"") == sig and h.ed25519_verify(pub, b"", sig) and
      not h.ed25519_verify(pub, b"x", sig), "Ed25519 matches RFC 8032's test 1")
key = bytes(range(0x80, 0xa0))
pt = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen "
      b"would be it.")
ct = h.aead_encrypt(key, bytes.fromhex("070000004041424344454647"), pt, bytes.fromhex("50515253c0c1c2c3c4c5c6c7"))
check(ct[:16].hex() == "d31a8d34648e60db7b86afbc53ef7ec2" and ct[-16:].hex() == "1ae10b594f09e26a7e902ecbd0600691",
      "ChaCha20-Poly1305 matches RFC 8439's example", ct.hex()[:40])
try:
    h.aead_decrypt(key, bytes.fromhex("070000004041424344454647"), ct[:-1] + bytes([ct[-1] ^ 1]),
                   bytes.fromhex("50515253c0c1c2c3c4c5c6c7"))
    tampered = False
except ValueError:
    tampered = True
check(tampered, "a changed message is refused")

# ---- stored secrets are encrypted -----------------------------------------------------------------------------------
plain_path = os.path.join(tmp, "mcp-secrets.json")
with open(plain_path, "w") as f:
    json.dump({"old": "plain-token-123"}, f)             # from before 0.43
h.secrets_migrate()
raw = open(plain_path, "rb").read()
check(raw.startswith(h.SECRET_MAGIC) and b"plain-token-123" not in raw and h._mcp_secrets().get("old") == "plain-token-123",
      "an older plain secrets file is encrypted at start-up, and still reads")
call(port, "POST", "/mail", {"imap": {"host": "imap.example.com", "user": "me", "password": "hunter2-app-pass"}})
raw = open(os.path.join(tmp, "mail-secrets.json"), "rb").read()
check(b"hunter2" not in raw and h._read_json("mail-secrets.json", {}).get("imap") == "hunter2-app-pass",
      "new passwords are stored encrypted")
key_dir = os.environ.get("STELLAI_KEY_DIR", "")
check(key_dir and os.path.isfile(os.path.join(key_dir, "secrets.key")) and not key_dir.startswith(tmp),
      "the key lives outside the data folder", key_dir)
saved = h.SECRETS["key"]
h.SECRETS["key"] = b"\x01" * 32                          # the data folder on another computer
check(h._read_json("mail-secrets.json", {}) == {} and "can't be read" in h.SECRETS["error"],
      "with another key the secrets read as missing, with a note for the health check")
h.SECRETS.update(key=saved, error="")

# ---- device keys ----------------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/people", {"name": "Sam", "role": "kid"})
sam = next(p for p in r["profiles"] if p["name"] == "Sam")
st, kid = call(port, "POST", "/devices", {"name": "Sam's tablet", "profile": sam["id"]})
st, mine = call(port, "POST", "/devices", {"name": "My Pixel"})
check(kid["key"].startswith("sk-dev-") and kid["restricted"] and not mine["restricted"], "devices get their own keys", kid)
check("hash" not in json.dumps(call(port, "GET", "/devices")[1]) and kid["key"] not in open(os.path.join(tmp, "devices.json")).read(),
      "only a hash of each key is kept")
check(as_key(mine["key"], "GET", "/mail")[0] == 200, "the owner's device key works everywhere")
check(as_key(kid["key"], "GET", "/mail")[0] == 403 and as_key(kid["key"], "POST", "/features", {})[0] == 403,
      "a kid's tablet can't reach settings")
check(as_key(kid["key"], "GET", "/health")[0] == 200 and as_key(kid["key"], "GET", "/devices/me")[1]["device"]["person"] == "Sam",
      "but can chat, and knows whose it is")
chat("owner-chat", "my private plans", reply="ok")
st, res = as_key(kid["key"], "POST", "/sync", {"since": 0, "conversations": [
    {"id": "sam-1", "title": "dinosaurs", "created_at": 1, "updated_at": 5}], "messages": [
    {"id": "sam-1-u", "conv_id": "sam-1", "role": "user", "text": "tell me about dinosaurs", "created_at": 2, "updated_at": 2},
    {"id": "evil", "conv_id": "owner-chat", "role": "user", "text": "overwrite", "created_at": 9, "updated_at": 9}]})
ids = [c["id"] for c in res["conversations"]]
check(ids == ["sam-1"] and h.chat_private("sam-1"), "a kid's tablet syncs only the kid's own chats (private)", ids)
check(not h.CHATS.db.execute("SELECT 1 FROM messages WHERE id='evil'").fetchone(), "and can't write into anyone else's")
st, res = as_key(kid["key"], "POST", "/chats/owner-chat/reply", {"client": "web"})
check(st == 403, "or reply in them")
st, mine_sync = as_key(mine["key"], "POST", "/sync", {"since": 0})
check(any(c["id"] == "owner-chat" for c in mine_sync["conversations"]), "the owner's own phone sees everything")
call(port, "DELETE", f"/devices/{kid['id']}")
check(as_key(kid["key"], "GET", "/health")[0] in (200,) and as_key(kid["key"], "GET", "/devices/me")[0] == 401,
      "a removed device's key stops working at once")

# ---- signed releases ----------------------------------------------------------------------------------------------
REL = {"manifest": b"aaaa" * 16 + b"  server/stellai_hub.py\n", "sig": b"", "tamper": False}


class GitHub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        if self.path.endswith("/releases/latest"):
            assets = [{"name": "stellai-server-files.sha256", "browser_download_url": base + "/sums"}]
            if REL["sig"]:
                assets.append({"name": "stellai-server-files.sha256.sig", "browser_download_url": base + "/sig"})
            data = json.dumps({"tag_name": "v9.9.9", "assets": assets}).encode()
        elif self.path == "/sums":
            data = REL["manifest"] + (b"x" if REL["tamper"] else b"")
        elif self.path == "/sig":
            data = REL["sig"]
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


gh = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
threading.Thread(target=gh.serve_forever, daemon=True).start()
h.API_BASE = f"http://127.0.0.1:{gh.server_address[1]}"
tag, sums = h.latest_release("x/y")
check(tag == "v9.9.9" and sums, "without a release key, releases are taken as before")
st, made = call(port, "POST", "/security/release-key", {"make": True})
check(st == 200 and made["public"] == h.release_public_key() and len(base64.b64decode(made["secret"])) == 32,
      "a release key can be made; its public half is pinned", made.get("public"))


def refused():
    try:
        h.latest_release("x/y")
        return ""
    except RuntimeError as e:
        return str(e)


check("isn't signed" in refused(), "then an unsigned release is refused")
sums_file = os.path.join(tmp, "stellai-server-files.sha256")
open(sums_file, "wb").write(REL["manifest"])
p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "sign_release.py"), sums_file], capture_output=True,
                   text=True, env=dict(os.environ, RELEASE_SIGNING_KEY=made["secret"]))
REL["sig"] = open(sums_file + ".sig", "rb").read() if p.returncode == 0 else b""
check(p.returncode == 0 and REL["sig"], "tools/sign_release.py signs the checksum list (as GitHub Actions will)",
      p.stdout + p.stderr)
check(refused() == "", "a release signed with the key is taken")
REL["tamper"] = True
check("doesn't match" in refused(), "a changed checksum list is refused")
REL["tamper"] = False
# the StellAI window (Linux) checks the same way, with the installed hub's own code
pdir = tempfile.mkdtemp()
shutil.copy(os.path.join(SERVER, "stellai_hub.py"), pdir)
with open(os.path.join(pdir, "release-key.json"), "w") as f:
    json.dump({"public": made["public"]}, f)
os.environ["STELLAI_DIR"] = pdir
spec = importlib.util.spec_from_file_location("panel043", os.path.join(SERVER, "stellai_panel.py"))
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)
sp.API_BASE = h.API_BASE
sp.update_repo = lambda: "x/y"
try:
    ok_tag = sp.latest_release()[0]
except Exception as e:   # noqa: BLE001
    ok_tag = str(e)
REL["tamper"] = True
try:
    sp.latest_release()
    bad = ""
except RuntimeError as e:
    bad = str(e)
REL["tamper"] = False
check(ok_tag == "v9.9.9" and "doesn't match" in bad, "the StellAI window checks signatures too", (ok_tag, bad))
call(port, "POST", "/security/release-key", {"remove": True})
check(not h.release_public_key(), "signatures can be made optional again")

# ---- personality training: what she'd learn from ----------------------------------------------------------------
h._learn_tables()
for i in range(3):
    chat(f"good{i}", f"how do I wire a button to pin {i}?", reply=f"Use a 10k pull-down on pin {i}.")
    h.rate_message(f"good{i}-a", 1)
chat("bad", "what's 2+2", reply="5")
h.rate_message("bad-a", -1)
chat("priv", "secret stuff", reply="noted")
h.rate_message("priv-a", 1)
h.set_chat_private("priv", True)
ts = int(time.time() * 1000) + 100
h.CHATS.sync(0, [], [{"id": "bad-u2", "conv_id": "bad", "role": "user", "text": "no, that's wrong, it's 4", "created_at": ts,
                      "updated_at": ts},
                     {"id": "bad-a2", "conv_id": "bad", "role": "assistant", "text": "You're right: 2+2 is 4.",
                      "created_at": ts + 1, "updated_at": ts + 1}])
h.add_eval_case("correction", "bad", "bad-a", "no, that's wrong, it's 4")
ex = h.training_examples()
texts = [e["messages"][-1]["content"] for e in ex]
check(len(ex) == 4 and "You're right: 2+2 is 4." in texts and "5" not in texts and "noted" not in texts,
      "liked replies and corrected answers are examples; bad replies and private chats aren't", texts)
check(ex[0]["messages"][0]["role"] == "system" and ex[0]["messages"][-2]["role"] == "user", "in chat format")
check(h.guess_base_model("Qwen3-8B-Q4_K_M.gguf") == "Qwen/Qwen3-8B" and
      h.guess_base_model("gemma-3-12b-it-UD-Q4_K_XL.gguf") == "google/gemma-3-12b-it", "the base model is guessed")
txt = h.starseed_text(ex)
check(txt.count("<|endoftext|>") == len(ex) and "Stella: You're right: 2+2 is 4." in txt and "User: " in txt
      and "You are Stella" not in txt and "noted" not in txt,
      "the Starseed export has one chat per example, User/Stella lines, no system prompt, no private chats", txt[:300])
st, raw = call(port, "GET", "/training/export?format=starseed")
check(st == 200 and isinstance(raw, bytes) and raw.decode().count("<|endoftext|>") == 4,
      "the Starseed export downloads as text", raw[:200])
st, raw = call(port, "GET", "/training/export?format=chat")
rows = [json.loads(line) for line in (raw.decode() if isinstance(raw, bytes) else "").splitlines() if line.strip()]
check(st == 200 and len(rows) == 4 and rows[0]["messages"][0]["role"] == "system",
      "the chat-format export downloads as JSONL")
st, r = call(port, "GET", "/training/export?format=pdf")
check(st == 400, "an unknown export format is refused", r)
pairs = h.training_pairs()
check(len(pairs) == 1 and pairs[0]["rejected"] == "5" and pairs[0]["chosen"] == "You're right: 2+2 is 4."
      and pairs[0]["prompt"][-1]["role"] == "user", "a correction becomes a tone pair: rejected vs. chosen", pairs)
st, raw = call(port, "GET", "/training/export?format=pairs")
# one line of JSONL is also valid JSON, so the test helper may have parsed it already
check(st == 200 and (raw.get("chosen") if isinstance(raw, dict) else len(raw.decode().strip().splitlines()) == 1),
      "tone pairs download as JSONL", str(raw)[:200])
st, r = call(port, "POST", "/training/export", {"format": "starseed"})
check(st == 200 and r["examples"] == 4 and os.path.isfile(r["path"]) and r["path"].endswith(".txt"),
      "the export can be saved on the server for Starseed", r)
st, r = call(port, "POST", "/training", {"base": "not a name"})
check(st == 400, "a wrong base model name is refused")
st, r = call(port, "POST", "/training/start", {})
check(st == 400 and r["error"], "training explains why it can't start here", r)

# ---- which card trains, on any server ---------------------------------------------------------------------------


class Conf:
    def __init__(self, gpus=""):
        self.gpus = gpus

    def _read_conf(self):
        return {"LLAMA_GPUS": self.gpus}

    def status(self):
        return {"file": "Qwen3-8B-Q4_K_M.gguf"}


def plan_for(gpus, caps, llama_gpus=None, base="Qwen/Qwen3-8B"):
    os.environ["FAKE_GPUS"], os.environ["FAKE_CAPS"] = gpus, caps
    h.SERVER_CONTROL = Conf(llama_gpus) if llama_gpus is not None else None
    try:
        return h.training_plan(base)
    finally:
        os.environ.pop("FAKE_GPUS", None)
        os.environ.pop("FAKE_CAPS", None)
        h.SERVER_CONTROL = None


check(h.model_billions("Qwen3-30B-A3B-Q4_K_M.gguf") == 30 and h.model_billions("Qwen/Qwen3-8B") == 8 and
      h.model_billions("gemma-3-12b-it") == 12, "model sizes are read from their names")
p = plan_for("0, 15000, 15360, Tesla T4", "0, 7.5")
check(p["ok"] and p["pause"] and p["dtype"] == "float16" and 15 <= p["max_b"] <= 19 and "second card" in p["text"],
      "one Tesla T4: float16, her model pauses, up to about 18B, and a second card is suggested", p["text"])
p = plan_for("0, 6000, 15360, Tesla T4\n1, 15000, 15360, Tesla T4", "0, 7.5\n1, 7.5", llama_gpus="0")
check(p["ok"] and not p["pause"] and p["gpu"] == 1 and "keeps answering" in p["text"],
      "two T4s with her model on the first: training uses the second and she keeps answering", p["text"])
p = plan_for("0, 6000, 15360, Tesla T4\n1, 6000, 15360, Tesla T4", "0, 7.5\n1, 7.5", llama_gpus="")
check(p["ok"] and p["pause"] and "LLAMA_GPUS" in p["text"],
      "two cards both holding her model: it pauses, and says how to keep one free", p["text"])
p = plan_for("0, 20000, 24576, NVIDIA GeForce RTX 3090", "0, 8.6")
check(p["ok"] and p["dtype"] == "bfloat16", "newer cards use bfloat16", p)
p = plan_for("0, 5000, 6144, NVIDIA GeForce GTX 1660", "0, 7.5")
check(not p["ok"] and "up to about 4.5B" in p["text"], "a 6 GB card says an 8B model is too big, and what fits",
      p["text"])
check(plan_for("0, 5000, 6144, NVIDIA GeForce GTX 1660", "0, 7.5", base="Qwen/Qwen3-4B")["ok"],
      "and trains a 4B model")
p = plan_for("0, 3000, 4096, Quadro K2200", "0, 5.0")
check(not p["ok"] and "too old" in p["text"], "cards too old for 4-bit training are named", p["text"])
st, r = call(port, "GET", "/training")
check("plan" in r and r["plan"]["cards"], "the settings show the plan and every card", r.get("plan"))

# ---- testing a new model before keeping it ------------------------------------------------------------------------


class Control:
    def __init__(self):
        self.current, self.switches = "small", []
        self.conf, self.pid_file = os.path.join(tmp, "model.conf"), os.path.join(tmp, "llama.pid")

    def catalog(self):
        return [{"key": k, "label": k.title(), "installed": True, "current": k == self.current} for k in ("small", "big")]

    def switch(self, key):
        self.switches.append(key)
        self.current = key
        return f"switching to {key}"

    def status(self):
        return {"model": self.current, "file": self.current + ".gguf"}


ctl = Control()
h.SERVER_CONTROL = ctl
h._llama_model_name = lambda: ctl.current
SCORES = {"small": (8, 10), "big": (5, 10)}
h.run_evals = lambda lane="fast": {"passed": SCORES[ctl.current][0], "total": SCORES[ctl.current][1],
                                   "model": ctl.current}
for i in range(3):
    h.add_eval_case("good", f"good{i}", f"good{i}-a")
h._wait_for_model_name = lambda old, timeout=900: ctl.current
msg = h.guarded_switch("big")
check(wait_for(lambda: (h.MODEL_GUARD["job"] or {}).get("finished")), "a model switch is checked in the background", msg)
check(ctl.switches == ["big", "small"] and h.MODEL_GUARD["job"]["stage"] == "rolled_back" and ctl.current == "small",
      "a new model that does worse is switched back", h.MODEL_GUARD["job"])
SCORES["big"] = (8, 10)
ctl.switches.clear()
h.guarded_switch("big")
wait_for(lambda: (h.MODEL_GUARD["job"] or {}).get("finished"))
check(ctl.switches == ["big"] and h.MODEL_GUARD["job"]["stage"] == "done", "one that does as well is kept",
      h.MODEL_GUARD["job"])
check(any(a["title"] == "Kept the old model" for a in h.alerts_since(0)), "with an alert either way")
h.SERVER_CONTROL = None

# ---- numbered database steps --------------------------------------------------------------------------------------
check(h.schema_version() == h.MIGRATIONS[-1][0], "the database steps ran at start", h.schema_version())
idx = {r[0] for r in h.CHATS.db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
check("messages_conv_time" in idx, "step 1 added its indexes")
check(h.run_migrations() == [], "and don't run twice")

# ---- the restore test -------------------------------------------------------------------------------------------
h.backup_now()
r = h.restore_check()
check(r["ok"] and r["chats"] >= 5, "the newest backup restores, and is checked", r)
bad_zip = os.path.join(h.BACKUP["dir"], "stellai-backup-2099-01-01_0000.zip")
with zipfile.ZipFile(bad_zip, "w") as z:
    z.writestr("chats.db", b"not a database")
r = h.restore_check(bad_zip)
check(not r["ok"] and any(p["title"] == "Restore test failed" for p in h.problems_list()["problems"]),
      "a broken backup is noticed (an alert and a problem)", r)
os.remove(bad_zip)

# ---- encrypted off-site copies --------------------------------------------------------------------------------------
if h.offsite_crypto_ok():
    nas = tempfile.mkdtemp()
    st, r = call(port, "POST", "/backups/offsite", {"kind": "folder", "folder": nas, "passphrase": "short"})
    check(st == 400, "a short passphrase is refused")
    st, r = call(port, "POST", "/backups/offsite", {"kind": "folder", "folder": nas,
                                                    "passphrase": "correct horse battery staple"})
    check(st == 200 and r["configured"] and "correct horse" not in open(os.path.join(tmp, "offsite.json")).read(),
          "an off-site folder can be set up", r)
    st, r = call(port, "POST", "/backups/offsite/now", {})
    enc = [f for f in os.listdir(nas) if f.endswith(".zip.enc")]
    check(st == 200 and enc, "a copy goes there", (r, enc))
    raw = open(os.path.join(nas, enc[0]), "rb").read()
    check(raw.startswith(h.OFFSITE_MAGIC) and b"chats.db" not in raw, "encrypted")
    out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "decrypt_backup.py"), os.path.join(nas, enc[0])],
                         capture_output=True, text=True,
                         env=dict(os.environ, STELLAI_BACKUP_PASSPHRASE="correct horse battery staple"))
    plain = os.path.join(nas, enc[0][:-4])
    check(out.returncode == 0 and zipfile.ZipFile(plain).testzip() is None and "chats.db" in zipfile.ZipFile(plain).namelist(),
          "tools/decrypt_backup.py opens it on any computer", out.stdout + out.stderr)
    out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "decrypt_backup.py"), os.path.join(nas, enc[0])],
                         capture_output=True, text=True, env=dict(os.environ, STELLAI_BACKUP_PASSPHRASE="wrong passphrase!!"))
    check(out.returncode != 0 and "wrong passphrase" in out.stdout + out.stderr, "not with the wrong passphrase")
    data = bytearray(raw)
    data[-5] ^= 1
    open(os.path.join(nas, "x.zip.enc"), "wb").write(bytes(data))
    try:
        h.offsite_decrypt(os.path.join(nas, "x.zip.enc"), os.path.join(nas, "x.zip"), "correct horse battery staple")
        changed = False
    except ValueError:
        changed = True
    check(changed, "a changed copy is refused")
    # to another StellAI server (here: itself)
    st, r = call(port, "POST", "/backups/offsite", {"kind": "server", "server": f"http://127.0.0.1:{port}", "server_key": "s"})
    st, r = call(port, "POST", "/backups/offsite/now", {})
    got = [f for d in os.listdir(h.BACKUP["dir"]) if d.startswith("from-")
           for f in os.listdir(os.path.join(h.BACKUP["dir"], d))]
    check(st == 200 and any(f.endswith(".zip.enc") for f in got), "or to another StellAI server", (r, got))
    call(port, "POST", "/backups/offsite", {"kind": ""})
else:
    print("skipped: off-site copies (pip install cryptography)")

# ---- problems and what's outdated ----------------------------------------------------------------------------------
h.problem_note("tool", "Blender didn't answer", "token=abcdef123456 at line 3")
h.problem_note("tool", "Blender didn't answer", "again")
items = [p for p in h.problems_list()["problems"] if p["title"] == "Blender didn't answer"]
check(len(items) == 1 and items[0]["count"] == 2, "the same problem counts up instead of filling the list", items)
check("abcdef123456" not in json.dumps(h.problems_list()) and "[removed]" in h.redact_secrets("Bearer abcdefghijkl"),
      "keys and tokens are removed")
st, r = call(port, "POST", "/problems/crash", {"error": "NullPointerException: x", "stack": "at ChatEngine.kt:42",
                                               "version": "0.43.0", "device": "Pixel 8a", "android": "16"})
st, pl = call(port, "GET", "/problems")
check(any(p["source"] == "app" and "NullPointerException" in p["title"] for p in pl["problems"]),
      "the phone app's crashes show up", pl["problems"][:2])
call(port, "POST", f"/problems/{items[0]['id']}/clear", {})
check(not any(p["title"] == "Blender didn't answer" for p in call(port, "GET", "/problems")[1]["problems"]),
      "a problem can be cleared")
h._gh_latest = lambda repo: ("b5200", f"https://github.com/{repo}/releases", "2026-12-01")
h._llama_build_number = lambda: 4800
st, o = call(port, "POST", "/outdated/check", {})
llama = next(i for i in o["items"] if i["name"].startswith("llama.cpp"))
check(llama["behind"] and "400 builds behind" in llama["note"], "an old llama.cpp is noticed", llama)
check(any(a["title"] == "Some parts are behind" for a in h.alerts_since(0)), "with one alert")

gh.shutdown()
fl.terminate()
web.server_close()
done()
