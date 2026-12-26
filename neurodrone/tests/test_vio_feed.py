"""neurodrone/vio_feed.py: is the visual odometry's position there, fresh and without jumps? And its axes."""
import json
import math
import os
import socket
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone.vio_feed import VioFeed, VioWatch, pose_ned, state_from_vio  # noqa: E402
from neurodrone.vio_gate import VioGate  # noqa: E402


def _q(axis, deg):
    s, c = math.sin(math.radians(deg) / 2), math.cos(math.radians(deg) / 2)
    return tuple(s * a for a in axis) + (c,)


@pytest.mark.parametrize("q, rpy", [
    (_q((0, 0, 1), 0), (0, 0, 0)),
    (_q((0, 0, 1), 90), (0, 0, -90)),  # ROS: turning left is positive; PX4: turning right is
    (_q((0, 1, 0), -10), (0, 10, 0)),  # nose up
    (_q((1, 0, 0), 15), (15, 0, 0)),  # right side down
])
def test_axes_from_ros_to_px4(q, rpy):
    (n, e, d), got = pose_ned((1.0, 2.0, 0.5), q)
    assert (n, e, d) == (1.0, -2.0, -0.5)  # forward stays, left -> right, up -> down
    assert [math.degrees(a) for a in got] == pytest.approx(rpy, abs=1e-6)


def _run(w, t, t1, x=0.0, v=0.0, hz=60.0):
    """Poses from t to t1 while moving with v (m/s) in x; -> (t, x) at the end."""
    while t < t1 - 1e-9:
        w.pose(t, (x, 0.0, 0.0), now=t + 0.05)
        t += 1 / hz
        x += v / hz
    return t, x


def test_steady_positions_are_ok_after_settling():
    w = VioWatch(settle_s=1.0)
    assert not w.ok(now=0.0) and w.breaks == []  # nothing yet: not a loss either
    _run(w, 0.0, 0.5)
    assert not w.ok(now=0.55)  # it has to prove itself for a second
    _run(w, 0.5, 2.0)
    assert w.ok(now=2.05) and w.breaks == [] and w.gone_s(now=2.05) < 0.1


def test_a_short_pause_is_no_loss():
    w = VioWatch(gap_s=0.5)
    _run(w, 0.0, 2.0)
    _run(w, 2.4, 4.0)  # 0.4 s without a position
    assert w.breaks == [] and w.ok(now=4.05)


def test_a_long_pause_is_a_loss_as_soon_as_it_is_too_long():
    w = VioWatch(gap_s=0.5)
    _run(w, 0.0, 2.0)
    assert w.ok(now=2.4) and w.breaks == []
    assert not w.ok(now=2.6) and len(w.breaks) == 1 and "0.5" in w.breaks[0][1]
    assert w.gone_s(now=3.0) == pytest.approx(1.0, abs=0.1)
    w.ok(now=3.2)
    assert len(w.breaks) == 1  # one loss, not one per look
    _run(w, 3.5, 4.0)
    assert not w.ok(now=4.05)  # back, but not yet for a second
    _run(w, 4.0, 5.0)
    assert w.ok(now=5.05) and len(w.breaks) == 1


def test_lost_tracking_is_a_loss_at_once():
    w = VioWatch()
    _run(w, 0.0, 2.0)
    w.status(False, now=2.0)
    assert not w.ok(now=2.0) and w.breaks[-1][1] == "tracking lost"
    w.status(False, now=2.1)
    assert len(w.breaks) == 1
    w.status(True, now=2.2)
    _run(w, 2.2, 3.5)
    assert w.ok(now=3.55)


def test_tracking_lost_and_no_positions_is_one_loss():
    """cuVSLAM says "lost" and sends nothing until it is back. Counted twice, the second loss of a flight would already be the fourth."""
    w = VioWatch(gap_s=0.5)
    t, x = _run(w, 0.0, 2.0)
    w.status(False, now=2.0)
    assert not w.ok(now=2.7) and len(w.breaks) == 1
    w.status(True, now=3.0)
    assert not w.ok(now=3.005) and len(w.breaks) == 1
    _run(w, 3.01, 4.5, x=x + 0.9)  # it comes back somewhere else: still the same loss
    assert w.ok(now=4.55) and len(w.breaks) == 1


def test_a_jump_is_a_loss_but_fast_flight_is_not():
    w = VioWatch(jump_m=0.3, vmax=3.0)
    t, x = _run(w, 0.0, 2.0, v=1.5)  # faster than we ever fly
    assert w.breaks == []
    _run(w, t, t + 0.1, x=x + 1.0)
    assert len(w.breaks) == 1 and "jumped" in w.breaks[0][1] and not w.ok(now=t + 0.15)


def test_moving_on_during_a_short_pause_is_no_jump():
    w = VioWatch(jump_m=0.3, vmax=3.0)
    t, x = _run(w, 0.0, 2.0, v=1.0)
    _run(w, t + 0.4, t + 1.0, x=x + 0.4, v=1.0)
    assert w.breaks == []


def test_feed_from_the_bridge():
    gate = VioGate(min_hz=45)
    f = VioFeed(port=0, gate=gate, watch=VioWatch(settle_s=0.2))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        t_end = time.time() + 0.8
        while time.time() < t_end:
            now = time.time()
            s.sendto(json.dumps(dict(k="pose", s=now - 0.04, t=now, p=[1.0, 2.0, 0.5], q=[0, 0, 0, 1])).encode(), ("127.0.0.1", f.port))
            time.sleep(1 / 80)
        s.sendto(b"not json", ("127.0.0.1", f.port))
        assert f.watch.ok() and gate.healthy()
        assert f.position() == pytest.approx((1.0, -2.0, -0.5)) and 0.03 < f.lag_s < 0.2
        st = state_from_vio(f)
        assert (st.north_m, st.east_m, st.down_m) == pytest.approx((1.0, -2.0, -0.5)) and st.engaged
        s.sendto(json.dumps(dict(k="status", t=time.time(), vo=2, ms=5)).encode(), ("127.0.0.1", f.port))
        time.sleep(0.1)
        assert not f.watch.ok() and not gate.healthy()
    finally:
        f.close()
