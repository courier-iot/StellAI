"""0.49: accounts. A user name and password per person; signing in gives a device key tied to that person; the server
(not the client) decides who's talking; sign-in can be required; reminders are per person; shared screens."""
import json
import os
import urllib.request

from helpers import call, check, done, start_hub

h, web, tmp, port = start_hub()


def raw(method, path, body=None, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as f:
            return f.status, json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


st, r = call(port, "GET", "/auth/status", key="")
check(st == 200 and r == {"accounts": False, "require": False}, "no accounts at first; the sign-in screen asks for the key", r)

# ---- setting people up -----------------------------------------------------------------------------------------------
sam = call(port, "POST", "/people", {"name": "Sam", "role": "kid"})[1]["profiles"][-1]["id"]
alex = call(port, "POST", "/people", {"name": "Alex", "role": "adult"})[1]["profiles"][-1]["id"]
st, r = call(port, "POST", "/accounts", {"require": True})
check(st == 400 and "first" in r["error"], "sign-in can't be required before you have one yourself", r)
st, r = call(port, "POST", "/accounts", {"profile": alex, "username": "Alex", "password": "short"})
check(st == 400 and "8 characters" in r["error"], "passwords need 8 characters", r)
st, r = call(port, "POST", "/accounts", {"profile": "owner", "username": "chief", "password": "owner-pass-1"})
check(st == 200, "the owner gets a sign-in", r)
call(port, "POST", "/accounts", {"profile": alex, "username": "Alex", "password": "alex-pass-1"})
st, r = call(port, "POST", "/accounts", {"profile": sam, "username": "alex", "password": "sam-pass-11"})
check(st == 400 and "already" in r["error"], "user names are unique (whatever the case)", r)
call(port, "POST", "/accounts", {"profile": sam, "username": "sam", "password": "sam-pass-11"})
acc = call(port, "GET", "/accounts")[1]
check({p["username"] for p in acc["people"]} == {"chief", "alex", "sam"} and "hash" not in json.dumps(acc), "listed, without the hashes")
with open(h._ext_path("accounts.json"), "rb") as f:
    blob = f.read()
check(b"alex-pass-1" not in blob and b"alex" not in blob and blob.startswith(h.SECRET_MAGIC), "stored encrypted, passwords hashed")
check(h.password_ok("alex-pass-1", h.accounts_settings()["users"][alex]["hash"]) and not h.password_ok("alex-pass-2",
      h.accounts_settings()["users"][alex]["hash"]), "the hash checks out")

# ---- signing in ----------------------------------------------------------------------------------------------------------
st, r = raw("POST", "/auth/login", {"username": "alex", "password": "nope-nope", "device": "Alex's phone"})
check(st == 401 and r["error"] == "wrong user name or password", "a wrong password", r)
st, r = raw("POST", "/auth/login", {"username": "ghost", "password": "whatever1"})
check(st == 401 and r["error"] == "wrong user name or password", "the same answer for a user name that doesn't exist", r)
st, r = raw("POST", "/auth/login", {"username": "ALEX ", "password": "alex-pass-1", "device": "Alex's phone"})
check(st == 200 and r["key"].startswith("sk-dev-") and r["person"] == {"id": alex, "name": "Alex", "role": "adult"},
      "signing in gives this device its own key, tied to that person", r)
akey = r["key"]
me = call(port, "GET", "/auth/me", key=akey)[1]
check(me["person"]["id"] == alex and me["signed_in"] and me["username"] == "alex", "who am I", me)
check(call(port, "GET", "/accounts", key=akey)[0] == 403, "an adult can't manage sign-ins")
check(call(port, "POST", "/people", {"unknown": "owner"}, key=akey)[0] == 403, "or people")
devs = call(port, "GET", "/devices")[1]["devices"]
check(any(d["kind"] == "session" and d["person"] == "Alex" for d in devs), "the sign-in shows in Devices")

h.ACCOUNTS["fails"].clear()
for _ in range(5):
    raw("POST", "/auth/login", {"username": "sam", "password": "wrong-wrong"})
h._BLOCKED.clear() if hasattr(h, "_BLOCKED") else None
h._WRONG_KEYS.clear() if hasattr(h, "_WRONG_KEYS") else None
st, r = raw("POST", "/auth/login", {"username": "sam", "password": "sam-pass-11"})
check(st == 401 and "too many" in r["error"], "five wrong passwords lock that user name for a while", r)
h.ACCOUNTS["fails"].clear()
st, r = raw("POST", "/auth/login", {"username": "sam", "password": "sam-pass-11", "device": "Sam's tablet"})
skey = r["key"]
check(st == 200 and r["person"]["role"] == "kid", "then it works again")

# ---- the server decides who's talking ---------------------------------------------------------------------------------
st, r = call(port, "POST", "/reminders", {"text": "Homework", "due_at": int(__import__("time").time() * 1000) + 3600_000}, key=skey)
check(st == 200, "Sam sets a reminder", r)
call(port, "POST", "/reminders", {"text": "Pay the power bill", "due_at": int(__import__("time").time() * 1000) + 7200_000})
mine = call(port, "GET", "/reminders", key=skey)[1]["reminders"]
check([x["text"] for x in mine] == ["Homework"], "Sam sees only Sam's reminders", mine)
allr = {x["text"]: x["for"] for x in call(port, "GET", "/reminders")[1]["reminders"]}
check(allr == {"Homework": sam, "Pay the power bill": "owner"}, "the owner sees whose each one is", allr)
owner_rid = next(x["id"] for x in call(port, "GET", "/reminders")[1]["reminders"] if x["for"] == "owner")
check(call(port, "POST", f"/reminders/{owner_rid}", {"cancel": True}, key=skey)[0] == 404, "and can't touch the owner's")
h.set_current_person(alex)
h.CHATS.add_reminder("Call the dentist", int(__import__("time").time() * 1000) + 3600_000)
h.set_current_person(None)
check(any(x["text"] == "Call the dentist" for x in call(port, "GET", "/reminders", key=akey)[1]["reminders"]),
      "a reminder Stella sets while talking with Alex is Alex's")
check(h.current_person() == "owner", "outside a reply it's the owner's")

# ---- shared screens -----------------------------------------------------------------------------------------------------
tv = call(port, "POST", "/devices", {"name": "Living room TV", "profile": "guest", "people": ["owner", sam]})[1]
check(tv["people"] == ["owner", sam] and tv["restricted"], "a shared screen lists who voice ID may pick there", tv)
dev = h.device_for_key(tv["key"])
check(h.shared_screen_person(dev, sam) == sam and h.shared_screen_person(dev, alex) == "guest" and
      h.shared_screen_person(dev, "") == "guest" and h.shared_screen_person(dev, "owner") == "owner",
      "voice ID picks only from that list; anyone else is the screen's own person")
check(h.shared_screen_person(h.device_for_key(akey), "owner") is None, "an ordinary sign-in isn't a shared screen")

# ---- Matrix and Signal ----------------------------------------------------------------------------------------------------
m = h._allowed({"allowed": "@me:x.org=owner, @a:x.org=alex, @s:x.org=Sam, @friend:x.org"})
check(m == {"@me:x.org": "owner", "@a:x.org": alex, "@s:x.org": sam, "@friend:x.org": "guest"},
      "chat accounts: =owner, a user name, a person's name; the rest are guests", m)

# ---- sign-in required ---------------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/accounts", {"require": True})
check(st == 200 and r["require"], "sign-in required")
check(call(port, "GET", "/auth/status", key="")[1]["require"], "and the sign-in screen knows")
check(call(port, "GET", "/reminders")[0] == 200, "the main key still works on the server's own computer")
st, r = raw("GET", "/reminders", headers={"Authorization": "Bearer s", "X-Forwarded-For": "100.64.0.9"})
check(st == 401 and r.get("sign_in"), "but not from elsewhere (through a proxy too): sign in", r)
check(call(port, "GET", "/auth/me", key=akey)[0] == 200, "sign-ins keep working")
st, r = call(port, "POST", "/accounts", {"profile": "owner", "remove": True})
check(st == 400 and "lock yourself out" in r["error"], "you can't remove your own sign-in while it's required", r)

# ---- passwords and signing out ----------------------------------------------------------------------------------------------
second = raw("POST", "/auth/login", {"username": "alex", "password": "alex-pass-1", "device": "Alex's laptop"})[1]["key"]
st, r = call(port, "POST", "/auth/password", {"old": "wrong-old-1", "new": "alex-pass-2"}, key=akey)
check(st == 403, "changing a password needs the current one")
st, r = call(port, "POST", "/auth/password", {"old": "alex-pass-1", "new": "alex-pass-2", "everywhere": True}, key=akey)
check(st == 200 and r["signed_out"] == 1, "a new password; signed out on the other device", r)
check(call(port, "GET", "/auth/me", key=second)[0] == 401 and call(port, "GET", "/auth/me", key=akey)[0] == 200,
      "the laptop is signed out; this phone isn't")
check(raw("POST", "/auth/login", {"username": "alex", "password": "alex-pass-2"})[0] == 200, "the new password works")
check(call(port, "POST", "/auth/logout", {}, key=akey)[0] == 200 and call(port, "GET", "/auth/me", key=akey)[0] == 401,
      "signing out turns the key off")
check(call(port, "POST", "/auth/logout", {}, key=tv["key"])[0] == 400, "a device key isn't signed out (remove it in Devices)")
call(port, "POST", "/accounts", {"profile": sam, "remove": True})
check(call(port, "GET", "/auth/me", key=skey)[0] == 401, "removing someone's sign-in signs them out everywhere")
call(port, "POST", "/accounts", {"require": False})
check(raw("GET", "/reminders", headers={"Authorization": "Bearer s", "X-Forwarded-For": "100.64.0.9"})[0] == 200,
      "not required any more: the main key works everywhere again")
done()
