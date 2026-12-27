"""neurodrone/px4_feed.py: PX4's own position in the VIO's place (optical flow)."""
import math

import pytest

from neurodrone import flight as F
from neurodrone.px4_feed import Px4Feed
from neurodrone.types import VehicleState
from neurodrone.vio_feed import VioWatch


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def _feed(**kw):
    c = Clock()
    return Px4Feed(VioWatch(clock=c), clock=c, **kw), c


def _run(f, c, seconds, n=0.0, v=0.0):
    for _ in range(int(25 * seconds)):
        c.t += 0.04
        n += 0.04 * v
        f.take(VehicleState(north_m=n, down_m=-1.0, yaw_deg=90.0))
    return n


def test_a_quiet_flight_is_trusted_and_agrees_with_itself():
    f, c = _feed(cam_offset=(0.15, 0.0, 0.05))
    f.health(True)
    _run(f, c, 2, v=0.5)
    s = VehicleState(north_m=1.0, east_m=0.0, down_m=-1.0, yaw_deg=90.0)
    f.take(s)
    assert f.watch.ok() and f.watch.breaks == [] and f.position() == pytest.approx((1.0, 0.15, -0.95))  # the camera looks east: it is 15 cm east of the centre
    assert F.apart_m(s, f.position(), f.cam_offset) == pytest.approx(0.0, abs=1e-6) and F.askew_deg(s, f.rpy) == pytest.approx((0.0, 0.0), abs=1e-4)


@pytest.mark.parametrize("what", ["silence", "jump", "word"])
def test_each_loss_throws_the_goal_away(what):
    f, c = _feed()
    f.health(True)
    n = _run(f, c, 2)
    if what == "silence":
        c.t += 0.7
        assert not f.watch.ok()
    elif what == "word":
        f.health(False)
        assert not f.watch.ok()
        f.health(True)
    else:
        n += 0.8  # PX4 has set its position anew
    _run(f, c, 0.2, n=n)
    assert len(f.watch.breaks) == 1 and not f.watch.ok()
    _run(f, c, 1.2, n=n)
    assert f.watch.ok()


def test_heading_in_radians():
    f, _ = _feed()
    f.take(VehicleState(yaw_deg=180.0))
    assert f.rpy[2] == pytest.approx(math.pi)
