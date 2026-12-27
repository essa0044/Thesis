"""scripts/analyze_flight_tests.py: the flights of sim/run_flight_tests.sh -> one small folder and the tables of its README."""
import gzip
import json
import os
import sys
import tarfile

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_flight_tests as A  # noqa: E402


def r(mode, fault, phase="", world="free", noise=0.1, ok=True, **kw):
    return dict(mode=mode, fault=fault, phase=phase, world=world, imu_noise=noise, ok=ok, **kw)


def test_every_flight_belongs_to_one_line():
    rows = [r("mission", "none"), r("mission", "none", world="pole"), r("hoverlow", "none"), r("mission", "pause0.8", "fly"), r("mission", "jump1", "search"),
            r("mission", "gone", "fly"), r("mission", "gone", "takeoff"), r("mission", "gone", "climb"), r("mission", "pause0.8", "takeoff"), r("mission", "depthblank", "fly"), r("mission", "hang", "fly"),
            r("mission", "cable", "fly"), r("mission", "radio", "search", "behind"), r("line", "fence"), r("hoverlow", "table"), r("hoverlow", "tilted"), r("hoverlow", "gps"), r("mission", "newframe0.8", "away"), r("mission", "lost0.8", "turning"), r("bench", "gone", "bench"), r("mission", "none", noise=1.0),
            r("mission", "kill", "fly", noise=1.0), r("mission", "estop", "fly"), r("mission", "vlmhang", "search"), r("mission", "ctrlc", "fly"), r("mission", "hold", "fly")]
    names = [A.line_of(x) for x in rows]
    assert all(names) and len(set(names)) == len(rows)
    assert "strong" in A.line_of(r("mission", "none", noise=1.0)) and "strong" not in names[0]
    assert "medium" in A.line_of(r("mission", "none", noise=0.3))


def test_new_coordinates_laid_onto_the_old_ones_are_another_case():
    a, b = r("mission", "newframe0.8", "away"), r("mission", "newframe0.8", "away", reanchor=True)
    assert A.line_of(a) != A.line_of(b) and "laid onto the old" in A.line_of(b)
    assert A.line_of(r("mission", "lost0.8", "fly", reanchor=True)) == A.line_of(r("mission", "lost0.8", "fly")) + ", ND_REANCHOR=1"


def test_flights_with_nothing_there_have_lines_of_their_own():
    a, b = A.line_of(r("mission", "none", world="notthere")), A.line_of(r("mission", "lost0.8", "search", "notthere"))
    assert a == "mission, the object is not there" and b.startswith(a) and "VIO silent" in b


def test_the_object_in_every_direction_has_a_line_per_direction():
    assert A.line_of(r("mission", "none", world="at120")) == "mission, the object 120 deg to the right"
    assert A.line_of(r("mission", "none", world="at300")) == "mission, the object 60 deg to the left"
    assert A.line_of(r("mission", "miss0.3", world="at120")) == "mission, the object 120 deg to the right; VLM misses it in 3 of 10 pictures"
    assert A.line_of(r("mission", "none", world="at0")) == "mission, the object straight ahead" and A.line_of(r("mission", "none", world="at180")) == "mission, the object straight behind"


def test_numbers_of_a_line():
    rows = [r("mission", "kill", "fly", ground_after_s=t, ground_dist_m=m, air_s=20.0) for t, m in ((3.0, 0.4), (2.0, 0.6), (5.0, 0.5))]
    rows[1]["ok"] = False
    t = A.summary(rows)
    assert len(t) == 1
    x = t[0]
    assert (x["n"], x["ok"]) == (3, 2) and x["ground_after_s"] == (3.0, 5.0) and x["ground_dist_m"] == (0.5, 0.6)  # median, largest


def test_what_is_not_known_stays_empty():
    x = A.summary([r("bench", "gone", "bench", ground_after_s=None, land_mode_after_s=1.4)])[0]
    assert x["ground_after_s"] is None and x["land_mode_after_s"] == (1.4, 1.4)
    assert "| 1 of 1 |" in A.markdown([x])


def test_packed_and_read_again(tmp_path):
    src, dst = tmp_path / "raw", tmp_path / "packed"
    for i in (1, 2):
        d = src / f"mission_none_free_{i}"
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(dict(r("mission", "none", air_s=20.0 + i), name=d.name)))
        T = np.zeros((40, 7))
        T[:, 0] = np.arange(40) / 20 + 1e9
        T[:, 1] = i
        np.savez_compressed(d / "truth.npz", truth=T, events=np.zeros((0, 2)), world="free")
        (d / "link.log").write_text("hello\n")
        with gzip.open(d / "flight.jsonl.gz", "wt") as f:
            f.write('{"kind": "ctl"}\n' * 50)
        (d / "px4_px4.log").write_text("x" * 100)
        (d / "px4.ulg").write_bytes(b"PX4's own log, many MB")
    A.pack(str(src), str(dst))
    rows = A.load(str(dst))
    assert [x["name"] for x in rows] == ["mission_none_free_1", "mission_none_free_2"]
    z = np.load(dst / "truth_10hz.npz")
    a = z["mission_none_free_2"]
    assert a.shape == (20, 7) and a.dtype == np.float32 and a[0, 0] == 0 and a[-1, 0] == pytest.approx(1.9) and a[0, 1] == 2
    with tarfile.open(dst / "logs.tar.xz") as t:
        assert "mission_none_free_1/link.log" in t.getnames() and "mission_none_free_1/px4.ulg" not in t.getnames()
        assert t.extractfile("mission_none_free_2/flight.jsonl").read() == b'{"kind": "ctl"}\n' * 50  # unpacked first: xz then finds far more to save


def test_every_flight_is_judged_by_the_rule_of_today(tmp_path):
    """The rule had no answer for a drone that never left the ground (26 Dec 2026). Packing judges again and says where the verdict changed."""
    stayed = dict(r("mission", "gone", "takeoff", ok=False), name="mission_gone_takeoff_free_1", flew=False, error=None, outcome="aborted", modes_abs=[[9.0, "AUTO:HOLD", False]])
    crashed = dict(r("mission", "gone", "fly", ok=False), name="mission_gone_fly_free_1", flew=True, landed=True, error=None, ground_after_s=20.0, ground_dist_m=8.0)
    for x in (stayed, crashed):
        d = tmp_path / "raw" / x["name"]
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(x))
    A.pack(str(tmp_path / "raw"), str(tmp_path / "packed"))
    rows = {x["name"]: x for x in A.load(str(tmp_path / "packed"))}
    a, b = rows["mission_gone_takeoff_free_1"], rows["mission_gone_fly_free_1"]
    assert a["ok"] is True and a["ok_as_flown"] is False
    assert b["ok"] is False and "ok_as_flown" not in b


def test_wander_and_nearest_pass_for_every_strength_of_the_noise():
    t = np.arange(0, 20, 0.1)
    place = np.zeros((len(t), 7), np.float32)
    place[:, 0], place[:, 3] = t, -1.0
    hover = place.copy()
    hover[t > 15, 1] = 0.3  # 0.3 m off its place for a while
    hover[t > 18, 1] = 5.0  # after the landing began: does not count
    past = place.copy()
    past[:, 1], past[:, 2] = np.interp(t, [5, 15], [0, 5]), -0.68  # passes the pole 0.58 m beside its middle
    past[t > 18, 1:3] = 2.7, -0.1  # landed on it: does not count
    def one(name, mode, world, noise=0.3, fault="none"):  # noqa: E306
        return dict(name=name, mode=mode, world=world, fault=fault, imu_noise=noise, truth_t0_wall=100.0, events=[["offboard", 105.0], ["landing", 118.0], ["landing", 119.0]])
    rows = [one("a", "hover", "free"), one("b", "mission", "pole"), one("c", "mission", "free"), one("d", "mission", "pole", fault="gone"), one("e", "hover", "free", noise=1.0)]
    q = A.by_noise(rows, dict(a=hover, b=past, c=past, d=place, e=place))
    assert [x["noise"] for x in q] == [0.3, 1.0] and q[0]["hovers"] == 1 and q[1]["near_m"] == [] and q[1]["farthest_m"] == [0.0]
    assert q[0]["farthest_m"][0] == pytest.approx(0.3, abs=0.001) and 0.1 < q[0]["wander_m"][0] < 0.2
    assert q[0]["near_m"] == [pytest.approx(0.5, abs=0.01)]


def test_packed_logs_keep_five_decimals():
    """15 digits of noise cannot be packed; a hundredth of a millimetre is enough."""
    line = b'{"wall": 1798375303.143, "n": -0.19571830332279205, "goal": [1.0, 2.123456789], "note": "at 0.123456789", "k": 7, "x": null}'
    assert json.loads(A.slim(line)) == {"wall": 1798375303.143, "n": -0.19572, "goal": [1.0, 2.12346], "note": "at 0.123456789", "k": 7, "x": None}
    assert A.slim(b'{"broken') == b'{"broken'  # the last line of a program that was killed


def test_two_series_together(tmp_path, capsys):
    """The same list of flights with each of the two searches: the same names in both folders, one table."""
    for k, folder in enumerate(("one", "two")):
        d = tmp_path / "raw" / folder / "hover_none_free_1"
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(dict(r("hover", "none", air_s=20.0), name=d.name, landed=True, error=None, outcome="done", closest_m=(4.7, 0.1)[k],
                                                         events=[["offboard", 1e9], ["landing", 1e9 + 10]])))
        T = np.zeros((400, 7))
        T[:, 0] = np.arange(400) / 20 + 1e9
        T[200:, 1] = 0.1 * k
        np.savez_compressed(d / "truth.npz", truth=T, events=np.zeros((0, 2)), world="free")
        A.pack(str(tmp_path / "raw" / folder), str(tmp_path / folder))
    rows, truth = A.load_all([str(tmp_path / "one"), str(tmp_path / "two")])
    assert len(rows) == 2 and len(truth) == 2 and {x["name"] for x in rows} == set(truth)
    assert A.main([str(tmp_path / "one"), str(tmp_path / "two")]) == 0
    assert "2 flights, 1 as expected" in capsys.readouterr().out
