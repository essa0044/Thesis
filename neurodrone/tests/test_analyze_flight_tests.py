"""scripts/analyze_flight_tests.py: the flights of sim/run_flight_tests.sh -> one small folder and the tables of its README."""
import json
import os
import sys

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
        (d / "px4_px4.log").write_text("x" * 100)
    A.pack(str(src), str(dst))
    rows = A.load(str(dst))
    assert [x["name"] for x in rows] == ["mission_none_free_1", "mission_none_free_2"]
    z = np.load(dst / "truth_10hz.npz")
    a = z["mission_none_free_2"]
    assert a.shape == (20, 7) and a.dtype == np.float32 and a[0, 0] == 0 and a[-1, 0] == pytest.approx(1.9) and a[0, 1] == 2
    assert os.path.getsize(dst / "logs.tar.xz") > 0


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
