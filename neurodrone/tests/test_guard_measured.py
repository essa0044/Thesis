"""The guard on the real camera: "nothing measured" is not "nothing there", and the camera's real centre point."""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone import mission as M  # noqa: E402

CAM = M.Pinhole(640, 360, 1.518)  # the D435i's depth picture beside the VIO, 87 deg wide
AHEAD = np.array([0.5, 0.0, 0.0])


def _scene(share, z=6.0, seed=0):
    d = np.full((360, 640), z, np.float32)
    d[np.random.default_rng(seed).random(d.shape) >= share] = np.nan
    return d


def test_share_of_the_tube_that_was_measured():
    assert M.measured_share(_scene(1.0), CAM, AHEAD, radius_m=0.8) == 1.0
    assert abs(M.measured_share(_scene(0.3), CAM, AHEAD, radius_m=0.8) - 0.3) < 0.03
    assert M.measured_share(_scene(0.0), CAM, AHEAD, radius_m=0.8) == 0.0
    edges_only = _scene(0.0)
    edges_only[:, :120] = edges_only[:, -120:] = 3.0  # the wall's edges, far outside the drone's way
    assert M.measured_share(edges_only, CAM, AHEAD, radius_m=0.8) == 0.0


def test_a_blank_wall_stops_the_drone_only_with_the_rule():
    blank = _scene(0.02)  # projector off, white wall: 2 % of the pixels
    assert not M.guard(blank, CAM, AHEAD, 0.05).blocked  # the hole found on 26 Dec 2026
    g = M.guard(blank, CAM, AHEAD, 0.05, min_measured=0.2)
    assert g.blocked and "measured" in g.reason
    assert not M.guard(_scene(0.5), CAM, AHEAD, 0.05, min_measured=0.2).blocked
    assert not M.guard(blank, CAM, np.zeros(3), 0.05, min_measured=0.2).blocked  # hovering: nothing to stop


def test_an_obstacle_is_named_even_when_little_is_measured():
    d = _scene(0.0)
    d[170:190, 310:330] = 1.0
    g = M.guard(d, CAM, AHEAD, 0.05, min_measured=0.2)
    assert g.blocked and "obstacle" in g.reason and g.dist_ahead_m < 1.1


def test_no_way_around_where_nothing_is_measured():
    d = _scene(1.0)
    d[:, 240:400] = 1.5  # a pole-like obstacle ahead
    d[:, 400:] = np.nan  # right of it: nothing measured
    cmd = M.Command(0.5, 0, 0, 0, "fly")
    out, _ = M.Avoider(clear_m=2.0).step(cmd, d, CAM, 0.05, 0.0, radius_m=0.4, ttc_s=4.0, min_measured=0.2)
    assert out.phase == "avoid" and out.vy < 0  # to the left, where it can see
    d[:, :240] = np.nan
    out, _ = M.Avoider(clear_m=2.0).step(cmd, d, CAM, 0.05, 0.0, radius_m=0.4, ttc_s=4.0, min_measured=0.2)
    assert out.phase == "blocked" and out.vx == 0


def test_too_little_measured_also_needs_two_pictures():
    c = M.GuardConfirm(2)
    a, b = _scene(0.02, seed=1), _scene(0.02, seed=2)
    assert not c(M.guard(a, CAM, AHEAD, 0.05, min_measured=0.2), a).blocked
    assert c(M.guard(b, CAM, AHEAD, 0.05, min_measured=0.2), b).blocked


def test_the_tube_uses_the_cameras_real_centre_point():
    """The D435i's centre point is some pixels off the picture's middle: 12 px at 640 are 2 degrees, 0.2 m at 6 m."""
    cam = M.Pinhole.from_intrinsics(640, 360, 320.0, 340.0, 180.0)  # 20 px to the right
    d = np.full((360, 640), np.nan, np.float32)
    u = int(cam.pixel(np.array([5.0, -0.75, 0.0]))[0])  # a pole 5 m ahead, 0.75 m to the left: outside 0.6 m
    d[:, u:u + 3] = 5.0
    assert math.isinf(M.corridor_distance(d, cam, np.array([1.0, 0, 0]), 0.6))
    u = int(cam.pixel(np.array([5.0, 0.5, 0.0]))[0])  # 0.5 m to the right: inside
    d[:] = np.nan
    d[:, u:u + 3] = 5.0
    assert abs(M.corridor_distance(d, cam, np.array([1.0, 0, 0]), 0.6) - 5.0) < 0.05
