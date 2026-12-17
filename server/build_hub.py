"""Builds server/stellai_hub.py from its parts.

The hub is edited as sections in server/hub/*.py (00_core.py, 01_chat_store.py, … 70_main.py) plus the web chat
(server/webchat/: page.html, style.css and the scripts NN_*.js, joined into one page), server/avatar.js, the
translations (server/i18n/*.json) and the legal pages (docs/PRIVACY.md, docs/TERMS.md, THIRD_PARTY_NOTICES.md). Installed servers update by downloading the one built file, so it
stays a single file: this script joins the parts in name order (they share one namespace, as if they were one
file) and puts the web chat page and avatar script where a part says EMBED("file").

    python3 server/build_hub.py           # rebuild stellai_hub.py
    python3 server/build_hub.py --check   # fail if stellai_hub.py isn't up to date (GitHub runs this)
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PART_HEAD = "# Part of stellai_hub.py:"
NOTICE = ("# Built by server/build_hub.py from server/hub/*.py, server/webchat/ and avatar.js: edit those, then run\n"
          "# `python3 server/build_hub.py`. (Kept as one file because installed servers update by downloading it.)\n")
EMBED = re.compile(r'^(\w+) = EMBED\("([\w.-]+)"\)  (# end of [^(]*?)  \(build_hub\.py puts [\w.-]+ here\)$', re.M)


def assemble_webchat():
    """The web chat as one page: server/webchat/page.html with style.css and the scripts (in name order) put in."""
    d = os.path.join(HERE, "webchat")
    page = open(os.path.join(d, "page.html"), encoding="utf-8").read()
    css = open(os.path.join(d, "style.css"), encoding="utf-8").read()
    js = "".join(open(f, encoding="utf-8").read() for f in sorted(glob.glob(os.path.join(d, "[0-9][0-9]_*.js"))))
    if page.count("/* @include style.css */") != 1 or page.count("// @include scripts") != 1:
        raise SystemExit("server/webchat/page.html needs one '/* @include style.css */' and one '// @include scripts' line")
    return page.replace("/* @include style.css */\n", css, 1).replace("// @include scripts\n", js, 1)


def assemble_i18n():
    """Every translation file in server/i18n/ as one JSON object: {"es": {...}, "fr": {...}, …}."""
    out = {}
    for f in sorted(glob.glob(os.path.join(HERE, "i18n", "*.json"))):
        out[os.path.basename(f)[:-5]] = json.load(open(f, encoding="utf-8"))
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


LEGAL_FILES = {"privacy": "docs/PRIVACY.md", "terms": "docs/TERMS.md", "licences": "THIRD_PARTY_NOTICES.md"}


def assemble_legal():
    """The privacy note, terms and third-party notices, served at /legal/<name> (and shown at first run)."""
    root = os.path.dirname(HERE)
    return json.dumps({k: open(os.path.join(root, v), encoding="utf-8").read() for k, v in LEGAL_FILES.items()},
                      ensure_ascii=False, sort_keys=True)


def assemble_arm_firmware():
    """The StellAI arm firmware, so Stella can start new sketches from it (63_firmware)."""
    return open(os.path.join(os.path.dirname(HERE), "firmware", "stellai-arm", "stellai-arm.ino"), encoding="utf-8").read()


def assemble_cam_firmware():
    """The StellAI camera firmware (0.52), for the same reason."""
    return open(os.path.join(os.path.dirname(HERE), "firmware", "stellai-cam", "stellai-cam.ino"), encoding="utf-8").read()


def assemble_pc_helper():
    """The PC helper (0.64), which Linux computers download from their own server. Its triple quotes are swapped for a
    marker because it goes inside a Python string (69_computers puts them back)."""
    text = open(os.path.join(HERE, "pc_helper", "stellai_pc_helper.py"), encoding="utf-8").read()
    if "<3Q>" in text:
        raise SystemExit("stellai_pc_helper.py can't contain the marker <3Q>")
    return text.replace('"""', "<3Q>")


def assemble_portainer_setup():
    """The one-command Docker and Portainer setup (0.66)."""
    return open(os.path.join(HERE, "programs", "stellai-portainer.sh"), encoding="utf-8").read()


def assemble_pc_setup():
    """The Linux setup script of the PC helper."""
    return open(os.path.join(HERE, "pc_helper", "stellai-pc-setup.sh"), encoding="utf-8").read()


GENERATED = {"stellai_pc_helper.py": assemble_pc_helper, "stellai-pc-setup.sh": assemble_pc_setup, "stellai-portainer.sh": assemble_portainer_setup, "webchat.html": assemble_webchat, "i18n.json": assemble_i18n, "legal.json": assemble_legal,
             "stellai-arm.ino": assemble_arm_firmware, "stellai-cam.ino": assemble_cam_firmware}


def build():
    parts = sorted(glob.glob(os.path.join(HERE, "hub", "[0-9][0-9]_*.py")))
    if not parts:
        raise SystemExit("no parts in server/hub/")
    out = []
    for p in parts:
        text = open(p, encoding="utf-8").read()
        if text.startswith(PART_HEAD):
            text = text.split("\n", 1)[1]
        out.append(text)
    src = "".join(out)

    def embed(m):
        name, file, marker = m.groups()
        content = GENERATED[file]() if file in GENERATED else open(os.path.join(HERE, file), encoding="utf-8").read()
        if '"""' in content or "\\N" in content:
            raise SystemExit(f'{file} can\'t contain """ or \\N (it goes inside a Python r-string)')
        return f'{name} = r"""' + content + '"""  ' + marker
    src, n = EMBED.subn(embed, src)
    if n != 9:
        raise SystemExit("expected 9 EMBED lines (web chat, avatar, translations, legal, arm and camera firmware, PC helper "
                         f"and its setup, Portainer setup), found {n}")
    first, rest = src.split("\n", 1)
    if not first.startswith("#!"):
        raise SystemExit("00_core.py must start with the #! line")
    return first + "\n" + NOTICE + rest


def main():
    target = os.path.join(HERE, "stellai_hub.py")
    new = build()
    compile(new, "stellai_hub.py", "exec")
    try:
        cur = open(target, encoding="utf-8").read()
    except OSError:
        cur = ""
    if "--check" in sys.argv:
        if cur != new:
            raise SystemExit("server/stellai_hub.py is out of date: run  python3 server/build_hub.py  and upload it too")
        print("stellai_hub.py is up to date")
        return
    if cur != new:
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
    parts = len(glob.glob(os.path.join(HERE, "hub", "[0-9][0-9]_*.py")))
    print(f"built stellai_hub.py from {parts} parts ({new.count(chr(10)) + 1} lines)")


if __name__ == "__main__":
    main()
