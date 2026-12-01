#!/usr/bin/env bash
# Measures Stella's model on this computer and updates model.conf: the longest conversation window that loads
# (halving down to 8K if needed) and the MTP speed-up, kept only if it's at least 10% faster. Close StellAI Server
# first (the test needs the graphics cards to itself).
# Installed by stellai-setup.sh from the repo (server/linux/); updated with the hub.
LLM_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Settings the setup chose for this computer (port, cores, key file, ...): written by stellai-setup.sh
source "$LLM_DIR/launcher.conf" 2>/dev/null || { echo "$LLM_DIR/launcher.conf is missing: run the setup again."; exit 1; }
[[ -n ${STELLAI_SERVICE:-} ]] && echo "=== Speed test  $(date '+%Y-%m-%d %H:%M:%S') ==="
CONF="$LLM_DIR/model.conf"
source "$CONF"
if pgrep -x llama-server >/dev/null; then echo "StellAI Server is running: close it first (as a service: sudo systemctl stop stellai), then run this again."; exit 1; fi
[[ -n "${LLAMA_GPUS:-}" ]] && export CUDA_VISIBLE_DEVICES="$LLAMA_GPUS"
ARGS="-fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja -t $PHYS_CORES -tb $LOGICAL_CPUS ${GPU_ARGS:-}"
if [[ "${BACKEND:-cpu}" != cpu ]]; then
  M=1024; [[ -n "${MMPROJ_FILE:-}" ]] && M=$((M + 1000)); [[ "${WHISPER_GPU:-0}" == 1 ]] && M=$((M + 700))
  ARGS="$ARGS --fit-target $M"
fi
MTP=""
PYTHONPATH="$LLM_DIR" python3 -c 'import sys, stellai_tune as t
m = t.read_manifest(sys.argv[1]).get(sys.argv[2], {})
sys.exit(0 if m.get("mtp") else 1)' "$LLM_DIR/models" "${MODEL_KEY:-}" && MTP="--mtp"
echo "Testing $MODEL_LABEL (this loads the model a few times; big models take a few minutes each)..."
OUT=$(python3 "$LLM_DIR/stellai_tune.py" bench --server "$LLM_DIR/llama.cpp/build/bin/llama-server" --model "$MODEL_FILE" \
  --ctx "${NET_CONTEXT:-16384}" --args "$ARGS" $MTP --out "$LLM_DIR/speed-tune.json") || { echo "The test couldn't run."; exit 1; }
eval "$OUT"
if [[ -n "$TUNED_ERROR" ]]; then echo "The model didn't load: $TUNED_ERROR"; exit 1; fi
SPEC=""; [[ "$TUNED_MTP" == 1 ]] && SPEC="--spec-type draft-mtp --spec-draft-n-max 2"
sed -i -e "s/^NET_CONTEXT=.*/NET_CONTEXT=\"$TUNED_CONTEXT\"/" -e "/^SPEC_ARGS=/d" "$CONF"
echo "SPEC_ARGS=\"$SPEC\"" >> "$CONF"
PYTHONPATH="$LLM_DIR" python3 -c 'import json, sys, stellai_tune as t
d = t.read_manifest(sys.argv[1]); e = d.get(sys.argv[2])
if e:
    r = json.load(open(sys.argv[3])); e["tuned"] = {"context": r.get("context"), "mtp": r.get("mtp"), "tok_s": r.get("gen_tps")}
    t.write_manifest(sys.argv[1], d)' "$LLM_DIR/models" "${MODEL_KEY:-}" "$LLM_DIR/speed-tune.json" 2>/dev/null || true
echo
echo "  Writes:        $TUNED_TPS tokens/s"
echo "  Reads prompts: $TUNED_PROMPT_TPS tokens/s"
echo "  Conversation:  $((TUNED_CONTEXT / 1024))K tokens"
if [[ -n "$MTP" ]]; then
  if [[ "$TUNED_MTP" == 1 ]]; then echo "  MTP speed-up:  ON ($TUNED_MTP_TPS tokens/s with it)"
  else echo "  MTP speed-up:  off (${TUNED_MTP_TPS:-0} tokens/s with it: not faster here)"; fi
fi
