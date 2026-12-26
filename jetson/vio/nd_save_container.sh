#!/usr/bin/env bash
# The VIO's container starts without internet from now on. [JETSON, on the host, in a second window while the VIO runs]
#   bash jetson/vio/nd_save_container.sh          keep the running container, with Isaac ROS Visual SLAM in it, as the image to start from
#   bash jetson/vio/nd_save_container.sh undo     back to NVIDIA's image as it was
# Why: run_dev.sh throws the container away when you leave it and starts from NVIDIA's image, so nd_vslam.sh installed the
# VIO's packages again every time (internet, minutes), and run_dev.sh itself looks for newer image layers first. In the fly
# zone there is no internet. Afterwards run_dev.sh takes the kept image and builds nothing. About 1-2 GB on the SSD.
set -euo pipefail
C=isaac_ros_dev-aarch64-container
I=isaac_ros_dev-aarch64
CFG="$HOME/.isaac_ros_common-config"
if [ "${1:-}" = undo ]; then
  docker tag "$I:before_nd" "$I:latest"
  sed -i '/^CONFIG_SKIP_IMAGE_BUILD=1$/d' "$CFG"
  echo "back to NVIDIA's image; the next start needs internet"
  exit 0
fi
[ -n "$(docker ps --quiet --filter "name=$C")" ] || { echo "the container is not running: start it (run_dev.sh) and nd_vslam.sh full in window 1 first"; exit 1; }
docker exec -u admin "$C" bash -c "source /opt/ros/humble/setup.bash && ros2 pkg prefix isaac_ros_visual_slam" >/dev/null 2>&1 \
  || { echo "Isaac ROS Visual SLAM is not in the container yet: run  bash /ssd/Thesis/jetson/vio/nd_vslam.sh full  in it once, with internet"; exit 1; }
docker image inspect "$I:before_nd" >/dev/null 2>&1 || docker tag "$I:latest" "$I:before_nd"
echo "saving the container (a minute or two) ..."
docker commit "$C" "$I:latest" >/dev/null
grep -qx 'CONFIG_SKIP_IMAGE_BUILD=1' "$CFG" 2>/dev/null || echo 'CONFIG_SKIP_IMAGE_BUILD=1' >> "$CFG"
echo "done. Test it: Ctrl+C in window 1, exit, pull the network cable or switch the Wi-Fi off, then start as always."
