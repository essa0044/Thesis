"""scripts/analyze_search.py: how long the search took until the goal was confirmed, how far the drone turned for it, and the comparison direction by direction."""
import io
import json
import os
import sys
import tarfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_search as S  # noqa: E402


def ctl(t, phase, yaw, note=""):
    return dict(kind="ctl", wall=1000.0 + t, phase=phase, yaw=yaw, note=note)


FLIGHT = ([ctl(0.05 * i, "search", 0.0, "looking at +0 deg") for i in range(100)] + [ctl(5 + 0.05 * i, "search", 1.0 * i, "turning to +60 deg") for i in range(60)]
          + [ctl(8 + 0.05 * i, "search", 60.0, "looking at +60 deg") for i in range(200)] + [ctl(18 + 0.05 * i, "fly", 60.0) for i in range(100)])


def test_from_the_beginning_of_the_search_to_the_confirmed_goal():
    x = S.search_of(FLIGHT)
    assert x["search_s"] == pytest.approx(18.0) and x["turned"] == pytest.approx(60, abs=1) and x["views"] == 2


def test_never_found_counts_to_the_end():
    x = S.search_of(FLIGHT[:-100])
    assert x["search_s"] == pytest.approx(17.95) and not x["confirmed"]


def test_turning_through_north_is_no_whole_turn():
    x = S.search_of([ctl(0.05 * i, "search", (170 + i + 180) % 360 - 180, "turning to 200 deg") for i in range(30)])
    assert x["turned"] == pytest.approx(29, abs=0.1)


def _pack(folder, secs):
    """One flight per direction; the goal is confirmed after so many seconds."""
    folder.mkdir()
    rows = []
    with tarfile.open(folder / "logs.tar.xz", "w:xz") as t:
        for deg, s in secs.items():
            name = f"mission_none_at{deg}_1"
            rows.append(dict(name=name, world=f"at{deg}", fault="none", ok=True, outcome="arrived", vlm_answers=int(s // 5), air_s=s + 16))
            log = "\n".join(json.dumps(r) for r in [ctl(0, "search", 0.0, "looking at +0 deg"), ctl(s, "fly", 0.0)]).encode()
            i = tarfile.TarInfo(f"{name}/flight.jsonl")
            i.size = len(log)
            t.addfile(i, io.BytesIO(log))
    (folder / "flights.json").write_text(json.dumps(rows))


def test_two_searches_compared_direction_by_direction(tmp_path, capsys):
    _pack(tmp_path / "slow", {d: 40.0 + d / 10 for d in range(0, 360, 30)})
    _pack(tmp_path / "fast", {d: 20.0 + d / 10 for d in range(0, 360, 30)})
    rows = S.load(str(tmp_path / "slow"))
    assert len(rows) == 12 and rows[0]["search_s"] == 40.0 and rows[0]["deg"] == 0
    d, lo, hi, p = S.compare(rows, S.load(str(tmp_path / "fast")))
    assert d == pytest.approx(20) and lo == pytest.approx(20) == hi and p < 0.001
    assert S.main([str(tmp_path / "slow"), str(tmp_path / "fast")]) == 0
    out = capsys.readouterr().out
    assert "slow - fast: 20.0 s" in out and "| slow | 12 | 12 |" in out
