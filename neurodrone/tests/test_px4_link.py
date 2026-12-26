"""neurodrone/px4_link.py: the process between the visual odometry, the flight program and the Pixhawk."""
import asyncio
import json
import math
import os
import socket
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone.px4_link import Link  # noqa: E402
from neurodrone.vehicle import Px4Vehicle  # noqa: E402
from neurodrone.types import VelocityCmd  # noqa: E402


class FakeDrone:
    """The MAVSDK client's side: remembers what was sent to PX4."""

    def __init__(self, land="ok"):
        self.sent, self.landed, self._land = [], 0, land
        self.mocap, self.action = self, self

    async def set_vision_position_estimate(self, v):
        self.sent.append(v)

    async def land(self):
        self.landed += 1
        if self._land == "refused":
            raise RuntimeError("COMMAND_DENIED")
        if self._land == "hangs":
            await asyncio.sleep(60)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def _pose(link, p, taken, now, q=(0, 0, 0, 1)):
    asyncio.run(link.on_vio(json.dumps(dict(k="pose", s=taken, t=now, p=list(p), q=list(q))).encode()))


def _link(land="ok"):
    c, d, killed = Clock(), FakeDrone(land), []
    return Link(d, kill_server=lambda: killed.append(1), deadman_s=0.5, clock=c, land_timeout_s=0.2), c, d, killed


def test_the_position_goes_to_px4_in_its_axes():
    link, c, d, _ = _link()
    _pose(link, (1.0, 2.0, 0.5), taken=999.95, now=1000.0, q=(0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)))
    v = d.sent[0]
    assert (v.position_body.x_m, v.position_body.y_m, v.position_body.z_m) == (1.0, -2.0, -0.5)
    assert v.angle_body.yaw_rad == pytest.approx(-math.pi / 2) and v.time_usec == 999950000 and v.reset_counter == 0
    assert all(math.isnan(x) for x in v.pose_covariance.covariance_matrix) and len(v.pose_covariance.covariance_matrix) == 21


def test_px4_is_told_about_a_jump():
    """MAVROS never says so; PX4 then refuses the new positions for a second and believes them afterwards."""
    link, c, d, _ = _link()
    for k in range(5):
        _pose(link, (0.01 * k, 0, 0), taken=1000 + k / 60, now=1000.05 + k / 60)
    _pose(link, (1.0, 0, 0), taken=1000 + 5 / 60, now=1000.05 + 5 / 60)
    _pose(link, (1.0, 0, 0), taken=1000 + 6 / 60, now=1000.05 + 6 / 60)
    assert [v.reset_counter for v in d.sent] == [0, 0, 0, 0, 0, 1, 1]


def test_a_position_that_is_too_old_is_not_sent():
    link, c, d, _ = _link()
    c.t = 1000.7
    _pose(link, (0, 0, 0), taken=1000.0, now=1000.7)
    assert d.sent == [] and link.too_old == 1


def _silence(link, c, seconds, step=0.05):
    async def go():
        t_end = c.t + seconds
        while c.t < t_end:
            c.t += step
            await link.tick()
    asyncio.run(go())


def test_the_drone_lands_when_the_flight_program_falls_silent():
    link, c, d, killed = _link()
    for _ in range(20):
        link.on_beat(b"k")
        _silence(link, c, 0.05)
    assert d.landed == 0
    _silence(link, c, 0.4)
    assert d.landed == 0
    _silence(link, c, 0.3)
    assert d.landed == 1 and not killed and link.landing
    _silence(link, c, 3)
    assert d.landed == 1  # once
    _pose(link, (0, 0, 0), taken=c.t, now=c.t)
    assert len(d.sent) == 1  # the position goes on during the landing


@pytest.mark.parametrize("how", ["refused", "hangs"])
def test_without_an_answer_to_land_mavsdk_is_ended(how):
    """Then no command reaches PX4 any more, and it lands by itself (COM_OBL_RC_ACT)."""
    link, c, d, killed = _link(land=how)
    link.on_beat(b"k")
    _silence(link, c, 1.0)
    assert d.landed == 1 and killed == [1]


def test_silence_on_purpose_is_no_reason_to_land():
    link, c, d, killed = _link()
    _silence(link, c, 5)  # the flight program has not commanded yet
    link.on_beat(b"k")
    link.on_beat(b"p")
    _silence(link, c, 5)
    assert d.landed == 0 and not killed


def test_it_ends_only_on_the_ground():
    link, c, d, _ = _link()
    link.armed = True
    link.on_beat(b"q")
    assert not link.done()
    link.armed = False
    assert link.done()
    link2, c2, *_ = _link()
    link2.armed = False
    link2.on_beat(b"k")
    _silence(link2, c2, 5)
    assert not link2.done()  # landing was ordered; wait a little for PX4's answer
    _silence(link2, c2, 20)
    assert link2.done()  # the flight program is gone and the drone is on the ground


# ---------------------------------------------------------------- the flight program's side
def _vehicle_with_link(monkeypatch):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.setblocking(False)
    v = Px4Vehicle(link_beat_port=s.getsockname()[1])

    class Offboard:
        async def set_velocity_body(self, x):
            pass

        async def start(self):
            pass
    d = FakeDrone()
    v._sys = type("S", (), {})()
    v._sys.offboard, v._sys.action = Offboard(), d
    v._Vel, v._OffErr = (lambda *a: a), RuntimeError
    return v, s


def _beats(s):
    out = b""
    while True:
        try:
            out += s.recv(10)
        except BlockingIOError:
            return out


def test_beats_follow_the_control_loop_in_offboard(monkeypatch):
    v, s = _vehicle_with_link(monkeypatch)

    async def go():
        v._start_beats()
        v._phase = "auto"  # take-off: PX4 flies by itself, the program only has to be alive
        await asyncio.sleep(0.35)
        auto = _beats(s)
        await v.start_offboard()
        await v.send_velocity(VelocityCmd())
        _beats(s)
        await asyncio.sleep(0.35)  # the control loop hangs although the program is alive
        hung = _beats(s)
        await v.land()
        await asyncio.sleep(0.35)
        landing = _beats(s)
        v._phase = "ground"
        await asyncio.sleep(0.25)
        ground = _beats(s)
        v._stop_beats()
        return auto, hung, landing, ground
    auto, hung, landing, ground = asyncio.run(go())
    assert auto.count(b"k") >= 2 and hung == b"" and landing.count(b"k") >= 2 and ground.replace(b"p", b"") in (b"", b"k")
