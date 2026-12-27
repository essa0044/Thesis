#!/usr/bin/env bash
# The real drone's flight program in PX4's own simulator, with failures on purpose (scripts/sim_flight_tests.py). No Gazebo, no GPU.
#
#   bash sim/run_flight_tests.sh                     # all flights, about 80 min with JOBS=2 on two processor cores
#   JOBS=4 OUT=results/sim_flight_program bash sim/run_flight_tests.sh
#   ONLY="hover/none/free mission/kill@fly/free" N=3 bash sim/run_flight_tests.sh      # some cases, 3 flights each
#   FIRST=10 ...                                     # a second series beside the first one: simulators 11, 12, ... instead of 1, 2, ...
# Broken off? The same line again: flights that are in OUT already are not flown again.
#
# Needs what sim/run_vio_gaps.sh needs (PX4 v1.17.0 in PX4_DIR with the airframe 10099 and the noise patch: run that script's first lines
# or the whole script once) and in the venv: mavsdk<4, pymavlink, numpy, pillow.
set -u
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4_DIR="${PX4_DIR:-$HOME/px4-sih}"; VENV="${VENV:-$HOME/nd-venv}"; OUT="${OUT:-$KIT/results/sim_flight_program}"; JOBS="${JOBS:-2}"
B="$PX4_DIR/build/px4_sitl_default"
[ -x "$B/bin/px4" ] || { echo "PX4 is not built: bash sim/run_sih.sh"; exit 1; }
cp "$KIT/sim/airframes/10099_sihsim_ndvio" "$B/etc/init.d-posix/airframes/"
mkdir -p "$OUT"; cd "$KIT"
LIST="$(mktemp)"
add() { local n=$1; shift; for c in "$@"; do for s in $(seq 1 "$n"); do echo "$c $s ${NOISE:-0.1}" >> "$LIST"; done; done; }
if [ -n "${ONLY:-}" ]; then add "${N:-1}" $ONLY; else
  # nothing fails
  add 10 mission/none/pole
  add 3 mission/none/free mission/none/behind hover/none/free
  add 2 hoverlow/none/free hovervlm/none/free hovertwice/none/free square/none/free line/none/wall lineavoid/none/poleonly
  add 1 hoverlong/none/free
  # what it looks for is not there; and the same with the VIO lost for a moment during the search
  add 5 mission/none/notthere
  add 2 mission/lost0.8@search/notthere
  # the VIO is disturbed and comes back
  add 2 mission/pause0.4@fly/free mission/pause0.8@fly/free mission/lost0.8@fly/free mission/jump1@fly/free mission/jumpup0.5@search/free mission/tracking1.5@fly/free
  add 1 mission/jump1@search/free mission/jumpup0.5@fly/free mission/pause0.8@takeoff/free
  # the VIO's own coordinates: started on a table 0.75 m high, or tilted by 8 deg; after a loss without the way and the turn in between, or begun again at zero;
  # and a GPS that has a fix
  add 1 mission/table/free mission/newframe0.8@fly/free
  add 2 hoverlow/table/free hoverlow/tilted/free hoverlow/gps/free mission/lost0.8@turning/behind
  add 3 mission/newframe0.8@away/behind
  # something fails on the way up, about 0.6 m high (takeoff: ordered, but still on the ground)
  add 1 mission/pause0.4@climb/free
  add 2 mission/pause0.8@climb/free mission/jump1@climb/free mission/gone@climb/free mission/kill@climb/free mission/jetson@climb/free
  # the VIO is gone for good
  add 3 mission/gone@fly/free
  add 2 mission/gone@search/free mission/gone@takeoff/free mission/gone@landing/free mission/camera@fly/free
  # the depth camera
  add 2 mission/depthstop@fly/free mission/depthfreeze@fly/free mission/depthblank@fly/free
  # a program hangs or dies
  add 3 mission/kill@fly/free mission/hang@fly/free mission/jetson@fly/free
  add 2 mission/linkkill@fly/free mission/cable@fly/free
  add 1 mission/kill@search/free mission/kill@takeoff/free mission/vlmhang@search/free mission/ctrlc@fly/free
  # the person and his radio
  add 2 mission/hold@fly/free mission/radio@search/behind mission/estop@fly/free line/fence/free
  # on the bench, propellers off
  add 1 bench/none/free bench/gone@bench/free bench/kill@bench/free bench/hang@bench/free bench/linkkill@bench/free bench/jetson@bench/free bench/radio@bench/free bench/cable@bench/free
  # more noise of the motion sensors: three times, ten times as much (that is the simulator's own, very strong)
  NOISE=0.3 add 10 mission/none/pole
  NOISE=0.3 add 3 hover/none/free
  NOISE=1.0 add 10 mission/none/pole
  NOISE=1.0 add 3 hover/none/free mission/none/free mission/gone@fly/free mission/kill@fly/free
  NOISE=1.0 add 2 hoverlow/none/free mission/lost0.8@fly/free
fi
echo "$(wc -l < "$LIST") flights, $JOBS at a time -> $OUT"
i=0; for j in $(seq 1 "$JOBS"); do
  ( awk -v n="$JOBS" -v k="$j" 'NR % n == k % n' "$LIST" | while read -r c s noise; do
      name="$(tr '/@' '__' <<< "$c")"; case "$noise" in 0.1) ;; 1.0) name="${name}_noisy" ;; *) name="${name}_noise$noise" ;; esac
      [ -f "$OUT/${name}_$s/result.json" ] && continue
      "$VENV/bin/python" scripts/sim_flight_tests.py --cases "$c" --seeds "$s" --imu-noise "$noise" --px4 "$PX4_DIR" --out "$OUT" --instance "$((j + ${FIRST:-0}))" ${EXTRA:-} 2>>"$OUT/errors.txt" | tee -a "$OUT/progress.txt" | cut -c1-300 < /dev/stdin
    done ) < /dev/null &
done; wait
rm -f "$LIST"
echo "ALL DONE"
