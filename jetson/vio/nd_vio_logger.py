#!/usr/bin/env python3
"""Runs INSIDE the Isaac ROS container (started by neurodrone/scripts/vio_load_test.py, not by hand): prints one JSON
line per message of the running visual odometry, so the host can judge rate, gaps, tracking state and drift.

    {"k": "pose", "t": <arrival, s>, "lag": .., "x": .., "y": .., "z": ..}   /visual_slam/tracking/vo_pose_covariance
         lag = arrival minus the time stamp of the picture the pose belongs to (s): how old the position is
    {"k": "status", "t": .., "vo": 1, "track_ms": .., "cb_ms": ..}   /visual_slam/status (1 = success, 2 = failed)
    {"k": "color"|"depth"|"infra", "t": ..}                          a camera picture arrived (not decoded)

Colour and depth are received like the flight program will have to receive them, but not unpacked (raw=True)."""
import argparse
import json
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--no-images", action="store_true", help="do not receive the camera pictures")
    a = ap.parse_args()
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.qos import qos_profile_sensor_data as qos
    from sensor_msgs.msg import Image

    rclpy.init()
    node = rclpy.create_node("nd_vio_logger")
    out = sys.stdout

    def put(**kw):
        out.write(json.dumps(kw) + "\n")

    def on_pose(m):
        p = m.pose.pose.position
        now = time.time()
        put(k="pose", t=now, lag=now - (m.header.stamp.sec + 1e-9 * m.header.stamp.nanosec), x=p.x, y=p.y, z=p.z)
        out.flush()  # at once: the host uses the poses to decide whether the VLM may run (neurodrone/vio_gate.py)

    node.create_subscription(PoseWithCovarianceStamped, "/visual_slam/tracking/vo_pose_covariance", on_pose, qos)
    try:
        from isaac_ros_visual_slam_interfaces.msg import VisualSlamStatus

        def on_status(m):
            put(k="status", t=time.time(), vo=int(m.vo_state), track_ms=m.track_execution_time * 1e3,
                cb_ms=m.node_callback_execution_time * 1e3)
        node.create_subscription(VisualSlamStatus, "/visual_slam/status", on_status, qos)
    except ImportError as e:
        put(k="note", t=time.time(), text=f"no status messages: {e}")
    if not a.no_images:
        for name, topic in (("color", "/camera/color/image_raw"), ("depth", "/camera/depth/image_rect_raw"),
                            ("infra", "/camera/infra1/image_rect_raw")):
            node.create_subscription(Image, topic, lambda _m, n=name: put(k=n, t=time.time()), qos, raw=True)
    put(k="note", t=time.time(), text="logger ready")
    out.flush()
    t_end, last = time.time() + a.seconds, 0.0
    try:
        while rclpy.ok() and time.time() < t_end:
            rclpy.spin_once(node, timeout_sec=0.05)
            if time.time() - last > 0.25:
                out.flush()
                last = time.time()
    except (KeyboardInterrupt, BrokenPipeError):
        pass


if __name__ == "__main__":
    main()
