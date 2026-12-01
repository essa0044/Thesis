"""eval_events.py on small synthetic files in the EvTTC and MVSEC HDF5 layouts: loading, packet
cutting, ground-truth time alignment, scoring and the CLI. Logic checks only."""
import json
import os
import subprocess
import sys

import numpy as np
import pytest

h5py = pytest.importorskip("h5py")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import eval_events as E  # noqa: E402
from neurodrone.closedloop import open_loop_trial  # noqa: E402
from neurodrone.config import SNNConfig  # noqa: E402
from neurodrone.sim import Box  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "scripts", "eval_events.py")


def sim_events(speed=1.5, dur=6.0):
    frames = []
    open_loop_trial([Box(x=12, y=0, w=3, h=3)], SNNConfig(), speed=speed, dur=dur, record=frames)
    x = np.concatenate([f.x for f in frames]); y = np.concatenate([f.y for f in frames])
    t = np.concatenate([f.t_us for f in frames]); p = np.concatenate([f.p for f in frames])
    o = np.argsort(t, kind="stable")
    return x[o], y[o], t[o], p[o]


def write_evttc(d, name, base=1_700_000_000.0, speed=1.5, dur=6.0):
    os.makedirs(d, exist_ok=True)
    x, y, t, p = sim_events(speed, dur)  # 128x96 camera -> scale up 3x into a 1280x720 frame
    with h5py.File(os.path.join(d, name + ".hdf5"), "w") as f:
        g = f.create_group("prophesee/event_cam_left")
        g["x"] = ((x.astype(np.int32) + 149) * 3).astype(np.uint16)  # centred, so the image centre stays the FOE
        g["y"] = ((y.astype(np.int32) + 72) * 3).astype(np.uint16)
        g["t"] = t.astype(np.int64)
        g["p"] = p.astype(np.int8)
        c = g.create_group("calib")
        c["resolution"] = np.array([1280, 720])
        c["intrinsics"] = np.array([300.0, 300.0, 192.0, 144.0])
        f["base_timestamp/time"] = np.array([base])
        nts = np.arange(-0.5e6, dur * 1e6, 1e4)  # GNSS/INS at 100 Hz on the event clock
        n = f.create_group("integratedNavigation/data")
        n["ts"] = nts.astype(np.int64)
        vel = np.zeros((len(nts), 3))
        vel[:, 1] = np.where(nts < 1e6, 0.0, speed)  # standing still for the first second
        n["velocity"] = vel
        i = f.create_group("livox/imu")
        i["ts"] = nts.astype(np.int64)
        i["angular_vel"] = np.zeros((len(nts), 3))
    ts = np.arange(0, dur, 0.05)
    dist = 12.0 - speed * ts
    with open(os.path.join(d, "gt_ttc.csv"), "w") as f:  # the published layout: tab-separated, no header
        for i, (tt, dd) in enumerate(zip(ts, dist)):
            f.write(f"{i}\t{base + tt:.6f}\t{dd:.6f}\t{speed:.6f}\t{dd / speed:.6f}\n")


def test_evttc_loader_packets_and_time_alignment(tmp_path):
    d = tmp_path / "evttc" / "CCRs-1-low-100%"
    write_evttc(str(d), "CCRs-1-low-100%")
    s = E.EvTTC(str(d), "CCRs-1-low-100%", scale=3)
    assert (s.W, s.H) == (426, 240) and s.gt_offset == pytest.approx(1_700_000_000.0)
    n = sum(p.n for p in s.packets(chunk=50_000))  # small chunks: exercises the carry-over between chunks
    assert n == s.n
    assert s.ttc_at(np.array([2_000_000]))[0] == pytest.approx((12 - 3.0) / 1.5, abs=0.05)


def test_run_scores_both_detectors_on_an_approach(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%")
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, SCRIPT, "run", "--data", str(root), "--out", str(out), "--skip-mvsec",
                        "--far-ttc", "8"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.load(open(out / "run.json"))
    assert {x["impl"] for x in res} == {"spiking", "hybrid"}
    for x in res:
        assert x["split"] == "train" and x["onsets_total"] >= 1
        assert x["first_alarm_ttc_s"] is not None and 0 < x["first_alarm_ttc_s"] <= 8


def test_inspect_writes_a_layout_report(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-side-low"), "CCRs-side-low")
    r = subprocess.run([sys.executable, SCRIPT, "inspect", "--data", str(root), "--out", str(tmp_path / "o")],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    txt = open(tmp_path / "o" / "inspect.txt").read()
    assert "prophesee/event_cam_left/t" in txt and "gt_ttc.csv" in txt


def test_mvsec_loader_and_ttc_from_depth_and_pose(tmp_path):
    md = tmp_path / "mvsec"
    md.mkdir()
    x, y, t, p = sim_events(dur=2.0)
    ev = np.stack([x.astype(float) * 2, y.astype(float) * 2, t / 1e6 + 1000.0, np.where(p > 0, 1.0, -1.0)], axis=1)
    with h5py.File(md / "indoor_flying1_data.hdf5", "w") as f:
        f["davis/left/events"] = ev
    K = 40
    ts = 1000.0 + np.arange(K) * 0.05
    with h5py.File(md / "indoor_flying1_gt.hdf5", "w") as f:
        depth = np.full((K, 260, 346), 5.0)
        depth -= (np.arange(K) * 0.05 * 1.0)[:, None, None]  # approaching a wall at 1 m/s
        f["davis/left/depth_image_rect"] = depth
        f["davis/left/depth_image_rect_ts"] = ts
        pose = np.tile(np.eye(4), (K, 1, 1))
        pose[:, 2, 3] = np.arange(K) * 0.05  # moving along +z (the optical axis) at 1 m/s
        f["davis/left/pose"] = pose
        f["davis/left/pose_ts"] = ts
    s = E.MVSEC(str(md), "indoor_flying1")
    assert sum(pk.n for pk in s.packets(chunk=20_000)) == s.n
    tt, ttc = s.ttc_series()
    assert ttc[0] == pytest.approx(5.0, rel=0.05)


def test_selection_rule_prefers_no_early_alarms_then_earliest_warning():
    R = lambda fa1, e1, fa2, e2: [dict(seq="a", first_alarm_ttc_s=fa1, early_alarm_onsets=e1, onsets_total=1),
                                  dict(seq="b", first_alarm_ttc_s=fa2, early_alarm_onsets=e2, onsets_total=1)]
    rows = [dict(impl="spiking", sp_theta0=6, sp_beta=0.1, results=R(5.0, 2, 5.0, 0)),   # earliest, but early alarms
            dict(impl="spiking", sp_theta0=12, sp_beta=0.1, results=R(3.0, 0, 2.5, 0)),  # qualifies, worst 2.5
            dict(impl="spiking", sp_theta0=24, sp_beta=0.1, results=R(2.0, 0, 2.0, 0)),  # qualifies, later
            dict(impl="spiking", sp_theta0=48, sp_beta=0.1, results=R(None, 0, 1.0, 0)),  # misses one approach
            dict(impl="hybrid", hy_theta=4, results=R(4.0, 1, 4.0, 1)),
            dict(impl="hybrid", hy_theta=8, results=R(3.0, 1, 3.0, 0))]
    c = E.choose(rows)
    assert c["spiking"] == {"sp_theta0": 12, "sp_beta": 0.1, "qualified": True}
    assert c["hybrid"]["hy_theta"] == 8 and c["hybrid"]["qualified"] is False  # fewest early onsets


def test_run_with_tuned_settings(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%")
    tuned = tmp_path / "chosen.json"
    tuned.write_text(json.dumps({"spiking": {"sp_theta0": 1e9, "sp_beta": 0.1, "qualified": True},
                                 "hybrid": {"hy_theta": 1e9, "qualified": True}}))
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, SCRIPT, "run", "--data", str(root), "--out", str(out), "--skip-mvsec",
                        "--tuned", str(tuned), "--tag", "tuned"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.load(open(out / "tuned.json"))
    assert all(x["onsets_total"] == 0 for x in res)  # impossible thresholds: the settings really were applied



def test_dedup_keeps_fewer_events_and_packets_stay_consistent(tmp_path):
    d = tmp_path / "evttc" / "CCRs-1-low-100%"
    write_evttc(str(d), "CCRs-1-low-100%")
    full = E.EvTTC(str(d), "CCRs-1-low-100%", scale=3)
    red = E.EvTTC(str(d), "CCRs-1-low-100%", scale=3, dedup_us=5000)
    n_full = sum(p.n for p in full.packets(chunk=50_000))
    n_red = sum(p.n for p in red.packets(chunk=50_000))
    assert n_full == full.n and n_red == red.n_kept and 0 < n_red < n_full


def test_onset_analysis_reads_ego_motion(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%", base=0.0)
    out = tmp_path / "ev"
    r = subprocess.run([sys.executable, SCRIPT, "run", "--data", str(root), "--out", str(out), "--skip-mvsec",
                        "--save-traces", "--impl", "spiking"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    A = os.path.join(os.path.dirname(SCRIPT), "analyse_onsets.py")
    r = subprocess.run([sys.executable, A, "--data", str(root), "--traces", str(out), "--out", str(tmp_path / "o")],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.load(open(tmp_path / "o" / "onsets.json"))
    seq = res["sequences"]["."]["CCRs-1-low-100%"]
    assert seq["speed_max"] == pytest.approx(1.5) and seq["rows"]
    assert all(set(x) >= {"phase", "speed_ms", "rot_rads"} for x in seq["rows"])


def test_cross_validated_beta_choice(tmp_path):
    C = os.path.join(os.path.dirname(SCRIPT), "select_beta_cv.py")
    seqs = {"c1": "collision course", "c2": "collision course", "c3": "collision course", "nm": "near miss (target in next lane)"}
    def rows(beta, hits, early):
        return [dict(dataset="EvTTC", impl="spiking", seq=s, category=c, sp_beta=beta,
                     first_alarm_ttc_s=4.0 if s in hits else None, early_alarm_onsets=early.get(s, 0),
                     onsets_total=(1 if s in hits else 0) + early.get(s, 0)) for s, c in seqs.items()]
    # beta 0.1: catches everything, many early onsets; 0.2: catches everything, fewer; 0.3: misses c3
    json.dump(rows(0.1, {"c1", "c2", "c3"}, {"c1": 5, "nm": 2}), open(tmp_path / "curve_b0.1.json", "w"))
    json.dump(rows(0.2, {"c1", "c2", "c3"}, {"c1": 1, "nm": 1}), open(tmp_path / "curve_b0.2.json", "w"))
    json.dump(rows(0.3, {"c1", "c2"}, {}), open(tmp_path / "curve_b0.3.json", "w"))
    r = subprocess.run([sys.executable, C, "--runs", str(tmp_path / "curve_b*.json"), "--min-hit", "0.9",
                        "--out", str(tmp_path / "cv")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.load(open(tmp_path / "cv" / "cv.json"))
    by = {f["held_out"]: f for f in res["folds"]}
    assert by["c1"]["beta"] == 0.2           # trained on c2, c3, nm: 0.3 misses c3, 0.2 has fewer early onsets than 0.1
    assert by["c3"]["beta"] == 0.3 and not by["c3"]["hit"]  # c3 held out: 0.3 looks perfect on the rest, then misses it
    assert res["held_out"]["collision_hits"] == "2/3"


def test_run_classical_baseline_reports_its_ttc_estimate(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%", base=0.0)
    out = tmp_path / "out"
    tuned = tmp_path / "t.json"
    tuned.write_text(json.dumps({"classical": {"cl_tau_alarm_s": 4.0, "cl_min_vectors": 20}}))
    r = subprocess.run([sys.executable, SCRIPT, "run", "--data", str(root), "--out", str(out), "--skip-mvsec",
                        "--impl", "classical", "--tuned", str(tuned), "--save-traces"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.load(open(out / "run.json"))
    assert res[0]["impl"] == "classical" and res[0]["cl_tau_alarm_s"] == 4.0
    assert "ttc_est_median_rel_err" in res[0] and 0 < res[0]["ttc_est_coverage"] <= 1


def test_tau_grid_rederives_the_classical_alarm_exactly(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%", base=0.0)
    tuned = tmp_path / "t.json"
    tuned.write_text(json.dumps({"classical": {"cl_tau_alarm_s": 4.0, "cl_min_vectors": 20}}))
    base = [sys.executable, SCRIPT, "run", "--data", str(root), "--skip-mvsec", "--impl", "classical", "--tuned", str(tuned)]
    assert subprocess.run(base + ["--out", str(tmp_path / "a")], capture_output=True, timeout=600).returncode == 0
    r = subprocess.run(base + ["--out", str(tmp_path / "b"), "--tau-grid", "2", "4", "8"], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    one = json.load(open(tmp_path / "a" / "run.json"))[0]
    grid = {x["cl_tau_alarm_s"]: x for x in json.load(open(tmp_path / "b" / "run.json"))}
    assert set(grid) == {2.0, 4.0, 8.0}
    for k in ("first_alarm_ttc_s", "early_alarm_onsets", "onsets_total"):
        assert grid[4.0][k] == one[k]  # same as running the detector with that threshold
    assert grid[8.0]["onsets_total"] >= 1


def test_all_sequences_in_parallel_give_the_same_rows(tmp_path):
    root = tmp_path / "data"
    write_evttc(str(root / "evttc" / "CCRs-1-low-100%"), "CCRs-1-low-100%")
    write_evttc(str(root / "evttc" / "CPNAO-high"), "CPNAO-high", speed=2.0)  # not one of the 12 first sequences
    base = [sys.executable, SCRIPT, "run", "--data", str(root), "--skip-mvsec", "--impl", "spiking", "--seqs", "all"]
    r1 = subprocess.run(base + ["--out", str(tmp_path / "one")], capture_output=True, text=True, timeout=600)
    r2 = subprocess.run(base + ["--out", str(tmp_path / "two"), "--workers", "2"], capture_output=True, text=True, timeout=600)
    assert r1.returncode == 0 and r2.returncode == 0, r1.stderr + r2.stderr
    one = json.load(open(tmp_path / "one" / "run.json"))
    two = json.load(open(tmp_path / "two" / "run.json"))
    assert [x["seq"] for x in one] == ["CCRs-1-low-100%", "CPNAO-high"] == [x["seq"] for x in two]
    assert one[1]["category"] == "pedestrian dummy"
    for x, y in zip(one, two):
        for k in ("first_alarm_ttc_s", "early_alarm_onsets", "onsets_total"):
            assert x[k] == y[k]
    core = subprocess.run([sys.executable, SCRIPT, "run", "--data", str(root), "--skip-mvsec", "--impl", "spiking",
                           "--out", str(tmp_path / "core")], capture_output=True, text=True, timeout=600)
    assert core.returncode == 0 and [x["seq"] for x in json.load(open(tmp_path / "core" / "run.json"))] == ["CCRs-1-low-100%"]


def test_rule_b_also_counts_pedestrians(tmp_path):
    C = os.path.join(os.path.dirname(SCRIPT), "select_beta_cv.py")
    seqs = {"c1": "collision course", "c2": "collision course", "p1": "pedestrian dummy", "p2": "pedestrian dummy"}
    def rows(beta, hits, early):
        return [dict(dataset="EvTTC", impl="spiking", seq=s, category=c, sp_beta=beta,
                     first_alarm_ttc_s=4.0 if s in hits else None, early_alarm_onsets=early.get(s, 0),
                     onsets_total=(1 if s in hits else 0) + early.get(s, 0)) for s, c in seqs.items()]
    # beta 0.2 catches the cars only (fewer early onsets); 0.1 catches cars and pedestrians
    json.dump(rows(0.1, {"c1", "c2", "p1", "p2"}, {"c1": 3}), open(tmp_path / "curve_b0.1.json", "w"))
    json.dump(rows(0.2, {"c1", "c2"}, {}), open(tmp_path / "curve_b0.2.json", "w"))
    base = [sys.executable, C, "--runs", str(tmp_path / "curve_b*.json"), "--min-hit", "0.9"]
    assert subprocess.run(base + ["--out", str(tmp_path / "a")], capture_output=True, timeout=120).returncode == 0
    r = subprocess.run(base + ["--out", str(tmp_path / "b"), "--hit-categories", "collision course", "pedestrian dummy"],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    a = json.load(open(tmp_path / "a" / "cv.json")); b = json.load(open(tmp_path / "b" / "cv.json"))
    assert a["held_out"]["pedestrian_hits"] == "0/2" and set(a["beta_chosen_counts"]) == {"0.2"}
    assert b["held_out"]["pedestrian_hits"] == "2/2" and b["held_out"]["collision_hits"] == "2/2"


def test_top_level_settings_and_polarity_merge():
    import eval_events as ee
    c = ee.configs(["spiking", "classical"], None, {"sn_deltas_px": [4], "sn_merge_polarity": True, "sp_beta": 0.3})
    assert c["spiking"].deltas_px == (4,) and c["spiking"].merge_polarity and c["spiking"].spiking.beta == 0.3
    assert c["classical"].deltas_px == (4,) and c["classical"].spiking.beta != 0.3

    class Src:
        def __init__(self, p):
            self.p = p

        def packets(self):
            from neurodrone.types import EventPacket
            rng = np.random.default_rng(1)
            for k in range(30):
                n = 400
                yield EventPacket(x=rng.integers(0, 64, n), y=rng.integers(0, 48, n),
                                  t_us=np.sort(rng.integers(k * 10_000, (k + 1) * 10_000, n)).astype(np.int64),
                                  p=np.full(n, self.p, np.int8), t_start_us=k * 10_000, t_end_us=(k + 1) * 10_000)

    merged = ee.run_seq(Src(1), 64, 48, ee.configs(["spiking"], None, {"sn_merge_polarity": True, "sp_theta0": 2.0}))
    as_off = ee.run_seq(Src(0), 64, 48, ee.configs(["spiking"], None, {"sp_theta0": 2.0}))
    assert np.array_equal(merged["spiking"]["frontal"], as_off["spiking"]["frontal"])
