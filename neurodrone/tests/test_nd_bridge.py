"""jetson/vio/nd_bridge.py with stand-ins for ROS 2: does it listen to the right topics and pass everything on?"""
import json
import os
import runpy
import socket
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, ".."))
from test_bridge import DEPTH, RGB  # noqa: E402
from neurodrone.bridge_camera import BridgeCameras  # noqa: E402


def _ros(monkeypatch, run):
    subs = {}

    class Node:
        def create_subscription(self, typ, topic, cb, qos, raw=False):
            subs[topic] = (typ.__name__, cb, raw)

        def create_timer(self, s, cb):
            subs["timer"] = cb

        def get_logger(self):
            return types.SimpleNamespace(info=print, warning=print)

        def destroy_node(self):
            pass
    rclpy = types.ModuleType("rclpy")
    rclpy.init, rclpy.create_node, rclpy.spin, rclpy.shutdown = lambda **k: None, lambda n: Node(), lambda n: run(subs), lambda: None
    qos = types.ModuleType("rclpy.qos")
    qos.qos_profile_sensor_data = "best effort"

    def msgs(pkg, *names):
        m = types.ModuleType(pkg + ".msg")
        for n in names:
            setattr(m, n, type(n, (), {}))
        return {pkg: types.ModuleType(pkg), pkg + ".msg": m}
    for k, v in {"rclpy": rclpy, "rclpy.qos": qos, **msgs("sensor_msgs", "Image", "CameraInfo"), **msgs("geometry_msgs", "PoseWithCovarianceStamped"),
                 **msgs("isaac_ros_visual_slam_interfaces", "VisualSlamStatus")}.items():
        monkeypatch.setitem(sys.modules, k, v)
    return subs


def test_node_passes_everything_on(monkeypatch, tmp_path, capsys):
    N = types.SimpleNamespace
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(2)
    got = {}

    def run(subs):
        assert subs["/camera/color/image_raw"][2] and subs["/camera/depth/image_rect_raw"][2]  # raw bytes: ROS builds no picture first
        info = N(width=3, height=2, k=[1.5, 0, 1.4, 0, 1.5, 1.0, 0, 0, 1])
        subs["/camera/color/camera_info"][1](info)
        subs["/camera/depth/camera_info"][1](info)
        subs["/camera/color/image_raw"][1](RGB)
        subs["/camera/depth/image_rect_raw"][1](DEPTH)
        subs["/visual_slam/tracking/vo_pose_covariance"][1](N(header=N(stamp=N(sec=7, nanosec=500000000)), pose=N(pose=N(
            position=N(x=1.0, y=2.0, z=3.0), orientation=N(x=0.0, y=0.0, z=0.0, w=1.0)))))
        got["pose"] = json.loads(s.recv(1000))
        subs["/visual_slam/status"][1](N(vo_state=1, track_execution_time=0.009))
        got["status"] = json.loads(s.recv(1000))
        cams = BridgeCameras(str(tmp_path))
        got["rgb"], got["depth"], got["cam"] = cams.rgb()[0], cams.depth()[0], cams.depth_cam
        subs["timer"]()
    _ros(monkeypatch, run)
    monkeypatch.setenv("ND_SHM_DIR", str(tmp_path))
    monkeypatch.setenv("ND_PORTS", str(s.getsockname()[1]))
    runpy.run_path(os.path.join(ROOT, "jetson", "vio", "nd_bridge.py"), run_name="__main__")
    assert got["pose"]["p"] == [1.0, 2.0, 3.0] and got["pose"]["s"] == 7.5 and got["status"]["vo"] == 1 and got["status"]["ms"] == 9.0
    assert got["rgb"].shape == (2, 3, 3) and got["depth"].shape == (2, 3) and got["cam"].c == (1.4, 1.0)
    assert "positions" in capsys.readouterr().out
