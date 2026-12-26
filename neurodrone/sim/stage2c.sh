#!/usr/bin/env bash
# Stage 2c: the simulated missions with the VLM on a fast GPU (pipeline B, "VLM on a ground computer") - and, in the same
# unattended night, the changed flight code and targets that are not there. [WORKSTATION, Ubuntu; the Jetson is not needed]
#
#   bash neurodrone/sim/stage2c.sh start     check everything, then fly all parts in the background (screen "stage2c")
#   bash neurodrone/sim/stage2c.sh status    how far it is
#   bash neurodrone/sim/stage2c.sh pack      ~/stage2c.tgz with the logs and tables (no pictures), to attach in the chat
#   bash neurodrone/sim/stage2c.sh check     only the checks
#
# Parts, in order of importance (started again after an interruption, finished runs are skipped):
#   A 60 runs  as on 7 Dec (stage 2a) and 15 Nov, only the VLM's speed differs: laptop ~50 s, Jetson ~5 s, this GPU ~1 s
#   B 60 runs  the flight code of 22 Dec: a guard block needs 2 pictures in a row, no VLM call once the goal is confirmed
#   C 12 runs  targets that are not in the world: does the 2-of-3 rule keep invented objects from becoming goals?
# If another program uses the GPU, "start" waits in the background until the GPU has been free for 10 minutes: the VLM
# would otherwise run on the processor, and a shared GPU would make its answer times meaningless.
# About 80 min for A (as on 7 Dec), about the same for B, under 1 h for C.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; KIT="$(dirname "$HERE")"
RES="$KIT/results/series"; LOG="$RES/stage2c.log"
PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"; VENV="${VENV:-$HOME/nd-venv}"
MODEL=qwen3-vl:4b-instruct; URL=http://127.0.0.1:11434; DIGEST=84f7ed8042fa
SERIES="${SERIES:-$HERE/run_series.sh}"
bad=0; busy=0
ok()   { echo "OK    $*"; }
miss() { echo "MISSING  $*"; bad=1; }

# GPU free = room for the VLM and Gazebo, and nobody computing on it
GPU_MIN_FREE_MB="${GPU_MIN_FREE_MB:-12000}"; GPU_MAX_UTIL="${GPU_MAX_UTIL:-15}"
GPU_POLL_S="${GPU_POLL_S:-60}"; GPU_FREE_LOOKS="${GPU_FREE_LOOKS:-10}"  # this many looks in a row must find it free
gpu_free() {  # sets GPU_TEXT
  local f u t p
  IFS=', ' read -r f u t p < <(nvidia-smi -i 0 --query-gpu=memory.free,memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits)
  GPU_TEXT="$((u / 1024)) of $((t / 1024)) GB used, $p % busy"
  [ "$f" -ge "$GPU_MIN_FREE_MB" ] && [ "$p" -le "$GPU_MAX_UTIL" ]
}
gpu_users() { nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>/dev/null | grep -v ollama | sed 's/^/      used by: /'; }
wait_gpu() {
  local n=0
  curl -s "$URL/api/generate" -d "{\"model\": \"$MODEL\", \"keep_alive\": 0}" >/dev/null  # leave the memory to the other job
  gpu_free; echo "WAITING for the GPU since $(date '+%d.%m %H:%M') ($GPU_TEXT)"
  while [ $n -lt "$GPU_FREE_LOOKS" ]; do
    if gpu_free; then n=$((n + 1)); else n=0; fi
    [ $n -lt "$GPU_FREE_LOOKS" ] && sleep "$GPU_POLL_S"
  done
  echo "GPU free $(date '+%d.%m %H:%M') ($GPU_TEXT)"
}
speed() {
  local out; out="$(cd "$KIT" && "$VENV/bin/python" scripts/vlm_warmup.py --ollama "$URL" --model "$MODEL" --calls 3 --max-median 3 2>&1)"
  if [ $? = 0 ]; then ok "VLM speed: $(grep '^median' <<< "$out"), $(grep -o '^on the GPU: [0-9]* %' <<< "$out")"
  else miss "the VLM is too slow for a GPU: $(grep '^median' <<< "$out"), $(grep '^on the GPU' <<< "$out")"; gpu_users; tail -3 <<< "$out"; fi
}
check() {
  if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then ok "$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1)"
  else miss "no NVIDIA GPU or driver here - is this the workstation (Ubuntu side)?"; fi
  [ -x "$PX4_DIR/build/px4_sitl_default/bin/px4" ] && ok "PX4 simulator" || miss "PX4 is not built: bash neurodrone/sim/setup_sim_ubuntu.sh"
  "$VENV/bin/python" -c "import mavsdk, numpy, PIL" 2>/dev/null && ok "Python packages" || miss "$VENV: bash neurodrone/sim/setup_sim_ubuntu.sh"
  command -v screen >/dev/null && ok "screen" || miss "screen: sudo apt install -y screen"
  if ! command -v ollama >/dev/null; then miss "Ollama: curl -fsSL https://ollama.com/install.sh | sh"; return; fi
  if ! curl -s --max-time 5 "$URL/api/version" >/dev/null; then miss "Ollama does not answer: sudo systemctl start ollama"; return; fi
  ok "Ollama $(curl -s "$URL/api/version" | grep -o '[0-9][0-9.]*' | head -1)"
  if ! ollama list | grep -q "^$MODEL"; then echo "      downloading $MODEL (3.3 GB) ..."; ollama pull "$MODEL" >/dev/null 2>&1; fi
  local id; id="$(ollama list | awk -v m="$MODEL" '$1==m {print $2}')"
  if [ "$id" = "$DIGEST" ]; then ok "$MODEL, the same file as on the Jetson ($id)"
  elif [ -n "$id" ]; then miss "$MODEL has the digest $id, not $DIGEST: a different file, the comparison would not be fair"
  else miss "$MODEL could not be downloaded: ollama pull $MODEL"; fi
  [ $bad = 0 ] || return
  if gpu_free; then busy=0; speed
  else busy=1; echo "BUSY  the graphics card: $GPU_TEXT"; gpu_users; fi
}
part() {  # name, then VAR=value ... for run_series.sh
  local name="$1"; shift
  echo; echo "######## $name   $(date '+%d.%m %H:%M')"
  env OLLAMA="$URL" MODEL="$MODEL" HEADLESS=1 OUT="$RES/$name" "$@" bash "$SERIES"
}
fly() {
  if [ "${1:-}" = wait ]; then
    wait_gpu; speed; [ $bad = 0 ] || { echo "STOPPED $(date '+%d.%m %H:%M'): nothing flown"; return; }
  fi
  part stage2c_A_sweep   SEARCH=sweep  GUARD_CONFIRM=1 VLM_WHEN=always
  part stage2c_A_active  SEARCH=active GUARD_CONFIRM=1 VLM_WHEN=always
  part stage2c_B_sweep   SEARCH=sweep  GUARD_CONFIRM=2 VLM_WHEN=search
  part stage2c_B_active  SEARCH=active GUARD_CONFIRM=2 VLM_WHEN=search
  part stage2c_C_absent  SEARCH=sweep  GUARD_CONFIRM=2 VLM_WHEN=search RUNS=3 MAX_TIME=180 TARGETS="the yellow ball;the chair"
  pack; echo; echo "ALL DONE $(date '+%d.%m %H:%M')"
}
status() {
  local n; n=$(ls "$RES"/stage2c_*/nd_*.jsonl 2>/dev/null | wc -l)
  echo "$n of 132 runs"; grep -E '^(########|ALL DONE|WAITING|GPU free|STOPPED)' "$LOG" 2>/dev/null | tail -2
  gpu_free; echo "graphics card: $GPU_TEXT"
  screen -ls 2>/dev/null | grep -q stage2c && echo "still active" || echo "not running"
}
pack() {
  ( cd "$RES" && tar czf "$HOME/stage2c.tgz" --exclude=frames --exclude=px4 stage2c_* stage2c.log 2>/dev/null )
  ls -lh "$HOME/stage2c.tgz" | awk '{print "packed: " $NF " (" $5 ")"}'
}
mkdir -p "$RES"
case "${1:-}" in
  check) check; [ $bad = 0 ] && { [ $busy = 0 ] && echo "READY" || echo "READY, but the graphics card is in use"; } || { echo "NOT READY: do what the MISSING lines say, then again"; exit 1; } ;;
  start)
    if screen -ls 2>/dev/null | grep -q stage2c; then echo "already running"; status; exit 0; fi
    check; [ $bad = 0 ] || { echo "NOT STARTED: do what the MISSING lines say, then the same command again"; exit 1; }
    screen -dmS stage2c bash -c "bash '$HERE/stage2c.sh' _fly $([ $busy = 1 ] && echo wait) 2>&1 | tee -a '$LOG'"
    sleep 1; echo
    if [ $busy = 1 ]; then echo "WAITING in the background: it starts by itself once the graphics card has been free for 10 minutes."
    else echo "STARTED in the background."; fi
    echo "Please do not use the graphics card for anything else while it flies. This window may be closed; the computer must stay on and in Ubuntu."
    echo "How far:  bash neurodrone/sim/stage2c.sh status" ;;
  _fly) fly "${2:-}" ;;
  status) status ;;
  pack) pack ;;
  *) sed -n '2,17p' "$0"; exit 2 ;;
esac
