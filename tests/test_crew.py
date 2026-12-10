"""0.55: the crew. Stella plans a larger job, simpler workers do the steps (each limited to its role's tools), checkers
send work back with notes, publishers only reach the owner's own places after asking, and every job has a budget.
The stand-in model plays the planner and the workers (tests/fakes/fake_llama.py)."""
import atexit
import os
import tempfile
import time

from helpers import call, check, done, fake_model, start_hub

os.environ["STELLAI_UPKEEP_TICK"] = "3600"
fl = fake_model(18965, 8192)
atexit.register(fl.terminate)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18965")
shop = tempfile.mkdtemp()


def wait_state(jid, states, secs=60):
    end = time.time() + secs
    while time.time() < end:
        j = h.crew_job(jid)
        if j and j["state"] in states:
            return j
        time.sleep(0.1)
    check(False, f"job reached {states}", h.crew_job(jid))
    return h.crew_job(jid)


def seen():
    return call(18965, "GET", "/seen", key="")[1]


# ---- settings, destinations, where it runs ------------------------------------------------------------------------------
st, r = call(port, "POST", "/crew", {"settings": {"destinations": [{"name": "Shop", "id": "shop", "kind": "folder",
                                                                    "target": "/no/such/folder"}]}})
check(st == 400 and "must exist" in r["error"], "a folder destination must exist", r)
r = call(port, "POST", "/crew", {"settings": {"destinations": [
    {"name": "Shop", "id": "shop", "kind": "folder", "target": shop},
    {"name": "Phone", "id": "phone", "kind": "notify", "trusted": True}]}})[1]
check([d["id"] for d in r["settings"]["destinations"]] == ["shop", "phone"] and r["engine"]["where"] == "main",
      "destinations saved; with no crew host or helper the crew takes turns on the main model", r["engine"])
check(r["engine"]["parallel"] == 1 and r["engine"]["fix"], "one at a time there, with a recommendation", r["engine"])
crewhost = fake_model(18966, 8192)
atexit.register(crewhost.terminate)
r = call(port, "POST", "/crew", {"settings": {"url": "http://127.0.0.1:18966"}})[1]
check(r["engine"]["where"] == "host" and r["engine"]["parallel"] == 2 and r["engine"]["rating"] == "good",
      "a crew host: two at a time, beside Stella", r["engine"])
call(port, "POST", "/crew", {"settings": {"url": ""}})
crewhost.terminate()
check(call(port, "POST", "/crew", {"settings": {"where": "everywhere"}})[0] == 400, "where must make sense")

# ---- the plan is made safe -------------------------------------------------------------------------------------------------
steps, budget = h.crew_check_plan({"steps": [
    {"id": "s1", "role": "scout", "brief": "find it", "needs": ["s7"]},
    {"id": "s2", "role": "wizard", "brief": "magic"},
    {"id": "s3", "role": "checker", "brief": "check", "needs": ["s1", "s9"]},
    {"id": "s4", "role": "checker", "brief": "check nothing"},
    {"id": "s5", "role": "publisher", "needs": ["s3"], "to": "somewhere-else"},
    {"id": "s6", "role": "publisher", "needs": ["s3"], "to": "shop"}], "minutes": 9999})
check([x["id"] for x in steps] == ["s1", "s3", "s6"] and steps[0]["needs"] == [] and steps[1]["needs"] == ["s1"],
      "unknown roles, checkers of nothing and unknown destinations are dropped; needs only earlier steps", steps)
check(budget["minutes"] == 240 and budget["rounds"] == 2, "the budget is capped", budget)
try:
    h.crew_check_plan({"steps": [{"role": "wizard", "brief": "x"}]})
    check(False, "an empty plan is refused")
except ValueError:
    check(True, "a plan with nothing usable is refused")

# ---- a research job: planned, run side by side, checked, sent back once, reported ---------------------------------------------
h.HELPER["url"] = ""
r, said = h.tool_crew({"action": "start", "goal": "compare the fuel economy of used cars under $15k FAIL-ONCE"})
check(r["state"] == "running" and [x["role"] for x in r["steps"]] == ["scout", "scout", "calculator", "checker"],
      "Stella plans it (the made-up role is dropped) and the crew starts", said)
job = wait_state(r["id"], ("done", "failed"))
s = {x["id"]: x for x in job["steps"]}
check(job["state"] == "done" and s["s4"]["state"] == "passed", "the job finishes with its check passed", job["state"])
check(s["s1"]["round"] == 2 and s["s1"]["versions"] == 2 and "Add a source" in s["s1"]["notes"],
      "the checker sent the first scout back once, with its notes", s["s1"])
check("9.76" in s["s3"]["output"], "the calculator's numbers come from a tool, not its head", s["s3"]["output"])
check("findings.md" in h._board_files(job["id"], "s1") and os.path.isfile(h._crew_dir(job["id"], "s1", "v1.md")),
      "every step's work is on the board, with versions")
check(job["report"] and job["used"]["seconds"] >= 0, "Stella writes the report", job["report"][:200])
roles = {}
for role, names in seen()["crew"]:
    roles.setdefault(role, set()).update(names)
check(roles["scout"] and roles["scout"] <= h.crew_role_tools("scout") and "crew_verdict" not in roles["scout"],
      "a scout is offered only a scout's tools", roles.get("scout"))
check("crew_verdict" in roles["checker"] and "crew_board_write" not in roles["checker"],
      "a checker can give a verdict, not change the work", roles.get("checker"))
check(not any("home_assistant" in n or n in ("remember", "set_reminder", "crew") for ns in roles.values() for n in ns),
      "no worker gets the home, the owner's memory or the crew itself")
check(h.chat_private(f"crew-{job['id']}-s1-1"), "workers' chats are private (never learned from)")
check(call(port, "GET", f"/crew/{job['id']}")[1]["steps"][0]["files"] == ["findings.md"], "the panel shows the board")

# ---- a role can't step outside its tools; the page budget holds -------------------------------------------------------------
r = h.crew_start("try something outside the role", steps=[{"id": "s1", "role": "scout", "brief": "try the lights"}])
job = wait_state(r["id"], ("done", "failed"))
check("Not for a scout" in str(h._reply_messages(f"crew-{r['id']}-s1-1")), "a scout trying the lights is refused")
gate = h._crew_gate({"crew": {"job": r["id"], "step": "s1", "role": "scout"}}, "c", "fetch_page", {"url": "x"})
check(gate is None, "reading a page counts towards the budget")
h._crew_update(r["id"], lambda j: j["used"].update(pages=j["budget"]["pages"]))
gate = h._crew_gate({"crew": {"job": r["id"], "step": "s1", "role": "scout"}}, "c", "fetch_page", {"url": "x"})
check(gate and "budget" in gate[0]["error"], "and stops when it's used up", gate)
check(h.tool_visible({}, "crew_verdict") is False and h._crew_gate({}, "c", "crew_board_write", {}) is not None,
      "the crew's own tools are never offered or allowed in a normal chat")
check(not h.profile_allows({"role": "adult"}, "crew") and h.profile_allows({"role": "owner"}, "crew"), "owner only")

# ---- a make-and-publish job: the plan waits for an OK, publishing asks again ---------------------------------------------------
r, said = h.tool_crew({"action": "start", "goal": "research cars and publish the comparison to the shop folder"})
check(r["state"] == "proposed" and "waiting for your OK" in said, "a plan that publishes waits for the owner", said)
pending = [a for a in call(port, "GET", "/approvals")[1].get("approvals", []) if a.get("tool") == "crew_plan"]
check(pending, "the OK is in the approval inbox (and so on the phone)", pending)
call(port, "POST", f"/crew/{r['id']}/approve", {})
wait_state(r["id"], ("running", "done"))
end = time.time() + 60
ask = None
while time.time() < end and not ask:
    ask = next((a for a in call(port, "GET", "/approvals")[1].get("approvals", [])
                if a.get("tool") == "crew_publish" and a.get("status", "pending") == "pending"), None)
    time.sleep(0.1)
check(ask and "Shop" in ask["title"], "publishing asks first (the shop folder isn't trusted)", ask)
h.approval_decide(ask["id"], True, "test")
job = wait_state(r["id"], ("done", "failed"))
out = [os.path.join(dp, f) for dp, _, fs in os.walk(shop) for f in fs]
check(job["state"] == "done" and any(f.endswith("s3-result.md") for f in out) and any("findings.md" in f for f in out),
      "then the results are copied to the shop folder", out)

# ---- a check that never passes goes to the owner -------------------------------------------------------------------------------
r = h.crew_start("a design that never passes FAIL-ALWAYS", steps=[
    {"id": "s1", "role": "maker", "brief": "design an organiser", "mode": "cad"},
    {"id": "s2", "role": "checker", "brief": "check it", "needs": ["s1"]}])
job = wait_state(r["id"], ("needs_you", "done", "failed"))
check(job["state"] == "needs_you" and job["question"], "after its rounds, a failing check asks the owner", job["state"])
check(job["steps"][0]["round"] == 2 and job["steps"][1]["state"] == "needs_you", "two rounds first", job["steps"])
call(port, "POST", f"/crew/{r['id']}/accept", {})
job = wait_state(r["id"], ("done", "failed"))
check(job["state"] == "done" and job["steps"][1]["state"] == "passed", "accepted by the owner, the job finishes")

# ---- cancelling, scheduled crew jobs, the health check ----------------------------------------------------------------------------
r = h.crew_start("research something slowly", steps=[{"id": "s1", "role": "scout", "brief": "find things"},
                                                      {"id": "s2", "role": "scout", "brief": "more", "needs": ["s1"]}])
call(port, "POST", f"/crew/{r['id']}/cancel", {})
time.sleep(1)
check(h.crew_job(r["id"])["state"] == "cancelled", "a job can be cancelled")
j = h.job_save({"name": "Weekly car check", "kind": "crew", "prompt": "compare the fuel economy of new listings",
                "repeat": "weekly", "weekday": 0, "time": "08:00"})
res = h.run_job(j["id"])
check(res.startswith("crew job") and any(x["origin"].startswith("job") for x in h.crew_jobs()),
      "a scheduled job can hand a goal to the crew", res)
lines = []
h._crew_doctor(lambda *a: lines.append(a))
check(lines and lines[0][0] == "Crew" and "at a time" in lines[0][2], "the health check says where the crew runs", lines)
check(call(port, "GET", "/crew")[1]["jobs"], "the panel lists the jobs")
done()
