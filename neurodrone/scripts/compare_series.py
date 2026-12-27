#!/usr/bin/env python3
"""Series of simulated missions side by side: the same flights with the VLM on other computers or with other flight rules.

    python scripts/compare_series.py NAME=FOLDER[,FOLDER] [NAME=FOLDER[,FOLDER] ...] [--out runs.csv]

FOLDER holds the logs of one series (nd_*.jsonl, sim/run_series.sh). Prints one column per series, writes one row per run.
Stage 2c (thesis, section "Stage 2c"; results/stage2c/README.md has the whole command). Each run gets the values of
analyze_series.py and these:
  look_s, turn_s, way_s    time until the arrival: standing and waiting for answers / turning to the next view / on the way
                           (flying, going around, stopped by the guard)
  answers_to_goal          VLM answers until the goal was accepted; vlm_n counts all of the run
  boxes                    answers that found the object
  goal_beside_first_m      how far the first accepted goal lies beside the line from the drone (when it accepted it) to the
  goal_beside_last_m       target's centre, + = to the right; the same for the last goal of the flight
  goal_moved_m             distance between the two
  answers_with_goal        answers with a box and a usable depth; answers_wrong: those whose own goal lies more than 2.75 m
                           from the target's surface (aim 1.5 m): a pole in the box, or a depth from behind the target
  worst_goal_m             farthest goal that the drone was flying to, measured from the target's surface
"""
import argparse
import csv
import glob
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_series as A  # noqa: E402

WRONG_M = 2.75  # a goal farther than this from the target's surface is wrong


def run_values(path, worlds_dir):
    r = A.analyze_run(path, worlds_dir)
    with open(path) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    ctl = [x for x in rows if x["kind"] == "ctl"]
    vlm = [x for x in rows if x["kind"] == "vlm"]
    accepted = next((x["t"] for x in vlm if x.get("accepted")), None)
    arrived = next((x["t"] for x in ctl if x["phase"] == "arrived"), None)
    r["boxes"] = sum(x.get("box") is not None for x in vlm)
    r["answers_to_goal"] = sum(x["t"] <= accepted for x in vlm) if accepted is not None else None
    split = dict(look_s=0.0, turn_s=0.0, way_s=0.0)
    for a, b in zip(ctl, ctl[1:]):
        if arrived is not None and b["t"] <= arrived:
            turning = "turning" in (a.get("note") or "")
            split["way_s" if a["phase"] != "search" else "turn_s" if turning else "look_s"] += b["t"] - a["t"]
    r.update({k: round(v, 3) if arrived is not None else None for k, v in split.items()})
    r["goal_beside_first_m"] = r["goal_beside_last_m"] = r["goal_moved_m"] = r["answers_wrong"] = r["worst_goal_m"] = None
    own = [x["goal"] for x in vlm if x.get("goal")]
    r["answers_with_goal"] = len(own)
    world = A.load_world(os.path.join(worlds_dir, f"{r['world']}.sdf"))
    target = world.get(A.target_name(r["instruction"], world) or "")
    goals = [x["goal"] for x in ctl if x.get("goal")]
    if target:
        r["answers_wrong"] = sum(A.surface_dist(target, *g[:2]) > WRONG_M for g in own)
    if target and goals and accepted is not None:
        r["worst_goal_m"] = round(max(A.surface_dist(target, *g[:2]) for g in goals), 3)
        at = next(x for x in ctl if x["t"] >= accepted)
        dn, de = target["n"] - at["n"], target["e"] - at["e"]

        def beside(g):
            return round((dn * (g[1] - at["e"]) - de * (g[0] - at["n"])) / math.hypot(dn, de), 6)
        r["goal_beside_first_m"], r["goal_beside_last_m"] = beside(goals[0]), beside(goals[-1])
        r["goal_moved_m"] = round(math.dist(goals[0][:2], goals[-1][:2]), 6)
    return r


def _v(rows, key, only=lambda r: True):
    return [r[key] for r in rows if only(r) and r.get(key) is not None]


def _f(values, fun=st.median, digits=2):
    return f"{fun(values):.{digits}f}" if values else "–"


def _groups(rows, key):
    """The median of every case (world, target, search), smallest and largest - as in the tables of the thesis."""
    cases = {}
    for r in rows:
        if r.get(key) is not None:
            cases.setdefault((r["world"], r["instruction"], r["search"]), []).append(r[key])
    return [st.median(v) for v in cases.values()]


def _span(values, digits=1):
    return f"{min(values):.{digits}f}–{max(values):.{digits}f}" if values else "–"


def table(series):
    ok = lambda r: r["success"] and not r["absent"]  # noqa: E731
    pole = lambda r: r["prop_clear_m"] is not None and not r["absent"]  # noqa: E731
    lines = [
        ("success", lambda q: f"{sum(r['success'] for r in q)}/{len(q)}"),
        ("time to the goal, medians of the cases (s)", lambda q: _span(_groups(q, "t_arrive_s"))),
        ("the same, median of these medians", lambda q: _f(_groups(q, "t_arrive_s"), digits=1)),
        ("the same, median of all runs", lambda q: _f(_v(q, "t_arrive_s"), digits=1)),
        ("waiting for answers, mean (s)", lambda q: _f(_v(q, "look_s", ok), st.mean, 1)),
        ("turning to the next view, mean (s)", lambda q: _f(_v(q, "turn_s", ok), st.mean, 1)),
        ("on the way, mean (s)", lambda q: _f(_v(q, "way_s", ok), st.mean, 1)),
        ("one VLM answer, medians of the cases (s)", lambda q: _span(_groups(q, "vlm_median_s"), 2)),
        ("one VLM answer, median of the runs (s)", lambda q: _f(_v(q, "vlm_median_s"))),
        ("answers until the goal, medians of the cases", lambda q: _span(_groups(q, "answers_to_goal"), 0)),
        ("answers until the goal, sum: sweep / active", lambda q: " / ".join(str(sum(_v(q, "answers_to_goal", lambda r, s=s: r["search"] == s))) for s in ("sweep", "active"))),
        ("answers per run, medians of the cases", lambda q: _span(_groups(q, "vlm_n"), 0)),
        ("answers in all, with a box", lambda q: f"{sum(_v(q, 'vlm_n'))}, {sum(_v(q, 'boxes'))}"),
        ("first goal beside the line to the target, median (m)", lambda q: _f([abs(x) for x in _v(q, "goal_beside_first_m", ok)])),
        ("last goal beside that line, median (m)", lambda q: _f([abs(x) for x in _v(q, "goal_beside_last_m", ok)])),
        ("answers that gave a goal, wrong ones among them", lambda q: f"{sum(_v(q, 'answers_with_goal'))}, {sum(_v(q, 'answers_wrong'))}"),
        ("farthest goal flown to, from the target's surface (m)", lambda q: _f(_v(q, "worst_goal_m"), max)),
        ("goal moved in flight, median / most (m)", lambda q: f"{_f(_v(q, 'goal_moved_m', ok))} / {_f(_v(q, 'goal_moved_m', ok), max)}"),
        ("stand-off, medians of the cases (m)", lambda q: _span(_groups(q, "standoff_m"), 2)),
        ("stand-off, median, closest, farthest (m)", lambda q: ", ".join(_f(_v(q, "standoff_m", ok), f) for f in (st.median, min, max))),
        ("stand-off below 1.5 m (runs)", lambda q: str(sum(x < 1.5 for x in _v(q, "standoff_m", ok)))),
        ("propellers to the pole, closest / median (m)", lambda q: f"{_f(_v(q, 'prop_clear_m', pole), min)} / {_f(_v(q, 'prop_clear_m', pole))}"),
        ("failed VLM calls, frozen depth steps", lambda q: f"{sum(_v(q, 'vlm_errors'))}, {sum(_v(q, 'depth_frozen_steps'))}"),
        ("simulation speed, slowest run", lambda q: _f(_v(q, "rtf"), min)),
        ("object missing: goal accepted (runs)", lambda q: f"{sum(bool(r['false_goal']) for r in q if r['absent'])}/{sum(r['absent'] for r in q)}" if any(r["absent"] for r in q) else "–"),
    ]
    out = ["| | " + " | ".join(series) + " |", "|---|" + "---|" * len(series)]
    return "\n".join(out + ["| " + " | ".join([name] + [fun(q) for q in series.values()]) + " |" for name, fun in lines])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("series", nargs="+", metavar="NAME=FOLDER[,FOLDER]")
    ap.add_argument("--worlds", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sim", "worlds"))
    ap.add_argument("--out", help="CSV with one row per run")
    a = ap.parse_args(argv)
    series = {}
    for s in a.series:
        name, _, folders = s.partition("=")
        paths = [p for d in folders.split(",") for p in sorted(glob.glob(os.path.join(d, "nd_*.jsonl")))]
        if not paths:
            raise SystemExit(f"{name}: no nd_*.jsonl in {folders or '(no folder given)'}")
        series[name] = [run_values(p, a.worlds) for p in paths]
    print(table(series))
    if a.out:
        rows = [dict(series=name, **r) for name, q in series.items() for r in q]
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(a.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
