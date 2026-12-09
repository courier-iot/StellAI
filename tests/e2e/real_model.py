"""End-to-end check with a small REAL model (not the stand-in): the hub answers, uses a tool when it should, and
saves the reply. GitHub runs it weekly and on request (.github/workflows/e2e.yml) with llama.cpp built from the
same version the phone uses and Qwen2.5-1.5B-Instruct; it doesn't block releases, it shows when a model or llama.cpp
change makes Stella worse at the basics.

    STELLAI_E2E_LLAMA=http://127.0.0.1:8080 python3 tests/e2e/real_model.py
Prints a score; exits 1 if the basics (a plain answer) fail, and reports the tool checks as warnings."""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helpers import check, done, start_hub  # noqa: E402

LLAMA = os.environ.get("STELLAI_E2E_LLAMA", "http://127.0.0.1:8080")
h, web, tmp, port = start_hub(llama=LLAMA)


def ask(cid, text, mode=""):
    ts = int(time.time() * 1000)
    h.CHATS.sync(0, [{"id": cid, "title": cid, "created_at": ts, "updated_at": ts, "mode": mode}],
                 [{"id": f"{cid}-u", "conv_id": cid, "role": "user", "text": text, "created_at": ts + 5,
                   "updated_at": ts + 5}])
    body = {"client": "web", "name": "Stella", "fresh": False, "now": "2026-12-09T09:00:00-06:00",
            "now_line": "Current time: Wednesday 2026-12-09 09:00 UTC-06:00", "auto_level": "off"}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/chats/{cid}/reply", data=json.dumps(body).encode(),
                                 method="POST", headers={"Authorization": "Bearer s", "Content-Type": "application/json"})
    events = []
    with urllib.request.urlopen(req, timeout=600) as f:
        for line in f:
            events.append(json.loads(line))
    rows = h.CHATS.db.execute("SELECT role, text FROM messages WHERE conv_id=? AND deleted=0 ORDER BY created_at",
                              (cid,)).fetchall()
    return events, rows


score, total = 0, 0
ev, rows = ask("e1", "Say hello in one short sentence.")
answer = next((t for r, t in reversed(rows) if r == "assistant"), "")
check(ev[-1]["type"] == "done" and not ev[-1].get("error") and len(answer) > 3, "a real model answers", (ev[-1:], rows))

for cid, text, tool, expect in (
        ("e2", "What is 1234 times 5678? Use the calculator tool.", "calculate", "7006652"),
        ("e3", "What's the resistor for a red LED (2 V, 20 mA) on 5 V? Use your LED resistor tool.", "led_resistor", "150"),
        ("e4", "Remind me to water the plants tomorrow at 9am.", "set_reminder", "")):
    total += 1
    ev, rows = ask(cid, text)
    used = [e.get("name") for e in ev if e.get("type") == "tool"]
    final = next((t for r, t in reversed(rows) if r == "assistant"), "")
    ok = tool in used and (not expect or expect in final.replace(",", "").replace(" ", ""))
    score += ok
    print(("PASS" if ok else "WARN") + f"  {tool}: {final[:120]!r}")
print(f"tool use: {score}/{total}")
with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a") as f:
    f.write(f"### Real-model check\n\nA plain answer works; tools used correctly in {score} of {total} cases.\n")
done()
