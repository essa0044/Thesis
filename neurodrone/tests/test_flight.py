"""neurodrone/flight.py: the mission loop's parts, the same in Gazebo and on the real drone."""
import argparse
import math
import os
import sys
import threading
import time
import types

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone import flight as F, mission as M  # noqa: E402
from neurodrone.gz_camera import DEPTH_CAM, RGB_CAM  # noqa: E402
from neurodrone.telemetry import NullLogger  # noqa: E402
from neurodrone.types import VehicleState  # noqa: E402
from neurodrone.vehicle import Px4Vehicle  # noqa: E402


def _args(**kw):
    a = dict(consensus_need=2, consensus_window=3, consensus_tol=1.5, max_side=896, ollama="x", model="m", instruction="the red box",
             standoff=1.5, save_frames=None, vlm_period=0.01, alt=2.0, vmax=1.0, radius=0.8, stop_dist=1.2, ttc=2.0, guard_confirm=2,
             no_avoid=False, avoid_angle=30.0, avoid_speed=0.5, search_yaw=20.0, search="sweep")
    a.update(kw)
    return argparse.Namespace(**a)


# ---------------------------------------------------------------- PX4's mode and the age of its position
def test_vehicle_state_tells_mode_and_age():
    import asyncio
    v = Px4Vehicle()
    v._FlightMode = types.SimpleNamespace(OFFBOARD="off")
    pos = types.SimpleNamespace(position=types.SimpleNamespace(north_m=1, east_m=2, down_m=-1), velocity=types.SimpleNamespace(north_m_s=0, east_m_s=0, down_m_s=0))
    s = asyncio.run(v.get_state())
    assert s.mode == "" and math.isinf(s.pos_age_s)
    v._on_mode(types.SimpleNamespace(name="LAND"))
    v._on_pos(pos)
    s = asyncio.run(v.get_state())
    assert s.mode == "LAND" and s.pos_age_s < 0.1 and not s.engaged


# ---------------------------------------------------------------- the control step = the loop that flew the simulated series
class _OldLoop:
    """The control step of scripts/sim_mission.py as it was until 26 Dec 2026 (commit 8e39268), kept as the reference."""

    def __init__(self, a):
        self.a = a
        self.searcher = (None if not a.search_yaw else M.ActiveSearcher(max_rate=a.search_yaw) if a.search == "active"
                         else M.Searcher(max_rate=a.search_yaw))
        self.watchdog = M.DepthWatchdog()
        self.avoider = M.Avoider(max_angle_deg=a.avoid_angle, speed=a.avoid_speed)
        self.confirm = M.GuardConfirm(a.guard_confirm)

    def step(self, s, goal, last, depth, dage, now):
        a = self.a
        cmd = M.steer(goal, s, vmax=a.vmax)
        if self.watchdog.update(depth, s.north_m, s.east_m):
            dage = float("inf")
        if a.no_avoid:
            g = M.guard(depth, DEPTH_CAM, np.array([cmd.vx, cmd.vy, 0.0]), dage, radius_m=a.radius, stop_dist_m=a.stop_dist, ttc_s=a.ttc,
                        att_deg=(s.roll_deg, s.pitch_deg))
            g = self.confirm(g, depth)
            cmd = M.apply_guard(cmd, g)
        else:
            cmd, g = self.avoider.step(cmd, depth, DEPTH_CAM, dage, now, radius_m=a.radius, stop_dist_m=a.stop_dist, ttc_s=a.ttc,
                                       att_deg=(s.roll_deg, s.pitch_deg), confirm=self.confirm)
        turning = False
        if cmd.phase == "search" and a.search_yaw:
            yr, note = self.searcher.step(s.yaw_deg, now, last)
            cmd = M.Command(0, 0, M.hold_altitude(s.down_m, a.alt), yr, "search", note)
            turning = abs(yr) > 0.5
        elif cmd.phase == "search":
            cmd = M.Command(0, 0, M.hold_altitude(s.down_m, a.alt), 0.0, "search", cmd.note)
        return cmd, g, turning


@pytest.mark.parametrize("kw", [dict(), dict(search="active"), dict(no_avoid=True), dict(search_yaw=0.0)])
def test_the_control_step_did_not_change(kw):
    a, rng = _args(**kw), np.random.default_rng(3)
    old, new = _OldLoop(a), F.Pilot(a, DEPTH_CAM)
    goal, last, pic, phases, blocked = None, {}, None, set(), 0
    yaw = 0.0
    for k in range(1500):
        now = 0.05 * k
        if k % 2 == 0:
            pic = np.full((480, 640), rng.uniform(4, 9), np.float32)
            if rng.random() < 0.4:
                u = int(rng.integers(0, 560))
                pic[:, u:u + 80] = rng.uniform(0.8, 4)
        if k % 40 == 0:
            goal = None if rng.random() < 0.5 else np.array([rng.uniform(-6, 6), rng.uniform(-6, 6), -2.0])
            last = dict(found=bool(rng.random() < 0.3), box=[0.4, 0.4, 0.6, 0.6], t_capture=now, yaw_capture=yaw)
        s = VehicleState(north_m=0.02 * k % 5, east_m=0.0, down_m=-2 + rng.normal(0, 0.05), yaw_deg=yaw, roll_deg=rng.normal(0, 3), pitch_deg=rng.normal(0, 5))
        age = float("inf") if rng.random() < 0.02 else 0.05
        r_old, r_new = old.step(s, goal, last, pic, age, now), new.step(s, goal, last, pic, age, now)
        assert r_old == r_new
        phases.add(r_new[0].phase)
        blocked += r_new[1].blocked
        yaw = (yaw + 0.05 * r_new[0].yaw_rate + 180) % 360 - 180
    assert {"fly", "turn", "search", "blocked"} <= phases and blocked > 20


def test_real_drone_settings_reach_the_guard():
    a = _args(min_measured=0.2, yaw_rate=20.0, no_avoid=True)
    p = F.Pilot(a, DEPTH_CAM)
    goal, empty = np.array([5.0, 0, -2.0]), np.full((480, 640), np.nan, np.float32)
    for k in range(3):
        cmd, g, _ = p.step(VehicleState(down_m=-2.0), goal, {}, empty + k * 0, 0.05, 0.05 * k)
    assert g.blocked and "measured" in g.reason and cmd.vx == 0
    cmd, _, _ = p.step(VehicleState(down_m=-2.0, yaw_deg=120.0), goal, {}, empty, 0.05, 1.0)
    assert cmd.phase == "turn" and cmd.yaw_rate == -20.0  # slower than the simulation's 30 deg/s: turning is hard for the VIO


# ---------------------------------------------------------------- the VLM's thread
class Cams:
    def __init__(self, cam=None, depth_cam=None):
        if cam is not None:
            self.cam, self.depth_cam = cam, depth_cam

    def rgb(self):
        return np.zeros((108, 192, 3), np.uint8), 0.0

    def depth(self):
        d = np.full((480, 640), 8.0, np.float32)
        d[230:250, 300:314] = 5.0  # a chair frame: a third of the box is the object, the rest the wall behind
        return d, 0.0


def _wait(cond, s=5.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < s:
        time.sleep(0.01)
    return cond()


def test_an_answer_from_before_the_loss_is_thrown_away(monkeypatch):
    go, asked = threading.Event(), []

    def slow(*_a, **_k):
        asked.append(time.monotonic())
        go.wait(5)
        return '{"found": true, "box": [440, 420, 560, 580]}', 0.5
    monkeypatch.setattr(F, "ask_ollama", slow)
    log = types.SimpleNamespace(rows=[], log=lambda kind, **kw: log.rows.append((kind, kw)))
    w = F.VlmWorker(_args(), Cams(), lambda: VehicleState(down_m=-2.0), log)
    w.goal, w.last = np.array([1.0, 0, -2]), dict(found=True)
    w.cons.add(np.array([1.0, 0, -2]))
    w.start()
    assert _wait(lambda: asked)
    t = time.monotonic()
    w.forget()
    assert w.goal is None and w.last == {} and w.cons.hist == [] and w.release_t >= t
    go.set()
    assert _wait(lambda: any(k == "vlm_dropped" for k, _ in log.rows))
    assert w.cons.hist == [] or len(asked) > 1  # the old answer is not in the vote
    assert _wait(lambda: w.goal is not None)  # two new answers make a new goal
    w.stop = True
    w.join(timeout=5)
    assert len(asked) >= 3


def test_goal_from_the_real_cameras_own_numbers(monkeypatch):
    monkeypatch.setattr(F, "ask_ollama", lambda *_a, **_k: ('{"found": true, "box": [440, 420, 560, 580]}', 0.1))
    cam = M.Pinhole(1280, 720, math.radians(69.4))

    def goal(cams, **kw):
        w = F.VlmWorker(_args(**kw), cams, lambda: VehicleState(down_m=-2.0), NullLogger())
        w.start()
        assert _wait(lambda: w.goal is not None)
        w.stop = True
        w.join(timeout=5)
        return w.goal
    g = goal(Cams(cam, DEPTH_CAM), box_q=20.0, cam_offset=(0.0, 0.0, 0.0))
    assert abs(g[0] - 3.5) < 0.05  # near percentile: the chair at 5 m, 1.5 m short of it, no camera offset
    g = goal(Cams(), box_q=50.0)
    assert abs(g[0] - (8.0 + 0.12 - 1.5)) < 0.05  # as in the simulation: the median, Gazebo's cameras


def test_altitude_of_the_goal_follows_the_new_reference(monkeypatch):
    monkeypatch.setattr(F, "ask_ollama", lambda *_a, **_k: ('{"found": true, "box": [440, 420, 560, 580]}', 0.1))
    w = F.VlmWorker(_args(alt=1.2), Cams(), lambda: VehicleState(down_m=-2.0), NullLogger())
    w.alt = 1.9  # after a jump of the height the drone keeps the height it has
    w.start()
    assert _wait(lambda: w.goal is not None)
    w.stop = True
    w.join(timeout=5)
    assert w.goal[2] == pytest.approx(-1.9)


# ---------------------------------------------------------------- when to go on, wait, land or let go
def _rules(**kw):
    return F.Rules(lost_land_s=1.0, not_ok_land_s=4.0, max_breaks=3, apart_m=0.5, apart_s=1.0, **kw)


FINE = dict(mode="OFFBOARD", fresh=True, vio_ok=True, gone_s=0.02, breaks=0, apart=0.05)


def test_rules_go_wait_and_land():
    r = _rules()
    assert r.step(0.0, **FINE)[0] == "go"
    assert r.step(0.1, **{**FINE, "vio_ok": False, "gone_s": 0.6, "breaks": 1})[0] == "wait"
    act, why = r.step(0.6, **{**FINE, "vio_ok": False, "gone_s": 1.1, "breaks": 1})
    assert act == "land" and "1.1 s" in why
    assert _rules().step(0, **{**FINE, "breaks": 4})[0] == "land"
    assert _rules().step(0, **{**FINE, "breaks": 3})[0] == "go"


def test_positions_that_arrive_but_are_not_trusted():
    r = _rules()
    bad = {**FINE, "vio_ok": False, "breaks": 1}  # tracking lost, positions still flow
    assert r.step(0.0, **bad)[0] == "wait" and r.step(3.9, **bad)[0] == "wait"
    assert r.step(4.1, **bad)[0] == "land"
    r = _rules()
    r.step(0.0, **bad)
    r.step(2.0, **FINE)
    assert r.step(5.0, **bad)[0] == "wait"  # the count starts anew


def test_px4_going_its_own_way():
    assert _rules().step(0, **{**FINE, "mode": "LAND"})[0] == "land"  # and stays landed: PX4 alone would return to OFFBOARD
    assert _rules().step(0, **{**FINE, "mode": "RETURN_TO_LAUNCH"})[0] == "land"
    act, why = _rules().step(0, **{**FINE, "mode": "HOLD"})
    assert act == "leave" and "HOLD" in why  # somebody pressed it: the drone is his
    assert _rules().step(0, **{**FINE, "mode": "POSCTL"})[0] == "leave"
    assert _rules().step(0, allowed=("TAKEOFF", "HOLD"), **{**FINE, "mode": "TAKEOFF"})[0] == "go"
    assert _rules().step(0, **{**FINE, "fresh": False})[0] == "land"


def test_px4_and_the_vio_disagree():
    r = _rules()
    apart = {**FINE, "apart": 0.7}
    assert r.step(0.0, **apart)[0] == "go" and r.step(0.9, **apart)[0] == "go"
    act, why = r.step(1.1, **apart)
    assert act == "land" and "0.7 m" in why
    r = _rules()
    r.step(0.0, **apart)
    r.step(0.5, **FINE)
    assert r.step(1.2, **apart)[0] == "go"
    assert _rules().step(0, **{**FINE, "apart": None})[0] == "go"  # nothing to compare


def test_the_vio_came_back_with_another_heading():
    """After a loss it can begin again with new axes. PX4 takes its position at once, but keeps its own heading for good if the two are more than about 45 degrees
    apart: every correction then goes the wrong way, and the drone flies off, while both agree about the position."""
    r = _rules()
    back = {**FINE, "vio_ok": False, "breaks": 1}  # it is back, but has not proved itself for a second yet
    assert r.step(0.0, askew=(90.0, 0.5), **back)[0] == "wait"  # one look can be wrong
    act, why = r.step(0.4, askew=(90.0, 0.5), **back)
    assert act == "land" and "90 deg" in why and "heading" in why
    r = _rules()
    assert r.step(0.0, askew=(12.0, 0.5), **FINE)[0] == "go" and r.step(5.0, askew=(12.0, 0.5), **FINE)[0] == "go"  # PX4 follows such a one
    r.step(5.1, askew=(20.0, 0.5), **FINE)
    r.step(5.2, askew=(3.0, 0.5), **FINE)
    assert r.step(5.6, askew=(20.0, 0.5), **FINE)[0] == "go"  # the count starts anew
    assert _rules().step(0, askew=None, **FINE)[0] == "go"


def test_the_vios_axes_are_not_level():
    """8 degrees: 14 cm lower for every metre flown "level"."""
    r = _rules()
    assert r.step(0.0, askew=(0.0, 8.0), **FINE)[0] == "go" and r.step(0.9, askew=(0.0, 8.0), **FINE)[0] == "go"  # a jerk lasts shorter
    act, why = r.step(1.1, askew=(0.0, 8.0), **FINE)
    assert act == "land" and "8 deg" in why and "level" in why


def test_how_the_directions_differ():
    rad = math.radians
    s = VehicleState(yaw_deg=-175.0, roll_deg=2.0, pitch_deg=-3.0)
    turned, tilted = F.askew_deg(s, (rad(2), rad(-3), rad(175)))
    assert turned == pytest.approx(10.0) and tilted == pytest.approx(0.0, abs=1e-5)
    turned, tilted = F.askew_deg(VehicleState(yaw_deg=90.0), (0.0, rad(8), rad(90)))
    assert turned == pytest.approx(0.0) and tilted == pytest.approx(8.0)
    assert F.askew_deg(VehicleState(pitch_deg=8.0), (rad(8), 0.0, 0.0))[1] == pytest.approx(11.3, abs=0.1)


def test_distance_between_px4_and_the_vio():
    """The VIO tells where the CAMERA is; PX4 where the drone's centre is."""
    s = VehicleState(north_m=2.0, east_m=1.0, down_m=-1.0, yaw_deg=90.0)
    cam = (0.2, 0.0, -0.05)  # 20 cm in front: at yaw 90 that is to the east
    assert F.apart_m(s, (2.0, 1.2, -1.05), cam) == pytest.approx(0.0, abs=1e-6)
    assert F.apart_m(s, (2.5, 1.2, -1.05), cam) == pytest.approx(0.5, abs=1e-6)
    assert F.apart_m(s, None, cam) is None


# ---------------------------------------------------------------- the real drone: hovering on a spot, going around in time
def _look(p, s, goal=None, z=9.0, now=0.0, last=None, pic=None):
    pic = np.full((360, 640), z, np.float32) if pic is None else pic
    return p.step(s, goal, last or {}, pic, 0.05, now)


def test_hovering_goes_back_to_its_spot():
    """Zero speed is no place: in PX4's simulator the drone crept from 1.2 to 0.6 m towards the pole that had stopped it."""
    p = F.Pilot(_args(hold="spot", search_yaw=0.0), DEPTH_CAM)
    c, _, _ = _look(p, VehicleState(down_m=-2.0, yaw_deg=90.0))
    assert c.vx == 0 and c.vy == 0
    c, _, _ = _look(p, VehicleState(north_m=0.3, east_m=0.0, down_m=-2.0, yaw_deg=90.0), now=0.05)  # drifted to the north = its left
    assert abs(c.vx) < 1e-6 and c.vy == pytest.approx(0.3)  # back to the right, as many m/s as it is m away
    c, _, _ = _look(p, VehicleState(north_m=0.0, east_m=0.02, down_m=-2.0, yaw_deg=90.0), now=0.1)
    assert c.vx == 0 and c.vy == 0  # 2 cm are nothing
    p.new_spot()
    c, _, _ = _look(p, VehicleState(north_m=0.3, down_m=-2.0, yaw_deg=90.0), now=0.15)
    assert c.vx == 0 and c.vy == 0
    c, _, _ = _look(p, VehicleState(north_m=3.0, down_m=-2.0, yaw_deg=90.0), now=0.2)  # so far cannot be a drift
    assert c.vx == 0 and c.vy == 0


def test_the_spot_after_a_stop_is_where_the_stop_began():
    p = F.Pilot(_args(hold="spot", no_avoid=True, vmax=0.5), DEPTH_CAM)
    goal = np.array([6.0, 0.0, -2.0])
    for k in range(3):
        c, g, _ = _look(p, VehicleState(north_m=0.01 * k, down_m=-2.0), goal, z=1.1, now=0.05 * k)
    assert g.blocked and c.phase == "blocked"
    c, _, _ = _look(p, VehicleState(north_m=0.32, down_m=-2.0), goal, z=0.8, now=1.0)  # rolled on by 0.3 m while braking
    assert c.phase == "blocked" and -0.35 <= c.vx < -0.25
    c, _, _ = _look(p, VehicleState(north_m=0.02, down_m=-2.0), goal, z=9.0, now=2.0)
    assert c.phase == "fly" and c.vx > 0.4  # free again


def _pole(ahead, side=0.0, cam=DEPTH_CAM, r=0.1):
    d = np.full((cam.height, cam.width), 9.0, np.float32)
    u0, u1 = (int(cam.pixel(np.array([ahead, y, 0.0]))[0]) for y in (side - r, side + r))
    d[:, max(0, u0):u1 + 1] = ahead
    return d


def test_going_around_starts_before_it_is_too_late():
    """At 0.5 m/s the guard stops at 1.2 m. From there no direction within 30 degrees is free of a pole for a tube of 0.8 m radius
    (1.2 m x sin 30 = 0.6 m): the drone would stand there for ever (PX4's simulator, 26 Dec 2026). It has to turn off at 2.5 m."""
    goal, s = np.array([8.0, 0.0, -2.0]), VehicleState(down_m=-2.0)
    old = F.Pilot(_args(vmax=0.5), DEPTH_CAM)
    assert [_look(old, s, goal, pic=_pole(2.3, 0.1), now=0.05 * k)[0].phase for k in range(4)] == ["fly"] * 4
    assert [_look(old, s, goal, pic=_pole(1.1, 0.1), now=1 + 0.05 * k)[0].phase for k in range(4)][-1] == "blocked"
    new = F.Pilot(_args(vmax=0.5, avoid_start=2.5), DEPTH_CAM)
    c = [_look(new, s, goal, pic=_pole(2.3, 0.1), now=0.05 * k)[0] for k in range(4)]
    assert c[0].phase == "fly" and c[-1].phase == "avoid" and abs(c[-1].vy) > 0.1 and c[-1].vx > 0  # after two pictures
    target = F.Pilot(_args(vmax=0.5, avoid_start=2.5), DEPTH_CAM)  # the goal is 1 m ahead, the target itself 1.4 m behind it
    c = [_look(target, s, np.array([1.0, 0.0, -2.0]), pic=_pole(2.4, 0.0), now=0.05 * k)[0] for k in range(4)]
    assert c[-1].phase == "fly"  # nothing to go around: it does not want to go there
    wall = F.Pilot(_args(vmax=0.5, avoid_start=2.5), DEPTH_CAM)
    c = [_look(wall, s, goal, z=2.3, now=0.05 * k)[0] for k in range(4)]
    assert c[-1].phase == "fly"  # nowhere to go: on until the guard stops
