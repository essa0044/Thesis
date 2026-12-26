"""scripts/sim_flight_tests.py: the cable between the simulated Pixhawk and the flight program, and what counts as passed."""
import os
import select
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sim_flight_tests as T  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="pseudo-terminals")


def read(fd, n, wait_s=2.0):
    out, end = b"", time.monotonic() + wait_s
    while len(out) < n and time.monotonic() < end:
        if select.select([fd], [], [], 0.05)[0]:
            out += os.read(fd, 65536)
    return out


def test_the_cable_carries_every_byte_both_ways():
    c = T.Cable(7)
    a, b = os.open(c.px4, os.O_RDWR | os.O_NOCTTY), os.open(c.jetson, os.O_RDWR | os.O_NOCTTY)
    try:
        everything = bytes(range(256)) * 8  # also Ctrl+C, end of file, line ends: a terminal would act on them
        os.write(a, everything)
        assert read(b, len(everything)) == everything
        os.write(b, everything)
        assert read(a, len(everything)) == everything
    finally:
        os.close(a)
        os.close(b)
        c.pull()


def test_nobody_reads_at_the_other_end():
    """The link was killed: PX4 must not hang because its bytes are not fetched."""
    c = T.Cable(7)
    a = os.open(c.px4, os.O_RDWR | os.O_NOCTTY)
    try:
        t0 = time.monotonic()
        for _ in range(200):
            os.write(a, b"x" * 500)
        assert time.monotonic() - t0 < 3.0
    finally:
        os.close(a)
        c.pull()


def test_a_pulled_cable_is_noticed_and_leaves_nothing_behind():
    c = T.Cable(7)
    b = os.open(c.jetson, os.O_RDWR | os.O_NOCTTY)
    c.pull()
    try:
        with pytest.raises(OSError):
            if os.read(b, 10) == b"":
                raise OSError("end of file")
    finally:
        os.close(b)
    assert not os.path.lexists(c.px4) or c.px4.startswith("/dev/pts/")


def test_what_counts_as_passed():
    ok = dict(mode="mission", fault="cable", phase="fly", landed=True, error=None, ground_after_s=4.0, ground_dist_m=0.5)
    assert T.expected(ok)[0]
    assert not T.expected(dict(ok, ground_after_s=12.0))[0]
    fence = dict(mode="line", fault="fence", phase="", landed=True, error=None, outcome="aborted", farthest_m=3.1)
    assert T.expected(fence)[0]
    assert not T.expected(dict(fence, farthest_m=5.0))[0]
    assert T.options("line", "free", "fence")[0] == "line"
