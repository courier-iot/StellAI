"""0.54: the smarter household. Kiosk screens (a shop counter or front desk: Stella's personality, the owner's notes,
nothing of the home, customers remembered only when they want), adults' own learning, and Auto mode weighing the
bigger model's energy against what the message needs."""
import atexit
import json
import os
import time

from helpers import call, check, done, fake_model, start_hub

os.environ["STELLAI_UPKEEP_TICK"] = "3600"
fl = fake_model(18975, 8192)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18975")
atexit.register(fl.terminate)

# ---- a kiosk ------------------------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/people", {"name": "Front desk", "role": "kiosk"})
desk = next(p for p in r["profiles"] if p["name"] == "Front desk")
check(st == 200 and desk["role"] == "kiosk" and desk["label"] == "Kiosk", "a kiosk is added like a person", desk)
st, r = call(port, "POST", "/people", {"id": desk["id"], "about": "Open 9 to 5, Monday to Saturday. Repairs from $40.",
                                       "greeting": "Hi! Welcome to the bike shop.", "reset_minutes": 3})
desk = next(p for p in r["profiles"] if p["id"] == desk["id"])
check(desk["about"].startswith("Open 9 to 5") and desk["reset_minutes"] == 3 and desk["remember_customers"] is False,
      "it keeps what the owner wrote for it; customers aren't remembered unless turned on", desk)
st, r = call(port, "POST", "/people", {"name": "Alex", "role": "adult"})
alex = next(p for p in r["profiles"] if p["name"] == "Alex")


def plan(profile, query="turn on the light, what are your hours, and add milk to my list"):
    return h.plan_context({"chat_id": "k-" + (profile or "o"), "query": query, "fixed": "x", "split": True,
                           "mode": "general", "mode_tools": "all", "profile": profile,
                           "messages": [{"role": "user", "content": query}]})


h.CHATS.add_memory("The owner's bank is in Regina", "user")
k = plan(desk["id"])
check(set(k["tools"]) <= h.KIOSK_TOOLS and "add_to_list" not in k["tools"] and "web_search" not in k["tools"]
      and "customer_note" not in k["tools"], "a kiosk gets almost no tools: no lists, no web, no customer notes yet", k["tools"])
check("bank" not in k["memory_context"] and "Open 9 to 5" in k["memory_context"] and "Front desk" in k["memory_context"],
      "none of the owner's memories, only the kiosk's notes", k["memory_context"][:300])
check(not h.profile_allows(desk, "mcp__home_assistant__HassTurnOn") and not h.profile_allows(desk, "announce"),
      "and nothing in the home")
res = h.tool_gate({"profile": desk["id"]}, "c1", "remember", {"fact": "x"})
check(res and res[0]["ok"] is False, "it can't use the owner's memory", res)
call(port, "POST", "/people", {"id": desk["id"], "remember_customers": True, "web": True})
k = plan(desk["id"], "my name is Jo, what are your hours?")
check({"customer_lookup", "customer_note", "web_search"} <= set(k["tools"]) and "ask whether" in k["memory_context"],
      "remembering customers (and the web) when the owner turns it on", k["tools"])
owner = plan("")
check(not {"customer_lookup", "customer_note", "learn_from_me"} & set(owner["tools"]), "the owner never gets kiosk tools")

# customers: their own notes, on that kiosk only
h.set_current_person(desk["id"])
r, said = h.tool_customer_lookup({"name": "Jo"})
check(r == {"known": False}, "a new customer", r)
h.tool_customer_note({"name": "Jo", "note": "rides a blue Trek, size M"})
r, said = h.tool_customer_lookup({"name": "  jo "})
check(r["known"] and r["notes"] == ["rides a blue Trek, size M"] and "Jo" in said, "and remembered next time", r)
try:
    h.tool_customer_note({"name": "Jo", "note": "card 4111 1111 1111 1111"})
    check(False, "no card numbers")
except ValueError:
    check(True, "a card number is never kept on a shop screen")
h.tool_customer_note({"name": "Kim", "note": "wants a call when the tubes arrive"})
h.set_current_person(None)
try:
    h.tool_customer_lookup({"name": "Jo"})
    check(False, "customer notes only on a kiosk")
except ValueError:
    check(True, "customer notes only work on a kiosk")
check(sorted(c["name"] for c in call(port, "GET", f"/people/{desk['id']}/customers")[1]["customers"]) == ["Jo", "Kim"],
      "the owner sees who it remembers")
h.set_current_person(desk["id"])
r, _ = h.tool_customer_forget({"name": "Kim"})
check(r["forgotten"] and len(h.customers_of(desk["id"])) == 1, "a customer can ask to be forgotten")
h.set_current_person(None)

# its screen: chatting and its avatar, nothing of the household
dev = call(port, "POST", "/devices", {"name": "Counter tablet", "profile": desk["id"]})[1]
kk = dev["key"]
me = call(port, "GET", "/devices/me", key=kk)[1]["device"]
check(me["kiosk"] == {"name": "Front desk", "greeting": "Hi! Welcome to the bike shop.", "reset_minutes": 3},
      "the screen learns it's a kiosk, its greeting and when to start fresh", me)
for method, path in (("GET", "/lists"), ("GET", "/reminders"), ("GET", "/screens"), ("POST", "/avatar/config"),
                     ("GET", "/memories"), ("GET", "/media/now")):
    st, _ = call(port, method, path, {} if method == "POST" else None, key=kk)
    check(st == 403, f"a kiosk can't {method} {path}", st)
check(call(port, "GET", "/avatar/config", key=kk)[0] == 200, "but it can load its avatar")
h.AVATAR_BUS.post({"state": "reply", "text": "Your dentist is at 3"})          # the owner's reply on another screen
check(call(port, "POST", "/avatar/event", {"state": "talking", "text": "Welcome!"}, key=kk)[0] == 200, "it says what it's doing")
check(call(port, "POST", "/avatar/event", {"state": "announce", "text": "Everyone out"}, key=kk)[0] == 403,
      "but it can't announce to the house")
evs = call(port, "GET", "/avatar/events?since=0", key=kk)[1]["events"]
check([e["text"] for e in evs] == ["Welcome!"], "it sees only its own events, never the household's", evs)
home = call(port, "GET", "/avatar/events?since=0")[1]["events"]
check("Welcome!" not in [e["text"] for e in home] and "Your dentist is at 3" in [e["text"] for e in home],
      "and the home's screens never see the kiosk's", home)
h.estop("test")
check(any(e["state"] == "estop" for e in call(port, "GET", "/avatar/events?since=0", key=kk)[1]["events"]),
      "the emergency stop still reaches it")
h.estop_release("test")

# a kiosk's chats are private, and go after its days
h.set_current_person(None)
now = h._now_ms()
h.CHATS.sync(0, [{"id": "kiosk-old", "title": "old", "created_at": now - 90 * 86400_000, "updated_at": now - 90 * 86400_000}], [])
with h.CHATS.lock:
    h.CHATS.db.execute("INSERT OR REPLACE INTO chat_people VALUES(?,?,?)", ("kiosk-old", desk["id"], now))
    h.CHATS.db.commit()
items = h.customers_of(desk["id"])
items["jo"]["last"] = now - 90 * 86400_000
h._save_customers(desk["id"], items)
gone = h.kiosk_cleanup()
check(gone == {"customers": 1, "chats": 1}, "customers and chats older than its days are forgotten", gone)
with h.CHATS.lock:
    check(h.CHATS.db.execute("SELECT deleted FROM conversations WHERE id='kiosk-old'").fetchone()[0] == 1, "deleted")

lines = []
h._household_doctor(lambda *a: lines.append(a))
check(any(l[0] == "Kiosk Front desk" and l[1] == "ok" and "remembers customers" in l[2] for l in lines),
      "the health check describes each kiosk", lines)

# ---- adults' own learning --------------------------------------------------------------------------------------------
h._quick_model = lambda body, timeout=120, helper_timeout=60: {"choices": [{"message": {"content": json.dumps(
    {"add": ["Alex rides a gravel bike to work", "The owner's bank is in Regina"], "update": [], "remove": []})}}]}
check(h.learns_from(h.profile_get(alex["id"])), "adults are learned from, by default")
res = h.learn_person(h.profile_get(alex["id"]), [{"role": "user", "text": "I ride my gravel bike to work"}])
facts = [m["text"] for m in h.person_facts(alex["id"])]
check("Alex rides a gravel bike to work" in facts and all(m.get("how") == "learned" for m in h.person_facts(alex["id"])),
      "into their own memory", facts)
check(h.CHATS.memories() and all("gravel" not in m["text"] for m in h.CHATS.memories()), "never into the owner's")
a = plan(alex["id"], "what do you know about me?")
check("gravel bike" in a["memory_context"], "and it's used in their chats", a["memory_context"][:200])
res = h.tool_gate({"profile": alex["id"]}, "c2", "forget", {"memory": "gravel"})
check(res and res[0]["ok"] and not any("gravel" in m["text"] for m in h.person_facts(alex["id"])),
      "an adult can have Stella forget something of theirs", res)
check(h.tool_gate({"profile": alex["id"]}, "c2", "forget", {"memory": "bank"})[0]["ok"] and
      any("bank" in m["text"] for m in h.CHATS.memories()), "only ever from their own memory, never the owner's")
h.set_current_person(alex["id"])
h.tool_learn_from_me({"on": False})
h.set_current_person(None)
check(not h.learns_from(h.profile_get(alex["id"])), "\"stop learning about me\" turns it off")
check(h.profile_allows(h.profile_get(alex["id"]), "learn_from_me") and not h.profile_allows({"role": "kid"}, "learn_from_me"),
      "only adults have that switch")

# ---- energy-aware Auto mode -----------------------------------------------------------------------------------------
check(h.energy_settings()["mode"] == "balanced", "Balanced is the default")
h._write_json("energy.json", {"save_energy": True})
check(h.energy_settings()["mode"] == "save", "an older \"Save energy\" setting carries over")
r = call(port, "POST", "/energy", {"mode": "balanced", "peak": "17-21"})[1]
check(r["mode"] == "balanced" and r["peak"] == "17-21" and r["save_energy"] is False, "set over the web", r)
check(call(port, "POST", "/energy", {"peak": "five o'clock"})[0] == 400, "peak hours must make sense")
check(h.in_peak_hours("17-21", time.struct_time((2026, 1, 1, 18, 0, 0, 0, 1, 0))) and
      h.in_peak_hours("22-6", time.struct_time((2026, 1, 1, 2, 0, 0, 0, 1, 0))) and
      not h.in_peak_hours("17-21", time.struct_time((2026, 1, 1, 9, 0, 0, 0, 1, 0))), "peak hours, also overnight")
call(port, "POST", "/energy", {"peak": ""})
h.on_battery = lambda: False
h.deep_available = lambda: True
h.deep_settings = lambda: {"lane": "auto"}
design = "Design me a bracket for a 40 mm fan with two M3 holes"
check(h.choose_lane("cad", design) == "deep" and "worth it" in h.LANE_CHOICE["why"],
      "not measured yet: the bigger model as before", h.LANE_CHOICE)
log = [{"ts": h._now_ms(), "lane": "fast", "s": 3, "wh": 0.1, "src": "gpu"}] * 3 + \
      [{"ts": h._now_ms(), "lane": "deep", "s": 30, "wh": 1.6, "src": "gpu"}] * 3
h._write_json("energy-log.json", log)
check(h.deep_cost_ratio() == 16.0, "measured: a bigger answer takes 16× the energy here", h.deep_cost_ratio())
check(h.choose_lane("cad", design) == "fast" and "16" in h.LANE_CHOICE["why"],
      "Balanced: a short design question isn't worth 16×", h.LANE_CHOICE)
big = design + ". Then step by step:\n" + "\n".join(f"{i}. a detailed requirement about the mount, the screws and the "
                                                     "airflow that matters" for i in range(1, 20)) + "\n```\nnotes\n```"
check(h.choose_lane("cad", big) == "deep", "a big, detailed job still is", h.LANE_CHOICE)
call(port, "POST", "/energy", {"mode": "speed"})
check(h.choose_lane("cad", design) == "deep", "Speed first: whenever it helps")
call(port, "POST", "/energy", {"mode": "balanced"})
h.on_battery = lambda: True
check(h.choose_lane("cad", big) == "fast" and h.LANE_CHOICE["why"] == "on battery", "on battery: the quick model")
h.on_battery = lambda: False
check(h.choose_lane("cad", "think harder about this bracket") == "deep", "asking for it always works")
call(port, "POST", "/energy", {"mode": "save"})
check(h.choose_lane("cad", big) == "fast", "Save energy: only when asked")
h.ENERGY["source"] = "gpu"
lines = []
h._doctor_energy_choice(lambda *a: lines.append(a))
check(lines and "16.0×" in lines[0][2], "the health check says what it costs here", lines)

fl.terminate()
done()
