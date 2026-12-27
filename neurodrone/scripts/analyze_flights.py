#!/usr/bin/env python3
"""One line per run of fly_mission.py on the real hardware, carried by hand or flown. [JETSON or LAPTOP]

    python scripts/analyze_flights.py ~/nd_results/flights        # every run in this folder; also written to runs.csv in it

seconds: from the first control step to the end. answers: of the VLM; cut off: calls broken off to protect the VIO. from goal: distance between
the last position and the goal, both as the VIO believes them. nearest: the least distance to something in the way that the guard saw.
tape: the true distance, typed in at the end. spot max, spot rms: hover only, how far it was from its middle place (from 2 s after the beginning; as the VIO believes) - the
limit of step 10 is 0.3 m. height: how much the height changed meanwhile. from start: distance between the first and the last position (a square, or carried back onto the mark:
the drift). to PX4: least positions per second that the link handed on (link.log). Columns without any value are left out."""
import _path  # noqa: F401
import argparse
import csv
import glob
import gzip
import json
import math
import os
import re
import statistics
import sys

import numpy as np

COLUMNS = ("run", "mode", "target", "outcome", "seconds", "answers", "answer_s", "cut_off", "stopped", "went_round", "nearest_m", "from_goal_m", "tape_m",
           "spot_max_m", "spot_rms_m", "height_m", "from_start_m", "vio_lost", "vio_hz", "to_px4_hz", "lag_ms", "note")
STANDS_AFTER_S = 2.0


def rows_of(folder):
    p = os.path.join(folder, "flight.jsonl")
    with (open(p) if os.path.exists(p) else gzip.open(p + ".gz", "rt")) as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                pass  # the last line of a run that was cut off


def hovering(ctl) -> dict:
    """How well it kept its place."""
    at = [r for r in ctl if r["phase"] == "hover" and r["t"] - ctl[0]["t"] > STANDS_AFTER_S and r.get("vio_ok", True)]
    if len(at) < 20:
        return dict(spot_max_m=None, spot_rms_m=None, height_m=None)
    n, e, d = (np.array([r[k] for r in at], float) for k in "ned")
    far = np.hypot(n - np.median(n), e - np.median(e))
    return dict(spot_max_m=round(float(far.max()), 2), spot_rms_m=round(float(np.sqrt(np.mean(far ** 2))), 2), height_m=round(float(np.ptp(d)), 2))


def least_to_px4(folder):
    try:
        with open(os.path.join(folder, "link.log")) as f:
            v = [int(x) for x in re.findall(r"(\d+) positions/s to PX4", f.read())]
    except OSError:
        return None
    return min(v) if v else None


def one(folder) -> dict:
    rows = list(rows_of(folder))
    kinds = {}
    for r in rows:
        kinds.setdefault(r["kind"], []).append(r)
    events = kinds.get("event", [])

    def first(kind, key):
        return kinds[kind][0].get(key) if kind in kinds else None

    def times(phase, ctl):  # how often the drone changed into this phase
        return sum(b["phase"] == phase and a["phase"] != phase for a, b in zip(ctl, ctl[1:]))
    s = first("start", "settings") or {}
    ctl, end = kinds.get("ctl", []), next((r for r in reversed(events) if r["what"] == "end"), None)
    nogo = next((r for r in events if r["what"] == "no go"), None)
    goal = next((r["goal"] for r in reversed(ctl) if r.get("goal")), None)
    ahead = [r["guard_dist"] for r in ctl if r.get("guard_dist") is not None and r["phase"] in ("fly", "blocked", "avoid")]
    lat = [r["latency_s"] for r in kinds.get("vlm", []) if r.get("latency_s") is not None]
    good = [r for r in ctl if r.get("vio_ok", True)]
    return dict(run=os.path.basename(os.path.normpath(folder)), mode=s.get("mode"), target=s.get("instruction"),
                outcome="NO GO: " + ", ".join(nogo["names"]) if nogo else "broken off" if end is None else end["outcome"] + (f" ({end['why']})" if end.get("why") else ""),
                seconds=round(end["t"] - ctl[0]["t"], 1) if ctl and end else None, answers=len(kinds.get("vlm", [])),
                answer_s=round(statistics.median(lat), 1) if lat else None, cut_off=len(kinds.get("vlm_cut_off", [])),
                stopped=times("blocked", good), went_round=times("avoid", good), nearest_m=round(min(ahead), 2) if ahead else None,
                from_goal_m=round(math.hypot(end["n"] - goal[0], end["e"] - goal[1]), 2) if end and goal and end.get("n") is not None else None,
                tape_m=first("tape", "target_m"), note=s.get("note") or None, to_px4_hz=least_to_px4(folder), **hovering(ctl),
                from_start_m=round(math.hypot(end["n"] - ctl[0]["n"], end["e"] - ctl[0]["e"]), 2) if end and ctl and end.get("n") is not None else None, vio_lost=sum(r["what"] == "vio lost" for r in events), vio_hz=first("facts", "vio_hz") and round(first("facts", "vio_hz"), 1),
                lag_ms=first("facts", "vio_lag_ms") and round(first("facts", "vio_lag_ms")))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", default="~/nd_results/flights")
    a = ap.parse_args(argv)
    folder = os.path.expanduser(a.folder)
    runs = [one(os.path.dirname(p)) for p in sorted(glob.glob(os.path.join(folder, "*", "flight.jsonl*")))]
    if not runs:
        print(f"no runs in {folder}")
        return 1
    with open(os.path.join(folder, "runs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(runs)
    shown = [c for c in COLUMNS if any(r[c] is not None for r in runs)]
    text = [[c.replace("_", " ") for c in shown]] + [["-" if r[c] is None else str(r[c]) for c in shown] for r in runs]
    width = [max(len(x[i]) for x in text) for i in range(len(shown))]
    for x in text:
        print("  ".join(v.ljust(n) for v, n in zip(x, width)).rstrip())
    lost = sum(r["outcome"].startswith("not found") for r in runs)
    print(f"\n{len(runs)} runs, {sum(r['outcome'].split(' ')[0] in ('done', 'arrived') for r in runs)} done or arrived{f', {lost} not found' if lost else ''}; also in {os.path.join(folder, 'runs.csv')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
