#!/usr/bin/env python3
"""Looming-detector evaluation on PUBLIC event-camera recordings with ground truth.

    python scripts/eval_events.py inspect --data ..\\data            # print file layouts (run this first)
    python scripts/eval_events.py run --data ..\\data --out ..\\results\\events --impl spiking hybrid
    python scripts/eval_events.py sweep --data ..\\data --out ..\\results\\events_sweep   # tuning, TRAIN sequences only

EvTTC (driving, Prophesee EVK4 1280x720, ground-truth time-to-contact from lidar + GNSS/INS):
  the events are shrunk 3x (to ~427x240) so that one pixel covers about the same angle as a
  DVXplorer with a wide lens. Each sequence is scored against its own gt_ttc.csv:
    * first-alarm TTC: ground-truth time-to-contact when the alarm first goes on
    * early alarms: alarm onsets while ground-truth TTC > --far-ttc s (nothing imminent yet)
    * alarm share in the last --near-ttc s before contact
MVSEC (hexacopter indoors, DAVIS 346, Vicon pose + depth):
  time-to-contact is computed from the ground-truth depth in the image centre and the forward
  speed from the ground-truth pose; alarms outside windows with TTC < --near-ttc s count as false.

Both detectors (snn.impl = spiking and hybrid) see identical packets (10 ms).
"""
import _path  # noqa: F401
import argparse
import csv
import json
import math
import os
import sys
import time
from dataclasses import replace
from typing import Dict, Iterator, List, Optional, Tuple

import numpy as np

from neurodrone.config import SNNConfig, SpikingConfig
from neurodrone.reflex import make_snn
from neurodrone.types import EventPacket

TRAIN = ["CCRs-1-low-100%", "CCRs-1-medium-100%"]
PREFIX = {"spiking": "sp_", "hybrid": "hy_", "classical": "cl_"}  # setting keys per detector
# what the ground truth shows (closest distance, final speed): 100 %, 50 % and "side" brake to ~3 m,
# so the target is on the collision course; "0 %" ends 7 m away at ~5 m/s: the target is in the next lane
CATEGORY = {"0%": "near miss (target in next lane)", "CP": "pedestrian dummy"}


def category(name: str) -> str:
    if name.endswith("-0%"):
        return CATEGORY["0%"]
    if name.startswith("CP"):
        return CATEGORY["CP"]
    return "collision course"
TEST = ["CCRs-2-low-100%", "CCRs-3-low-100%", "CCRs-1-low-0%", "CCRs-side-low", "CPNA-low",
        "CCRs-1-low-50%", "CCRs-2-medium-100%", "CCRm-low-100%", "CPLA-low", "CCRs-side-medium"]
MVSEC_SEQS = ["indoor_flying1", "indoor_flying2", "indoor_flying3", "indoor_flying4"]


# ============================================================================ helpers
def h5open(path):
    import h5py
    try:
        import hdf5plugin  # noqa: F401  (compression filters some event files use)
    except ImportError:
        pass
    return h5py.File(path, "r")


def describe(path, max_items=60) -> List[str]:
    out = []
    with h5open(path) as f:
        def visit(name, obj):
            if len(out) >= max_items:
                return
            if hasattr(obj, "shape"):
                v = ""
                try:
                    if obj.size and obj.size <= 16:
                        v = " = " + np.array2string(np.asarray(obj[()]).ravel()[:16], precision=4)
                    elif obj.size:
                        v = f" first={np.asarray(obj[0]).ravel()[:4]} last={np.asarray(obj[-1]).ravel()[:4]}"
                except Exception as e:  # noqa: BLE001
                    v = f" (unreadable: {e})"
                out.append(f"  {name}  shape={obj.shape} dtype={obj.dtype}{v}")
        f.visititems(visit)
    return out


# ============================================================================ EvTTC
class EvTTC:
    def __init__(self, seq_dir: str, name: str, scale: int = 3, cam: str = "event_cam_left", dedup_us: int = 0):
        self.name = name
        self.dedup_us = int(dedup_us or 0)  # >0: at most one event per binned pixel and polarity per window
        self.n_kept = 0
        self.h5 = os.path.join(seq_dir, name + ".hdf5")
        self.gt = os.path.join(seq_dir, "gt_ttc.csv")
        self.scale, self.cam = scale, cam
        with h5open(self.h5) as f:
            g = f["prophesee"][cam]
            res = np.asarray(g["calib"]["resolution"][()]).ravel() if "resolution" in g["calib"] else np.array([1280, 720])
            self.W0, self.H0 = int(res[0]), int(res[1])
            self.intr = np.asarray(g["calib"]["intrinsics"][()]).ravel().tolist() if "intrinsics" in g["calib"] else None
            t = g["t"]
            self.n = int(t.shape[0])
            self.t_first, self.t_last = int(t[0]), int(t[-1])
            base = f["base_timestamp"]["time"][()] if "base_timestamp" in f else 0
            self.base = float(np.asarray(base).ravel()[0])
        self.W, self.H = self.W0 // scale, self.H0 // scale
        self.gt_t, self.gt_d, self.gt_v, self.gt_ttc = self._read_gt()
        # map ground-truth time onto the event clock (us). Decided from the numbers, and printed.
        self.t_unit = 1e-6  # Prophesee timestamps are microseconds
        ev0, ev1 = self.t_first * self.t_unit, self.t_last * self.t_unit
        g0 = self.gt_t[0] if len(self.gt_t) else 0.0
        if len(self.gt_t) and ev0 - 1 <= g0 <= ev1 + 1:
            self.gt_offset = 0.0  # same clock
        elif len(self.gt_t) and self.base and (self.base + ev0 - 5 <= g0 <= self.base + ev1 + 5):
            self.gt_offset = self.base  # gt in ROS time = base + event time
        elif len(self.gt_t) and self.base and (self.base * 1e-6 + ev0 - 5 <= g0 <= self.base * 1e-6 + ev1 + 5):
            self.gt_offset = self.base * 1e-6
        else:
            self.gt_offset = None  # unknown: reported, sequence not scored

    def _read_gt(self):
        """gt_ttc.csv as published: whitespace- or comma-separated, with or without a header;
        columns index, timestamp (s), distance (m), relative velocity (m/s), ttc (s)."""
        if not os.path.exists(self.gt):
            return [np.zeros(0)] * 4
        rows = []
        for line in open(self.gt, encoding="utf-8", errors="replace"):
            parts = line.replace(",", " ").split()
            try:
                vals = [float(x) for x in parts[:5]]
            except ValueError:
                continue  # a header line
            if len(vals) == 5:
                rows.append(vals)
        a = np.asarray(rows, dtype=float).reshape(-1, 5)
        return a[:, 1], a[:, 2], a[:, 3], a[:, 4]

    def info(self) -> dict:
        return dict(name=self.name, events=self.n, duration_s=(self.t_last - self.t_first) * self.t_unit,
                    res=(self.W0, self.H0), scaled=(self.W, self.H), intrinsics=self.intr, base=self.base,
                    gt_rows=len(self.gt_t), gt_t0=float(self.gt_t[0]) if len(self.gt_t) else None,
                    gt_offset=self.gt_offset, ttc_min=float(np.nanmin(self.gt_ttc)) if len(self.gt_ttc) else None)

    def ttc_at(self, t_ev_us: np.ndarray) -> np.ndarray:
        if self.gt_offset is None or not len(self.gt_t):
            return np.full(np.shape(t_ev_us), np.nan)
        tg = np.asarray(t_ev_us) * self.t_unit + self.gt_offset
        out = np.interp(tg, self.gt_t, self.gt_ttc, left=np.nan, right=np.nan)
        return out

    def packets(self, packet_us: int = 10_000, chunk: int = 4_000_000) -> Iterator[EventPacket]:
        s = self.scale
        with h5open(self.h5) as f:
            g = f["prophesee"][self.cam]
            X, Y, T, P = g["x"], g["y"], g["t"], g["p"]
            t_next = self.t_first + packet_us
            buf = None
            for i0 in range(0, self.n, chunk):
                i1 = min(self.n, i0 + chunk)
                t = T[i0:i1].astype(np.int64)
                x = (X[i0:i1].astype(np.int32) // s).astype(np.int16)
                y = (Y[i0:i1].astype(np.int32) // s).astype(np.int16)
                p = (P[i0:i1] > 0).astype(np.int8)
                ok = (x < self.W) & (y < self.H)
                x, y, t, p = x[ok], y[ok], t[ok], p[ok]
                if self.dedup_us > 0 and t.size:
                    # A lower-resolution sensor sees a 3x3 block of HD pixels as ONE pixel, which fires
                    # far fewer events than the 9 it replaces. Keep the first event per binned pixel,
                    # polarity and dedup window (windows on the global clock, so chunks agree).
                    key = ((t // self.dedup_us) * (self.W * self.H * 2)
                           + (y.astype(np.int64) * self.W + x.astype(np.int64)) * 2 + p.astype(np.int64))
                    _, first = np.unique(key, return_index=True)
                    first.sort()
                    x, y, t, p = x[first], y[first], t[first], p[first]
                self.n_kept += int(t.size)
                if buf is not None:
                    x, y, t, p = (np.concatenate([buf[0], x]), np.concatenate([buf[1], y]),
                                  np.concatenate([buf[2], t]), np.concatenate([buf[3], p]))
                # emit whole packets up to the last complete one in this chunk
                edges = np.arange(t_next, t[-1] + 1, packet_us) if t.size else np.zeros(0, np.int64)
                if edges.size:
                    cut = np.searchsorted(t, edges, side="left")
                    lo = 0
                    for e, c in zip(edges, cut):
                        yield EventPacket(x[lo:c], y[lo:c], t[lo:c], p[lo:c], int(e - packet_us), int(e))
                        lo = c
                    t_next = int(edges[-1] + packet_us)
                    buf = (x[lo:], y[lo:], t[lo:], p[lo:])
                else:
                    buf = (x, y, t, p)
            if buf is not None and buf[2].size:
                yield EventPacket(buf[0], buf[1], buf[2], buf[3], int(t_next - packet_us), int(t_next))


# ============================================================================ MVSEC
class MVSEC:
    def __init__(self, root: str, name: str):
        self.name = name
        self.data = os.path.join(root, name + "_data.hdf5")
        self.gtp = os.path.join(root, name + "_gt.hdf5")
        with h5open(self.data) as f:
            ev = f["davis"]["left"]["events"]
            self.n = int(ev.shape[0])
            self.t0, self.t1 = float(ev[0, 2]), float(ev[-1, 2])
        self.W, self.H = 346, 260
        self._gt = None

    def info(self):
        return dict(name=self.name, events=self.n, duration_s=self.t1 - self.t0, res=(self.W, self.H))

    def ttc_series(self, centre_frac: float = 0.3) -> Tuple[np.ndarray, np.ndarray]:
        """(t, ttc) from ground-truth depth (median of the central region) and the forward speed
        along the camera axis from the ground-truth pose. TTC = inf when not moving forward."""
        if self._gt is not None:
            return self._gt
        with h5open(self.gtp) as f:
            g = f["davis"]["left"]
            D, Dts = g["depth_image_rect"], np.asarray(g["depth_image_rect_ts"][()], dtype=float)
            P, Pts = np.asarray(g["pose"][()], dtype=float), np.asarray(g["pose_ts"][()], dtype=float)
            H, W = D.shape[1], D.shape[2]
            h0, h1 = int(H * (0.5 - centre_frac / 2)), int(H * (0.5 + centre_frac / 2))
            w0, w1 = int(W * (0.5 - centre_frac / 2)), int(W * (0.5 + centre_frac / 2))
            depth = np.array([np.nanmedian(np.where(np.isfinite(D[k, h0:h1, w0:w1]) & (D[k, h0:h1, w0:w1] > 0),
                                                   D[k, h0:h1, w0:w1], np.nan)) for k in range(D.shape[0])])
        # forward speed: world velocity rotated into the camera frame, z = optical axis
        pos = P[:, :3, 3]
        vel = np.gradient(pos, Pts, axis=0)
        v_cam = np.einsum("kji,kj->ki", P[:, :3, :3], vel)  # R^T v
        vz = np.interp(Dts, Pts, v_cam[:, 2])
        ttc = np.where(vz > 0.05, depth / np.maximum(vz, 1e-6), np.inf)
        self._gt = (Dts, ttc)
        return self._gt

    def packets(self, packet_us: int = 10_000, chunk: int = 4_000_000) -> Iterator[EventPacket]:
        with h5open(self.data) as f:
            ev = f["davis"]["left"]["events"]
            t_next = None
            buf = None
            for i0 in range(0, self.n, chunk):
                a = np.asarray(ev[i0:min(self.n, i0 + chunk)])
                t = np.round(a[:, 2] * 1e6).astype(np.int64)
                x, y = a[:, 0].astype(np.int16), a[:, 1].astype(np.int16)
                p = (a[:, 3] > 0).astype(np.int8)
                o = np.argsort(t, kind="stable")
                x, y, t, p = x[o], y[o], t[o], p[o]
                if t_next is None:
                    t_next = int(t[0]) + packet_us
                if buf is not None:
                    x, y, t, p = (np.concatenate([buf[0], x]), np.concatenate([buf[1], y]),
                                  np.concatenate([buf[2], t]), np.concatenate([buf[3], p]))
                edges = np.arange(t_next, t[-1] + 1, packet_us)
                cut = np.searchsorted(t, edges, side="left")
                lo = 0
                for e, c in zip(edges, cut):
                    yield EventPacket(x[lo:c], y[lo:c], t[lo:c], p[lo:c], int(e - packet_us), int(e))
                    lo = c
                if edges.size:
                    t_next = int(edges[-1] + packet_us)
                buf = (x[lo:], y[lo:], t[lo:], p[lo:])
            if buf is not None and buf[2].size:
                yield EventPacket(buf[0], buf[1], buf[2], buf[3], int(t_next - packet_us), int(t_next))


# ============================================================================ running detectors
def configs(impls: List[str], roi_y=None, overrides: Optional[dict] = None) -> Dict[str, SNNConfig]:
    out = {}
    for impl in impls:
        c = SNNConfig(impl=impl)
        if roi_y:
            c = replace(c, roi_y=tuple(roi_y))
        if overrides:
            sp = {k[3:]: v for k, v in overrides.items() if k.startswith("sp_")}
            hy = {k[3:]: v for k, v in overrides.items() if k.startswith("hy_")}
            cl = {k[3:]: v for k, v in overrides.items() if k.startswith("cl_")}
            sn = {k[3:]: (tuple(v) if isinstance(v, list) else v) for k, v in overrides.items() if k.startswith("sn_")}
            if sn:  # top-level fields for every detector (e.g. sn_deltas_px, sn_merge_polarity)
                c = replace(c, **sn)
            if impl == "spiking" and sp:
                c = replace(c, spiking=replace(c.spiking, **sp))
            if impl == "classical" and cl:
                c = replace(c, classical=replace(c.classical, **cl))
            if impl == "hybrid" and hy:
                c = replace(c, **hy)
        out[impl] = c
    return out


def run_seq(src, W: int, H: int, cfgs: Dict[str, SNNConfig], max_packets: Optional[int] = None) -> Dict[str, dict]:
    dets = {k: make_snn(W, H, c) for k, c in cfgs.items()}
    rec = {k: {"t_us": [], "alarm": [], "frontal": [], "proc_ms": []} for k in dets}
    n_ev = []
    t_start = time.time()
    merge = {k for k, c in cfgs.items() if getattr(c, "merge_polarity", False)}
    for i, pkt in enumerate(src.packets()):
        if max_packets and i >= max_packets:
            break
        n_ev.append(pkt.n)
        merged = replace(pkt, p=np.zeros_like(pkt.p)) if merge else None
        for k, d in dets.items():
            r = d.process(merged if k in merge else pkt)
            rr = rec[k]
            rr["t_us"].append(pkt.t_end_us)
            rr["alarm"].append(bool(r.alarm))
            rr["frontal"].append(float(r.frontal))
            rr["proc_ms"].append(r.proc_s * 1e3)
            if hasattr(d, "inv_ttc_smoothed"):
                rr.setdefault("inv_ttc", []).append(float(d.inv_ttc_smoothed))
    for k, d in dets.items():
        rec[k] = {a: np.asarray(b) for a, b in rec[k].items()}
        rec[k]["stats"] = getattr(d, "stats", None)
    rec["_events_per_packet"] = np.asarray(n_ev)
    rec["_wall_s"] = time.time() - t_start
    return rec


def variants(impl: str, r: dict, a) -> List[Tuple[dict, dict]]:
    """(result, settings) pairs to score. For the classical baseline with --tau-grid, the alarm is
    re-derived from the recorded smoothed estimate for every threshold: exactly what the detector
    would do (TTC estimate <= tau in 2 consecutive packets), without re-running it."""
    grid = getattr(a, "tau_grid", None)
    if impl != "classical" or not grid or "inv_ttc" not in r:
        return [(r, {})]
    inv = np.asarray(r["inv_ttc"], dtype=float)
    out = []
    for tau in grid:
        below = inv >= 1.0 / tau
        alarm = below & np.concatenate([[False], below[:-1]])
        out.append((dict(r, alarm=alarm), {"cl_tau_alarm_s": float(tau)}))
    return out


def onsets(alarm: np.ndarray) -> np.ndarray:
    a = alarm.astype(np.int8)
    return np.flatnonzero(np.diff(np.concatenate([[0], a])) == 1)


def score_evttc(seq: EvTTC, r: dict, far_ttc: float, near_ttc: float) -> dict:
    ttc = seq.ttc_at(r["t_us"])
    on = onsets(r["alarm"])
    valid = np.isfinite(ttc) & (ttc > 0)
    t_s = r["t_us"] * seq.t_unit + (seq.gt_offset or 0.0)
    before_gt = t_s < (seq.gt_t[0] if len(seq.gt_t) else -np.inf)  # ground truth starts 10-15 s before contact
    first = next((float(ttc[i]) for i in on if valid[i] and ttc[i] <= far_ttc), None)
    early = int(sum(1 for i in on if (valid[i] and ttc[i] > far_ttc) or before_gt[i]))
    no_gt = int(sum(1 for i in on if not valid[i] and not before_gt[i]))
    near = valid & (ttc <= near_ttc)
    est = {}
    if "inv_ttc" in r:  # a TTC estimator (classical baseline): how close is its estimate to the ground truth?
        inv = np.asarray(r["inv_ttc"], dtype=float)
        m = valid & (ttc >= 1) & (ttc <= 10) & (inv > 1e-6)
        if m.any():
            rel = np.abs(1.0 / inv[m] - ttc[m]) / ttc[m]
            est = dict(ttc_est_median_rel_err=float(np.median(rel)), ttc_est_coverage=float(m.sum() / max(1, (valid & (ttc >= 1) & (ttc <= 10)).sum())))
    return dict(**est, first_alarm_ttc_s=first, early_alarm_onsets=early, onsets_without_gt=no_gt, onsets_total=int(len(on)),
                alarm_share_last_near=float(r["alarm"][near].mean()) if near.any() else None,
                gt_ttc_min_s=float(np.nanmin(ttc[valid])) if valid.any() else None,
                proc_ms_mean=float(r["proc_ms"].mean()), proc_ms_p95=float(np.percentile(r["proc_ms"], 95)))


def score_mvsec(seq: MVSEC, r: dict, near_ttc: float) -> dict:
    ts, ttc = seq.ttc_series()
    t = r["t_us"] * 1e-6
    tt = np.interp(t, ts, ttc, left=np.nan, right=np.nan)
    on = onsets(r["alarm"])
    near = np.isfinite(tt) & (tt <= near_ttc)
    minutes = (t[-1] - t[0]) / 60 if len(t) > 1 else 0
    false_on = int(sum(1 for i in on if not near[i]))
    return dict(onsets_total=int(len(on)), false_onsets=false_on,
                false_per_min=false_on / minutes if minutes else None,
                near_windows_share=float(near.mean()) if len(near) else None,
                alarm_share_in_near=float(r["alarm"][near].mean()) if near.any() else None,
                minutes=minutes, proc_ms_mean=float(r["proc_ms"].mean()), proc_ms_p95=float(np.percentile(r["proc_ms"], 95)))


# ============================================================================ commands
def cmd_inspect(a):
    root = a.data
    lines = []
    for name in sorted(os.listdir(os.path.join(root, "evttc"))) if os.path.isdir(os.path.join(root, "evttc")) else []:
        d = os.path.join(root, "evttc", name)
        h5 = os.path.join(d, name + ".hdf5")
        gt = os.path.join(d, "gt_ttc.csv")
        if os.path.exists(gt):
            head = open(gt).read().splitlines()
            lines.append(f"EvTTC {name} gt_ttc.csv: {len(head) - 1} rows; first: {head[1] if len(head) > 1 else ''}; last: {head[-1]}")
            try:
                tmp = EvTTC.__new__(EvTTC)
                tmp.gt = gt
                t, dd, vv, tc = tmp._read_gt()
                lines.append(f"    t {t[0]:.2f}..{t[-1]:.2f} s  ttc {np.nanmin(tc):.2f}..{np.nanmax(tc):.1f} s  "
                             f"distance {dd.min():.1f}..{dd.max():.1f} m  velocity {vv.min():.1f}..{vv.max():.1f} m/s  "
                             f"-> {category(name)}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"    (could not summarise: {e})")
        if os.path.exists(h5) and not a.gt_only:
            lines.append(f"EvTTC {name} hdf5 ({os.path.getsize(h5) / 1e9:.2f} GB):")
            try:
                lines += describe(h5)
                lines.append("    info: " + json.dumps(EvTTC(d, name).info()))
            except Exception as e:  # noqa: BLE001
                lines.append(f"    ERROR {e!r}")
    md = os.path.join(root, "mvsec")
    if os.path.isdir(md) and not a.gt_only:
        for fn in sorted(os.listdir(md)):
            if fn.endswith(".hdf5"):
                lines.append(f"MVSEC {fn} ({os.path.getsize(os.path.join(md, fn)) / 1e9:.2f} GB):")
                try:
                    lines += describe(os.path.join(md, fn), 40)
                except Exception as e:  # noqa: BLE001
                    lines.append(f"    ERROR {e!r}")
    text = "\n".join(lines)
    print(text)
    os.makedirs(a.out, exist_ok=True)
    open(os.path.join(a.out, "inspect.txt"), "w").write(text)


def available_evttc(root, names):
    return [n for n in names if os.path.exists(os.path.join(root, "evttc", n, n + ".hdf5"))]


def all_evttc(root):
    """Every EvTTC sequence whose event file has been downloaded (sorted by name)."""
    d = os.path.join(root, "evttc")
    if not os.path.isdir(d):
        return []
    return sorted(n for n in os.listdir(d) if os.path.exists(os.path.join(d, n, n + ".hdf5")))


def seq_names(a) -> List[str]:
    """--seqs core (default: the 12 sequences of the first runs), all (every downloaded one), or names."""
    s = getattr(a, "seqs", None) or ["core"]
    if s == ["core"]:
        return available_evttc(a.data, TRAIN + TEST)
    if s == ["all"]:
        return all_evttc(a.data)
    return available_evttc(a.data, s)


def load_overrides(a, overrides=None):
    if overrides is None and getattr(a, "tuned", None):  # settings picked by `sweep` (chosen.json)
        overrides = {}
        for impl, ov in json.load(open(a.tuned)).items():
            overrides.update({k: v for k, v in ov.items() if k.startswith(("sp_", "hy_", "cl_", "sn_"))})
        print("using tuned settings:", overrides, flush=True)
    return overrides


def eval_evttc_one(job) -> List[dict]:
    """All detectors on one EvTTC sequence (one worker's share of `run`). Returns its result rows."""
    a, overrides, name, tag = job
    seq = EvTTC(os.path.join(a.data, "evttc", name), name, scale=a.scale, dedup_us=getattr(a, "dedup_us", 0))
    info = seq.info()
    print(f"[{tag}] EvTTC {name}: {info['events'] / 1e6:.0f} M events, {info['duration_s']:.1f} s, gt_offset={info['gt_offset']}", flush=True)
    r = run_seq(seq, seq.W, seq.H, configs(a.impl, a.roi_y, overrides), a.max_packets)
    epp = r["_events_per_packet"]
    res = []
    for impl in a.impl:
        for rv, extra in variants(impl, r[impl], a):
            s = score_evttc(seq, rv, a.far_ttc, a.near_ttc)
            s.update(dataset="EvTTC", seq=name, split="train" if name in TRAIN else "test", impl=impl, category=category(name),
                     ev_rate_mev_s=float(epp.mean()) / 1e4, stats=r[impl]["stats"], dedup_us=seq.dedup_us,
                     events_in=seq.n, events_kept=seq.n_kept, duration_s=info["duration_s"],
                     **{**{k: v for k, v in (overrides or {}).items() if k.startswith((PREFIX[impl], "sn_"))}, **extra})
            res.append(s)
            print(f"    {name} {impl:8s} {extra or ''} first-alarm TTC {s['first_alarm_ttc_s']}  early {s['early_alarm_onsets']}  "
                  f"total onsets {s['onsets_total']}  cpu {s['proc_ms_mean']:.1f} ms/packet", flush=True)
    if a.save_traces:
        np.savez_compressed(os.path.join(a.out, f"trace_{name}.npz"), ttc=seq.ttc_at(r[a.impl[0]]["t_us"]),
                            **{f"{k}_{f}": r[k][f] for k in a.impl for f in ("t_us", "alarm", "frontal", "inv_ttc") if f in r[k]})
    return res


def eval_mvsec_one(job) -> List[dict]:
    a, overrides, name, tag = job
    seq = MVSEC(os.path.join(a.data, "mvsec"), name)
    print(f"[{tag}] MVSEC {name}: {seq.n / 1e6:.0f} M events, {seq.t1 - seq.t0:.1f} s", flush=True)
    r = run_seq(seq, seq.W, seq.H, configs(a.impl, None, overrides), a.max_packets)
    res = []
    for impl in a.impl:
        for rv, extra in variants(impl, r[impl], a):
            try:
                s = score_mvsec(seq, rv, a.near_ttc)
            except Exception as e:  # noqa: BLE001  (ground truth layout surprise)
                s = dict(error=repr(e)[:300], onsets_total=int(len(onsets(rv["alarm"]))))
            s.update(dataset="MVSEC", seq=name, split="test", impl=impl, stats=r[impl]["stats"],
                     ev_rate_mev_s=float(r["_events_per_packet"].mean()) / 1e4,
                     **{**{k: v for k, v in (overrides or {}).items() if k.startswith((PREFIX[impl], "sn_"))}, **extra})
            res.append(s)
            print(f"    {name} {impl:8s} {json.dumps({k: s.get(k) for k in ('onsets_total', 'false_per_min', 'alarm_share_in_near')})}", flush=True)
    return res


def _dispatch(job):
    kind, rest = job
    return (eval_evttc_one if kind == "evttc" else eval_mvsec_one)(rest)


def cmd_run(a, overrides=None, names=None, tag="run"):
    """Every detector in --impl over the EvTTC sequences (and the MVSEC flights). With --workers N > 1
    the recordings are spread over N processes; the results are the same as with one (each recording
    is independent and the detectors are deterministic), only the CPU times get noisier."""
    os.makedirs(a.out, exist_ok=True)
    overrides = load_overrides(a, overrides)
    if getattr(a, "tag", None):
        tag = a.tag
    names = names if names is not None else seq_names(a)
    jobs = [("evttc", (a, overrides, n, tag)) for n in names]
    if not a.skip_mvsec:
        jobs += [("mvsec", (a, overrides, n, tag)) for n in MVSEC_SEQS
                 if os.path.exists(os.path.join(a.data, "mvsec", n + "_data.hdf5"))]
    workers = max(1, int(getattr(a, "workers", 1) or 1))
    if workers > 1 and len(jobs) > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(min(workers, len(jobs))) as pool:
            parts = pool.map(_dispatch, jobs, chunksize=1)
    else:
        parts = [_dispatch(j) for j in jobs]
    res = [row for part in parts for row in part]
    with open(os.path.join(a.out, f"{tag}.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    return res


def choose(rows: List[dict]) -> Dict[str, dict]:
    """Selection rule, fixed before any held-out sequence is run: per detector, keep the settings with
    NO early alarm onset (TTC > far-ttc or before the ground truth starts) on every training sequence
    and an alarm on all of them; among those take the earliest warning (largest worst-case first-alarm
    TTC); ties go to the less sensitive setting (higher threshold), for margin. If nothing qualifies,
    take the setting with the fewest early onsets, then the earliest warning."""
    out = {}
    for impl in sorted({r["impl"] for r in rows}):
        cand = []
        for r in (x for x in rows if x["impl"] == impl):
            res = r["results"]
            early = sum(x["early_alarm_onsets"] for x in res)
            fa = [x["first_alarm_ttc_s"] for x in res]
            worst = min(fa) if fa and all(v is not None for v in fa) else -1.0
            thr = r.get("sp_theta0", r.get("hy_theta", 0.0)) + r.get("sp_beta", 0.0)
            cand.append(((early, -worst, -thr), r))
        cand.sort(key=lambda c: c[0])
        ok = [c for c in cand if c[0][0] == 0 and c[0][1] < 0]
        best = (ok or cand)[0][1]
        out[impl] = {k: v for k, v in best.items() if k.startswith(("sp_", "hy_"))}
        out[impl]["qualified"] = bool(ok)
    return out


def cmd_sweep(a):
    """Threshold sweep on the TRAINING sequences only, then the fixed selection rule (choose())."""
    names = available_evttc(a.data, TRAIN)
    if len(names) < len(TRAIN):
        print("WARNING: missing training sequences:", sorted(set(TRAIN) - set(names)), flush=True)
    grid = []
    for t0 in a.theta0:
        for b in a.beta:
            grid.append(("spiking", {"sp_theta0": t0, "sp_beta": b}))
    for th in a.theta:
        grid.append(("hybrid", {"hy_theta": th}))
    rows = []
    for impl, ov in grid:
        a2 = argparse.Namespace(**{**vars(a), "impl": [impl], "skip_mvsec": True, "save_traces": False})
        res = cmd_run(a2, ov, names, tag="sweep_" + impl + "_" + "_".join(f"{k}{v}" for k, v in ov.items()))
        rows.append(dict(impl=impl, **ov, results=[{k: r[k] for k in ("seq", "first_alarm_ttc_s", "early_alarm_onsets", "onsets_total")} for r in res]))
        with open(os.path.join(a.out, "sweep.json"), "w") as f:
            json.dump(rows, f, indent=1)
    chosen = choose(rows)
    with open(os.path.join(a.out, "chosen.json"), "w") as f:
        json.dump(chosen, f, indent=1)
    print("chosen on the training sequences:", json.dumps(chosen), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["inspect", "run", "sweep"])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="events_out")
    ap.add_argument("--impl", nargs="+", default=["spiking", "hybrid"], choices=["spiking", "hybrid", "classical"])
    ap.add_argument("--scale", type=int, default=3, help="EvTTC: shrink 1280x720 events by this factor")
    ap.add_argument("--roi-y", type=float, nargs=2, default=None, help="rows used, as fractions (e.g. 0.1 0.6 drops the road)")
    ap.add_argument("--far-ttc", type=float, default=6.0, help="alarm onsets with TTC above this count as early")
    ap.add_argument("--near-ttc", type=float, default=3.0)
    ap.add_argument("--max-packets", type=int, default=None)
    ap.add_argument("--seqs", nargs="+", default=None, help="run: 'core' (the 12 first sequences, default), 'all' (every downloaded one) or names")
    ap.add_argument("--workers", type=int, default=1, help="run: recordings processed in parallel (CPU times get noisier)")
    ap.add_argument("--skip-mvsec", action="store_true")
    ap.add_argument("--save-traces", action="store_true")
    ap.add_argument("--gt-only", action="store_true", help="inspect: only the gt_ttc.csv files")
    ap.add_argument("--tuned", default=None, help="run: chosen.json written by `sweep`")
    ap.add_argument("--tag", default=None, help="run: name of the output file (default run.json)")
    ap.add_argument("--tau-grid", type=float, nargs="+", default=None,
                    help="classical baseline: score every one of these TTC alarm thresholds (s) from one run")
    ap.add_argument("--dedup-us", type=int, default=0,
                    help="EvTTC: keep at most one event per binned pixel and polarity per this many us "
                         "(emulates the lower event rate of a 640x480 sensor; 0 = off)")
    ap.add_argument("--theta0", type=float, nargs="+", default=[6, 12, 24, 48])
    ap.add_argument("--beta", type=float, nargs="+", default=[0.08, 0.12, 0.2])
    ap.add_argument("--theta", type=float, nargs="+", default=[4, 6, 8])
    a = ap.parse_args()
    {"inspect": cmd_inspect, "run": cmd_run, "sweep": cmd_sweep}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
