"""scripts/compare_series.py: where the time of a simulated mission goes, and how far beside the target the goals lie."""
import csv
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import compare_series as C  # noqa: E402

WORLDS = os.path.join(HERE, "..", "sim", "worlds")


def _log(path, instruction="the red box", found=True):
    """Looks 2 s, turns 1 s, looks 1 s, then flies 3 s to the red box (east 12). The goal is first 0.9 m beside the line, at last 0.4 m."""
    rows = [dict(t=0.0, kind="start", instruction=instruction, world="nd_test", settings=dict(search="sweep")), dict(t=10.0, kind="offboard")]
    goal = None
    for i in range(140):
        t = i * 0.05
        phase, note, e = ("search", "looking at +0 deg", 0.0) if t < 2 else ("search", "turning to +30 deg", 0.0) if t < 3 else ("search", "looking at +30 deg", 0.0)
        if found and t >= 4:
            phase, note, e = "fly", "", (t - 4) * 3
            goal = [0.9, 10.0, -2.0] if t < 6 else [0.4, 10.5, -2.0]
        rows.append(dict(t=round(10 + t, 3), kind="ctl", phase=phase, note=note, n=0.0, e=round(e, 3), d=-2.0, goal=goal))
        if i in (38, 58, 78, 120):  # 1.9 s nothing, 2.9 s box, 3.9 s box and accepted, 6 s once more in flight
            box = [0.4, 0.4, 0.6, 0.6] if found and i > 38 else None
            own = None if not box else [0.0, 5.0, -2.0] if i == 120 else [0.9, 10.0, -2.0]  # the last answer: a pole's depth in the box
            rows.append(dict(t=round(10 + t + 0.01, 3), kind="vlm", box=box, latency_s=0.4, goal=own, accepted=[0.9, 10.0, -2.0] if found and i >= 78 else None))
    if found:
        rows.append(dict(t=17.0, kind="ctl", phase="arrived", note="", n=0.0, e=9.0, d=-2.0, goal=goal))
    rows.append(dict(t=18.0, kind="end", outcome="arrived" if found else "timeout", duration_s=8.0, n=0.0, e=9.0, d=-2.0))
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_time_until_the_arrival_is_split_into_looking_turning_and_flying(tmp_path):
    _log(tmp_path / "nd_a.jsonl")
    r = C.run_values(str(tmp_path / "nd_a.jsonl"), WORLDS)
    assert r["look_s"] == pytest.approx(3.0, abs=0.06) and r["turn_s"] == pytest.approx(1.0, abs=0.06) and r["way_s"] == pytest.approx(3.0, abs=0.06)
    assert r["look_s"] + r["turn_s"] + r["way_s"] == pytest.approx(r["t_arrive_s"], abs=0.06)


def test_answers_until_the_goal_and_the_place_of_the_goals(tmp_path):
    _log(tmp_path / "nd_a.jsonl")
    r = C.run_values(str(tmp_path / "nd_a.jsonl"), WORLDS)
    assert r["answers_to_goal"] == 3 and r["vlm_n"] == 4 and r["boxes"] == 3
    assert abs(r["goal_beside_first_m"]) == pytest.approx(0.9, abs=0.01) and abs(r["goal_beside_last_m"]) == pytest.approx(0.4, abs=0.01)
    assert r["goal_moved_m"] == pytest.approx(0.71, abs=0.01)


def test_single_wrong_answers_are_counted_and_the_goals_flown_to_are_judged(tmp_path):
    _log(tmp_path / "nd_a.jsonl")
    r = C.run_values(str(tmp_path / "nd_a.jsonl"), WORLDS)
    assert r["answers_with_goal"] == 3 and r["answers_wrong"] == 1
    assert r["worst_goal_m"] == pytest.approx(1.553, abs=0.01)  # [0.9, 10.0] to the box: 1.5 m in front of it, 0.4 m beside its side


def test_a_missing_object_has_no_goal(tmp_path):
    _log(tmp_path / "nd_a.jsonl", instruction="the yellow ball", found=False)
    r = C.run_values(str(tmp_path / "nd_a.jsonl"), WORLDS)
    assert r["absent"] and not r["false_goal"] and r["success"] and r["boxes"] == 0
    assert r["answers_to_goal"] is None and r["goal_beside_first_m"] is None


def test_table_and_file(tmp_path, capsys):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    _log(tmp_path / "one" / "nd_a.jsonl")
    _log(tmp_path / "two" / "nd_b.jsonl", instruction="the yellow ball", found=False)
    assert C.main([f"fast={tmp_path}/one", f"absent={tmp_path}/two", "--worlds", WORLDS, "--out", str(tmp_path / "runs.csv")]) == 0
    out = capsys.readouterr().out
    assert "| fast | absent |" in out.splitlines()[0] and "1/1" in out
    rows = list(csv.DictReader(open(tmp_path / "runs.csv")))
    assert [r["series"] for r in rows] == ["fast", "absent"] and rows[0]["answers_to_goal"] == "3"


def test_an_empty_folder_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        C.main([f"fast={tmp_path}", "--worlds", WORLDS])
