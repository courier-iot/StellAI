#!/usr/bin/env bash
# Serves the model on your local network so the Android app can use it.
# Protected by the API key in $KEY_FILE
# Usually started from the StellAI window (stellai_panel.py); works on its own in a terminal or as a service too.
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
THREADS=${THREADS:-$PHYS_CORES}
CONTEXT=${CONTEXT:-$NET_CONTEXT}
KEY=$(cat "$KEY_FILE")

# Everything this prints is also saved in $LLM_DIR/logs (API key and QR code left out), so a crash can be read and
# copied afterwards: the StellAI window shows it, or open logs/server.log (the newest run). The last 10 runs are kept.
LOG_DIR="$LLM_DIR/logs"
mkdir -p "$LOG_DIR"
STELLAI_LOG=${STELLAI_LOG:-$LOG_DIR/server-$(date +%Y%m%d-%H%M%S)-$$.log}
ln -sfn "$(basename "$STELLAI_LOG")" "$LOG_DIR/server.log"
ls -1t "$LOG_DIR"/server-*.log 2>/dev/null | tail -n +11 | xargs -r rm -f
rm -f "$LOG_DIR/last-exit"
IN_TERMINAL=""; [[ -t 1 && -t 0 ]] && IN_TERMINAL=1
# No terminal (the StellAI window, a service): sudo never waits for a password nobody can type. As a service
# (STELLAI_SERVICE, Stella's own account) there's no sudo at all: root's helper sets the firewall and processor.
SUDO="sudo"; [[ -t 0 ]] || SUDO="sudo -n"
AS_SERVICE=""; [[ -n ${STELLAI_SERVICE:-} ]] && AS_SERVICE=1
KEY_RX=${KEY:-no-key-set}
exec > >(tee >(sed -u -e "s/$KEY_RX/[API key hidden]/g" -e '/█\|▀\|▄/d' >> "$STELLAI_LOG")) 2>&1
echo "StellAI Server starting $(date '+%Y-%m-%d %H:%M:%S')   log: $STELLAI_LOG"
echo "Computer: $(hostname), $(nproc) threads, $(free -g 2>/dev/null | awk '/^Mem:/ {print $2}') GB RAM, graphics: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1 | grep . || echo none found by nvidia-smi)"

# Why the model stopped, in words
exit_reason() {
  case $1 in
    0) echo "it closed (exit code 0)" ;;
    134) echo "it aborted (exit code 134; the error is usually just above)" ;;
    137) echo "it was killed (exit code 137; usually the computer ran out of memory)" ;;
    139) echo "it crashed (exit code 139, segmentation fault)" ;;
    *) echo "exit code $1" ;;
  esac
}
# On the way out: stop everything this started, and in a terminal keep the window open after a problem
on_exit() {
  local code=$?
  [[ -n ${LLAMA_PID:-} ]] && kill $LLAMA_PID 2>/dev/null
  [[ -n ${HELPER_PIDS:-} ]] && kill $HELPER_PIDS 2>/dev/null
  set_gov powersave || true
  case $code in
    0) echo "ended" > "$LOG_DIR/last-exit" ;;
    130|143) echo "stopped" > "$LOG_DIR/last-exit"; echo "StellAI Server stopped $(date '+%H:%M:%S')" ;;
    *) [[ -f "$LOG_DIR/last-exit" ]] || echo "crashed $code" > "$LOG_DIR/last-exit" ;;
  esac
  if [[ -n $IN_TERMINAL && $code -ne 0 && $code -ne 130 && $code -ne 143 ]]; then
    echo; read -r -p "Press Enter to close this window. " _ < /dev/tty
  fi
}
trap on_exit EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

[[ -d "$LLM_DIR/node/bin" ]] && export PATH="$LLM_DIR/node/bin:$PATH"   # Node.js for Mermaid diagrams
IP=$(hostname -I | awk '{print $1}')
TS_IP=$(tailscale ip -4 2>/dev/null | head -1)

# Firewall (Stella's ports open to the home network and Tailscale only)
if [[ -z $AS_SERVICE ]] && command -v ufw >/dev/null; then
  $SUDO "$LLM_DIR/stellai-firewall.sh" 2>/dev/null || echo "Firewall rules not refreshed (that needs your password; last time's rules still apply). StellAI window: Firewall."
fi

set_gov() {
  [[ -n $AS_SERVICE ]] && return 0
  for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do [[ -e "$g" ]] || continue; echo "$1" | $SUDO tee "$g" >/dev/null 2>&1; done
}
set_gov performance || true

# Logs of the other parts (voice, helper model, file search): one file per run in logs/, the newest 10 kept, and
# logs/<part>.log pointing at the newest
part_log() {
  local f="$LOG_DIR/$1-$(date +%Y%m%d-%H%M%S)-$$.log"
  ln -sfn "$(basename "$f")" "$LOG_DIR/$1.log"
  ls -1t "$LOG_DIR/$1"-*.log 2>/dev/null | tail -n +11 | xargs -r rm -f
  rm -f "$LLM_DIR/$1.log"            # (older versions kept one file next to the others)
  echo "$f"
}

# Stella's model listens on $PORT, or the next free port when another program has it (paired phones follow by
# themselves: the hub tells them in /health). Ports 8092-8095 are StellAI's own.
port_used() {
  if command -v ss >/dev/null; then ss -Hltn "sport = :$1" 2>/dev/null | grep -q .
  else (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; fi
}
LLAMA_PORT=$PORT
if port_used "$PORT"; then
  for p in $(seq "$PORT" $((PORT + 19))); do
    case $p in 8092|8093|8094|8095) continue ;; esac
    if ! port_used "$p"; then LLAMA_PORT=$p; break; fi
  done
  if [[ $LLAMA_PORT == "$PORT" ]]; then
    echo "!! Port $PORT and the next ones are all in use; Stella's model can't start. Close the program using port $PORT."
  else
    echo "Port $PORT is used by another program: Stella's model uses port $LLAMA_PORT (paired phones follow by themselves)."
  fi
fi
echo "$LLAMA_PORT" > "$LLM_DIR/llama-port"

# Moved: Stella lives on another server now ("move yourself to the server"). This computer is a client: only the
# hub runs, as a signpost that sends phones, browsers and avatar screens to her new address.
MOVED=""; [[ -f "$LLM_DIR/moved.json" ]] && MOVED=1
# Hub: chat sync + voice (always), Whisper speech recognition (if installed)
HAS_WHISPER=""
HUB_PY="$LLM_DIR/venv/bin/python"
[[ -x "$HUB_PY" ]] || HUB_PY=python3
# Auto-update: the hub checks GitHub every 30 minutes and updates itself when Stella is idle.
# Turn it off with: touch $LLM_DIR/no-auto-update
UPDATE_ARGS=()
[[ -f "$LLM_DIR/no-auto-update" ]] || UPDATE_ARGS=(--update-repo "$STELLAI_REPO")
[[ -f "$LLM_DIR/github-token.txt" ]] && UPDATE_ARGS+=(--update-token-file "$LLM_DIR/github-token.txt")
# Meaning-based file search (embedding model on the CPU) and private web search (SearXNG in Docker)
EXTRA_ARGS=()
LANGUAGE=$(sed -n 's/^LANGUAGE="\([a-z]*\)"/\1/p' "$LLM_DIR/model.conf" 2>/dev/null || true)
[[ -n $LANGUAGE ]] && EXTRA_ARGS+=(--language "$LANGUAGE")
if [[ -z $MOVED && -s "$EMBED_MODEL" ]]; then
  "$LLM_DIR/llama.cpp/build/bin/llama-server" -m "$EMBED_MODEL" --embedding --pooling mean -ngl 0 \
    -c 8192 -b 2048 -ub 2048 -np 1 -t 2 --host 127.0.0.1 --port 8094 > "$(part_log embed)" 2>&1 &
  EMBED_PID=$!
  EXTRA_ARGS+=(--embed http://127.0.0.1:8094)
fi
if [[ -f "$LLM_DIR/searxng/settings.yml" ]]; then
  sudo -n docker start stellai-searxng >/dev/null 2>&1 || docker start stellai-searxng >/dev/null 2>&1 || true
  EXTRA_ARGS+=(--searxng http://127.0.0.1:8888)
fi
# The helper model (quick background jobs) on port 8095: on the processor, or on a card Stella's model doesn't use
HELPER_FILE=$(sed -n 's/^HELPER_FILE="\(.*\)"/\1/p' "$LLM_DIR/model.conf")
HELPER_GPU=$(sed -n 's/^HELPER_GPU="\(.*\)"/\1/p' "$LLM_DIR/model.conf")
if [[ -z $MOVED && -n "$HELPER_FILE" && -s "$HELPER_FILE" ]]; then
  if [[ -n "$HELPER_GPU" ]]; then H_DEV="CUDA_VISIBLE_DEVICES=$HELPER_GPU"; H_NGL=99; else H_DEV="CUDA_VISIBLE_DEVICES=-1"; H_NGL=0; fi
  H_T=2; [[ $THREADS -ge 8 ]] && H_T=4
  env $H_DEV nice -n 4 "$LLM_DIR/llama.cpp/build/bin/llama-server" -m "$HELPER_FILE" -c 8192 -np 2 -t $H_T     -ngl $H_NGL -fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja --host 127.0.0.1 --port 8095     > "$(part_log helper)" 2>&1 &
  HELPER_PID=$!
  EXTRA_ARGS+=(--helper http://127.0.0.1:8095)
fi
hub_loop() {
  local child code started after_update=0
  trap 'kill "$child" 2>/dev/null; exit 0' TERM INT
  while true; do
    started=$(date +%s)
    "$HUB_PY" "$LLM_DIR/stellai_hub.py" --key-file "$KEY_FILE" --db "$LLM_DIR/chats.db" \
      --diagram-dir "$LLM_DIR/diagrams" --mmdc "$LLM_DIR/mermaid/node_modules/.bin/mmdc" \
      --image-dir "$LLM_DIR/images" --wakeword-dir "$LLM_DIR/wakewords" --llama "http://127.0.0.1:$LLAMA_PORT" \
      --model-conf "$LLM_DIR/model.conf" --models-dir "$LLM_DIR/models" --llama-pid "$LLM_DIR/llama.pid" \
      --avatar-dir "$LLM_DIR/avatar" --slot-dir "$LLM_DIR/slots" "${UPDATE_ARGS[@]}" "${EXTRA_ARGS[@]}" &
    child=$!
    wait "$child"; code=$?
    if [[ $code -eq 75 ]]; then after_update=1; echo "StellAI hub updated, restarting it"; continue; fi
    [[ $code -eq 0 ]] && break
    if [[ $after_update -eq 1 && $(( $(date +%s) - started )) -lt 60 && -f "$LLM_DIR/stellai_hub.py.bak" ]]; then
      echo "The updated hub failed to start: going back to the previous version"
      sha256sum "$LLM_DIR/stellai_hub.py" | cut -d' ' -f1 >> "$LLM_DIR/stellai_hub.bad"
      mv -f "$LLM_DIR/stellai_hub.py.bak" "$LLM_DIR/stellai_hub.py"
    fi
    after_update=0
    sleep 3
  done
}
hub_loop &
HUB_PID=$!
HELPER_PIDS="$HUB_PID ${EMBED_PID:-} ${HELPER_PID:-}"
WORKER_PIDS="${EMBED_PID:-} ${HELPER_PID:-}"
if [[ -z $MOVED && -x "$LLM_DIR/whisper.cpp/build/bin/whisper-server" && -s "$WHISPER_MODEL" ]]; then
  "$LLM_DIR/whisper.cpp/build/bin/whisper-server" -m "$WHISPER_MODEL" -t "$THREADS" -bo 1 \
    --host 127.0.0.1 --port 8093 > "$(part_log whisper)" 2>&1 &
  HELPER_PIDS="$HELPER_PIDS $!"
  WORKER_PIDS="$WORKER_PIDS $!"
  HAS_WHISPER=1
fi
# a client after a move: wait as a signpost; if Stella moves back here, start everything again
run_as_signpost() {
  kill $WORKER_PIDS 2>/dev/null || true
  echo "================================================================"
  echo "  Stella moved to $(python3 -c 'import json; print(json.load(open("'"$LLM_DIR/moved.json"'"))["name"])' 2>/dev/null || echo another server)."
  echo "  This computer is a client now: StellAI Web Chat opens her there."
  echo "================================================================"
  set_gov powersave || true
  wait $HUB_PID
  if [[ ! -f "$LLM_DIR/moved.json" ]]; then echo "Stella is moving back here: starting everything"; exec "$0"; fi
  exit 0
}
[[ -n $MOVED ]] && run_as_signpost

echo "================================================================"
echo "  StellAI Server - enter these in the phone app's settings:"
if [[ -n "$TS_IP" ]]; then
echo "  Server:   http://$TS_IP:$LLAMA_PORT   (Tailscale: works at home and away)"
echo "            http://$IP:$LLAMA_PORT   (home Wi-Fi only)"
else
echo "  Server:   http://$IP:$LLAMA_PORT   (same Wi-Fi only; install Tailscale for away)"
fi
echo "  API key:  $KEY"
if command -v qrencode >/dev/null; then
echo "  Or in the phone app: Settings → Scan to connect, and scan this:"
qrencode -t ANSIUTF8 -m 1 "stellai://pair?url=http%3A%2F%2F${TS_IP:-$IP}%3A$LLAMA_PORT&key=$KEY"
fi
echo "  Desktop chat (any browser): http://${TS_IP:-$IP}:8092   (this PC: Web chat in the StellAI window)"
if [[ -z "$HAS_WHISPER" ]]; then
echo "  (voice commands disabled: Whisper not installed - re-run the setup script)"
fi
echo "================================================================"

# Stella's model. model.conf is re-read on every start, so the phone app can switch models: it rewrites
# model.conf, creates .switch-model and stops llama-server, and this loop starts the new model.
rm -f "$LLM_DIR/.switch-model" "$LLM_DIR/.pause-model"
# The hub may pause the model (create .pause-model and stop llama-server) so a 3D shape job gets the graphics
# card; this loop waits, then loads the model again. The marker tells the hub this launcher can do that.
touch "$LLM_DIR/.launcher-can-pause"
# Newer llama-server options are only used when this build lists them (an unknown option would stop it starting).
has_opt() { grep -q -- "$1" <<< "$LLAMA_HELP"; }
GPU_MB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
# A model that stops by itself is started again; after 3 quick stops in a row the launcher gives up and says so
# (the error is in the lines llama-server printed just before). STELLAI_RETRY_DELAY: seconds between tries.
FAILS=0
EXIT_CODE=0
while true; do
  # (read again on every start: Update engine may have put a newer llama.cpp in place)
  LLAMA_HELP=$("$LLM_DIR/llama.cpp/build/bin/llama-server" --help 2>&1 || true)
  source "$LLM_DIR/model.conf"
  CTX=${NET_CONTEXT:-$CONTEXT}
  VIS=""; FIT=""; VIS_GPU=0; IDLE=""
  if [[ -n "${MMPROJ_FILE:-}" && -s "${MMPROJ_FILE:-}" ]]; then
    VIS="--mmproj $MMPROJ_FILE"; VIS_GPU=1
    # Graphics cards under 8 GB: the photo add-on (about 1 GB) runs on the CPU, so that memory holds more of the
    # model. Photos take a few seconds longer to read. To keep it on the GPU: add VISION_GPU="1" to model.conf
    if [[ "$BACKEND" != cpu && "${VISION_GPU:-0}" != 1 && "${GPU_MB:-0}" =~ ^[0-9]+$ && ${GPU_MB:-0} -gt 0 \
          && ${GPU_MB:-0} -lt 7800 ]] && has_opt "--no-mmproj-offload"; then
      VIS="$VIS --no-mmproj-offload"; VIS_GPU=0
    fi
  fi
  if [[ "$BACKEND" != cpu ]]; then
    M=1024; [[ $VIS_GPU == 1 ]] && M=$((M + 1000)); [[ "${WHISPER_GPU:-0}" == 1 ]] && M=$((M + 700))
    FIT="--fit-target $M"
  fi
  # The model leaves RAM and GPU memory after 30 quiet minutes and reloads on the next message (a few seconds).
  # Change it with SLEEP_IDLE_MIN="60" in model.conf; "0" keeps it loaded.
  SLEEP_MIN=${SLEEP_IDLE_MIN:-30}
  if [[ "$SLEEP_MIN" =~ ^[0-9]+$ && $SLEEP_MIN -gt 0 ]] && has_opt "--sleep-idle-seconds"; then
    IDLE="--sleep-idle-seconds $((SLEEP_MIN * 60))"
  fi
  if [[ $CTX -le 8192 ]]; then TB=1024; else TB=2048; fi
  # The speed-up the setup's test chose (MTP), and the RAM prompt cache, when this llama.cpp build has them
  SPEC=""; [[ -n "${SPEC_ARGS:-}" ]] && has_opt "draft-mtp" && SPEC="$SPEC_ARGS"
  CRAM=""; [[ "${CACHE_RAM_MB:-}" =~ ^[0-9]+$ ]] && has_opt "--cache-ram" && CRAM="--cache-ram $CACHE_RAM_MB"
  # Saved chat memory: the hub saves the chat being left and restores the one you go back to
  SLOTS=""; has_opt "--slot-save-path" && { mkdir -p "$LLM_DIR/slots"; SLOTS="--slot-save-path $LLM_DIR/slots"; }
  # Her packs (0.62): every adapter made for exactly this model file (packs.list, written by the hub), each at its own
  # strength; an off pack loads at 0 so the hub can turn it on without a restart. The newest llama.cpp takes
  # "--lora-scaled FILE:SCALE,FILE:SCALE", older builds one "--lora-scaled FILE SCALE" per pack.
  LORA=()
  if [[ -s "$LLM_DIR/packs.list" ]] && has_opt "--lora-scaled"; then
    PK=()
    while IFS=$'\t' read -r PM PS PF; do
      [[ "$PM" == "$(basename "$MODEL_FILE")" && -s "$PF" && "$PS" =~ ^[0-9]+(\.[0-9]+)?$ ]] && PK+=("$PF:$PS")
    done < "$LLM_DIR/packs.list"
    if [[ ${#PK[@]} -gt 0 ]]; then
      if grep -q "FNAME:SCALE" <<< "$LLAMA_HELP"; then
        LORA=(--lora-scaled "$(IFS=,; echo "${PK[*]}")")
      else
        for x in "${PK[@]}"; do LORA+=(--lora-scaled "${x%:*}" "${x##*:}"); done
      fi
      echo "Her packs: ${#PK[@]}"
    fi
  elif [[ -n "${LORA_FILE:-}" && -s "${LORA_FILE:-}" && "${LORA_FOR:-}" == "$(basename "$MODEL_FILE")" ]] && has_opt "--lora"; then
    LORA=(--lora "$LORA_FILE")      # 0.43–0.61: one adapter in model.conf (the hub turns it into a pack)
  fi
  # Two or more graphics cards: LLAMA_GPUS="0" in model.conf keeps Stella on card 0, leaving the others free
  # for 3D shape jobs and other tools. Empty = llama.cpp spreads her over every card.
  if [[ -n "${LLAMA_GPUS:-}" ]]; then export CUDA_VISIBLE_DEVICES="$LLAMA_GPUS"; else unset CUDA_VISIBLE_DEVICES; fi
  # nice 2: speech recognition and Stella's voice get the processor first while the model is writing
  KEY=$(cat "$KEY_FILE")       # re-read: a move that arrives here brings its own key
  if [[ ! -s "$MODEL_FILE" ]]; then
    echo "!! Stella's model file is missing or empty: $MODEL_FILE"
    echo "   Run the setup again (it downloads it), or pick another model from the phone app."
  fi
  echo "Loading Stella's model: ${MODEL_LABEL:-$(basename "$MODEL_FILE")}, conversation $((CTX / 1024))K, port $LLAMA_PORT"
  STARTED=$(date +%s)
  nice -n 2 "$LLM_DIR/llama.cpp/build/bin/llama-server" -m "$MODEL_FILE" -c "$CTX" \
    -t "$THREADS" -tb $LOGICAL_CPUS $GPU_ARGS $FIT $VIS $IDLE $SPEC $CRAM $SLOTS ${LORA[@]+"${LORA[@]}"} -fa on \
    --reasoning-budget $TB --reasoning-budget-message "I have thought enough; time to answer." \
    --cache-type-k q8_0 --cache-type-v q8_0 --jinja --api-key "$KEY" --host 0.0.0.0 --port $LLAMA_PORT &
  LLAMA_PID=$!
  echo $LLAMA_PID > "$LLM_DIR/llama.pid"
  wait $LLAMA_PID
  CODE=$?
  LLAMA_PID=""
  if [[ -f "$LLM_DIR/.switch-model" ]]; then
    rm -f "$LLM_DIR/.switch-model"; echo "Switching to $(sed -n 's/^MODEL_LABEL="\(.*\)"/\1/p' "$LLM_DIR/model.conf")..."
    sleep 2; continue
  fi
  if [[ -f "$LLM_DIR/moved.json" ]]; then run_as_signpost; fi
  if [[ -f "$LLM_DIR/.pause-model" ]]; then
    echo "Stella's model is paused while a 3D shape is made..."
    # never stay paused for more than 40 minutes, even if the hub forgets to say it's done
    while [[ -f "$LLM_DIR/.pause-model" ]] && [[ -z $(find "$LLM_DIR/.pause-model" -mmin +40 2>/dev/null) ]]; do sleep 2; done
    rm -f "$LLM_DIR/.pause-model"; echo "Loading Stella's model again"; continue
  fi
  RAN=$(( $(date +%s) - STARTED ))
  # A new engine on trial (the StellAI window's Update engine): if it stops within 2 minutes, the previous one
  # comes back by itself
  if [[ -f "$LLM_DIR/.engine-trial" ]]; then
    rm -f "$LLM_DIR/.engine-trial"
    if [[ $RAN -lt 120 && -d "$LLM_DIR/llama.cpp.previous" ]]; then
      echo
      echo "!! The new engine stopped right away ($(exit_reason $CODE)): going back to the previous one."
      rm -rf "$LLM_DIR/llama.cpp.failed"
      mv "$LLM_DIR/llama.cpp" "$LLM_DIR/llama.cpp.failed" && mv "$LLM_DIR/llama.cpp.previous" "$LLM_DIR/llama.cpp"
      echo "rolled back $(date '+%Y-%m-%d %H:%M')" > "$LOG_DIR/engine-rollback"
      ( "$LLM_DIR/stellai-engine.sh" status >/dev/null 2>&1 & )   # (what is built now, for the window)
      FAILS=0; continue
    fi
  fi
  [[ $RAN -ge 120 ]] && FAILS=0
  FAILS=$((FAILS + 1))
  echo
  echo "!! Stella's model stopped after ${RAN} s: $(exit_reason $CODE)."
  if [[ $FAILS -lt 3 ]]; then
    echo "   Starting it again in ${STELLAI_RETRY_DELAY:-5} s (try $FAILS of 3)..."
    sleep "${STELLAI_RETRY_DELAY:-5}"; continue
  fi
  echo "!! It stopped 3 times in a row, so StellAI Server is stopping."
  echo "   The lines llama-server printed above say why. Copy them from the StellAI window (Copy log),"
  echo "   or open $LLM_DIR/logs/server.log"
  echo "crashed $CODE" > "$LOG_DIR/last-exit"
  EXIT_CODE=1
  break
done
exit $EXIT_CODE
