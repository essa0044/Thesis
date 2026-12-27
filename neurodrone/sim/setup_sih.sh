#!/usr/bin/env bash
# Everything for the flights in PX4's own simulator (no Gazebo, no graphics card), from nothing: on a fresh Ubuntu 22.04/24.04, also in a new cloud workspace of Claude.
#
#   bash sim/setup_sih.sh                       # about 20 min on two processor cores, 3 GB; again: seconds
#   bash sim/run_flight_tests.sh                # then fly (ONLY="mission/none/free" N=1 for a first try)
#
# PX4 v1.17.0 in PX4_DIR (~/px4-sih) with sim/sih_noise.patch (the noise of the motion sensors can be set, and every flight has its own) and our airframe; Python tools in VENV (~/nd-venv).
# Needs only GitHub, Ubuntu's packages and PyPI.
set -euo pipefail
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PX4_DIR="${PX4_DIR:-$HOME/px4-sih}"; VENV="${VENV:-$HOME/nd-venv}"; B="$PX4_DIR/build/px4_sitl_default"
S=""; [ "$(id -u)" = 0 ] || S=sudo
export DEBIAN_FRONTEND=noninteractive
echo "== 1. packages"
if ! command -v cmake >/dev/null || ! command -v ninja >/dev/null || ! python3 -c "import em, jinja2, yaml, jsonschema, kconfiglib, toml, packaging, venv" 2>/dev/null || [ ! -d /usr/include/eigen3 ]; then
  $S apt-get update -qq
  $S apt-get install -y -qq git cmake ninja-build g++ ccache libeigen3-dev libxml2-utils python3-venv python3-pip python3-empy python3-jinja2 python3-yaml python3-numpy python3-serial \
    python3-toml python3-jsonschema python3-kconfiglib python3-packaging >/dev/null
fi
echo "== 2. PX4 v1.17.0 in $PX4_DIR"
[ -d "$PX4_DIR/.git" ] || git clone -q --depth 1 --branch v1.17.0 https://github.com/PX4/PX4-Autopilot.git "$PX4_DIR"
cd "$PX4_DIR"
if [ ! -x "$B/bin/px4" ]; then
  # `git clone --recursive` fails on a board submodule and leaves the others empty: every submodule by itself, without those that the simulator does not use
  git submodule init >/dev/null 2>&1 || true
  git submodule status | awk '{print $2}' | grep -vE 'nuttx|NuttX|boards/|Tools/simulation|vertiq|cyphal|test/|fuzz' | while read -r p; do
    [ -n "$(ls -A "$p" 2>/dev/null | grep -v '^\.git$')" ] && continue
    sha=$(git ls-tree HEAD "$p" | awk '{print $3}')
    git submodule update --init --depth 1 -- "$p" >/dev/null 2>&1 || true
    [ -n "$(ls -A "$p" 2>/dev/null | grep -v '^\.git$')" ] || ( cd "$p" && git fetch -q --depth 1 origin "$sha" && git checkout -q -f "$sha" )
  done
  ( cd src/modules/mavlink/mavlink && git submodule update --init --depth 1 >/dev/null 2>&1 )
fi
grep -q ND_SIH_SEED src/modules/simulation/sensor_baro_sim/SensorBaroSim.cpp || git apply "$KIT/sim/sih_noise.patch"
echo "== 3. build (the first time 10-20 min; log: $PX4_DIR/build.log)"
# DONT_RUN: make would otherwise start the simulator. A clean PATH: other tools in it (conda, Windows) confuse PX4's build
env -i HOME="$HOME" PATH=/usr/bin:/bin:/usr/sbin:/sbin DONT_RUN=1 make px4_sitl_default >"$PX4_DIR/build.log" 2>&1 </dev/null || { tail -30 "$PX4_DIR/build.log"; exit 1; }
cp "$KIT/sim/airframes/10099_sihsim_ndvio" "$B/etc/init.d-posix/airframes/"
echo "== 4. Python tools in $VENV"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install -q "mavsdk<4" pymavlink numpy pillow scipy matplotlib pyulog pyyaml pytest
echo "READY: PX4 $(git describe --tags --always). A first flight (about 2 min):"
echo "  cd $KIT && ONLY=mission/none/free N=1 JOBS=1 OUT=/tmp/first PX4_DIR=$PX4_DIR VENV=$VENV bash sim/run_flight_tests.sh"
