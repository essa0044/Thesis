"""Cut short slices of the two EvTTC TRAINING sequences (binned 3x, as the detectors see them) at
ground-truth TTC of about 8, 5 and 3 s, so the classical baseline can be debugged off the PC.
Only training sequences: the held-out ones stay untouched."""
import os, sys
import numpy as np
base = r"C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
sys.path.insert(0, os.path.join(base, "neurodrone", "scripts")); sys.path.insert(0, os.path.join(base, "neurodrone"))
import eval_events as E
out = os.path.join(base, "results", "slices"); os.makedirs(out, exist_ok=True)
for name in E.TRAIN:
    seq = E.EvTTC(os.path.join(base, "data", "evttc", name), name, scale=3)
    gt_t, gt_ttc = seq.gt_t, seq.gt_ttc
    for target in (8.0, 5.0, 3.0):
        i = int(np.argmin(np.abs(gt_ttc - target)))
        tc_us = int((gt_t[i] - seq.gt_offset) / seq.t_unit)
        lo, hi = tc_us - 1_000_000, tc_us + 500_000
        xs, ys, ts, ps = [], [], [], []
        for pk in seq.packets():
            if pk.t_end_us < lo:
                continue
            if pk.t_start_us > hi:
                break
            xs.append(pk.x); ys.append(pk.y); ts.append(pk.t_us); ps.append(pk.p)
        x, y, t, p = (np.concatenate(v) for v in (xs, ys, ts, ps))
        f = os.path.join(out, f"{name}_ttc{target:g}.npz")
        np.savez_compressed(f, x=x.astype(np.int16), y=y.astype(np.int16), t=t.astype(np.int64), p=p.astype(np.int8),
                            W=seq.W, H=seq.H, gt_t_us=((gt_t - seq.gt_offset) / seq.t_unit).astype(np.int64), gt_ttc=gt_ttc)
        print(name, target, len(t), "events", os.path.getsize(f) // 1_000_000, "MB", flush=True)
