#!/usr/bin/env bash
# Start the visual odometry INSIDE the Isaac ROS container (./scripts/run_dev.sh):
#   bash /ssd/Thesis/jetson/vio/nd_vslam.sh ir      infrared + IMU only, exactly Bernas's launch file (the easy case)
#   bash /ssd/Thesis/jetson/vio/nd_vslam.sh full    + colour (VLM) and depth (guard) from the same camera, handed to the flight program
#   bash /ssd/Thesis/jetson/vio/nd_vslam.sh full 30   the same with 30 (or 90) instead of 60 infrared pictures per second
# The container is deleted when you leave it, so the packages are installed again in every new container: the Jetson
# needs internet for that, until you have saved the container once: bash jetson/vio/nd_save_container.sh (outside, while this
# runs). Ctrl+C stops the VIO.
set -eo pipefail
MODE="${1:-}"
export ND_VIO_FPS="${2:-60}"
WS="${ISAAC_ROS_WS:-/workspaces/isaac_ros-dev}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$MODE" in
  ir)   LAUNCH="$WS/VSLAM-UAV/vslam/isaac_ros_vslam_realsense.py" ;;
  full) LAUNCH="$HERE/nd_vslam_realsense.py" ;;
  *) echo "usage: bash $0 ir|full [30|60|90]"; exit 2 ;;
esac
[ -f "$LAUNCH" ] || { echo "not found: $LAUNCH (is this the Isaac ROS container?)"; exit 1; }
[ -f /opt/ros/humble/setup.bash ] || { echo "no ROS 2 Humble here: run this inside the container"; exit 1; }
source /opt/ros/humble/setup.bash
if ! ros2 pkg prefix isaac_ros_visual_slam >/dev/null 2>&1; then
  echo "installing Isaac ROS Visual SLAM (needs internet, a few minutes) ..."
  sudo apt-get update
  sudo apt-get install -y ros-humble-isaac-ros-visual-slam
  source /opt/ros/humble/setup.bash
fi
export ROS_DOMAIN_ID=1
echo "starting $LAUNCH$([ "$MODE" = full ] && echo " at $ND_VIO_FPS pictures/s")"
exec ros2 launch "$LAUNCH"
