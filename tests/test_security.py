"""Security on the hub: one-time pairing codes for this computer's browser (the key stays out of browser history),
blocking an address after many wrong keys (never this computer), and the health check's security section."""
import os

from helpers import call, check, done, start_hub

os.environ["STELLAI_WRONG_LIMIT"] = "5"
h, web, tmp, port = start_hub()
h.WRONG_LIMIT = 5

# pairing codes: made on this computer with the key, swapped once for the key, without a key
st, r = call(port, "POST", "/pair/code", {})
code = r.get("code", "")
check(st == 200 and len(code) == 12 and r.get("expires_in") == 120, "a pairing code for this computer's browser", r)
check(call(port, "POST", "/pair/code", {}, key=None)[0] == 401, "making a code needs the key")
st, r = call(port, "POST", "/pair/redeem", {"code": code}, key=None)
check(st == 200 and r.get("key") == "s", "the web chat swaps the code for the key", r)
check(call(port, "POST", "/pair/redeem", {"code": code}, key=None)[0] == 403, "a code works only once")
check(call(port, "POST", "/pair/redeem", {"code": "WRONGWRONG12"}, key=None)[0] == 403, "a made-up code doesn't work")
c2 = h.new_pair_code()
h._PAIR_CODES[c2] = 0                       # expired
check(not h.redeem_pair_code(c2), "an old code doesn't work")

# blocking: a remote address that keeps sending wrong keys is refused for a while; this computer never is
for _ in range(10):
    h.note_wrong_key("192.0.2.50")
check(h.is_blocked("192.0.2.50") and "192.0.2.50" in h.blocked_addresses(), "many wrong keys block that address")
for _ in range(10):
    h.note_wrong_key("127.0.0.1")
check(not h.is_blocked("127.0.0.1"), "this computer itself is never blocked")
check(call(port, "GET", "/health", key=None)[0] == 200, "and keeps working")
h._BLOCKED["192.0.2.50"] = 0
check(not h.is_blocked("192.0.2.50"), "a block runs out")

# the health check's security section (Linux)
rep = h.run_doctor()
names = [c["name"] for c in rep["checks"]]
check("Stella's account" in names and "Open to the network" in names and "Wrong API keys" in names,
      "the health check has a security section", names)
wk = next(c for c in rep["checks"] if c["name"] == "Wrong API keys")
check(wk["state"] == "warn" and "192.0.2.50" in wk["detail"], "it lists recent wrong keys", wk)
kf = next((c for c in rep["checks"] if c["name"] == "API key file"), None)
check(kf is not None, "it checks the key file's permissions", names)
check(h._ssh_passwords_allowed() in (True, False, None), "SSH check runs")
done()
