"""0.63: the big things (packs, Starseed's ladder) mirrored to the copy folder, and Test the trainer."""
import os
import time

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()

# a fake Starseed folder and some packs
ss = os.path.join(tmp, "starseed")
for rel, size in (("ladder/ladder.json", 10), ("ladder/champion/model.pt", 5000), ("ladder/champion/tokenizer.json", 50),
                  ("ladder/models/a/model.pt", 4000), ("ladder/tasks/arc-easy.jsonl", 30), ("ladder/_downloads/x.parquet", 99),
                  ("configs/nova-ada.toml", 20), ("runs/nova/ckpt.pt", 7000), ("runs/nova/notes.txt", 5)):
    p = os.path.join(ss, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(b"x" * size)
h._starseed_folder = lambda: ss
os.makedirs(h.packs_dir(), exist_ok=True)
open(os.path.join(h.packs_dir(), "voice-1.gguf"), "wb").write(b"p" * 3000)

st, r = call(port, "GET", "/backups/big")
check(st == 200 and r["big"] and not r["ready"] and r["files"] == 6, "without a copy folder it says to set one; "
      "6 big files by default", r)
check(set(h.big_sources()) == {"packs/voice-1.gguf", "starseed/ladder/ladder.json", "starseed/ladder/champion/model.pt",
                               "starseed/ladder/champion/tokenizer.json", "starseed/ladder/tasks/arc-easy.jsonl",
                               "starseed/configs/nova-ada.toml"}, "packs, the ladder (not every past model, not downloads) "
      "and configs", sorted(h.big_sources()))
st, r = call(port, "POST", "/backups/big", {"run": True})
check(st == 400 and "Also copy to" in r.get("error", ""), "mirroring needs the copy folder", r)

usb = os.path.join(tmp, "usb")
os.makedirs(usb)
call(port, "POST", "/backups/config", {"copy_to": usb, "keep": 5})
st, r = call(port, "POST", "/backups/big", {"big_ladder_all": True})
check(st == 200 and r["big_ladder_all"] and r["copy_to"] == usb and r["files"] == 7, "every past model can be "
      "included too", r)
st, r = call(port, "POST", "/backups/config", {"keep": 6})
st, r = call(port, "GET", "/backups/big")
check(r["big_ladder_all"], "changing the nightly backup's settings keeps the big ones")
st, r = call(port, "POST", "/backups/big", {"run": True})
mirror = os.path.join(usb, "stellai-big")
check(st == 200 and r["last"]["copied"] == 7 and os.path.getsize(os.path.join(mirror, "starseed", "ladder", "champion",
      "model.pt")) == 5000, "the first mirror copies everything", r.get("last"))
st, r = call(port, "POST", "/backups/big", {"run": True})
check(r["last"]["copied"] == 0, "the second copies nothing (nothing changed)", r["last"])
time.sleep(1.1)
open(os.path.join(ss, "ladder", "champion", "model.pt"), "wb").write(b"y" * 6000)
os.remove(os.path.join(h.packs_dir(), "voice-1.gguf"))
call(port, "POST", "/backups/big", {"big_ladder_all": False, "big_runs": True})
st, r = call(port, "POST", "/backups/big", {"run": True})
check(r["last"]["copied"] == 2 and os.path.getsize(os.path.join(mirror, "starseed", "ladder", "champion", "model.pt"))
      == 6000, "a new champion is copied, and a run's checkpoint when asked", r["last"])
check(not os.path.exists(os.path.join(mirror, "packs", "voice-1.gguf")) and
      not os.path.exists(os.path.join(mirror, "starseed", "ladder", "models")), "what's gone or left out is removed "
      "from the mirror", r["last"])
check(os.path.isfile(os.path.join(mirror, "starseed", "runs", "nova", "ckpt.pt")) and
      not os.path.exists(os.path.join(mirror, "starseed", "runs", "nova", "notes.txt")), "a run keeps only its checkpoint")

# restore
open(os.path.join(mirror, "packs", "graft-2.gguf"), "wb").write(b"g" * 100)
os.remove(os.path.join(ss, "ladder", "ladder.json"))
st, r = call(port, "POST", "/backups/big/restore", {})
check(st == 200 and r == {"packs": 1, "starseed": 1} and os.path.isfile(os.path.join(h.packs_dir(), "graft-2.gguf"))
      and os.path.isfile(os.path.join(ss, "ladder", "ladder.json")), "restoring copies back only what's missing or "
      "different", r)

# the nightly backup mirrors too
os.remove(os.path.join(mirror, "starseed", "configs", "nova-ada.toml"))
st, r = call(port, "POST", "/backups", {})
check(st == 200 and os.path.isfile(os.path.join(mirror, "starseed", "configs", "nova-ada.toml")), "the nightly backup "
      "brings the mirror up to date", r)
call(port, "POST", "/backups/big", {"big": False})
os.remove(os.path.join(mirror, "starseed", "configs", "nova-ada.toml"))
call(port, "POST", "/backups", {})
check(not os.path.exists(os.path.join(mirror, "starseed", "configs", "nova-ada.toml")), "and doesn't when it's off")

# Test the trainer
compile(h.TRAINER_SELFTEST, "selftest.py", "exec")
for name in ("the card", "4-bit loading", "LoRA training", "two packs and the spectral penalty", "compressing a pack",
             "turning a pack into GGUF", "Unsloth"):
    check(f'"{name}"' in h.TRAINER_SELFTEST, f"the trainer test checks {name}")
check("PagedAdamW8bit" in h.TRAINER_SELFTEST and "def spectral_penalty" in h.TRAINER_SELFTEST and
      "def pack_compress_pair" in h.TRAINER_SELFTEST, "it runs the graft's own penalty and compression code")
st, r = call(port, "POST", "/training/selftest", {})
check(st == 400 and "trainer" in r.get("error", ""), "it asks for the trainer first", r)
done()
