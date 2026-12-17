"""A dry run of stellai-setup.sh with stand-in system tools (sudo, apt-get, git, cmake, curl, systemctl, useradd,
...): the whole script runs on this machine without changing it, so its new parts are exercised for real.

It checks: an install from before 0.39.0 in ~/llm moves to Stella's own folder (STELLAI_HOME stands in for
/opt/stellai) with the paths inside its settings rewritten; work inside her folder runs as her account; root's
helper, the services and the polkit rule are written (under a stand-in root); the StellAI window and the setup's
copy go to your own folder, never hers; last time's choices are saved and offered again; --extras touches neither
the engine nor the model.

The setup refuses to run as root, so as root this test needs a normal user to run it as (STELLAI_SETUP_TEST_USER);
GitHub's test machines aren't root."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

from helpers import SERVER, check, done

if not shutil.which("bash"):
    print("no bash: skipped")
    done()
    sys.exit(0)
RUN_AS = []
if os.geteuid() == 0:
    u = os.environ.get("STELLAI_SETUP_TEST_USER")
    if not u or not shutil.which("runuser"):
        print("running as root (the setup refuses root): skipped; set STELLAI_SETUP_TEST_USER to a normal user")
        done()
        sys.exit(0)
    RUN_AS = ["runuser", "-u", u, "--"]

T = tempfile.mkdtemp(prefix="stellai-setup-")
os.chmod(T, 0o777)
FAKES = os.path.join(T, "bin")
ROOT = os.path.join(T, "root")         # stands in for / when "sudo" writes /etc, /usr/local, /var/tmp
HOME = os.path.join(T, "home")
STELLA = os.path.join(T, "opt", "stellai")
LOG = os.path.join(T, "calls.log")
for d in (FAKES, ROOT, HOME, os.path.dirname(STELLA)):
    os.makedirs(d)
    os.chmod(d, 0o777)


def fake(name, body):
    p = os.path.join(FAKES, name)
    with open(p, "w") as f:
        f.write("#!/usr/bin/env bash\n" + body + "\n")
    os.chmod(p, 0o755)


log = f'echo "${{FAKE_AS:+[as $FAKE_AS] }}$(basename "$0") $*" >> "{LOG}"'
# sudo: runs the command as the calling user; -u USER is logged (so "as Stella" can be checked); paths under /etc,
# /usr/local and /var/tmp go to the stand-in root
fake("sudo", log + f'''
AS=""
while [[ $# -gt 0 ]]; do
  case $1 in
    -v|-n|-H) shift ;;
    -u) AS=$2; shift 2 ;;
    --) shift; break ;;
    *) break ;;
  esac
done
[[ $# -eq 0 ]] && exit 0
[[ -n $AS ]] && export FAKE_AS=$AS
args=()
for a in "$@"; do
  case $a in /etc/*|/usr/local/*|/var/tmp/*) a="{ROOT}$a"; mkdir -p "$(dirname "$a")" ;; esac
  args+=("$a")
done
exec "${{args[@]}}"''')
for n in ("apt-get", "dpkg", "add-apt-repository", "systemctl", "useradd", "groupadd", "usermod", "chown",
          "sysctl", "update-desktop-database", "ufw", "docker", "npm", "pkill", "modprobe"):
    fake(n, log + ("\n[[ $1 == is-active || $1 == is-enabled ]] && exit 1" if n == "systemctl" else "") +
         ("\n[[ $1 == -s ]] && exit 1" if n == "dpkg" else "") + "\nexit 0")
fake("apt-cache", log + "\nexit 1")
fake("sg", log + '\nexec bash -c "$3"')
fake("install", log + '''
args=(); skip=0
for a in "$@"; do
  if [[ $skip == 1 ]]; then skip=0; continue; fi
  case $a in -o|-g) skip=1 ;; *) args+=("$a") ;; esac
done
exec /usr/bin/install "${args[@]}"''')
fake("git", log + '''
case $1 in
  ls-remote) [[ $* == *llama* ]] && printf 'x\\trefs/tags/b7000\\nx\\trefs/tags/b7001\\n' || printf 'x\\trefs/tags/v1.7.0\\n'; exit 0 ;;
  clone) for a in "$@"; do last=$a; done; mkdir -p "$last/.git"; exit 0 ;;
  -C) exit 0 ;;
esac
exit 0''')
fake("cmake", log + '''
if [[ $1 == --build ]]; then
  mkdir -p build/bin
  t=0
  for a in "$@"; do
    if [[ $t == 1 ]]; then
      printf '#!/usr/bin/env bash\\n[[ $1 == --version ]] && { echo "version: 7001 (fake)"; exit 0; }\\n[[ $1 == --help ]] && { echo "--api-key --sleep-idle-seconds"; exit 0; }\\nexit 0\\n' > "build/bin/$a"
      chmod +x "build/bin/$a"
    fi
    [[ $a == --target ]] && t=1
  done
fi
exit 0''')
fake("curl", log + '''
out=""; prev=""
for a in "$@"; do [[ $prev == -o ]] && out=$a; prev=$a; done
[[ $* == *api.github.com* || $* == *nodejs.org* || $* == *blender.org* ]] && exit 1
[[ $* == *tailscale.com/install.sh* ]] && { echo "true"; exit 0; }
if [[ -n $out ]]; then mkdir -p "$(dirname "$out")"; echo "fake download" > "$out"; exit 0; fi
exit 1''')
fake("pgrep", "exit 1")
fake("systemd-detect-virt", 'echo none; exit 1')     # (like a normal PC: the zram and firewall parts run too)

# an install from before 0.39.0, in ~/llm, running as you
old = os.path.join(HOME, "llm")
os.makedirs(os.path.join(old, "models"))
os.makedirs(os.path.join(old, "venv", "bin"))
open(os.path.join(old, "model.conf"), "w").write(f'MODEL_LABEL="Old model"\nMODEL_FILE="{old}/models/old.gguf"\n')
open(os.path.join(old, "chats.db"), "w").write("chats")
open(os.path.join(old, "venv", "bin", "pip"), "w").write(f"#!{old}/venv/bin/python\n")
open(os.path.join(old, "api-key.txt"), "w").write("OldKey1234567890OldKey1234567890")
os.symlink(shutil.which("python3"), os.path.join(old, "venv", "bin", "python"))   # (no venv made: not every Python can)
subprocess.run(["chmod", "-R", "a+rwX", T])
if RUN_AS:
    subprocess.run(["chown", "-R", RUN_AS[2], T])

env = {"PATH": FAKES + ":/usr/local/bin:/usr/bin:/bin", "HOME": HOME, "USER": os.environ.get("STELLAI_SETUP_TEST_USER") or
       os.environ.get("USER", "tester"), "STELLAI_HOME": STELLA, "PLAIN_UI": "1", "ROLE": "both", "MODEL_CHOICE": "1",
       "ANSWER_go": "y", "ANSWER_reuse": "y", "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "LANG": "C.UTF-8",
       "WHISPER_NAME": "ggml-base.en.bin", "npm_config_offline": "true", "EASY": "0", "HOMELAB_SCAN": "no"}
setup = os.path.join(SERVER, "stellai-setup.sh")


def run(*args, drop=(), extra=None):
    e = {k: v for k, v in env.items() if k not in drop}
    e.update(extra or {})
    try:
        p = subprocess.run(RUN_AS + ["env", "-i"] + [f"{k}={v}" for k, v in e.items()] + ["bash", setup, *args],
                           input="\n" * 200, capture_output=True, text=True, timeout=int(os.environ.get("SETUP_TIMEOUT", "150")),
                           cwd=T, start_new_session=True)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as ex:
        # where it got stuck: the last lines it printed and the last commands it ran
        subprocess.run(["pkill", "-9", "-f", setup])
        out = (ex.stdout or b"").decode("utf-8", "replace") if isinstance(ex.stdout, bytes) else (ex.stdout or "")
        last = open(LOG).read().splitlines()[-15:] if os.path.exists(LOG) else []
        print("TIMED OUT. Last output:\n" + out[-2000:] + "\nLast commands:\n" + "\n".join(last), flush=True)
        return 124, out


code, out = run()
calls = open(LOG).read() if os.path.exists(LOG) else ""
tail = out[-2500:]
check(code == 0 and "Done!" in out, "the setup runs to the end", (code, tail))
# the move from ~/llm
check(os.path.islink(old) and os.path.realpath(old) == os.path.realpath(STELLA), "~/llm moved to Stella's folder and points there",
      os.listdir(HOME))
check(os.path.exists(os.path.join(STELLA, "chats.db")), "chats came along")
mc = open(os.path.join(STELLA, "model.conf")).read() if os.path.exists(os.path.join(STELLA, "model.conf")) else ""
check(old + "/" not in mc and STELLA in mc, "paths inside model.conf now name her folder", mc[:300])
pip = open(os.path.join(STELLA, "venv", "bin", "pip")).read() if os.path.exists(os.path.join(STELLA, "venv", "bin", "pip")) else ""
check(old not in pip, "and inside her Python environment", pip)
# her account, her work
check("useradd" in calls and "--system" in calls and "usermod -aG stellai" in calls, "her account is made, you join her group")
lines = calls.splitlines()
mine = [l for l in lines if not l.startswith("[as ")]
hers = [l for l in lines if l.startswith("[as stellai] ")]
check(any(l.startswith("[as stellai] cmake --build") for l in hers) and any(l.startswith("[as stellai] curl") for l in hers)
      and any(l.startswith("[as stellai] git clone") for l in hers), "builds, downloads and clones in her folder run as her",
      hers[:10])
check(not [l for l in mine if l.startswith(("cmake", "git clone", "git -C")) or (l.startswith("curl") and STELLA in l)],
      "nothing in her folder is built, cloned or downloaded as you",
      [l for l in mine if l.startswith(("cmake", "git clone", "curl"))][:6])
lc = open(os.path.join(STELLA, "launcher.conf")).read() if os.path.exists(os.path.join(STELLA, "launcher.conf")) else ""
check('ISOLATED="1"' in lc and "LLAMA_CMAKE_ARGS=" in lc and 'OWNER_USER=' in lc, "launcher.conf knows her account and the build", lc)
for s in ("start-server-network.sh", "stellai-engine.sh", "stellai-tune.sh", "stellai-new-key.sh", "stellai-restore.sh"):
    check(os.access(os.path.join(STELLA, s), os.X_OK), f"{s} is installed in her folder")
check(not os.path.exists(os.path.join(STELLA, "stellai_panel.py")) and not os.path.exists(os.path.join(STELLA, "stellai-setup.sh")),
      "the window and the setup are NOT in her folder (she could change them)")
owner = os.path.join(HOME, ".local", "share", "stellai")
check(os.path.exists(os.path.join(owner, "stellai_panel.py")) and os.path.exists(os.path.join(owner, "stellai-setup.sh"))
      and os.path.exists(os.path.join(owner, "open-web-chat.sh")), "they're in your own folder", os.listdir(owner) if os.path.isdir(owner) else None)
desk = open(os.path.join(HOME, ".local", "share", "applications", "stellai.desktop")).read() if \
    os.path.exists(os.path.join(HOME, ".local", "share", "applications", "stellai.desktop")) else ""
check("sg stellai" in desk and owner in desk, "the menu entry opens the window with her group", desk)
# root's side
units = os.path.join(ROOT, "etc", "systemd", "system")
svc = open(os.path.join(units, "stellai.service")).read() if os.path.exists(os.path.join(units, "stellai.service")) else ""
check("User=stellai" in svc and "ProtectHome=yes" in svc and "NoNewPrivileges=yes" in svc and
      "ExecStartPre=+/usr/local/lib/stellai/stellai-root.sh start" in svc, "the server runs as her, walled off", svc)
for u in ("stellai-awake", "stellai-tune", "stellai-newkey", "stellai-restore@", "stellai-update", "stellai-engine"):
    check(os.path.exists(os.path.join(units, u + ".service")), f"{u}.service is written")
check(os.access(os.path.join(ROOT, "usr", "local", "lib", "stellai", "stellai-root.sh"), os.X_OK),
      "root's helper is root's own copy")
pk = open(os.path.join(ROOT, "etc", "polkit-1", "rules.d", "50-stellai.rules")).read() if \
    os.path.exists(os.path.join(ROOT, "etc", "polkit-1", "rules.d", "50-stellai.rules")) else ""
check(env["USER"] in pk and "manage-units" in pk and "stellai" in pk, "you may start and stop her services", pk[:300])
if shutil.which("node"):
    js = re.search(r"if \(unit && (/.*?/)\.test", pk)
    if js:
        p = subprocess.run(["node", "-e", f"const r = {js.group(1)}; for (const u of ['stellai.service', 'stellai-tune.service', "
                            f"'stellai-restore@stellai\\\\x2dbackup.zip.service', 'sshd.service', 'stellai.service.d']) "
                            f"console.log(u, r.test(u))"], capture_output=True, text=True)
        check("stellai.service true" in p.stdout and "sshd.service false" in p.stdout and
              "stellai-restore@stellai\\x2dbackup.zip.service true" in p.stdout, "the polkit rule matches only her services",
              p.stdout + p.stderr)
# remembered choices
ans = open(os.path.join(STELLA, "setup-answers.conf")).read() if os.path.exists(os.path.join(STELLA, "setup-answers.conf")) else ""
check('MODEL_CHOICE="qwen3.5-4b|' in ans and "HW=" in ans and "X_SEL=" in ans, "the choices are saved for next time", ans)

# again: last time's choices are offered (and taken), the hardware is detected again
open(LOG, "w").close()
code, out = run(drop=("ANSWER_reuse", "MODEL_CHOICE"))
check(code == 0 and "Use the same choices as last time?" in out and "Ranked for this computer" not in out,
      "a second run offers last time's choices", out[-1500:])
check("Processor:" in out, "and still shows the detected hardware", out[:1500])

# Easy setup: one question, then the recommended choices (in the computer's language), no model menu
open(LOG, "w").close()
code, out = run(drop=("ANSWER_reuse", "MODEL_CHOICE", "EASY", "WHISPER_NAME"))
check(code == 0 and "Easy (recommended)" in out and "Ranked for this computer" not in out
      and "Use the same choices as last time?" not in out and "Which speech model" not in out,
      "Easy setup asks one question and picks the rest", out[-1500:])
check("What to expect on this computer" in out and ("Great" in out or "Good" in out or "slowly" in out),
      "and says plainly what to expect from this hardware", out[:2500])
mc = open(os.path.join(STELLA, "model.conf")).read()
check('LANGUAGE="en"' in mc, "English stays the language by default", mc)
# it looks at what already runs on this computer (0.67): Docker's images, in Easy without a question
open(LOG, "w").close()
fake("docker", log + """
if [ "$1" = ps ]; then printf 'jellyfin/jellyfin:10\\npostgres:16\\nghcr.io/immich-app/immich-server:v2\\n'; fi
""")
code, out = run(drop=("ANSWER_reuse", "MODEL_CHOICE", "EASY", "WHISPER_NAME", "HOMELAB_SCAN"))
m = os.path.join(STELLA, ".homelab-wanted")
check(code == 0 and os.path.exists(m) and {"immich", "jellyfin"} <= set(open(m).read().split()), "Easy notes the programs that already run here", out[-1200:])
check("Look for programs you already run" not in out, "and asks nothing about it")
code, out = run(drop=("ANSWER_reuse", "MODEL_CHOICE", "HOMELAB_SCAN"), extra={"ANSWER_reuse": "n", "MODEL_CHOICE": "1", "ANSWER_findprograms": "n"})
check(code == 0 and "[x] Jellyfin (films and shows)" in out and "[ ] Mealie (recipes)" in out, "Custom: what's found is ticked already", out[-1500:])
open(LOG, "w").close()
code, out = run(drop=("ANSWER_reuse", "MODEL_CHOICE", "EASY", "WHISPER_NAME"), extra={"LANG": "es_ES.UTF-8"})
mc = open(os.path.join(STELLA, "model.conf")).read()
check(code == 0 and "Fácil (recomendado)" in out and 'LANGUAGE="es"' in mc, "a Spanish computer gets the easy screens in Spanish",
      out[-1200:])
check("ggml-base.bin" in out or "ggml-small.bin" in out, "and a multilingual speech model", out[-1500:])
check("Listo para instalar" in out and "Ready to install" not in out, "the other screens come from the translation files", out[-2500:])

# --extras: no engine build, no model download
open(LOG, "w").close()
code, out = run("--extras")
calls = open(LOG).read()
check(code == 0 and "cmake" not in calls and "huggingface" not in calls and "Extras" in out,
      "--extras touches neither the engine nor the model", (code, out[-1200:], calls[-600:]))

# a forged answers file can't run anything
open(os.path.join(STELLA, "setup-answers.conf"), "a").write('X_SEL="$(touch ' + T + '/pwned)"\nEVIL=$(touch ' + T + '/pwned2)\n')
run("--extras")
check(not os.path.exists(os.path.join(T, "pwned")) and not os.path.exists(os.path.join(T, "pwned2")),
      "the answers file is read as plain values (Stella's account could edit it)")
shutil.rmtree(T, ignore_errors=True)
done()
