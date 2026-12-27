"""The object is not here: looked in every direction, never seen -> say so and land, instead of turning until the time is up.
(Stage 2c, 26 Dec 2026: with a missing object the drone had looked everywhere after 64 s and went on until 180 s.)"""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_flights as AF  # noqa: E402
import analyze_series as AS  # noqa: E402
import fly_mission as fm  # noqa: E402
import sim_flight_tests as T  # noqa: E402
import test_fly_mission as TF  # noqa: E402
from test_flight import _args  # noqa: E402

from neurodrone import flight as F, mission as M  # noqa: E402
from neurodrone.gz_camera import DEPTH_CAM  # noqa: E402
from neurodrone.types import VehicleState  # noqa: E402

NOTHING = '{"found": false}'


def _answer(yaw, t, found=False):
    return dict(found=found, usable=found, box=[0.4, 0.4, 0.6, 0.6] if found else None, t_capture=t, yaw_capture=yaw)


# ---------------------------------------------------------------- counting
def test_every_direction_in_two_pictures():
    x = M.Looked(hfov_deg=69.0, times=2)
    for i, yaw in enumerate(M.Searcher().offsets):
        assert not x.everywhere()
        x.answer(_answer(yaw + 17.0, float(i)))
    assert x.everywhere()  # after the twelve views of one sweep


def test_the_same_answer_counts_once():
    x = M.Looked(hfov_deg=360.0, times=2)
    for _ in range(50):  # the control loop sees one answer for many steps
        x.answer(_answer(0.0, 1.0))
    assert not x.everywhere()
    x.answer(_answer(0.0, 2.0))
    assert x.everywhere()
    x.answer({}), x.answer(None)  # no answer yet


def test_a_picture_that_shows_the_object_starts_its_directions_again():
    """Also one that gives no goal: cut off at the edge, or without a depth. It is here, so "not here" would be wrong."""
    x = M.Looked(hfov_deg=69.0, times=2)
    for i, yaw in enumerate(range(0, 360, 30)):
        x.answer(_answer(yaw, float(i), found=yaw == 330))
    assert not x.everywhere()
    x.answer(_answer(330, 20.0))
    assert not x.everywhere()
    x.answer(_answer(330, 21.0))
    assert x.everywhere()


def test_zero_never_gives_up():
    x = M.Looked(times=0)
    for i in range(100):
        x.answer(_answer(i * 30.0, float(i)))
    assert not x.everywhere()


# ---------------------------------------------------------------- the whole search, closed loop
def _search(search, bearing=None, answer_s=3.9, start=17.0, limit_s=300.0, creeps=False):
    """-> (how it ended, looks, s). bearing: where the object is; None: nowhere. creeps: the heading follows as in PX4's simulator, most of it after 0.25 s, the
    last quarter after 1.6 s: ordered to stop at 27.3 degrees, the drone turned on to 33.0 within 4 s."""
    ordered = quick = slow = start
    p = F.Pilot(_args(search=search, looks=2), DEPTH_CAM)
    free = np.full((48, 64), 20.0, np.float32)
    s, t, last, due, seen_at, looks, still = VehicleState(yaw_deg=start, down_m=-2.0), 0.0, None, None, None, 0, 0.0
    while t < limit_s:
        cmd, _g, turning = p.step(s, None, last, free, 0.0, t)
        if p.not_here():
            return "not here", looks, t
        ordered += cmd.yaw_rate * 0.05
        quick, slow = quick + (ordered - quick) * 0.05 / 0.25, slow + (ordered - slow) * 0.05 / 1.6
        s.yaw_deg = 0.72 * quick + 0.28 * slow if creeps else ordered
        t += 0.05
        if turning:
            due, still = None, t
        elif due is None and t - still > F.SETTLE_S:
            due, seen_at = t + answer_s, (t, s.yaw_deg)
        if due is not None and t >= due:
            looks += 1
            off = 180.0 if bearing is None else abs((bearing - seen_at[1] + 180) % 360 - 180)
            if off < 30:
                return "found", looks, t
            last, due, still = _answer(seen_at[1], seen_at[0]), None, t
    return "time is up", looks, t


@pytest.mark.parametrize("search, most", [("sweep", 12), ("active", 15), ("round", 14)])
def test_nothing_there(search, most):
    how, looks, t = _search(search)
    assert how == "not here" and looks <= most and t < 120  # with the Jetson's 3.9 s per look; the mission has 180 s


@pytest.mark.parametrize("search", ["sweep", "active", "round"])
def test_never_gives_up_before_it_has_looked_there(search):
    assert {_search(search, b)[0] for b in range(0, 360, 5)} == {"found"}


@pytest.mark.parametrize("search, most", [("sweep", 13), ("active", 16), ("round", 15)])
def test_every_view_costs_one_answer(search, most):
    """PX4 turns on a little after the order to stop: about 6 degrees at 20 degrees per second (its own simulator, 27 Dec 2026). That was just more than the
    tolerance of 3 degrees, so the search corrected the view while the VLM was looking and threw the answer away: 22 answers for 12 views."""
    how, looks, t = _search(search, creeps=True)
    assert how == "not here" and looks <= most and t < 125
    assert {_search(search, b, creeps=True)[0] for b in range(0, 360, 15)} == {"found"}


def test_round_turns_one_way_and_leaves_no_seam():
    """The fixed list that turns least: a fair opponent for the active search."""
    s, once, twice, yaw, turned = M.Searcher(offsets=M.ROUND), M.Looked(hfov_deg=69.0, times=1), M.Looked(hfov_deg=69.0, times=2), 40.0, 0.0
    whole = np.zeros(360, bool)  # directions in which a box of 8 deg (0.5 m, 4 m away) was in a picture without touching its edge
    for i in range(14):
        t = 1000.0 * i
        while True:
            rate, note = s.step(yaw, t, None)
            if note.startswith("looking"):
                break
            assert rate > 0  # to the right, always
            yaw, turned, t = yaw + rate * 0.05, turned + rate * 0.05, t + 0.05
        for x in (once, twice):
            x.answer(_answer(yaw, t + 1))
        whole |= np.abs((np.arange(360) - yaw + 180) % 360 - 180) <= 69.0 / 2 - 4.0 - 1.2
        if i == 6:
            assert once.everywhere() and whole.all()  # seven views: everything once
        s.step(yaw, t + 2, _answer(yaw, t + 1))  # nothing: next view
    assert twice.everywhere() and 690 < turned < 725


def test_the_flight_program_searches_actively_and_knows_the_others():
    """27 Dec 2026, the box in 24 directions: found after 33 s on average (active), 40 s (round), 65 s (sweep)."""
    assert fm.arguments(["mission", "--instruction", "the red box"]).search == "active" == fm.arguments(["carry", "--instruction", "the red box"]).search
    assert fm.arguments(["mission", "--instruction", "the red box", "--search", "round"]).search == "round"
    assert F.Pilot(_args(search="round", looks=2), DEPTH_CAM).searcher.offsets == M.ROUND


def test_blown_out_of_its_view_it_turns_back():
    s = M.Searcher()
    s.step(0.0, 0.0, None)
    assert s.step(5.0, 1.0, None)[0] == 0.0  # looks on
    rate, note = s.step(14.0, 2.0, None)
    assert rate < -2 and "turning" in note
    assert s.step(5.0, 3.0, None)[0] < 0  # and now all the way back
    assert s.step(2.0, 4.0, None)[0] == 0.0


def test_a_new_search_begins_at_zero():
    """After a loss of the VIO the headings may be others."""
    p = F.Pilot(_args(looks=2), DEPTH_CAM)
    for i in range(24):
        p.looked.answer(_answer(i * 30.0, float(i)))
    assert p.not_here()
    p.new_search()
    assert not p.not_here()


# ---------------------------------------------------------------- the flight program
@pytest.mark.parametrize("search, answers", [("active", range(10, 18)), ("sweep", range(12, 15))])
def test_the_drone_lands_and_says_so(monkeypatch, search, answers):
    fl, d, rows, said = TF._fly("mission", answer=lambda: NOTHING, monkeypatch=monkeypatch, yaw_rate=60, search=search)
    assert fl.outcome == "not found" and "the red box" in fl.why and not d.s.armed and "land" in d.calls
    assert any("the red box" in x and "LANDING" in x for x in said)
    assert [k for k, _ in rows].count("vlm") in answers


def test_switched_off_it_searches_until_the_time_is_up(monkeypatch):
    fl, d, rows, said = TF._fly("mission", answer=lambda: NOTHING, monkeypatch=monkeypatch, yaw_rate=60, looks=0, max_time=10)
    assert fl.outcome == "timeout"


@pytest.mark.parametrize("search, seen_within", [("active", 28), ("sweep", 10)])  # deg from the middle of the picture
def test_an_object_in_the_last_direction_is_still_found(monkeypatch, search, seen_within):
    d = TF.Drone()

    def answer():
        off = abs((d.s.yaw_deg - 180 + 180) % 360 - 180)
        return '{"found": true, "box": [450, 450, 550, 550]}' if off < seen_within else NOTHING
    fl, d, rows, said = TF._fly("mission", answer=answer, monkeypatch=monkeypatch, drone=d, yaw_rate=60, vmax=1.0, search=search)
    assert fl.outcome == "arrived" and d.s.north_m < -5


def test_carried_by_hand_it_says_so_too(monkeypatch):
    fl, p, rows, said = TF._carry(monkeypatch, first=[NOTHING] * 100)
    assert fl.outcome == "not found" and any(x.startswith("NOT FOUND") for x in said)


def test_the_real_drone_uses_it_unless_told_otherwise():
    assert fm.arguments(["mission", "--instruction", "x"]).looks == 2 and fm.arguments(["carry", "--instruction", "x"]).looks == 2
    assert fm.arguments(["mission", "--instruction", "x", "--looks", "0"]).looks == 0


def test_a_person_gets_more_time_than_the_drone():
    """Once around = 1080 degrees of turning and twelve answers: nobody does that by hand in three minutes."""
    assert fm.arguments(["mission", "--instruction", "x"]).max_time == 180 and fm.arguments(["carry", "--instruction", "x"]).max_time == 300
    assert fm.arguments(["carry", "--instruction", "x", "--max-time", "60"]).max_time == 60


# ---------------------------------------------------------------- how it is counted
def _series_log(path, instruction, outcome):
    rows = [dict(t=0.0, kind="start", instruction=instruction, world="nd_test", settings={}), dict(t=1.0, kind="offboard"),
            dict(t=1.1, kind="ctl", phase="search", n=0.0, e=0.0, d=-2.0), dict(t=60.0, kind="ctl", phase="search", n=0.0, e=0.0, d=-2.0),
            dict(t=61.0, kind="end", outcome=outcome, duration_s=60.0, n=0.0, e=0.0, d=-2.0)]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return AS.analyze_run(str(path), os.path.join(HERE, "..", "sim", "worlds"))


def test_the_series_count_it_as_right_only_when_nothing_is_there(tmp_path):
    assert _series_log(tmp_path / "a.jsonl", "the yellow ball", "not_found")["success"]
    assert not _series_log(tmp_path / "b.jsonl", "the red box", "not_found")["success"]


def test_what_the_simulator_flights_expect():
    r = dict(mode="mission", fault="none", phase="", world="notthere", flew=True, landed=True, error=None, outcome="not found", closest_m=3.0)
    assert T.expected(r)[0]
    assert not T.expected(dict(r, outcome="timeout"))[0] and not T.expected(dict(r, outcome="arrived", target_m=1.5))[0]
    assert T.expected(dict(r, fault="lost0.8", phase="search"))[0]


def test_the_list_of_the_real_runs(tmp_path, capsys):
    for i, outcome in enumerate(("arrived", "not found")):
        d = tmp_path / f"run_{i}"
        d.mkdir()
        rows = [dict(kind="start", settings=dict(mode="carry", instruction="x")), dict(kind="ctl", phase="search", n=0.0, e=0.0, d=-1.0),
                dict(kind="event", what="end", outcome=outcome, why="w", n=0.0, e=0.0, d=-1.0)]
        (d / "flight.jsonl").write_text("\n".join(json.dumps(dict(r, t=float(k), wall=1.7e9 + k)) for k, r in enumerate(rows)) + "\n")
    assert AF.main([str(tmp_path)]) == 0
    assert "1 done or arrived, 1 not found" in capsys.readouterr().out
