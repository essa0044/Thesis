#!/usr/bin/env python3
"""The tables and the figure of a series flown or carried with scripts/lab_series.py. [any computer]

    python scripts/analyze_lab.py ~/nd_results/stage4a
    python scripts/analyze_lab.py ~/nd_results/stage8 --figure fig_lab.png --simulation results/series/20261207_1123_sweep/summary.json results/series/20261207_1202_active/summary.json

Counted as in the simulation (scripts/analyze_series.py). A run with the object in the room is a success when
    the program said ARRIVED, it was the right object, the tape says 0.5 to 2.5 m, and nothing was touched.
With an object that is not in the room: when nothing was "found" (the program looked everywhere and said so, or its time was up).
These rules were fixed on 27 December 2026, before the first run. Runs marked as not valid by the person are left out and listed at the end.

confirmed after: seconds from the beginning of the search until two answers agreed on the place. Sweep against active search: pairs with the same object, way and direction; mean
difference with a 95 % interval (bootstrap over the pairs) and a sign-flip permutation test; only pairs in which both confirmed a place. Written: lab.md, lab.csv, lab.json."""
import _path  # noqa: F401
import argparse
import csv
import json
import math
import os
import statistics
import sys

import numpy as np

from analyze_flights import one, rows_of
from analyze_search import search_of

STANDOFF_OK = (0.5, 2.5)
STARTS = ("front", "right", "behind")


def judge(r) -> str:
    """"" = success, else the reason why not."""
    if r["way"] == "absent":
        return "" if not r["outcome"].startswith("arrived") else "went to something although the object is not there"
    if not r["outcome"].startswith("arrived"):
        return r["outcome"]
    if not r["right_object"]:
        return "wrong object"
    if r["touched"]:
        return "touched something"
    if r["tape_m"] is None:
        return "not measured with the tape"
    return "" if STANDOFF_OK[0] <= r["tape_m"] <= STANDOFF_OK[1] else f"stopped {r['tape_m']} m from the object"


def load(folder):
    """-> (runs with everything known about them, runs that do not count)."""
    with open(os.path.join(folder, "plan.json")) as f:
        plan = json.load(f)
    by_name = {r["name"]: r for r in plan["runs"]}
    good, void = [], []
    for d in sorted(os.listdir(folder)):
        p = os.path.join(folder, d, "notes.json")
        base = next((n for n in by_name if d == n or d.startswith(n + "_")), None)
        if base is None or not os.path.exists(p):
            continue
        with open(p) as f:
            notes = json.load(f)
        x = dict(by_name[base], **notes, folder=d)
        if not notes["valid"] or d != base:
            void.append(x)
            continue
        log = one(os.path.join(folder, d))
        s = search_of(list(rows_of(os.path.join(folder, d))))
        x.update({k: log[k] for k in ("seconds", "answers", "answer_s", "cut_off", "stopped", "went_round", "nearest_m", "from_goal_m", "vio_lost", "vio_hz", "lag_ms")},
                 confirmed_s=s["search_s"] if s["confirmed"] else None, turned_deg=round(s["turned"]))
        x["why_not"] = judge(x)
        x["success"] = not x["why_not"]
        good.append(x)
    return plan, sorted(good, key=lambda r: r["nr"]), void


def wilson(k: int, n: int):
    """95 % interval of a share."""
    if not n:
        return 0.0, 1.0
    z, p = 1.96, k / n
    m, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (m - h) / (1 + z * z / n)), min(1.0, (m + h) / (1 + z * z / n))


def mid(v, d=1) -> str:
    v = [x for x in v if x is not None]
    return "-" if not v else f"{statistics.median(v):.{d}f}" + (f" ({min(v):.{d}f}-{max(v):.{d}f})" if len(v) > 1 else "")


def group(name, rs) -> list:
    k, n = sum(r["success"] for r in rs), len(rs)
    lo, hi = wilson(k, n)
    return [name, f"{k} of {n} ({100 * lo:.0f}-{100 * hi:.0f} %)", mid([r["confirmed_s"] for r in rs]), mid([r["seconds"] for r in rs]), mid([r["answers"] for r in rs], 0),
            mid([r["tape_m"] for r in rs if r["right_object"]], 2), str(sum(r["stopped"] > 0 for r in rs)), str(sum(r["went_round"] > 0 for r in rs)), str(sum(r["vio_lost"] > 0 for r in rs))]


HEAD = ["", "success (95 % interval)", "confirmed after (s)", "whole run (s)", "VLM answers", "tape (m)", "runs with a stop", "went round", "VIO lost"]


def table(head, rows) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def pairs(rs, key="confirmed_s"):
    """Sweep minus active for every case that both have."""
    v = {}
    for r in rs:
        if r[key] is not None:
            v.setdefault((r["target"], r["way"], r["start"]), {})[r["search"]] = r[key]
    return np.array([x["sweep"] - x["active"] for x in v.values() if len(x) == 2], float)


def compare(d, seed=0) -> dict:
    """d: differences -> mean, 95 % interval, p of the sign-flip test (all sign patterns up to 16 pairs, else 100,000 at random)."""
    if len(d) < 3:
        return dict(pairs=len(d), mean=None)
    rng = np.random.default_rng(seed)
    boot = rng.choice(d, (20000, len(d))).mean(1)
    if len(d) <= 16:
        signs = 1 - 2 * ((np.arange(2 ** len(d))[:, None] >> np.arange(len(d))) & 1)
        p = float(np.mean(np.abs((signs * d).mean(1)) >= abs(d.mean()) - 1e-12))
    else:
        signs = rng.choice([-1, 1], (100000, len(d)))
        p = float((1 + np.sum(np.abs((signs * d).mean(1)) >= abs(d.mean()) - 1e-12)) / 100001)
    return dict(pairs=len(d), mean=float(d.mean()), low=float(np.quantile(boot, 0.025)), high=float(np.quantile(boot, 0.975)), p=p)


def against_simulation(rs, files) -> str:
    """Only what is comparable: in the simulated series the object stood in front of the drone."""
    front = [r for r in rs if r["way"] != "absent" and r["start"] == "front"]
    sim = [x for f in files for x in json.load(open(f))["runs"]]
    lines = []
    for name, way, worlds in (("free way", "free", ("nd_test",)), ("pole in the way", "pole", ("nd_obstacle", "nd_obstacles"))):
        a, b = [r for r in front if r["way"] == way], [x for x in sim if x["world"] in worlds]
        lines.append([name, f"{sum(r['success'] for r in a)} of {len(a)}", f"{sum(x['success'] for x in b)} of {len(b)}", mid([r["confirmed_s"] for r in a]), mid([x.get("t_goal_s") for x in b]),
                      mid([r["answers"] for r in a], 0), mid([x.get("vlm_n") for x in b], 0), mid([r["tape_m"] for r in a if r["right_object"]], 2), mid([x.get("standoff_m") for x in b], 2)])
    return table(["object in front", "success, real", "simulated", "confirmed after (s), real", "simulated", "VLM answers, real", "simulated", "distance at the end (m), real", "simulated"], lines)


def report(plan, rs, void, sim=()) -> str:
    there = [r for r in rs if r["way"] != "absent"]
    out = [f"# {'Carried missions' if plan['series'] == 'carried' else 'Lab flights'}: {len(rs)} of {len(plan['runs'])} runs", "",
           f"Options: `{plan['options'] or 'none'}`; program version: {', '.join(sorted({r.get('version') or '?' for r in rs}))}; {min((r['at'] for r in rs), default='?')} to {max((r['at'] for r in rs), default='?')}.", ""]
    rows = [group("all runs with the object in the room", there)] if there else []
    rows += [group(n, [r for r in there if r["way"] == w]) for w, n in (("free", "free way"), ("pole", "pole in the way")) if any(r["way"] == w for r in there)]
    rows += [group(n, [r for r in there if r["start"] == s]) for s, n in (("front", "object in front"), ("right", "object at the side"), ("behind", "object behind")) if any(r["start"] == s for r in there)]
    rows += [group(t, [r for r in there if r["target"] == t]) for t in dict.fromkeys(r["target"] for r in there)]
    if len({r["search"] for r in there}) == 2:
        rows += [group(n, [r for r in there if r["search"] == s]) for s, n in (("sweep", "sweep"), ("active", "active search"))]
    if any(r["way"] == "absent" for r in rs):
        rows += [group("object not in the room", [r for r in rs if r["way"] == "absent"])]
    out += [table(HEAD, rows), ""]
    if len({r["search"] for r in there}) == 2:
        for key, what in (("confirmed_s", "until the place is confirmed"), ("seconds", "of the whole flight"), ("answers", "VLM answers")):
            c = compare(pairs(there, key))
            unit = "" if key == "answers" else " s"
            p = "" if c["mean"] is None else "p < 0.001" if c["p"] < 0.001 else f"p = {c['p']:.3f}"
            out.append(f"Sweep minus active search, {what}: " + (f"only {c['pairs']} pairs, too few for a test" if c["mean"] is None else
                                                                 f"{c['mean']:.1f}{unit} (95 % interval {c['low']:.1f} to {c['high']:.1f}), {p}, {c['pairs']} pairs"))
        out.append("")
    if sim:
        out += ["## Against the simulation", "", against_simulation(rs, sim), ""]
    bad = [r for r in rs if not r["success"]]
    out += ["## Not successful", ""] + ([f"- {r['name']}: {r['why_not']}" + (f" ({r['remark']})" if r["remark"] else "") for r in bad] or ["- none"]) + [""]
    said = [r for r in rs if r["success"] and r["remark"]]
    out += (["## Remarks", ""] + [f"- {r['name']}: {r['remark']}" for r in said] + [""]) if said else []
    out += (["## Runs that do not count", ""] + [f"- {r['folder']}: {r['outcome']}; {r['remark']}" for r in void] + [""]) if void else []
    return "\n".join(out)


def figure(rs, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    look = dict(sweep=dict(color="#d9541e", marker="s", mfc="white"), active=dict(color="#2a78d6", marker="o"))
    names = dict(sweep="sweep", active="active search")
    there = [r for r in rs if r["way"] != "absent"]
    both = sorted({r["search"] for r in there}, reverse=True)
    starts = [s for s in STARTS if any(r["start"] == s for r in there)]
    targets = list(dict.fromkeys(r["target"] for r in there))
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.1), layout="constrained")
    for i, s in enumerate(both):
        off = (i - (len(both) - 1) / 2) * 0.3
        means = []
        for x, start in enumerate(starts):
            v = [r["confirmed_s"] for r in there if r["search"] == s and r["start"] == start and r["confirmed_s"] is not None]
            j = np.linspace(-0.08, 0.08, len(v)) if len(v) > 1 else np.zeros(len(v))
            ax[0].plot(x + off + j, v, ls="", ms=5, **look[s])
            means.append(np.mean(v) if v else np.nan)
        ax[0].plot(np.arange(len(starts)) + off, means, color=look[s]["color"], lw=1.5)
        ax[0].plot([], [], lw=1.5, ms=5, label=names[s], **look[s])
    ax[0].set_xticks(range(len(starts)), [dict(front="in front", right="at the side", behind="behind")[s] for s in starts])
    ax[0].set(ylabel="until its place is confirmed (s)", xlabel="where the object is", ylim=(0, None))
    if len(both) > 1:
        ax[0].legend(frameon=False)
    ax[1].axhspan(*STANDOFF_OK, color="0.93", zorder=0)
    ax[1].axhline(1.5, color="0.5", ls=":", lw=1)
    for r in there:
        if r["tape_m"] is None or not r["right_object"]:
            continue
        same = [q["nr"] for q in there if q["target"] == r["target"] and q["way"] == r["way"] and q["tape_m"] is not None and q["right_object"]]
        x = targets.index(r["target"]) + (0.18 if r["way"] == "pole" else -0.18) + (0.22 * (same.index(r["nr"]) / (len(same) - 1) - 0.5) if len(same) > 1 else 0)
        ax[1].plot(x, r["tape_m"], marker="^" if r["way"] == "pole" else "o", color="#4c7a2f" if r["way"] == "pole" else "#2a78d6", ls="", ms=5, mfc=None if r["success"] else "white")
    for lab, m, c in (("free way", "o", "#2a78d6"), ("pole in the way", "^", "#4c7a2f")):
        ax[1].plot([], [], marker=m, color=c, ls="", ms=5, label=lab)
    ax[1].legend(frameon=False, loc="lower left", ncols=2, fontsize=8)
    ax[1].set_xticks(range(len(targets)), [t.replace("the ", "") for t in targets])
    ax[1].set(ylabel="distance to the object at the end (m)", ylim=(0, 3))
    for a, letter in zip(ax, "ab"):
        a.set_title(letter, loc="left", fontweight="bold", fontsize=10)
    fig.savefig(path, dpi=400)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--simulation", nargs="*", default=[], help="summary.json of simulated series, for the comparison")
    ap.add_argument("--figure", default=None)
    a = ap.parse_args(argv)
    folder = os.path.expanduser(a.folder)
    plan, rs, void = load(folder)
    if not rs:
        print(f"no finished run in {folder}")
        return 1
    text = report(plan, rs, void, a.simulation)
    print(text)
    with open(os.path.join(folder, "lab.md"), "w") as f:
        f.write(text + "\n")
    with open(os.path.join(folder, "lab.json"), "w") as f:
        json.dump(dict(plan={k: v for k, v in plan.items() if k != "runs"}, runs=rs, void=void), f, indent=1)
    with open(os.path.join(folder, "lab.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, list(rs[0]))
        w.writeheader()
        w.writerows(rs)
    if a.figure:
        figure(rs, a.figure)
    return 0


if __name__ == "__main__":
    sys.exit(main())
