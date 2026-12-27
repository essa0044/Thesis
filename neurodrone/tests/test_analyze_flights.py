"""scripts/analyze_flights.py: one line per run of fly_mission.py on the real hardware."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_flights as A  # noqa: E402


def write(folder, rows):
    folder.mkdir(parents=True)
    with open(folder / "flight.jsonl", "w") as f:
        for i, r in enumerate(rows):
            f.write(json.dumps(dict(dict(t=float(i), wall=1.7e9 + i), **r)) + "\n")


def ctl(phase, n, goal=(3.0, 0.0, -1.0), ahead=None, vio_ok=True, **kw):
    return dict(kind="ctl", phase=phase, n=n, e=0.0, d=-1.0, goal=goal, guard_dist=ahead, vio_ok=vio_ok, **kw)


RUN = [dict(kind="start", settings=dict(mode="carry", instruction="the black box", no_px4=True)),
       dict(kind="facts", vio_hz=59.8, vio_lag_ms=71.0, vlm_s=4.9),
       ctl("search", 0.0, None), dict(kind="vlm", accepted=None, latency_s=4.6, dist_m=4.5, text='{"found": true}'), dict(kind="vlm_cut_off"),
       dict(kind="vlm", accepted=[3, 0, -1], latency_s=5.0, dist_m=4.4, text='{"found": true}'),
       ctl("fly", 0.5), ctl("blocked", 1.0, ahead=1.1), ctl("avoid", 1.5, ahead=0.9), dict(kind="event", what="vio lost", why="tracking lost"), ctl("blocked", 1.5, vio_ok=False),
       ctl("fly", 2.0), ctl("arrived", 2.9), dict(kind="event", what="end", outcome="arrived", why="", n=2.9, e=0.1, d=-1.0), dict(kind="tape", target_m=1.62)]


def test_one_line_per_run(tmp_path):
    write(tmp_path / "20270108_101500_carry", RUN)
    x = A.one(str(tmp_path / "20270108_101500_carry"))
    assert (x["mode"], x["target"], x["outcome"], x["answers"], x["cut_off"], x["vio_lost"]) == ("carry", "the black box", "arrived", 2, 1, 1)
    assert x["tape_m"] == 1.62 and x["answer_s"] == pytest.approx(4.8) and x["vio_hz"] == 59.8 and x["lag_ms"] == 71
    assert x["from_goal_m"] == pytest.approx(0.141, abs=0.01) and x["stopped"] == 1 and x["went_round"] == 1 and x["nearest_m"] == 0.9
    assert x["seconds"] == pytest.approx(11.0)  # from the first control step to the end


def test_a_run_that_never_began(tmp_path):
    write(tmp_path / "a", [RUN[0], dict(kind="facts", vio_hz=12.0, vio_lag_ms=80.0, vlm_s=None), dict(kind="event", what="no go", names=["VIO", "VLM"])])
    x = A.one(str(tmp_path / "a"))
    assert x["outcome"] == "NO GO: VIO, VLM" and x["seconds"] is None and x["answers"] == 0


def test_the_whole_folder(tmp_path, capsys):
    write(tmp_path / "b1", RUN)
    write(tmp_path / "b2", RUN[:-1])
    (tmp_path / "b3").mkdir()  # not a run
    assert A.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("the black box") == 2 and "2 runs, 2 done or arrived" in out
    assert len(open(tmp_path / "runs.csv").read().splitlines()) == 3


def _hover(amp=0.1, vlm=False):
    """30 s in the hover with one control step every 0.1 s; the first 2 s, in which it comes to a stand, do not count."""
    import math
    rows = [dict(kind="start", settings=dict(mode="hover", instruction="the black box" if vlm else None, note="battery 2"))]
    rows += [dict(kind="ctl", t=i / 10, phase="hover", n=1.0 + (0.8 if i < 15 else amp * math.sin(i / 10)), e=2.0, d=-1.0 - 0.02 * (i % 2), vio_ok=True, wall=1.7e9 + i / 10) for i in range(300)]
    return rows + [dict(kind="event", t=30.0, what="end", outcome="done", why="", n=1.0, e=2.1, d=-1.0)]


def test_the_hover_and_its_limit(tmp_path):
    """docs/PLAN.md, step 10: within 0.3 m of its spot with the VLM answering -> small flights; not -> the optical-flow sensor."""
    write(tmp_path / "h", _hover())
    (tmp_path / "h" / "link.log").write_text("1.0 [link] 60 positions/s to PX4, 0 too old so far, 0 bytes waiting\n2.0 [link] 47 positions/s to PX4, 3 too old so far, 0 bytes waiting\n")
    x = A.one(str(tmp_path / "h"))
    assert x["spot_max_m"] == pytest.approx(0.1, abs=0.03) and x["spot_rms_m"] == pytest.approx(0.07, abs=0.02) and x["height_m"] == pytest.approx(0.02)
    assert x["to_px4_hz"] == 47 and x["note"] == "battery 2"
    write(tmp_path / "far", _hover(0.5))
    assert A.one(str(tmp_path / "far"))["spot_max_m"] > 0.4


def test_a_mission_is_no_hover_but_has_an_end(tmp_path):
    write(tmp_path / "m", RUN)
    x = A.one(str(tmp_path / "m"))
    assert x["spot_max_m"] is None and x["from_start_m"] == pytest.approx(2.9, abs=0.01)  # how far from the first control step it ended


def test_an_empty_column_is_not_printed(tmp_path, capsys):
    write(tmp_path / "b1", RUN)
    A.main([str(tmp_path)])
    head = capsys.readouterr().out.splitlines()[0]
    assert "spot max m" not in head and "tape m" in head and "note" not in head
