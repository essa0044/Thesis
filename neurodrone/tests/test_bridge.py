"""neurodrone/bridge.py: what the node in the VIO's container does with the ROS 2 messages (without ROS), and
neurodrone/bridge_camera.py: the same pictures on the flight program's side."""
import json
import os
import socket
import sys
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone import bridge as B  # noqa: E402
from neurodrone.bridge_camera import BridgeCameras  # noqa: E402

# serialised by rosbags 0.11 (ROS 2 Humble): 2 x 3 pixels, stamp 1798290640.25 s
RGB = bytes.fromhex("00010000d0bc2f6b80b2e60e1b00000063616d6572615f636f6c6f725f6f70746963616c5f6672616d65000002000000030000000500000072676238"
                    "000000000900000012000000000102030405060708090a0b0c0d0e0f1011")
DEPTH = bytes.fromhex("00010000d0bc2f6b80b2e60e1b00000063616d6572615f64657074685f6f70746963616c5f6672616d6500000200000003000000060000003136554331"
                      "000000060000000c000000000102030405060708090a0b")
MONO = bytes.fromhex("00010000d0bc2f6b80b2e60e02000000610000000100000005000000060000006d6f6e6f3800000005000000050000000001020304")


def test_reads_the_bytes_of_a_ros_picture():
    stamp, enc, a = B.parse_image(RGB)
    assert stamp == 1798290640.25 and enc == "rgb8" and a.shape == (2, 3, 3) and a[1, 2].tolist() == [15, 16, 17]
    stamp, enc, a = B.parse_image(DEPTH)
    assert enc == "16UC1" and a.shape == (2, 3) and a.dtype == np.uint16 and a[0, 1] == 0x0302
    assert B.parse_image(MONO)[2].shape == (1, 5)


def test_a_line_longer_than_the_picture_is_cut():
    """step > width x bytes: some drivers pad the lines."""
    raw = bytearray(DEPTH)
    i = raw.index((6).to_bytes(4, "little") + (12).to_bytes(4, "little"))  # step, length
    padded = bytes(raw[:i]) + (8).to_bytes(4, "little") + (16).to_bytes(4, "little") + bytes([0, 1, 2, 3, 4, 5, 99, 99, 6, 7, 8, 9, 10, 11, 99, 99])
    a = B.parse_image(padded)[2]
    assert a.shape == (2, 3) and a[1, 0] == 0x0706


def test_unknown_picture_format_is_an_error():
    with pytest.raises(ValueError, match="yuv422"):
        B.parse_image(MONO.replace(b"mono8", b"yuv42").replace(b"yuv42\x00", b"yuv422"[:6]))


def _listen():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(2)
    return s


def _depth_info():
    return dict(width=3, height=2, fx=1.5, ppx=1.4, ppy=1.0)


def _color_info():
    return dict(width=3, height=2, fx=2.0, ppx=1.5, ppy=0.9)


def test_pictures_reach_the_flight_program_with_their_own_time(tmp_path):
    now = 1798290640.30
    c = B.BridgeCore(str(tmp_path), ports=[], clock=lambda: now)
    cam = BridgeCameras(str(tmp_path), clock=lambda: now)
    assert cam.rgb() == (None, float("inf")) and cam.depth() == (None, float("inf"))
    c.on_image("color", RGB)  # the calibration is not there yet: nothing is handed on
    assert cam.rgb()[0] is None
    c.on_info("color", **_color_info())
    c.on_info("depth", **_depth_info())
    c.on_image("color", RGB)
    c.on_image("depth", DEPTH)
    rgb, age = cam.rgb()
    assert rgb.shape == (2, 3, 3) and age == pytest.approx(0.05, abs=1e-3)  # since it was TAKEN, not since it arrived
    d, age = cam.depth()
    assert d.dtype == np.float32 and d[0, 1] == pytest.approx(0x0302 / 1000.0) and np.isfinite(d[0, 0])
    assert cam.depth()[0] is d  # the same picture is the same object (GuardConfirm counts on it)
    assert (cam.cam.width, cam.cam.f, cam.cam.c) == (3, pytest.approx(2.0), (1.5, 0.9))
    assert (cam.depth_cam.width, cam.depth_cam.f, cam.depth_cam.c) == (3, pytest.approx(1.5), (1.4, 1.0))


def test_a_picture_from_the_future_is_not_fresh(tmp_path):
    """The computer's clock was set back by 5 s: a picture that stopped changing then would look new for 5 s."""
    now = [1798290640.25]
    c = B.BridgeCore(str(tmp_path), ports=[], clock=lambda: now[0])
    cams = BridgeCameras(str(tmp_path), clock=lambda: now[0])
    for name, info, pic in (("color", _color_info(), RGB), ("depth", _depth_info(), DEPTH)):
        c.on_info(name, **info)
        c.on_image(name, pic)
    now[0] -= 0.02  # the camera's clock and ours are never quite the same
    assert cams.depth()[1] == 0.0 and cams.rgb()[1] == 0.0
    now[0] -= 5.0
    assert cams.depth()[1] == float("inf") and cams.rgb()[1] == float("inf")


def test_no_depth_is_nan(tmp_path):
    c = B.BridgeCore(str(tmp_path), ports=[])
    c.on_info("depth", **_depth_info())
    z = bytearray(DEPTH)
    z[-12:-10] = b"\x00\x00"
    c.on_image("depth", bytes(z))
    d, _ = BridgeCameras(str(tmp_path)).depth()
    assert np.isnan(d[0, 0]) and np.isfinite(d[0, 1:]).all()


def test_only_every_nth_depth_picture_is_copied(tmp_path):
    c = B.BridgeCore(str(tmp_path), ports=[], depth_every=2)
    c.on_info("depth", **_depth_info())
    for _ in range(6):
        c.on_image("depth", DEPTH)
    assert c.counts["depth"] == 6 and c.written["depth"] == 3


def test_positions_go_to_every_listener_at_once():
    a, b = _listen(), _listen()
    c = B.BridgeCore(None, ports=[a.getsockname()[1], b.getsockname()[1]], clock=lambda: 100.06)
    c.on_pose(100.0, (1.0, 2.0, 3.0), (0.0, 0.0, 0.0, 1.0))
    for s in (a, b):
        m = json.loads(s.recv(2000))
        assert m == dict(k="pose", s=100.0, t=100.06, p=[1.0, 2.0, 3.0], q=[0.0, 0.0, 0.0, 1.0])
    c.on_status(2, 0.031)
    assert json.loads(a.recv(2000)) == dict(k="status", t=100.06, vo=2, ms=31.0)


def test_waiting_for_the_camera_says_what_is_missing(tmp_path):
    cam = BridgeCameras(str(tmp_path))
    t = time.monotonic()
    with pytest.raises(TimeoutError, match="nd_vslam.sh full"):
        cam.wait(timeout_s=0.2)
    assert time.monotonic() - t < 2


# ---------------------------------------------------------------- the VIO begins again at zero after a loss
def _q(deg):
    import math
    return (0.0, 0.0, math.sin(math.radians(deg) / 2), math.cos(math.radians(deg) / 2))


def _heading(q):
    import math
    return math.degrees(math.atan2(2 * (q[3] * q[2] + q[0] * q[1]), 1 - 2 * (q[1] ** 2 + q[2] ** 2)))


def _walk(anchor, *poses, t0=0.0):
    return [anchor.pose(t0 + i / 60, p, q) for i, (p, q) in enumerate(poses)]


def test_begun_again_at_zero_goes_on_where_it_was():
    a = B.Anchor()
    _walk(a, ((2.0, 1.0, 0.8), _q(90)))
    a.status(False)
    a.status(True)
    p, q = a.pose(1.0, (0.02, 0.0, 0.01), _q(0))
    assert p == pytest.approx((2.0, 1.0, 0.8), abs=1e-6) and _heading(q) == pytest.approx(90) and a.times == 1
    p, q = a.pose(1.1, (1.02, 0.0, 0.01), _q(-30))  # 1 m forward in the new coordinates is 1 m to the left in the old ones; then a turn to the right
    assert p == pytest.approx((2.0, 2.0, 0.8), abs=1e-6) and _heading(q) == pytest.approx(60)


def test_a_second_loss_and_one_without_a_word():
    """The second time only the positions stopped, no status told of a loss."""
    a = B.Anchor()
    _walk(a, ((2.0, 0.0, 1.0), _q(45)))
    a.status(False)
    a.status(True)
    _walk(a, ((0.0, 0.0, 0.0), _q(0)), ((1.0, 0.0, 0.0), _q(0)), t0=1.0)
    p, q = a.pose(3.0, (0.0, 0.0, 0.0), _q(0))
    assert a.times == 2 and p == pytest.approx((2.7071, 0.7071, 1.0), abs=1e-3) and _heading(q) == pytest.approx(45)


def test_a_vio_that_goes_on_is_left_alone():
    a = B.Anchor()
    _walk(a, ((2.0, 1.0, 0.8), _q(90)))
    a.status(False)
    a.status(True)
    assert a.pose(1.0, (2.6, 1.0, 0.8), _q(100)) == ((2.6, 1.0, 0.8), _q(100)) and a.times == 0  # the way during the loss is not a new beginning
    b = B.Anchor()  # still at the start: near zero is where it was
    _walk(b, ((0.1, 0.0, 0.0), _q(2)))
    assert b.pose(5.0, (0.12, 0.0, 0.0), _q(3)) == ((0.12, 0.0, 0.0), _q(3)) and b.times == 0


def test_poses_of_a_lost_vio_are_no_new_beginning():
    a = B.Anchor()
    _walk(a, ((2.0, 1.0, 0.8), _q(90)))
    a.status(False)
    a.pose(0.5, (0.0, 0.0, 0.0), _q(0))
    assert a.times == 0
    a.status(True)
    assert a.pose(0.6, (0.0, 0.0, 0.0), _q(0))[0] == pytest.approx((2.0, 1.0, 0.8)) and a.times == 1


def test_it_is_off_unless_somebody_asks_for_it(monkeypatch):
    monkeypatch.delenv("ND_REANCHOR", raising=False)
    assert B.BridgeCore(shm_dir=None, ports=()).anchor is None
    monkeypatch.setenv("ND_REANCHOR", "1")
    assert B.BridgeCore(shm_dir=None, ports=()).anchor is not None


def test_a_loss_in_the_middle_of_a_turn_or_on_the_way():
    """20 degrees per second and 0.5 m/s, 0.8 s without a word: it has gone on turning and flying until the program stopped it."""
    a = B.Anchor()
    _walk(a, *[((2.0 + 0.5 * i / 60, 0.0, 1.0), _q(90 - 20 * i / 60)) for i in range(60)])
    p, q = a.pose(59 / 60 + 0.8, (0.0, 0.0, 0.0), _q(0))
    assert _heading(q) == pytest.approx(90 - 20 * (59 / 60 + 0.7), abs=0.3) and p[0] == pytest.approx(2.0 + 0.5 * (59 / 60 + 0.7), abs=0.02) and p[2] == pytest.approx(1.0)


def test_after_a_loss_the_speed_is_measured_anew():
    a = B.Anchor()
    _walk(a, *[((2.0 + 0.5 * i / 60, 0.0, 1.0), _q(0)) for i in range(30)])
    a.pose(1.4, (0.0, 0.0, 0.0), _q(0))  # begins again
    p1 = a.pose(1.45, (0.0, 0.0, 0.0), _q(0))[0]  # and stands
    p2 = a.pose(9.0, (0.0, 0.0, 0.0), _q(0))[0]
    assert p2 == pytest.approx(p1, abs=1e-6)
