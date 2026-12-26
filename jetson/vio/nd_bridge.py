#!/usr/bin/env python3
"""Runs INSIDE the Isaac ROS container, started together with the VIO by nd_vslam_realsense.py (nd_vslam.sh full), not by hand:
hands the camera's colour and depth pictures and the VIO's positions to the flight program outside the container.

    pictures   /dev/shm/nd_color, /dev/shm/nd_depth   (the container shares the host's /dev/shm: run_dev.sh --ipc=host)
    positions  one small UDP packet each to 127.0.0.1:17701 (link to PX4) and :17702 (flight program)   (--network host)

All the work is done by neurodrone/neurodrone/bridge.py, which is tested without ROS. Pictures arrive as raw bytes (raw=True):
building ROS's Python message for a 2.8 MB colour picture first would cost another copy.
ND_DEPTH_EVERY (default 2): hand on every 2nd depth picture, 30 of the 60 per second; the guard looks 20 times per second."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "neurodrone"))
from neurodrone.bridge import FLIGHT_PORT, LINK_PORT, SHM_DIR, BridgeCore  # noqa: E402


def main():
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from isaac_ros_visual_slam_interfaces.msg import VisualSlamStatus
    from rclpy.qos import qos_profile_sensor_data as qos
    from sensor_msgs.msg import CameraInfo, Image

    ports = [int(p) for p in os.environ.get("ND_PORTS", f"{LINK_PORT} {FLIGHT_PORT}").split()]
    core = BridgeCore(shm_dir=os.environ.get("ND_SHM_DIR", SHM_DIR), ports=ports, depth_every=int(os.environ.get("ND_DEPTH_EVERY", "2")))
    rclpy.init()
    node = rclpy.create_node("nd_bridge")

    def on_pose(m):
        p, q = m.pose.pose.position, m.pose.pose.orientation
        core.on_pose(m.header.stamp.sec + 1e-9 * m.header.stamp.nanosec, (p.x, p.y, p.z), (q.x, q.y, q.z, q.w))

    # the positions first: they must not wait behind a picture
    node.create_subscription(PoseWithCovarianceStamped, "/visual_slam/tracking/vo_pose_covariance", on_pose, qos)
    node.create_subscription(VisualSlamStatus, "/visual_slam/status", lambda m: core.on_status(m.vo_state, m.track_execution_time), qos)
    for name, topic in (("color", "/camera/color/image_raw"), ("depth", "/camera/depth/image_rect_raw")):
        node.create_subscription(CameraInfo, f"/camera/{name}/camera_info",
                                 lambda m, n=name: core.on_info(n, m.width, m.height, m.k[0], m.k[2], m.k[5]), qos)
        node.create_subscription(Image, topic, lambda raw, n=name: core.on_image(n, bytes(raw)), qos, raw=True)
    last = dict(core.counts)

    def report():
        nonlocal last
        now = dict(core.counts)
        node.get_logger().info("per second: " + ", ".join(f"{(now[k] - last[k]) / 10:.0f} {t}" for k, t in (
            ("pose", "positions"), ("color", "colour pictures"), ("depth", "depth pictures"))))
        last = now
    node.create_timer(10.0, report)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
