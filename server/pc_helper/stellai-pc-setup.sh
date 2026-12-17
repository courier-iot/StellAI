#!/usr/bin/env bash
# StellAI PC helper for Linux: lets Stella use the programs on this computer when you ask her to.
# Settings → Computers → Add a computer (in Stella's web chat) shows the exact command:
#     bash stellai-pc-setup.sh http://SERVER:8092 CODE [NAME]
# Run it as yourself, not as root. It asks for your password once if packages are missing.
#     bash stellai-pc-setup.sh --remove      takes the helper off this computer
set -euo pipefail

DIR="${XDG_DATA_HOME:-$HOME/.local/share}/stellai-pc"
APP="$DIR/stellai_pc_helper.py"
say() { printf '\n==> %s\n' "$*"; }
warn() { printf '    (!) %s\n' "$*"; }

[[ $EUID -ne 0 ]] || { echo "Run this as yourself, not as root: Stella should only get what your own login can do."; exit 1; }
stop_running() {
  # only our own helper, found by the exact path of the program it runs
  pkill -u "$(id -u)" -f -- "$APP" 2>/dev/null || true
}
if [[ ${1:-} == --remove ]]; then
  stop_running
  [[ -f $APP ]] && /usr/bin/env python3 "$APP" --remove
  exit 0
fi
[[ $# -ge 2 ]] || { echo "Usage: bash $0 http://SERVER:8092 CODE [NAME]"; exit 1; }
SERVER=${1%/}; CODE=$2; NAME=${3:-$(hostname)}

if [[ -z ${DISPLAY:-} ]]; then
  echo "Run this in a terminal on the computer's own desktop (not over SSH): the helper belongs to your desktop session."
  exit 1
fi
[[ ${XDG_SESSION_TYPE:-} == wayland ]] && warn "This is a Wayland session, where programs can't be controlled from outside. Choose the X11 (Xorg) session when you sign in."

say "Checking what's needed"
PY=/usr/bin/python3; [[ -x $PY ]] || PY=$(command -v python3)
need=()
"$PY" -c 'import tkinter' 2>/dev/null || need+=(tk)
"$PY" -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi' 2>/dev/null || need+=(atspi)
"$PY" -c 'import PIL' 2>/dev/null || need+=(pil)
"$PY" -c 'import ctypes; ctypes.CDLL("libXtst.so.6")' 2>/dev/null || need+=(xtst)
if [[ ${#need[@]} -gt 0 ]]; then
  if command -v apt-get >/dev/null; then
    declare -A P=([tk]=python3-tk [atspi]="python3-gi gir1.2-atspi-2.0 at-spi2-core" [pil]=python3-pil [xtst]=libxtst6); INSTALL=(sudo apt-get install -y)
  elif command -v dnf >/dev/null; then
    declare -A P=([tk]=python3-tkinter [atspi]="python3-gobject at-spi2-core" [pil]=python3-pillow [xtst]=libXtst); INSTALL=(sudo dnf install -y)
  elif command -v pacman >/dev/null; then
    declare -A P=([tk]=tk [atspi]="python-gobject at-spi2-core" [pil]=python-pillow [xtst]=libxtst); INSTALL=(sudo pacman -S --needed --noconfirm)
  elif command -v zypper >/dev/null; then
    declare -A P=([tk]=python3-tk [atspi]="python3-gobject typelib-1_0-Atspi-2_0 at-spi2-core" [pil]=python3-Pillow [xtst]=libXtst6); INSTALL=(sudo zypper install -y)
  else
    echo "Install these for Python 3 first: tkinter, PyGObject with AT-SPI, Pillow, libXtst."; exit 1
  fi
  pk=(); for n in "${need[@]}"; do read -r -a more <<< "${P[$n]}"; pk+=("${more[@]}"); done
  echo "    Installing: ${pk[*]}"
  "${INSTALL[@]}" "${pk[@]}" || warn "Some packages didn't install; the helper says below what doesn't work."
fi

# Programs only describe their buttons to others when this is on (it's what screen readers use)
command -v gsettings >/dev/null && gsettings set org.gnome.desktop.interface toolkit-accessibility true 2>/dev/null || true

say "Getting the helper from your server"
mkdir -p "$DIR"; chmod 700 "$DIR"
if command -v curl >/dev/null; then curl -fsS "$SERVER/pc/helper.py" -o "$APP.new"; else wget -qO "$APP.new" "$SERVER/pc/helper.py"; fi
"$PY" -m py_compile "$APP.new" || { echo "The download is damaged; try again."; rm -f "$APP.new"; exit 1; }
rm -rf "$DIR/__pycache__"
stop_running
mv "$APP.new" "$APP"; chmod 700 "$APP"

say "Pairing"
"$PY" - "$APP" "$SERVER" "$CODE" "$NAME" <<'PAIR'
import importlib.util
import sys
spec = importlib.util.spec_from_file_location("stellai_pc_helper", sys.argv[1])
m = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(m)
m.own_command = lambda: [sys.executable, sys.argv[1]]
m.pair(sys.argv[2], sys.argv[3], sys.argv[4])
PAIR

say "What works here"
"$PY" "$APP" --check || true

setsid "$PY" "$APP" >/dev/null 2>&1 < /dev/null &
cat <<EOF

Done. The helper runs now and at every login.
  - In Settings → Computers (Stella's web chat) choose how much she may do here.
  - A red sign shows at the top of the screen while she's using this computer, with a STOP button.
    Pushing the mouse into the top left corner stops her too.
  - To take it off this computer: bash $0 --remove
Programs that were already open may need a restart before she can read their buttons.
EOF
