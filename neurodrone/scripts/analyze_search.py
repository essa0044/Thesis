#!/usr/bin/env python3
"""How long does a search take? The flights with the object in 24 directions (worlds at0 ... at345 of sih_world.py), one packed series per search.

    python scripts/analyze_search.py results/search_directions/sweep results/search_directions/active results/search_directions/round

For every series: how many flights found the object, seconds from OFFBOARD until two answers agreed on its place (the goal is confirmed), VLM answers, how far the drone
turned; for every pair of series: the difference, direction by direction, with a 95 % interval (bootstrap over the directions) and a sign-flip permutation test.
A flight that did not find the object has no search time; it is counted under "found"."""
import _path  # noqa: F401
import argparse
import itertools
import json
import os
import re
import sys
import tarfile

import numpy as np


def search_of(rows) -> dict:
    """rows: the flight program's log. The search begins with the first control step and ends when the drone sets off ("fly")."""
    ctl = [r for r in rows if r.get("kind") == "ctl"]
    if not ctl:
        return dict(search_s=None, confirmed=False, turned=0.0, views=0)
    fly = next((r["wall"] for r in ctl if r["phase"] == "fly"), None)
    looking = [r for r in ctl if r["phase"] == "search"]
    yaw = np.unwrap(np.radians([r["yaw"] for r in looking])) if looking else np.zeros(1)
    at = [m.group(1) for m in (re.match(r"looking at ([+-]?\d+) deg", r.get("note") or "") for r in looking) if m]
    return dict(search_s=round((fly if fly is not None else ctl[-1]["wall"]) - ctl[0]["wall"], 2), confirmed=fly is not None,
                turned=float(np.degrees(np.abs(np.diff(yaw)).sum())), views=len([k for k, _ in itertools.groupby(at)]))


def load(folder: str):
    """The flights of a packed series with the object at a known place, in the order of the directions."""
    with open(os.path.join(folder, "flights.json")) as f:
        flights = {r["name"]: r for r in json.load(f) if r["world"].startswith("at")}
    out = []
    with tarfile.open(os.path.join(folder, "logs.tar.xz")) as t:
        for m in t:
            name, _, file = m.name.partition("/")
            if file == "flight.jsonl" and name in flights:
                r = flights[name]
                out.append(dict(r, deg=int(r["world"][2:]), **search_of([json.loads(x) for x in t.extractfile(m).read().splitlines()])))
    return sorted(out, key=lambda r: (r["deg"], r["name"]))


def by_direction(rows) -> dict:
    """Mean search time of every direction; only flights that found the object."""
    d = {}
    for r in rows:
        if r["ok"]:
            d.setdefault(r["deg"], []).append(r["search_s"])
    return {k: float(np.mean(v)) for k, v in d.items()}


def compare(a, b, seed=0):
    """-> mean difference a - b over the directions that both have (s), its 95 % interval, p of the sign-flip permutation test."""
    x, y = by_direction(a), by_direction(b)
    d = np.array([x[k] - y[k] for k in sorted(set(x) & set(y))])
    rng = np.random.default_rng(seed)
    flips = (rng.choice([-1.0, 1.0], size=(100000, len(d))) * d).mean(axis=1)
    means = d[rng.integers(0, len(d), (20000, len(d)))].mean(axis=1)
    return float(d.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)), float((np.abs(flips) >= abs(d.mean()) - 1e-9).mean())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="+")
    a = ap.parse_args(argv)
    series = {os.path.basename(os.path.normpath(f)): load(f) for f in a.folder}
    print("| Series | Flights | Found | Until the goal was confirmed: mean / median / longest (s) | VLM answers | Turned (deg) | \"Not here\", wrongly | Out of time |\n|---|---|---|---|---|---|---|---|")
    for name, rows in series.items():
        f = [r for r in rows if r["ok"]]
        t = np.array([r["search_s"] for r in f])
        print(f"| {name} | {len(rows)} | {len(f)} | {t.mean():.1f} / {np.median(t):.1f} / {t.max():.1f} | {np.mean([r['vlm_answers'] for r in f]):.1f} | {np.mean([r['turned'] for r in f]):.0f} | "
              f"{sum(r['outcome'] == 'not found' for r in rows)} | {sum(r['outcome'] == 'timeout' for r in rows)} |")
    print()
    for (n1, r1), (n2, r2) in itertools.combinations(series.items(), 2):
        d, lo, hi, p = compare(r1, r2)
        print(f"{n1} - {n2}: {d:.1f} s (95 % {lo:.1f} to {hi:.1f}, p = {p:.4f})")
    print("\ndirection (deg to the right): " + ", ".join(series))
    for deg in sorted({r["deg"] for rows in series.values() for r in rows}):
        print(f"{deg:4d}: " + " | ".join(", ".join(f"{r['search_s']:.0f}" if r["ok"] else r["outcome"] for r in rows if r["deg"] == deg) for rows in series.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
