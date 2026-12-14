"""0.62: packs (every adapter she wears, each with its own strength), the character graft (trained on the Base
model, added onto the one she runs), pack compression, bitsandbytes' 8-bit optimizer, and MergeKit imports."""
import json
import os
import random
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()
MODEL = "Qwen3-8B-Q4_K_M.gguf"

# ---- a stand-in for her model's /lora-adapters ----------------------------------------------------------------------
LOADED = {"list": [], "set": None}


class FakeLlama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/lora-adapters"):
            return self._send([{"id": i, "path": p, "scale": 1.0} for i, p in enumerate(LOADED["list"])])
        return self._send({"status": "ok"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        if self.path.startswith("/lora-adapters"):
            LOADED["set"] = body
            return self._send({"success": True})
        return self._send({"choices": [{"message": {"content": "ok"}}]})


fl = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
threading.Thread(target=fl.serve_forever, daemon=True).start()
h.LLAMA_URL = f"http://127.0.0.1:{fl.server_address[1]}"

# ---- a stand-in for the Linux model control (model.conf in a throw-away ~/llm) --------------------------------------
llm = os.path.join(tmp, "llm")
os.makedirs(llm)
old_adapter = os.path.join(llm, "stella-personality-old.gguf")
open(old_adapter, "wb").write(b"x" * 2048)
conf_path = os.path.join(llm, "model.conf")
open(conf_path, "w").write(f'MODEL_FILE="{llm}/{MODEL}"\nMODEL_LABEL="Qwen3 8B"\nLORA_FILE="{old_adapter}"\n'
                           f'LORA_FOR="{MODEL}"\n')


class FakeControl:
    conf = conf_path
    pid_file = os.path.join(llm, "llama.pid")

    def _read_conf(self):
        out = {}
        for line in open(self.conf):
            if "=" in line:
                k, v = line.strip().split("=", 1)
                out[k] = v.strip('"')
        return out

    def status(self):
        return {"file": MODEL}


h.SERVER_CONTROL = FakeControl()
switch = os.path.join(llm, ".switch-model")


def packs_list():
    p = os.path.join(llm, "packs.list")
    return [ln.split("\t") for ln in open(p).read().splitlines()] if os.path.exists(p) else []


# ---- the single adapter of 0.43–0.61 becomes a pack ---------------------------------------------------------------
h._migrate_lora_file()
conf = h.SERVER_CONTROL._read_conf()
st, r = call(port, "GET", "/packs")
check(st == 200 and len(r["packs"]) == 1 and r["packs"][0]["kind"] == "personality" and r["packs"][0]["fits"]
      and r["packs"][0]["on"] and r["packs"][0]["dose"] == 1.0, "her old trained personality is now a pack", r)
check(conf.get("LORA_FILE") == "" and conf.get("MODEL_LABEL") == "Qwen3 8B", "model.conf no longer holds it (the rest "
      "is kept)", conf)
check(packs_list() == [[MODEL, "1.0", old_adapter]], "packs.list tells the launcher to load it", packs_list())
h._migrate_lora_file()
check(len(h._packs()) == 1, "migrating twice doesn't make two packs")
st, r = call(port, "GET", "/training")
check(r["adapter"]["active"] and r["adapter"]["pack"] == h._packs()[0]["id"], "Personality training still shows it on")

# ---- adding, strength, on/off, delete ---------------------------------------------------------------------------
os.makedirs(h.packs_dir(), exist_ok=True)
src = os.path.join(tmp, "imported.gguf")
open(src, "wb").write(b"y" * 4096)
kept = h._keep_pack_file(src, "imported")
check(kept.startswith(h.packs_dir()) and os.path.isfile(kept), "a pack's file is kept in the packs folder")
if os.path.exists(switch):
    os.remove(switch)
pk = h.pack_add(kept, "imported", name="Pirate talk", dose=0.5, on=False)
check(os.path.exists(switch), "a new pack reloads her model once")
check([MODEL, "0", kept] in packs_list(), "an off pack is loaded at strength 0 (so it turns on without a restart)",
      packs_list())
LOADED["list"] = [old_adapter, kept]
os.remove(switch)
st, r = call(port, "POST", f"/packs/{pk['id']}", {"on": True, "dose": 0.7})
check(st == 200 and r["live"] and not os.path.exists(switch), "turning it on changes the strength live", r)
check(sorted((x["id"], x["scale"]) for x in LOADED["set"]) == [(0, 1.0), (1, 0.7)], "each loaded pack gets its "
      "strength, matched by file", LOADED["set"])
check([MODEL, "0.7", kept] in packs_list(), "and packs.list keeps it for the next start")
st, r = call(port, "POST", f"/packs/{pk['id']}", {"dose": 9})
check(st == 200 and next(p for p in r["packs"] if p["id"] == pk["id"])["dose"] == 2.0, "strength stops at 2")
st, r = call(port, "POST", f"/packs/{pk['id']}", {"dose": "lots"})
check(st == 400, "a strength must be a number", r)
st, r = call(port, "POST", "/packs/0123456789", {"on": True})
check(st == 400, "an unknown pack is refused", r)
LOADED["list"] = [old_adapter]
st, r = call(port, "POST", f"/packs/{pk['id']}", {"dose": 1.0})
check(st == 200 and not r["live"] and os.path.exists(switch), "a pack her model hasn't loaded yet reloads it instead")
h._apply_scales({pk["id"]: 0.0})
check(LOADED["set"] == [{"id": 0, "scale": 1.0}], "a test strength (override) leaves the others as they are")
other = h.pack_add(h._keep_pack_file(src, "imported"), "imported", model="Llama-3.1-8B.Q4.gguf", reload=False)
st, r = call(port, "GET", "/packs")
check(not next(p for p in r["packs"] if p["id"] == other["id"])["fits"], "a pack made for another model doesn't fit")
comma = os.path.join(h.packs_dir(), "bad,name.gguf")
open(comma, "wb").write(b"z")
bad = h.pack_add(comma, "imported", reload=False)
check(not any(ln[2] == comma for ln in packs_list()), "a file name the launcher can't pass safely is left out")
h.pack_delete(bad["id"], reload=False)
st, r = call(port, "DELETE", f"/packs/{pk['id']}")
check(st == 200 and not os.path.exists(kept) and all(p["id"] != pk["id"] for p in r["packs"]),
      "deleting a pack removes its file too", r)
h.pack_delete(other["id"], reload=False)
check(os.path.exists(old_adapter), "a pack file outside the packs folder is never deleted by mistake")
st, r = call(port, "POST", "/training/off", {})
check(st == 200 and not r["adapter"]["active"] and not h._packs()[0]["on"], "Turn it off switches the personality "
      "pack off (it's kept)")

# ---- compression (GraftLLM-style): each layer keeps the rank it needs ---------------------------------------------
try:
    import numpy as np
except ImportError:
    np = None
if np is not None:
    rng = np.random.default_rng(3)
    U = rng.standard_normal((128, 4))
    V = rng.standard_normal((4, 96))
    B = np.hstack([U, 1e-4 * rng.standard_normal((128, 12))])       # rank 16, really about 4
    A = np.vstack([V, rng.standard_normal((12, 96))])
    scale = 2.0
    A2, B2, k = h.pack_compress_pair(A, B, scale, 0.999, np.linalg)
    full = scale * B @ A
    back = (B2 @ A2) / k                                             # how llama.cpp applies it (alpha 1 / rank k)
    err = np.linalg.norm(back - full) / np.linalg.norm(full)
    check(k == 4 and A2.shape == (4, 96) and B2.shape == (128, 4), "a change that's really rank 4 is cut to 4", k)
    check(err < 1e-3, "and still does the same thing", err)
    A3, B3, k3 = h.pack_compress_pair(A, B, scale, 1.0, np.linalg)
    check(k3 == 16 and np.allclose((B3 @ A3) / k3, full), "keeping everything is exact")
    check(h.pack_rank_needed([3.0, 1.0, 0.0], 0.9) == 1 and h.pack_rank_needed([1.0, 1.0], 0.9) == 2,
          "the rank needed follows the energy kept")
else:
    print("no numpy: compression math skipped")

# ---- the graft scripts --------------------------------------------------------------------------------------------
compile(h.GRAFT_SCRIPT, "graft.py", "exec")
g = h.GRAFT_SCRIPT
check("PagedAdamW8bit" in g and "PagedAdamW8bit" in h.TRAIN_SCRIPT, "both trainers use bitsandbytes' paged 8-bit "
      "AdamW (with a fallback)")
check("load_in_4bit=True" in g and 'args["base"]' in g and 'args["instruct"]' in g, "the graft trains on the Base "
      "model in 4-bit, with her chat format from the Instruct one")
check('set_adapter(["docs", "voice"])' in g and '".voice." in n' in g, "how-she-talks trains on top of who-she-is")
pen = g[g.index("def spectral_penalty("):g.index("def train(")]
check("vecs[i] = v" in pen and "qr(" not in pen and "svd" not in pen,
      "a spectral penalty keeps each pack's change small, without a QR (no gradient when B starts at zero)")
check("def pack_compress_pair" in g and "rank_pattern" in g and "lora_alpha=1" in g, "both packs are compressed "
      "per layer")
check('args["energy_attn"]' in g and 'args["energy_mlp"]' in g, "attention and feed-forward layers get their own "
      "energy")

# ---- writing the material ---------------------------------------------------------------------------------------
seen = set()
check(h.graft_keep("Stella watched the build crawl along. " * 10, seen), "a good document is kept")
check(not h.graft_keep("Stella watched the build crawl along. " * 10, seen), "a repeat isn't")
check(not h.graft_keep("Too short.", set()), "a short one isn't")
check(not h.graft_keep(("As an AI language model, I have feelings about stars. " * 6), set()), "an off-character "
      "one isn't")
qs = h.graft_questions(30, random.Random(1))
check(len(qs) == 30 and len(set(qs)) > 15, "there are enough everyday questions to answer in character", qs[:5])

# ---- character settings and gates --------------------------------------------------------------------------------
st, r = call(port, "GET", "/character")
check(st == 200 and "honest" in r["sheet"] and r["docs"] == 150 and r["chats"] == 200 and r["sweep"],
      "a starting character sheet and sizes", {k: r.get(k) for k in ("docs", "chats", "sweep")})
st, r = call(port, "POST", "/character", {"sheet": "nice"})
check(st == 400, "a one-word character sheet is refused", r)
st, r = call(port, "POST", "/character", {"graft_base": "not a name"})
check(st == 400, "a bad Base model name is refused", r)
call(port, "POST", "/training", {"base": "Qwen/Qwen3-8B"})
st, r = call(port, "POST", "/character", {"sheet": "Stella is curious and kind, and says what she thinks, gently.",
                                          "docs": 9999, "chats": 1})
check(st == 200 and r["docs"] == 600 and r["chats"] == 40 and r["graft_base_guess"] == "Qwen/Qwen3-8B-Base",
      "sizes stay in range, and the Base model is guessed from hers", {k: r.get(k) for k in ("docs", "chats",
                                                                                              "graft_base_guess")})
st, r = call(port, "POST", "/character/graft", {})
check(st == 400 and r.get("error"), "the graft says what's missing before it starts", r)

# ---- MergeKit ----------------------------------------------------------------------------------------------------
check("mergekit" in h.DEPS and h.DEPS["mergekit"]["needs"] == ["uv"], "MergeKit installs from the setup checklist")
check(h.MERGEKIT_PACKAGES == ["mergekit==0.1.5"], "a pinned MergeKit version")
for body, why in (({"model": "x", "base": "Qwen/Qwen3-8B"}, "a bad fine-tune name"),
                  ({"model": "Qwen/Qwen3-8B", "base": "Qwen/Qwen3-8B"}, "the same model twice"),
                  ({"model": "a/b", "base": "Qwen/Qwen3-8B", "rank": 7}, "an odd rank")):
    st, r = call(port, "POST", "/packs/import", body)
    check(st == 400, f"an import with {why} is refused", r)
st, r = call(port, "POST", "/packs/import", {"model": "someone/Qwen3-8B-pirate", "base": "Qwen/Qwen3-8B"})
check(st == 400 and "MergeKit" in r.get("error", ""), "an import asks for MergeKit first", r)

# ---- the launcher loads every pack for the running model, in either llama.cpp syntax -------------------------------
import shutil
import subprocess
if shutil.which("bash"):
    from helpers import linux_launcher_dir
    for help_text, want in (("--lora-scaled FNAME:SCALE,...", "new"), ("--lora-scaled FNAME SCALE", "old")):
        fake = ('[[ "$1" == --help ]] && { echo "usage: ' + help_text + '"; exit 0; }\n'
                'echo "ARGS: $*"\nexit 1\n')
        d = linux_launcher_dir(fake)
        a, b = os.path.join(d, "a.gguf"), os.path.join(d, "b.gguf")
        open(a, "w").write("x")
        open(b, "w").write("x")
        open(os.path.join(d, "packs.list"), "w").write(f"model.gguf\t1.0\t{a}\nmodel.gguf\t0\t{b}\n"
                                                      f"other.gguf\t1.0\t{a}\n")
        env = dict(os.environ, STELLAI_RETRY_DELAY="0", STELLAI_LLAMA_REPO="file:///nonexistent",
                   STELLAI_WHISPER_REPO="file:///nonexistent")
        p = subprocess.run([os.path.join(d, "start-server-network.sh")], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, env=env, timeout=120, cwd=d)
        line = next((ln for ln in p.stdout.splitlines() if ln.startswith("ARGS:")), "")
        if want == "new":
            check(f"--lora-scaled {a}:1.0,{b}:0 " in line + " " and "other" not in line, "the newest llama.cpp gets "
                  "every pack for this model as FILE:STRENGTH", line)
        else:
            check(f"--lora-scaled {a} 1.0 --lora-scaled {b} 0" in line, "older llama.cpp gets one --lora-scaled per "
                  "pack", line)
        check("Her packs: 2" in p.stdout, "the launcher says how many packs it loaded", p.stdout[-400:])
else:
    print("no bash: launcher check skipped")

# ---- backups --------------------------------------------------------------------------------------------------------
check("packs.json" in h.SETTINGS_IN_BACKUP and "character.json" in h.SETTINGS_IN_BACKUP, "the pack list and her "
      "character sheet are backed up")
done()
