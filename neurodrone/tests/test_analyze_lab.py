"""scripts/analyze_lab.py on made-up series: what counts as a success, the pairs, the comparison with the simulation."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_lab as A  # noqa: E402
import lab_series as L  # noqa: E402

GOOD = dict(way="free", outcome="arrived", right_object=True, touched=False, tape_m=1.6)


@pytest.mark.parametrize("kw, why", [
    ({}, ""), (dict(tape_m=2.6), "stopped 2.6 m"), (dict(tape_m=0.4), "stopped 0.4 m"), (dict(right_object=False), "wrong object"), (dict(touched=True), "touched"),
    (dict(outcome="timeout (180 s in the air)"), "timeout"), (dict(tape_m=None), "not measured"), (dict(outcome="not found (looked in every direction)"), "not found"),
    (dict(way="absent", outcome="not found (x)", right_object=None, tape_m=None), ""), (dict(way="absent", right_object=False), "went to something")])
def test_what_counts_as_in_the_simulation(kw, why):
    got = A.judge(dict(GOOD, **kw))
    assert (got == "") if why == "" else why in got


def _series(folder, series, seconds, spoil=lambda r, n: n):
    """seconds(run) -> until the place is confirmed. Logs as fly_mission.py writes them."""
    s = L.Series(series, str(folder))
    for r in s.plan["runs"]:
        d = folder / r["name"]
        d.mkdir()
        t1, rows = seconds(r), [dict(kind="start", settings=dict(mode="mission", instruction=r["target"]))]
        absent = r["way"] == "absent"
        for i in range(int(10 * (t1 + 10))):
            t = i / 10
            rows.append(dict(kind="ctl", t=t, wall=1.7e9 + t, phase="search" if t < t1 or absent else "fly", note="", yaw=0.0, n=0.0, e=0.0, d=-1.0, goal=None if absent else [3, 0, -1], vio_ok=True))
        rows += [dict(kind="vlm", t=1.0, latency_s=5.0)] * 4 + [dict(kind="event", t=t1 + 10, what="end", outcome="not found" if absent else "arrived", why="", n=2.0, e=0.0, d=-1.0)]
        with open(d / "flight.jsonl", "w") as f:
            f.writelines(json.dumps(x) + "\n" for x in rows)
        n = dict(outcome="not found" if absent else "arrived", right_object=None if absent else True, tape_m=None if absent else 1.5, touched=False, remark="", valid=True, version="abc", at="2027-02-01 10:00")
        with open(d / "notes.json", "w") as f:
            json.dump(spoil(r, n), f)
    return s


def test_a_whole_series_of_flights(tmp_path, capsys):
    def spoil(r, n):
        return dict(n, right_object=False, remark="went to the window") if r["nr"] == 5 else n
    _series(tmp_path, "flights", lambda r: dict(front=10, right=20, behind=30)[r["start"]] + (15 if r["search"] == "sweep" else 0) + r["nr"] % 3, spoil)
    sim = tmp_path / "sim.json"
    sim.write_text(json.dumps(dict(runs=[dict(world="nd_test", success=True, t_goal_s=12.0, vlm_n=5, standoff_m=1.9)] * 3)))
    assert A.main([str(tmp_path), "--simulation", str(sim), "--figure", str(tmp_path / "f.png")]) == 0
    out = capsys.readouterr().out
    assert "36 of 36 runs" in out and "35 of 36" in out and "wrong object (went to the window)" in out
    line = next(x for x in out.splitlines() if "until the place is confirmed" in x and "Sweep minus" in x)
    assert "15." in line or "14." in line
    assert "18 pairs" in line and "p < 0.001" in line and "3 of 3" in out  # the simulation's flights
    assert (tmp_path / "f.png").stat().st_size > 20000 and len(open(tmp_path / "lab.csv").read().splitlines()) == 37


def test_the_carried_series_and_what_does_not_count(tmp_path, capsys):
    s = _series(tmp_path, "carried", lambda r: 20)
    r = s.plan["runs"][0]
    p = tmp_path / r["name"] / "notes.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text()), valid=False, remark="does not count: the pole was still there")))
    s.put_aside(r, "void")
    assert A.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "20 of 21 runs" in out and "object not in the room | 3 of 3" in out and "the pole was still there" in out and "Sweep minus" not in out


def test_the_statistics():
    c = A.compare(np.array([5.0, 6.0, 7.0, 5.5, 6.5, 6.0]))
    assert c["mean"] == 6.0 and 5 < c["low"] < 6 < c["high"] < 7 and c["p"] == pytest.approx(2 / 64)  # exact: all signs equal, twice
    assert A.compare(np.array([1.0, 2.0]))["mean"] is None
    lo, hi = A.wilson(18, 18)
    assert hi == 1.0 and 0.80 < lo < 0.84
