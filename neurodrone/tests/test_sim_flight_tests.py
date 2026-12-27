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


def test_the_radio_gone_on_the_bench():
    """Nobody at the ground station sees PX4's mode any more: the flight program's own log counts."""
    r = dict(mode="bench", fault="radio", phase="bench", error=None, fault_wall_mono=100.0, modes_abs=[[99.0, "OFFBOARD", True]], program_saw_land_after_s=13.2)
    assert T.expected(r)[0] and r["land_mode_after_s"] == 13.2
    assert not T.expected(dict(r, program_saw_land_after_s=None))[0]
    assert not T.expected(dict(r, program_saw_land_after_s=20.0))[0]


def test_a_drone_that_never_left_the_ground():
    """In the simulator 4 s pass between the order to take off and the lift-off. Lost in between: it stays down, and its motors must be off in the end."""
    r = dict(mode="mission", fault="pause0.8", phase="takeoff", flew=False, error=None, outcome="aborted",
             modes_abs=[[1.0, "AUTO:TAKEOFF", True], [2.0, "AUTO:LAND", True], [9.0, "AUTO:HOLD", False]])
    assert T.expected(r)[0]
    assert not T.expected(dict(r, modes_abs=r["modes_abs"][:2]))[0]  # motors still on
    assert not T.expected(dict(r, phase="fly"))[0]  # there was no flight to disturb


def test_when_the_failure_comes():
    assert T.moment("takeoff") == ("takeoff", 0.5)  # ordered, still on the ground
    assert T.moment("climb") == ("takeoff", 6.0)  # about 0.6 m high, still climbing
    assert T.moment("fly") == ("fly", 1.5) and T.moment("landing") == ("landing", 0.5)
    up = dict(mode="mission", fault="jump1", phase="climb", flew=True, landed=True, error=None, outcome="aborted", ground_after_s=4.0, ground_dist_m=0.5)
    assert T.expected(up)[0]
    assert not T.expected(dict(up, ground_after_s=12.0))[0]


def test_the_vios_own_coordinate_system():
    """What an ideal simulated VIO had hidden (independent review, 26 Dec 2026)."""
    # after a loss it begins again with another heading: land at once
    away = dict(mode="mission", fault="newframe0.8", phase="away", flew=True, landed=True, error=None, outcome="aborted", ground_after_s=5.0, ground_dist_m=0.4)
    assert T.expected(away)[0] and not T.expected(dict(away, ground_dist_m=3.0))[0]
    # with ND_REANCHOR=1 the link lays the new coordinates onto the old ones: then the mission has to go on
    laid = dict(away, reanchor=True, outcome="arrived", target_m=1.6, closest_m=1.6, ground_after_s=30.0, ground_dist_m=2.8)
    assert T.expected(laid)[0] and not T.expected(dict(laid, reanchor=False))[0] and not T.expected(dict(laid, outcome="aborted"))[0]
    # started on a table: the height counts from the floor on which the drone stands
    table = dict(mode="hoverlow", fault="table", phase="", flew=True, landed=True, error=None, outcome="done", highest_m=0.74, closest_m=2.0)
    assert T.expected(table)[0] and not T.expected(dict(table, highest_m=0.39))[0] and not T.expected(dict(table, outcome="aborted"))[0]
    m = dict(table, mode="mission", outcome="arrived", highest_m=1.18, target_m=1.8)
    assert T.expected(m)[0] and not T.expected(dict(m, highest_m=0.45))[0] and not T.expected(dict(m, target_m=3.0))[0]
    # started tilted: no take-off
    tilted = dict(mode="hoverlow", fault="tilted", phase="", flew=False, error=None, outcome=None, events=[["no go", 1.0]])
    assert T.expected(tilted)[0] and not T.expected(dict(tilted, flew=True, landed=True, outcome="done", closest_m=2.0, highest_m=0.7))[0]


def test_a_failure_while_the_drone_turns(tmp_path):
    """turning: on the way to its first new view; away: more than 80 degrees from where it looked at the start."""
    p = tmp_path / "flight.jsonl"
    log = T.Log(str(p))
    with open(p, "w") as f:
        for yaw in (0.0, 6.0, 12.0):
            f.write('{"kind": "ctl", "phase": "search", "yaw": %g}\n' % yaw)
    log.update()
    assert log.since_turned(10.0) is not None and log.since_turned(80.0) is None
    with open(p, "a") as f:
        f.write('{"kind": "ctl", "phase": "fly", "yaw": -81.0}\n')
    log.update()
    assert log.since_turned(80.0) is not None
    assert T.moment("turning") == (10.0, 0.0) and T.moment("away") == (80.0, 0.0)


def test_time_for_a_whole_turn_wherever_the_object_is():
    for world in ("behind", "notthere", "at0", "at195"):
        o = T.options("mission", world, "none")
        assert o[o.index("--max-time") + 1] == "180" and "the red box" in o
    assert T.options("mission", "free", "none")[-1] == "120"


def test_a_vlm_that_misses_the_object_in_some_pictures():
    assert (T.miss_of("miss0.3"), T.miss_of("none"), T.miss_of("gone")) == (0.3, 0.0, 0.0)
    assert "miss0.3" in T.FAULTS and "miss0.3" in T.BEFORE
    r = dict(mode="mission", fault="miss0.3", phase="", world="at90", outcome="arrived", target_m=1.6, closest_m=1.2, landed=True, motors_off=True, flew=True, error=None, events=[], modes_abs=[])
    good = dict(r, fault="none")
    assert T.verdict(r) == T.verdict(good)  # judged like a flight in which nothing fails
    assert T.verdict(dict(r, outcome="not found")) == T.verdict(dict(good, outcome="not found")) and not T.verdict(dict(r, outcome="not found"))[0]


def test_px4s_own_log_is_kept(tmp_path):
    wd, d = tmp_path / "inst", tmp_path / "flight"
    (wd / "log" / "2026-12-27").mkdir(parents=True), d.mkdir()
    assert T.keep_px4_log(str(wd), str(d)) is None
    for i, name in enumerate(("12_00_00.ulg", "12_05_00.ulg")):
        (wd / "log" / "2026-12-27" / name).write_bytes(name.encode())
        os.utime(wd / "log" / "2026-12-27" / name, (1000 + i, 1000 + i))
    assert open(T.keep_px4_log(str(wd), str(d)), "rb").read() == b"12_05_00.ulg"  # the newest
