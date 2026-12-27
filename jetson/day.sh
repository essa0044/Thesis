#!/usr/bin/env bash
# The first command of every day with the Jetson: makes it ready and says what is missing. [JETSON]
#   bash jetson/day.sh           # asks for the sudo password; restarts Ollama, so not while a test runs
#   bash jetson/day.sh --look    # only looks, changes nothing
# It sets the clocks to full speed, empties the file cache (it can block the GPU's memory) and gives the VIO priority over the VLM. All three are lost at every restart, except the priority.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; REPO="$(dirname "$HERE")"
ROOT="${ND_ROOT:-}"   # tests
SSD="${ND_SSD:-/ssd}"
MODEL="${ND_MODEL:-qwen3-vl:4b-instruct}"
LOOK=0; [[ "${1:-}" == --look ]] && LOOK=1
N=0
ok() { printf '  ok    %-14s %s\n' "$1" "$2"; }
no() { printf '  NO    %-14s %s\n' "$1" "$2"; N=$((N + 1)); }
hm() { printf '  note  %-14s %s\n' "$1" "$2"; }

if [[ $LOOK == 0 ]]; then
  if pgrep -f 'fly_mission.py|vio_load_test.py|lab_series.py|record_replay.py' >/dev/null; then
    echo "A test is running (pgrep -af fly_mission). End it first, or only look: bash jetson/day.sh --look"; exit 1; fi
  sudo -v || exit 1
  sudo jetson_clocks && sync && echo 3 | sudo tee "$ROOT/proc/sys/vm/drop_caches" >/dev/null
  bash "$HERE/vio/nd_priority.sh" on >/dev/null || no "priority" "bash jetson/vio/nd_priority.sh on   says why it does not work"
fi

echo "== The Jetson"
[[ "$(date +%Y)" -ge 2026 ]] && ok "clock" "$(date '+%d %b %Y %H:%M')" || no "clock" "it says $(date '+%d %b %Y'): it has no battery. Connect the internet, or: sudo date -s '2027-01-08 10:00'"
if git -C "$REPO" fetch -q origin 2>/dev/null; then
  B=$(git -C "$REPO" rev-list --count HEAD..origin/main 2>/dev/null || echo 0)
  [[ "$B" == 0 ]] && ok "program" "newest version ($(git -C "$REPO" log -1 --format='%h, %cd' --date=short))" || no "program" "$B changes on GitHub are missing here: cd $REPO && git pull"
else hm "program" "version $(git -C "$REPO" log -1 --format='%h, %cd' --date=short 2>/dev/null); no internet, so nobody knows whether it is the newest"; fi
C=$(git -C "$REPO" status --porcelain --untracked-files=no 2>/dev/null | wc -l)
[[ "$C" == 0 ]] || no "program" "$C files were changed on the Jetson itself: git -C $REPO status"
case "$(nvpmodel -q 2>/dev/null | head -1)" in *MAXN_SUPER*) ok "power mode" "MAXN SUPER" ;; *) no "power mode" "not MAXN SUPER: bash jetson/setup_vio.sh" ;; esac
[[ "$(systemctl get-default 2>/dev/null)" == graphical.target ]] && no "desktop" "it takes 1 GB: sudo systemctl set-default multi-user.target && sudo reboot" || ok "desktop" "off"
swapon --noheadings --show=NAME 2>/dev/null | grep -q swapfile && ok "swap" "on the SSD" || hm "swap" "no swap file on the SSD (jetson/README.md, section 0, step 7)"
G=$(df --output=avail -BG "$SSD" 2>/dev/null | tail -1 | tr -dc 0-9); [[ "${G:-0}" -ge 20 ]] && ok "disk" "$G GB free on $SSD" || no "disk" "only ${G:-0} GB free on $SSD"
F=$(awk '/MemAvailable/{print int($2/1024)}' "$ROOT/proc/meminfo"); ok "memory" "$F MB free now"
P=$(pgrep -af 'fly_mission.py|px4_link' | grep -v pgrep | head -3); [[ -z "$P" ]] && ok "leftovers" "no old flight program" || no "leftovers" "still there: $P    End it: pkill -9 -f fly_mission; pkill -9 -f px4_link"

echo "== VLM"
V=$(curl -s -m 5 http://127.0.0.1:11434/api/tags 2>/dev/null)
if [[ -z "$V" ]]; then no "Ollama" "no answer: sudo systemctl restart ollama, then journalctl -u ollama -n 30"
elif grep -q "\"$MODEL\"" <<<"$V"; then ok "Ollama" "$MODEL is there"; else no "Ollama" "$MODEL is missing: ollama pull $MODEL"; fi
systemctl show ollama -p Environment 2>/dev/null | grep -q LLAMA_ARG_CACHE_RAM=0 && ok "prompt cache" "off" || no "prompt cache" "on: it freezes the board after 15 answers. bash jetson/setup_tools.sh"
[[ -f "$ROOT/etc/systemd/system/ollama.service.d/nd-priority.conf" ]] && ok "priority" "the VIO goes first" || no "priority" "bash jetson/vio/nd_priority.sh on"

echo "== Camera and VIO"
S=""; for d in "$ROOT"/sys/bus/usb/devices/*/; do [[ "$(cat "$d/idVendor" 2>/dev/null)" == 8086 && "$(cat "$d/idProduct" 2>/dev/null)" == 0b3a ]] && S=$(cat "$d/speed"); done
if [[ -z "$S" ]]; then no "camera" "no RealSense D435i: plug it into a blue USB port"
elif [[ "$S" -ge 5000 ]]; then ok "camera" "D435i on USB 3"; else no "camera" "it runs as USB 2 ($S Mbit/s): other blue port, its own cable, plug it in quickly and all the way"; fi
docker image inspect isaac_ros_dev-aarch64 >/dev/null 2>&1 && ok "container" "image is there" || no "container" "no image: jetson/README.md, route 1, step D"
docker ps --format '{{.Names}}' 2>/dev/null | grep -q isaac_ros_dev && ok "VIO window" "the container runs" || hm "VIO window" "not started yet (window 1)"
grep -q CONFIG_SKIP_IMAGE_BUILD=1 ~/.isaac_ros_common-config 2>/dev/null && ok "offline" "the container starts without internet" || hm "offline" "the container needs the internet to start (once: bash jetson/vio/nd_save_container.sh while the VIO runs)"

echo "== Pixhawk and network"
ls "$ROOT"/dev/ttyACM* >/dev/null 2>&1 && ok "Pixhawk" "$(ls "$ROOT"/dev/ttyACM* | tr '\n' ' ')" || hm "Pixhawk" "not on USB (right for tests without the drone)"
hm "Wi-Fi" "$(nmcli radio wifi 2>/dev/null || echo '?'), $(nmcli -t -f NAME connection show --active 2>/dev/null | tr '\n' ' ')"
hm "address" "$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+\.' | grep -v '^172\.17\.' | sed "s/^/ssh $(id -un)@/" | paste -sd ' ' | sed 's/ ssh/   or   ssh/g')"
echo
if [[ $N == 0 ]]; then echo "READY. Next: jetson/README.md, the stage you want to do."; else echo "$N x NO: do what is written there, then run this again."; fi
exit $((N > 0))
