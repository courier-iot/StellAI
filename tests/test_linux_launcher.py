"""The Linux launcher (server/linux/start-server-network.sh, as installed with its launcher.conf): it saves its output in logs/ with the API key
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


env = dict(os.environ, STELLAI_RETRY_DELAY="0", STELLAI_LLAMA_REPO="file:///nonexistent",
           STELLAI_WHISPER_REPO="file:///nonexistent")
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

# 3. a model that runs: SIGTERM (Stop in the StellAI window) stops everything and says "stopped"; another program
# on port 18080 moves the model to 18081
runs_ok = ('[[ "$1" == --help ]] && { echo "usage"; exit 0; }\n'
           'echo "llama server listening: $*"\nexec sleep 120\n')
tmp = setup_dir(runs_ok)
import socket
busy = socket.socket()
busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
busy.bind(("0.0.0.0", 18080))
busy.listen(1)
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
log = open(own_log).read()
check("--port 18081" in log and "uses port 18081" in log and open(os.path.join(tmp, "llama-port")).read().strip() ==
      "18081", "a busy port moves Stella's model to the next free one, and says so", log[-800:])
check("http://" in log and ":18081" in log, "the addresses shown use the new port")
busy.close()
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

# 4. a new engine on trial (Update engine) that crashes right away: the previous one comes back by itself
tmp = setup_dir('[[ "$1" == --help ]] && { echo usage; exit 0; }\necho "new engine: illegal instruction"\nexit 132\n')
prev = os.path.join(tmp, "llama.cpp.previous", "build", "bin")
os.makedirs(prev)
with open(os.path.join(prev, "llama-server"), "w") as f:
    f.write('#!/usr/bin/env bash\n[[ "$1" == --help ]] && { echo usage; exit 0; }\n'
            '[[ "$1" == --version ]] && { echo "version: 100 (old)"; exit 0; }\necho "old engine listening"\nexec sleep 120\n')
os.chmod(os.path.join(prev, "llama-server"), 0o755)
open(os.path.join(tmp, ".engine-trial"), "w").close()
proc = subprocess.Popen([os.path.join(tmp, "start-server-network.sh")], stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env, cwd=tmp)
log_f = os.path.join(tmp, "logs", "server.log")
ok = wait = time.time() + 30
while time.time() < wait and not (os.path.exists(log_f) and "old engine listening" in open(log_f).read()):
    time.sleep(0.2)
log = open(log_f).read() if os.path.exists(log_f) else ""
check("going back to the previous one" in log and "old engine listening" in log,
      "a new engine that stops at once is swapped back for the previous one", log[-800:])
check(os.path.isdir(os.path.join(tmp, "llama.cpp.failed")) and not os.path.exists(os.path.join(tmp, ".engine-trial"))
      and os.path.exists(os.path.join(tmp, "logs", "engine-rollback")), "the failed engine is kept aside and noted")
check(log.count("Stella's model stopped") == 0 or "try 1 of 3" not in log, "the rollback doesn't count as a crash")
os.kill(proc.pid, signal.SIGTERM)
try:
    proc.wait(timeout=20)
except subprocess.TimeoutExpired:
    os.killpg(proc.pid, signal.SIGKILL)
for pid in subprocess.run(["pgrep", "-f", tmp], capture_output=True, text=True).stdout.split():
    os.kill(int(pid), signal.SIGKILL)

# 5. the other parts' logs go to logs/ (one per run, newest linked)
check(not os.path.exists(os.path.join(tmp, "whisper.log")), "no log files left next to the others")

# 6. the firewall script parses and does nothing harmful without ufw
fw = open(os.path.join(tmp, "stellai-firewall.sh")).read()
check("for P in $PORT 8092" in fw and "100.64.0.0/10" in fw, "the firewall script covers both ports and Tailscale")
p = subprocess.run([bash, "-n", os.path.join(tmp, "stellai-firewall.sh")], capture_output=True, text=True)
check(p.returncode == 0, "the firewall script parses", p.stderr)
done()
