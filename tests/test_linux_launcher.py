"""The Linux launcher the setup writes (start-server-network.sh): it saves its output in logs/ with the API key
hidden, starts a crashing model again, gives up after 3 quick stops and says why, and stops cleanly on SIGTERM."""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from helpers import check, done

bash = shutil.which("bash")
if not bash:
    print("no bash: skipped")
    done()
    sys.exit(0)

from helpers import KEY_FOR_LAUNCHER as KEY, linux_launcher_dir as setup_dir


env = dict(os.environ, STELLAI_RETRY_DELAY="0")
env.pop("STELLAI_LOG", None)

# 1. a model that crashes at once: tried 3 times, then the launcher stops with a reason, and the log keeps it all
crash = ('[[ "$1" == --help ]] && { echo "usage: --sleep-idle-seconds"; exit 0; }\n'
         'echo "ggml_cuda_init: failed to allocate 9000 MiB: out of memory"\n'
         'echo "the key is ' + KEY + '"\nexit 1\n')
tmp = setup_dir(crash)
p = subprocess.run([os.path.join(tmp, "start-server-network.sh")], stdin=subprocess.DEVNULL, capture_output=True,
                   text=True, env=env, timeout=120, cwd=tmp)
logs = os.path.join(tmp, "logs")
check(p.returncode == 1, "the launcher exits with an error after the model keeps crashing", (p.returncode, p.stdout[-800:]))
time.sleep(0.5)                       # tee and sed finish writing after the launcher has gone
link = os.path.join(logs, "server.log")
check(os.path.islink(link), "logs/server.log points at the newest run", os.listdir(logs) if os.path.isdir(logs) else None)
log = open(link, encoding="utf-8").read() if os.path.exists(link) else ""
check(log.count("out of memory") == 3, "the model's own error is in the log, once per try", log[-1500:])
check("try 2 of 3" in log and "stopped 3 times in a row" in log, "the log says it tried again, then gave up", log[-800:])
check("exit code 1" in log, "the log gives the exit code", log[-800:])
check(KEY not in log and "[API key hidden]" in log, "the API key is hidden in the log", log[-600:])
check(KEY in p.stdout, "the terminal output itself is unchanged (it shows the key, as before)")
check(open(os.path.join(logs, "last-exit")).read().strip() == "crashed 1", "logs/last-exit says it crashed")
check("Computer:" in log and "Loading Stella's model: Test model" in log, "the log starts with the computer and model")
check("Firewall rules not refreshed" not in log or "StellAI window" in log, "a firewall note points at the window")

# 2. old runs are cleaned up: the newest 10 kept
for i in range(12):
    open(os.path.join(logs, f"server-2020010{i % 10}-0000{i:02d}.log"), "w").close()
    os.utime(os.path.join(logs, f"server-2020010{i % 10}-0000{i:02d}.log"), (1e9 + i, 1e9 + i))
p = subprocess.run([os.path.join(tmp, "start-server-network.sh")], stdin=subprocess.DEVNULL, capture_output=True,
                   text=True, env=env, timeout=120, cwd=tmp)
time.sleep(0.5)
runs = [f for f in os.listdir(logs) if re.match(r"server-.*\.log$", f)]
check(len(runs) <= 11, "at most 10 old runs (plus the new one) are kept", sorted(runs))

# 3. a model that runs: SIGTERM (Stop in the StellAI window) stops everything and says "stopped"
runs_ok = ('[[ "$1" == --help ]] && { echo "usage"; exit 0; }\n'
           'echo "llama server listening"\nexec sleep 120\n')
tmp = setup_dir(runs_ok)
own_log = os.path.join(tmp, "logs", "server-chosen.log")
proc = subprocess.Popen([os.path.join(tmp, "start-server-network.sh")], stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                        env=dict(env, STELLAI_LOG=own_log), cwd=tmp)
deadline = time.time() + 20
while time.time() < deadline and not (os.path.exists(own_log) and "listening" in open(own_log).read()):
    time.sleep(0.2)
check(os.path.exists(own_log) and "llama server listening" in open(own_log).read(),
      "STELLAI_LOG chooses the log file (the StellAI window does that)")
check(os.path.realpath(os.path.join(tmp, "logs", "server.log")) == os.path.realpath(own_log),
      "server.log points at the chosen file")
os.kill(proc.pid, signal.SIGTERM)
try:
    code = proc.wait(timeout=20)
except subprocess.TimeoutExpired:
    os.killpg(proc.pid, signal.SIGKILL)
    code = None
check(code == 143, "SIGTERM stops the launcher", code)
time.sleep(0.5)
check(open(os.path.join(tmp, "logs", "last-exit")).read().strip() == "stopped", "last-exit says stopped (not crashed)")
left = subprocess.run(["pgrep", "-f", os.path.join(tmp, "llama.cpp")], capture_output=True, text=True).stdout.split()
check(not left, "the model is stopped with it", left)
left = subprocess.run(["pgrep", "-f", os.path.join(tmp, "stellai_hub.py")], capture_output=True, text=True).stdout.split()
check(not left, "the hub is stopped with it", left)
for pid in left:
    os.kill(int(pid), signal.SIGKILL)

# 4. the firewall script parses and does nothing harmful without ufw
fw = open(os.path.join(tmp, "stellai-firewall.sh")).read()
check("18080 8092" in fw and "100.64.0.0/10" in fw, "the firewall script covers both ports and Tailscale")
p = subprocess.run([bash, "-n", os.path.join(tmp, "stellai-firewall.sh")], capture_output=True, text=True)
check(p.returncode == 0, "the firewall script parses", p.stderr)
done()
