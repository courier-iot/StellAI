# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Backups of the big things (0.63) ------------------------------------------------------------------------------
# The nightly zips hold settings, chats and memories (small, 14 kept). What takes days to make is big: her packs (the
# trained personality, the character graft, imported ones) and Starseed's ladder with its champion model. Putting
# those in every zip would fill a drive, so they're *mirrored* instead: one copy in <copy folder>/stellai-big/,
# refreshed after each backup, copying only files that changed. It needs the "Also copy to" folder (on another drive,
# so one dead disk can't take both); a copy on the same disk wouldn't protect anything.
#
#   stellai-big/packs/…              every pack file (packs.json is already in the nightly zips)
#   stellai-big/starseed/ladder/…    scores, the champion (model + tokenizer), the exam and its questions
#   stellai-big/starseed/configs/…   training configs
#   (optional) every model ever on the ladder, and the latest checkpoint of each training run

BIG_DIR_NAME = "stellai-big"
BIG = {"last": None, "error": "", "running": False}


def big_settings():
    c = backup_config()
    try:
        with open(BACKUP["config"]) as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        raw = {}
    return {"big": bool(raw.get("big", True)), "big_ladder_all": bool(raw.get("big_ladder_all", False)),
            "big_runs": bool(raw.get("big_runs", False)), "copy_to": c["copy_to"]}


def _starseed_folder():
    try:
        f = starseed_settings().get("folder") or starseed_dir()
    except Exception:   # noqa: BLE001 - Starseed's part may be missing in a cut-down build
        return ""
    return f if f and os.path.isdir(f) else ""


def big_sources(cfg=None):
    """{relative path in the mirror: absolute source file} for everything big that's worth keeping."""
    cfg = cfg or big_settings()
    out = {}
    try:
        pd = packs_dir()
    except Exception:   # noqa: BLE001
        pd = ""
    if pd and os.path.isdir(pd):
        for f in sorted(os.listdir(pd)):
            if f.endswith(".gguf") and os.path.isfile(os.path.join(pd, f)):
                out["packs/" + f] = os.path.join(pd, f)
    sf = _starseed_folder()
    if sf:
        for sub in ("ladder", "configs"):
            root = os.path.join(sf, sub)
            for dirpath, dirs, files in os.walk(root):
                rel_dir = os.path.relpath(dirpath, sf).replace(os.sep, "/")
                if rel_dir.startswith("ladder/_downloads"):
                    continue
                if rel_dir.startswith("ladder/models") and not cfg["big_ladder_all"]:
                    continue
                for f in files:
                    if not f.endswith((".tmp", ".part")):
                        out[f"starseed/{rel_dir}/{f}"] = os.path.join(dirpath, f)
        if cfg["big_runs"]:
            runs = os.path.join(sf, "runs")
            if os.path.isdir(runs):
                for r in sorted(os.listdir(runs)):
                    for f in ("ckpt.pt", "tokenizer.json", "config.json"):
                        p = os.path.join(runs, r, f)
                        if os.path.isfile(p):
                            out[f"starseed/runs/{r}/{f}"] = p
    return out


def _same(src, dst):
    try:
        a, b = os.stat(src), os.stat(dst)
    except OSError:
        return False
    return a.st_size == b.st_size and int(a.st_mtime) == int(b.st_mtime)


def big_mirror(dest_root=None):
    """Brings the mirror up to date: copies what's new or changed, removes what's gone. Returns a summary."""
    cfg = big_settings()
    dest_root = dest_root or (os.path.join(cfg["copy_to"], BIG_DIR_NAME) if cfg["copy_to"] else "")
    if not dest_root:
        raise ValueError("set \"Also copy to\" (a folder on another drive) first")
    if BIG["running"]:
        raise RuntimeError("the big backup is already running")
    BIG["running"] = True
    try:
        src = big_sources(cfg)
        copied, size = 0, 0
        for rel, path in src.items():
            dst = os.path.join(dest_root, *rel.split("/"))
            size += os.path.getsize(path)
            if _same(path, dst):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(path, dst + ".part")
            os.replace(dst + ".part", dst)
            copied += 1
        removed = 0
        keep = {os.path.normpath(os.path.join(dest_root, *rel.split("/"))) for rel in src}
        for top in ("packs", "starseed"):
            for dirpath, _, files in os.walk(os.path.join(dest_root, top), topdown=False):
                for f in files:
                    p = os.path.normpath(os.path.join(dirpath, f))
                    if p not in keep:
                        os.remove(p)
                        removed += 1
                if dirpath != os.path.join(dest_root, top) and not os.listdir(dirpath):
                    os.rmdir(dirpath)
        BIG.update(last={"time": _now_ms(), "files": len(src), "bytes": size, "copied": copied, "removed": removed,
                         "folder": dest_root}, error="")
        log(f"big backup: {len(src)} file(s), {size // 1048576} MB, {copied} copied, {removed} removed")
        return BIG["last"]
    except Exception as e:
        BIG["error"] = str(e)[:300]
        raise
    finally:
        BIG["running"] = False


def big_status():
    cfg = big_settings()
    src = big_sources(cfg)
    return {**cfg, "files": len(src), "bytes": sum(os.path.getsize(p) for p in src.values() if os.path.isfile(p)),
            "last": BIG["last"], "error": BIG["error"], "running": BIG["running"],
            "ready": bool(cfg["copy_to"]), "folder": os.path.join(cfg["copy_to"], BIG_DIR_NAME) if cfg["copy_to"] else ""}


def save_big_settings(data):
    try:
        with open(BACKUP["config"]) as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        raw = {}
    for k in ("big", "big_ladder_all", "big_runs"):
        if k in data:
            raw[k] = bool(data[k])
    with open(BACKUP["config"], "w") as f:
        json.dump(raw, f)
    return big_status()


def big_restore(src_root=None):
    """Copies the mirror back: packs into the packs folder, Starseed's ladder/configs/runs into its folder (files
    already there and identical are left alone). Her model reloads to pick the packs up."""
    cfg = big_settings()
    src_root = src_root or (os.path.join(cfg["copy_to"], BIG_DIR_NAME) if cfg["copy_to"] else "")
    if not src_root or not os.path.isdir(src_root):
        raise ValueError("no big backup found (set \"Also copy to\" to the folder that holds stellai-big)")
    targets = {"packs": packs_dir(), "starseed": _starseed_folder()}
    done = {"packs": 0, "starseed": 0}
    for top, dest in targets.items():
        root = os.path.join(src_root, top)
        if not os.path.isdir(root):
            continue
        if not dest:
            raise ValueError("Starseed isn't installed here yet: install it first, then restore")
        for dirpath, _, files in os.walk(root):
            for f in files:
                s = os.path.join(dirpath, f)
                d = os.path.join(dest, os.path.relpath(s, root))
                if _same(s, d):
                    continue
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d + ".part")
                os.replace(d + ".part", d)
                done[top] += 1
    if done["packs"]:
        write_packs_list()
        _reload_model()
    timeline_add("backup", "Restored the big backup", f"{done['packs']} pack file(s), {done['starseed']} Starseed file(s)")
    return done


def _big_routes(routes, cfg, chats):
    @routes.add("GET", "/backups/big")
    def get_big(self, path, m):
        return self.send_json(200, big_status())

    @routes.add("POST", "/backups/big")   # {big, big_ladder_all, big_runs} to change settings; {run: true} to run it now
    def post_big(self, path, m):
        try:
            data = json_body(self, 2000)
            if data.get("run"):
                big_mirror()
                return self.send_json(200, big_status())
            return self.send_json(200, save_big_settings(data))
        except (ValueError, RuntimeError, OSError) as e:
            return self.send_json(400, {"error": str(e)})

    @routes.add("POST", "/backups/big/restore")
    def post_big_restore(self, path, m):
        try:
            return self.send_json(200, big_restore())
        except (ValueError, OSError) as e:
            return self.send_json(400, {"error": str(e)})


EXTRA_ROUTES.append(_big_routes)
