"""The real drone's go-around and its standing still, flown in a closed loop: a point mass follows the control step, the depth pictures are drawn (scripts/sih_world.py).
In PX4's simulator the drone passed a pole at 0.2 m (26 Dec 2026, strong sensor noise): the pole had left the camera's view while it was still beside the drone, so the guard
took the way to the goal as free; and beside the pole it flew back to the spot where its stop had begun, and set off to the goal again each time it drifted out of the circle
around it."""
import argparse
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sih_world as W  # noqa: E402

from neurodrone import flight as F, mission as M  # noqa: E402
from neurodrone.types import VehicleState  # noqa: E402

CAM = M.Pinhole(160, 90, W.DEPTH_CAM.hfov_rad)
AHEAD = np.array([0.15, 0.0, 0.05])  # the camera in front of the centre
GOAL = (3.77, -0.68)  # 1.5 m before the red box of the world "pole"


def _args(**kw):
    a = dict(alt=1.2, vmax=0.5, radius=0.8, stop_dist=1.2, ttc=2.0, guard_confirm=2, no_avoid=False, avoid_angle=30.0, avoid_speed=0.4, avoid_start=2.5, remember=10.0, leave_m=0.3,
             search_yaw=0.0, search="sweep", yaw_rate=20.0, arrive_m=0.5, min_measured=0.2, hold="spot")
    a.update(kw)
    return argparse.Namespace(**a)


def fly(pole, goal, seed=0, speed_err=0.0, pos_err=0.0, t_max=60.0, stay_s=3.0, flight=F, **kw):
    """The errors are those of PX4's simulator with strong sensor noise (16 flight records of 26 Dec 2026): the real speed differs from the commanded one by speed_err (0.12 m/s,
    correlated over 1.7 s); the position that PX4 believes in swings around the true one by pos_err (0.068 m, 1.6 rad/s). Standard deviations, each axis."""
    rng = np.random.default_rng(seed)
    p = flight.Pilot(_args(**kw), CAM)
    boxes = W.ROOM + [W.Box((*pole, -1.25), (0.08, 0.08, 1.25), W.COLOURS["yellow"])]
    x, v, yaw, bias, dt = np.array([0.0, 0.0, -1.2]), np.zeros(2), 0.0, speed_err * rng.standard_normal(2), 0.05
    off, doff, w, z = np.zeros(2), np.zeros(2), 1.6, 0.3
    path, since, pic = [], None, None
    for k in range(-400, int(t_max / dt)):  # the swing first gets 20 s to settle
        doff += (-w * w * off - 2 * z * w * doff) * dt + pos_err * math.sqrt(4 * z * w ** 3 * dt) * rng.standard_normal(2)
        off = off + doff * dt
        bias += -bias * dt / 1.7 + speed_err * math.sqrt(2 * dt / 1.7) * rng.standard_normal(2)
        if k < 0:
            continue
        if k % 2 == 0:
            R = M.R_ned_from_frd(0, 0, yaw)
            pic = np.where(np.isfinite(d := W.draw(x + R @ AHEAD, R, CAM, boxes)[0]), d, np.nan).astype(np.float32)
        s = VehicleState(north_m=x[0] + off[0], east_m=x[1] + off[1], down_m=-1.2, yaw_deg=yaw, vn=v[0], ve=v[1])
        c, _, _ = p.step(s, np.array([*goal, -1.2]), None, pic, 0.05, k * dt)
        y = math.radians(yaw)
        v += (np.array([c.vx * math.cos(y) - c.vy * math.sin(y), c.vx * math.sin(y) + c.vy * math.cos(y)]) - v) * dt / 0.4
        x[:2] += (v + bias) * dt
        yaw = (yaw + c.yaw_rate * dt + 180) % 360 - 180
        path.append((k * dt, x[0], x[1], yaw, c.phase, math.hypot(x[0] - pole[0], x[1] - pole[1]) - 0.08))
        since = (k * dt if since is None else since) if c.phase == "arrived" else None
        if since is not None and k * dt - since > stay_s:
            break
    return path, since is not None


def test_past_a_pole_without_errors():
    for pole, goal in (((2.7, -0.1), GOAL), ((2.7, 0.1), (3.77, 0.68)), ((2.7, 0.0), (5.0, 0.0))):
        path, arrived = fly(pole, goal)
        assert arrived and min(p[5] for p in path) >= 0.8 and path[-1][0] < 20, (pole, goal, min(p[5] for p in path), path[-1][0])


SEEDS = [0, 8, 10, 11, 12, 15, 17]


def test_past_a_pole_with_the_errors_of_strong_sensor_noise():
    """These seeds came nearer than 0.42 m, as far as the propellers reach from the centre, when the guard knew only the present picture."""
    close = [min(p[5] for p in fly((2.7, -0.1), (3.52, -0.72), seed=s, speed_err=0.12, pos_err=0.068, stay_s=5.0)[0]) for s in SEEDS]
    assert min(close) > 0.42, np.round(close, 2)


def test_once_arrived_a_little_drift_is_no_reason_to_set_off_again():
    p = F.Pilot(_args(), CAM)
    goal, pic = np.array([2.0, 0.0, -1.2]), np.full((90, 160), 9.0, np.float32)

    def phase(n, now, goal=goal):
        return p.step(VehicleState(north_m=n, down_m=-1.2), goal, None, pic, 0.05, now)[0].phase
    assert phase(1.4, 0.0) == "fly" and phase(1.55, 1.0) == "arrived"
    assert phase(1.3, 2.0) == "arrived" and phase(1.1, 3.0) == "fly" and phase(1.4, 4.0) == "fly"
    assert phase(1.6, 5.0) == "arrived"
    assert phase(1.6, 6.0, np.array([2.35, 0.0, -1.2])) == "fly"  # another goal, 0.75 m away


# ---------------------------------------------------------------- what has left the camera's view
def _pole_at(x, y, far=9.0):
    """A depth picture with a pole 0.16 m thick, x m ahead and y m to the right of the camera."""
    pic = np.full((90, 160), far, np.float32)
    u = lambda q: int(round(CAM.pixel(np.array([x, q, 0.0]))[0]))  # noqa: E731
    pic[:, max(0, u(y - 0.08)):max(0, u(y + 0.08))] = x
    return pic


def _at(n=0.0, e=0.0, yaw=0.0):
    return VehicleState(north_m=n, east_m=e, down_m=-1.2, yaw_deg=yaw)


NORTH = np.array([1.0, 0.0, 0.0])


def _seen(**kw):
    q = M.Seen(**kw)
    q.look(_pole_at(1.5, 0.5), CAM, _at(), 0.0)
    q.look(_pole_at(1.5, 0.5), CAM, _at(), 0.1)
    return q


def test_a_pole_that_left_the_view_still_stands_there():
    q, free = _seen(), np.full((90, 160), 9.0, np.float32)
    assert q.ahead(_at(), NORTH, 0.8) == pytest.approx(1.5, abs=0.12)
    s = _at(n=1.0)  # now 0.5 m ahead and 0.5 m to the side: 45 degrees, the camera sees 43 to either side
    q.look(free, CAM, s, 2.0)
    assert q.ahead(s, NORTH, 0.8) == pytest.approx(0.5, abs=0.12)
    assert q.ahead(s, np.array([math.cos(math.radians(30)), -math.sin(math.radians(30)), 0]), 0.8) < 1.0  # turned 30 degrees away: 0.68 m beside the way
    assert q.ahead(_at(n=1.0, e=-0.4), NORTH, 0.8) == math.inf  # 0.9 m beside the way
    assert q.ahead(_at(n=1.7), NORTH, 0.8) == math.inf  # behind the drone
    assert q.ahead(_at(n=1.0, yaw=-90), NORTH, 0.8) == math.inf  # "ahead" is the way that it flies, here west


def test_what_the_picture_shows_goes_before_what_was_seen():
    q = _seen()
    q.look(np.full((90, 160), 9.0, np.float32), CAM, _at(), 1.0)  # somebody has taken the pole away
    assert q.ahead(_at(), NORTH, 0.8) == math.inf


def test_one_picture_is_not_enough():
    q = M.Seen()
    pic = _pole_at(1.5, 0.5)
    for k in range(5):
        q.look(pic, CAM, _at(), 0.05 * k)  # the 20 Hz loop looks at the same picture again
    q.look(np.full((90, 160), np.nan, np.float32), CAM, _at(yaw=-90), 0.4)
    assert q.ahead(_at(), NORTH, 0.8) == math.inf


def test_it_forgets():
    q, blind = _seen(keep_s=10.0), np.full((90, 160), np.nan, np.float32)
    q.look(blind, CAM, _at(yaw=180), 9.0)
    assert q.ahead(_at(), NORTH, 0.8) < 2
    q.look(blind.copy(), CAM, _at(yaw=180), 10.5)
    assert q.ahead(_at(), NORTH, 0.8) == math.inf
    q = _seen()
    q.forget()  # the positions have jumped
    assert q.ahead(_at(), NORTH, 0.8) == math.inf


def test_the_floor_and_the_ceiling_are_not_in_the_way():
    q = M.Seen()
    for k in range(2):
        pic = np.where(np.isfinite(d := W.draw(np.array([0, 0, -1.2]), np.eye(3), CAM, [W.Box((3.0, 0.0, -2.6), (3.0, 3.0, 0.1), W.COLOURS["yellow"])])[0]), d, np.nan).astype(np.float32)
        q.look(pic, CAM, _at(), 0.1 * k)
    q.look(np.full((90, 160), np.nan, np.float32), CAM, _at(yaw=180), 0.3)
    assert q.ahead(_at(), NORTH, 0.8) == math.inf


def test_the_way_to_the_goal_is_not_free_beside_a_pole_out_of_sight():
    p = F.Pilot(_args(), CAM)
    goal, free = np.array([4.0, 0.0, -1.2]), np.full((90, 160), 9.0, np.float32)
    for k in range(4):
        p.step(_at(e=-0.1), goal, None, _pole_at(1.5, 0.6), 0.05, 0.05 * k)
    c, g, _ = p.step(_at(n=0.95, e=-0.1), goal, None, free, 0.05, 3.0)
    assert c.phase == "avoid" and c.vy < -0.05 and g.dist_ahead_m < 0.8
    p.new_spot()  # the VIO is back from a loss: the old places mean nothing any more
    p.avoider.angle = None
    assert p.step(_at(n=0.95, e=-0.1), goal, None, free.copy(), 0.05, 6.0)[0].phase == "fly"


def test_it_stays_where_it_comes_to_a_stand():
    """Not where the stop was ordered: that is up to 0.35 m behind it, and flying backwards the camera sees nothing. It holds from the first moment on: with a lot of sensor
    noise the drone drifted 0.4 m towards the pole in the 2 s in which it was only told "zero speed"."""
    p = F.Pilot(_args(), CAM)
    goal, pic = np.array([2.0, 0.0, -1.2]), np.full((90, 160), 9.0, np.float32)

    def step(n, vn, now, e=0.0):
        return p.step(VehicleState(north_m=n, east_m=e, down_m=-1.2, vn=vn), goal, None, pic, 0.05, now)[0]
    assert step(1.45, 0.4, 0.0).phase == "fly"
    c = step(1.55, 0.4, 0.5)
    assert c.phase == "arrived" and c.vx == pytest.approx(0.24) and p.spot == pytest.approx((1.79, 0.0))  # 0.6 s x 0.4 m/s further
    assert abs(step(1.79, 0.0, 1.5).vx) < 0.01
    c = step(1.65, 0.0, 3.0, e=0.1)  # drifted
    assert c.phase == "arrived" and c.vx == pytest.approx(0.14) and c.vy == pytest.approx(-0.1)  # as many m/s as it is m away
    assert math.hypot(step(1.0, 0.0, 3.5).vx, 0.0) == pytest.approx(0.5)  # but 0.5 at most


def test_a_wrong_speed_does_not_move_the_spot_far():
    p = F.Pilot(_args(), CAM)
    p.step(VehicleState(north_m=1.7, down_m=-1.2, vn=3.0), np.array([2.0, 0.0, -1.2]), None, np.full((90, 160), 9.0, np.float32), 0.05, 0.0)
    assert p.spot == pytest.approx((2.1, 0.0), abs=0.003)  # at most 0.4 m
