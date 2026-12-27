"""scripts/sih_world.py: the world around PX4's simulated drone - its VIO in ROS axes, its pictures as ROS bytes, a VLM that finds colours."""
import json
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sih_world as W  # noqa: E402

from neurodrone import mission as M  # noqa: E402
from neurodrone.bridge import parse_image  # noqa: E402
from neurodrone.vio_feed import pose_ned  # noqa: E402


def test_vio_reports_the_cameras_way_from_its_start():
    cam = (0.2, 0.0, 0.05)
    start = np.array([3.0, -1.0, 0.0, 0.0, 0.0, 0.0])  # n e d roll pitch yaw (rad)
    now = np.array([5.0, -1.0, -1.2, 0.0, math.radians(-5), math.radians(90)])
    (n, e, d), (r, p, y) = pose_ned(*W.vio_pose(now, start, cam))
    want = np.array([2.0, 0.0, -1.2]) + M.R_ned_from_frd(0, -5, 90) @ cam - np.array(cam)
    assert (n, e, d) == pytest.approx(tuple(want), abs=1e-9)
    assert (math.degrees(r), math.degrees(p), math.degrees(y)) == pytest.approx((0, -5, 90), abs=1e-6)


def test_vio_starts_at_zero_whatever_the_heading():
    start = np.array([3.0, -1.0, 0.0, 0.0, 0.0, math.radians(40)])
    p, q = W.vio_pose(start, start, (0.2, 0, 0.05))
    assert p == pytest.approx((0, 0, 0), abs=1e-9) and q == pytest.approx((0, 0, 0, 1), abs=1e-9)
    ahead = start + np.array([math.cos(math.radians(40)), math.sin(math.radians(40)), 0, 0, 0, 0])
    assert pose_ned(*W.vio_pose(ahead, start, (0.2, 0, 0.05)))[0] == pytest.approx((1, 0, 0), abs=1e-9)  # 1 m forward


@pytest.mark.parametrize("enc, shape, dtype", [("rgb8", (4, 6, 3), np.uint8), ("16UC1", (4, 6), np.uint16)])
def test_pictures_go_through_the_same_bytes_as_on_the_jetson(enc, shape, dtype):
    a = np.arange(int(np.prod(shape))).reshape(shape).astype(dtype)
    stamp, e, b = parse_image(W.image_bytes(1700000000.25, enc, a))
    assert stamp == pytest.approx(1700000000.25, abs=1e-6) and e == enc and (a == b).all()


BOXES = [W.Box((4.0, 0.0, -0.5), (0.3, 0.3, 0.5), (200, 20, 20))]  # a red box 4 m ahead (its near face at 3.7 m), on the floor


def test_what_the_cameras_see():
    pos, R = np.array([0.0, 0.0, -0.6]), np.eye(3)
    cam = M.Pinhole(160, 90, 1.518)
    z, rgb = W.draw(pos, R, cam, BOXES)
    u, v = cam.pixel(np.array([3.7, 0.0, 0.1]))
    assert z[int(v), int(u)] == pytest.approx(3.7, abs=1e-3) and tuple(rgb[int(v), int(u)]) == (200, 20, 20)
    u, v = cam.pixel(np.array([2.0, 1.0, 0.6]))  # the floor 2 m ahead
    assert z[int(v), int(u)] == pytest.approx(2.0, abs=0.1)


def test_depth_picture_like_the_d435i():
    z = np.full((90, 160), 4.0, np.float32)
    z[:, :20] = 15.0
    z[:, 20:40] = 0.1
    mm = W.depth_mm(z, 4, np.random.default_rng(0))
    assert mm.shape == (360, 640) and mm.dtype == np.uint16
    mid = mm[:, 200:]
    assert 0.02 < (mid == 0).mean() < 0.10 and abs(np.median(mid[mid > 0]) - 4000) < 20
    assert (mm[:, :150] == 0).all()  # too far or too close: not measured
    assert (W.depth_mm(z, 4, np.random.default_rng(0), dropout=1.0) == 0).all()  # a blank wall


def test_the_stand_in_vlm_finds_the_colour():
    pytest.importorskip("PIL")
    from fakes import jpeg_bytes
    img = np.full((180, 320, 3), 120, np.uint8)
    img[60:120, 160:200] = (200, 20, 20)
    got = json.loads(W.find_colour(jpeg_bytes(img), "red"))
    assert got["found"] and got["box"] == pytest.approx([500, 333, 625, 667], abs=12)
    assert json.loads(W.find_colour(jpeg_bytes(img), "blue")) == {"found": False}


def test_the_stand_in_vlm_misses_as_often_as_told():
    yes, no = '{"found": true, "box": [1, 2, 3, 4]}', '{"found": false}'
    rng = np.random.default_rng(3)
    assert all(W.missed(yes, 0.0, rng) == yes and W.missed(yes, 1.0, rng) == no and W.missed(no, 0.5, rng) == no for _ in range(50))
    a, b = ([W.missed(yes, 0.3, g) for _ in range(3000)] for g in (np.random.default_rng(1), np.random.default_rng(1)))
    assert a == b and 0.27 < a.count(no) / 3000 < 0.33


# ---------------------------------------------------------------- the VIO's own coordinate system
LEVEL = np.zeros(6)
CENTRE = (0.0, 0.0, 0.0)


def _reported(frame, true):
    ned, rpy = pose_ned(*frame.of(*W.vio_pose(np.asarray(true, float), LEVEL, CENTRE)))
    return ned, tuple(math.degrees(v) for v in rpy)


def test_started_on_a_table():
    """The VIO's zero is where the camera was when it was started; then the drone was put on the floor."""
    assert _reported(W.Frame(above=0.75), LEVEL)[0] == pytest.approx((0, 0, 0.75), abs=1e-9)  # NED: below its zero


def test_started_with_the_nose_down():
    """Its axes are the camera's at the start. 5 m straight and level then look like climbing; a drone that "keeps its height" sinks."""
    (n, e, d), (r, p, y) = _reported(W.Frame(nose_down_deg=10), [5, 0, 0, 0, 0, 0])
    a = math.radians(10)
    assert (n, e, d) == pytest.approx((5 * math.cos(a), 0, -5 * math.sin(a)), abs=1e-9)
    assert (r, p, y) == pytest.approx((0, 10, 0), abs=1e-6)


def test_after_a_loss_it_goes_on_where_it_was():
    """Way and turn in the meantime are missing: from then on everything is turned by the missing 25 degrees."""
    f, rad = W.Frame(), math.radians
    before = f.of(*W.vio_pose(np.array([1, 0, -1, 0, 0, rad(30)]), LEVEL, CENTRE))
    now = np.array([1.2, 0.1, -1, 0, 0, rad(55)])
    f.go_on_from(before, W.vio_pose(now, LEVEL, CENTRE))
    ned, rpy = _reported(f, now)
    assert ned == pytest.approx((1, 0, -1), abs=1e-9) and rpy[2] == pytest.approx(30, abs=1e-6)
    ned, _ = _reported(f, now + [math.cos(rad(55)), math.sin(rad(55)), 0, 0, 0, 0])  # 1 m along its nose
    assert (ned[0] - 1, ned[1]) == pytest.approx((math.cos(rad(30)), math.sin(rad(30))), abs=1e-9)


def test_after_a_loss_it_begins_again():
    f, now = W.Frame(), np.array([1.2, 0.1, -1, 0, 0, math.radians(110)])
    f.begin_again(W.vio_pose(now, LEVEL, CENTRE))
    ned, rpy = _reported(f, now)
    assert ned == pytest.approx((0, 0, 0), abs=1e-9) and rpy == pytest.approx((0, 0, 0), abs=1e-6)


@pytest.mark.parametrize("deg", [0, 45, 120, 180, 345])
def test_the_box_can_stand_in_every_direction(deg):
    red = [b for b in W.WORLDS[f"at{deg}"] if b.colour == W.COLOURS["red"]]
    assert len(red) == 1
    n, e, _ = red[0].centre
    assert math.hypot(n, e) == pytest.approx(4.0) and math.degrees(math.atan2(e, n)) % 360 == pytest.approx(deg, abs=1e-6)
    _, rgb = W.draw(np.array([0.0, 0.0, -1.2]), M.R_ned_from_frd(0, 0, deg), M.Pinhole(160, 90, 1.211), W.WORLDS[f"at{deg}"])
    x = np.nonzero((rgb == W.COLOURS["red"]).all(axis=2))[1]
    assert len(x) > 20 and abs(x.mean() / 159 - 0.5) < 0.03  # the drone that looks there has it in the middle of the picture
