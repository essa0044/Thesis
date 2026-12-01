"""TU Delft ODA dataset (Obstacle Detection & Avoidance for drones; Dupeyroux, Wessendorp, Dinaux,
de Croon 2021; https://github.com/JuSquare/ODA_Dataset, data on 4TU.ResearchData): loader and labels.

A pilot flies a small drone with a DVS240 event camera (240x180) and its IMU towards one or two poles
in the TU Delft Cyber Zoo, then turns left or right or flies on. OptiTrack gives the drone's pose;
trial_overview.csv gives the pole positions.

Read from the ROS bags, not the CSV files: the CSVs start every sensor's clock at that sensor's own
first message, so events, IMU and pose are offset by tens of ms. The bag headers share one clock.
No ROS needed: the three message types are decoded here from their ROS1 wire format.

Frames (not documented by the dataset; inferred from the data and the authors' plots): OptiTrack
y is up, the floor plane is (x, z); the poles' (x, z) come from columns "Obstacle x" and "Obstacle z".

Labels (ours, documented in the thesis): the ground truth has no time to contact, and the pilot
always swerves, so for every pose sample we ask: if the drone kept its current horizontal velocity,
how close would it pass the pole (miss distance m) and when (t_ca)? It is ON COURSE when
0 < t_ca and m < r_hit (default 0.5 m: pole radius ~0.15 m + drone half-span ~0.25 m + margin),
CLEAR when the pole is behind, or m > r_clear (1.0 m), or the speed is below 0.3 m/s;
in between = ambiguous (not scored either way). TTC = distance / closing speed, as in EvTTC.
"""
from __future__ import annotations

import csv
import os
import struct
from typing import Dict, Iterator, List, Optional, Tuple

import numpy as np

W, H = 240, 180
_EV = np.dtype([("x", "<u2"), ("y", "<u2"), ("s", "<u4"), ("ns", "<u4"), ("p", "u1")])  # 13 bytes, packed


def _header(raw: bytes) -> Tuple[int, int]:
    """(stamp in ns, offset after the header) of a ROS1 std_msgs/Header at the start of raw."""
    _, s, ns, flen = struct.unpack_from("<IIII", raw, 0)
    return s * 1_000_000_000 + ns, 16 + flen


def read_bag(path: str) -> dict:
    """Events, IMU and pose of one ODA trial on the bag's common clock (ns)."""
    from rosbags.rosbag1 import Reader  # pure-Python bag reader (pip install rosbags)
    ev, imu, pose = [], [], []
    with Reader(path) as r:
        for conn, _, raw in r.messages():
            if conn.topic == "/dvs/events":
                _, o = _header(raw)
                _, _, n = struct.unpack_from("<III", raw, o)
                if n:
                    ev.append(np.frombuffer(raw, dtype=_EV, count=n, offset=o + 12))
            elif conn.topic == "/dvs/imu":
                t, o = _header(raw)
                o += 4 * 8 + 9 * 8          # orientation + its covariance
                w = struct.unpack_from("<3d", raw, o); o += 3 * 8 + 9 * 8
                a = struct.unpack_from("<3d", raw, o)
                imu.append((t, *w, *a))
            elif conn.topic == "/optitrack/pose":
                t, o = _header(raw)
                pose.append((t, *struct.unpack_from("<7d", raw, o)))
    e = np.concatenate(ev) if ev else np.zeros(0, _EV)
    t = e["s"].astype(np.int64) * 1_000_000_000 + e["ns"].astype(np.int64)
    o = np.argsort(t, kind="stable")
    imu = np.asarray(imu, dtype=float).reshape(-1, 7)
    pose = np.asarray(pose, dtype=float).reshape(-1, 8)
    return dict(t_ns=t[o], x=e["x"][o].astype(np.int16), y=e["y"][o].astype(np.int16), p=e["p"][o].astype(np.int8),
                imu_t_ns=imu[:, 0].astype(np.int64), gyro=imu[:, 1:4], acc=imu[:, 4:7],
                pose_t_ns=pose[:, 0].astype(np.int64), pos=pose[:, 1:4], quat=pose[:, 4:8])


def read_overview(path: str) -> Dict[int, dict]:
    """Per trial: lux, video flag and the usable pole positions (x, z). Rows with a missing or a
    shifted coordinate (the pole's height y must be 1.5-2.5 m) are repaired from an identical pole
    elsewhere in the table when possible, otherwise dropped and counted."""
    rows = list(csv.reader(open(path, newline="")))[1:]
    good, raw = {}, []
    for r in rows:
        if not r or not r[0].strip():
            continue
        try:
            vals = [float(v) for v in r[1:4]]
        except ValueError:
            vals = None
        raw.append((int(r[0]), vals, r))
        if vals and 1.5 <= vals[1] <= 2.5:
            good[(round(vals[1], 3), round(vals[2], 3))] = vals[0]
    out: Dict[int, dict] = {}
    for sid, vals, r in raw:
        d = out.setdefault(sid, dict(poles=[], bad_rows=0, lux=float(r[4]) if r[4] else None,
                                     video=r[6].strip() == "1" if len(r) > 6 else None))
        if vals is None:
            d["bad_rows"] += 1
            continue
        if 1.5 <= vals[1] <= 2.5:
            d["poles"].append((vals[0], vals[2]))
        elif 1.5 <= vals[0] <= 2.5:  # shifted one column to the left: (y, z, ?)
            x = good.get((round(vals[0], 3), round(vals[1], 3)))
            if x is not None:
                d["poles"].append((x, vals[1]))
            else:
                d["bad_rows"] += 1
        else:
            d["bad_rows"] += 1
    return out


def clean_track(t_ns: np.ndarray, pos: np.ndarray, v_max: float = 6.0, reset_s: float = 0.25) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Floor-plane track (x, z) with OptiTrack dropouts and jumps removed, then interpolated.
    Dropped: zeros/NaN, frozen samples (OptiTrack repeats the last pose exactly while it has lost the
    drone), and samples implying more than v_max m/s from the last good sample. If samples keep being
    rejected for reset_s, the last good sample was the outlier, so the check restarts from there.
    Returns (t_s, xz, ok)."""
    t = (t_ns - t_ns[0]) * 1e-9
    xz = pos[:, [0, 2]].copy()
    ok = np.ones(len(t), bool)
    ok &= np.all(np.isfinite(xz), axis=1) & ~np.all(xz == 0, axis=1)
    frozen = np.zeros(len(t), bool)
    frozen[1:] = np.all(pos[1:] == pos[:-1], axis=1)
    ok &= ~frozen
    last = None
    first_bad = None
    for i in range(len(t)):
        if not ok[i]:
            continue
        if last is not None:
            dt = max(t[i] - t[last], 1e-3)
            if np.linalg.norm(xz[i] - xz[last]) / dt > v_max:
                if first_bad is None:
                    first_bad = i
                if t[i] - t[first_bad] < reset_s:
                    ok[i] = False
                    continue
                ok[last] = False  # the reference itself was the glitch
        first_bad = None
        last = i
    if ok.sum() >= 2:
        for k in range(2):
            xz[:, k] = np.interp(t, t[ok], xz[ok, k])
    return t, xz, ok


def wall_ttc(xs, v, arena):
    """Time until the drone (floor-plane positions xs, velocities v) leaves the arena rectangle
    arena = (xmin, xmax, zmin, zmax) along its current velocity: the arena's nets/walls are obstacles too."""
    xmin, xmax, zmin, zmax = arena
    t = np.full(len(xs), np.inf)
    for j, (lo, hi) in enumerate(((xmin, xmax), (zmin, zmax))):
        vj = v[:, j]
        with np.errstate(divide="ignore", invalid="ignore"):
            tj = np.where(vj > 1e-6, (hi - xs[:, j]) / vj, np.where(vj < -1e-6, (lo - xs[:, j]) / vj, np.inf))
        t = np.minimum(t, np.maximum(tj, 0.0))
    return t


def labels(pose_t_ns, pos, poles, r_hit: float = 0.5, r_clear: float = 1.0, v_min: float = 0.3,
           smooth_s: float = 0.15, arena=None, wall_ttc_s: float = 3.0) -> dict:
    """Per pose sample: state (1 on course, 0 clear, -1 ambiguous, 2 = no pole threat but heading for the
    arena's wall/net within wall_ttc_s, only if `arena` is given), TTC to the nearest on-course pole,
    distance and miss distance to the most threatening pole."""
    t, xz, ok = clean_track(pose_t_ns, pos)
    k = max(1, int(round(smooth_s / max(np.median(np.diff(t)), 1e-3))))
    ker = np.ones(k) / k
    xs = np.column_stack([np.convolve(np.pad(xz[:, j], (k // 2, k - 1 - k // 2), mode="edge"), ker, "valid") for j in range(2)])
    v = np.gradient(xs, t, axis=0)
    sp = np.linalg.norm(v, axis=1)
    n = len(t)
    state = np.zeros(n, np.int8)
    ttc = np.full(n, np.inf)
    dist = np.full(n, np.inf)
    miss = np.full(n, np.inf)
    for (px, pz) in poles:
        r = np.array([px, pz])[None, :] - xs
        d = np.linalg.norm(r, axis=1)
        tca = np.einsum("ij,ij->i", r, v) / np.maximum(sp * sp, 1e-9)
        m = np.linalg.norm(r - v * tca[:, None], axis=1)
        closing = -np.gradient(d, t)
        on = (sp >= v_min) & (tca > 0) & (m < r_hit)
        amb = (sp >= v_min) & (tca > 0) & (m >= r_hit) & (m <= r_clear)
        tt = np.where(on & (closing > 0.05), d / np.maximum(closing, 1e-6), np.inf)
        upd = tt < ttc
        ttc = np.where(upd, tt, ttc)
        state = np.where(on, 1, np.where((state == 0) & amb, -1, state))
        better = d < dist
        dist = np.where(better, d, dist)
        miss = np.where(better, m, miss)
    ttc_wall = np.full(n, np.inf)
    if arena is not None:
        ttc_wall = wall_ttc(xs, v, arena)
        state = np.where((state == 0) & (sp >= v_min) & (ttc_wall < wall_ttc_s), 2, state).astype(np.int8)
    return dict(t_s=t, t_ns=pose_t_ns, state=state, ttc=ttc, dist=dist, miss=miss, speed=sp, track_ok=ok, ttc_wall=ttc_wall)


def read_pose(path: str):
    """Only the OptiTrack poses of a bag (fast: the event messages are not decoded). Returns (t_ns, pos)."""
    from rosbags.rosbag1 import Reader
    ts, ps = [], []
    with Reader(path) as r:
        conns = [c for c in r.connections if c.topic == "/optitrack/pose"]
        for _, _, raw in r.messages(connections=conns):
            t, o = _header(raw)
            ts.append(t)
            ps.append(struct.unpack_from("<3d", raw, o))
    return np.asarray(ts, np.int64), np.asarray(ps, float).reshape(-1, 3)


def fix_mm(d: dict) -> bool:
    """A block of trials (483-553) has OptiTrack positions in millimetres (the arena then looks ~7 km wide).
    If most samples are > 20 m out but fit the ~10 x 10 m arena after /1000, convert. Returns True if converted."""
    p = np.asarray(d.get("pos", []), dtype=float)
    if not len(p):
        return False
    r = np.abs(p[:, [0, 2]]).max(axis=1)
    if np.mean(r > 20) > 0.5 and np.percentile(r, 99) / 1000 < 10:
        d["pos"] = p / 1000.0
        return True
    return False


def drop_bad_times(d: dict, pad_s: float = 1.0) -> int:
    """Keep events and IMU samples inside the OptiTrack time span (+-pad_s). In some trials the camera
    clock was not yet synchronised when recording started: the first events (and IMU samples) carry the
    sensor's own clock (~0 s) instead of wall time (trial 9: 56 % of its events), which would stretch the
    trial over decades. Those parts cannot be aligned with the pose, so they are dropped.
    Returns how many events were dropped."""
    ref = np.asarray(d.get("pose_t_ns", []), dtype=np.int64)
    if not ref.size:
        ref = np.asarray(d.get("imu_t_ns", []), dtype=np.int64)
    t = d["t_ns"]
    if not ref.size or not t.size:
        return 0
    lo = np.percentile(ref, 1) - pad_s * 1e9
    hi = np.percentile(ref, 99) + pad_s * 1e9
    keep = (t >= lo) & (t <= hi)
    n = int((~keep).sum())
    if n:
        for k in ("t_ns", "x", "y", "p"):
            d[k] = d[k][keep]
    it = np.asarray(d.get("imu_t_ns", []))
    if it.size:
        ki = (it >= lo) & (it <= hi)
        if not ki.all():
            for k in ("imu_t_ns", "gyro", "acc"):
                if k in d:
                    d[k] = np.asarray(d[k])[ki]
    return n


class ODATrial:
    """One trial as an event source for eval_events.run_seq (packets on the bag clock, microseconds)."""

    def __init__(self, bag: str, sid: int, poles: List[Tuple[float, float]], lux=None, cache: Optional[dict] = None,
                 arena=None):
        self.sid, self.poles, self.lux = sid, poles, lux
        self.d = cache or read_bag(bag)
        self.W, self.H = W, H
        self.dropped_events = drop_bad_times(self.d)
        self.pos_in_mm = fix_mm(self.d)
        self.n = int(self.d["t_ns"].size)
        self.t0_ns = int(self.d["t_ns"][0]) if self.n else 0
        self.lab = (labels(self.d["pose_t_ns"], self.d["pos"], poles, arena=arena)
                    if len(self.d["pose_t_ns"]) > 10 and poles else None)

    def us(self, t_ns):
        return (np.asarray(t_ns, dtype=np.int64) - self.t0_ns) // 1000

    def packets(self, packet_us: int = 10_000) -> Iterator["EventPacket"]:
        from neurodrone.types import EventPacket
        t = self.us(self.d["t_ns"])
        x, y = self.d["x"], self.d["y"]
        p = (self.d["p"] > 0).astype(np.int8)
        ok = (x >= 0) & (x < W) & (y >= 0) & (y < H)
        t, x, y, p = t[ok], x[ok], y[ok], p[ok]
        if not t.size:
            return
        if t[-1] - t[0] > 600e6:
            raise ValueError(f"implausible event time span {(t[-1] - t[0]) / 1e6:.0f} s")
        edges = np.arange(int(t[0]) + packet_us, int(t[-1]) + packet_us + 1, packet_us)
        cut = np.searchsorted(t, edges, side="left")
        lo = 0
        for e, c in zip(edges, cut):
            yield EventPacket(x[lo:c], y[lo:c], t[lo:c], p[lo:c], int(e - packet_us), int(e))
            lo = c

    def turn_rate(self, smooth_s: float = 0.05) -> np.ndarray:
        """|angular rate| per IMU sample, averaged over smooth_s. The raw gyro of these flights is dominated by
        propeller vibration (std ~0.5 rad/s about z while the smoothed rate stays mostly < 0.3 rad/s), so the
        raw magnitude says nothing about turning."""
        if getattr(self, "_turn", None) is not None:
            return self._turn
        g = np.asarray(self.d["gyro"], dtype=float)
        if len(g) < 3:
            self._turn = np.linalg.norm(g, axis=1) if len(g) else np.zeros(0)
            return self._turn
        dt = float(np.median(np.diff(self.d["imu_t_ns"]))) * 1e-9
        k = max(1, int(round(smooth_s / max(dt, 1e-4))))
        ker = np.ones(k) / k
        gs = np.column_stack([np.convolve(np.pad(g[:, j], (k // 2, k - 1 - k // 2), mode="edge"), ker, "valid") for j in range(3)])
        self._turn = np.linalg.norm(gs, axis=1)
        return self._turn

    def at(self, t_us: np.ndarray) -> dict:
        """Labels at packet times (nearest earlier pose sample)."""
        L = self.lab
        tp = self.us(L["t_ns"])
        i = np.clip(np.searchsorted(tp, t_us, side="right") - 1, 0, len(tp) - 1)
        inside = (t_us >= tp[0]) & (t_us <= tp[-1])
        st = np.where(inside, L["state"][i], -1)
        gyro_t = self.us(self.d["imu_t_ns"])
        g = self.turn_rate()
        gi = np.interp(t_us, gyro_t, g) if len(gyro_t) else np.zeros(len(t_us))
        return dict(state=st, ttc=np.where(inside, L["ttc"][i], np.inf), dist=L["dist"][i], miss=L["miss"][i],
                    speed=L["speed"][i], gyro=gi)
