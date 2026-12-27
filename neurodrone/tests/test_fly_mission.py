"""neurodrone/preflight.py and scripts/fly_mission.py without a drone: the check before arming, and whole flights of a point mass
with failures on purpose (the same flights with PX4: scripts/sim_flight_tests.py)."""
import asyncio
import math
import os
import socket
import sys
import time
import types

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import fly_mission as fm  # noqa: E402

from neurodrone import flight as F, mission as M, preflight as P  # noqa: E402
from neurodrone.types import VehicleState  # noqa: E402
from neurodrone.vio_feed import VioWatch  # noqa: E402

CAM = M.Pinhole(1280, 720, math.radians(69.4))
DEP = M.Pinhole(640, 360, 1.56)

GOOD = dict(color_age=0.1, depth_age=0.05, measured=0.9, vio_hz=59.0, vio_gap=0.03, vio_ok=True, vio_lag_ms=62.0, vio_still_m=0.01,
            px4=True, mode="HOLD", armed=False, apart=0.05, askew=(0.6, 0.4), params=[], ev_delay=60.0, cam_offset=(0.15, 0.0, 0.05), fence=True, battery=0.9,
            vlm_s=4.7, vlm_text='{"found": false}', ram_free_mb=1200, disk_free_gb=100.0, wifi=False, priority=True)


def _bad(mode, **kw):
    return {c.name for c in P.judge({**GOOD, **kw}, mode, vlm=True) if c.level == "NO"}


def test_everything_fine_is_go():
    for mode in ("hover", "line", "square", "mission", "bench", "carry"):
        assert _bad(mode) == set()


@pytest.mark.parametrize("name, kw", [
    ("camera", dict(color_age=2.0)), ("camera", dict(depth_age=float("inf"))), ("VIO", dict(vio_hz=31.0)), ("VIO", dict(vio_ok=False)),
    ("VIO", dict(vio_gap=0.4)), ("VIO at rest", dict(vio_still_m=0.12)), ("VIO's age", dict(vio_lag_ms=130.0)), ("VIO's age", dict(vio_lag_ms=250.0, ev_delay=250.0)),
    ("heading", dict(askew=(90.0, 0.4))), ("level", dict(askew=(0.6, 8.0))),
    ("PX4", dict(px4=False)), ("PX4 follows the VIO", dict(apart=0.6)), ("PX4 follows the VIO", dict(apart=None)),
    ("PX4's settings", dict(params=[("COM_OBL_RC_ACT", 4, 0, "differs", "")])), ("battery", dict(battery=0.3)),
    ("VLM", dict(vlm_s=None)), ("memory", dict(ram_free_mb=200)), ("disk", dict(disk_free_gb=0.5))])
def test_each_fault_keeps_the_drone_on_the_ground(name, kw):
    assert name in _bad("mission", **kw)


def test_what_does_not_matter_everywhere():
    assert _bad("carry", vio_still_m=0.3, battery=None, apart=0.1) == set()  # carried by hand
    assert _bad("bench", battery=0.3) == set()  # nothing flies
    assert _bad("carry", px4=None, apart=None, askew=None, params=None, ev_delay=None, battery=None) == set()  # without a Pixhawk
    assert not {c.name for c in P.judge({**GOOD, "vlm_s": None}, "hover", vlm=False) if c.level == "NO"}  # hover without the VLM
    warn = {c.name for c in P.judge({**GOOD, "wifi": True, "fence": False, "measured": 0.1, "priority": False}, "mission", vlm=True) if c.level == "warn"}
    assert warn == {"Wi-Fi", "fence", "depth", "VLM's priority"}


def test_nobody_arms_without_a_battery():
    """With the USB cable in, PX4 v1.17.0 skips its power check and arms without a battery; whoever plugs one in then has turning motors (powerCheck.cpp, found on 27 Dec 2026)."""
    assert _bad("bench", battery=None) == {"battery"} == _bad("hover", battery=None)
    text = next(c.text for c in P.judge({**GOOD, "battery": None}, "bench", vlm=False) if c.name == "battery")
    assert "battery" in text and "first" in text


def test_what_px4_says_about_the_battery():
    """PX4 reports -1 when none is connected, and nothing at all in the first second: both are not 100 %."""
    from neurodrone.vehicle import Px4Vehicle
    v = Px4Vehicle()
    assert v.battery() is None
    for said, want in ((-1.0, None), (float("nan"), None), (87.0, 0.87), (0.0, 0.0), (-1.0, None)):
        v._on_batt(type("B", (), {"remaining_percent": said})())
        assert v.battery() == (want if want is None else pytest.approx(want))


def test_30_pictures_per_second_may_fly():
    """The way out when VIO and VLM do not fit together at 60 per second (jetson/README.md, stage 6a): --min-hz must also count for GO / NO GO."""
    slow = {**GOOD, "vio_hz": 29.0}
    a = fm.arguments(["mission", "--instruction", "x", "--min-hz", "22"])
    assert not [c for c in P.judge(slow, "mission", vlm=True, lim=fm.limits(a)) if c.level == "NO"]
    assert [c.name for c in P.judge(slow, "mission", vlm=True, lim=fm.limits(fm.arguments(["hover"]))) if c.level == "NO"] == ["VIO"]


def test_hovering_with_the_vlm_goes_on_asking():
    """This hover decides whether VIO and VLM fit together in flight. After two answers about the box in front of it, "search" would never ask again."""
    assert fm.arguments(["hover", "--instruction", "x"]).vlm_when == "always" and fm.arguments(["bench", "--propellers-off", "--instruction", "x"]).vlm_when == "always"
    assert fm.arguments(["mission", "--instruction", "x"]).vlm_when == "search" and fm.arguments(["carry", "--instruction", "x"]).vlm_when == "search"
    assert fm.arguments(["hover", "--instruction", "x", "--vlm-when", "search"]).vlm_when == "search"


def test_a_leftover_program_holds_the_door():
    """After the bench test "it hangs" (pkill -STOP) the old program is still there."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    a = types.SimpleNamespace(flight_port=s.getsockname()[1])
    with pytest.raises(SystemExit) as e:
        fm.open_feed(a, None)
    assert "pkill -9 -f fly_mission" in str(e.value)
    s.close()


# ---------------------------------------------------------------- whole flights
class Drone:
    """A point mass that obeys at once, with PX4's modes: 5 times faster than life."""
    SPEEDUP = 5.0

    def __init__(self):
        self.s = VehicleState(mode="HOLD", battery_frac=0.9)
        self.v, self.t, self.calls, self.down_since, self.refuse_land = (0, 0, 0, 0), None, [], None, 0
        self.cable, self.t_first = None, None  # cable: since when it is pulled
        self.bench = False
        self.on_the_table = False  # PX4 does not notice that it "landed": the motors go on until a person disarms
        self.floor = 0.0  # where it stands, down from the VIO's zero
        self.spool_up, self.t_up = 0.0, 0.0  # s between the order to take off and the lift-off (PX4: 4)

    def now(self):
        return time.monotonic()

    async def get_state(self):
        t = self.now()
        dt = 0 if self.t is None else (t - self.t) * self.SPEEDUP
        self.t, s = t, self.s
        if self.t_first is None:
            self.t_first, s.down_m = t, self.floor
        if s.mode == "TAKEOFF" and t < self.t_up:
            pass
        elif s.mode == "TAKEOFF":  # PX4 climbs by so much from where it stands
            s.down_m = max(self.floor - self.alt, s.down_m - 0.8 * dt)
            if s.down_m <= self.floor - self.alt + 1e-6:
                s.mode = "HOLD"
        elif s.mode == "LAND":
            s.down_m = min(self.floor, s.down_m + 0.7 * dt)
            if s.down_m >= self.floor and s.armed and not self.on_the_table:
                s.armed = False
        elif s.mode == "OFFBOARD":
            vx, vy, vz, yr = self.v
            y = math.radians(s.yaw_deg)
            s.north_m += (vx * math.cos(y) - vy * math.sin(y)) * dt
            s.east_m += (vx * math.sin(y) + vy * math.cos(y)) * dt
            s.down_m += vz * dt
            s.yaw_deg = (s.yaw_deg + yr * dt + 180) % 360 - 180
        s.alt_m, s.in_air, s.engaged = -s.down_m, s.down_m < self.floor - 0.1, s.mode == "OFFBOARD"
        s.pos_age_s = 0.0 if self.cable is None else self.SPEEDUP * (t - self.cable)
        return VehicleState(**vars(s))

    async def arm(self, wait_s=0.0):
        self.calls.append("arm")
        assert self.s.mode == ("OFFBOARD" if self.bench else "HOLD")
        self.s.armed = True

    async def ready_to_arm(self):
        self.calls.append("ready")
        self.s.mode = "HOLD"

    async def takeoff(self, alt):
        self.calls.append("takeoff")
        self.alt, self.s.mode, self.t_up = alt, "TAKEOFF", self.now() + self.spool_up

    async def start_offboard(self):
        self.calls.append("offboard")
        self.s.mode = "OFFBOARD"

    async def send_velocity(self, c):
        if self.cable is not None:
            raise RuntimeError("StatusCode.UNAVAILABLE")  # the link has ended, and MAVSDK's server with it
        self.v = (c.vx, c.vy, c.vz, c.yaw_rate)

    async def land(self):
        self.calls.append("land")
        if self.refuse_land:
            self.refuse_land -= 1
            raise RuntimeError("COMMAND_DENIED")
        self.s.mode = "LAND"

    async def disarm(self):
        self.calls.append("disarm")
        if self.s.down_m < self.floor - 0.05:
            raise RuntimeError("COMMAND_DENIED_NOT_LANDED")
        self.s.armed = False

    def release(self):
        self.calls.append("release")


class Eyes:
    """Sees a box 5 m ahead of the start and a wall at 9 m."""

    def __init__(self, drone):
        self.cam, self.depth_cam, self.d = CAM, DEP, drone

    def rgb(self):
        return np.zeros((72, 128, 3), np.uint8), 0.0

    def depth(self):
        z = np.full((360, 640), max(0.5, 9.0 - self.d.s.north_m), np.float32)
        return z, 0.02


class Feed:
    def __init__(self, drone):
        self.d, self.t0 = drone, time.monotonic()
        self.watch = types.SimpleNamespace(breaks=[], ok=lambda: self._ok, gone_s=lambda: self._gone)
        self._ok, self._gone, self.turned, self.nose = True, 0.01, 0.0, 0.0

    @property
    def rpy(self):
        s = self.d.s
        return math.radians(s.roll_deg), math.radians(s.pitch_deg + self.nose), math.radians(s.yaw_deg + self.turned)

    def position(self):
        return self.d.s.north_m, self.d.s.east_m, self.d.s.down_m


def _fly(mode, plan=None, answer=None, monkeypatch=None, drone=None, floor=0.0, **kw):
    """plan(flight, drone, feed, elapsed) is asked 50 times per second and may break things."""
    argv = [mode, "--start", "now", "--alt", "1.0", "--no-link", "--out", "/tmp/nd_test_flight", "--max-time", "20"] + (
        ["--instruction", "the red box"] if mode == "mission" else []) + [x for k, v in kw.items() for x in (["--" + k.replace("_", "-")] + ([] if v is True else [str(v)]))]
    a = fm.arguments(argv)
    a.hover_s, a.vlm_period = 0.2, 0.0
    a.cam_offset = (0.0, 0.0, 0.0)
    drone = drone or Drone()
    drone.bench, drone.floor = mode == "bench", floor
    feed, said = Feed(drone), []
    log = types.SimpleNamespace(rows=[], log=lambda kind, **f: log.rows.append((kind, f)))
    if monkeypatch is not None:
        def ask(*_a, **_k):
            time.sleep(0.15)
            n = drone.s.north_m
            w = 0.5 / max(0.5, 5 - n) * CAM.f / 1280 * 1000  # a 0.5 m wide box 5 m ahead of the start
            return (answer or (lambda: '{"found": true, "box": [%d, 450, %d, 550]}' % (500 - w / 2, 500 + w / 2)))(), 0.15
        monkeypatch.setattr(F, "ask_ollama", ask)

    async def go():
        fl = fm.Flight(a, drone, Eyes(drone), feed, log, said.append)

        async def meddle():
            t0 = time.monotonic()
            while plan is not None:
                plan(fl, drone, feed, time.monotonic() - t0)
                await asyncio.sleep(0.02)
        m = asyncio.create_task(meddle())
        await asyncio.wait_for(fl.bench() if mode == "bench" else fl.run(), 30)
        m.cancel()
        return fl
    fl = asyncio.run(go())
    return fl, drone, log.rows, said


def test_mission_reaches_the_box_and_lands(monkeypatch):
    # the depth picture shows the wall 9 m from the start, also inside the box: the goal lies 1.5 m short of the wall
    fl, d, rows, said = _fly("mission", monkeypatch=monkeypatch, vmax=1.0)
    assert fl.outcome == "arrived" and d.calls[:3] == ["arm", "takeoff", "offboard"] and not d.s.armed
    assert d.s.north_m == pytest.approx(7.5, abs=0.6)
    kinds = [k for k, _ in rows]
    assert "vlm_paused" in kinds and kinds.count("vlm") == 2  # not asked again on the way
    assert {f["phase"] for k, f in rows if k == "ctl"} >= {"search", "fly", "arrived"}


def test_a_lost_vio_throws_the_goal_away_and_the_search_starts_again(monkeypatch):
    seen = {}

    def plan(fl, d, feed, t):
        if fl.worker is not None and fl.worker.goal is not None and "t" not in seen and d.s.north_m > 1.0:
            seen.update(t=t, n=d.s.north_m)
            feed.watch.breaks.append((t, "tracking lost"))
            feed._ok = False
        if "t" in seen and t - seen["t"] > 0.5:
            feed._ok = True
    fl, d, rows, said = _fly("mission", plan, monkeypatch=monkeypatch, vmax=0.5)
    assert fl.outcome == "arrived"
    ctl = [f for k, f in rows if k == "ctl"]
    i = next(i for i, f in enumerate(ctl) if f["phase"] == "wait")
    assert ctl[i]["vx"] == 0 and ctl[i]["goal"] is None
    j = next(j for j in range(i, len(ctl)) if ctl[j]["phase"] != "wait")
    assert ctl[j]["phase"] == "search"  # not the old goal
    assert [k for k, _ in rows].count("vlm") == 4 and any("thrown away" in s for s in said)


def test_a_vio_that_stays_away_lands_the_drone(monkeypatch):
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD":
            seen = plan.__dict__.setdefault("t", t)
            feed._gone, feed._ok = t - seen, t - seen < 0.5
            if t - seen > 0.5 and not feed.watch.breaks:
                feed.watch.breaks.append((t, "no position"))
    fl, d, rows, _ = _fly("hover", plan, seconds=10)
    assert fl.outcome == "aborted" and "no position" in fl.why and not d.s.armed and "land" in d.calls


def test_landing_is_ordered_until_px4_does_it():
    def plan(fl, d, feed, t):
        d.refuse_land = 1 if "land" not in d.calls else d.refuse_land
    fl, d, _, _ = _fly("hover", plan, seconds=0.5)
    assert fl.outcome == "done" and d.calls.count("land") >= 2 and not d.s.armed


def test_motors_that_go_on_after_the_landing(monkeypatch):
    """Without VIO and without barometer PX4 has no height, does not notice the ground and keeps the motors near hover thrust (its own simulator, 27 Dec 2026:
    3 flights in which both were gone). Only a person can end that, so he has to be told soon and what to look for."""
    monkeypatch.setattr(fm, "MOTORS_STILL_ON_S", 0.4)

    def plan(fl, d, feed, t):
        d.on_the_table = True
        if "land" in d.calls and d.s.down_m >= d.floor:
            seen = plan.__dict__.setdefault("t", t)
            d.s.armed = t - seen < 1.0  # the person at the emergency stop
    fl, d, _, said = _fly("hover", plan, seconds=0.5)
    told = [x for x in said if "motors are still on" in x]
    assert 2 <= len(told) <= 4 and all("on the ground" in x and "EMERGENCY STOP" in x for x in told) and not d.s.armed
    assert fm.MOTORS_STILL_ON_S == 0.4


def test_px4_taking_up_the_old_commands_again_is_landed_again():
    """PX4 v1.17: its own landing after a loss of the VIO ends as soon as the VIO is back, and it returns to OFFBOARD."""
    def plan(fl, d, feed, t):
        if d.calls.count("land") == 1 and d.s.mode == "LAND" and d.s.down_m > -0.8:
            d.s.mode = "OFFBOARD"
    fl, d, _, _ = _fly("hover", plan, seconds=0.5)
    assert d.calls.count("land") >= 2 and not d.s.armed


def test_px4s_own_landing_is_made_final():
    """PX4 lands by itself (radio lost, VIO lost): without an order of ours it would go back to OFFBOARD as soon as it may."""
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD" and "land" not in d.calls and d.s.down_m < -0.5:
            plan.__dict__.setdefault("t", t)
            if t - plan.t > 0.3:
                d.s.mode = "LAND"
    fl, d, _, _ = _fly("hover", plan, seconds=10)
    assert fl.outcome == "aborted" and "by itself" in fl.why and "land" in d.calls


def test_the_cable_to_the_pixhawk_is_pulled():
    """Nothing can be ordered any more; PX4 lands by itself. The program says so and ends instead of waiting for ever."""
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD" and d.cable is None and d.s.down_m < -0.5:
            d.cable = time.monotonic()
            d.refuse_land = 10 ** 6
    fl, d, _, said = _fly("hover", plan, seconds=10)
    assert fl.outcome == "aborted" and "no data from PX4" in fl.why and any("lands by itself" in s for s in said)
    assert any("EMERGENCY STOP" in s for s in said)  # QGroundControl's name for it in the air


def test_emergency_stop_ends_the_program():
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD" and d.s.down_m < -0.5:
            plan.__dict__.setdefault("t", t)
            if t - plan.t > 0.3:
                d.s.armed = False
    t0 = time.monotonic()
    fl, d, _, said = _fly("hover", plan, seconds=15)
    assert fl.outcome == "aborted" and "motors are off" in fl.why and time.monotonic() - t0 < 6 and "land" not in d.calls


def test_a_person_takes_over():
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD":
            plan.__dict__.setdefault("t", t)
            if t - plan.t > 0.5:
                d.s.mode = "HOLD"
                plan.held = t
        elif d.s.mode == "HOLD" and hasattr(plan, "held") and t - plan.held > 1.0:
            d.s.mode = "LAND"  # he lands with QGroundControl
    fl, d, rows, said = _fly("hover", plan, seconds=10)
    assert fl.outcome == "handed over" and "release" in d.calls and "land" not in d.calls and not d.s.armed
    assert any("HOLD" in s for s in said)


def test_second_flight_without_restarting_the_pixhawk(monkeypatch):
    """After a flight PX4 is back in OFFBOARD, on the ground, and refuses to arm there (seen in the simulator, 26 Dec 2026)."""
    init = Drone.__init__

    def after_a_flight(self):
        init(self)
        self.s.mode = "OFFBOARD"
    monkeypatch.setattr(Drone, "__init__", after_a_flight)
    fl, d, _, _ = _fly("hover", seconds=0.3)
    assert fl.outcome == "done" and d.calls[:2] == ["ready", "arm"]


def test_square_comes_back_to_the_start():
    fl, d, rows, _ = _fly("square", side=1.0, vmax=1.0)
    assert fl.outcome == "done" and math.hypot(d.s.north_m, d.s.east_m) < 0.25
    way = np.array([[f["n"], f["e"]] for k, f in rows if k == "ctl"])
    assert way[:, 0].max() > 0.75 and way[:, 1].max() > 0.75


def test_line_stops_at_the_wall():
    fl, d, rows, _ = _fly("line", dist=12.0, vmax=1.0, max_time=6)
    assert fl.outcome == "timeout" and 6.3 < d.s.north_m < 8.2  # the wall is at 9 m
    assert any(f["phase"] == "blocked" for k, f in rows if k == "ctl")


@pytest.mark.parametrize("floor", [0.75, 0.08, -0.3])
def test_the_height_counts_from_where_the_drone_stands(floor):
    """The VIO's zero is where the camera was when the VIO was started: on a table, or it has drifted since (independent review, 26 Dec 2026)."""
    up = []
    fl, d, rows, _ = _fly("hover", lambda fl, d, feed, t: up.append(d.floor - d.s.down_m), seconds=2.0, floor=floor)
    held = [floor - f["d"] for k, f in rows if k == "ctl"]
    assert fl.outcome == "done" and max(up) < 1.1 and held[-1] == pytest.approx(1.0, abs=0.1)


def test_a_square_at_the_height_above_the_floor():
    fl, _, rows, _ = _fly("square", side=1.0, vmax=1.0, floor=0.75)
    assert fl.outcome == "done" and [0.75 - f["d"] for k, f in rows if k == "ctl"][-1] == pytest.approx(1.0, abs=0.1)


def test_the_vio_comes_back_looking_elsewhere():
    """It begins again at zero with new axes: PX4 keeps its own heading, every correction goes the wrong way."""
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD":
            seen = plan.__dict__.setdefault("t", t)
            feed._gone, feed._ok = (0.7, False) if 0.2 < t - seen < 0.4 else (0.01, t - seen <= 0.2 or t - seen > 1.4)
            if t - seen >= 0.4:
                feed.turned = 90.0
    fl, d, _, _ = _fly("hover", plan, seconds=10)
    assert fl.outcome == "aborted" and "heading" in fl.why and plan.t is not None and not d.s.armed


# ---------------------------------------------------------------- between arming and the height
def _armed_by_a_person(then):
    """then(flight, drone, feed) happens 1 s after the arming, 1 s before the take-off would be ordered."""
    def plan(fl, d, feed, t):
        if t > 0.2 and not hasattr(plan, "t"):
            plan.t, d.s.armed = t, True
        elif hasattr(plan, "t") and t - plan.t > 1.0 and not hasattr(plan, "done"):
            plan.done = True
            then(fl, d, feed)
    return plan


@pytest.mark.parametrize("then, why", [
    (lambda fl, d, feed: fl.stop("stopped by hand"), "stopped by hand"),
    (lambda fl, d, feed: setattr(d.s, "armed", False), "disarmed"),
    (lambda fl, d, feed: setattr(feed, "_ok", False), "VIO")])
def test_the_two_seconds_after_arming(then, why):
    """Until the review the program looked away in these 2 s: it took off after Ctrl+C, and it ordered a take-off for a drone that had been disarmed again - which PX4
    remembers: the next arming would have made it jump up."""
    fl, d, _, _ = _fly("hover", _armed_by_a_person(then), start="qgc", seconds=1)
    assert fl.outcome == "not started" and why in fl.why
    assert "takeoff" not in d.calls and not d.s.armed


@pytest.mark.parametrize("height, by", [(0.0, "disarm"), (0.4, "land")])
def test_the_vio_is_lost_during_the_take_off(height, by):
    """Between the order and the lift-off lie about 4 s. PX4's Land lets the motors turn for 8 s more there; it takes a plain "motors off" only on the ground."""
    def plan(fl, d, feed, t):
        if d.s.mode == "TAKEOFF" and -d.s.down_m >= height:
            feed._ok = False
    d = Drone()
    d.spool_up = 1.0
    fl, d, _, _ = _fly("hover", plan, seconds=5, drone=d)
    assert fl.outcome == "aborted" and by in d.calls and not d.s.armed
    assert ("land" in d.calls) == (by == "land")


def test_a_person_takes_over_during_the_take_off():
    """With a gamepad. The program must let go here as well: else the link thinks that it has died, and lands the drone against his will."""
    def plan(fl, d, feed, t):
        if d.s.mode == "TAKEOFF" and d.s.down_m < -0.3:
            d.s.mode, plan.t = "POSCTL", t
        elif hasattr(plan, "t") and t - plan.t > 1.0:
            d.s.armed = False
    fl, d, _, said = _fly("hover", plan, seconds=5)
    assert fl.outcome == "handed over" and "release" in d.calls and "land" not in d.calls


@pytest.mark.parametrize("call", ["takeoff", "start_offboard", "ready_to_arm"])
def test_a_call_that_never_comes_back(call):
    d = Drone()

    async def never(*_a):
        d.calls.append(call)
        await asyncio.sleep(3600)
    if call == "ready_to_arm":
        d.s.mode = "OFFBOARD"  # as after a flight
    setattr(d, call, never)
    t0 = time.monotonic()
    fl, d, _, _ = _fly("hover", seconds=5, drone=d)
    assert fl.outcome in ("error", "not started") and time.monotonic() - t0 < 15
    assert not d.s.armed


def test_px4_is_not_left_in_the_mode_of_the_flight():
    """Left in TAKEOFF, the next arming, whoever does it and whatever for, would make the drone jump up."""
    def plan(fl, d, feed, t):
        if d.s.mode == "TAKEOFF" and d.s.down_m < -0.02:
            d.s.armed = False  # a person has disarmed
    fl, d, _, _ = _fly("hover", plan, seconds=5)
    assert fl.outcome == "aborted" and d.s.mode == "HOLD"


def test_the_cable_is_pulled_after_the_program_has_let_go():
    def plan(fl, d, feed, t):
        if d.s.mode == "OFFBOARD":
            plan.__dict__.setdefault("t", t)
            if t - plan.t > 0.3:
                d.s.mode = "HOLD"
        elif "release" in d.calls and d.cable is None:
            d.cable = time.monotonic()
    fl, d, _, said = _fly("hover", plan, seconds=10)  # d.s.armed stays: nothing is heard of it any more
    assert fl.outcome == "handed over" and any("no contact" in s for s in said)


def test_stopped_by_hand():
    fl, d, _, _ = _fly("hover", lambda fl, d, feed, t: fl.stop("Ctrl+C") if t > 1.5 else None, seconds=20)
    assert fl.outcome == "aborted" and "Ctrl+C" in fl.why and not d.s.armed


def test_on_the_bench_the_button_is_called_disarm():
    """QGroundControl shows EMERGENCY STOP only while the drone flies; on the ground the same place says DISARM. "Kill" is written nowhere."""
    fl, d, _, said = _fly("bench", propellers_off=True, seconds=0.5)
    assert fl.outcome == "done" and any("DISARM in QGroundControl" in s for s in said)
    assert not [s for s in said if "KILL" in s.upper() or "EMERGENCY" in s]


def test_on_the_bench_px4s_own_landing_is_ordered_once_more():
    """PX4 went to Land by itself (the VIO was taken away). If the program then says nothing more, the link takes it for dead after 0.5 s and lets no word of it
    through any more, also not the setting that has to be put back (PX4's simulator, 26 Dec 2026)."""
    def plan(fl, d, feed, t):
        d.on_the_table = True
        if t > 1.0 and "gone" not in d.calls:
            d.calls.append("gone")
            feed._ok, feed._gone, d.s.mode = False, 1.5, "LAND"
        if t > 2.5:
            d.s.armed = False  # DISARM in QGroundControl
    fl, d, _, _ = _fly("bench", plan, propellers_off=True, seconds=20)
    assert fl.outcome == "done" and d.calls[d.calls.index("gone"):].count("land") == 1


def test_the_cable_is_pulled_on_the_bench():
    """PX4 says nothing more, so "motors off" is never seen: the program must end all the same (it did not, also not with Ctrl+C)."""
    def plan(fl, d, feed, t):
        d.on_the_table = True
        if t > 1.0 and d.cable is None:
            d.cable, d.refuse_land = time.monotonic(), 10 ** 6
    fl, d, _, said = _fly("bench", plan, propellers_off=True, seconds=20)
    assert fl.outcome == "done" and "no contact" in fl.why and any("DISARM" in s for s in said[-2:])


def test_a_second_ctrl_c_ends_the_bench_test():
    def plan(fl, d, feed, t):
        d.on_the_table = True
        for at in (1.0, 2.0):
            if t > at and at not in plan.__dict__.setdefault("pressed", []):
                plan.pressed.append(at)
                fl.stop("stopped by hand")
    t0 = time.monotonic()
    fl, d, _, _ = _fly("bench", plan, propellers_off=True, seconds=20)
    assert fl.outcome == "done" and "stopped by hand" in fl.why and 1.5 < time.monotonic() - t0 < 6 and d.s.armed


class Settings:
    """PX4's settings, over a cable that may be pulled."""

    def __init__(self, limit, broken=False):
        self.p, self.broken, self.sets = {"COM_DISARM_PRFLT": limit}, broken, []

    async def get_param(self, name):
        if self.broken:
            raise RuntimeError("StatusCode.UNAVAILABLE")
        return self.p[name]

    async def set_param(self, name, value):
        if self.broken:
            raise RuntimeError("StatusCode.UNAVAILABLE")
        self.p[name] = value
        self.sets.append((name, value))


def test_the_time_limit_for_armed_motors_comes_back():
    """bench switches PX4's limit off ("armed for 10 s without a take-off: motors off"). The program killed or the cable pulled, as the bench test wants it: it stays off."""
    said = []
    left_off = Settings(-1.0)
    asyncio.run(fm.limit_back(left_off, said.append))
    assert left_off.p["COM_DISARM_PRFLT"] == 10.0 and len(said) == 1
    fine = Settings(10.0)
    asyncio.run(fm.limit_back(fine, said.append))
    assert fine.sets == [] and len(said) == 1
    asyncio.run(fm.limit_back(Settings(-1.0, broken=True), said.append))  # no traceback: one sentence, what happens next
    assert len(said) == 2 and "next start" in said[1]


def test_bench_needs_the_propellers_off():
    with pytest.raises(SystemExit):
        fm.arguments(["bench"])
    assert fm.arguments(["bench", "--propellers-off"]).mode == "bench"
    with pytest.raises(SystemExit):
        fm.arguments(["mission"])  # nothing to look for
    with pytest.raises(SystemExit):
        fm.arguments(["hover", "--no-px4"])


# ---------------------------------------------------------------- carried by hand
def test_carry_tells_the_person_what_the_drone_would_do():
    s = VehicleState()
    c = M.Command
    assert "right" in fm.what_to_do(c(0, 0, 0, 20.0, "search", "turning to +30 deg"), s, None)
    assert "left" in fm.what_to_do(c(0, 0, 0, -12.0, "turn"), s, np.array([3.0, 0, -1]))
    assert "hold still" in fm.what_to_do(c(0, 0, 0, 0, "search", "looking at +0 deg"), s, None).lower()
    t = fm.what_to_do(c(0.5, 0, 0, 0, "fly"), s, np.array([3.0, 0, -1]))
    assert "forward" in t and "3.0 m" in t
    assert "STOP" in fm.what_to_do(c(0, 0, 0, 0, "blocked", "obstacle 1.1 m ahead"), s, np.array([3.0, 0, -1]))
    assert "right" in fm.what_to_do(c(0.4, 0.2, 0, 0, "avoid", "going around right 20 deg"), s, np.array([3.0, 0, -1]))


def test_a_person_is_not_told_to_correct_every_degree():
    """The drone corrects its heading all the way; a person who tries that stands there and swings left and right (0.8 m before the goal, 26 Dec 2026)."""
    s, goal, c = VehicleState(), np.array([3.0, 0, -1]), M.Command
    assert "forward" in fm.what_to_do(c(0.5, 0, 0, 1.0, "fly"), s, goal) and "forward" in fm.what_to_do(c(0.5, 0, 0, -9.0, "fly"), s, goal)  # 6 degrees
    assert fm.what_to_do(c(0.4, 0, 0, 20.0, "fly"), s, goal).startswith("turn right")  # 13 degrees or more
    assert fm.what_to_do(c(0, 0, 0, 5.0, "search", "turning to +30 deg"), s, None).startswith("turn right")  # the last degrees to a new view


class Person(Drone):
    """Carries the camera and does what the program says, in its own words."""

    def __init__(self):
        super().__init__()
        self.s.mode, self.s.down_m, self.words = "", -1.2, ""

    def hears(self, text):
        if text.startswith(">> "):
            self.words = text[3:]

    async def get_state(self):
        t = self.now()
        dt = 0 if self.t is None else (t - self.t) * self.SPEEDUP
        self.t, s, y = t, self.s, math.radians(self.s.yaw_deg)
        turn = 20.0 * ("turn right" in self.words) - 20.0 * ("turn left" in self.words)
        s.yaw_deg = (s.yaw_deg + turn * dt + 180) % 360 - 180
        if self.words.startswith("walk forward"):
            s.north_m, s.east_m = s.north_m + 0.5 * math.cos(y) * dt, s.east_m + 0.5 * math.sin(y) * dt
        s.pos_age_s = 0.0
        return VehicleState(**vars(s))


def _carry(monkeypatch, plan=None, first=(), max_time=60):
    """first: what the VLM says before it sees the box, which is 5 m ahead of the start."""
    a = fm.arguments(["carry", "--no-px4", "--instruction", "the red box", "--out", "/tmp/nd_test_flight", "--max-time", str(max_time)])
    a.hover_s, a.vlm_period = 0.2, 0.0
    p, said, first = Person(), [], list(first)
    feed = Feed(p)

    def ask(*_a, **_k):
        time.sleep(0.15)
        if first:
            return first.pop(0), 0.15
        w = 0.5 / max(0.5, 5 - p.s.north_m) * CAM.f / 1280 * 1000
        return '{"found": true, "box": [%d, 450, %d, 550]}' % (500 - w / 2, 500 + w / 2), 0.15
    monkeypatch.setattr(F, "ask_ollama", ask)
    log = types.SimpleNamespace(rows=[], log=lambda kind, **f: log.rows.append((kind, f)))

    def say(text):
        said.append(text)
        p.hears(text)

    async def go():
        fl = fm.Flight(a, None, Eyes(p), feed, log, say)

        async def meddle():
            t0 = time.monotonic()
            while plan is not None:
                plan(fl, p, feed, time.monotonic() - t0)
                await asyncio.sleep(0.02)
        m = asyncio.create_task(meddle())
        await asyncio.wait_for(fl.carry(p.get_state), 80)
        m.cancel()
        return fl
    return asyncio.run(go()), p, log.rows, said


def test_a_person_who_does_what_it_says_arrives(monkeypatch):
    fl, p, rows, said = _carry(monkeypatch)
    assert fl.outcome == "arrived" and p.s.north_m == pytest.approx(7.5, abs=0.6)  # the depth picture shows the wall at 9 m, also inside the box
    assert any("walk forward" in x for x in said) and any("ARRIVED" in x for x in said) and not p.calls  # nothing is ever sent


def test_carried_and_the_lens_covered_for_a_moment(monkeypatch):
    seen = {}

    def plan(fl, p, feed, t):
        if fl.worker is not None and fl.worker.goal is not None and "t" not in seen and p.s.north_m > 1.0:
            seen["t"] = t
            feed.watch.breaks.append((t, "tracking lost"))
            feed._ok = False
        if "t" in seen and t - seen["t"] > 0.5:
            feed._ok = True
    fl, p, rows, said = _carry(monkeypatch, plan)
    assert fl.outcome == "arrived" and "t" in seen
    i = next(i for i, x in enumerate(said) if "not to be trusted" in x)
    assert any("hold still" in x for x in said[i:])  # searches again


def test_the_tape_is_asked_for():
    said = []
    for typed, metres in (("1.62", 1.62), ("1,62", 1.62), ("162", 1.62), ("", None)):
        assert fm.ask_tape(lambda _q: typed, said.append) == metres
    answers = iter(["about two", "2.1"])
    assert fm.ask_tape(lambda _q: next(answers), said.append) == 2.1 and "a number" in said[-1]


# ---------------------------------------------------------------- Wi-Fi off in the air, the tape after a flight, a note
def _radio(rows, state=("disabled", "enabled")):
    def switch(on):
        rows.append(on)
        return state[on]
    return switch


def test_the_wifi_is_off_in_the_air_and_on_again_afterwards(monkeypatch):
    """"The point is to use the drone without Wi-Fi": it goes off when a person has armed (before that he needs it to read GO), and the log shows it."""
    switched = []

    def plan(fl, d, feed, t):
        fl.radio = fl.radio or _radio(switched)
        if d.calls and d.calls[-1] == "takeoff" and "seen" not in plan.__dict__:
            plan.seen = list(switched)
        if d.s.mode == "HOLD" and not d.s.armed and "offboard" not in d.calls:
            d.s.armed = t > 0.3
    monkeypatch.setattr(fm.Flight, "FINGER_S", 0.2)
    fl, d, rows, said = _fly("hover", plan, seconds=0.5, start="qgc")
    assert fl.outcome == "done" and plan.seen == [False] and switched == [False, True]
    ev = [f for k, f in rows if k == "event"]
    names = [f["what"] for f in ev]
    assert names.index("armed by a person") < names.index("wifi") < names.index("takeoff")
    assert [(f["wanted"], f["state"]) for f in ev if f["what"] == "wifi"] == [("off", "disabled"), ("on", "enabled")]


def test_a_wifi_that_cannot_be_switched_off_does_not_stop_the_flight(monkeypatch):
    monkeypatch.setattr(fm.Flight, "FINGER_S", 0.2)

    def plan(fl, d, feed, t):
        fl.radio = fl.radio or _radio([], ("enabled", "enabled"))
        if d.s.mode == "HOLD" and not d.s.armed and "offboard" not in d.calls:
            d.s.armed = t > 0.3
    fl, d, rows, said = _fly("hover", plan, seconds=0.5, start="qgc")
    assert fl.outcome == "done" and any("setup_flight.sh" in x for x in said)


def test_without_the_option_nobody_touches_the_wifi():
    fl, *_ = _fly("hover", seconds=0.3)
    assert fl.radio is None and not fm.arguments(["hover"]).wifi_off and fm.arguments(["hover", "--wifi-off"]).wifi_off
    for bad in (["carry", "--wifi-off"], ["bench", "--propellers-off", "--wifi-off"]):  # carried, the phone needs it; on the bench the cable is in
        with pytest.raises(SystemExit):
            fm.arguments(bad)


def test_the_check_before_the_flight_knows_that_the_wifi_goes_off():
    assert [c.level for c in P.judge({**GOOD, "wifi": True, "wifi_goes_off": True}, "mission", vlm=True) if c.name == "Wi-Fi"] == ["ok"]


def test_when_the_tape_is_asked_for():
    a = fm.arguments(["mission", "--instruction", "x"])
    assert fm.wants_tape(a, "arrived") and not fm.wants_tape(a, "not found") and not fm.wants_tape(fm.arguments(["hover"]), "done")
    assert fm.wants_tape(fm.arguments(["carry", "--instruction", "x"]), "arrived") and fm.wants_tape(fm.arguments(["line"]), "timeout")
    assert not fm.wants_tape(fm.arguments(["mission", "--instruction", "x", "--no-questions"]), "arrived")
    assert fm.arguments(["bench", "--propellers-off", "--note", "camera pulled"]).note == "camera pulled"


def test_px4s_log_must_keep_the_visual_positions():
    """The real Pixhawk's default leaves them out (PX4 v1.17.0, logged_topics.cpp); its simulator does not."""
    for has, level in ((True, "ok"), (False, "warn")):
        assert [c.level for c in P.judge({**GOOD, "px4_log": has}, "hover", vlm=False) if c.name == "PX4's log"] == [level]
    assert not [c for c in P.judge(GOOD, "hover", vlm=False) if c.name == "PX4's log"]


def test_every_run_says_with_which_program_and_settings_it_was_made():
    r = fm.start_record(fm.arguments(["hover", "--min-hz", "22"]))
    assert r["settings"]["min_hz"] == 22 and r["version"]  # a commit of this repository
