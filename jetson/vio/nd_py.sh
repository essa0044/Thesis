#!/usr/bin/env bash
# Run a neurodrone script INSIDE the Isaac ROS RealSense container (route 1 of jetson/README.md). Its librealsense is
# built with the RSUSB backend, so the D435i's IMU works there (the host's pip pyrealsense2 has no Motion Module).
#
#   (inside the container)  bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/imu_check.py --level --tilt-test
#                           bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/realsense_bench.py timing --vlm-load ...
#
# Nothing is installed: the container's python3, numpy and OpenCV are used, with the container's pyrealsense2.
# /ssd/Thesis and /ssd/nd_results are mounted at the same paths as on the host (~/.isaac_ros_dev-dockerargs, written by
# jetson/setup_vio.sh), and ~/nd_results is linked to /ssd/nd_results so results land on the SSD, not in the container
# (which is deleted when it exits). The host's Ollama is reachable at 127.0.0.1:11434 (the container uses the host
# network). Only one process can own the camera: stop any realsense2_camera node first.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ND="$(cd "$HERE/../../neurodrone" && pwd)"
if [[ ! -f /.dockerenv ]]; then
  echo "This runs inside the Isaac ROS container. On the Jetson: cd \$ISAAC_ROS_WS/src/isaac_ros_common &&"
  echo "./scripts/run_dev.sh -d \$ISAAC_ROS_WS   (see jetson/README.md, route 1)"; exit 2
fi
[[ $# -ge 1 ]] || { sed -n '2,13p' "$0"; exit 2; }
if [[ -d /ssd/nd_results && ! -e "$HOME/nd_results" ]]; then ln -s /ssd/nd_results "$HOME/nd_results"; fi
export PYTHONNOUSERSITE=1
# librealsense's make install can leave a folder named pyrealsense2 that Python imports as an empty namespace package
# ("module 'pyrealsense2' has no attribute 'context'", 8 Dec): then put the folder holding the compiled module first.
if ! python3 -c "import pyrealsense2 as rs; rs.context" 2>/dev/null; then
  PYRS=$(find /usr/local/lib /usr/lib /opt -maxdepth 6 -name 'pyrealsense2*.so' 2>/dev/null | head -1 || true)
  [[ -n "$PYRS" ]] || { echo "pyrealsense2 (compiled module) not found in the container"; exit 1; }
  export PYTHONPATH="$(dirname "$PYRS")${PYTHONPATH:+:$PYTHONPATH}"
  python3 -c "import pyrealsense2 as rs; rs.context" 2>/dev/null || {
    echo "found $PYRS but it still does not load:"; python3 -c "import pyrealsense2 as rs; print(rs.__file__, getattr(rs, '__path__', None)); rs.context"; exit 1; }
fi
python3 - <<'EOF'
import pyrealsense2 as rs
ctx = rs.context()
devs = [d for d in ctx.query_devices()]
print(f"pyrealsense2 {getattr(rs, '__version__', '?')} from {rs.__file__}")
for d in devs:
    names = [s.get_info(rs.camera_info.name) for s in d.query_sensors()]
    print(f"  {d.get_info(rs.camera_info.name)}  serial {d.get_info(rs.camera_info.serial_number)}  "
          f"firmware {d.get_info(rs.camera_info.firmware_version)}  USB {d.get_info(rs.camera_info.usb_type_descriptor)}"
          f"  sensors: {', '.join(names)}")
if not devs:
    print("  no RealSense found: plug it in BEFORE starting the container (Isaac ROS docs), and use a USB 3 port")
EOF
cd "$ND"
exec python3 "$@"
