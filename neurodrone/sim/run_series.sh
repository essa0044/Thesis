#!/usr/bin/env bash
# Simulated test series: every target x every world x RUNS repetitions, each run in a fresh PX4 + Gazebo.
#
#   cd ~/Thesis/neurodrone && bash sim/run_series.sh                 # 3 targets x 2 worlds x 5 runs = 30 runs
#   RUNS=1 bash sim/run_series.sh                                    # quick check: 6 runs
#   HEADLESS=1 bash sim/run_series.sh                                # no Gazebo window (less GPU load)
#   SEARCH=active bash sim/run_series.sh                             # active-sensing search instead of the fixed sweep
#   OUT=results/series/20261115_0247_active SEARCH=active bash sim/run_series.sh   # resume: runs already done are skipped
#   TARGETS="the red box" WORLDS=nd_obstacles RUNS=3 bash sim/run_series.sh
#
# Needs: sim/setup_sim_ubuntu.sh done once (PX4 built, ~/nd-venv), Ollama reachable at OLLAMA (default
# 127.0.0.1:11434) with MODEL pulled. About 2-4 min per run. Writes OUT/<world>__<target>__<run>.jsonl, the PX4 output
# of every run, the VLM frames, and at the end OUT/summary.{csv,json} + the table (scripts/analyze_series.py).
# Stop with Ctrl+C: the current run is cleaned up and the table is made from the runs so far.
set -u
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
VENV="${VENV:-$HOME/nd-venv}"
OLLAMA="${OLLAMA:-http://127.0.0.1:11434}"
MODEL="${MODEL:-qwen3-vl:4b-instruct}"
RUNS="${RUNS:-5}"
WORLDS="${WORLDS:-nd_test nd_obstacles}"
TARGETS="${TARGETS:-the red box;the blue barrel;the green box}"
OUT="${OUT:-$KIT/results/series/$(date +%Y%m%d_%H%M)_${SEARCH:-sweep}}"
HEADLESS="${HEADLESS:-0}"
MAX_TIME="${MAX_TIME:-360}"   # s in OFFBOARD before giving up; a CPU-only VLM call takes ~55 s on the laptop
SEARCH_YAW="${SEARCH_YAW:-20}"  # deg/s turn rate of the turn-stop-look search while no goal is accepted
SEARCH="${SEARCH:-sweep}"       # sweep (fixed headings) or active (active sensing: the answers pick the next view)
NUM_CTX="${NUM_CTX:-2048}"      # same in the warm-up and every call, or Ollama reloads the model
NUM_GPU="${NUM_GPU:-}"          # model layers on the GPU (0 = CPU only); empty = Ollama decides
GPU_ARG=(); [ -n "$NUM_GPU" ] && GPU_ARG=(--num-gpu "$NUM_GPU")
GUARD_CONFIRM="${GUARD_CONFIRM:-2}"  # depth pictures in a row before the guard stops (1 = as in the series of 15 Nov and 7 Dec)
VLM_WHEN="${VLM_WHEN:-always}"       # always, or search: no VLM call once the goal is confirmed (as in the first flights)
LOOKS="${LOOKS:-0}"                  # 2 = looked in every direction (once around) without seeing the object: not found, land; 0 = until MAX_TIME
# Gazebo's renderer under WSL: force Mesa's d3d12 driver on a named GPU. Without this, Mesa fell back to llvmpipe (CPU)
# after a Windows update (15 Nov) and the depth pictures came 5-6 s late. GZ_GPU=NVIDIA (default), Intel, or none.
GZ_GPU="${GZ_GPU:-NVIDIA}"
if [ "$GZ_GPU" != none ] && [ -e /dev/dxg ]; then
  export GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME="$GZ_GPU"
fi
# Gazebo renders the 1920 x 1080 RGB camera at RGB_HZ instead of the model's 30 Hz: the VLM needs one picture every
# few seconds, and 30 pictures of 6 MB a second made the depth and clock messages reach the guard seconds late (15 Nov).
RGB_HZ="${RGB_HZ:-2}"
OAK="$PX4_DIR/Tools/simulation/gz/models/OakD-Lite/model.sdf"
if [ -f "$OAK" ]; then
  [ -f "$OAK.orig" ] || cp "$OAK" "$OAK.orig"
  python3 - "$OAK.orig" "$OAK" "$RGB_HZ" <<'PY'
import re, sys
src, dst, hz = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(src).read()
i = s.index('<sensor name="IMX214"'); j = s.index('</sensor>', i)
blk = re.sub(r"<update_rate>[^<]*</update_rate>", f"<update_rate>{hz}</update_rate>", s[i:j], count=1)
open(dst, "w").write(s[:i] + blk + s[j:])
PY
fi
# No ground station (QGroundControl) runs during a series: PX4's data-link-loss failsafe then keeps the preflight check
# "No connection to the GCS" failing, PX4 never says "Ready for takeoff" and the run never starts (lab workstation,
# 7 Dec 2026; on the laptop QGroundControl was open). NAV_DLL_ACT=0 switches that failsafe off; the mission's own
# MAVSDK link and PX4's offboard-loss failsafe are unchanged. It has to be set AFTER the start-up scripts: the x500
# airframe (4001_gz_x500) does `param set-default NAV_DLL_ACT 2`, which overrides a PX4_PARAM_NAV_DLL_ACT=0 set earlier
# (0 is PX4's built-in default, so that earlier set does not count as a change). So it is set with PX4's parameter client
# once the start-up script has finished. DLL_ACT= (empty) leaves PX4 as it is.
DLL_ACT="${DLL_ACT-0}"
VLM_MAX_MEDIAN="${VLM_MAX_MEDIAN:-120}"  # flag (TOO SLOW) if the first-run VLM check takes longer than this (s)

mkdir -p "$OUT/px4" "$OUT/frames"
cp "$KIT"/sim/worlds/nd_*.sdf "$PX4_DIR/Tools/simulation/gz/worlds/"
curl -s --max-time 5 "$OLLAMA/api/version" >/dev/null || { echo "no Ollama at $OLLAMA"; exit 1; }
{
  echo "date: $(date -Is)"; echo "neurodrone commit: $(git -C "$KIT" rev-parse HEAD 2>/dev/null)"
  echo "px4: $(git -C "$PX4_DIR" describe --tags --always)"; echo "gazebo: $(gz sim --versions 2>/dev/null | sort -V | tail -1) (newest installed; PX4 uses it)"; echo "NAV_DLL_ACT set after start-up: ${DLL_ACT:-(not changed)}"
  echo "ollama: $(curl -s "$OLLAMA/api/version")"; echo "model: $MODEL"
  echo "runs: $RUNS  worlds: $WORLDS  targets: $TARGETS  max_time: $MAX_TIME  search: $SEARCH  num_gpu: ${NUM_GPU:-auto}  search_yaw: $SEARCH_YAW  headless: $HEADLESS  guard_confirm: $GUARD_CONFIRM  vlm_when: $VLM_WHEN  looks: $LOOKS"
  command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
  echo "gazebo renderer: $(glxinfo -B 2>/dev/null | grep -E 'OpenGL renderer string' | cut -d: -f2-) (GZ_GPU=$GZ_GPU)"
  echo "rgb camera: $(grep -A16 'sensor name="IMX214"' "$OAK" 2>/dev/null | grep -o '<update_rate>[^<]*' | head -1 | cut -d'>' -f2) Hz (RGB_HZ=$RGB_HZ)"
} >> "$OUT/run_info.txt"   # appended: a resumed series (same OUT) keeps the earlier info
cat "$OUT/run_info.txt"

cleanup() {
  pkill -f "sleep infinity" 2>/dev/null; pkill -f "px4_sitl_default/bin/px4" 2>/dev/null
  pkill -f "gz sim" 2>/dev/null; pkill -f "sim_mission.py" 2>/dev/null; sleep 3
  pkill -9 -f "gz sim" 2>/dev/null; pkill -9 -f "px4_sitl_default/bin/px4" 2>/dev/null; true
}
summary() {
  "$VENV/bin/python" "$KIT/scripts/analyze_series.py" "$OUT"/*.jsonl --worlds "$KIT/sim/worlds" --out "$OUT/summary" \
    | tee "$OUT/summary.md"
}
trap 'echo; echo "interrupted"; cleanup; summary; exit 130' INT TERM

# The VLM is (re)loaded AFTER Gazebo is up. Loaded before Gazebo (14 Nov), Ollama took about half of the laptop's 4 GB
# GPU memory, Gazebo then needed its share too, and no VLM call finished within 180 s while the simulation ran.
# Loaded while Gazebo runs, Ollama only takes what is free. Every run checks the VLM speed (vlm/<run>.txt); if a run's
# check is slower than VLM_MAX_MEDIAN, the model is reloaded once more. Unload it now so it is not in Gazebo's way.
cleanup
curl -s "$OLLAMA/api/generate" -d "{\"model\": \"$MODEL\", \"keep_alive\": 0}" >/dev/null
mkdir -p "$OUT/vlm"
# copy of the results in the Windows Downloads folder after every run (for reading them from Windows)
MIRROR="${MIRROR:-}"
if [ -z "$MIRROR" ]; then
  for c in "$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')" 2>/dev/null)" \
           "/mnt/c/Users/${USER:-$(whoami)}"; do
    if [ -n "$c" ] && [ -d "$c/Downloads" ]; then MIRROR="$c/Downloads/series_auto"; break; fi
  done
fi
echo "results are copied to: ${MIRROR:-(nowhere: no Windows Downloads folder found)}" | tee -a "$OUT/run_info.txt"
mirror() { [ -n "$MIRROR" ] && mkdir -p "$MIRROR" && cp -r "$OUT" "$MIRROR/" 2>/dev/null; true; }
vlm_check() {  # $1 = run name, $2.. = extra args
  local f="$OUT/vlm/$1.txt"; shift
  ( cd "$KIT" && "$VENV/bin/python" scripts/vlm_warmup.py --ollama "$OLLAMA" --model "$MODEL" --num-ctx "$NUM_CTX" \
      --max-median "$VLM_MAX_MEDIAN" "${GPU_ARG[@]}" "$@" ) >> "$f" 2>&1
}
loaded=0
mirror  # visible in Windows right away

IFS=';' read -r -a TLIST <<< "$TARGETS"
n=0; total=$(( RUNS * $(wc -w <<< "$WORLDS") * ${#TLIST[@]} ))
for i in $(seq 1 "$RUNS"); do
  for w in $WORLDS; do
    for t in "${TLIST[@]}"; do
      n=$((n + 1)); slug=$(echo "$t" | sed 's/^the //; s/ /_/g'); name="${w}__${slug}__${i}"
      if [ -f "$OUT/$name.jsonl" ] && grep -q '"kind": "offboard"' "$OUT/$name.jsonl"; then
        echo "=== run $n/$total: $name already done (resume)"; continue
      fi
      echo; echo "=== run $n/$total: $name   $(date +%H:%M:%S)"
      for attempt in 1 2; do  # a run that never reaches OFFBOARD (PX4 takeoff/arming failed) is a simulator error: once more
        cleanup
        ( cd "$PX4_DIR" && sleep infinity | env PX4_GZ_WORLD="$w" HEADLESS="$([ "$HEADLESS" = 1 ] && echo 1)" \
            make px4_sitl gz_x500_depth ) > "$OUT/px4/$name.log" 2>&1 &
        ok=0; dll_done=0
        for _ in $(seq 1 120); do
          grep -q "Ready for takeoff" "$OUT/px4/$name.log" 2>/dev/null && { ok=1; break; }
          if [ $dll_done = 0 ] && [ -n "$DLL_ACT" ] && grep -q "Startup script returned successfully" "$OUT/px4/$name.log" 2>/dev/null; then
            ( cd "$PX4_DIR/build/px4_sitl_default" && ./bin/px4-param set NAV_DLL_ACT "$DLL_ACT" ) >> "$OUT/px4/$name.log" 2>&1
            dll_done=1
          fi
          sleep 1
        done
        if [ $ok = 0 ]; then echo "PX4 not ready after 120 s (see $OUT/px4/$name.log)"; continue; fi
        sleep 5  # let the estimator settle
        if [ $loaded = 0 ]; then  # first run: (re)load the VLM now that Gazebo holds its share of the GPU, and time it
          vlm_check "$name" --calls 1
          loaded=1
          echo "VLM check: $(grep -E '^(on the GPU|median|TOO SLOW)' "$OUT/vlm/$name.txt" | tr '\n' ' ')"
        fi
        mirror
        ( cd "$KIT" && timeout $(( MAX_TIME + 120 )) "$VENV/bin/python" scripts/sim_mission.py --instruction "$t" \
            --ollama "$OLLAMA" --model "$MODEL" --max-time "$MAX_TIME" --search-yaw "$SEARCH_YAW" --search "$SEARCH" \
            --num-ctx "$NUM_CTX" "${GPU_ARG[@]}" --guard-confirm "$GUARD_CONFIRM" --vlm-when "$VLM_WHEN" --looks "$LOOKS" --log "$OUT/$name.jsonl" --save-frames "$OUT/frames/$name" ) 2>&1 \
          | grep -v -E "FutureWarning|mavsdk-grpc|To carry on|To freeze|To migrate|_bootstrap" | tail -4
        sleep 8  # landing
        grep -q '"kind": "offboard"' "$OUT/$name.jsonl" 2>/dev/null && break
        echo "simulator error (no OFFBOARD) - attempt $attempt"
        [ -f "$OUT/$name.jsonl" ] && mv "$OUT/$name.jsonl" "$OUT/px4/$name.simerror$attempt.log"
      done
      summary >/dev/null 2>&1; mirror
    done
  done
done
cleanup
echo; echo "=== all runs done: $OUT"
summary
mirror
