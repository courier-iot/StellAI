"""Update engine (server/linux/stellai-engine.sh) with real builds of tiny stand-in "llama.cpp" and "whisper.cpp"
repositories (local git, CMake): it finds the newest release tag, builds it next to the current engine, checks it,
switches it in on trial and keeps the old one; a release that doesn't build changes nothing; it says what's built."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

from helpers import SERVER, check, done

if not all(shutil.which(t) for t in ("bash", "git", "cmake", "cc")):
    print("needs bash, git, cmake and a C compiler: skipped")
    done()
    sys.exit(0)

T = tempfile.mkdtemp(prefix="stellai-engine-")
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, env=GIT_ENV)


def make_repo(name, targets, versions, broken=()):
    """A repository with one tag per version; each builds programs that report that version."""
    repo = os.path.join(T, name)
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "master")
    for v in versions:
        src = ('#include <stdio.h>\n#include <string.h>\nint main(int c, char **a) {\n'
               f'  if (c > 1 && !strcmp(a[1], "--version")) {{ printf("version: {v.lstrip("bv")} (test)\\n"); return 0; }}\n'
               '  if (c > 1 && !strcmp(a[1], "--help")) { printf("--api-key KEY\\n--jinja\\n"); return 0; }\n'
               '  return 0; }\n')
        if v in broken:
            src = "this is not C\n"
        open(os.path.join(repo, "main.c"), "w").write(src)
        open(os.path.join(repo, "CMakeLists.txt"), "w").write(
            "cmake_minimum_required(VERSION 3.10)\nproject(t C)\n" +
            "".join(f"add_executable({t} main.c)\n" for t in targets) +
            "set_target_properties(" + " ".join(targets) + " PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", v)
        git(repo, "tag", v)
    return repo


llama = make_repo("llama.cpp-src", ["llama-server", "llama-cli", "llama-bench"], ["b100", "b101"])
whisper = make_repo("whisper.cpp-src", ["whisper-server"], ["v1.0.0", "v1.1.0"])

# Stella's folder with engine b100 and whisper v1.0.0 already built (as the setup leaves it)
d = os.path.join(T, "llm")
os.makedirs(os.path.join(d, "logs"))
shutil.copy(os.path.join(SERVER, "linux", "stellai-engine.sh"), d)
open(os.path.join(d, "launcher.conf"), "w").write('BACKEND="cpu"\nLLAMA_CMAKE_ARGS=""\nWHISPER_CMAKE_ARGS=""\n')
for repo, dest, tag, target in ((llama, "llama.cpp", "b100", "llama-server"), (whisper, "whisper.cpp", "v1.0.0", "whisper-server")):
    subprocess.run(["git", "clone", "-q", "--branch", tag, "file://" + repo, os.path.join(d, dest)], check=True,
                   capture_output=True)
    subprocess.run(["cmake", "-B", "build"], cwd=os.path.join(d, dest), check=True, capture_output=True)
    subprocess.run(["cmake", "--build", "build", "--target", target], cwd=os.path.join(d, dest), check=True,
                   capture_output=True)
open(os.path.join(d, "whisper.cpp", ".stellai-version"), "w").write("v1.0.0\n")
env = dict(os.environ, STELLAI_LLAMA_REPO="file://" + llama, STELLAI_WHISPER_REPO="file://" + whisper)
engine = os.path.join(d, "stellai-engine.sh")


def run(*args):
    p = subprocess.run(["bash", engine, *args], capture_output=True, text=True, env=env, timeout=600)
    return p.returncode, p.stdout + p.stderr


def status():
    return json.load(open(os.path.join(d, "logs", "engine-status.json")))


code, out = run("status")
st = status()
check(code == 0 and st["llama_built"] == 100 and st["llama_latest"] == 101 and st["whisper_latest"] == "v1.1.0",
      "status: what's built and the newest releases", (out, st))

code, out = run("update")
st = status()
check(code == 0 and st["llama_built"] == 101 and st["state"] == "done", "update builds and switches in the newest",
      (code, out[-800:], st))
check(os.path.isdir(os.path.join(d, "llama.cpp.previous")) and os.path.exists(os.path.join(d, ".engine-trial"))
      and not os.path.exists(os.path.join(d, "llama.cpp.new")), "the old engine is kept, the new one is on trial")
check(open(os.path.join(d, "whisper.cpp", ".stellai-version")).read().strip() == "v1.1.0",
      "whisper.cpp is updated too", out[-400:])
check("used when Stella starts next" in out, "with Stella stopped it says when the new engine is used", out[-300:])

code, out = run("update")
check(code == 0 and "already the newest" in out, "nothing to do when it's the newest", out[-300:])

# a release that doesn't build changes nothing
git(llama, "checkout", "-q", "master")
open(os.path.join(llama, "main.c"), "w").write("not C at all\n")
git(llama, "commit", "-q", "-am", "b102")
git(llama, "tag", "b102")
code, out = run("update")
st = status()
check(code == 1 and "didn't build" in out and st["llama_built"] == 101 and st["state"] == "failed",
      "a release that doesn't build: nothing changes, and it says so", (code, out[-600:], st))
check(not os.path.exists(os.path.join(d, "llama.cpp.new")), "the failed build is cleaned up")

# Stella running: the model reloads on the new engine (the launcher's model-switch path)
git(llama, "checkout", "-q", "b101")
src = open(os.path.join(llama, "main.c")).read().replace("101", "103")
open(os.path.join(llama, "main.c"), "w").write(src)
git(llama, "commit", "-q", "-am", "b103")
git(llama, "tag", "b103")
sleeper = subprocess.Popen(["sleep", "60"])
open(os.path.join(d, "llama.pid"), "w").write(str(sleeper.pid))
code, out = run("update")
try:
    sleeper.wait(timeout=5)
    stopped = True
except subprocess.TimeoutExpired:
    stopped = False
    sleeper.kill()
check(code == 0 and status()["llama_built"] == 103 and stopped and os.path.exists(os.path.join(d, ".switch-model")),
      "with Stella running, her model is reloaded on the new engine", (code, out[-600:]))

shutil.rmtree(T, ignore_errors=True)
done()
