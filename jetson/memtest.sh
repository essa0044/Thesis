#!/usr/bin/env bash
# What grows in memory while the VLM answers? (Stage 1 froze the Jetson on 4 Dec 2026: ~150 MB more per answer.)
#
#   bash jetson/memtest.sh            # 6 answers (stage-1 latency phase) while memory is logged every 3 s
#   bash jetson/memtest.sh 6 same     # the same picture every time (does it depend on NEW pictures?)
#
# Logs, every 3 s: available memory, swap, and the three largest processes (resident memory). On the Jetson the GPU
# shares the RAM, so memory the GPU driver holds for a program may not show in its resident size - compare the total.
# SAFETY STOP: if available memory falls below 800 MB the answers are stopped and the model unloaded.
# At the end the model is unloaded: if the memory comes back then, Ollama was holding it.
set -u
N="${1:-6}"; MODE="${2:-new}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ND_VENV:-$HOME/nd_venv}/bin/python"
OUT="$HOME/nd_results/memtest_$(date +%H%M)"; LOG="$OUT/mem.log"; mkdir -p "$OUT"
MODEL="${ND_MODEL:-qwen3-vl:4b-instruct}"

mem() {
  local avail swap procs
  avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  swap=$(free -m | awk '/Swap/{print $3}')
  procs=$(ps -eo rss=,args= --sort=-rss | head -3 | awk '{printf "%s %d MB; ", substr($2,1,30), $1/1024}')
  echo "$(date +%T)  available ${avail} MB  swap ${swap} MB  | $procs" | tee -a "$LOG"
  AVAIL=$avail
}

echo "== before (model loaded?)" | tee -a "$LOG"; mem
EXTRA=()
if [[ "$MODE" == same ]]; then
  mkdir -p "$OUT/pic" && "$PY" -c "
import sys; sys.path.insert(0, '$REPO/neurodrone/scripts'); sys.path.insert(0, '$REPO/neurodrone')
from PIL import Image; import jetson_vlm_bench as jb
Image.fromarray(jb.synthetic_picture(1)).save('$OUT/pic/one.png')"
  EXTRA=(--images "$OUT/pic" --repeat-picture)   # one file, sent unchanged every call
fi
"$PY" "$REPO/neurodrone/scripts/jetson_vlm_bench.py" latency --calls "$N" --out "$OUT" "${EXTRA[@]}" > "$OUT/bench.log" 2>&1 &
BENCH=$!
echo "== $N answers ($MODE pictures), bench pid $BENCH" | tee -a "$LOG"
while kill -0 "$BENCH" 2>/dev/null; do
  mem
  if (( AVAIL < 800 )); then
    echo "SAFETY STOP: less than 800 MB available - answers stopped" | tee -a "$LOG"
    kill "$BENCH"; break
  fi
  sleep 3
done
echo "== after the answers" | tee -a "$LOG"; mem
curl -s http://127.0.0.1:11434/api/generate -d "{\"model\": \"$MODEL\", \"keep_alive\": 0}" >/dev/null
sleep 6
echo "== after unloading the model (memory back = Ollama held it)" | tee -a "$LOG"; mem
echo "== answers:"; grep -E "call|answers" "$OUT/bench.log" | tail -8
echo "== Ollama's own log (last lines):"
journalctl -u ollama --since "-10 min" --no-pager 2>/dev/null | grep -iE "memory|cache|alloc|error|oom|offload" | tail -12
echo "log: $LOG"
