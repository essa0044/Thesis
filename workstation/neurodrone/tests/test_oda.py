import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import eval_oda  # noqa: E402
import oda  # noqa: E402


def _flight(speed=1.0, z_off=0.0, T=6.0, rate=80):
    """Straight flight along +x at `speed` m/s, 1.8 m up, passing a pole at (5, z_off)."""
    t = np.arange(0, T, 1 / rate)
    pos = np.column_stack([speed * t, np.full_like(t, 1.8), np.zeros_like(t)])
    return (t * 1e9).astype(np.int64) + 10**18, pos, [(5.0, z_off)]


def test_head_on_flight_is_on_course_with_the_right_ttc():
    t_ns, pos, poles = _flight()
    L = oda.labels(t_ns, pos, poles)
    i = np.searchsorted(L["t_s"], 2.0)  # 3 m from the pole at 1 m/s
    assert L["state"][i] == 1
    assert abs(L["ttc"][i] - 3.0) < 0.15
    assert L["state"][np.searchsorted(L["t_s"], 5.5)] == 0  # pole behind


def test_passing_two_metres_to_the_side_is_clear_and_one_metre_is_ambiguous():
    for off, want in ((2.0, 0), (0.8, -1)):
        t_ns, pos, poles = _flight(z_off=off)
        L = oda.labels(t_ns, pos, poles)
        assert L["state"][np.searchsorted(L["t_s"], 2.0)] == want


def test_frozen_optitrack_samples_are_treated_as_dropouts():
    t_ns, pos, _ = _flight(speed=1.5)
    pos[200:230] = pos[199]  # tracker lost the drone: repeats the last pose, then jumps back
    t, xz, ok = oda.clean_track(t_ns, pos)
    assert not ok[200:230].any() and ok[231:].all()
    v = np.linalg.norm(np.diff(xz, axis=0), axis=1) / np.diff(t)
    assert v.max() < 1.6


def test_a_single_glitch_does_not_reject_the_rest_of_the_track():
    t_ns, pos, _ = _flight()
    pos[100] += [3.0, 0, 3.0]
    t, xz, ok = oda.clean_track(t_ns, pos)
    assert not ok[100] and ok[101:].all()


class _FakeTrial:
    def __init__(self, n=400):
        self.t = np.arange(n) * 10_000  # 10 ms packets, 4 s
        st = np.zeros(n, np.int8)
        st[100:200] = 1  # on course 1 s - 2 s
        st[200:220] = -1
        self.L = dict(state=st, ttc=np.where(st == 1, np.linspace(3, 1, n), np.inf), dist=np.full(n, 2.0),
                      miss=np.zeros(n), speed=np.ones(n), gyro=np.where(np.arange(n) > 300, 1.0, 0.0))
        self.n = 10**5
        self.d = {"t_ns": np.array([0, 4 * 10**9])}

    def at(self, t_us):
        return self.L


def _result(alarm_idx, n=400):
    a = np.zeros(n, bool)
    for lo, hi in alarm_idx:
        a[lo:hi] = True
    return dict(t_us=np.arange(n) * 10_000, alarm=a, proc_ms=np.ones(n))


def test_scoring_hit_ttc_and_false_alarms_by_turning():
    tr = _FakeTrial()
    s = eval_oda.score_trial(tr, _result([(150, 160), (50, 55), (320, 330), (210, 215)]))
    assert s["threat"] and s["hit"]
    assert abs(s["first_alarm_ttc_s"] - tr.L["ttc"][150]) < 1e-9
    assert s["false_onsets"] == 2 and s["false_onsets_turning"] == 1  # onset in the ambiguous part not scored
    assert s["onsets_total"] == 4
    assert s["clear_packets"] == 280 and s["alarm_clear_packets"] == 15  # 5 + 10 packets of alarm while clear
    miss = eval_oda.score_trial(tr, _result([(250, 260)]))  # after the reaction window: a miss + a false alarm
    assert miss["hit"] is False and miss["false_onsets"] == 1


def test_alarm_just_after_the_on_course_stretch_counts_as_reaction_time():
    tr = _FakeTrial()
    s = eval_oda.score_trial(tr, _result([(205, 210)]))  # 50-100 ms after the stretch, < 0.3 s
    assert s["hit"]


def test_events_with_corrupted_timestamps_are_dropped():
    n = 1000
    t = np.sort(np.random.default_rng(0).integers(0, 5 * 10**9, n)).astype(np.int64) + 10**18
    t[-1] = t[-1] + 4 * 10**16  # one event ~460 days later
    t[0] = 10**15               # one event decades earlier
    d = dict(t_ns=t, x=np.zeros(n, np.int64), y=np.zeros(n, np.int64), p=np.ones(n, np.int64),
             imu_t_ns=np.arange(0, 5 * 10**9, 3 * 10**6) + 10**18, pose_t_ns=np.arange(0, 5 * 10**9, 12_500_000) + 10**18)
    assert oda.drop_bad_times(d) == 2 and d["t_ns"].size == n - 2 and d["x"].size == n - 2
    tr = oda.ODATrial(None, 1, [], cache=d)
    assert tr.dropped_events == 0 and tr.n == n - 2  # already cleaned
    assert sum(1 for _ in tr.packets()) <= 501


def test_unsynchronised_start_of_a_trial_is_dropped():
    """Trial 9: the first half of the events (and some IMU samples) carry the camera's own clock (~0 s)."""
    T0 = 1455209752 * 10**9
    ev = np.concatenate([np.arange(19_000_000, 200_000_000, 1000), T0 + np.arange(0, 9 * 10**9, 30_000)]).astype(np.int64)
    imu = np.concatenate([np.arange(19_000_000, 200_000_000, 3_000_000), T0 + np.arange(0, 9 * 10**9, 3_000_000)]).astype(np.int64)
    n = ev.size
    d = dict(t_ns=ev, x=np.zeros(n, np.int64), y=np.zeros(n, np.int64), p=np.ones(n, np.int64),
             imu_t_ns=imu, gyro=np.zeros((imu.size, 3)), acc=np.zeros((imu.size, 3)),
             pose_t_ns=T0 + np.arange(0, 10 * 10**9, 12_500_000))
    dropped = oda.drop_bad_times(d)
    assert dropped == 181_000 and d["t_ns"].min() >= T0 and d["imu_t_ns"].min() >= T0
    assert len(d["gyro"]) == len(d["imu_t_ns"])


def test_heading_for_the_arena_wall_is_not_counted_as_clear():
    t_ns, pos, poles = _flight(speed=1.0, z_off=3.0, T=8.0)  # pole far to the side; net at x = 7
    L = oda.labels(t_ns, pos, poles, arena=(-1.0, 7.0, -5.0, 5.0))
    i2, i5 = np.searchsorted(L["t_s"], 2.0), np.searchsorted(L["t_s"], 5.0)
    assert L["state"][i2] == 0 and abs(L["ttc_wall"][i2] - 5.0) < 0.2
    assert L["state"][i5] == 2  # 2 s from the net
    assert (oda.labels(t_ns, pos, poles)["state"] != 2).all()  # without an arena: unchanged


def test_tracks_in_millimetres_are_converted():
    t_ns, pos, poles = _flight()
    d = {"pos": pos * 1000.0}
    assert oda.fix_mm(d) and np.allclose(d["pos"], pos)
    d2 = {"pos": pos.copy()}
    assert not oda.fix_mm(d2) and np.allclose(d2["pos"], pos)


def test_hold_removes_flicker_and_gyro_gate_silences_turns():
    a = np.array([0, 1, 0, 1, 0, 0, 0, 0, 1, 0], bool)
    h = eval_oda.hold(a, 2)
    assert h.tolist() == [0, 1, 1, 1, 1, 1, 0, 0, 1, 1]
    tr = _FakeTrial()
    r = _result([(50, 55), (320, 330)])

    class A:
        hold_ms = [0, 100]
        gyro_gate = [0, 0.5]
    vs = list(eval_oda.post_variants(tr, r, {}, A()))
    assert [(e["hold_ms"], e["gyro_gate"]) for _, e in vs] == [(0, 0), (0, 0.5), (100, 0), (100, 0.5)]
    gated = vs[1][0]["alarm"]
    assert gated[50:55].all() and not gated[320:330].any()  # the fake gyro turns after packet 300
