#!/usr/bin/env bash
# Replaces Stella's API key. Every phone, tablet and browser has to be paired again afterwards, so use it when a
# device is lost or the key may have been seen by someone else. (The StellAI window has a button for it.)
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
set -e
[[ -n ${STELLAI_SERVICE:-} ]] && echo "=== New API key  $(date '+%Y-%m-%d %H:%M:%S') ==="
if curl -fsS -m 3 http://127.0.0.1:8092/health >/dev/null 2>&1; then
  echo "Stop Stella first (StellAI window: Stop), then run this again."; exit 1
fi
if [[ ${1:-} != --yes ]]; then
  read -r -p "Replace the API key? Every device must be paired again. [y/N] " ans
  [[ "${ans,,}" == "y" ]] || { echo "Nothing changed."; exit 0; }
fi
NEWKEY=$(head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')
( umask 077; printf '%s' "${NEWKEY:0:32}" > "$KEY_FILE.new" )
mv -f "$KEY_FILE.new" "$KEY_FILE"
# only Stella; with her own account also her group (you: the StellAI window shows the key)
if [[ ${ISOLATED:-0} == 1 ]]; then chmod 640 "$KEY_FILE"; else chmod 600 "$KEY_FILE"; fi
echo "Done. Start Stella again: the StellAI window shows the new key and a new QR code."
echo "On each phone: Settings, then Scan to connect. In a browser: Web chat in the StellAI window."
