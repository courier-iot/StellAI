"""0.41: private chats, the recent-work index, the coding work log, record keeping, energy, monitors, quiet hours,
the morning briefing, learning from history (approved tips), and Home: Home Assistant (security devices always ask),
presence and routines, sunrise/sunset, rooms and the wake word on several screens, announcements, find my phone,
cameras and the doorbell."""
import http.server
import json
import os
import threading
import time
import urllib.request

from helpers import call, check, done, fake_model, start_hub

os.environ["STELLAI_UPKEEP_TICK"] = "3600"      # the upkeep loop stays out of the way; the test calls the parts
os.environ["STELLAI_ENERGY_SAMPLE"] = "0.2"

# ---- a stand-in Home Assistant (REST + its MCP server) and weather service ---------------------------------------
HA = {"states": {"binary_sensor.doorbell": "off", "person.me": "not_home", "sensor.pc_plug": "142.5",
                 "binary_sensor.washer": "on"}, "calls": []}
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200 + b"\xff\xd9"


class FakeHA(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer ha-secret" and not self.path.startswith("/v1/forecast"):
            return self._send(401, {"message": "no"})
        if self.path.startswith("/api/states/"):
            e = self.path.rsplit("/", 1)[1]
            attrs = {"friendly_name": "Me" if e == "person.me" else e, "unit_of_measurement": "W"}
            return self._send(200, {"entity_id": e, "state": HA["states"].get(e, "unknown"), "attributes": attrs})
        if self.path.startswith("/api/camera_proxy/"):
            return self._send(200, JPEG, "image/jpeg")
        if self.path.startswith("/v1/forecast"):
            return self._send(200, {"current": {"temperature_2m": -12.4, "weather_code": 71},
                                    "daily": {"temperature_2m_max": [-8.0], "temperature_2m_min": [-19.0],
                                              "precipitation_probability_max": [40], "weather_code": [73]}})
        self._send(404, {})

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer ha-secret":
            return self._send(401, {})
        if "id" not in msg:
            self.send_response(202)
            self.end_headers()
            return
        tools = [{"name": "HassTurnOn", "description": "Turn on", "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "domain": {"type": "string"}}}},
            {"name": "GetLiveContext", "description": "States", "annotations": {"readOnlyHint": True},
             "inputSchema": {"type": "object", "properties": {}}}]
        if msg["method"] == "tools/call":
            HA["calls"].append(msg["params"])
        res = {"initialize": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "home-assistant"}},
               "tools/list": {"tools": tools},
               "tools/call": {"content": [{"type": "text", "text": "done"}]}}[msg["method"]]
        self._send(200, {"jsonrpc": "2.0", "id": msg["id"], "result": res})


ha = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
threading.Thread(target=ha.serve_forever, daemon=True).start()
HA_URL = f"http://127.0.0.1:{ha.server_address[1]}"
os.environ["STELLAI_WEATHER_API"] = HA_URL + "/v1/forecast"

fl = fake_model(18994, 8192)
h, web, tmp, port = start_hub(llama="http://127.0.0.1:18994")


def wait_for(cond, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


def chat(cid, text, mode="", title=None, at=None):
    ts = at or int(time.time() * 1000)
    h.CHATS.sync(0, [{"id": cid, "title": title or cid, "created_at": ts, "updated_at": ts, "mode": mode}],
                 [{"id": f"{cid}-u{ts}", "conv_id": cid, "role": "user", "text": text, "created_at": ts + 1,
                   "updated_at": ts + 1}])


def texts(cid):
    return [t for (t,) in h.CHATS.db.execute("SELECT text FROM messages WHERE conv_id=? AND deleted=0 ORDER BY created_at",
                                             (cid,)).fetchall()]


# ---- private chats and the recent-work index ---------------------------------------------------------------------
chat("bracket", "Design a wall bracket for the router", "cad", "Router bracket")
chat("diary", "My private thoughts about work", "", "Diary")
st, r = call(port, "POST", "/chats/diary/private", {"private": True})
check(st == 200 and h.chat_private("diary") and not h.chat_private("bracket"), "a chat can be made private", r)
idx = h.recent_work_index("new")
check("Router bracket" in idx and "[chat:bracket]" in idx and "Diary" not in idx,
      "new chats get an index of recent work, without private chats", idx)
plan = h.plan_context({"chat_id": "new", "query": "hi", "fixed": "x", "split": True, "mode": "general",
                       "mode_tools": "all", "messages": [{"role": "user", "content": "hi"}]})
check("Recent work" in plan["memory_context"], "the index rides along with a new chat's instructions")
res, _ = h.run_server_tool("recall_past_chat", {"chat": "bracket"})
check(res["ok"] and res["title"] == "Router bracket", "Stella can open an earlier chat from the index", res)
res, _ = h.run_server_tool("recall_past_chat", {"chat": "diary"})
check(not res["ok"] and "private" in res["error"], "but not a private one", res)
h._learn_tables()
mid = h.CHATS.db.execute("SELECT id FROM messages WHERE conv_id='diary'").fetchone()[0]
h.CHATS.db.execute("UPDATE messages SET role='assistant' WHERE id=?", (mid,))
h.CHATS.db.commit()
check(h.rate_message(mid, -1, "too long")["case"] is None, "ratings in private chats aren't learned from")

# ---- coding work log ------------------------------------------------------------------------------------------
chat("code1", "Fix the sync bug", "programmer", "Sync bug")
h.timeline_add("tool", "✓ Read SyncManager.kt", "", "code1")
h.timeline_add("tool", "✓ Committed the fix to stella/sync", "", "code1")
text = h.write_worklog("code1")
check(text and h.worklog_latest()["conv_id"] == "code1", "a quiet coding chat gets a work log entry", text)
plan = h.plan_context({"chat_id": "code2", "query": "carry on", "fixed": "x", "split": True, "mode": "programmer",
                       "mode_tools": "all", "messages": [{"role": "user", "content": "carry on"}]})
check("Last coding session" in plan["memory_context"], "the next coding session starts with it")
check(h.write_worklog("diary") == "", "private chats get no work log")

# ---- record keeping --------------------------------------------------------------------------------------------
h.CHATS.db.execute("INSERT INTO timeline VALUES('old0000001', 1000, 'tool', 'ancient', '', '', '', '', 0)")
h.CHATS.db.commit()
st, r = call(port, "POST", "/retention", {"timeline_days": 10, "nonsense": 3})
check(st == 200 and r["timeline_days"] == 10, "how long records are kept can be set", r)
check(not h.CHATS.db.execute("SELECT 1 FROM timeline WHERE id='old0000001'").fetchone(), "and old ones are cleared")

# ---- energy ----------------------------------------------------------------------------------------------------
h._gpu_watts = lambda: 120.0
call(port, "POST", "/home/assistant", {"url": HA_URL})
h._write_json("mcp-secrets.json", {"home-assistant": "ha-secret"}, private=True)
st, e = call(port, "POST", "/energy", {"power_sensor": "sensor.pc_plug", "save_energy": True})
check(st == 200 and e["save_energy"] and h.energy_saver(), "Save energy can be switched on", e)
h.ENERGY["thread"] = None
h._energy_start(None)
mark = h.energy_mark()
time.sleep(1.2)
j, secs, src = h.energy_since(mark)
check(src == "wall" and 100 < j / secs < 180, "power is read from the smart plug (whole PC) when there is one",
      (j, secs, src))


class Run:
    lane = "fast"
    data = {}


h.energy_finish(Run(), mark)
st, e = call(port, "GET", "/energy")
check(e["lanes"]["fast"]["answers"] == 1 and e["wall_w"] == 142.5, "each answer's energy is recorded", e)
st, e = call(port, "POST", "/energy", {"power_sensor": "light.kitchen"})
check(st == 400, "only sensors can be power sensors")

# ---- monitors ---------------------------------------------------------------------------------------------------
st, mon = call(port, "POST", "/monitors", {"kind": "ha_state", "target": "binary_sensor.washer", "name": "Washer"})
check(st == 200 and mon["every_min"] == 10, "a monitor can be added", mon)
check(h.monitors_tick(force=True) == [], "the first check only records how things are")
HA["states"]["binary_sensor.washer"] = "off"
fired = h.monitors_tick(force=True)
check(fired and "on → off" in fired[0], "a change alerts the phones", fired)
check(any("Washer" in a["text"] for a in h.alerts_since(0)), "the alert went out")
runs = {"n": [{"id": 1, "status": "completed", "conclusion": "success", "name": "Build", "head_branch": "main"}]}
real_gh = h._gh
h._gh = lambda method, path, *a, **k: {"workflow_runs": runs["n"]}
st, mon2 = call(port, "POST", "/monitors", {"kind": "github_build", "target": "courier-iot/StellAI"})
h.monitors_tick(force=True)
runs["n"] = [{"id": 2, "status": "completed", "conclusion": "failure", "name": "Build", "head_branch": "main",
              "display_title": "v0.41.0"}]
fired = h.monitors_tick(force=True)
check(fired and "failed" in fired[0], "a failed GitHub build is noticed", fired)
h._gh = real_gh
res, _ = h.run_server_tool("monitor", {"action": "list"})
check(len(res["monitors"]) == 2, "Stella can list the monitors", res)
st, r = call(port, "POST", "/monitors", {"kind": "web_page", "target": "not a url"})
check(st == 400, "a wrong address is refused")

# ---- quiet hours ------------------------------------------------------------------------------------------------
lt = time.localtime()
start = f"{lt.tm_hour:02d}:00"
end = f"{(lt.tm_hour + 1) % 24:02d}:00"
st, q = call(port, "POST", "/quiet", {"enabled": True, "start": start, "end": end})
check(st == 200 and q["active"], "quiet hours can be set", q)
before = len(h.alerts_since(0))
h.alert_add("Build finished", "fine")
h.alert_add("Fire alarm", "urgent", urgent=True)
titles = [a["title"] for a in h.alerts_since(0)]
check("Fire alarm" in titles and "Build finished" not in titles and len(titles) == before + 1,
      "during quiet hours only urgent alerts come through", titles)
check(h.quiet_status()["held"] == 1, "the rest are held")

# ---- the morning briefing ---------------------------------------------------------------------------------------
st, r = call(port, "POST", "/home/place", {"lat": 50.45, "lon": -104.61, "place": "Regina"})
check(st == 200 and r["name"] == "Regina", "home's location can be set", r)
check("-12°C" in h.weather_today() and "snow" in h.weather_today(), "the weather comes from the forecast service",
      h.weather_today())
st, r = call(port, "POST", "/briefing/calendar", {"date": time.strftime("%Y-%m-%d"),
                                                  "events": [{"title": "Dentist", "start": "10:30"}]})
check(st == 200 and r["events"] == 1, "the phone can share today's calendar")
end_of_day = time.mktime(time.localtime()[:3] + (23, 59, 0, 0, 0, -1)) * 1000      # due later today, whatever the hour
h.CHATS.add_reminder("Take out recycling", int(min(time.time() * 1000 + 3600_000, max(time.time() * 1000 + 20_000, end_of_day))))
st, b = call(port, "POST", "/briefing", {"enabled": True, "time": "06:45", "off": ["news"]})
check(st == 200 and b["enabled"] and "news" in b["off"], "the briefing can be set up", b)
check(h.briefing_next_run() and time.localtime(h.briefing_next_run()).tm_hour == 6,
      "turning it on schedules the next one (not one already missed today)")
seq = h.AVATAR_BUS.seq
st, item = call(port, "POST", "/briefing/now", {"name": "Stella"})
ids = [s["id"] for s in item.get("sections", [])]
check(st == 200 and {"calendar", "reminders", "weather", "server", "alerts"} <= set(ids) and "news" not in ids,
      "the briefing gathers its sections", ids)
body = json.dumps(item)
check("Dentist" in body and "recycling" in body and "Build finished" in body,
      "with the calendar, reminders and what was held overnight", body[:400])
check(h.quiet_status()["held"] == 0, "held alerts are delivered by the briefing")
ev = h.AVATAR_BUS.since(seq)["events"]
check(any(e.get("state") == "briefing" and e.get("sections") for e in ev), "the screens get it to say", ev[-1:])
check(any("Dentist" in t for t in texts("briefing")), "and it's saved in the Morning briefing chat")
call(port, "POST", "/quiet", {"enabled": False})

# ---- learning from history --------------------------------------------------------------------------------------
for i in range(3):
    chat(f"bad{i}", f"make a schematic {i}", "electronics")
    ts = int(time.time() * 1000) + 5
    h.CHATS.sync(0, [], [{"id": f"bad{i}-a", "conv_id": f"bad{i}", "role": "assistant", "text": "A schematic.",
                          "created_at": ts, "updated_at": ts}])
    h.rate_message(f"bad{i}-a", -1, "forgot the decoupling capacitors")
real = h._model_once
h._model_once = lambda url, messages, *a, **k: json.dumps({"tips": ["Always add 100 nF decoupling capacitors next to "
                                                                    "each chip's power pins."]})
check(h.propose_tips() == 1, "repeated thumbs down in a mode lead to a proposed tip")
h._model_once = real
req = next(a for a in h.approvals_list() if a["tool"] == "mode_tips")
check("decoupling" in req["detail"], "which waits for the user's OK", req)
call(port, "POST", f"/approvals/{req['id']}", {"approved": True})
check(wait_for(lambda: h.mode_tips().get("electronics")), "approved, it's kept for that mode")
plan = h.plan_context({"chat_id": "e9", "query": "design", "fixed": "x", "split": True, "mode": "electronics",
                       "mode_tools": "all", "messages": [{"role": "user", "content": "design"}]})
check("decoupling" in plan["memory_context"], "and rides along with that mode's replies")

# ---- Home Assistant -----------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/home/assistant", {"url": HA_URL, "token": "ha-secret", "presence_entities": ["person.me"]})
check(st == 200 and r["ha_state"] == "waiting for your OK", "adding Home Assistant waits for an OK", r)
req = next(a for a in h.approvals_list() if a["tool"] == "mcp_install")
call(port, "POST", f"/approvals/{req['id']}", {"approved": True})
check(wait_for(lambda: "mcp__home_assistant__HassTurnOn" in h.SERVER_TOOLS), "then it connects",
      h.MCP["status"].get("home-assistant"))
check("mcp__home_assistant__HassTurnOn" not in h.APPROVAL_TOOLS, "lights and plugs don't ask")
check(not h.extra_ok_needed("mcp__home_assistant__HassTurnOn", {"name": "kitchen light"}) and
      h.extra_ok_needed("mcp__home_assistant__HassTurnOn", {"name": "front door lock", "domain": "lock"}) and
      h.extra_ok_needed("mcp__home_assistant__HassTurnOn", {"name": "Garage"}),
      "but locks, garage doors and alarms always ask")
check(not h.chat_tainted("x") and "mcp__home_assistant__HassTurnOn" not in h.OUTSIDE_TOOLS,
      "the house's own state isn't treated as outside content")
sel = h.select_tools("turn on the kitchen light", mode="general")
check("mcp__home_assistant__HassTurnOn" in sel, "its tools load when a message is about the house",
      (sel, [x.get("triggers") for x in h.mcp_config()], [k for k in h.TOOL_TRIGGERS if "home" in k]))

# ---- presence and routines ----------------------------------------------------------------------------------------
st, r = call(port, "POST", "/routines", {"trigger": "arrive", "do": "turn on the hall light and tell me what's new",
                                         "name": "Welcome home"})
check(st == 200 and r["name"] == "Welcome home", "a routine can be made", r)
st, r = call(port, "POST", "/routines", {"trigger": "time", "do": "x"})
check(st == 400, "a time routine needs a time")
call(port, "POST", "/presence", {"device": "Pixel 8a", "home": False})
st, p = call(port, "POST", "/presence", {"device": "Pixel 8a", "home": True})
check(p["devices"]["Pixel 8a"]["home"] and p["anyone_home"], "phones say when they're home", p)
check(wait_for(lambda: any("Welcome home" in t for t in texts("routines"))), "arriving runs the routine",
      texts("routines"))
check(isinstance(p["lan"], list), "phones are told this server's home-network addresses (to test 'am I home?')")
HA["states"]["person.me"] = "home"
h._ha_presence(time.time())
check(h.HOME["presence"].get("Me", {}).get("home"), "Home Assistant's people count too", h.HOME["presence"])
rise, sset = h.sun_times(time.mktime((2026, 6, 21, 12, 0, 0, 0, 0, -1)))
check(rise and sset and 15 < (sset - rise) / 3600 < 17.5, "sunrise and sunset for home (long June days in Regina)",
      ((sset - rise) / 3600) if rise else None)
rise, sset = h.sun_times(time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1)))
check(7 < (sset - rise) / 3600 < 9, "and short December ones", (sset - rise) / 3600)
lt = time.localtime()
st, r2 = call(port, "POST", "/routines", {"trigger": "time", "time": f"{lt.tm_hour:02d}:{lt.tm_min:02d}",
                                          "do": "say goodnight to the house", "name": "Night"})
h._routines_tick(time.time())
check(wait_for(lambda: any("Night" in t for t in texts("routines"))), "time routines run at their time")
res, _ = h.run_server_tool("routine", {"action": "list"})
check(len(res["routines"]) == 2, "Stella can list routines")

# ---- rooms, the wake word on several screens, announcements, find my phone ---------------------------------------
plan = h.plan_context({"chat_id": "k1", "query": "lights off", "fixed": "x", "split": True, "mode": "general",
                       "room": "Kitchen", "mode_tools": "all", "messages": [{"role": "user", "content": "lights off"}]})
check("in the Kitchen" in plan["turn_context"], "a screen's room tells Stella which lights 'the lights' are")
out = {}
t1 = threading.Thread(target=lambda: out.update(a=h.wake_claim("screen-a", 0.62, "Kitchen")))
t2 = threading.Thread(target=lambda: out.update(b=h.wake_claim("screen-b", 0.91, "Living room")))
t1.start(), t2.start(), t1.join(), t2.join()
check(out == {"a": False, "b": True}, "when two screens hear the wake word, only the one that heard it best answers",
      out)
check(h.wake_claim("screen-c", 0.3) is True, "a screen on its own always answers")
seq = h.AVATAR_BUS.seq
st, r = call(port, "POST", "/announce", {"text": "Dinner's ready", "room": "Office"})
ev = h.AVATAR_BUS.since(seq)["events"]
check(ev and ev[-1]["state"] == "announce" and ev[-1]["room"] == "Office", "announcements go to the screens (or a room)",
      ev[-1:])
res, _ = h.run_server_tool("find_phone", {})
check(res["ok"] and any(a["kind"] == "find_phone" and a["urgent"] for a in h.alerts_since(0)),
      "find my phone makes the phones ring")

# ---- cameras and the doorbell -------------------------------------------------------------------------------------
st, r = call(port, "POST", "/cameras", {"cameras": [{"name": "Front door", "source": "ha", "entity": "camera.front",
                                                    "doorbell": "binary_sensor.doorbell"}]})
check(st == 200 and r["cameras"][0]["name"] == "Front door", "cameras can be set up", r)
st, r = call(port, "POST", "/cameras", {"cameras": [{"name": "Bad", "source": "ha", "entity": "front"}]})
check(st == 400, "a wrong camera entity is refused")
h._model_once = lambda url, messages, *a, **k: "A courier holding a parcel."
res, summ = h.run_server_tool("look_at_camera", {"camera": "front"})
check(res["ok"] and "courier" in res["description"] and "(image:" in summ, "Stella can look at a camera", (res, summ))
h._door_tick(time.time())
HA["states"]["binary_sensor.doorbell"] = "on"
seq = h.AVATAR_BUS.seq
h._door_tick(time.time())
check(any(a["title"] == "Front door" and "courier" in a["text"] for a in h.alerts_since(0)),
      "the doorbell: a look, a description and an alert")
check(any(e["state"] == "announce" and "courier" in e["text"] for e in h.AVATAR_BUS.since(seq)["events"]),
      "and a word on the screens")
h._model_once = real
snaps = os.listdir(os.path.join(tmp, "camera-snapshots"))
check(len(snaps) == 2, "snapshots are kept (and cleared after a week)", snaps)

# ---- the new settings travel in backups ----------------------------------------------------------------------------
path = h.backup_now()
import zipfile
with zipfile.ZipFile(path) as z:
    names = z.namelist()
    allb = b"".join(z.read(n) for n in names if n.startswith("settings/"))
check({"settings/routines.json", "settings/monitors.json", "settings/briefing.json", "settings/mode-tips.json",
       "settings/cameras.json"} <= set(names), "routines, monitors, briefing, tips and cameras are backed up", names)
check(b"ha-secret" not in allb, "but not the Home Assistant token")

ha.shutdown()
fl.terminate()
web.server_close()
done()
