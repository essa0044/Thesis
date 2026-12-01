"""TartanAir V2 (theairlabcmu/tartanair2): simulated drone flights with a simulated event camera and true depth.

Layout per environment / level / trajectory (P000, P001, ...), as downloaded by get_tartanair.py:
  events_lcam_front.zip  -> <traj>/events_lcam_front.h5: events/{x,y (uint16, 640x640), t (int64, ns from the
                            start), p (uint8)}, ms_to_idx (index of the first event of every millisecond);
                            blosc-compressed: `import hdf5plugin` before reading.
                            <traj>/pose_lcam_front.txt: camera pose at 1000 Hz (row i = i ms), x y z qx qy qz qw,
                            NED (x forward, y right, z down), world frame.
  depth_lcam_front.zip   -> <traj>/depth_lcam_front/NNNNNN_lcam_front_depth.png: 640x640 RGBA = float32 metres,
                            10 Hz (frame k = k*100 ms); depth along the optical axis.
  imu.zip                -> <traj>/imu/*: gyro, acc, ... at 100 Hz (not needed: the 1 kHz poses give the motion).
Camera: pinhole 640 x 640, 90 deg field of view (f = 320 px, centre 320, 320).

Labels (ours, the same idea as for ODA, but from true depth, so every surface counts, walls included):
for each depth frame, every pixel is a 3-D point P in the camera frame; with the camera's velocity v (from the
poses, smoothed over 50 ms), the point is ON COURSE if it will pass within r_hit of the camera centre ahead
(closest approach time tca = P.v / |v|^2 > 0, miss distance |P - v tca| < r_hit). The frame is a THREAT when at
least min_px on-course pixels have tca < threat_s; CLEAR when no on-course pixel has tca < clear_s; otherwise
ambiguous. TTC of the frame = smallest on-course tca. Moving slower than v_min = clear (hovering).
"""
from __future__ import annotations

import io
import os
import zipfile
from typing import Iterator, Optional

import numpy as np

W0 = H0 = 640
F0 = 320.0


def quat_to_R(q):
    """(qx, qy, qz, qw) rows -> rotation matrices (body -> world)."""
    x, y, z, w = (q[:, i] for i in range(4))
    return np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
        np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
        np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def body_motion(pose, smooth_ms=50):
    """Velocity and angular rate of the camera in its own body frame (NED body: x fwd, y right, z down) from
    1 kHz poses. Returns (v_body (N,3) m/s, w_body (N,3) rad/s)."""
    p = pose[:, :3]
    R = quat_to_R(pose[:, 3:7])
    k = max(1, smooth_ms)
    ker = np.ones(k) / k
    v_raw = np.gradient(p, 1e-3, axis=0)  # smooth the velocity, not the position (no slow-down at the ends)
    v_world = np.column_stack([np.convolve(np.pad(v_raw[:, j], (k // 2, k - 1 - k // 2), mode="edge"), ker, "valid") for j in range(3)])
    v_body = np.einsum("nji,nj->ni", R, v_world)  # R^T v
    # angular rate from consecutive rotations: R_n^T R_{n+1} ~ I + [w dt]x
    dR = np.einsum("nji,njk->nik", R[:-1], R[1:])
    w = np.stack([dR[:, 2, 1] - dR[:, 1, 2], dR[:, 0, 2] - dR[:, 2, 0], dR[:, 1, 0] - dR[:, 0, 1]], -1) / 2 / 1e-3
    w = np.vstack([w, w[-1:]])
    ws = np.column_stack([np.convolve(np.pad(w[:, j], (k // 2, k - 1 - k // 2), mode="edge"), ker, "valid") for j in range(3)])
    return v_body, ws


def depth_from_png(data: bytes) -> np.ndarray:
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(data)))
    return a.view("<f4").reshape(a.shape[0], a.shape[1])


def frame_label(depth, v_body, r_hit=0.5, threat_s=2.0, clear_s=4.0, min_px=50, v_min=0.3, step=4):
    """Label of one depth frame (see module doc). depth: (640, 640) metres along the optical axis.
    v_body: camera velocity in NED body axes. Every `step`-th pixel is used (min_px is scaled to match).
    Returns (state, ttc, n_on_course_px, min_depth_ahead)."""
    sp = float(np.linalg.norm(v_body))
    if sp < v_min:
        return 0, np.inf, 0, np.inf
    d = depth[::step, ::step].astype(np.float64)
    vs, us = np.mgrid[0:H0:step, 0:W0:step]
    # optical frame (x right, y down, z forward) = NED body (y, z, x)
    Z = d
    X = (us - W0 / 2 + 0.5) / F0 * Z
    Y = (vs - H0 / 2 + 0.5) / F0 * Z
    v = np.array([v_body[1], v_body[2], v_body[0]])
    P = np.stack([X, Y, Z], -1)
    tca = (P @ v) / (sp * sp)
    miss = np.linalg.norm(P - tca[..., None] * v, axis=-1)
    on = (tca > 0) & (miss < r_hit) & np.isfinite(d) & (d < 1000)
    n_thr = int((on & (tca < threat_s)).sum()) * step * step
    ttc = float(tca[on].min()) if on.any() else np.inf
    ahead = (np.abs(us - W0 / 2) < 40) & (np.abs(vs - H0 / 2) < 40)
    dmin = float(d[ahead].min())
    if n_thr >= min_px:
        return 1, ttc, n_thr, dmin
    if not (on & (tca < clear_s)).any():
        return 0, ttc, n_thr, dmin
    return -1, ttc, n_thr, dmin


def depth_inv_ttc(depth, v_body, r=0.5, noise_c=0.0, rng=None, step=4, dmin=0.3, dmax=10.0, dropout=0.0,
                  v_min=0.3, k_robust=5):
    """Classical depth-camera obstacle check (the thesis baseline): the closest obstacle inside the corridor of
    radius r along the direction of flight, as 1 / time-to-contact (0 = nothing ahead).

    A RealSense-like sensor is simulated from the true depth: pixels outside [dmin, dmax] are invalid (dropped),
    a share `dropout` of pixels is randomly invalid, and Gaussian depth noise grows with distance squared
    (sigma = noise_c * Z^2; noise_c 0.01/m is ~2 % at 2 m, the D435i spec). Corridor test as in frame_label: a
    point P is in the corridor if its along-track distance s = P.v/|v| > 0 and its distance to the flight line
    < r. To ignore single noisy pixels, the k_robust-th smallest s is used. Moving slower than v_min: 0."""
    sp = float(np.linalg.norm(v_body))
    if sp < v_min:
        return 0.0
    d = depth[::step, ::step].astype(np.float64)
    h, w = depth.shape
    vs, us = np.mgrid[0:h:step, 0:w:step]
    rng = rng or np.random.default_rng(0)
    if noise_c > 0:
        d = d + rng.normal(0.0, 1.0, d.shape) * noise_c * d * d
    ok = np.isfinite(d) & (d >= dmin) & (d <= dmax)
    if dropout > 0:
        ok &= rng.random(d.shape) >= dropout
    Z = d[ok]
    X = (us[ok] - w / 2 + 0.5) / (F0 * w / W0) * Z
    Y = (vs[ok] - h / 2 + 0.5) / (F0 * h / H0) * Z
    vh = np.array([v_body[1], v_body[2], v_body[0]]) / sp  # optical frame (x right, y down, z forward)
    P = np.stack([X, Y, Z], -1)
    s = P @ vh
    miss = np.linalg.norm(P - s[:, None] * vh, axis=-1)
    sel = np.sort(s[(s > 0) & (miss < r)])
    if sel.size < k_robust:
        return 0.0
    return sp / float(sel[k_robust - 1])


def derotate(x, y, t_us, R_ms, window_ms):
    """Remove the camera's own rotation from events (ego-rotation compensation): every event is re-projected as if
    the camera had kept the orientation it had at the start of its window (windows of window_ms; at each new
    window the reference jumps). Translation (which makes obstacles expand) is untouched.
    x, y: full-resolution pixels (640 x 640, f = 320); t_us: event times; R_ms: body->world rotation per ms (NED
    body: x fwd, y right, z down), as from quat_to_R(pose[:, 3:7]). Returns (x', y', inside) as float pixels."""
    j = np.clip(np.asarray(t_us) // 1000, 0, len(R_ms) - 1).astype(np.int64)
    uj, inv = np.unique(j, return_inverse=True)
    inv = inv.reshape(-1)
    ref = np.clip((uj // window_ms) * window_ms, 0, len(R_ms) - 1)
    M = np.einsum("nji,njk->nik", R_ms[ref], R_ms[uj]).astype(np.float32)  # R_ref^T R_t, one per ms
    # ray in the optical frame (x right, y down, z forward) -> NED body (x = z_opt, y = x_opt, z = y_opt)
    xn = ((np.asarray(x, np.float32) + 0.5 - W0 / 2) / F0).astype(np.float32)
    yn = ((np.asarray(y, np.float32) + 0.5 - H0 / 2) / F0).astype(np.float32)
    q = [M[:, r, 0][inv] + M[:, r, 1][inv] * xn + M[:, r, 2][inv] * yn for r in range(3)]  # body frame at reference
    ok = q[0] > 1e-6
    zf = np.where(ok, q[0], 1.0)
    xs = q[1] / zf * F0 + W0 / 2 - 0.5
    ys = q[2] / zf * F0 + H0 / 2 - 0.5
    inside = ok & (xs > -0.5) & (xs < W0 - 0.5) & (ys > -0.5) & (ys < H0 - 0.5)
    return xs, ys, inside


class TATrajectory:
    """One TartanAir trajectory as an event source for eval_events.run_seq, with labels per 10 Hz depth frame.
    Duck-types oda.ODATrial for eval_oda.score_trial (.at(), .n, .d['t_ns'], .W, .H, .lab)."""

    def __init__(self, root: str, env: str, traj: str, level: str = "Data_easy", scale: int = 2, dedup_us: int = 0,
                 label_kw: Optional[dict] = None, max_s: Optional[float] = None, derot_ms: int = 0):
        import h5py
        try:
            import hdf5plugin  # noqa: F401
        except ImportError:
            pass
        self.root, self.env, self.traj, self.level = root, env, traj, level
        self.sid = f"{env}/{traj}"
        self.scale, self.dedup_us = int(scale), int(dedup_us or 0)
        self.W, self.H = W0 // self.scale, H0 // self.scale
        base = os.path.join(root, env, level)
        self.h5 = os.path.join(base, traj, "events_lcam_front.h5")
        with h5py.File(self.h5, "r") as f:
            self.n_all = int(f["events/t"].shape[0])
            t_last = int(f["events/t"][self.n_all - 1])
        self.t_end_ns = t_last if not max_s else min(t_last, int(max_s * 1e9))
        self.pose = np.loadtxt(os.path.join(base, traj, "pose_lcam_front.txt"))
        self.v_body, self.w_body = body_motion(self.pose)
        self.derot_ms = int(derot_ms or 0)
        self.R_ms = quat_to_R(self.pose[:, 3:7]) if self.derot_ms > 0 else None
        self.dropped_events, self.pos_in_mm = 0, False
        self.n = self.n_all
        self.d = {"t_ns": np.array([0, self.t_end_ns])}
        self.lab = self._labels(os.path.join(base, "depth_lcam_front.zip"), label_kw or {})

    def _labels(self, depth_zip, kw):
        with zipfile.ZipFile(depth_zip) as z:
            names = sorted(n for n in z.namelist() if f"/{self.traj}/depth_lcam_front/" in n and n.endswith(".png"))
            nf = min(len(names), int(self.t_end_ns // 100_000_000) + 1)
            st = np.zeros(nf, np.int8)
            ttc = np.full(nf, np.inf)
            npx = np.zeros(nf, np.int64)
            dmin = np.full(nf, np.inf)
            for k in range(nf):
                i = min(len(self.v_body) - 1, k * 100)
                st[k], ttc[k], npx[k], dmin[k] = frame_label(depth_from_png(z.read(names[k])), self.v_body[i], **kw)
        t_us = np.arange(nf) * 100_000
        sp = np.linalg.norm(self.v_body[np.minimum(np.arange(nf) * 100, len(self.v_body) - 1)], axis=1)
        return dict(t_us=t_us, state=st, ttc=ttc, on_course_px=npx, depth_ahead=dmin, speed=sp)

    def turn_rate(self):
        return np.linalg.norm(self.w_body, axis=1)

    def at(self, t_us) -> dict:
        L = self.lab
        t_us = np.asarray(t_us)
        i = np.clip(np.searchsorted(L["t_us"], t_us, side="right") - 1, 0, len(L["t_us"]) - 1)
        inside = t_us <= L["t_us"][-1] + 100_000
        j = np.clip(t_us // 1000, 0, len(self.w_body) - 1).astype(int)
        return dict(state=np.where(inside, L["state"][i], -1), ttc=np.where(inside, L["ttc"][i], np.inf),
                    dist=L["depth_ahead"][i], miss=np.zeros(len(i)), speed=L["speed"][i],
                    gyro=np.linalg.norm(self.w_body[j], axis=1))

    def packets(self, packet_us: int = 10_000, block_ms: int = 500) -> Iterator["EventPacket"]:
        """10 ms packets read lazily, half a second at a time (a trajectory has 1e8-1e9 events)."""
        import h5py
        from neurodrone.types import EventPacket
        s = self.scale
        with h5py.File(self.h5, "r") as f:
            idx = f["ms_to_idx"][:]
            T, X, Y, P = f["events/t"], f["events/x"], f["events/y"], f["events/p"]
            end_ms = min(len(idx), int(self.t_end_ns // 1_000_000))
            self.n = 0
            for m0 in range(0, end_ms, block_ms):
                m1 = min(end_ms, m0 + block_ms)
                i0 = int(idx[m0])
                i1 = int(idx[m1]) if m1 < len(idx) else self.n_all
                t = T[i0:i1] // 1000  # ns -> us
                p = (P[i0:i1] > 0).astype(np.int8)
                if self.derot_ms > 0:  # ego-rotation compensation at full resolution, then binning
                    xf, yf, keep = derotate(X[i0:i1], Y[i0:i1], t, self.R_ms, self.derot_ms)
                    t, p = t[keep], p[keep]
                    self.dropped_events += int((~keep).sum())
                    x = (np.floor(xf[keep] + 0.5).clip(0, W0 - 1) // s).astype(np.int16)
                    y = (np.floor(yf[keep] + 0.5).clip(0, H0 - 1) // s).astype(np.int16)
                else:
                    x = (X[i0:i1] // s).astype(np.int16)
                    y = (Y[i0:i1] // s).astype(np.int16)
                if self.dedup_us > 0 and t.size:
                    key = ((t // self.dedup_us) * (self.W * self.H * 2)
                           + (y.astype(np.int64) * self.W + x.astype(np.int64)) * 2 + p.astype(np.int64))
                    _, first = np.unique(key, return_index=True)
                    first.sort()
                    x, y, t, p = x[first], y[first], t[first], p[first]
                self.n += int(t.size)
                edges = np.arange(m0 * 1000 + packet_us, m1 * 1000 + 1, packet_us)
                cut = np.searchsorted(t, edges, side="left")
                lo = 0
                for e, c in zip(edges, cut):
                    yield EventPacket(x[lo:c], y[lo:c], t[lo:c].astype(np.int64), p[lo:c], int(e - packet_us), int(e))
                    lo = c


def trajectories(root, env, level="Data_easy"):
    base = os.path.join(root, env, level)
    return sorted(d for d in os.listdir(base) if d.startswith("P") and os.path.exists(os.path.join(base, d, "events_lcam_front.h5")))
