"""scripts/analyze_ulog.py on made-up logs: does it find what is wrong? (On real logs of PX4's simulator it was tried by hand, 27 Dec 2026.)"""
import os
import sys
import types

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import analyze_ulog as au  # noqa: E402
import px4_params  # noqa: E402

T0 = 5_000_000  # PX4 counts from its start, not from the beginning of the log


def _topic(name, t, **fields):
    return types.SimpleNamespace(name=name, multi_id=0, data=dict({k: np.asarray(v) for k, v in fields.items()}, timestamp=(np.asarray(t) * 1e6 + T0).astype(np.uint64)))


def _log(vio_until=40.0, land=40.0, off=46.0, wobble=0.05, vibration=1.0, volts=15.6, reason=6, baro_until=50.0, failsafe_at=None, motors=(0.4, 0.41, 0.4, 0.39), params=None, ratio=0.1, no_vision=False):
    """Armed at 10 s, take-off, OFFBOARD at 16 s, Land at `land`, motors off at `off`."""
    t = np.arange(0, 50, 0.1)
    armed = (t >= 10) & (t < off)
    nav = np.select([t < 10, t < 15, t < 16, t < land], [4, 17, 4, 14], 18)
    up = (t > 13) & (t < land + 3)
    vt = np.arange(0, vio_until, 0.03)
    ones = np.ones(len(t))
    d = [_topic("vehicle_status", t, nav_state=nav, arming_state=np.where(armed, 2, 1), latest_disarming_reason=np.where(t >= off, reason, 0),
                failsafe=(t >= failsafe_at).astype(int) if failsafe_at else 0 * t),
         _topic("failsafe_flags", t, local_position_invalid=(t >= (failsafe_at or 99)).astype(int), gcs_connection_lost=0 * t),
         _topic("vehicle_local_position", t, x=wobble * np.sin(t), y=0 * t, z=np.where(up, -1.0, 0.0), vx=0 * t, vy=0 * t, xy_reset_counter=0 * t, heading_reset_counter=0 * t),
         _topic("vehicle_imu_status", t, accel_vibration_metric=np.where(armed, vibration, 0.1), **{f"accel_clipping[{i}]": 0 * t for i in range(3)}),
         _topic("estimator_aid_src_ev_pos", t, **{"test_ratio[0]": np.where(t < 5, 1e9, ratio), "test_ratio[1]": 0 * t, "test_ratio_filtered[0]": 9 * ones}),
         _topic("vehicle_attitude", t, **{"q[0]": ones, "q[1]": 0.02 * ones, "q[2]": 0 * t, "q[3]": 0 * t}),
         _topic("actuator_motors", t, **{f"control[{i}]": np.where(armed, m, np.nan) for i, m in enumerate(motors)}),
         _topic("sensor_baro", np.arange(0, baro_until, 1.0), pressure=np.ones(len(np.arange(0, baro_until, 1.0)))),
         _topic("battery_status", t, voltage_v=volts * ones, current_a=12 * ones, discharged_mah=10 * t, remaining=0.8 * ones, cell_count=4 * ones)]
    if not no_vision:
        d.append(_topic("vehicle_visual_odometry", vt, reset_counter=0 * vt))
    good = {k: v for p in ("vio", "failsafe") for k, (v, _w) in px4_params.PROFILES[p].items()}
    return types.SimpleNamespace(data_list=d, start_timestamp=T0, last_timestamp=T0 + 50_000_000, msg_info_dict=dict(ver_sw_release=(1 << 24) | (17 << 16) | 255, ver_hw="PX4_FMU_V6C"),
                                 initial_parameters=dict(good, SYS_AUTOSTART=4019, **(params or {})), logged_messages=[])


def test_a_quiet_hover_gives_no_remark():
    r = au.analyse(_log(vio_until=50))
    assert r["look"] == [] and r["px4"] == "v1.17.0" and r["airframe"] == 4019
    assert [m for _, m in r["modes"]] == ["HOLD", "TAKEOFF", "HOLD", "OFFBOARD", "LAND"] and r["disarmed_by"] == "PX4, after the landing"
    assert r["hover_max_m"] == pytest.approx(0.05, abs=0.02) and r["cell_v_min"] == 3.9 and r["armed_s"] == pytest.approx(36, abs=0.2)
    assert r["vio_test_ratio"] == 0.1  # what happened before the arming does not count


def test_the_bench_question_how_long_after_the_last_position_does_px4_land():
    r = au.analyse(_log(vio_until=30.0, land=31.0, failsafe_at=31.0))
    assert r["land_after_last_vio_s"] == pytest.approx(1.0, abs=0.1) and r["failsafe"]["because"] == ["local_position_invalid"]
    assert any("before the motors went off" in x for x in r["look"]) and any("PX4 acted by itself" in x for x in r["look"])


@pytest.mark.parametrize("kw, says", [
    (dict(vibration=6.0), "orange"), (dict(vibration=12.0), "red"), (dict(wobble=0.6), "wandered up to 0.6"), (dict(volts=13.2), "3.3 V per cell"), (dict(motors=(0.3, 0.5, 0.3, 0.5)), "work unequally"),
    (dict(ratio=0.7), "disagree"), (dict(ratio=2.0), "throws them away"), (dict(baro_until=12.0), "barometer fell silent"), (dict(no_vision=True), "--profile log"),
    (dict(params=dict(COM_OBL_RC_ACT=0)), "COM_OBL_RC_ACT = 0")])
def test_each_trouble_is_named(kw, says):
    look = au.analyse(_log(vio_until=50, **kw) if "no_vision" not in kw else _log(**kw))["look"]
    assert any(says in x for x in look), look


def test_the_emergency_stop_is_seen():
    assert au.analyse(_log(reason=8))["disarmed_by"] == "the emergency stop"


def test_a_flight_across_the_room_is_no_bad_hover():
    r = au.analyse(_log(wobble=3.0))
    assert "hover_max_m" not in r and not any("wandered" in x for x in r["look"])


def test_the_text_and_the_table_do_not_need_everything(capsys):
    u = _log()
    u.data_list = [d for d in u.data_list if d.name in ("vehicle_status",)]
    au.show("x.ulg", au.analyse(u))
    assert "modes: HOLD" in capsys.readouterr().out
