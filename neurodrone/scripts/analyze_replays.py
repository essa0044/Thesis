#!/usr/bin/env python3
"""One table for all replays of stage 4b (scripts/record_replay.py): how well do box and depth give the distance on real pictures, and does the guard act where it should? [any computer]

    python scripts/analyze_replays.py /ssd/nd_rec --figure fig_replays.png

Reads run*/replay_*/marks.csv. At the marks the cart stood still at a distance measured with the tape. Two settings are compared (jetson/README.md, stage 4b, E): replay_aligned = depth
aligned to the colour picture, median inside the box (as in stage 3); replay_raw_q20 = the depth camera's own picture, 20th percentile (as in the flight program).
Pass (docs/PLAN.md): the distance within about 0.5 m of the tape; the guard blocks where the pole is 1.2 m or nearer and nowhere on the free ways (from 2 m to the object on).
Written: replays.md, replays.csv."""
import _path  # noqa: F401
import argparse
import csv
import glob
import json
import os
import sys

import numpy as np

OK_M, STOP_M, FREE_M = 0.5, 1.2, 2.0


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load(folder):
    """Every mark of every replay as one row."""
    rows = []
    for p in sorted(glob.glob(os.path.join(folder, "run*", "replay_*", "marks.csv"))):
        rep = os.path.dirname(p)
        run = os.path.basename(os.path.dirname(rep))
        try:
            with open(os.path.join(os.path.dirname(rep), "meta.json")) as f:
                target = json.load(f).get("instruction")
        except (OSError, ValueError):
            target = None
        with open(p) as f:
            for r in csv.DictReader(f):
                rows.append(dict(run=run, setting=os.path.basename(rep)[len("replay_"):], target=target or run, tape=_num(r.get("d")), pole=_num(r.get("o")), absent=r.get("absent") == "True",
                                 answers=int(_num(r.get("vlm_n")) or 0), found=_num(r.get("vlm_found")), seen=_num(r.get("vlm_dist_median")), error=_num(r.get("dist_error")),
                                 guard=_num(r.get("guard_dist")), blocked=r.get("guard_blocked") == "True"))
    return rows


def summary(rows) -> dict:
    e = np.array([r["error"] for r in rows if r["error"] is not None])
    near, free = [r for r in rows if r["pole"] is not None and r["pole"] <= STOP_M], [r for r in rows if r["pole"] is None and r["tape"] is not None and r["tape"] >= FREE_M]
    gone = [r for r in rows if r["absent"] and r["answers"]]
    there = [r for r in rows if r["tape"] is not None and r["answers"]]
    return dict(marks=len(rows), n=len(e), bias=float(np.median(e)) if len(e) else None, off=float(np.median(np.abs(e))) if len(e) else None, worst=float(np.abs(e).max()) if len(e) else None,
                within=int((np.abs(e) <= OK_M).sum()), found=float(np.mean([r["found"] for r in there])) if there else None, invented=float(np.mean([r["found"] for r in gone])) if gone else None,
                blocked_at_pole=sum(r["blocked"] for r in near), at_pole=len(near), blocked_free=sum(r["blocked"] for r in free), free=len(free))


def f(v, d=2):
    return "-" if v is None else f"{v:.{d}f}"


def report(rows) -> str:
    settings = sorted({r["setting"] for r in rows})
    out = ["# Stage 4b: the recordings replayed", "", "| setting | distances | median error | median of its size | worst | within 0.5 m | found at the marks | found although absent | blocked at the pole | blocked on free ways |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for s in settings:
        x = summary([r for r in rows if r["setting"] == s])
        out.append(f"| {s} | {x['n']} | {f(x['bias'])} m | {f(x['off'])} m | {f(x['worst'])} m | {x['within']} of {x['n']} | {f(x['found'])} | {f(x['invented'])} | {x['blocked_at_pole']} of {x['at_pole']} | {x['blocked_free']} of {x['free']} |")
    out += ["", "| object | tape | " + " | ".join(f"{s}: seen (error)" for s in settings) + " |", "|---|---|" + "---|" * len(settings)]
    for t in dict.fromkeys(r["target"] for r in rows):
        for d in sorted({r["tape"] for r in rows if r["target"] == t and r["tape"] is not None}, reverse=True):
            cell = []
            for s in settings:
                v = [r for r in rows if r["target"] == t and r["tape"] == d and r["setting"] == s and r["seen"] is not None]
                cell.append(", ".join(f"{r['seen']:.2f} ({r['error']:+.2f})" for r in v) or "-")
            out.append(f"| {t} | {d:.1f} m | " + " | ".join(cell) + " |")
    return "\n".join(out)


def figure(rows, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    settings = sorted({r["setting"] for r in rows})
    fig, ax = plt.subplots(1, len(settings), figsize=(7.2, 3.2), sharex=True, sharey=True, squeeze=False, layout="constrained")
    marks = dict(zip(dict.fromkeys(r["target"] for r in rows), (("o", "#2a78d6"), ("s", "#d9541e"), ("^", "#4c7a2f"), ("D", "0.3"))))
    top = 1.08 * max([r["tape"] for r in rows if r["tape"]] + [1.0])
    for a, s in zip(ax[0], settings):
        a.fill_between([0, top], [-OK_M, top - OK_M], [OK_M, top + OK_M], color="0.93", zorder=0, lw=0)
        a.plot([0, top], [0, top], color="0.5", ls=":", lw=1)
        for t, (m, c) in marks.items():
            v = [(r["tape"], r["seen"]) for r in rows if r["target"] == t and r["setting"] == s and r["seen"] is not None and r["tape"] is not None]
            if v:
                a.plot(*zip(*v), ls="", marker=m, color=c, ms=5, label=t.replace("the ", ""))
        a.set_title({"aligned": "aligned depth, median", "raw_q20": "raw depth, 20th percentile"}.get(s, s), loc="left", fontsize=9)
        a.set(xlabel="tape (m)", xlim=(0, top), ylim=(0, top))
    ax[0, 0].set_ylabel("distance from box and depth (m)")
    ax[0, 0].legend(frameon=False, loc="upper left")
    fig.savefig(path, dpi=400)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--figure", default=None)
    a = ap.parse_args(argv)
    folder = os.path.expanduser(a.folder)
    rows = load(folder)
    if not rows:
        print(f"no run*/replay_*/marks.csv in {folder}")
        return 1
    text = report(rows)
    print(text)
    with open(os.path.join(folder, "replays.md"), "w") as fh:
        fh.write(text + "\n")
    with open(os.path.join(folder, "replays.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    if a.figure:
        figure(rows, a.figure)
    return 0


if __name__ == "__main__":
    sys.exit(main())
