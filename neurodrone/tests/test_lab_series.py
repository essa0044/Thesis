"""scripts/lab_series.py: the list of runs, what it asks, and that nothing gets lost. fly_mission.py is played by a function that writes a log."""
import collections
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import fly_mission as fm  # noqa: E402
import lab_series as L  # noqa: E402


def test_the_carried_series():
    runs = L.make_plan("carried")
    assert len(runs) == 21 and [r["nr"] for r in runs] == list(range(1, 22)) and len({r["name"] for r in runs}) == 21
    assert collections.Counter(r["way"] for r in runs) == dict(free=9, pole=9, absent=3)
    assert runs[0]["name"] == "01_black_box_free_front" and runs[-1]["name"] == "21_yellow_ball_absent" or runs[-1]["name"].startswith("21_yellow_ball")


@pytest.mark.parametrize("repeats, n", [(3, 36), (2, 24)])
def test_the_flights_are_pairs_in_changing_order(repeats, n):
    runs = L.make_plan("flights", repeats)
    assert len(runs) == n
    first = []
    for a, b in zip(runs[::2], runs[1::2]):  # the two searches directly after each other, everything else the same
        assert {a["search"], b["search"]} == {"sweep", "active"} and [a[k] for k in ("target", "way", "start")] == [b[k] for k in ("target", "way", "start")]
        first.append(a)
    for key in ("target", "way", "start"):  # which one goes first must not hang together with anything else
        for v in {r[key] for r in first}:
            c = collections.Counter(r["search"] for r in first if r[key] == v)
            assert abs(c["sweep"] - c["active"]) <= 2 and min(c["sweep"], c["active"]) >= 1, (key, v, c)


def test_every_run_can_be_started():
    for series in ("carried", "flights"):
        for r in L.make_plan(series):
            a = fm.arguments(L.options_of(r, series, "/tmp/x", "--alt 1.2"))
            assert a.instruction == r["target"] and a.search == r["search"] and a.no_questions and a.alt == 1.2 and a.wifi_off == (series == "flights") and a.phone == (series == "carried")
            assert L.set_up(r, series)


class Lab:
    """A person at the keyboard and a flight program: outcomes and answers in the order in which they are needed."""

    def __init__(self, folder, outcomes, answers):
        self.outcomes, self.answers, self.said, self.flown = list(outcomes), list(answers), [], []
        self.s = L.Series("carried", str(folder), ask=self.ask, say=self.said.append, run=self.fly)

    def ask(self, q):
        self.said.append(q)
        return self.answers.pop(0)

    def fly(self, args):
        out, name = self.outcomes.pop(0), args[args.index("--out") + 1]
        self.flown.append(os.path.basename(name))
        if out is None:
            return 1
        os.makedirs(name)
        rows = [dict(kind="start", t=0.0, settings=dict(mode="carry", instruction="x"))]
        rows += [dict(kind="event", t=1.0, what="no go", names=["VIO"])] if out == "NO GO" else [
            dict(kind="ctl", t=1.0, wall=1.0, phase="search", n=0.0, e=0.0, d=-1.0, yaw=0.0), dict(kind="event", t=9.0, what="end", outcome=out, why="", n=1.0, e=0.0, d=-1.0)]
        with open(os.path.join(name, "flight.jsonl"), "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        return 0


def test_two_runs_then_a_break_then_on(tmp_path):
    #                                       ready  right  tape   touched special counts
    lab = Lab(tmp_path, ["arrived", "not found"], ["", "y", "1,62", "n", "", "y", "", "n", "sun in the camera", "y", "q"])
    lab.s.go()
    assert lab.flown == ["01_black_box_free_front", "02_black_box_free_right"] and "2 of 21 done" in lab.said[-1]
    n = json.load(open(tmp_path / "01_black_box_free_front" / "notes.json"))
    assert n["tape_m"] == 1.62 and n["right_object"] and not n["touched"] and n["valid"] and n["outcome"] == "arrived"
    assert json.load(open(tmp_path / "02_black_box_free_right" / "notes.json"))["remark"] == "sun in the camera"
    again = Lab(tmp_path, [], ["q"])  # the next day
    again.s.go()
    assert any("Run 3 of 21" in x for x in again.said)


def test_a_run_that_did_not_start_or_does_not_count_comes_again(tmp_path):
    lab = Lab(tmp_path, ["NO GO", None, "arrived", "arrived"],
              ["", "", "", "y", "1.5", "n", "", "n", "the pole stood in the way", "", "y", "1.6", "n", "", "y", "q"])
    lab.s.go()
    assert lab.flown == ["01_black_box_free_front"] * 4
    names = sorted(os.listdir(tmp_path))
    assert {"01_black_box_free_front", "01_black_box_free_front_nogo1", "01_black_box_free_front_void1"} <= set(names)
    assert "the pole stood in the way" in json.load(open(tmp_path / "01_black_box_free_front_void1" / "notes.json"))["remark"]
    assert any("never because the result is bad" in x for x in lab.said)


def test_something_invented_is_written_down(tmp_path):
    lab = Lab(tmp_path, [], [])
    r = lab.s.plan["runs"][-1]
    lab.answers = ["the fire extinguisher", "0.9", "n", "", "y"]
    n = L.ask_notes(r, "arrived", "carried", lab.ask, lab.said.append)
    assert n["right_object"] is False and n["remark"] == "went to: the fire extinguisher"


def test_the_settings_of_a_series_do_not_change(tmp_path):
    L.Series("flights", str(tmp_path), options="--alt 1.0")
    assert L.Series("flights", str(tmp_path)).plan["options"] == "--alt 1.0"
    with pytest.raises(SystemExit):
        L.Series("flights", str(tmp_path), options="--alt 1.2")


def test_flights_need_screen(tmp_path, monkeypatch):
    monkeypatch.delenv("STY", raising=False)
    monkeypatch.delenv("TMUX", raising=False)
    with pytest.raises(SystemExit) as e:
        L.main(["flights", "--out", str(tmp_path)])
    assert "screen" in str(e.value)
    with pytest.raises(SystemExit):
        L.main(["flights", "--out", str(tmp_path / "b"), "--options", "--no-such-option"])
