#!/usr/bin/env bash
# Starseed (her own trainable model) from the terminal, for a server with no screen:
#   stellai-starseed.sh status     what's installed, the newest release, an install in progress
#   stellai-starseed.sh install    install it (or update it, when it's there); add --no-wait to not follow it
#   stellai-starseed.sh update     the same as install
# It asks the running StellAI Server to do it (the same install as the Setup checklist and the admin page): the
# newest release from github.com/courier-iot/Starseed with its checksum checked, into StellAI's tools folder, with its
# own Python environment and PyTorch. Your data, runs, ladder and configs stay when it updates. When StellAI isn't
# running, it's noted and done the next time StellAI starts. Run it as Stella: sudo -u stellai bash ~stellai/llm/stellai-starseed.sh
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
set -uo pipefail
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
KEY=$(cat "$KEY_FILE" 2>/dev/null) || { echo "Can't read the API key ($KEY_FILE): run this as Stella (sudo -u stellai …)."; exit 1; }
HUB="http://127.0.0.1:${HUB_PORT:-8092}"
WAIT=1; ACTION=${1:-status}; [[ ${2:-} == --no-wait ]] && WAIT=0

hub() { curl -fsS -m 30 -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" "$@"; }
show() {   # GET /starseed/install as two lines: a sentence, then STATE=<running|finished|failed|>
  python3 -c '
import json, sys
s = json.load(sys.stdin)
t = s.get("task") or {}
line = "Starseed " + (s.get("installed") or "is not installed")
if s.get("latest"):
    line += " (newest: " + s["latest"] + (", an update is waiting" if s.get("update") else "") + ")"
if t:
    line += " | " + str(t.get("state")) + ": " + str(t.get("error") or t.get("status") or t.get("summary") or "")
print(line)
print("STATE=" + str(t.get("state") or ""))'
}

case $ACTION in
  status)
    out=$(hub "$HUB/starseed/install" | show) || { echo "StellAI Server isn't answering at $HUB."; exit 1; }
    head -1 <<< "$out" ;;
  install|update)
    if ! hub "$HUB/health" >/dev/null 2>&1; then
      touch "$LLM_DIR/.install-starseed"
      echo "StellAI Server isn't running: Starseed will be installed the next time it starts."
      exit 0
    fi
    out=$(hub -X POST -d '{"by": "the terminal"}' "$HUB/starseed/install" | show) || { echo "StellAI didn't take the request."; exit 1; }
    head -1 <<< "$out"
    [[ $WAIT == 1 ]] || exit 0
    echo "Following it (Ctrl+C stops following; the install carries on):"
    while sleep 5; do
      out=$(hub "$HUB/starseed/install" | show) || { echo "StellAI stopped answering."; exit 1; }
      echo "  $(head -1 <<< "$out")"
      state=$(sed -n 's/^STATE=//p' <<< "$out")
      [[ $state == running ]] || { [[ $state == failed ]] && exit 1; exit 0; }
    done ;;
  *) echo "usage: stellai-starseed.sh status | install [--no-wait] | update"; exit 2 ;;
esac
