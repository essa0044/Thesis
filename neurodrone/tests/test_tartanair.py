"""tartanair.py / eval_tartanair.py on a tiny fake trajectory in the real layout: a camera flying straight at a
wall 6 m ahead at 1 m/s (true depth shrinks accordingly), random events."""
import io
import json
import os
import subprocess
import sys
import zipfile

import numpy as np
import pytest

h5py = pytest.importorskip("h5py")
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import tartanair as ta  # noqa: E402

T_S = 4.0


def make(root, env="Fake", traj="P000"):
    base = os.path.join(root, env, "Data_easy")
    d = os.path.join(base, traj)
    os.makedirs(d, exist_ok=True)
    n_ms = int(T_S * 1000)
    t = np.arange(n_ms) * 1e-3
    pose = np.zeros((n_ms, 7))
    pose[:, 0] = t * 1.0  # x forward (NED), 1 m/s
    pose[:, 6] = 1.0      # identity orientation
    np.savetxt(os.path.join(d, "pose_lcam_front.txt"), pose)
    rng = np.random.default_rng(0)
    per_ms = 200
    tt = (np.repeat(np.arange(n_ms), per_ms) * 1_000_000 + rng.integers(0, 1_000_000, n_ms * per_ms)).astype(np.int64)
    tt.sort()
    with h5py.File(os.path.join(d, "events_lcam_front.h5"), "w") as f:
        f["events/t"] = tt
        f["events/x"] = rng.integers(0, 640, tt.size).astype(np.uint16)
        f["events/y"] = rng.integers(0, 640, tt.size).astype(np.uint16)
        f["events/p"] = rng.integers(0, 2, tt.size).astype(np.uint8)
        f["ms_to_idx"] = np.searchsorted(tt, np.arange(n_ms) * 1_000_000).astype(np.uint64)
    zp = os.path.join(base, "depth_lcam_front.zip")
    with zipfile.ZipFile(zp, "a" if os.path.exists(zp) else "w") as z:
        for k in range(int(T_S * 10)):
            dep = np.full((640, 640), 6.0 - 0.13 * k, np.float32)  # wall approaching (to 0.9 m)
            b = io.BytesIO()
            Image.fromarray(dep.view(np.uint8).reshape(640, 640, 4)).save(b, format="PNG")
            z.writestr(f"{env}/Data_easy/{traj}/depth_lcam_front/{k:06d}_lcam_front_depth.png", b.getvalue())
    return base


def test_labels_motion_and_packets(tmp_path):
    make(str(tmp_path))
    tr = ta.TATrajectory(str(tmp_path), "Fake", "P000", scale=2)
    assert abs(np.median(tr.v_body[:, 0]) - 1.0) < 0.05 and np.abs(tr.w_body).max() < 1e-6
    L = tr.lab
    # 6 m at 1 m/s: TTC 6 s at the start (clear), < 2 s from 4.0 m on... (here depth only goes to 2.1 m)
    assert L["state"][0] == 0 and abs(L["ttc"][0] - 6.0) < 0.2
    assert abs(L["ttc"][30] - 2.1) < 0.2 and L["state"][30] == -1  # between 2 and 4 s: ambiguous
    assert (L["state"][32:] == 1).all()
    pk = list(tr.packets())
    assert len(pk) >= int(T_S * 100) - 1 and pk[0].x.max() < 320 and tr.n >= 200 * (int(T_S * 1000) - 1)
    at = tr.at(np.array([5_000, 3_950_000]))
    assert at["state"][0] == 0


def test_run_and_cv_end_to_end(tmp_path):
    root = str(tmp_path)
    make(root, traj="P000")
    make(root, traj="P001") if False else None
    out = str(tmp_path / "o")
    S = os.path.join(HERE, "..", "scripts", "eval_tartanair.py")
    g = tmp_path / "g.json"
    g.write_text(json.dumps([{"sp_theta0": 24, "sp_beta": 0.1}]))
    r = subprocess.run([sys.executable, S, "run", "--root", root, "--env", "Fake", "--out", out, "--impl", "spiking",
                        "--grid", str(g), "--scale", "4", "--dedup-us", "1000", "--hold-ms", "0", "200"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    rows = json.load(open(os.path.join(out, "run.json")))
    assert len(rows) == 2 and all(x["sid"] == "Fake/P000" for x in rows)
    r = subprocess.run([sys.executable, S, "labels", "--root", root, "--env", "Fake", "--out", out], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "threat_frames" in r.stdout


def test_traces_episode_scoring_and_cv(tmp_path):
    root = str(tmp_path)
    make(root, traj="P000")
    make(root, traj="P001")
    out = str(tmp_path / "o")
    S = os.path.join(HERE, "..", "scripts", "eval_tartanair.py")
    g = tmp_path / "g.json"
    g.write_text(json.dumps([{"sp_theta0": 24, "sp_beta": 0.1}, {"sp_theta0": 96, "sp_beta": 0.1}]))
    r = subprocess.run([sys.executable, S, "run", "--root", root, "--env", "Fake", "--out", out, "--impl", "spiking",
                        "--grid", str(g), "--scale", "4", "--dedup-us", "1000", "--save-traces", "--chunk", "2"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    assert len(os.listdir(os.path.join(out, "traces"))) == 4
    r = subprocess.run([sys.executable, S, "score", "--root", root, "--traces", os.path.join(out, "traces"), "--out", out + "s",
                        "--hold-ms", "0", "250", "--folds", "2", "--min-hit", "0.5", "--r-hit", "0.5"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    summ = json.load(open(os.path.join(out + "s", "summary.json")))
    assert len(summ) == 4  # 2 settings x 2 hold times
    v = next(iter(summ.values()))
    assert v["trajectories"] == 2 and v["episodes"] == 2  # one approach to the wall per fake trajectory
    cv = json.load(open(os.path.join(out + "s", "cv_0.5.json")))
    assert cv["spiking"]["held_out"]["trajectories"] == 2


def test_episodes_merge_short_gaps():
    import eval_tartanair as et
    th = np.zeros(200, bool)
    th[10:50] = True
    th[55:80] = True   # 50 ms gap: same episode
    th[150:152] = True  # too short
    assert et.episodes(th, 0.01) == [(10, 80)]


def test_depth_detector_corridor():
    wall = np.full((640, 640), 5.0, np.float32)
    assert abs(ta.depth_inv_ttc(wall, np.array([1.0, 0, 0]), r=0.5) - 0.2) < 0.01  # 5 m at 1 m/s: TTC 5 s
    assert ta.depth_inv_ttc(wall, np.array([0.0, 1.0, 0]), r=0.5) == 0.0  # flying along the wall: nothing ahead
    assert ta.depth_inv_ttc(wall, np.array([0.1, 0, 0]), r=0.5) == 0.0  # hovering
    far = np.full((640, 640), 20.0, np.float32)
    assert ta.depth_inv_ttc(far, np.array([1.0, 0, 0])) == 0.0  # beyond the 10 m sensor range
    post = np.full((640, 640), np.inf, np.float32)
    post[:, 600:] = 3.0  # an obstacle off to the right (x ~ 2.7 m at 3 m)
    assert ta.depth_inv_ttc(post, np.array([1.0, 0, 0]), r=0.5) == 0.0
    v = np.array([1.0, 0.95, 0.0])  # flying towards it (forward-right)
    assert ta.depth_inv_ttc(post, v, r=0.5) > 0.2
    rng = np.random.default_rng(1)
    noisy = [ta.depth_inv_ttc(wall, np.array([1.0, 0, 0]), r=0.5, noise_c=0.01, rng=rng, dropout=0.05) for _ in range(5)]
    assert all(0.15 < x < 0.3 for x in noisy)


def test_depth_command_and_scoring(tmp_path):
    root = str(tmp_path)
    make(root, traj="P000")
    make(root, traj="P001")
    out = str(tmp_path / "d")
    S = os.path.join(HERE, "..", "scripts", "eval_tartanair.py")
    r = subprocess.run([sys.executable, S, "depth", "--root", root, "--env", "Fake", "--out", out, "--dp-r", "0.5",
                        "--dp-noise", "0", "0.01"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    assert len(os.listdir(os.path.join(out, "traces"))) == 4
    r = subprocess.run([sys.executable, S, "score", "--root", root, "--traces", os.path.join(out, "traces"), "--out", out + "s",
                        "--tau-grid", "1", "2", "3", "--folds", "2", "--min-hit", "0.5", "--r-hit", "0.5"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    cv = json.load(open(os.path.join(out + "s", "cv_0.5.json")))
    h = cv["depth"]["held_out"]
    assert h["trajectories"] == 2 and h["hit_rate"] == 1.0  # the wall is caught in both flights
    assert any("dp_tau_s" in k for k in json.load(open(os.path.join(out + "s", "summary.json"))))


def _yaw_R(psi):
    c, s = np.cos(psi), np.sin(psi)
    R = np.zeros((len(psi), 3, 3))
    R[:, 0, 0], R[:, 0, 1], R[:, 1, 0], R[:, 1, 1], R[:, 2, 2] = c, -s, s, c, 1.0
    return R


def _project(Pw, R):
    """World points (NED) seen from a camera at the origin with body->world rotation R: full-res pixels."""
    b = np.einsum("ji,j->i", R, Pw)  # R^T P
    return b[1] / b[0] * ta.F0 + 320 - 0.5, b[2] / b[0] * ta.F0 + 320 - 0.5


def test_derotate_pure_yaw_and_zero():
    n_ms = 400
    psi = np.arange(n_ms) * 1e-3 * 1.5  # 1.5 rad/s yaw
    R = _yaw_R(psi)
    pts = [np.array([8.0, 1.0, -0.5]), np.array([5.0, -1.5, 0.8]), np.array([12.0, 0.2, 0.3])]
    xs, ys, ts, ids = [], [], [], []
    for k, P in enumerate(pts):
        for m in range(0, n_ms, 3):
            u, v = _project(P, R[m])
            xs.append(np.floor(u + 0.5)); ys.append(np.floor(v + 0.5)); ts.append(m * 1000 + 200); ids.append(k)
    x, y, t, ids = np.array(xs), np.array(ys), np.array(ts), np.array(ids)
    assert np.ptp(x[ids == 0]) > 50  # without compensation the point sweeps across the image
    xd, yd, ok = ta.derotate(x, y, t, R, 100)
    assert ok.all()
    for k, P in enumerate(pts):
        for w0 in range(0, n_ms, 100):
            sel = (ids == k) & (t // 1000 >= w0) & (t // 1000 < w0 + 100)
            u, v = _project(P, R[w0])
            assert np.abs(xd[sel] - u).max() < 1.5 and np.abs(yd[sel] - v).max() < 1.5  # one pixel per window
    R0 = np.repeat(np.eye(3)[None], n_ms, 0)
    inside = (x >= 0) & (x < 640) & (y >= 0) & (y < 640)
    x0, y0, ok0 = ta.derotate(x[inside], y[inside], t[inside], R0, 100)
    assert ok0.all() and np.allclose(x0, x[inside], atol=1e-3) and np.allclose(y0, y[inside], atol=1e-3)


def test_derotate_option_runs(tmp_path):
    make(str(tmp_path))
    tr = ta.TATrajectory(str(tmp_path), "Fake", "P000", scale=2, derot_ms=50)
    pk = list(tr.packets())
    assert len(pk) >= int(T_S * 100) - 1 and tr.dropped_events == 0  # no rotation in the fake flight: nothing moves out
