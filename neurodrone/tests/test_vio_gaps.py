"""26 Dec 2026: what a pause or a loss of the visual odometry does (scripts/sim_vio_gaps.py, analyze_vio_gaps.py), and the
two PX4 traps found with it: no arming without an origin, and a height jump if the origin's altitude is not 0."""
import asyncio
import json
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import analyze_vio_gaps as A  # noqa: E402
import px4_params as pp  # noqa: E402
from neurodrone.vehicle import Px4Vehicle  # noqa: E402


class FakeAction:
    def __init__(self, refuse=0):
        self.refuse, self.log = refuse, []

    async def set_gps_global_origin(self, lat, lon, alt):
        self.log.append(("origin", alt))

    async def set_takeoff_altitude(self, alt):
        pass

    async def arm(self):
        self.log.append(("arm",))
        if self.refuse > 0:
            self.refuse -= 1
            raise RuntimeError("PX4 refused")

    async def takeoff(self):
        self.log.append(("takeoff",))


def _vehicle(refuse=0):
    v = Px4Vehicle()
    v._sys = type("S", (), {})()
    v._sys.action = FakeAction(refuse)
    v._st.alt_m = 9.9  # already "up": arm_and_takeoff returns at once
    return v


def test_origin_altitude_must_be_zero():
    v = _vehicle()
    asyncio.run(v.set_indoor_origin())
    assert v._sys.action.log == [("origin", 0.0)]
    with pytest.raises(ValueError, match="must be 0"):
        asyncio.run(v.set_indoor_origin(alt_m=370.0))


def test_arming_is_repeated_only_when_asked():
    v = _vehicle(refuse=1)
    with pytest.raises(RuntimeError):
        asyncio.run(v.arm_and_takeoff(1.5))  # as before: one try
    v = _vehicle(refuse=1)
    asyncio.run(v.arm_and_takeoff(1.5, arm_wait_s=5))
    assert v._sys.action.log == [("arm",), ("arm",), ("takeoff",)]


def test_failsafe_profile_never_leaves_the_drone_in_the_air():
    f = {k: v for k, (v, _why) in pp.PROFILES["failsafe"].items()}
    assert f["COM_OBL_RC_ACT"] == 4 and f["NAV_DLL_ACT"] == 3 and f["NAV_RCL_ACT"] == 3 and f["COM_LOW_BAT_ACT"] == 2  # all Land
    assert f["COM_FAIL_ACT_T"] == 0 and 1_500_000 <= f["EKF2_NOAID_TOUT"] <= 3_000_000
    assert pp.PROFILES["vio"]["EKF2_BARO_CTRL"][0] == 1  # or there is no height left once the vision is gone


def test_camera_place(monkeypatch):
    monkeypatch.setitem(pp.PROFILES, "vio", dict(pp.PROFILES["vio"]))
    pp.add_camera("vio", [0.15, 0.0, 0.05])
    assert "param set EKF2_EV_POS_X 0.15" in pp.nsh_lines("vio")
    with pytest.raises(SystemExit, match="metres"):
        pp.add_camera("vio", [15.0, 0.0, 5.0])
    with pytest.raises(SystemExit, match="belongs to"):
        pp.add_camera("failsafe", [0.1, 0, 0])


def test_fence(monkeypatch):
    monkeypatch.setitem(pp.PROFILES, "failsafe", dict(pp.PROFILES["failsafe"]))
    pp.add_fence("failsafe", [3.0, 2.0])
    lines = pp.nsh_lines("failsafe")
    assert "param set GF_ACTION 5" in lines and "param set GF_MAX_HOR_DIST 3.0" in lines and "param set GF_MAX_VER_DIST 2.0" in lines
    with pytest.raises(SystemExit, match="metres"):
        pp.add_fence("failsafe", [300.0, 2.0])
    with pytest.raises(SystemExit, match="belongs to"):
        pp.add_fence("vio", [3.0, 2.0])


def _flight(d, name, case, events, truth, est, modes, **args):
    np.savez_compressed(os.path.join(d, name + "_truth.npz"), truth=truth, sent=truth[::4, 0], events=json.dumps(events))
    a = dict(dict(imu_noise=1.0, hold="vel", baro=False, land_after=None, dies=False), **args)
    json.dump(dict(case=case, args=a, px4_params=dict(COM_OBL_RC_ACT="4", EKF2_NOAID_TOUT="1000000", EKF2_EV_DELAY="50"), error=None, modes=modes,
                   texts=[], est=est.tolist(), ctl=[]), open(os.path.join(d, name + ".json"), "w"))


def test_analysis_of_a_pause_and_of_a_loss(tmp_path, capsys):
    t = np.arange(0, 40, 0.01)
    z = np.zeros_like(t)
    # hovering at 1.5 m; from 20 s on a pause of 2 s: the drone moves 0.3 m north, PX4 believes it stands still
    n = np.interp(t, [0, 20, 22, 25, 40], [0, 0, 0.3, 0.0, 0.0])
    truth = np.column_stack([t, n, z, z - 1.5, z, z, z, z, z + math.radians(3), z])
    est = np.column_stack([t, np.where((t >= 20) & (t < 22.05), 0.0, n), z, z - 1.5, z, z, z])
    ev = [dict(t=20.0, gap=2.0, kind="late"), dict(t=22.0, gap_end=True, offset=[0, 0, 0])]
    _flight(tmp_path, "hover", "hover_late", ev, truth, est, [[1.0, ["OFFBOARD", True]]])
    r = A.gaps_of(str(tmp_path), "hover")[0]
    assert r["believed_err_m"] == pytest.approx(0.3, abs=0.02) and r["moved_m"] == pytest.approx(0.3, abs=0.02)
    assert r["later_m"] == pytest.approx(0.0, abs=0.01) and r["tilt_deg"] == pytest.approx(3.0, abs=0.1)
    # the odometry gone at 20 s: PX4 lands after 1.5 s, on the ground at 24 s, 1 m further
    d = np.interp(t, [0, 21.5, 24, 40], [-1.5, -1.5, 0, 0])
    n = np.interp(t, [0, 20, 24, 40], [0, 0, 1.0, 1.0])
    d[:100] = 0.0  # it started on the ground
    truth = np.column_stack([t, n, z, d, z, z, np.gradient(d, t), z, z, z])
    _flight(tmp_path, "gone", "end", [dict(t=20.0, gap=None, kind="late")], truth, est, [[1.0, ["OFFBOARD", True]], [21.5, ["AUTO:LAND", True]]],
            baro=True)
    e = A.end_of(str(tmp_path), "gone")
    assert e["landed"] and e["down_s"] == pytest.approx(4.0, abs=0.1) and e["drift_m"] == pytest.approx(1.0, abs=0.05)
    assert e["react_s"] == pytest.approx(1.5) and e["reaction"] == "AUTO:LAND"
    assert A.main([str(tmp_path)]) == 0
    assert "2 flights, 1 pauses" in capsys.readouterr().out and (tmp_path / "gaps.csv").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the switch runs on the Jetson (Linux)")
@pytest.mark.parametrize("end", ["hangs", "is gone", "lands"])
def test_dead_mans_switch(end):
    """MAVSDK's server (here: a sleeping process) goes on repeating the last velocity by itself; the switch must end it when
    the flight program hangs or is gone, and must leave it alone after a landing on purpose."""
    import subprocess
    import time
    server = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        v = Px4Vehicle()
        v.DEADMAN_S = 0.3
        v._sys = type("S", (), {})()
        v._sys._server_process = server
        v._sys.action = FakeAction()
        v._start_deadman()
        for _ in range(10):  # commanding at 20 Hz: nothing happens
            v._alive(True)
            time.sleep(0.05)
        assert server.poll() is None
        t = time.monotonic()
        if end == "is gone":
            v._deadman.stdin.close()
        elif end == "lands":
            v._alive(False)
            time.sleep(0.8)
            assert server.poll() is None
            return
        server.wait(5)
        assert time.monotonic() - t < 2.0
        v._alive(True)  # and a program that wakes up again does not fall over it
        v._alive(True)
    finally:
        server.kill()


def test_how_much_of_the_picture_has_a_depth():
    import realsense_bench as rb
    d = np.full((90, 90), 2.0, np.float32)
    assert rb.measured_share(d) == 1.0 and rb.measured_share(None) is None
    d[:, 45:] = 0.0  # a blank wall: no depth
    assert 0.3 < rb.measured_share(d) < 0.7
