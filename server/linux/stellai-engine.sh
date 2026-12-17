#!/usr/bin/env bash
# Stella's engine (llama.cpp, and whisper.cpp for voice), updated without the full setup.
#   stellai-engine.sh status           what's built, and the newest releases (writes logs/engine-status.json)
#   stellai-engine.sh update [--force] build the newest releases next to the current ones, test them, then switch
#
# The new engine is built in llama.cpp.new with the same build settings the setup found for this computer
# (LLAMA_CMAKE_ARGS in launcher.conf), while Stella keeps running on the current one. Only a build that works is
# switched in; the old one is kept as llama.cpp.previous, and the launcher goes back to it by itself if the new one
# stops within two minutes of loading the model. A build that fails changes nothing (run the full setup if a newer
# CUDA toolkit is needed). Runs as Stella (the StellAI window starts it as the stellai-engine service).
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
set -uo pipefail
LOG_DIR="$LLM_DIR/logs"
mkdir -p "$LOG_DIR"
LLAMA_REPO=${STELLAI_LLAMA_REPO:-https://github.com/ggml-org/llama.cpp}
WHISPER_REPO=${STELLAI_WHISPER_REPO:-https://github.com/ggml-org/whisper.cpp}

llama_built() {   # the build number of the installed llama-server ("version: 7123 (abc123)")
  timeout 30 "$LLM_DIR/llama.cpp/build/bin/llama-server" --version 2>&1 | sed -n 's/.*version: *\([0-9][0-9]*\).*/\1/p' | head -1
}
whisper_built() { cat "$LLM_DIR/whisper.cpp/.stellai-version" 2>/dev/null || echo ""; }
llama_latest() {
  git ls-remote --tags --refs "$LLAMA_REPO" 'refs/tags/b*' 2>/dev/null \
    | sed -n 's#.*refs/tags/b\([0-9]*\)$#\1#p' | sort -n | tail -1
}
whisper_latest() {
  git ls-remote --tags --refs "$WHISPER_REPO" 'refs/tags/v*' 2>/dev/null \
    | sed -n 's#.*refs/tags/\(v[0-9][0-9.]*\)$#\1#p' | sort -V | tail -1
}

write_status() {   # write_status LATEST_LLAMA LATEST_WHISPER [state] [message]
  python3 -I - "$LOG_DIR/engine-status.json" "$(llama_built)" "${1:-}" "$(whisper_built)" "${2:-}" "${3:-}" "${4:-}" \
    "${BACKEND:-}" <<'PY'
import json, sys, time
f, built, latest, wbuilt, wlatest, state, msg, backend = sys.argv[1:9]
json.dump({"llama_built": int(built) if built.isdigit() else None, "llama_latest": int(latest) if latest.isdigit() else None,
           "whisper_built": wbuilt or None, "whisper_latest": wlatest or None, "state": state or "idle",
           "message": msg, "backend": backend, "checked": int(time.time())}, open(f + ".tmp", "w"), indent=1)
import os
os.replace(f + ".tmp", f)
PY
}

case "${1:-status}" in
  status)
    L=$(llama_latest); W=$(whisper_latest)
    write_status "$L" "$W"
    echo "llama.cpp: built b$(llama_built), newest b${L:-?}"
    echo "whisper.cpp: built $(whisper_built), newest ${W:-?}"
    exit 0 ;;
  update) ;;
  *) echo "usage: $0 status | update [--force]"; exit 2 ;;
esac

FORCE=""; [[ ${2:-} == --force ]] && FORCE=1
echo "=== Update engine  $(date '+%Y-%m-%d %H:%M:%S') ==="
L=$(llama_latest); W=$(whisper_latest)
CUR=$(llama_built)
if [[ -z $L ]]; then
  echo "!! Couldn't reach GitHub to see the newest llama.cpp. Nothing changed."
  write_status "" "$W" failed "couldn't reach GitHub"; exit 1
fi
FREE_GB=$(df -Pk "$LLM_DIR" | awk 'NR == 2 {print int($4 / 1048576)}')
if [[ ${FREE_GB:-0} -lt 4 ]]; then
  echo "!! Only ${FREE_GB} GB free in $LLM_DIR; building the engine needs about 4 GB. Nothing changed."
  write_status "$L" "$W" failed "not enough disk space (${FREE_GB} GB free, needs 4)"; exit 1
fi
eval "LARGS=(${LLAMA_CMAKE_ARGS:-})"
eval "WARGS=(${WHISPER_CMAKE_ARGS:-})"
JOBS=$(nproc)

if [[ -z $FORCE && $CUR == "$L" ]]; then
  echo "llama.cpp b$CUR is already the newest."
else
  echo "Building llama.cpp b$L (you have b${CUR:-?}) for ${BACKEND:-cpu}. Stella keeps running meanwhile;"
  echo "this takes 10-30 minutes (longer on a hard drive)."
  write_status "$L" "$W" building "building llama.cpp b$L"
  rm -rf "$LLM_DIR/llama.cpp.new"
  if git clone -q --depth 1 --branch "b$L" "$LLAMA_REPO" "$LLM_DIR/llama.cpp.new" &&
     (cd "$LLM_DIR/llama.cpp.new" &&
      cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=ON \
            -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF "${LARGS[@]}" >/dev/null &&
      cmake --build build --config Release -j"$JOBS" --target llama-server llama-cli llama-bench 2>&1 | tail -n 20) &&
     NEWV=$("$LLM_DIR/llama.cpp.new/build/bin/llama-server" --version 2>&1) &&
     "$LLM_DIR/llama.cpp.new/build/bin/llama-server" --help 2>&1 | grep -q -- "--api-key"; then
    echo "Built and checked: $(echo "$NEWV" | grep -m1 version)"
    rm -rf "$LLM_DIR/llama.cpp.previous" "$LLM_DIR/llama.cpp.failed"
    mv "$LLM_DIR/llama.cpp" "$LLM_DIR/llama.cpp.previous"
    mv "$LLM_DIR/llama.cpp.new" "$LLM_DIR/llama.cpp"
    touch "$LLM_DIR/.engine-trial"
    # Stella's model reloads on the new engine now (the launcher's model-switch path; chats are kept)
    PID=$(cat "$LLM_DIR/llama.pid" 2>/dev/null || true)
    if [[ -n $PID ]] && kill -0 "$PID" 2>/dev/null; then
      touch "$LLM_DIR/.switch-model"
      kill "$PID" 2>/dev/null || true
      echo "Stella's model is reloading on the new engine (a minute). If it doesn't start, the old one comes back."
    else
      echo "The new engine is used when Stella starts next."
    fi
  else
    echo "!! llama.cpp b$L didn't build or didn't pass its check with this computer's settings (${LARGS[*]:-CPU})."
    echo "   Stella keeps the current engine (b${CUR:-?}). If the error above mentions CUDA, the full setup can"
    echo "   install a newer CUDA toolkit."
    rm -rf "$LLM_DIR/llama.cpp.new"
    write_status "$L" "$W" failed "llama.cpp b$L didn't build; the current engine is kept"
    exit 1
  fi
fi

# Voice (whisper.cpp): same idea; the new one is used from the next start of Stella
WCUR=$(whisper_built)
if [[ -n $W && ( -n $FORCE || $WCUR != "$W" ) && -d "$LLM_DIR/whisper.cpp" ]]; then
  echo "Building whisper.cpp $W (you have ${WCUR:-unknown})..."
  rm -rf "$LLM_DIR/whisper.cpp.new"
  if git clone -q --depth 1 --branch "$W" "$WHISPER_REPO" "$LLM_DIR/whisper.cpp.new" &&
     (cd "$LLM_DIR/whisper.cpp.new" &&
      cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON "${WARGS[@]}" >/dev/null &&
      cmake --build build --config Release -j"$JOBS" --target whisper-server 2>&1 | tail -n 5) &&
     [[ -x "$LLM_DIR/whisper.cpp.new/build/bin/whisper-server" ]]; then
    echo "$W" > "$LLM_DIR/whisper.cpp.new/.stellai-version"
    rm -rf "$LLM_DIR/whisper.cpp.previous"
    mv "$LLM_DIR/whisper.cpp" "$LLM_DIR/whisper.cpp.previous" && mv "$LLM_DIR/whisper.cpp.new" "$LLM_DIR/whisper.cpp"
    echo "whisper.cpp $W is in place; voice uses it from Stella's next start."
  else
    echo "!! whisper.cpp $W didn't build; voice keeps the current one."
    rm -rf "$LLM_DIR/whisper.cpp.new"
  fi
fi
write_status "$L" "$W" done "updated"
echo "Done."
