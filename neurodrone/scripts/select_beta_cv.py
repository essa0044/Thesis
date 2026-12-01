#!/usr/bin/env python3
"""Choose a detector's alarm setting by leave-one-sequence-out cross-validation on EvTTC.

    python scripts/select_beta_cv.py --runs ..\\results\\events_beta_curve\\curve_b*.json --out ..\\results\\events_cv
    python scripts/select_beta_cv.py --impl classical --param cl_tau_alarm_s --less-sensitive lower \\
        --runs ..\\results\\events_classical\\t*\\run_t*.json --out ..\\results\\events_cv_classical

Input: `eval_events.py run` results of one detector at several values of its alarm setting (--param;
default the spiking detector's beta), every sequence at every value. For each EvTTC sequence in turn,
the value is chosen on the OTHER sequences by the rule below and then scored on the held-out one.
The held-out scores are the result; nothing in the rule looks at the held-out sequence.

Rule (fixed before the runs): among the values whose alarm reaches at least --min-hit of the
training collision-course approaches (an alarm onset at TTC <= 6 s), take the one with the fewest
early onsets on the training sequences; ties go to the less sensitive value (--less-sensitive:
higher beta for the spiking detector, lower TTC threshold for the classical one). If no value
reaches --min-hit, take the highest hit rate, then the fewest early onsets.
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter

import numpy as np

COLL = "collision course"


def load(paths, impl="spiking", param="sp_beta"):
    table = {}  # value -> seq -> row
    mv = {}     # value -> MVSEC rows
    for p in paths:
        m = re.search(r"_b([0-9.]+)\.json$", os.path.basename(p))
        for r in json.load(open(p)):
            if r.get("impl") != impl:
                continue
            beta = r.get(param, float(m.group(1)) if (m and param == "sp_beta") else None)  # older runs: beta from the file name
            if beta is None:
                continue
            if r.get("dataset") == "EvTTC":
                table.setdefault(round(beta, 4), {})[r["seq"]] = r
            elif r.get("dataset") == "MVSEC":
                mv.setdefault(round(beta, 4), {})[r["seq"]] = r
    return table, mv


def hit(r):
    return r.get("first_alarm_ttc_s") is not None


def choose(table, train, min_hit, sign=1, hit_cats=(COLL,)):
    """sign=+1: a larger value is less sensitive (spiking beta); -1: a smaller one is (TTC threshold).
    hit_cats: the categories whose approaches count towards the hit rate (rule A: car approaches only;
    rule B: car approaches and pedestrian dummies)."""
    cands = []
    for beta, rows in table.items():
        coll = [rows[s] for s in train if rows[s]["category"] in hit_cats]
        rate = sum(hit(r) for r in coll) / len(coll) if coll else 0.0
        early = sum(rows[s]["early_alarm_onsets"] for s in train)
        cands.append((beta, rate, early))
    ok = [c for c in cands if c[1] >= min_hit]
    if ok:
        return sorted(ok, key=lambda c: (c[2], -sign * c[0]))[0][0]
    return sorted(cands, key=lambda c: (-c[1], c[2], -sign * c[0]))[0][0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True, help="run JSON files (globs allowed)")
    ap.add_argument("--min-hit", type=float, default=0.85)
    ap.add_argument("--impl", default="spiking")
    ap.add_argument("--param", default="sp_beta", help="the setting being chosen, as stored in the run rows")
    ap.add_argument("--less-sensitive", choices=["higher", "lower"], default="higher")
    ap.add_argument("--hit-categories", nargs="+", default=[COLL],
                    help="categories whose approaches count for the hit rate (rule A: 'collision course'; "
                         "rule B, fixed 30 Oct before the 32-sequence runs: 'collision course' 'pedestrian dummy')")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    paths = sorted({p for g in a.runs for p in glob.glob(g)})
    table, mv = load(paths, a.impl, a.param)
    sign = 1 if a.less_sensitive == "higher" else -1
    # every beta needs every sequence, otherwise folds would not be comparable
    seqs = sorted(set.intersection(*[set(v) for v in table.values()]))
    table = {b: {s: rows[s] for s in seqs} for b, rows in table.items()}
    folds = []
    for held in seqs:
        train = [s for s in seqs if s != held]
        beta = choose(table, train, a.min_hit, sign, tuple(a.hit_categories))
        r = table[beta][held]
        folds.append(dict(held_out=held, category=r["category"], beta=beta, hit=hit(r),
                          first_alarm_ttc_s=r.get("first_alarm_ttc_s"), early_onsets=r["early_alarm_onsets"],
                          onsets_total=r["onsets_total"]))
    coll = [f for f in folds if f["category"] == COLL]
    ped = [f for f in folds if f["category"].startswith("pedestrian")]
    near = [f for f in folds if f["category"].startswith("near miss")]
    betas = Counter(f["beta"] for f in folds)
    common = betas.most_common(1)[0][0]
    mvs = mv.get(common, {})
    mins = sum(r.get("minutes", 0) for r in mvs.values())
    fpm = sum(r.get("false_onsets", 0) for r in mvs.values()) / mins if mins else None
    ttcs = sorted(f["first_alarm_ttc_s"] for f in coll if f["hit"])
    pttcs = sorted(f["first_alarm_ttc_s"] for f in ped if f["hit"])
    res = dict(impl=a.impl, param=a.param, hit_categories=a.hit_categories,
               rule=f"min hit rate {a.min_hit} on training approaches of {a.hit_categories}, then fewest early onsets, ties -> the less sensitive {a.param} ({a.less_sensitive})",
               betas_tested=sorted(table), sequences=seqs, folds=folds, beta_chosen_counts=dict(betas),
               held_out=dict(collision_hits=f"{sum(f['hit'] for f in coll)}/{len(coll)}",
                             pedestrian_hits=f"{sum(f['hit'] for f in ped)}/{len(ped)}",
                             near_miss_alarmed=f"{sum(f['onsets_total'] > 0 for f in near)}/{len(near)}",
                             early_onsets_total=sum(f["early_onsets"] for f in folds),
                             median_first_alarm_ttc_s=ttcs[len(ttcs) // 2] if ttcs else None,
                             median_first_alarm_ttc_s_true=float(np.median(ttcs)) if ttcs else None,
                             pedestrian_median_first_alarm_ttc_s=float(np.median(pttcs)) if pttcs else None),
               mvsec_at_most_chosen_beta=dict(beta=common, false_per_min=fpm, minutes=mins))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "cv.json"), "w") as f:
        json.dump(res, f, indent=1)
    for f_ in folds:
        print(f"held out {f_['held_out']:20s} ({f_['category'][:10]:10s}) beta {f_['beta']:<5} hit {str(f_['hit']):5s} "
              f"TTC {f_['first_alarm_ttc_s']} early {f_['early_onsets']}", flush=True)
    print(json.dumps(res["held_out"]), json.dumps(res["mvsec_at_most_chosen_beta"]), json.dumps(res["beta_chosen_counts"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
