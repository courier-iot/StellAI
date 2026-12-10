"""0.50: the scheduler (in 20 minutes, every few minutes, direct actions, messages, event jobs), events from MQTT and
Home Assistant's live connection, safety sensors acting at once, the graphics-card queue, and the request-size meter."""
import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()
HEARD = []
h.EVENT_LISTENERS.append(lambda k, n, s, d: HEARD.append((k, n, s, d)))


def wait_for(fn, what, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    check(False, what)
    return False


# ---- when ---------------------------------------------------------------------------------------------------------------------
check([h._parse_in(x) for x in ("20 minutes", "2 hours", "1h30m", "90", "1 day")] == [1200, 7200, 5400, 5400, 86400],
      "'in' understands minutes, hours and days")
for bad in ("10 seconds", "40 days"):
    try:
        h._parse_in(bad)
        check(False, f"'{bad}' is refused")
    except ValueError:
        check(True, f"'{bad}' is refused")
j = h.job_save({"name": "Tea", "kind": "notify", "text": "Tea's ready", "in": "20 minutes"})
check(abs(j["next_run"] - (time.time() + 1200)) < 5 and j["repeat"] == "once", "in 20 minutes: once, at that time", j)
j = h.job_save({"name": "Check", "prompt": "check the builds", "repeat": "minutes", "every": 15})
check(abs(j["next_run"] - (j["created_at"] / 1000 + 900)) < 2, "every 15 minutes", j)
for bad, why in (({"name": "x", "prompt": "y", "repeat": "minutes", "every": 1}, "every is 5"),
                 ({"name": "x", "kind": "action", "tool": "schedule_job"}, "can't run as a scheduled action"),
                 ({"name": "x", "prompt": "y", "repeat": "event"}, "needs on"),
                 ({"name": "x", "prompt": "y", "repeat": "event", "on": {"kind": "weather"}}, "on.kind")):
    try:
        h.job_save(bad)
        check(False, f"refused: {why}")
    except ValueError as e:
        check(why in str(e), f"refused: {why}", str(e))
for jj in h.jobs_list():
    h.job_delete(jj["id"])

# ---- direct actions and messages --------------------------------------------------------------------------------------------------
RAN = []
h.SERVER_TOOLS["test_plug"] = (lambda a: (RAN.append(dict(a)) or {"ok": True}, f"plug {a.get('state')}"),
                               h._fn("test_plug", "a test plug", {"state": h._p("on/off")}, []))
j = h.job_save({"name": "Plug off", "kind": "action", "tool": "test_plug", "tool_args": {"state": "off"}, "repeat": "daily", "time": "23:00"})
check(h.run_job(j["id"]) == "plug off" and RAN == [{"state": "off"}], "an action runs its tool straight away, no AI", RAN)
check(next(x for x in h.jobs_list() if x["id"] == j["id"])["last_result"] == "plug off", "and remembers how it went")
h.APPROVAL_TOOLS.add("test_plug")
RAN.clear()
check(h.run_job(j["id"]) == "asked for your OK first" and not RAN, "a tool that always asks still asks")
p = [x for x in call(port, "GET", "/approvals")[1].get("approvals", []) if "Plug off" in x.get("title", "")] \
    if call(port, "GET", "/approvals")[0] == 200 else []
with h.CHATS.lock:
    aid = h.CHATS.db.execute("SELECT id FROM approvals WHERE status='pending' ORDER BY created_at DESC").fetchone()[0]
h.approval_decide(aid, True)
wait_for(lambda: RAN == [{"state": "off"}], "and runs once you say yes")
h.APPROVAL_TOOLS.discard("test_plug")
n = h.job_save({"name": "Stretch", "kind": "notify", "text": "Time to stretch", "repeat": "hourly"})
h.run_job(n["id"])
with h.CHATS.lock:
    titles = [r[0] for r in h.CHATS.db.execute("SELECT title FROM alerts")]
check("Stretch" in titles, "a message job sends an alert", titles)

# ---- event jobs -----------------------------------------------------------------------------------------------------------------
on = {"kind": "device", "name": "front door", "state": "open", "after": "22:00", "before": "06:00"}
night = time.mktime((2026, 12, 9, 23, 30, 0, 0, 0, -1))
noon = time.mktime((2026, 12, 9, 12, 0, 0, 0, 0, -1))
early = time.mktime((2026, 12, 10, 5, 0, 0, 0, 0, -1))
check(h.job_matches(on, "device", "Front door", "on", night) and h.job_matches(on, "device", "Front door", "open", early),
      "after 22:00 and before 06:00 crosses midnight; 'on' counts as open")
check(not h.job_matches(on, "device", "Front door", "open", noon), "not at noon")
check(not h.job_matches(on, "device", "Back door", "open", night) and not h.job_matches(on, "device", "Front door", "closed", night),
      "another door, or closing, doesn't count")
check(h.job_matches({"kind": "print", "name": "", "state": "finished"}, "print", "benchy.gcode", "finished"), "any print finishing")
RAN.clear()
ev = h.job_save({"name": "Lights off after print", "kind": "action", "tool": "test_plug", "tool_args": {"state": "off"},
                 "repeat": "event", "on": {"kind": "print", "state": "finished"}})
check(ev["next_run"] is None, "an event job has no clock time")
h.emit_event("print", "benchy.gcode", "failed")
time.sleep(0.4)
check(not RAN, "a failed print isn't a finished one")
h.emit_event("print", "benchy.gcode", "finished")
wait_for(lambda: RAN == [{"state": "off"}], "a finished print runs it")
h.emit_event("print", "benchy.gcode", "finished")
time.sleep(0.4)
check(len(RAN) == 1, "at most once a minute")
st, r = call(port, "POST", "/jobs", {"name": "x", "kind": "action", "tool": "test_plug", "tool_args": {}, "repeat": "event",
                                     "on": {"kind": "monitor", "name": "NAS", "state": "down"}})
check(st == 200 and r.get("on", {}).get("name") == "NAS" if isinstance(r, dict) and "on" in r else st == 200, "made from the web chat too", r)
r, said = h.tool_schedule_job({"name": "Door at night", "kind": "notify", "text": "The front door opened", "repeat": "event",
                               "on": {"kind": "device", "name": "Front door", "state": "open", "after": "22:00", "before": "06:00"}})
check("when device Front door open (between 22:00 and 06:00)" in said, "Stella says what she set up", said)

# ---- MQTT changes are events ---------------------------------------------------------------------------------------------------------
h.MQ["configs"]["homeassistant/binary_sensor/door/config"] = {"state_topic": "z2m/door", "_name": "Shed door",
                                                              "value_template": "{{ value_json.contact }}", "_component": "binary_sensor"}
HEARD.clear()
h._mq_message("z2m/door", b'{"contact": "closed"}', True)
h._mq_message("z2m/door", b'{"contact": "closed"}', False)
h._mq_message("z2m/door", b'{"contact": "open"}', False)
wait_for(lambda: ("device", "Shed door", "open", "mqtt") in HEARD, "an MQTT device that changes is an event")
check(len([x for x in HEARD if x[1] == "Shed door"]) == 1, "only real changes, not repeats or the first value", HEARD)

# ---- Home Assistant's live connection (a stand-in websocket) ----------------------------------------------------------------------
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def frame(obj):
    data = json.dumps(obj).encode()
    n = len(data)
    return bytes([0x81]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack("!H", n)) + data


def read_frame(c):
    b0, b1 = c.recv(2)
    n = b1 & 0x7F
    if n == 126:
        n = struct.unpack("!H", c.recv(2))[0]
    mask = c.recv(4)
    data = b""
    while len(data) < n:
        data += c.recv(n - len(data))
    return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


GOT = []


def fake_ha():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen(2)
    FAKE["port"] = s.getsockname()[1]
    c, _ = s.accept()
    req = b""
    while b"\r\n\r\n" not in req:
        req += c.recv(1024)
    key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
    acc = base64.b64encode(hashlib.sha1(key + GUID.encode()).digest())
    c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
    c.sendall(frame({"type": "auth_required"}))
    GOT.append(read_frame(c))
    c.sendall(frame({"type": "auth_ok"}))
    GOT.append(read_frame(c))
    GOT.append(read_frame(c))
    c.sendall(frame({"id": 1, "type": "result", "success": True, "result": [
        {"entity_id": "binary_sensor.workshop_motion", "state": "off", "attributes": {"friendly_name": "Workshop motion"}}]}))
    time.sleep(0.3)
    c.sendall(bytes([0x89, 0]))       # a ping: the client answers and carries on
    c.sendall(frame({"id": 2, "type": "event", "event": {"event_type": "state_changed", "data": {
        "entity_id": "binary_sensor.workshop_motion",
        "old_state": {"entity_id": "binary_sensor.workshop_motion", "state": "off", "attributes": {"friendly_name": "Workshop motion"}},
        "new_state": {"entity_id": "binary_sensor.workshop_motion", "state": "on", "attributes": {"friendly_name": "Workshop motion"}}}}}))
    time.sleep(3)
    c.close()


FAKE = {}
threading.Thread(target=fake_ha, daemon=True).start()
wait_for(lambda: FAKE.get("port"), "the stand-in Home Assistant is up")
real = {k: getattr(h, k) for k in ("ha_configured", "ha_settings", "ha_token", "_safe_send")}
h.ha_configured = lambda: True
h.ha_settings = lambda: {"url": f"http://127.0.0.1:{FAKE['port']}", "presence_entities": []}
h.ha_token = lambda: "ha-token"
STOPS = []
h._safe_send = lambda l, cmd: STOPS.append(cmd)


class Link:
    alive = True


call(port, "POST", "/peripherals/settings", {"safety_sensors": ["Workshop motion"]})
with h.HW["lock"]:
    h.HW["links"]["fake"] = Link()
h.SAFETY["active"] = {}
HEARD.clear()
threading.Thread(target=h._ha_live_loop, daemon=True).start()
wait_for(lambda: ("device", "Workshop motion", "on", "binary_sensor.workshop_motion") in HEARD, "a Home Assistant change arrives live", 6)
check(GOT[0] == {"type": "auth", "access_token": "ha-token"} and GOT[1]["type"] == "get_states" and
      GOT[2] == {"id": 2, "type": "subscribe_events", "event_type": "state_changed"}, "signs in, reads the states, listens", GOT)
check(h.HA_LIVE["states"].get("binary_sensor.workshop_motion") == "on", "live states are kept")
wait_for(lambda: STOPS == ["stop"], "a safety sensor stops the arms the moment it changes")
check(h.SAFETY["blocked_by"] == "Workshop motion", "and holds them")
with h.HW["lock"]:
    h.HW["links"].pop("fake")
call(port, "POST", "/peripherals/settings", {"safety_sensors": []})
for k, v in real.items():
    setattr(h, k, v)

# ---- the graphics-card queue --------------------------------------------------------------------------------------------------------
real = {k: getattr(h, k) for k in ("llama_busy", "gpu_free_mb")}
h.llama_busy = lambda: False
h.gpu_free_mb = lambda: None
ORDER = []


def job(name, hold):
    with h.gpu_turn(name):
        ORDER.append(("start", name))
        time.sleep(hold)
        ORDER.append(("end", name))


t1 = threading.Thread(target=job, args=("one", 0.6))
t1.start()
time.sleep(0.1)
t2 = threading.Thread(target=job, args=("two", 0.1))
t2.start()
time.sleep(0.2)
st = call(port, "GET", "/gpu")[1]
check(st["busy"] == "one" and st["waiting"] == 1, "one picture at a time; the next one waits its turn", st)
t1.join()
t2.join()
check(ORDER == [("start", "one"), ("end", "one"), ("start", "two"), ("end", "two")], "in order", ORDER)
busy = {"n": 0}
h.llama_busy = lambda: busy.__setitem__("n", busy["n"] + 1) or busy["n"] < 3
t0 = time.time()
with h.gpu_turn("three"):
    pass
check(busy["n"] >= 3, "a picture waits while the chat model is writing")
h.gpu_free_mb = lambda: 2000
h.GPU_VRAM_WAIT = 0.5
try:
    with h.gpu_turn("big", need_mb=6000):
        pass
    check(False, "too little graphics memory is said, not crashed into")
except RuntimeError as e:
    check("2.0 GB free" in str(e) and "5.9 GB" in str(e), "too little graphics memory is said, not crashed into", str(e))
check(call(port, "GET", "/gpu")[1]["waiting"] == 0 and not call(port, "GET", "/gpu")[1]["busy"], "and the queue is clear afterwards")
for k, v in real.items():
    setattr(h, k, v)

# ---- request size -------------------------------------------------------------------------------------------------------------------
h.prompt_meter_note("You are Stella." * 10, [h.SERVER_TOOLS["test_plug"][1]], [{"role": "user", "content": "hi"}])
pm = call(port, "GET", "/stats/prompt")[1]
check(pm["replies"] >= 1 and pm["avg_tools"] > 0 and pm["biggest_tools"], "how big each request is, and the biggest tools", pm)
check(h.prompt_meter()["biggest_tools"][0]["tokens"] < 600, "no tool description is huge")
done()
