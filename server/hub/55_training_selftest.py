# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Test the trainer (0.63) ----------------------------------------------------------------------------------------
# Every step personality training and the character graft rely on, done on a tiny model made from random numbers (no
# download), on this server's card, in a minute or two: the card, 4-bit loading (bitsandbytes), LoRA with the paged
# 8-bit optimizer, two packs at once with only the second learning, the spectral penalty, compression, and turning a
# pack into llama.cpp's format. It uses a few hundred MB of the card, so Stella keeps running. A failure here costs a
# minute instead of an hour of graft.

TRAINER_SELFTEST = r'''
import json, os, sys, time, subprocess
args = json.loads(sys.argv[1])
say = lambda **k: print(json.dumps(k), flush=True)
tmp = args["tmp"]
S = {}


def check(name, fn):
    t0 = time.time()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
    except Exception:
        torch = None
    try:
        detail, ok = fn() or "", True
    except SystemExit as e:
        detail, ok = f"skipped: {e}", None
    except Exception as e:
        detail, ok = f"{type(e).__name__}: {e}"[:400], False
    mem = None
    if torch is not None and torch.cuda.is_available():
        mem = round(torch.cuda.max_memory_allocated() / 1048576)
    say(stage="check", check=name, ok=ok, detail=detail, seconds=round(time.time() - t0, 2), peak_mb=mem)


def card():
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("PyTorch sees no NVIDIA card (driver, or CUDA_VISIBLE_DEVICES)")
    p = torch.cuda.get_device_properties(0)
    S["dtype"] = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    return f"{p.name}, {p.total_memory // 1048576} MB, PyTorch {torch.__version__}, {str(S['dtype'])[6:]}"


def tiny():
    import torch
    from transformers import LlamaConfig, LlamaForCausalLM
    torch.manual_seed(0)
    cfg = LlamaConfig(vocab_size=1024, hidden_size=256, intermediate_size=512, num_hidden_layers=2,
                      num_attention_heads=4, num_key_value_heads=2, max_position_embeddings=256,
                      tie_word_embeddings=False)
    LlamaForCausalLM(cfg).save_pretrained(os.path.join(tmp, "base"), safe_serialization=True)
    return "a 2-layer Llama from random numbers (nothing downloaded)"


def four_bit():
    if "dtype" not in S:
        raise SystemExit("needs the NVIDIA card")
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=S["dtype"],
                           bnb_4bit_use_double_quant=True)
    S["model"] = AutoModelForCausalLM.from_pretrained(os.path.join(tmp, "base"), quantization_config=q,
                                                      device_map={"": 0}, torch_dtype=S["dtype"])
    return "loaded in 4-bit (bitsandbytes NF4)"


def steps(m, params, n, extra=None):
    import torch
    import bitsandbytes as bnb
    opt = bnb.optim.PagedAdamW8bit(params, lr=3e-3)
    x = torch.randint(0, 1024, (2, 64), device=0)
    first = last = None
    for _ in range(n):
        with torch.autocast("cuda", dtype=S["dtype"]):
            loss = m(input_ids=x, labels=x).loss
        total = loss + (extra() if extra else 0)
        total.backward()
        bad = [p for p in params if p.grad is not None and not torch.isfinite(p.grad).all()]
        if bad:
            raise RuntimeError("a gradient isn't a number")
        opt.step()
        opt.zero_grad()
        first = first if first is not None else float(loss)
        last = float(loss)
    if not last < first:
        raise RuntimeError(f"loss {first:.3f} → {last:.3f}: it didn't learn")
    return first, last


def lora():
    if "model" not in S:
        raise SystemExit("needs 4-bit loading")
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    m = prepare_model_for_kbit_training(S["model"], use_gradient_checkpointing=True)
    S["cfg"] = lambda: LoraConfig(r=8, lora_alpha=16, lora_dropout=0.0, task_type="CAUSAL_LM",
                                  target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    m = get_peft_model(m, S["cfg"](), adapter_name="docs")
    params = [p for p in m.parameters() if p.requires_grad]
    for p in params:
        p.data = p.data.float()
    a, b = steps(m, params, 15)
    S["peft"] = m
    return f"LoRA on the 4-bit model with paged 8-bit AdamW: loss {a:.2f} → {b:.2f}"


def two_packs():
    if "peft" not in S:
        raise SystemExit("needs LoRA")
    m = S["peft"]
    m.add_adapter("voice", S["cfg"]())
    m.base_model.set_adapter(["docs", "voice"])
    for n, p in m.named_parameters():
        p.requires_grad = ".voice." in n and "lora_" in n
    params = [p for p in m.parameters() if p.requires_grad]
    for p in params:
        p.data = p.data.float()
    if not params:
        raise RuntimeError("nothing left to learn")
    pairs = [(mod.lora_A["voice"].weight, mod.lora_B["voice"].weight) for mod in m.modules()
             if hasattr(mod, "lora_A") and "voice" in getattr(mod, "lora_A", {})]
    vecs = {}
    pen = lambda: 1e-3 * spectral_penalty(pairs, 2.0, vecs)
    before = {n: p.detach().clone() for n, p in m.named_parameters() if ".docs." in n and "lora_" in n}
    a, b = steps(m, params, 15, pen)
    moved = [n for n, p in m.named_parameters() if n in before and not (p.detach() == before[n]).all()]
    if moved:
        raise RuntimeError(f"the first pack changed too ({len(moved)} weights)")
    m.save_pretrained(os.path.join(tmp, "out", "docs"), selected_adapters=["docs"])
    m.save_pretrained(os.path.join(tmp, "out", "voice"), selected_adapters=["voice"])
    return f"two packs on at once, only the second learning, with the spectral penalty: loss {a:.2f} → {b:.2f}"


def find_adapter(d):
    for root, _, files in os.walk(d):
        if "adapter_model.safetensors" in files:
            return root
    return ""


def compress():
    import torch
    from safetensors.torch import load_file
    ad = find_adapter(os.path.join(tmp, "out", "voice"))
    if not ad:
        raise SystemExit("needs the two packs")
    t = load_file(os.path.join(ad, "adapter_model.safetensors"))
    k = next(x for x in sorted(t) if ".lora_A." in x)
    A, B = t[k].float().cuda(), t[k.replace(".lora_A.", ".lora_B.")].float().cuda()
    full = 2.0 * B @ A
    A2, B2, r = pack_compress_pair(A, B, 2.0, 1.0, torch.linalg)
    err = float((B2 @ A2 / r - full).norm() / (full.norm() + 1e-12))
    if err > 1e-3:
        raise RuntimeError(f"compressing changed the pack (difference {err:.1e})")
    A3, B3, r3 = pack_compress_pair(A, B, 2.0, 0.9, torch.linalg)
    return f"exact at full rank; at 90% it keeps rank {r3} of {A.shape[0]}"


def convert():
    conv = args.get("convert") or ""
    if not conv:
        raise SystemExit("llama.cpp's converter isn't on this server")
    ad = find_adapter(os.path.join(tmp, "out", "docs"))
    if not ad:
        raise SystemExit("needs the two packs")
    out = os.path.join(tmp, "pack.gguf")
    r = subprocess.run([sys.executable, conv, "--base", os.path.join(tmp, "base"), "--outfile", out, ad],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0 or not os.path.isfile(out):
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout) else "failed")
    return f"a pack in llama.cpp's format ({os.path.getsize(out) // 1024} KB)"


def unsloth():
    if args.get("engine") != "unsloth":
        raise SystemExit("the standard trainer is chosen (Unsloth is the fast one)")
    import unsloth  # noqa: F401
    return "Unsloth loads"
''' + PACK_COMPRESS_SRC + r'''

import torch
''' + GRAFT_SCRIPT[GRAFT_SCRIPT.index("def spectral_penalty("):GRAFT_SCRIPT.index("def train(name, items")] + r'''

for name, fn in (("the card", card), ("a tiny model", tiny), ("4-bit loading", four_bit),
                 ("LoRA training", lora), ("two packs and the spectral penalty", two_packs),
                 ("compressing a pack", compress), ("turning a pack into GGUF", convert), ("Unsloth", unsloth)):
    check(name, fn)
say(stage="done")
'''


def trainer_selftest_start():
    if not trainer_python():
        raise ValueError("install the personality trainer first (Settings → Setup checklist → Personality trainer)")
    return _start_train_job("selftest", _selftest_job)


def _selftest_job(job):
    job["checks"] = []
    tmp = training_dir("selftest")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    try:
        script = os.path.join(tmp, "selftest.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(TRAINER_SELFTEST)
        plan = training_plan(training_settings()["base"])
        env = dict(os.environ, HF_HOME=training_dir("hf-cache"), PYTHONUNBUFFERED="1",
                   TOKENIZERS_PARALLELISM="false", CUDA_VISIBLE_DEVICES=str(plan.get("gpu", 0)))
        conv = os.path.join(llama_source_dir(), "convert_lora_to_gguf.py") if llama_source_dir() else ""
        fast = training_settings().get("engine") == "fast" and fast_trainer_python()
        py = fast_trainer_python() if fast else trainer_python()      # the environment training will really use
        args = {"tmp": tmp, "convert": conv, "engine": "unsloth" if fast else "standard"}

        def on(ev):
            if ev.get("stage") == "check":
                job["checks"].append({k: ev.get(k) for k in ("check", "ok", "detail", "seconds", "peak_mb")})
                job.update(stage="testing", text=f"{ev['check']}: {'ok' if ev['ok'] else 'skipped' if ev['ok'] is None else 'failed'}",
                           progress=len(job["checks"]) / 8)
        code, tail = _pump_trainer([py, script, json.dumps(args)], env, tmp, job, False, on)
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        failed = [c["check"] for c in job["checks"] if c["ok"] is False]
        if code != 0 and not job["checks"]:
            raise RuntimeError("the test didn't start: " + " | ".join(tail[-4:])[:500])
        ok = sum(1 for c in job["checks"] if c["ok"])
        job.update(stage="done" if not failed else "failed",
                   text=f"{ok} of {len(job['checks'])} checks passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
        log(f"trainer self-test: {job['text']}")
    except Exception as e:   # noqa: BLE001
        job.update(stage="failed", text=str(e)[:500])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        job["finished"] = _now_ms()


def _selftest_routes(routes, cfg, chats):
    @routes.add("POST", "/training/selftest")
    def post_training_selftest(self, path, m):
        try:
            return self.send_json(200, trainer_selftest_start())
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_selftest_routes)
