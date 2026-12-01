#!/usr/bin/env bash
# Checks every part of StellAI and says what to do about problems.
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
KEY=$(cat "$KEY_FILE")
if ! curl -fsS -m 60 -H "Authorization: Bearer $KEY" "http://127.0.0.1:8092/doctor?format=text"; then
  echo "StellAI Server isn't running (nothing answers on port 8092)."
  echo "  -> Open StellAI from the menu and press Start. If it stops again, its Log says why"
  echo "     (also saved in $LLM_DIR/logs/server.log)."
fi
echo
read -r -p "Press Enter to close. " _
