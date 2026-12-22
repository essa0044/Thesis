#!/usr/bin/env bash
# The visual odometry goes first (design rule, 22 Dec 2026). [JETSON, on the host]
#   bash jetson/vio/nd_priority.sh on      give the VLM (Ollama) what is left of the processor and the memory
#   bash jetson/vio/nd_priority.sh off     back to normal
#   bash jetson/vio/nd_priority.sh show    what is set now (changes nothing)
# on: Ollama may only use 2 of the 6 CPU cores (4 and 5) at the lowest priority; cores 0-3 stay free for the camera,
# the VIO, MAVROS and the flight program. If the memory runs out, Linux ends Ollama first, never the VIO.
# The GPU is NOT covered here: a Jetson has no priority setting for it. That part of the rule is kept by the program that
# calls the VLM (neurodrone/neurodrone/vio_gate.py): no call while the VIO is weak, and a running call is cut off.
set -euo pipefail
F=/etc/systemd/system/ollama.service.d/nd-priority.conf
show() {
  if [ -f "$F" ]; then echo "priority rule: ON"; else echo "priority rule: OFF"; fi
  for p in $(pgrep -f ollama || true); do
    [ -r "/proc/$p/oom_score_adj" ] || continue
    echo "  pid $p ($(cat /proc/$p/comm 2>/dev/null)): cores $(taskset -cp "$p" 2>/dev/null | sed 's/.*: //'), nice $(ps -o ni= -p "$p" | tr -d ' '), ends first if memory is short: $(cat /proc/$p/oom_score_adj)"
  done
}
case "${1:-}" in
  on)
    [ "$(nproc --all)" -ge 6 ] || { echo "expected the Orin Nano's 6 cores, found $(nproc --all): not changing anything"; exit 1; }
    sudo mkdir -p "$(dirname "$F")"
    printf '%s\n' '[Service]' 'CPUAffinity=4 5' 'Nice=15' 'IOSchedulingClass=idle' 'OOMScoreAdjust=800' \
      'Environment="LLAMA_ARG_THREADS=2"' | sudo tee "$F" >/dev/null
    sudo systemctl daemon-reload && sudo systemctl restart ollama && sleep 3; show ;;
  off) sudo rm -f "$F"; sudo systemctl daemon-reload && sudo systemctl restart ollama && sleep 3; show ;;
  show) show ;;
  *) sed -n '2,11p' "$0"; exit 2 ;;
esac
