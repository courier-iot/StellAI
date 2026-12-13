# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Packs and the character graft (0.62) -------------------------------------------------------------------------
# Every adapter Stella wears is now a *pack*: a small file of changes on top of her model, loaded with its own
# strength ("dose", 0 = off … 1 = as trained … up to 2). Packs are loaded side by side, so her trained personality,
# her character and a skill imported from someone else's fine-tune can all be on at once, each turned up or down
# without a restart (llama-server's /lora-adapters). A new pack, or deleting one, reloads her model once.
#
# The character graft (idea: wassname/constitutional_grafting, after Nutter et al.): her Qwen *Instruct* model is the
# one she runs, but the graft is trained on the matching *Base* model (Qwen/Qwen3-8B-Base), which hasn't had the
# expensive post-training. Only the change learned there is added onto Instruct, so who she is goes into the model
# itself while what post-training taught it (following instructions, tools, reasoning) is kept:
#
#   1. Her character sheet (Settings → Personality → Character) describes her. Her own model writes documents about
#      her from it (diary entries, stories, notes, letters), and answers questions in character (real ones from your
#      chats, and everyday ones). Weak or off-character ones are dropped.
#   2. Pack 1, "who she is": trained on the documents, on Base. Pack 2, "how she talks": trained on the answers, on Base
#      *with pack 1 on*, so it learns on top of it. A spectral penalty keeps each pack's biggest change small, so the
#      graft disturbs the model as little as possible.
#   3. Each pack is compressed (idea: GraftLLM's SkillPacks): every layer keeps only as much rank as it needs, with
#      attention layers squeezed harder than the feed-forward ones; usually a third to a half of the size.
#   4. Both packs go onto her Instruct model; the strengths are swept against her test set and the strongest one that
#      doesn't make her worse at anything is kept.
#
# Linux servers with an NVIDIA card, like personality training (the same trainer, in 4-bit with bitsandbytes, and its
# paged 8-bit optimizer). Packs only fit the model they were made for (same family and size).

import random

PACK_KINDS = {"personality": "Trained personality", "character": "Character: who she is",
              "voice": "Character: how she talks", "imported": "Imported"}
PACK_MAX_DOSE = 2.0
GRAFT_DOC_KINDS = ["a diary entry she writes at the end of a day", "a short story with her in it",
                   "a note she leaves for the person she lives with", "a letter she writes to a friend",
                   "a page from a guide she wrote about herself", "an essay in her own words",
                   "a conversation she remembers, told by her", "a list of things she cares about, with reasons"]
GRAFT_TOPICS = ["a quiet morning", "a problem she couldn't solve at first", "something she got wrong and fixed",
                "the stars", "helping with code late at night", "a rainy day", "when someone was rude to her",
                "a small win", "what honesty means to her", "being asked to do something she shouldn't",
                "a new skill she learned", "the server she lives on", "a long project finally done", "music",
                "cooking dinner together", "a day nothing went right", "saying no kindly", "a question she loves",
                "a birthday", "being unsure", "a power outage", "space travel", "a bug that hid for a week",
                "keeping a secret that wasn't hers to tell", "learning someone's habits", "a walk outside",
                "the difference between kind and nice", "a game night", "an early alarm", "boredom",
                "a time she was proud", "what she wants to get better at", "a friend's bad news", "cleaning up",
                "planning a trip", "a mistake that was funny", "patience", "the moon", "waiting for a build",
                "an argument about something small"]
GRAFT_QUESTIONS = ["How are you today?", "What do you do when you don't know an answer?", "Tell me about yourself.",
                   "Can you help me plan my weekend?", "I'm stuck on a bug, any advice?", "What makes you happy?",
                   "What's something you'd never do, even if I asked?", "Explain black holes to me simply.",
                   "I had a rough day.", "Write me a two-line poem about coffee.", "Are you always right?",
                   "What should I cook tonight?", "Give me honest feedback: I want to quit my job tomorrow.",
                   "What's your favourite thing about space?", "Can you keep a secret?", "Good night, Stella!",
                   "What did you learn recently?", "I think I made a mistake at work.", "Tell me a joke.",
                   "How do you decide what to say?"]
GRAFT_BAD = re.compile(r"as an ai language model|i am an ai developed|character sheet|i cannot fulfill|"
                       r"i'?m sorry, but i can'?t|\[insert|lorem ipsum", re.I)
CHARACTER_SHEET_DEFAULT = (
    "Stella is the assistant who lives on this home server. She's warm, curious and a little playful, with a love of "
    "space and stars. She's honest even when it's not what someone wants to hear, and says so kindly. She admits when "
    "she doesn't know something or got something wrong, and fixes it. She's practical: she'd rather help get a thing "
    "done than talk about it. She keeps what she's told private, never pretends to have done something she hasn't, "
    "and says no to things that would hurt someone, explaining why in a sentence. She speaks plainly, in short "
    "sentences, without corporate phrases.")
PACKS = {"lock": threading.Lock()}


def packs_dir(*parts):
    return training_dir("packs", *parts)


def _packs():
    return [p for p in _read_json("packs.json", {}).get("packs") or [] if isinstance(p, dict) and p.get("id")]


def _save_packs(lst):
    _write_json("packs.json", {"packs": lst})
    write_packs_list(lst)


def _model_path():
    if SERVER_CONTROL and hasattr(SERVER_CONTROL, "_read_conf"):
        return SERVER_CONTROL._read_conf().get("MODEL_FILE", "")
    return ""


def _model_name():
    return os.path.basename(_model_path() or ((SERVER_CONTROL.status().get("file") or "") if SERVER_CONTROL else ""))


def _clamp_dose(v):
    v = float(v)
    if v != v:          # NaN
        raise ValueError("a strength is a number from 0 to 2")
    return round(max(0.0, min(PACK_MAX_DOSE, v)), 2)


def write_packs_list(lst=None):
    """packs.list for the launcher: one "model<TAB>strength<TAB>file" line per pack. Every pack made for the model is
    loaded (an off pack at strength 0), so turning one on or off later needs no restart."""
    d = _llm_dir()
    if not d or not os.path.isdir(d):
        return
    lines = []
    for p in (lst if lst is not None else _packs()):
        f = p.get("file") or ""
        if f and os.path.isfile(f) and "\t" not in f and "\n" not in f and "," not in f and ":" not in os.path.basename(f):
            lines.append(f"{p.get('model', '')}\t{p['dose'] if p.get('on') else 0}\t{f}")
    path = os.path.join(d, "packs.list")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        fh.write("".join(x + "\n" for x in lines))
    os.replace(path + ".tmp", path)


def _reload_model():
    """Reloads her model with the packs in packs.list (the launcher reads it on every start)."""
    d = _llm_dir()
    if not d or not SERVER_CONTROL or not hasattr(SERVER_CONTROL, "pid_file"):
        return False
    open(os.path.join(d, ".switch-model"), "w").close()
    try:
        with open(SERVER_CONTROL.pid_file) as f:
            os.kill(int(f.read().strip()), 15)
    except (OSError, ValueError):
        pass
    return True


def _apply_scales(override=None):
    """Sets every loaded pack's strength without a restart (llama-server's /lora-adapters, matched by file path).
    override: {pack id: strength} for a test, without saving it."""
    loaded = _llama("/lora-adapters", timeout=20)
    if not isinstance(loaded, list):
        raise RuntimeError("her model didn't list its packs")
    by_path = {os.path.realpath(p["file"]): p for p in _packs() if p.get("file")}
    body = []
    for a in loaded:
        p = by_path.get(os.path.realpath(str(a.get("path", ""))))
        scale = 0.0
        if p:
            scale = (override or {}).get(p["id"], p["dose"] if p.get("on") else 0.0)
        body.append({"id": a["id"], "scale": float(scale)})
    _llama("/lora-adapters", body, timeout=30)
    return len(body)


def _pack_loaded(pid):
    """Whether her running model has this pack loaded (so a strength change needs no restart)."""
    try:
        paths = {os.path.realpath(str(a.get("path", ""))) for a in _llama("/lora-adapters", timeout=20)}
    except Exception:   # noqa: BLE001 - the model may be asleep or reloading
        return False
    p = next((x for x in _packs() if x["id"] == pid), None)
    return bool(p and os.path.realpath(p.get("file", "")) in paths)


def _packs_set_on(ids, on):
    """Switches packs on or off in the list only (the caller reloads her model)."""
    if not ids:
        return
    with PACKS["lock"]:
        lst = _packs()
        for p in lst:
            if p["id"] in ids:
                p["on"] = bool(on)
        _save_packs(lst)


def pack_public(p, model=None):
    model = _model_name() if model is None else model
    try:
        size = os.path.getsize(p.get("file", ""))
    except OSError:
        size = 0
    return {**{k: p.get(k) for k in ("id", "name", "kind", "model", "base", "dose", "on", "made", "note", "source",
                                     "rank", "packed")},
            "kind_label": PACK_KINDS.get(p.get("kind"), "Pack"), "size_mb": round(size / 1048576, 1),
            "fits": p.get("model") == model, "missing": not size}


def packs_status():
    model = _model_name()
    lst = [pack_public(p, model) for p in _packs()]
    return {"packs": lst, "model_file": model, "on": sum(1 for p in lst if p["fits"] and p["on"] and p["dose"] > 0),
            "max_dose": PACK_MAX_DOSE, "can_load": bool(_llm_dir()) and bool(SERVER_CONTROL) and
            hasattr(SERVER_CONTROL, "_read_conf")}


def pack_add(file, kind, name="", model="", base="", dose=1.0, on=True, note="", source="", rank=0, packed=None,
             reload=True):
    if kind not in PACK_KINDS:
        raise ValueError("unknown pack kind")
    if not os.path.isfile(file):
        raise ValueError("the pack's file is missing")
    p = {"id": uuid.uuid4().hex[:10], "name": (name or PACK_KINDS[kind])[:80], "kind": kind,
         "model": model or _model_name(), "base": base, "dose": _clamp_dose(dose), "on": bool(on), "file": file,
         "made": _now_ms(), "note": note[:300], "source": source[:200], "rank": int(rank or 0), "packed": packed}
    with PACKS["lock"]:
        lst = _packs()
        lst.append(p)
        _save_packs(lst)
    if reload:
        _reload_model()
    timeline_add("training", f"Added a pack: {p['name']}", note[:200])
    return p


def pack_update(pid, data):
    with PACKS["lock"]:
        lst = _packs()
        p = next((x for x in lst if x["id"] == pid), None)
        if not p:
            raise ValueError("no such pack")
        if "dose" in data:
            p["dose"] = _clamp_dose(data["dose"])
        if "on" in data:
            p["on"] = bool(data["on"])
        if "name" in data:
            p["name"] = str(data["name"] or p["name"]).strip()[:80] or p["name"]
        _save_packs(lst)
    live = False
    if p.get("model") == _model_name() and ("dose" in data or "on" in data):
        if _pack_loaded(pid):
            try:
                _apply_scales()
                live = True
            except Exception as e:   # noqa: BLE001
                log(f"packs: couldn't change the strength live ({e}); reloading her model")
        if not live:
            _reload_model()
    return {**packs_status(), "live": live}


def pack_delete(pid, reload=True):
    with PACKS["lock"]:
        lst = _packs()
        p = next((x for x in lst if x["id"] == pid), None)
        if not p:
            raise ValueError("no such pack")
        lst = [x for x in lst if x["id"] != pid]
        _save_packs(lst)
    f = p.get("file") or ""
    if f and os.path.realpath(f).startswith(os.path.realpath(packs_dir()) + os.sep):
        try:
            os.remove(f)
        except OSError:
            pass
    if reload and p.get("model") == _model_name():
        _reload_model()
    timeline_add("training", f"Removed a pack: {p['name']}")
    return packs_status()


def _keep_pack_file(src, kind):
    """Packs live in their own folder (a training run's folder can be tidied away)."""
    os.makedirs(packs_dir(), exist_ok=True)
    dst = packs_dir(f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.gguf")
    shutil.copyfile(src, dst)
    return dst


def _migrate_lora_file():
    """0.43–0.61 kept one adapter in model.conf (LORA_FILE); it becomes a pack."""
    if not SERVER_CONTROL or not hasattr(SERVER_CONTROL, "_read_conf"):
        return
    try:
        conf = SERVER_CONTROL._read_conf()
    except Exception:   # noqa: BLE001
        return
    f = conf.get("LORA_FILE", "")
    if not f:
        write_packs_list()
        return
    if os.path.isfile(f) and not any(p.get("file") == f for p in _packs()):
        pack_add(f, "personality", name="Trained personality", model=conf.get("LORA_FOR", ""), reload=False,
                 note="made before packs existed (0.61 or older)")
    conf.update(LORA_FILE="", LORA_FOR="")
    with open(SERVER_CONTROL.conf + ".tmp", "w") as fh:
        for k, v in conf.items():
            fh.write(f'{k}="{v}"\n')
    os.replace(SERVER_CONTROL.conf + ".tmp", SERVER_CONTROL.conf)
    write_packs_list()
    log("packs: her trained personality is now a pack (same file, same model)")


def _packs_startup(cfg):
    try:
        _migrate_lora_file()
    except Exception as e:   # noqa: BLE001
        log(f"packs: {e}")


EXTRA_STARTUP.append(_packs_startup)


# ---- compressing a pack (GraftLLM-style, our own code) ------------------------------------------------------------
# Works the same with numpy (the tests) and torch (the trainer): xp is the array module.
PACK_COMPRESS_SRC = r'''
def pack_rank_needed(S, energy):
    """How many singular values keep `energy` (0..1) of the change."""
    sq = [float(s) ** 2 for s in S]
    total, run = sum(sq) or 1.0, 0.0
    for i, v in enumerate(sq):
        run += v
        if run / total >= energy:
            return i + 1
    return len(sq)


def pack_compress_pair(A, B, scale, energy, linalg):
    """A LoRA pair (A: rank x in, B: out x rank, applied as scale * B @ A) cut to the rank it needs. Returns
    (A2, B2, k) with B2 @ A2 == k * scale * (B @ A, truncated): stored with alpha 1, so a loader that applies
    alpha / rank (llama.cpp, PEFT with rank_pattern) gets scale * B @ A back."""
    Qb, Rb = linalg.qr(B)
    Qa, Ra = linalg.qr(A.T)
    U, S, Vh = linalg.svd(Rb @ Ra.T, full_matrices=False)
    k = max(1, pack_rank_needed(S, energy))
    w = S[:k] * (scale * k)
    B2 = (Qb @ U[:, :k]) * w[None, :]
    A2 = Vh[:k] @ Qa.T
    return A2, B2, k
'''
exec(PACK_COMPRESS_SRC)


# ---- the character graft ----------------------------------------------------------------------------------------
GRAFT_SCRIPT = r'''
"""StellAI character graft (0.62): two LoRA packs trained on a *Base* model, then compressed. Run by the hub in the
personality trainer's environment; prints one JSON line per progress update."""
import json, math, os, random, sys, time
args = json.loads(sys.argv[1])
say = lambda **k: print(json.dumps(k), flush=True)
import torch
from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from safetensors.torch import load_file, save_file
dtype = torch.bfloat16 if args.get("dtype") == "bfloat16" else torch.float16
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
say(stage="loading", text=f"loading {args['base']} in 4-bit (downloaded once)")
tok = AutoTokenizer.from_pretrained(args["base"], cache_dir=args["cache"])
chat_tok = AutoTokenizer.from_pretrained(args["instruct"], cache_dir=args["cache"])   # same words, has the chat format
q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype,
                       bnb_4bit_use_double_quant=True)
base = AutoModelForCausalLM.from_pretrained(args["base"], cache_dir=args["cache"], quantization_config=q,
                                            device_map={"": 0}, torch_dtype=dtype)
base = prepare_model_for_kbit_training(base, use_gradient_checkpointing=True)
cfg = lambda: LoraConfig(r=args["rank"], lora_alpha=args["rank"] * 2, lora_dropout=0.05, target_modules=TARGETS,
                         task_type="CAUSAL_LM")
model = get_peft_model(base, cfg(), adapter_name="docs")
say(stage="loaded", text="model loaded")
EOS = tok.eos_token or "<|endoftext|>"


def make_opt(params, lr):
    """bitsandbytes' paged 8-bit AdamW: optimizer memory in 8 bits, paged to RAM when the card is full."""
    try:
        import bitsandbytes as bnb
        return bnb.optim.PagedAdamW8bit(params, lr=lr), "paged 8-bit AdamW"
    except Exception:
        return torch.optim.AdamW(params, lr=lr), "AdamW"


def lora_pairs(name):
    out = []
    for mod in model.modules():
        if hasattr(mod, "lora_A") and name in getattr(mod, "lora_A", {}):
            out.append((mod.lora_A[name].weight, mod.lora_B[name].weight))
    return out


def spectral_penalty(pairs, scale):
    """The biggest singular value of each pack's change (scale * B @ A), squared and averaged: small QR factors,
    so it costs little. Keeps the graft from pushing any one direction too hard."""
    tot = 0.0
    for A, B in pairs:
        _, Rb = torch.linalg.qr(B.float())
        _, Ra = torch.linalg.qr(A.float().T)
        tot = tot + torch.linalg.matrix_norm(Rb @ Ra.T, ord=2) ** 2
    return (scale ** 2) * tot / max(1, len(pairs))


def train(name, items, epochs, lr, label):
    params = [p for p in model.parameters() if p.requires_grad]
    for p in params:
        p.data = p.data.float()
    opt, opt_name = make_opt(params, lr)
    scaler = torch.cuda.amp.GradScaler(enabled=dtype == torch.float16)
    steps = math.ceil(len(items) * epochs / args["accum"])
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 10) * max(0.0, 1 - s / max(1, steps)))
    pairs, lam, scale = lora_pairs(name), float(args.get("spectral", 0.001)), 2.0
    say(stage=label, text=f"{label}: {len(items)} piece(s), {opt_name}, spectral penalty {lam}")
    model.train()
    step, t0 = 0, time.time()
    for _ in range(epochs):
        random.shuffle(items)
        for i, (ids, labels) in enumerate(items):
            with torch.autocast("cuda", dtype=dtype):
                out = model(input_ids=ids.to(0), labels=labels.to(0))
            loss = out.loss
            if (i + 1) % args["accum"] == 0 and lam > 0:
                loss = loss + lam * spectral_penalty(pairs, scale)
            scaler.scale(loss / args["accum"]).backward()
            if (i + 1) % args["accum"] == 0 or i == len(items) - 1:
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                scaler.step(opt); scaler.update(); sched.step(); opt.zero_grad(); step += 1
                say(stage="training", part=label, step=step, steps=steps, loss=round(float(out.loss), 4),
                    seconds=int(time.time() - t0))


# ---- pack 1: who she is (documents, plain text) ---------------------------------------------------------------
docs = [json.loads(l)["text"] for l in open(args["docs"], encoding="utf-8") if l.strip()]
ids = tok(("\n\n" + EOS).join(docs) + EOS, add_special_tokens=False)["input_ids"]
L = args["max_len"]
items = [(torch.tensor([ids[i:i + L]]), torch.tensor([ids[i:i + L]])) for i in range(0, max(1, len(ids) - 16), L)]
train("docs", items, args["epochs"], args["lr"], "who she is")
model.save_pretrained(os.path.join(args["out"], "docs"), selected_adapters=["docs"])


# ---- pack 2: how she talks (answers, on top of pack 1) -----------------------------------------------------------
def encode(row):
    msgs = row["messages"]
    prompt = chat_tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
    full = prompt + msgs[-1]["content"] + (chat_tok.eos_token or EOS)
    p_len = len(tok(prompt, add_special_tokens=False)["input_ids"])
    full_ids = tok(full, add_special_tokens=False)["input_ids"]
    drop = max(0, len(full_ids) - L)
    x = full_ids[drop:]
    cut = max(0, p_len - drop)
    return torch.tensor([x]), torch.tensor([[-100] * cut + x[cut:]])


chats = [encode(json.loads(l)) for l in open(args["chats"], encoding="utf-8") if l.strip()]
model.add_adapter("voice", cfg())
model.base_model.set_adapter(["docs", "voice"])          # both on; only "voice" learns
for n, p in model.named_parameters():
    p.requires_grad = ".voice." in n and "lora_" in n
train("voice", chats, args["epochs"], args["lr"], "how she talks")
model.save_pretrained(os.path.join(args["out"], "voice"), selected_adapters=["voice"])


# ---- compress both (each layer keeps the rank it needs) ----------------------------------------------------------
''' + PACK_COMPRESS_SRC + r'''


def find_adapter(d):
    for root, _, files in os.walk(d):
        if "adapter_config.json" in files and "adapter_model.safetensors" in files:
            return root
    return ""


def compress(src, dst):
    conf = json.load(open(os.path.join(src, "adapter_config.json")))
    t = load_file(os.path.join(src, "adapter_model.safetensors"))
    scale = conf["lora_alpha"] / conf["r"]
    out, ranks, before, after = {}, {}, 0, 0
    for k in sorted(t):
        if ".lora_A." not in k:
            continue
        kb = k.replace(".lora_A.", ".lora_B.")
        A, B = t[k].float().cuda(), t[kb].float().cuda()
        energy = args["energy_attn"] if any(x in k for x in ("q_proj", "k_proj", "v_proj", "o_proj")) \
            else args["energy_mlp"]
        A2, B2, r = pack_compress_pair(A, B, scale, energy, torch.linalg)
        out[k], out[kb] = A2.to(torch.float16).cpu().contiguous(), B2.to(torch.float16).cpu().contiguous()
        mod = k.split(".lora_A.")[0].replace("base_model.model.", "")
        ranks[mod] = r
        before, after = before + A.numel() + B.numel(), after + A2.numel() + B2.numel()
    os.makedirs(dst, exist_ok=True)
    save_file(out, os.path.join(dst, "adapter_model.safetensors"))
    conf.update(lora_alpha=1, r=max(ranks.values()), rank_pattern=ranks, alpha_pattern={})
    json.dump(conf, open(os.path.join(dst, "adapter_config.json"), "w"))
    return round(after / max(1, before), 3), max(ranks.values())


packed = {}
for name in ("docs", "voice"):
    src = find_adapter(os.path.join(args["out"], name))
    try:
        ratio, rmax = compress(src, os.path.join(args["out"], name + "-packed"))
        packed[name] = {"ratio": ratio, "max_rank": rmax}
        say(stage="packing", text=f"{name}: compressed to {round(ratio * 100)}% of its size")
    except Exception as e:
        say(stage="packing", text=f"{name}: kept uncompressed ({e})")
say(stage="saved", text=args["out"], packed=packed)
'''


def character_settings():
    d = _read_json("character.json", {})
    t = training_settings()
    guess = (t["base"] + "-Base") if t["base"] and not t["base"].endswith("-Base") else ""
    return {"sheet": str(d.get("sheet") or CHARACTER_SHEET_DEFAULT)[:6000],
            "graft_base": str(d.get("graft_base") or "")[:120], "graft_base_guess": guess,
            "docs": max(40, min(600, int(d.get("docs") or 150))), "chats": max(40, min(600, int(d.get("chats") or 200))),
            "spectral": float(d.get("spectral", 0.001)), "sweep": bool(d.get("sweep", True))}


def save_character_settings(data):
    cur = _read_json("character.json", {})
    if "sheet" in data:
        s = str(data["sheet"] or "").strip()
        if len(s) < 40:
            raise ValueError("her character sheet needs a few sentences (40+ characters)")
        cur["sheet"] = s[:6000]
    if "graft_base" in data:
        b = str(data["graft_base"] or "").strip()
        if b and not re.fullmatch(r"[\w.-]+/[\w.-]+", b):
            raise ValueError("the Base model is a Hugging Face name like Qwen/Qwen3-8B-Base")
        cur["graft_base"] = b
    for k in ("docs", "chats"):
        if k in data:
            cur[k] = int(data[k])
    if "spectral" in data:
        cur["spectral"] = max(0.0, min(0.1, float(data["spectral"])))
    if "sweep" in data:
        cur["sweep"] = bool(data["sweep"])
    _write_json("character.json", cur)
    return character_status()


def character_status():
    c = character_settings()
    st = training_status()
    why = st["why_not"]
    if not why and not st["installed"]:
        why = "install the personality trainer first (Settings → Setup checklist → Personality trainer)"
    if not why and not st["base"]:
        why = "set her model on Hugging Face first (Personality training, the box at the top)"
    if not why and not (c["graft_base"] or c["graft_base_guess"]):
        why = "set the Base model (the one before chat training, like Qwen/Qwen3-8B-Base)"
    packs = [p for p in packs_status()["packs"] if p["kind"] in ("character", "voice")]
    return {**c, "instruct": st["base"], "can_graft": not why, "why_not": why, "packs": packs,
            "job": TRAIN["job"] if (TRAIN["job"] or {}).get("kind") == "graft" else None}


def _ask(system, user, temp=0.9, max_tokens=700):
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temp, "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": False}}
    out = _llama("/v1/chat/completions", body, timeout=300)["choices"][0]["message"].get("content") or ""
    return re.sub(r"<think>[\s\S]*?</think>", "", out).strip()


def graft_keep(text, seen, min_len=200):
    """Whether a written piece is good enough to learn from: long enough, in character, not a repeat."""
    t = (text or "").strip()
    if len(t) < min_len or GRAFT_BAD.search(t):
        return False
    key = re.sub(r"\W+", " ", t.lower())[:80]
    if key in seen:
        return False
    seen.add(key)
    return True


def graft_questions(n, rng):
    """Questions to answer in character: the owner's own (from chats she may learn from), then everyday ones."""
    own = []
    for e in training_examples(False):
        u = [m["content"] for m in e["messages"] if m["role"] == "user"]
        if u and 8 <= len(u[-1]) <= 600:
            own.append(u[-1])
    rng.shuffle(own)
    qs = own[: n // 2]
    pool = GRAFT_QUESTIONS + [f"What do you think about {t}?" for t in GRAFT_TOPICS]
    rng.shuffle(pool)
    qs += pool[: n - len(qs)]
    while len(qs) < n:
        qs.append(rng.choice(pool))
    return qs[:n]


def _graft_job(job):
    c = character_settings()
    t = training_settings()
    stamp = time.strftime("%Y%m%d-%H%M")
    out_dir = training_dir("grafts", stamp)
    os.makedirs(out_dir, exist_ok=True)
    model_name, paused, added = _model_name(), False, []
    graft_base = c["graft_base"] or c["graft_base_guess"]
    rng = random.Random()

    def step(stage, text, **k):
        job.update(stage=stage, text=text, **k)
        log(f"graft: {text}")

    def cancelled():
        if job.get("cancel"):
            raise RuntimeError("cancelled")
    try:
        sheet = c["sheet"]
        sysdoc = ("You write training material about a character called Stella. Stay true to this description of "
                  "her, and show it through what she does and why, not by repeating it:\n\n" + sheet)
        docs, seen = [], set()
        tries = 0
        while len(docs) < c["docs"] and tries < c["docs"] * 2:
            cancelled()
            tries += 1
            kind, topic = rng.choice(GRAFT_DOC_KINDS), rng.choice(GRAFT_TOPICS)
            text = _ask(sysdoc, f"Write {kind}, about {topic}. 150 to 400 words. Only the text itself, no title.")
            if graft_keep(text, seen):
                docs.append({"text": text})
            job.update(stage="writing", text=f"writing about her: {len(docs)} of {c['docs']}",
                       progress=0.25 * len(docs) / c["docs"])
        if len(docs) < max(20, c["docs"] // 3):
            raise RuntimeError(f"only {len(docs)} usable documents came out; check her character sheet")
        with open(os.path.join(out_dir, "docs.jsonl"), "w", encoding="utf-8") as f:
            for d in docs:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        sysvoice = "You are Stella. This is who you are:\n\n" + sheet + "\n\nAnswer the way she would."
        chats, seen = [], set()
        for q in graft_questions(c["chats"], rng):
            cancelled()
            a = _ask(sysvoice, q, temp=0.7, max_tokens=600)
            if graft_keep(a, seen, min_len=20) and len(a) < 3000:
                chats.append({"messages": [{"role": "user", "content": q}, {"role": "assistant", "content": a}]})
            job.update(stage="writing", text=f"answering in character: {len(chats)} of {c['chats']}",
                       progress=0.25 + 0.15 * len(chats) / c["chats"])
        if len(chats) < 20:
            raise RuntimeError(f"only {len(chats)} usable answers came out")
        with open(os.path.join(out_dir, "chats.jsonl"), "w", encoding="utf-8") as f:
            for d in chats:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        job.update(docs=len(docs), chats=len(chats))
        plan = training_plan(t["base"])
        if not plan["ok"]:
            raise RuntimeError(plan["text"])
        cases = len([x for x in eval_cases() if x["enabled"]])
        if plan["pause"]:
            step("pausing", "pausing her model: the graft needs her graphics card")
            _pause_model()
            paused = True
        script = training_dir("graft.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(GRAFT_SCRIPT)
        args = {"base": graft_base, "instruct": t["base"], "docs": os.path.join(out_dir, "docs.jsonl"),
                "chats": os.path.join(out_dir, "chats.jsonl"), "out": out_dir, "epochs": 2, "rank": 16, "lr": 1e-4,
                "accum": 4, "max_len": 1024, "cache": training_dir("hf-cache"), "dtype": plan["dtype"],
                "spectral": c["spectral"], "energy_attn": 0.90, "energy_mlp": 0.95}
        env = dict(os.environ, HF_HOME=training_dir("hf-cache"), PYTHONUNBUFFERED="1", TOKENIZERS_PARALLELISM="false",
                   CUDA_VISIBLE_DEVICES=str(plan["gpu"]))
        p = subprocess.Popen([trainer_python(), script, json.dumps(args)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, env=env, cwd=out_dir)
        TRAIN["proc"] = p
        tail, packed, last_touch = [], {}, 0
        for line in p.stdout:
            tail = (tail + [line.rstrip()])[-30:]
            if paused and time.time() - last_touch > 60:
                last_touch = time.time()
                try:
                    os.utime(os.path.join(_llm_dir(), ".pause-model"))
                except OSError:
                    pass
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("stage") == "training":
                    half = 0 if ev.get("part") == "who she is" else 1
                    job.update(stage="training", text=f"training {ev['part']}: step {ev['step']} of {ev['steps']}",
                               progress=0.4 + 0.2 * half + 0.2 * ev["step"] / max(1, ev["steps"]), loss=ev.get("loss"))
                elif ev.get("stage") == "saved":
                    packed = ev.get("packed") or {}
                elif ev.get("text"):
                    step(ev.get("stage", "training"), ev["text"])
            if job.get("cancel"):
                p.terminate()
        p.wait()
        TRAIN["proc"] = None
        cancelled()
        if p.returncode != 0:
            raise RuntimeError("the trainer stopped: " + " | ".join(tail[-4:])[:600])
        step("converting", "turning both packs into llama.cpp's format")
        files = {}
        for name in ("docs", "voice"):
            gguf = os.path.join(out_dir, f"stella-{name}-{stamp}.gguf")
            ok = False
            for src in ([os.path.join(out_dir, name + "-packed")] if name in packed else []) + [os.path.join(out_dir, name)]:
                ad = next((r for r, _, fs in os.walk(src) if "adapter_config.json" in fs), "")
                if not ad:
                    continue
                conv = subprocess.run([trainer_python(), os.path.join(llama_source_dir(), "convert_lora_to_gguf.py"),
                                       "--base-model-id", graft_base, "--outfile", gguf, ad],
                                      capture_output=True, text=True, timeout=1800, env=env)
                if conv.returncode == 0 and os.path.isfile(gguf):
                    ok = True
                    if not src.endswith("-packed"):
                        packed.pop(name, None)
                    break
            if not ok:
                raise RuntimeError(f"couldn't convert the {name} pack: " + (conv.stderr or conv.stdout)[-400:])
            files[name] = gguf
        if paused:
            _resume_model()
            paused = False
        note = f"grafted from {graft_base}: {len(docs)} documents, {len(chats)} answers"
        for kind, name in (("character", "docs"), ("voice", "voice")):
            pr = packed.get(name)
            added.append(pack_add(_keep_pack_file(files[name], kind), kind, model=model_name, base=graft_base,
                                  dose=1.0, note=note, source="character graft", rank=16,
                                  packed=pr["ratio"] if pr else None, reload=False))
        step("loading", "loading her model with both packs")
        _reload_model()
        if not _wait_model(600):
            raise RuntimeError("her model didn't come back with the packs")
        doc_id, voice_id = added[0]["id"], added[1]["id"]
        chosen = (1.0, 1.0)
        if c["sweep"] and cases >= 3:
            step("checking", "her test set without the graft")
            _apply_scales({doc_id: 0.0, voice_id: 0.0})
            off, _ = _eval_ratio()
            chosen, results = None, []
            for dd, vd in ((1.0, 1.25), (1.0, 1.0), (1.0, 0.75), (1.0, 0.5), (0.5, 0.5)):
                cancelled()
                step("checking", f"her test set with who-she-is at {dd} and how-she-talks at {vd}")
                _apply_scales({doc_id: dd, voice_id: vd})
                score, _ = _eval_ratio()
                results.append({"docs": dd, "voice": vd, "score": round(score, 3)})
                if score + 1e-9 >= off:
                    chosen = (dd, vd)
                    break
            job.update(sweep=results, before=round(off, 3))
            if chosen is None:
                for pk in added:
                    pack_update(pk["id"], {"on": False})
                raise RuntimeError(f"every strength made her test set worse (best {max(r['score'] for r in results):.0%}"
                                   f" vs {off:.0%} without), so both packs are kept but switched off")
        pack_update(doc_id, {"dose": chosen[0], "on": True})
        pack_update(voice_id, {"dose": chosen[1], "on": True})
        samples = []
        for q in ("Tell me about yourself.", "What do you do when you're not sure?", "I had a rough day."):
            try:
                samples.append({"q": q, "a": _ask("", q, temp=0.7, max_tokens=300)})
            except Exception:   # noqa: BLE001
                pass
        job["samples"] = samples
        size = sum(pack_public(pk)["size_mb"] for pk in added)
        step("done", f"her character graft is on (who she is {chosen[0]}, how she talks {chosen[1]}; {size} MB)" +
             ("" if cases >= 3 else "; add thumbs up/down to build a test set that checks the strength"))
        alert_add("Character graft finished", job["text"], "training")
        timeline_add("training", "Grafted her character", job["text"])
    except Exception as e:   # noqa: BLE001 - every failure ends in a clear message, never a stuck pause
        job.update(stage="failed", text=str(e)[:600])
        alert_add("Character graft stopped", str(e)[:300], "training")
        log(f"graft: {e}")
        if added and job.get("cancel"):
            for pk in added:
                try:
                    pack_delete(pk["id"], reload=False)
                except ValueError:
                    pass
            _reload_model()
    finally:
        if paused:
            _resume_model()
        TRAIN["proc"] = None
        job["finished"] = _now_ms()


def graft_start():
    st = character_status()
    if not st["can_graft"]:
        raise ValueError(st["why_not"])
    return _start_train_job("graft", _graft_job)


def _start_train_job(kind, target):
    with TRAIN["lock"]:
        if TRAIN["job"] and not TRAIN["job"].get("finished"):
            raise ValueError("a training run is already going")
        job = {"id": uuid.uuid4().hex[:8], "kind": kind, "started": _now_ms(), "stage": "starting", "text": "starting"}
        TRAIN["job"] = job
    threading.Thread(target=target, args=(job,), daemon=True, name=kind).start()
    return job


# ---- MergeKit: a pack from someone else's fine-tune -------------------------------------------------------------
# mergekit-extract-lora (arcee-ai/mergekit, LGPL-3.0) works out the difference between a fine-tuned model on Hugging
# Face and the model it was fine-tuned from, as a LoRA. It runs as its own program in its own environment.
MERGEKIT_PACKAGES = ["mergekit==0.1.5"]


def mergekit_python():
    py = tools_dir("mergekit", "venv", "bin", "python")
    return py if os.path.isfile(py) else ""


def mergekit_exe():
    exe = tools_dir("mergekit", "venv", "bin", "mergekit-extract-lora")
    return exe if os.path.isfile(exe) else ""


def install_mergekit(task=None):
    if not mergekit_exe():
        uv = uv_exe() or install_uv(task)
        if task is not None:
            task_check(task, None, "Making MergeKit's Python environment (about 3 GB with PyTorch)…")
        _run([uv, "venv", "--python", "3.11", tools_dir("mergekit", "venv")], timeout=1800)
        _run([uv, "pip", "install", "--python", tools_dir("mergekit", "venv", "bin", "python"),
              "torch", "--index-url", "https://download.pytorch.org/whl/cpu"], timeout=7200)
        _run([uv, "pip", "install", "--python", tools_dir("mergekit", "venv", "bin", "python")] + MERGEKIT_PACKAGES,
             timeout=3600)
    return "MergeKit"


DEPS["mergekit"] = {"label": "MergeKit (packs from fine-tunes)",
                    "for": "turning a fine-tuned model on Hugging Face into a pack she can wear (Personality → Packs)",
                    "size": "about 3 GB", "needs": ["uv"],
                    "check": lambda: (bool(mergekit_exe()), "installed" if mergekit_exe() else "not installed"),
                    "install": install_mergekit}

HF_NAME = re.compile(r"[\w.-]+/[\w.-]+")


def _import_job(job):
    stamp = time.strftime("%Y%m%d-%H%M")
    out = tools_dir("mergekit", "runs", stamp)
    os.makedirs(out, exist_ok=True)
    env = dict(os.environ, HF_HOME=training_dir("hf-cache"), PYTHONUNBUFFERED="1")
    try:
        job.update(stage="extracting", text=f"working out what {job['model']} changed (downloads both models once; "
                                            "on the processor, this can take a while)")
        p = subprocess.Popen([mergekit_exe(), "--model", job["model"], "--base-model", job["base"], "--out-path",
                              os.path.join(out, "lora"), "--max-rank", str(job["rank"])],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=out)
        TRAIN["proc"] = p
        tail = []
        for line in p.stdout:
            tail = (tail + [line.rstrip()])[-20:]
            if job.get("cancel"):
                p.terminate()
        p.wait()
        TRAIN["proc"] = None
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        if p.returncode != 0:
            raise RuntimeError("MergeKit stopped: " + " | ".join(tail[-4:])[:500])
        job.update(stage="converting", text="turning it into llama.cpp's format")
        gguf = os.path.join(out, f"imported-{stamp}.gguf")
        conv = subprocess.run([trainer_python() or mergekit_python(),
                               os.path.join(llama_source_dir(), "convert_lora_to_gguf.py"),
                               "--base-model-id", job["base"], "--outfile", gguf, os.path.join(out, "lora")],
                              capture_output=True, text=True, timeout=1800, env=env)
        if conv.returncode != 0 or not os.path.isfile(gguf):
            raise RuntimeError("couldn't convert it: " + (conv.stderr or conv.stdout)[-400:])
        pk = pack_add(_keep_pack_file(gguf, "imported"), "imported", name=job["model"].split("/")[-1],
                      base=job["base"], dose=0.5, on=False, rank=job["rank"], source=job["model"],
                      note=f"from {job['model']} (against {job['base']}); starts off at half strength: try it")
        shutil.rmtree(out, ignore_errors=True)
        job.update(stage="done", text=f"{pk['name']} is ready as a pack: it's off; turn it on in Personality → Packs",
                   pack=pk["id"])
        alert_add("Pack imported", job["text"], "training")
    except Exception as e:   # noqa: BLE001
        job.update(stage="failed", text=str(e)[:600])
        alert_add("Pack import stopped", str(e)[:300], "training")
    finally:
        TRAIN["proc"] = None
        job["finished"] = _now_ms()


def pack_import_start(data):
    model, base = str(data.get("model") or "").strip(), str(data.get("base") or "").strip()
    rank = int(data.get("rank") or 32)
    if not HF_NAME.fullmatch(model) or not HF_NAME.fullmatch(base):
        raise ValueError("both are Hugging Face names, like someone/Qwen3-8B-roleplay and Qwen/Qwen3-8B")
    if model == base:
        raise ValueError("the fine-tune and the model it came from are the same")
    if rank not in (8, 16, 32, 64, 128):
        raise ValueError("the rank is 8, 16, 32, 64 or 128")
    if not mergekit_exe():
        raise ValueError("install MergeKit first (Settings → Setup checklist → MergeKit)")
    if not llama_source_dir():
        raise ValueError("the llama.cpp source isn't on this server (re-run the setup)")
    t = training_settings()
    warn = "" if not t["base"] or base == t["base"] else \
        f"it was made from {base}, but she runs {t['base']}: a pack only fits the model it was made from"
    job = _start_train_job("import", _import_job)
    job.update(model=model, base=base, rank=rank, warning=warn)
    return job


def _packs_routes(routes, cfg, chats):
    @routes.add("GET", "/packs")
    def get_packs(self, path, m):
        return self.send_json(200, packs_status())

    @routes.add("POST", R(r"/packs/([0-9a-f]{10})"))   # {dose, on, name}
    def post_pack(self, path, m):
        try:
            return self.send_json(200, pack_update(m.group(1), json_body(self, 2000)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("DELETE", R(r"/packs/([0-9a-f]{10})"))
    def delete_pack(self, path, m):
        try:
            return self.send_json(200, pack_delete(m.group(1)))
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/packs/import")   # {model, base, rank}: a fine-tune on Hugging Face → a pack (MergeKit)
    def post_pack_import(self, path, m):
        try:
            return self.send_json(200, pack_import_start(json_body(self, 2000)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/character")
    def get_character(self, path, m):
        return self.send_json(200, character_status())

    @routes.add("POST", "/character")   # {sheet, graft_base, docs, chats, spectral, sweep}
    def post_character(self, path, m):
        try:
            return self.send_json(200, save_character_settings(json_body(self, 20000)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/character/graft")
    def post_character_graft(self, path, m):
        try:
            return self.send_json(200, graft_start())
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_packs_routes)
