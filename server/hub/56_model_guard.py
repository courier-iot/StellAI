# Part of stellai_hub.py: build_hub.py joins server/hub/*.py in order into one file (one shared namespace).
# ---- Testing a new model before keeping it (0.43) ----------------------------------------------------------------
# A newer model (or a new llama.cpp) can quietly get worse at what Stella does here: using her tools, your kind of
# questions. With a test set (thumbs up/down and corrections become cases), switching models becomes:
#   1. the current model's score (its last run if it's recent, otherwise the test set runs now),
#   2. the switch,
#   3. the test set on the new model,
#   4. kept if it scores at least about as well (a 10-point drop is allowed for noise), otherwise switched back,
#      with an alert either way.
# Without a test set (fewer than 3 cases) the switch is plain, and the alert says the check couldn't run.

MODEL_GUARD = {"job": None}
GUARD_MIN_CASES = 3
GUARD_SLACK = 0.10
GUARD_BASELINE_MAX_AGE_MS = 7 * 86400_000


def _current_model_key():
    for m in SERVER_CONTROL.catalog():
        if m.get("current"):
            return m["key"], m.get("label") or m["key"]
    return "", ""


def _last_run_for(model_name):
    _learn_tables()
    with CHATS.lock:
        row = CHATS.db.execute("SELECT at, passed, total FROM eval_runs WHERE model=? AND lane='fast' ORDER BY at DESC "
                               "LIMIT 1", (model_name,)).fetchone()
    return row


def _wait_for_model_name(old_name, timeout=900):
    """Waits until the model server answers with a different model loaded."""
    end = time.time() + timeout
    while time.time() < end:
        name = _llama_model_name()
        if name and name != old_name:
            return name
        time.sleep(5)
    return ""


def _guard_job(job, key):
    try:
        old_key, old_label = _current_model_key()
        old_name = _llama_model_name()
        cases = len([c for c in eval_cases() if c["enabled"]])
        if cases < GUARD_MIN_CASES:
            job.update(stage="switching", text="no test set yet: switching without a check")
            job["message"] = SERVER_CONTROL.switch(key)
            job.update(stage="done", text=job["message"] + " (no test set to check it with yet)")
            return
        row = _last_run_for(old_name)
        if row and _now_ms() - row[0] < GUARD_BASELINE_MAX_AGE_MS and row[2]:
            before = row[1] / row[2]
        else:
            job.update(stage="baseline", text=f"running the test set on {old_label} first")
            r = run_evals("fast")
            if "error" in r or not r.get("total"):
                raise RuntimeError(r.get("error") or "the test set didn't run")
            before = r["passed"] / r["total"]
        job.update(stage="switching", text="switching models", before=round(before, 3))
        SERVER_CONTROL.switch(key)
        new_name = _wait_for_model_name(old_name)
        if not new_name:
            raise RuntimeError("the new model didn't load within 15 minutes")
        job.update(stage="testing", text=f"running the test set on {new_name}")
        r = run_evals("fast")
        if "error" in r or not r.get("total"):
            raise RuntimeError(r.get("error") or "the test set didn't run on the new model")
        after = r["passed"] / r["total"]
        job["after"] = round(after, 3)
        pct = lambda x: f"{round(x * 100)}%"
        if after + GUARD_SLACK < before and old_key:
            SERVER_CONTROL.switch(old_key)
            job.update(stage="rolled_back", text=f"{new_name} scored {pct(after)} on her test set against {pct(before)} "
                                                   f"for {old_label}, so {old_label} is back")
            alert_add("Kept the old model", job["text"], "model")
        else:
            job.update(stage="done", text=f"{new_name} kept: {pct(after)} on her test set ({old_label}: {pct(before)})")
            alert_add("New model checked", job["text"], "model")
        timeline_add("model", "Model switch checked", job["text"])
    except Exception as e:   # noqa: BLE001
        job.update(stage="failed", text=str(e)[:400])
        alert_add("Model check didn't finish", job["text"], "model")
    finally:
        job["finished"] = _now_ms()


def guarded_switch(key):
    """Starts a checked switch in the background; returns a message for the user."""
    if not feature_on("model_guard"):
        return SERVER_CONTROL.switch(key)
    j = MODEL_GUARD["job"]
    if j and not j.get("finished"):
        raise ValueError("a model switch is being checked already")
    if not any(m["key"] == key and m.get("installed") for m in SERVER_CONTROL.catalog()):
        raise ValueError("unknown model, or not downloaded yet")
    job = {"key": key, "started": _now_ms(), "stage": "starting", "text": "starting"}
    MODEL_GUARD["job"] = job
    threading.Thread(target=_guard_job, args=(job, key), daemon=True, name="model-guard").start()
    return ("Switching with a check: her test set runs on the new model, and the old one comes back if the new one "
            "does worse. It takes a few minutes; you'll get an alert.")


def _guard_routes(routes, cfg, chats):
    @routes.add("GET", "/server/model-check")
    def get_model_check(self, path, m):
        return self.send_json(200, {"job": MODEL_GUARD["job"], "enabled": feature_on("model_guard"),
                                    "cases": len([c for c in eval_cases() if c["enabled"]])})


EXTRA_ROUTES.append(_guard_routes)
