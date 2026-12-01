#!/usr/bin/env bash
# Puts a backup back: ./stellai-restore.sh [backup.zip]   (stop Stella first; the StellAI window does both)
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
set -e
[[ -n ${STELLAI_SERVICE:-} ]] && echo "=== Restore backup  $(date '+%Y-%m-%d %H:%M:%S') ==="
ZIP="${1:-}"
if [[ -z "$ZIP" ]]; then
  echo "Recent backups:"; ls -1t "$LLM_DIR/backups"/stellai-backup-*.zip 2>/dev/null | head -10
  read -r -p "Backup to restore (Enter = newest): " ZIP
  ZIP="${ZIP:-$(ls -1t "$LLM_DIR/backups"/stellai-backup-*.zip | head -1)}"
fi
if curl -fsS -m 3 http://127.0.0.1:8092/health >/dev/null 2>&1; then
  echo "Stop Stella first (StellAI window: Stop), then run this again."; exit 1
fi
"$HUB_RUN_PY" "$LLM_DIR/stellai_hub.py" --restore "$ZIP" --key-file "$KEY_FILE" --db "$LLM_DIR/chats.db" \
  --diagram-dir "$LLM_DIR/diagrams" --image-dir "$LLM_DIR/images" --wakeword-dir "$LLM_DIR/wakewords"
[[ ${ISOLATED:-0} == 1 ]] && chmod 640 "$KEY_FILE" 2>/dev/null
echo "Done. Start Stella again; your phones re-sync automatically."
