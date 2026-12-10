"""The StellAI window for Linux (server/stellai_panel.py), without a screen: it starts the real launcher in the
background, sees it running, follows its log, notices a crash and why, stops it cleanly, and cleans log text
(no API key, no colour codes, no QR blocks) for copying."""
import os
import shutil
import subprocess
import tempfile
import sys
import time

from helpers import KEY_FOR_LAUNCHER as KEY, SERVER, check, done, linux_launcher_dir

if not shutil.which("bash"):
    print("no bash: skipped")
    done()
    sys.exit(0)


os.environ["HOME"] = tempfile.mkdtemp(prefix="stellai-home-")      # the window's own settings and log go here


def load_panel(llm_dir):
    """A fresh copy of the panel module pointed at llm_dir."""
    os.environ["STELLAI_DIR"] = llm_dir
    sys.modules.pop("stellai_panel", None)
    sys.path.insert(0, SERVER)
    import stellai_panel
    return stellai_panel


def wait_for(cond, secs=20):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


# ---- text helpers
sp = load_panel(linux_launcher_dir("exit 1\n"))
check(sp.clean_line("\x1b[1;32m==> hi\x1b[0m key " + KEY, KEY) == "==> hi key [API key hidden]",
      "colour codes and the key are taken out", sp.clean_line("\x1b[1;32m==> hi\x1b[0m key " + KEY, KEY))
check(sp.clean_text("a\n█▀▄ █\nb", KEY) == "a\nb", "QR code lines are left out of copies")
check(sp.line_kind("!! Stella's model stopped") == "bad" and sp.line_kind("CUDA error: out of memory") == "warn"
      and sp.line_kind("hub up") == "", "error lines are marked")
check(sp.pair_link("http://100.1.2.3:8080", "abc") == "stellai://pair?url=http%3A%2F%2F100.1.2.3%3A8080&key=abc",
      "the pairing link matches the phone app's format (same as Windows)")
check("segmentation fault" in sp.describe_exit("crashed", "139") and "memory" in sp.describe_exit("crashed", "137"),
      "crash reasons are told in words")

# LogTail: follows a growing file, only whole lines, and starts over when server.log points at a new run
d = sp.path("logs")
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "a.log"), "w").write("one\ntwo\npart")
os.symlink("a.log", os.path.join(d, "x.log"))
t = sp.LogTail(os.path.join(d, "x.log"))
r1 = t.poll()
check(r1 == (True, "one\ntwo\n"), "the first read shows whole lines", r1)
open(os.path.join(d, "a.log"), "a").write("ial\nthree\n")
r2 = t.poll()
check(r2 == (False, "partial\nthree\n"), "then what was added", r2)
check(t.poll() == (False, ""), "nothing new: nothing")
open(os.path.join(d, "b.log"), "w").write("new run\n")
os.remove(os.path.join(d, "x.log"))
os.symlink("b.log", os.path.join(d, "x.log"))
check(t.poll() == (True, "new run\n"), "a new run starts the view over")
big = os.path.join(d, "big.log")
open(big, "w").write("".join(f"line {i}\n" for i in range(200_000)))
r = sp.LogTail(big).poll()
check(r[1].startswith("line ") and r[1].endswith("line 199999\n") and len(r[1]) <= sp.LogTail.FIRST,
      "a big log shows its end, starting at a whole line", r[1][:30])

# settings
sp.save_settings(start_on_open=False)
check(sp.settings()["start_on_open"] is False and sp.settings()["port"] == 8080, "window options are saved")
check(os.path.exists(os.path.join(os.environ["HOME"], ".config", "stellai", "panel.json")),
      "in your own settings folder (not Stella's)")
check(not sp.isolated() and sp.llama_port() == 8080, "without launcher.conf's ISOLATED, the window runs the launcher itself")
open(sp.path("llama-port"), "w").write("8083\n")
check(sp.llama_port() == 8083, "the model's port comes from llama-port when it moved")
os.remove(sp.path("llama-port"))

# ---- a model that keeps crashing: the window's start, then the crash and its reason
os.environ["STELLAI_RETRY_DELAY"] = "0"
crash = ('[[ "$1" == --help ]] && { echo usage; exit 0; }\n'
         'echo "llama_model_load: error loading model: tensor data is not within the file bounds"\nexit 1\n')
sp = load_panel(linux_launcher_dir(crash))
proc = sp.start_server()
check(proc is not None, "Start runs the launcher")
proc.wait(timeout=60)
check(sp.server_pid() is None, "after giving up, it no longer counts as running")
ex = sp.last_exit()
check(ex and ex[0] == "crashed", "the window can tell it crashed", ex)
time.sleep(0.5)
log = sp.clean_text(sp.read_whole(sp.path("logs", "server.log")), KEY)
check("tensor data is not within the file bounds" in log and "stopped 3 times in a row" in log,
      "the model's error is in the log the window shows", log[-600:])
check("Copy log" in sp.describe_exit(*ex[:2]), "the window says to copy it")

# ---- a model that runs: running, the second Start does nothing, Stop stops everything
ok = '[[ "$1" == --help ]] && { echo usage; exit 0; }\necho "server is listening"\nexec sleep 300\n'
sp = load_panel(linux_launcher_dir(ok))
proc = sp.start_server()
check(wait_for(lambda: sp.server_pid() == proc.pid), "the window finds the launcher it started",
      (sp.server_pid(), proc.pid))
check(sp.start_server() is None, "a second Start doesn't start a second server")
check(wait_for(lambda: "server is listening" in sp.read_whole(sp.path("logs", "server.log"))),
      "its output reaches logs/server.log")
check(KEY not in sp.read_whole(sp.path("logs", "server.log")), "without the API key")
check(sp.stop_server(timeout=20), "Stop stops it")
proc.wait(timeout=5)
check(sp.server_pid() is None and sp.last_exit()[0] == "stopped", "and it is recorded as stopped, not crashed",
      sp.last_exit())
left = subprocess.run(["pgrep", "-f", sp.LLM_DIR], capture_output=True, text=True).stdout.split()
check(not left, "nothing of it is left running", left)
for pid in left:
    subprocess.run(["kill", "-9", pid])

# ---- languages and bug reports (0.44) ---------------------------------------------------------------------------
lp = load_panel(tempfile.mkdtemp(prefix="stellai-lang-"))
check(lp.panel_language({}) == "en", "English unless something says otherwise")
with open(lp.path("model.conf"), "w") as f:
    f.write('MODEL_LABEL="x"\nLANGUAGE="ja"\n')
check(lp.panel_language({}) == "ja" and lp.panel_language({"lang": "fr"}) == "fr" and lp.panel_language({"lang": "xx"}) == "ja",
      "the window follows the setup's language unless it has its own")
shutil.copy(os.path.join(SERVER, "stellai_hub.py"), lp.path("stellai_hub.py"))
cat = lp.load_catalog("ja")
check(cat.get("Show more") == "詳細を表示" and cat.get("Report a bug"), "its texts come from the installed hub file", len(cat))
check(lp.load_catalog("en") == {} and lp.load_catalog("de", "/nonexistent") == {}, "English and a missing hub: no texts")
url = lp.mailto_url("a@b.c", "StellAI bug: x & y", "line 1\nline 2")
check(url.startswith("mailto:a@b.c?subject=StellAI%20bug%3A%20x%20%26%20y") and "line%201%0Aline%202" in url, "mailto is encoded", url)
calls = []
real_which = lp.shutil.which
lp.shutil.which = lambda n: "/usr/bin/xdg-email" if n == "xdg-email" else None
how = lp.send_report_email("/tmp/r.zip", "S", "B", run=lambda a, **k: calls.append(a))
check(how == "attached" and calls[0][:1] == ["xdg-email"] and "--attach" in calls[0] and "/tmp/r.zip" in calls[0]
      and calls[0][-1] == "stellai.blank036@passfwd.com", "xdg-email attaches the report", calls)
calls.clear()
lp.shutil.which = lambda n: None
how = lp.send_report_email("/tmp/x/r.zip", "S", "B", run=lambda a, **k: calls.append(a))
check(how == "folder" and calls[0][1].startswith("mailto:") and calls[1] == ["xdg-open", "/tmp/x"],
      "without it: a pre-filled email and the report's folder", calls)
lp.shutil.which = real_which

# ---- the command line: --status
p = subprocess.run([sys.executable, os.path.join(SERVER, "stellai_panel.py"), "--status"], capture_output=True,
                   text=True, env=dict(os.environ, STELLAI_DIR=sp.LLM_DIR), timeout=30)
check(p.returncode == 0 and "StellAI Server: stopped" in p.stdout, "--status works", p.stdout + p.stderr)
# ---- the tray icon (0.51) ---------------------------------------------------------------------------------------------
import struct  # noqa: E402
import zlib  # noqa: E402
png = sp.tray_png(32)
check(png.startswith(b"\x89PNG\r\n\x1a\n") and struct.unpack("!II", png[16:24]) == (32, 32), "the tray star is a 32x32 PNG")
raw = zlib.decompress(png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8])
check(len(raw) == 32 * (1 + 32 * 4) and raw[16 * 129 + 1 + 16 * 4 + 3] == 255 and raw[1 + 3] == 0,
      "a solid star in the middle, see-through corners")
check([w for w, _ in sp.TRAY_ITEMS if w != "-"] == ["show", "chat", "avatar", "start", "stop", "quit"], "the tray menu")
p = subprocess.run([sys.executable, os.path.join(SERVER, "stellai_panel.py"), "--tray"], capture_output=True, text=True,
                   env=dict(os.environ, STELLAI_DIR=sp.LLM_DIR, DISPLAY=""), timeout=30)
check(p.returncode == 1 and "no-tray" in p.stderr, "without a desktop the tray quietly isn't there (the window works without it)",
      p.stderr[-300:])
done()
