#!/usr/bin/env bash
# How well does the drone cope with late, missing or lost visual odometry? PX4's own simulator, no Gazebo, no GPU.
#
#   bash sim/run_vio_gaps.sh                        # all flights (about 45 min with JOBS=4)
#   JOBS=2 OUT=results/sim_vio_gaps bash sim/run_vio_gaps.sh
#
# Needs PX4 v1.17.0 built in PX4_DIR (sim/run_sih.sh builds it) and the venv of run_sih.sh with `pymavlink` added.
# Installs the VIO-only airframe (sim/airframes/) and rebuilds the simulator once with sim/sih_noise.patch, which only makes the
# strength and the seed of its motion sensor noise adjustable. One flight = scripts/sim_vio_gaps.py; the table and figure come from
# scripts/analyze_vio_gaps.py.
set -u
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4_DIR="${PX4_DIR:-$HOME/px4-sih}"; VENV="${VENV:-$HOME/nd-venv}"; OUT="${OUT:-$KIT/results/sim_vio_gaps}"; JOBS="${JOBS:-4}"
B="$PX4_DIR/build/px4_sitl_default"
[ -x "$B/bin/px4" ] || { echo "PX4 is not built: bash sim/run_sih.sh"; exit 1; }
cp "$KIT/sim/airframes/10099_sihsim_ndvio" "$B/etc/init.d-posix/airframes/"
if ! grep -q ND_SIH_SEED "$PX4_DIR/src/modules/simulation/sensor_baro_sim/SensorBaroSim.cpp"; then
  ( cd "$PX4_DIR" && git checkout -- src/modules/simulation/simulator_sih/sih.cpp src/modules/simulation/sensor_baro_sim/SensorBaroSim.cpp && git apply "$KIT/sim/sih_noise.patch" && ninja -C build/px4_sitl_default bin/px4 | tail -1 ) || exit 1
fi
mkdir -p "$OUT"; cd "$KIT"
LIST="$(mktemp)"
add() { echo "$*" >> "$LIST"; }   # name, then the options
FS="--profile failsafe --baro"                               # the settings of the real drone (px4_params.py)
FS1="$FS --param EKF2_NOAID_TOUT=1000000"                  # the first try: blind limit 1 s, landed after a pause of 0.5 s already
for noise in 1.0 0.1; do n=$([ $noise = 1.0 ] && echo rough || echo calm); N="--imu-noise $noise"
  for s in 1 2 3; do
    add "hover_late_vel_${n}_$s --case hover_late --hold vel $N --seed $s"
    # something stops for good: PX4's defaults, single changes, the real drone's settings
    add "end_${n}_$s --case end $N --seed $s"
    add "end_baro_${n}_$s --case end --baro $N --seed $s"
    add "default_dies_${n}_$s --case end --fail vio+program $N --seed $s"
    add "land_nobaro_${n}_$s --case end --param COM_OBL_RC_ACT=4 $N --seed $s"
    add "land_baro_${n}_$s --case end --baro --param COM_OBL_RC_ACT=4 $N --seed $s"
  done
  for s in 1 2; do
    add "hover_late_pos_${n}_$s --case hover_late --hold pos $N --seed $s"
    add "hover_lost_pos_${n}_$s --case hover_lost --hold pos $N --seed $s"
    add "fly_late_${n}_$s --case fly_late --gaps 0.2 0.5 1 2 3 --repeats 1 $N --seed $s"
    add "pause_safe_${n}_$s --case hover_late $FS1 --gaps 0.5 0.8 --repeats 2 $N --seed $s"
    add "pause2_${n}_$s --case hover_late $FS --gaps 0.5 0.8 1.0 1.3 1.6 --repeats 1 $N --seed $s"
  done
  for s in $([ $noise = 1.0 ] && echo 1 2 3 || echo 1); do
    add "vio2_${n}_$s --case end --fail vio $FS $N --seed $s --watch 30"
    add "program2_${n}_$s --case end --fail vio --land-after 1.0 $FS $N --seed $s --watch 30"
    add "jetson2_${n}_$s --case end --fail jetson $FS $N --seed $s --watch 30"
    add "deadman_safe_${n}_$s --case end --fail program --deadman $FS $N --seed $s --watch 30"
  done
  add "jetson_default_${n}_1 --case end --fail jetson $N --seed 1"
  add "deadman_default_${n}_1 --case end --fail program --deadman $N --seed 1"
  add "nodeadman_safe_${n}_1 --case end --fail program $FS $N --seed 1 --watch 25"
  add "fence_safe_${n}_1 --case end --fail program $FS $N --seed 1 --watch 40 --param GF_ACTION=5 GF_MAX_HOR_DIST=4 GF_MAX_VER_DIST=2.5"
  add "jump_vel_${n}_1 --case jump --jump 1.0 --hold vel --repeats 2 $FS $N --seed 1"
  add "jump_pos_${n}_1 --case jump --jump 1.0 --hold pos --repeats 2 $FS $N --seed 1"
  add "delay_${n}_1 --case delay --levels 50 100 150 200 300 400 $N --seed 1"
  add "delay_known150_${n}_1 --case delay --levels 150 --param EKF2_EV_DELAY=150 --vio-delay-ms 150 $N --seed 1"
  add "rate_${n}_1 --case rate --levels 60 30 15 10 6 4 3 $N --seed 1"
done
add "killed_safe_rough_1 --case end --fail killed --deadman $FS --imu-noise 1.0 --seed 1 --watch 30"
for s in 1 2; do
  add "turn_nocam_calm_$s --case turn $FS --imu-noise 0.1 --seed $s"
  add "turn_untold_calm_$s --case turn $FS --cam 0.15 0 0 --imu-noise 0.1 --seed $s"
  add "turn_told_calm_$s --case turn $FS --cam 0.15 0 0 --param EKF2_EV_POS_X=0.15 --imu-noise 0.1 --seed $s"
done
add "origin370_calm_1 --case hover_late --gaps 0.5 --repeats 1 --origin-alt 370 --imu-noise 0.1 --seed 1"
echo "$(wc -l < "$LIST") flights, $JOBS at a time"
one() {  # slot, line
  set -- "$1" $2; local slot=$1 name=$2; shift 2
  [ -f "$OUT/$name.json" ] && { echo "$name: already done"; return; }
  # every flight has a noise of its own (the flights of 26 Dec 2026 all had PX4's: 1234)
  "$VENV/bin/python" scripts/sim_vio_gaps.py --name "$name" --noise-seed "$(( $(cksum <<< "$name" | cut -d' ' -f1) % 2147483647 ))" \
    --instance "$slot" --px4 "$PX4_DIR" --out "$OUT" "$@" 2>/dev/null | tail -n 1
}
export -f one; export OUT VENV PX4_DIR
# every slot takes the lines whose number belongs to it: two flights never share a PX4 instance
for slot in $(seq 0 $((JOBS - 1))); do
  ( awk -v j="$JOBS" -v s="$slot" 'NR % j == s' "$LIST" | while read -r line; do one "$slot" "$line" < /dev/null; done ) &
done
wait; rm -f "$LIST"; echo "ALL FLIGHTS DONE $(date +%T)"
