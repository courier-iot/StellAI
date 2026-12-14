"""0.51: every file the server keeps in its data folder is either in the backups or left out on purpose, and the
newer settings (integrations, devices, sign-ins…) really come back from a restore."""
import glob
import os
import re
import tempfile
import types
import zipfile

from helpers import ROOT, call, check, done, start_hub

h, web, tmp, port = start_hub()

# ---- nothing forgotten ------------------------------------------------------------------------------------------------
ELSEWHERE = {  # .json names in the code that aren't files in the data folder
    "config.json", "animations.json", "defaults.json",          # the avatar's own folder (backed up as avatar/…)
    "i18n.json", "legal.json",                                  # built into the hub
    "package.json",                                             # Node.js tools
    "history.json", "refs.json", "library.json", "generator.json",   # inside the 3D / CAD / PCB workspaces
    "job.json",                                                 # each crew job's own folder (crew/<id>/)
    "secrets.json",                                             # only an ending matched in the code (…-secrets.json)
    "adapter_config.json",                                      # inside a training run's adapter folder (0.62)
    "tokenizer.json",                                           # in Starseed's folder (mirrored by the big backup, 0.63)
}
names = set()
for f in glob.glob(os.path.join(ROOT, "server", "hub", "*.py")):
    names |= set(re.findall(r'"([\w.\-]+\.json)"', open(f, encoding="utf-8").read()))
unlisted = sorted(n for n in names if n not in h.SETTINGS_IN_BACKUP and n not in h.NOT_IN_BACKUP and n not in ELSEWHERE)
check(not unlisted, "every settings file is in the backups, or left out on purpose", unlisted)
both = sorted(set(h.SETTINGS_IN_BACKUP) & set(h.NOT_IN_BACKUP))
check(not both, "no file is in both lists", both)
secret_in = sorted(n for n in h.SECRET_FILES if n in h.SETTINGS_IN_BACKUP and n != "accounts.json")
check(not secret_in, "passwords and tokens stay out (sign-ins go in still encrypted)", secret_in)

# ---- they really come back -----------------------------------------------------------------------------------------------
st, r = call(port, "POST", "/people", {"name": "Sam", "role": "kid"})
sam = r["profiles"][-1]["id"]
call(port, "POST", "/accounts", {"profile": "owner", "username": "chief", "password": "owner-pass-1"})
dev = call(port, "POST", "/devices", {"name": "Kitchen screen", "profile": sam})[1]
h._write_json("services.json", {"kiwix": {"url": "http://kiwix.lan"}})
h._write_json("services-secrets.json", {"forgejo": {"token": "secret-token-123"}}, private=True)
h._write_json("chat-bridges.json", {"@me:x.org": "!room:x.org"})
h._write_json("release-key.json", {"public": "AAAA"})
call(port, "POST", "/peripherals/settings", {"safety_sensors": ["Workshop motion"]})
path = h.backup_now()
with zipfile.ZipFile(path) as z:
    inside = set(z.namelist())
    blob = b"".join(z.read(n) for n in inside if not n.endswith("/") and n != "chats.db")
for f in ("services.json", "devices.json", "accounts.json", "chat-bridges.json", "release-key.json", "hardware.json", "people.json"):
    check("settings/" + f in inside, f"{f} is in the backup")
check("settings/services-secrets.json" not in inside and b"secret-token-123" not in blob, "tokens are not")
check(b"owner-pass-1" not in blob and b"chief" not in blob, "sign-ins are in it only encrypted")

# restore into a fresh folder: as on a new disk of the same server
new = tempfile.mkdtemp()
cfg = types.SimpleNamespace(db=os.path.join(new, "chats.db"), project_dir="", image_dir=os.path.join(new, "images"),
                            diagram_dir=os.path.join(new, "diagrams"), wakeword_dir=os.path.join(new, "wakewords"),
                            avatar_dir=os.path.join(new, "avatar"))
h.restore_backup(path, cfg)
for f in ("services.json", "devices.json", "accounts.json", "chat-bridges.json", "hardware.json"):
    check(os.path.isfile(os.path.join(new, f)), f"{f} comes back from a restore")
check(not os.path.exists(os.path.join(new, "services-secrets.json")), "tokens don't (enter them again)")
old_base = h.MOVE["base"]
h.MOVE["base"] = new
try:
    check(h.accounts_settings()["users"].get("owner", {}).get("username") == "chief", "the sign-ins work again on this server")
    check(h.device_for_key(dev["key"]) is not None, "and so do the device keys")
    check(h.devices_settings().get("safety_sensors") == ["Workshop motion"], "and the hardware settings")
finally:
    h.MOVE["base"] = old_base
done()
