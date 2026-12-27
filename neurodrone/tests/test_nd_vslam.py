"""jetson/vio/nd_vslam_realsense.py and nd_vslam.sh with stand-ins for ROS 2's launch system: which camera streams, is the VIO started?"""
import os
import runpy
import subprocess
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
VIO = os.path.join(HERE, "..", "..", "jetson", "vio")


def _launched(monkeypatch, **env):
    """What the launch file starts: {name: keyword arguments}."""
    started = []

    def thing(kind):
        return lambda *a, **k: started.append((kind, k)) or (kind, k)
    mods = {"launch": dict(LaunchDescription=lambda xs: xs), "launch.actions": dict(ExecuteProcess=thing("bridge")),
            "launch_ros": {}, "launch_ros.actions": dict(ComposableNodeContainer=thing("vio"), Node=thing("camera")), "launch_ros.descriptions": dict(ComposableNode=thing("vio node"))}
    for name, what in mods.items():
        m = types.ModuleType(name)
        for k, v in what.items():
            setattr(m, k, v)
        monkeypatch.setitem(sys.modules, name, m)
    sys.modules["launch"].actions = sys.modules["launch.actions"]
    monkeypatch.delenv("ND_VIO_FPS", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    out = runpy.run_path(os.path.join(VIO, "nd_vslam_realsense.py"))["generate_launch_description"]()
    return [kind for kind, _k in out], dict(started)["camera"]["parameters"][0]


def test_full_starts_camera_vio_and_bridge(monkeypatch):
    what, cam = _launched(monkeypatch)
    assert sorted(what) == ["bridge", "camera", "vio"]
    assert cam["enable_infra1"] and cam["enable_gyro"] and cam["enable_color"] and cam["depth_module.emitter_enabled"] == 0 and cam["depth_module.profile"] == "640x360x60"
    assert _launched(monkeypatch, ND_VIO_FPS="30")[1]["depth_module.profile"] == "640x360x30"  # nd_vslam.sh full 30


def test_the_script_knows_its_two_modes():
    r = subprocess.run(["bash", os.path.join(VIO, "nd_vslam.sh"), "nonsense"], capture_output=True, text=True)
    assert r.returncode == 2 and "ir|full" in r.stdout
