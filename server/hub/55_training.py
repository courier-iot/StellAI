# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Training her personality (0.43) ----------------------------------------------------------------------------
# Stella's replies that you liked (thumbs up) and the corrections you made become a small training set. A LoRA
# adapter (a few tens of megabytes of changes on top of her model) is trained on the server's NVIDIA card, turned
# into llama.cpp's format, and checked against her test set with and without it before it's kept:
#
#   1. Settings → Personality: see how many examples there are (50+ recommended), and the base model on Hugging
#      Face that matches the running GGUF file (e.g. Qwen/Qwen3-8B for Qwen3-8B-Q4_K_M.gguf).
#   2. Train: on a graphics card her model isn't using, if there's one with room (she keeps answering), otherwise on
#      her card with her model paused; the base model downloads once (~2 GB per billion parameters), a few minutes
#      to an hour of training, then conversion with the server's own llama.cpp scripts. training_plan() picks the
#      card, the number format the card can do (bfloat16 on newer cards, float16 on older ones like the Tesla T4 or
#      RTX 20xx) and says how big a model each card can train, so every server gets its own advice.
#   3. Check: the model loads with the adapter; the test set runs with it switched off, then on. It's kept only if
#      it does at least as well; otherwise it's set aside and the alert says why.
#
# Linux servers with an NVIDIA card (the trainer needs CUDA and the llama.cpp source the setup builds). Private chats,
# and chats with anyone but the owner, are never used.

TRAIN = {"lock": threading.Lock(), "job": None, "proc": None}
TRAINER_PACKAGES = ["torch==2.5.1", "transformers==4.46.3", "peft==0.13.2", "accelerate==1.1.1",
                    "bitsandbytes==0.44.1", "safetensors>=0.4.5", "sentencepiece==0.2.0", "protobuf>=4.25,<6",
                    "numpy>=1.24,<3"]
TRAINER_FAST_PACKAGES = ["unsloth", "numpy>=1.24,<3", "sentencepiece", "protobuf>=4.25,<6"]   # Unsloth core (Apache-2.0)
TRAIN_MIN_EXAMPLES = 20
TRAIN_GOOD_EXAMPLES = 50

TRAIN_SCRIPT = r'''
"""StellAI personality trainer: a LoRA adapter on top of a Hugging Face model, from a chat-format JSONL file, then
(0.58) a pass on tone pairs from your corrections (DPO). Two engines: the standard one (Transformers + PEFT) and the
faster one (Unsloth, 0.58). Run by the hub in its own Python environment; prints one JSON line per progress update."""
import json, math, os, random, sys, time
args = json.loads(sys.argv[1])
say = lambda **k: print(json.dumps(k), flush=True)
FAST = args.get("engine") == "unsloth"
if FAST:
    from unsloth import FastLanguageModel   # imported before Transformers, so its speed-ups apply
import torch
rows = [json.loads(l) for l in open(args["data"], encoding="utf-8") if l.strip()]
random.Random(7).shuffle(rows)
dtype = torch.bfloat16 if args.get("dtype") == "bfloat16" else torch.float16   # older cards (T4, RTX 20xx): float16
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
if FAST:
    say(stage="loading", text=f"loading {args['base']} with the faster trainer (Unsloth; {args.get('dtype', 'float16')})")
    model, tok = FastLanguageModel.from_pretrained(model_name=args["base"], max_seq_length=args["max_len"],
                                                   dtype=dtype, load_in_4bit=True)
    model = FastLanguageModel.get_peft_model(model, r=args["rank"], lora_alpha=args["rank"] * 2, lora_dropout=0,
                                             target_modules=TARGETS, bias="none",
                                             use_gradient_checkpointing="unsloth", random_state=7)
else:
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    say(stage="loading", text=f"loading {args['base']} (downloaded once; {args.get('dtype', 'float16')})")
    tok = AutoTokenizer.from_pretrained(args["base"], cache_dir=args["cache"])
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype,
                           bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(args["base"], cache_dir=args["cache"], quantization_config=q,
                                                 device_map={"": 0}, torch_dtype=dtype)
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(r=args["rank"], lora_alpha=args["rank"] * 2, lora_dropout=0.05,
                                             target_modules=TARGETS, task_type="CAUSAL_LM"))
say(stage="loaded", text="model loaded")


def encode(row):
    msgs = row["messages"]
    prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
    full = prompt + msgs[-1]["content"] + (tok.eos_token or "")
    p_len = len(tok(prompt, add_special_tokens=False)["input_ids"])
    full_ids = tok(full, add_special_tokens=False)["input_ids"]
    drop = max(0, len(full_ids) - args["max_len"])         # too long: the oldest part of the question goes
    ids = full_ids[drop:]
    cut = max(0, p_len - drop)
    labels = [-100] * cut + ids[cut:]                      # only her reply is learned, not the question
    return torch.tensor([ids]), torch.tensor([labels])


data = [encode(r) for r in rows]
for prm in model.parameters():          # the adapter's own weights train in float32 (steadier, and needed for float16)
    if prm.requires_grad:
        prm.data = prm.data.float()
try:      # bitsandbytes' paged 8-bit AdamW (0.62): optimizer memory in 8 bits, paged to RAM when the card is full
    import bitsandbytes as bnb
    opt = bnb.optim.PagedAdamW8bit([p for p in model.parameters() if p.requires_grad], lr=args["lr"])
    say(stage="loaded", text="optimizer: paged 8-bit AdamW (bitsandbytes)")
except Exception:
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args["lr"])
scaler = torch.cuda.amp.GradScaler(enabled=dtype == torch.float16)   # float16 needs loss scaling to avoid underflow
steps = math.ceil(len(data) * args["epochs"] / args["accum"])
sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 10) * max(0.0, 1 - s / max(1, steps)))
model.train()
step, t0 = 0, time.time()
for epoch in range(args["epochs"]):
    for i, (ids, labels) in enumerate(data):
        with torch.autocast("cuda", dtype=dtype):
            out = model(input_ids=ids.to(0), labels=labels.to(0))
        scaler.scale(out.loss / args["accum"]).backward()
        if (i + 1) % args["accum"] == 0 or i == len(data) - 1:
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
            scaler.step(opt); scaler.update(); sched.step(); opt.zero_grad(); step += 1
            say(stage="training", step=step, steps=steps, loss=round(float(out.loss), 4), seconds=int(time.time() - t0))

# ---- tone pairs (DPO): prefer her corrected answer over the one you said was wrong ---------------------------------
pairs = []
if args.get("pairs") and os.path.isfile(args["pairs"]):
    pairs = [json.loads(l) for l in open(args["pairs"], encoding="utf-8") if l.strip()]


def pair_ids(prompt_msgs, reply):
    prompt = tok.apply_chat_template(prompt_msgs, tokenize=False, add_generation_prompt=True)
    p = tok(prompt, add_special_tokens=False)["input_ids"]
    r = tok(reply + (tok.eos_token or ""), add_special_tokens=False)["input_ids"][: args["max_len"] // 2]
    return p[-max(1, args["max_len"] - len(r)):], r


def reply_logp(p, r):
    ids = torch.tensor([p + r], device=0)
    with torch.autocast("cuda", dtype=dtype):
        logits = model(input_ids=ids).logits[:, :-1].float()
    lp = torch.log_softmax(logits, -1).gather(-1, ids[:, 1:].unsqueeze(-1)).squeeze(-1)
    return lp[:, len(p) - 1:].sum()


if pairs:
    say(stage="tone", text=f"learning her tone from {len(pairs)} correction pair(s)")
    for g in opt.param_groups:          # a gentle pass: a quarter of the learning rate, no schedule
        g["lr"] = args["lr"] * 0.25
    beta = float(args.get("beta", 0.1))
    opt.zero_grad()
    for i, pr in enumerate(pairs):
        pc, c = pair_ids(pr["prompt"], pr["chosen"])
        prj, rj = pair_ids(pr["prompt"], pr["rejected"])
        with torch.no_grad(), model.disable_adapter():     # the model as it was, for reference
            ref_c, ref_r = reply_logp(pc, c), reply_logp(prj, rj)
        margin = (reply_logp(pc, c) - ref_c) - (reply_logp(prj, rj) - ref_r)
        loss = -torch.nn.functional.logsigmoid(beta * margin)
        scaler.scale(loss / args["accum"]).backward()
        if (i + 1) % args["accum"] == 0 or i == len(pairs) - 1:
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
            scaler.step(opt); scaler.update(); opt.zero_grad()
            say(stage="tone", text=f"tone pairs: {i + 1} of {len(pairs)} (loss {float(loss):.3f})")
model.save_pretrained(args["out"])
say(stage="saved", text=args["out"])
'''


def training_dir(*parts):
    return tools_dir("trainer", *parts)


def trainer_python():
    py = training_dir("venv", "bin", "python")
    return py if os.path.isfile(py) else ""


def fast_trainer_python():
    """The faster trainer's own environment (Unsloth, 0.58): kept apart, since it picks its own PyTorch."""
    py = training_dir("venv-fast", "bin", "python")
    return py if os.path.isfile(py) else ""


def _engine_python(s):
    """(python, engine) for a run: the faster trainer when chosen and installed, otherwise the standard one."""
    if s.get("engine") == "fast" and fast_trainer_python():
        return fast_trainer_python(), "unsloth"
    if trainer_python() or not fast_trainer_python():
        return trainer_python(), "standard"
    return fast_trainer_python(), "unsloth"


def llama_source_dir():
    d = os.path.join(_llm_dir(), "llama.cpp") if _llm_dir() else ""
    return d if d and os.path.isfile(os.path.join(d, "convert_lora_to_gguf.py")) else ""


def training_settings():
    d = _read_json("training.json", {})
    return {"base": str(d.get("base") or "")[:120], "epochs": max(1, min(5, int(d.get("epochs") or 2))),
            "rank": int(d.get("rank") or 16) if int(d.get("rank") or 16) in (8, 16, 32) else 16,
            "include_all": bool(d.get("include_all", False)),
            "engine": "fast" if d.get("engine") == "fast" else "standard",     # 0.58: Unsloth, if installed
            "tone_pairs": bool(d.get("tone_pairs", True))}


def save_training_settings(data):
    cur = training_settings()
    if "base" in data:
        base = str(data["base"] or "").strip()
        if base and not re.fullmatch(r"[\w.-]+/[\w.-]+", base):
            raise ValueError("the base model is a Hugging Face name like Qwen/Qwen3-8B")
        cur["base"] = base
    for k in ("epochs", "rank"):
        if k in data:
            cur[k] = int(data[k])
    if "include_all" in data:
        cur["include_all"] = bool(data["include_all"])
    if "engine" in data:
        if data["engine"] not in ("standard", "fast"):
            raise ValueError("the engine is standard or fast")
        cur["engine"] = data["engine"]
    if "tone_pairs" in data:
        cur["tone_pairs"] = bool(data["tone_pairs"])
    _write_json("training.json", cur)
    return training_status()


def guess_base_model(gguf_name):
    """Qwen3-8B-Q4_K_M.gguf -> Qwen/Qwen3-8B (a guess for the settings box; the owner confirms it)."""
    n = re.sub(r"\.gguf$", "", os.path.basename(gguf_name or ""), flags=re.I)
    n = re.sub(r"[-.](UD-)?(I?Q\d[\w]*|F16|BF16|F32|MXFP4\w*)$", "", n, flags=re.I)
    n = re.sub(r"-(GGUF|gguf)$", "", n)
    org = {"qwen": "Qwen", "gemma": "google", "llama": "meta-llama", "mistral": "mistralai", "phi": "microsoft"}
    for k, v in org.items():
        if n.lower().startswith(k):
            return f"{v}/{n}"
    return ""


def _excluded_chats():
    """Private chats and chats with anyone but the owner."""
    out = set(private_chats())
    try:
        with CHATS.lock:
            out |= {r[0] for r in CHATS.db.execute("SELECT conv_id FROM chat_people")}
    except sqlite3.Error:
        pass
    return out


def training_examples(include_all=False, limit=2000):
    """[{"messages": [...]}] in chat format: replies you liked, your corrections (the corrected answer), and (if
    chosen) every reply in your chats that wasn't marked bad."""
    _learn_tables()
    skip = _excluded_chats()
    out, seen = [], set()
    system = "You are Stella."

    def add(conv_id, msg_id, reply=None):
        if conv_id in skip or msg_id in seen:
            return
        try:
            _mode, hist, text = _exchange_before(conv_id, msg_id, turns=3)
        except (ValueError, KeyError, sqlite3.Error):
            return
        text = (reply if reply is not None else text).strip()
        if not hist or len(text) < 2:
            return
        seen.add(msg_id)
        out.append({"messages": [{"role": "system", "content": system}] +
                    [{"role": h["role"], "content": str(h["content"])[:4000]} for h in hist] +
                    [{"role": "assistant", "content": text[:6000]}]})
    with CHATS.lock:
        liked = CHATS.db.execute("SELECT conv_id, msg_id FROM ratings WHERE rating > 0 ORDER BY created_at DESC "
                                 "LIMIT ?", (limit,)).fetchall()
        bad = {r[0] for r in CHATS.db.execute("SELECT msg_id FROM ratings WHERE rating < 0")}
    for conv_id, msg_id in liked:
        add(conv_id, msg_id)
    # corrections: the original question, answered the way she answered after you corrected her
    for c in eval_cases():
        if c["kind"] != "correction" or c["conv_id"] in skip:
            continue
        msgs = _reply_messages(c["conv_id"])
        i = next((k for k, m in enumerate(msgs) if m["id"] == c["msg_id"]), -1)
        fixed = next((m for m in msgs[i + 1:] if m["role"] == "assistant"), None) if i >= 0 else None
        if fixed and fixed["id"] not in bad:
            add(c["conv_id"], c["msg_id"], fixed["text"])
    if include_all and len(out) < limit:
        with CHATS.lock:
            rows = CHATS.db.execute("SELECT conv_id, id FROM messages WHERE role='assistant' AND deleted=0 "
                                    "ORDER BY created_at DESC LIMIT ?", (limit * 2,)).fetchall()
        for conv_id, mid in rows:
            if mid not in bad and len(out) < limit:
                add(conv_id, mid)
    return out


def training_status():
    s = training_settings()
    ex = training_examples(s["include_all"])
    model_file = (SERVER_CONTROL.status().get("file") if SERVER_CONTROL else "") or ""
    conf = SERVER_CONTROL._read_conf() if SERVER_CONTROL and hasattr(SERVER_CONTROL, "_read_conf") else {}
    mine = [p for p in _packs() if p["kind"] == "personality" and p.get("model") == os.path.basename(model_file)
            and p.get("on") and p.get("dose", 0) > 0]      # 0.62: her trained personality is a pack
    adapter = {"file": os.path.basename(mine[-1]["file"]) if mine else "", "for": os.path.basename(model_file),
               "active": bool(mine), "pack": mine[-1]["id"] if mine else ""}
    why_not = ""
    if not SERVER_CONTROL or not hasattr(SERVER_CONTROL, "_read_conf"):
        why_not = "training runs on Linux servers (the Windows app can't load an adapter yet)"
    elif not llama_source_dir():
        why_not = "the llama.cpp source isn't on this server (re-run the setup)"
    plan = training_plan(s["base"])
    if not why_not and not plan["ok"]:
        why_not = plan["text"]
    return {**s, "plan": plan, "examples": len(ex), "recommended": TRAIN_GOOD_EXAMPLES, "minimum": TRAIN_MIN_EXAMPLES,
            "model_file": model_file, "base_guess": guess_base_model(model_file), "adapter": adapter,
            "installed": bool(trainer_python() or fast_trainer_python()), "fast_installed": bool(fast_trainer_python()),
            "pairs": len(training_pairs()) if s["tone_pairs"] else 0,
            "can_train": not why_not, "why_not": why_not,
            "job": TRAIN["job"], "enabled": feature_on("training")}


# ---- which card trains, and what it can do ---------------------------------------------------------------------
def _gpu_caps():
    """{index: compute capability} from nvidia-smi (7.5 = Tesla T4 / RTX 20xx, 8.0+ = A100 / RTX 30xx and newer)."""
    import shutil as _sh
    smi = _sh.which("nvidia-smi")
    if not smi:
        return {}
    try:
        out = subprocess.run([smi, "--query-gpu=index,compute_cap", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    caps = {}
    for line in out.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        try:
            caps[int(parts[0])] = float(parts[1])
        except (ValueError, IndexError):
            pass
    return caps


def model_billions(name):
    """Parameters in billions from a model's name: Qwen3-8B -> 8, Qwen3-30B-A3B -> 30, gemma-3-12b-it -> 12."""
    m = re.findall(r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*[bB](?![A-Za-z])", str(name or ""))
    return max(float(x) for x in m) if m else 0.0


def train_mb_needed(billions):
    """Graphics memory for 4-bit LoRA training at 2,048 tokens: the 4-bit weights (~0.6 GB per billion) plus the
    adapter, its optimizer and the activations (~3 GB). A rough guide, on the safe side."""
    return int((0.6 * billions + 3.0) * 1024) if billions else 0


def max_billions_for(total_mb):
    return max(0.0, round((total_mb / 1024 - 3.0) / 0.6 * 0.9, 1))     # 10% kept free


def _llama_gpu_ids(all_ids):
    """The cards her model uses: LLAMA_GPUS in model.conf ("0", "0,1"; "-1" = none, on the CPU); empty = all."""
    conf = SERVER_CONTROL._read_conf() if SERVER_CONTROL and hasattr(SERVER_CONTROL, "_read_conf") else {}
    v = str(conf.get("LLAMA_GPUS", "")).strip()
    if v == "-1":
        return []
    ids = [int(x) for x in v.split(",") if x.strip().isdigit()]
    return ids or list(all_ids)


def training_plan(base=""):
    """Which card trains and how, for this server: {ok, gpu, name, pause, dtype, need_mb, max_b, text, cards}."""
    gpus = _gpus()
    caps = _gpu_caps()
    cards = [{"index": i, "name": n, "free_mb": f, "total_mb": t, "cap": caps.get(i, 0.0),
              "max_b": max_billions_for(t)} for i, f, t, n in gpus]
    plan = {"ok": False, "gpu": None, "name": "", "pause": False, "dtype": "", "cards": cards,
            "need_mb": 0, "max_b": max((c["max_b"] for c in cards), default=0.0), "text": ""}
    if not cards:
        plan["text"] = "training needs an NVIDIA graphics card (none found)"
        return plan
    usable = [c for c in cards if not c["cap"] or c["cap"] >= 6.0]
    if not usable:
        plan["text"] = (f"{cards[0]['name']} is too old for 4-bit training (it needs compute capability 6.0 or "
                        "newer: GTX 10xx, Tesla P4/P40, T4, RTX cards and up)")
        return plan
    billions = model_billions(base) or model_billions(
        (SERVER_CONTROL.status().get("file") if SERVER_CONTROL else "") or "")
    need = train_mb_needed(billions)
    plan["need_mb"] = need
    llama_ids = _llama_gpu_ids([c["index"] for c in cards])
    spare = sorted((c for c in usable if c["index"] not in llama_ids and c["free_mb"] >= max(need, 4096)),
                   key=lambda c: -c["free_mb"])
    shared = sorted((c for c in usable if c["total_mb"] >= max(need, 4096)), key=lambda c: -c["total_mb"])
    pick = spare[0] if spare else (shared[0] if shared else None)
    if not pick:
        big = max(usable, key=lambda c: c["total_mb"])
        plan["text"] = (f"a {billions:g}B model needs about {need // 1024} GB to train; the biggest card here "
                        f"({big['name']}, {big['total_mb'] // 1024} GB) can train models up to about {big['max_b']:g}B")
        return plan
    pause = not spare and pick["index"] in llama_ids
    dtype = "bfloat16" if pick["cap"] >= 8.0 else "float16"
    plan.update(ok=True, gpu=pick["index"], name=pick["name"], pause=pause, dtype=dtype, max_b=pick["max_b"])
    where = f"GPU {pick['index']} ({pick['name']}, {pick['total_mb'] // 1024} GB)"
    plan["text"] = (f"trains on {where} " + ("with her model paused (it shares that card)" if pause
                                             else "while she keeps answering on her own card") +
                    f"; {dtype}; this card can train models up to about {pick['max_b']:g}B" +
                    (f" (yours is {billions:g}B)" if billions else ""))
    if pause and len(cards) == 1:
        plan["text"] += ". A second card would let her keep answering while she trains"
    elif pause and len(cards) > 1:
        plan["text"] += (". The other card(s) don't have room; to train without pausing, keep her model on one card "
                         "(LLAMA_GPUS in model.conf) and leave another free")
    return plan


def shutil_which(name):
    import shutil
    return shutil.which(name)


def install_trainer(task=None):
    if not trainer_python():
        uv = uv_exe() or install_uv(task)
        if task is not None:
            task_check(task, None, "Making the trainer's Python environment (about 5 GB)…")
        _run([uv, "venv", "--python", "3.11", training_dir("venv")], timeout=1800)
        _run([uv, "pip", "install", "--python", training_dir("venv", "bin", "python")] + TRAINER_PACKAGES, timeout=7200)
    return "PyTorch, Transformers and PEFT"


def install_fast_trainer(task=None):
    if not fast_trainer_python():
        uv = uv_exe() or install_uv(task)
        if task is not None:
            task_check(task, None, "Making the faster trainer's Python environment (Unsloth, about 6 GB)…")
        _run([uv, "venv", "--python", "3.11", training_dir("venv-fast")], timeout=1800)
        _run([uv, "pip", "install", "--python", training_dir("venv-fast", "bin", "python")] + TRAINER_FAST_PACKAGES,
             timeout=7200)
    return "Unsloth (faster training, less graphics memory)"


DEPS["trainer_fast"] = {"label": "Faster personality trainer (Unsloth)",
                        "for": "training her personality about twice as fast with less graphics memory",
                        "size": "about 6 GB", "needs": ["uv"],
                        "check": lambda: (bool(fast_trainer_python()),
                                          "installed" if fast_trainer_python() else "not installed"),
                        "install": install_fast_trainer}


DEPS["trainer"] = {"label": "Personality trainer", "for": "training her personality (Settings → Personality)",
                   "size": "about 5 GB", "needs": ["uv"],
                   "check": lambda: (bool(trainer_python()), "installed" if trainer_python() else "not installed"),
                   "install": install_trainer}


def _eval_ratio():
    r = run_evals("fast")
    if "error" in r or not r.get("total"):
        raise RuntimeError(r.get("error") or "the test set is empty")
    return r["passed"] / r["total"], r


def _train_job(job):
    s = training_settings()
    stamp = time.strftime("%Y%m%d-%H%M")
    out_dir = training_dir("runs", stamp)
    os.makedirs(out_dir, exist_ok=True)
    model_file = SERVER_CONTROL.status().get("file") or ""
    model_path = SERVER_CONTROL._read_conf().get("MODEL_FILE", "")
    paused = False

    def step(stage, text, **k):
        job.update(stage=stage, text=text, **k)
        log(f"training: {text}")
    try:
        ex = training_examples(s["include_all"])
        data = os.path.join(out_dir, "examples.jsonl")
        with open(data, "w", encoding="utf-8") as f:
            for e in ex:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        job["examples"] = len(ex)
        plan = training_plan(s["base"])
        if not plan["ok"]:
            raise RuntimeError(plan["text"])
        job["plan"] = plan["text"]
        cases = len([c for c in eval_cases() if c["enabled"]])
        before = None
        if cases >= 3:
            step("checking", "running her test set on the current model first")
            before, _ = _eval_ratio()
        if plan["pause"]:
            step("pausing", "pausing her model: training needs her graphics card")
            _pause_model()
            paused = True
        else:
            step("starting", f"training on GPU {plan['gpu']} ({plan['name']}); she keeps answering")
        script = training_dir("train_lora.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(TRAIN_SCRIPT)
        pairs_file = ""
        if s["tone_pairs"]:
            pairs = training_pairs()
            if pairs:
                pairs_file = os.path.join(out_dir, "pairs.jsonl")
                with open(pairs_file, "w", encoding="utf-8") as f:
                    for e in pairs:
                        f.write(json.dumps(e, ensure_ascii=False) + "\n")
            job["pairs"] = len(pairs)
        py, engine = _engine_python(s)
        args = {"base": s["base"], "data": data, "out": os.path.join(out_dir, "adapter"), "epochs": s["epochs"],
                "rank": s["rank"], "lr": 2e-4, "accum": 4, "max_len": 2048, "cache": training_dir("hf-cache"),
                "dtype": plan["dtype"], "pairs": pairs_file, "engine": engine}
        env = dict(os.environ, HF_HOME=training_dir("hf-cache"), PYTHONUNBUFFERED="1", TOKENIZERS_PARALLELISM="false",
                   CUDA_VISIBLE_DEVICES=str(plan["gpu"]))      # the trainer only sees the card chosen for it
        def run_trainer(py, args):
            """Runs the trainer to the end. (return code, last lines, whether the model had loaded)."""
            p = subprocess.Popen([py, script, json.dumps(args)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, env=env, cwd=out_dir)
            TRAIN["proc"] = p
            tail, loaded, last_touch = [], False, 0
            for line in p.stdout:
                tail = (tail + [line.rstrip()])[-30:]
                if paused and time.time() - last_touch > 60:   # the launcher gives up a pause after 40 quiet minutes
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
                    if ev.get("stage") == "loaded":
                        loaded = True
                    if ev.get("stage") == "training":
                        job.update(stage="training", text=f"training: step {ev['step']} of {ev['steps']}",
                                   progress=ev["step"] / max(1, ev["steps"]), loss=ev.get("loss"))
                    elif ev.get("text"):
                        step(ev.get("stage", "training"), ev["text"])
                if job.get("cancel"):
                    p.terminate()
            p.wait()
            TRAIN["proc"] = None
            return p.returncode, tail, loaded

        code, tail, loaded = run_trainer(py, args)
        if code != 0 and not job.get("cancel") and engine == "unsloth" and not loaded and trainer_python():
            step("starting", "the faster trainer couldn't start here; using the standard one")
            args["engine"] = "standard"
            code, tail, loaded = run_trainer(trainer_python(), args)
        job["engine"] = args["engine"]
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        if code != 0:
            raise RuntimeError("the trainer stopped: " + " | ".join(tail[-4:])[:600])
        step("converting", "turning the adapter into llama.cpp's format")
        gguf = os.path.join(out_dir, f"stella-personality-{stamp}.gguf")
        conv = subprocess.run([trainer_python() or fast_trainer_python(),
                               os.path.join(llama_source_dir(), "convert_lora_to_gguf.py"),
                               "--base-model-id", s["base"], "--outfile", gguf, os.path.join(out_dir, "adapter")],
                              capture_output=True, text=True, timeout=1800, env=env)
        if conv.returncode != 0 or not os.path.isfile(gguf):
            raise RuntimeError("couldn't convert the adapter: " + (conv.stderr or conv.stdout)[-500:])
        step("loading", "loading her model with the new adapter")
        if paused:
            _resume_model()
            paused = False
        mname = os.path.basename(model_path)
        prev = [p["id"] for p in _packs() if p["kind"] == "personality" and p.get("model") == mname and p.get("on")]
        pk = pack_add(_keep_pack_file(gguf, "personality"), "personality", name=f"Trained personality {stamp}",
                      model=mname, base=s["base"], rank=s["rank"], source="personality training",
                      note=f"{len(ex)} examples" + (f", {job.get('pairs')} tone pairs" if job.get("pairs") else ""),
                      reload=False)
        _packs_set_on(prev, False)          # the new one takes over; the older ones stay, switched off
        _reload_model()
        if not _wait_model(600):
            raise RuntimeError("her model didn't come back with the adapter")
        if before is not None:
            step("checking", "her test set with the adapter switched off, then on")
            _apply_scales({pk["id"]: 0.0})
            off, _ = _eval_ratio()
            _apply_scales()
            on, r = _eval_ratio()
            job.update(before=round(off, 3), after=round(on, 3))
            if on + 1e-9 < off:
                pack_delete(pk["id"], reload=False)
                _packs_set_on(prev, True)
                _reload_model()
                raise RuntimeError(f"it did worse on her test set ({r['passed']}/{r['total']} vs {round(off * 100)}% "
                                   "without it), so it's set aside")
        step("done", f"her personality adapter is on ({len(ex)} examples)" +
             (f"; test set {round(job['before'] * 100)}% → {round(job['after'] * 100)}%" if job.get("after") is not None
              else "; add thumbs up/down to build a test set that can check it"))
        alert_add("Personality training finished", job["text"], "training")
        timeline_add("training", "Trained her personality", job["text"])
    except Exception as e:   # noqa: BLE001 - every failure ends in a clear message, never a stuck pause
        job.update(stage="failed", text=str(e)[:600])
        alert_add("Personality training stopped", str(e)[:300], "training")
        log(f"training: {e}")
    finally:
        if paused:
            _resume_model()
        job["finished"] = _now_ms()


def training_start():
    st = training_status()
    if not st["can_train"]:
        raise ValueError(st["why_not"])
    if not st["installed"]:
        raise ValueError("install the trainer first (Settings → Setup checklist → Personality trainer)")
    if not st["base"]:
        raise ValueError("set the base model on Hugging Face first" + (f" (probably {st['base_guess']})"
                                                                          if st["base_guess"] else ""))
    if st["examples"] < TRAIN_MIN_EXAMPLES:
        raise ValueError(f"only {st['examples']} examples so far; at least {TRAIN_MIN_EXAMPLES} are needed (thumbs up on "
                         "replies you like, and corrections)")
    with TRAIN["lock"]:
        if TRAIN["job"] and not TRAIN["job"].get("finished"):
            raise ValueError("a training run is already going")
        job = {"id": uuid.uuid4().hex[:8], "started": _now_ms(), "stage": "starting", "text": "starting"}
        TRAIN["job"] = job
    threading.Thread(target=_train_job, args=(job,), daemon=True, name="training").start()
    return job


def training_adapter_off():
    if not SERVER_CONTROL or not hasattr(SERVER_CONTROL, "_read_conf"):
        raise ValueError("no adapter here")
    for p in _packs():
        if p["kind"] == "personality" and p.get("on"):
            pack_update(p["id"], {"on": False})
    timeline_add("training", "Turned her trained personality off")
    return training_status()


# ---- Taking the training set elsewhere (0.56; tone pairs 0.57) -------------------------------------------------------------------
# The same examples as files: chat-format JSONL (for other trainers), and plain text for Starseed, a model trained
# from scratch (`python -m starseed prepare --source file --train-file stella-starseed-YYYYMMDD.txt`). Each chat
# becomes "User: …" / "Stella: …" lines ending with Starseed's end-of-text marker. Same rules as training: private
# chats, chats with other people and replies marked bad are never in it.
STARSEED_EOT = "<|endoftext|>"
STARSEED_NAMES = {"user": "User", "assistant": "Stella"}
EXPORT_FORMATS = ("starseed", "chat", "pairs")


def training_pairs(limit=2000):
    """Tone pairs for preference training (DPO), 0.57: {"prompt": [...], "chosen", "rejected"}. Each comes from a
    correction: the reply you said was wrong is "rejected", her answer after your correction is "chosen"."""
    _learn_tables()
    skip = _excluded_chats()
    with CHATS.lock:
        bad = {r[0] for r in CHATS.db.execute("SELECT msg_id FROM ratings WHERE rating < 0")}
    out = []
    for c in eval_cases():
        if c["kind"] != "correction" or c["conv_id"] in skip or len(out) >= limit:
            continue
        msgs = _reply_messages(c["conv_id"])
        i = next((k for k, m in enumerate(msgs) if m["id"] == c["msg_id"]), -1)
        fixed = next((m for m in msgs[i + 1:] if m["role"] == "assistant"), None) if i >= 0 else None
        if not fixed or fixed["id"] in bad:
            continue
        try:
            _mode, hist, rejected = _exchange_before(c["conv_id"], c["msg_id"], turns=3)
        except (ValueError, KeyError, sqlite3.Error):
            continue
        chosen = fixed["text"].strip()
        if not hist or not chosen or chosen == rejected.strip():
            continue
        out.append({"prompt": [{"role": "system", "content": "You are Stella."}] +
                    [{"role": h["role"], "content": str(h["content"])[:4000]} for h in hist],
                    "chosen": chosen[:6000], "rejected": rejected.strip()[:6000]})
    return out


def starseed_text(examples):
    out = []
    for ex in examples:
        lines = []
        for msg in ex.get("messages", []):
            who = STARSEED_NAMES.get(msg.get("role"))
            text = str(msg.get("content", "")).replace(STARSEED_EOT, "").strip()
            if who and text:
                lines.append(f"{who}: {text}")
        if len(lines) >= 2:
            out.append("\n".join(lines) + "\n" + STARSEED_EOT + "\n")
    return "".join(out)


def training_export(fmt="starseed", save=False):
    """{name, type, body (bytes), examples, path}. save=True also writes it to tools/trainer/exports/."""
    if fmt not in EXPORT_FORMATS:
        raise ValueError("format is starseed, chat or pairs")
    stamp = time.strftime("%Y%m%d")
    if fmt == "pairs":
        ex = training_pairs()
        body = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ex)
        name, ctype = f"stella-pairs-{stamp}.jsonl", "application/x-ndjson"
    else:
        ex = training_examples(training_settings()["include_all"])
    if fmt == "chat":
        body = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ex)
        name, ctype = f"stella-chat-{stamp}.jsonl", "application/x-ndjson"
    elif fmt == "starseed":
        body = starseed_text(ex)
        name, ctype = f"stella-starseed-{stamp}.txt", "text/plain; charset=utf-8"
    data, path = body.encode("utf-8"), ""
    if save:
        d = training_dir("exports")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
    return {"name": name, "type": ctype, "body": data, "examples": len(ex), "path": path}


def _training_routes(routes, cfg, chats):
    @routes.add("GET", "/training/export")   # ?format=starseed|chat|pairs → a download
    def get_training_export(self, path, m):
        fmt = (parse_qs(urlparse(self.path).query).get("format") or ["starseed"])[0]
        try:
            r = training_export(fmt)
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", r["type"])
        self.send_header("Content-Length", str(len(r["body"])))
        self.send_header("Content-Disposition", f'attachment; filename="{r["name"]}"')
        self.send_header("X-Examples", str(r["examples"]))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(r["body"])

    @routes.add("POST", "/training/export")   # {format} → saved on the server, for Starseed running here
    def post_training_export(self, path, m):
        try:
            r = training_export(str(json_body(self, 1000).get("format", "starseed")), save=True)
        except (ValueError, TypeError, AttributeError) as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"name": r["name"], "path": r["path"], "examples": r["examples"]})

    @routes.add("GET", "/training")
    def get_training(self, path, m):
        return self.send_json(200, training_status())

    @routes.add("POST", "/training")   # {base, epochs, rank, include_all}
    def post_training(self, path, m):
        try:
            return self.send_json(200, save_training_settings(json_body(self, 5000)))
        except (ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/training/start")
    def post_training_start(self, path, m):
        try:
            return self.send_json(200, training_start())
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/training/cancel")
    def post_training_cancel(self, path, m):
        if TRAIN["job"] and not TRAIN["job"].get("finished"):
            TRAIN["job"]["cancel"] = True
        return self.send_json(200, {"ok": True})

    @routes.add("POST", "/training/off")
    def post_training_off(self, path, m):
        try:
            return self.send_json(200, training_adapter_off())
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("GET", "/training/examples")   # a peek at what she'd learn from (the first 20)
    def get_training_examples(self, path, m):
        ex = training_examples(training_settings()["include_all"])
        return self.send_json(200, {"total": len(ex), "examples": ex[:20]})


EXTRA_ROUTES.append(_training_routes)
