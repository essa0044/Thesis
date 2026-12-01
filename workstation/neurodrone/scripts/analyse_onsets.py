#!/usr/bin/env python3
"""When do the looming alarms go off on EvTTC, and what is the ego car doing at that moment?

    python scripts/analyse_onsets.py --data ..\\data --traces ..\\results\\events_beta_curve --out ..\\results\\onsets

Reads the alarm traces written by `eval_events.py run --save-traces` (trace_<seq>.npz, optionally in
sub-folders) and EvTTC's own ego-motion data in each sequence file:
  integratedNavigation/data/{ts, velocity}  (GNSS/INS, ts in us on the event clock, velocity in m/s)
  livox/imu/{ts, angular_vel}               (IMU, rad/s)
Every alarm onset is labelled by when it happens relative to the ground truth (before it starts,
TTC > 6 s, TTC <= 6 s, after it ends) and by the ego state at that moment (stationary < 0.5 m/s or
moving; rotating > 0.1 rad/s or not). The test of the ego-motion hypothesis is the onset RATE per
minute in each ego state, not the raw count: a car that drives most of the time gets most onsets
while driving anyway.
"""
import _path  # noqa: F401
import argparse
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_events import h5open  # noqa: E402

STILL_MS = 0.5     # m/s: below this the car counts as standing still
TURN_RADS = 0.1    # rad/s: above this the car counts as rotating


def ego(h5_path):
    with h5open(h5_path) as f:
        nav = f["integratedNavigation"]["data"]
        nt = np.asarray(nav["ts"][()], dtype=float)
        v = np.asarray(nav["velocity"][()], dtype=float)
        imu = f["livox"]["imu"]
        it = np.asarray(imu["ts"][()], dtype=float)
        w = np.asarray(imu["angular_vel"][()], dtype=float)
    return nt, np.linalg.norm(v, axis=1), it, np.linalg.norm(w, axis=1)


def onsets(alarm):
    a = np.asarray(alarm).astype(np.int8)
    return np.flatnonzero(np.diff(np.concatenate([[0], a])) == 1)


def analyse(trace, h5_path, impl):
    d = np.load(trace)
    t = d[f"{impl}_t_us"].astype(float)
    alarm = d[f"{impl}_alarm"]
    ttc = d["ttc"]
    nt, speed, it, rot = ego(h5_path)
    sp = np.interp(t, nt, speed)
    ro = np.interp(t, it, rot)
    valid = np.flatnonzero(np.isfinite(ttc))
    g0, g1 = (t[valid[0]], t[valid[-1]]) if len(valid) else (np.inf, np.inf)
    dt_min = float(np.median(np.diff(t))) / 6e7 if len(t) > 1 else 0.0  # minutes per packet
    still, turning = sp < STILL_MS, ro > TURN_RADS
    rows = []
    for i in onsets(alarm):
        phase = ("before_gt" if t[i] < g0 else "after_gt" if t[i] > g1 else
                 "ttc_le_6" if ttc[i] <= 6 else "ttc_gt_6")
        rows.append(dict(t_s=t[i] / 1e6, phase=phase, speed_ms=float(sp[i]), rot_rads=float(ro[i]),
                         ttc_s=None if not np.isfinite(ttc[i]) else float(ttc[i])))
    early = np.array([r["phase"] in ("before_gt", "ttc_gt_6") for r in rows], dtype=bool)
    on_idx = onsets(alarm)
    # exposure: minutes spent in each ego state outside the scored danger window (TTC <= 6 s)
    outside = ~(np.isfinite(ttc) & (ttc <= 6)) & (t <= g1)
    def rate(mask_time, mask_on):
        mins = float((outside & mask_time).sum()) * dt_min
        n = int(sum(1 for k, i in enumerate(on_idx) if early[k] and mask_on[i]))
        return dict(onsets=n, minutes=mins, per_min=(n / mins) if mins > 0 else None)
    return dict(rows=rows,
                still=rate(still, still), moving=rate(~still, ~still),
                turning=rate(turning, turning), straight=rate(~turning, ~turning),
                speed_max=float(sp.max()), gt_start_s=float(g0 / 1e6) if np.isfinite(g0) else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--traces", required=True, help="folder with trace_<seq>.npz (searched recursively)")
    ap.add_argument("--impl", default="spiking")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    groups = {}
    for tr in sorted(glob.glob(os.path.join(a.traces, "**", "trace_*.npz"), recursive=True)):
        seq = os.path.basename(tr)[len("trace_"):-len(".npz")]
        h5 = os.path.join(a.data, "evttc", seq, seq + ".hdf5")
        if not os.path.exists(h5):
            continue
        tag = os.path.relpath(os.path.dirname(tr), a.traces)
        try:
            groups.setdefault(tag, {})[seq] = analyse(tr, h5, a.impl)
        except KeyError as e:  # trace without this detector, or a file without ego data
            print(f"skip {tag}/{seq}: {e!r}", flush=True)
    summary = {}
    for tag, seqs in groups.items():
        tot = {k: {"onsets": 0, "minutes": 0.0} for k in ("still", "moving", "turning", "straight")}
        phases = {}
        for s in seqs.values():
            for k in tot:
                tot[k]["onsets"] += s[k]["onsets"]
                tot[k]["minutes"] += s[k]["minutes"]
            for r in s["rows"]:
                phases[r["phase"]] = phases.get(r["phase"], 0) + 1
        for k in tot:
            m = tot[k]["minutes"]
            tot[k]["per_min"] = tot[k]["onsets"] / m if m > 0 else None
        early_rows = [r for s in seqs.values() for r in s["rows"] if r["phase"] in ("before_gt", "ttc_gt_6")]
        summary[tag] = dict(sequences=len(seqs), phases=phases, early_onsets_by_state=tot,
                            early_speed_median=float(np.median([r["speed_ms"] for r in early_rows])) if early_rows else None,
                            early_still_share=(sum(r["speed_ms"] < STILL_MS for r in early_rows) / len(early_rows)) if early_rows else None)
        print(f"== {tag} ({len(seqs)} sequences, {a.impl}): phases {phases}", flush=True)
        for k, v in tot.items():
            pm = "-" if v["per_min"] is None else f"{v['per_min']:.1f}"
            print(f"   early onsets while {k:8s}: {v['onsets']:4d} in {v['minutes']:.2f} min -> {pm} per min", flush=True)
    with open(os.path.join(a.out, "onsets.json"), "w") as f:
        json.dump(dict(summary=summary, sequences=groups, still_ms=STILL_MS, turn_rads=TURN_RADS), f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
