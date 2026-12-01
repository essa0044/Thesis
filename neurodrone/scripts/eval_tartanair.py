#!/usr/bin/env python3
"""Looming detectors on TartanAir V2 trajectories (see tartanair.py for data and labels), scored like ODA.

    python scripts/eval_tartanair.py unpack --root ..\\data\\tartanair2 --env AbandonedFactory
    python scripts/eval_tartanair.py labels --root ..\\data\\tartanair2 --env AbandonedFactory --out ..\\results\\tartanair
    python scripts/eval_tartanair.py run --root ..\\data\\tartanair2 --env AbandonedFactory --out ..\\results\\tartanair\\spiking \\
        --impl spiking --grid grid.json --scale 2 --dedup-us 1000 --workers 9
    python scripts/eval_tartanair.py cv --runs "..\\results\\tartanair\\spiking\\run.json" --impl spiking --param sp_theta0 sp_beta --folds 3 --out ...

A "trial" here is one trajectory (a minute or more of flight); scoring is per trial as in eval_oda.score_trial.
"""
import _path  # noqa: F401
import argparse
import json
import os
import sys
import time
import zipfile
import zlib

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_oda as eo  # noqa: E402
import tartanair as ta  # noqa: E402
from eval_events import PREFIX, configs, run_seq, variants  # noqa: E402


def cmd_unpack(a):
    """events_lcam_front.zip -> <traj>/events_lcam_front.h5 + pose_lcam_front.txt (HDF5 cannot be read inside a zip)."""
    base = os.path.join(a.root, a.env, a.level)
    with zipfile.ZipFile(os.path.join(base, "events_lcam_front.zip")) as z:
        for info in z.infolist():
            if info.filename.endswith("/"):
                continue
            parts = info.filename.split("/")
            dst = os.path.join(base, parts[-2], parts[-1])
            if os.path.exists(dst) and os.path.getsize(dst) == info.file_size:
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(info) as s, open(dst + ".tmp", "wb") as f:
                for b in iter(lambda: s.read(8 << 20), b""):
                    f.write(b)
            os.replace(dst + ".tmp", dst)
            print("unpacked", dst, f"{info.file_size / 1e9:.1f} GB", flush=True)


def _label_one(job):
    a, traj = job
    tr = ta.TATrajectory(a.root, a.env, traj, a.level, label_kw=label_kw(a))
    L = tr.lab
    return dict(traj=traj, frames=len(L["state"]), threat_frames=int((L["state"] == 1).sum()),
                clear_frames=int((L["state"] == 0).sum()), ambiguous_frames=int((L["state"] == -1).sum()),
                min_ttc_s=float(np.min(L["ttc"])), median_speed=float(np.median(L["speed"])),
                max_speed=float(np.max(L["speed"])), min_depth_ahead=float(np.min(L["depth_ahead"])),
                median_turn_rate=float(np.median(tr.turn_rate())), events=tr.n_all,
                duration_s=tr.t_end_ns / 1e9)


def label_kw(a):
    return dict(r_hit=a.r_hit, threat_s=a.threat_s, clear_s=a.clear_s)


def cmd_labels(a):
    trajs = ta.trajectories(a.root, a.env, a.level)
    rows = [_label_one((a, t)) for t in trajs]
    os.makedirs(a.out, exist_ok=True)
    json.dump(rows, open(os.path.join(a.out, f"labels_{a.env}.json"), "w"), indent=1)
    for r in rows:
        print(json.dumps(r), flush=True)


def eval_one(job):
    """One trajectory, a chunk of the settings grid, all detectors in ONE pass over the events (reading and
    binning ~1e8 events per trajectory is a large part of the cost)."""
    a, chunk, traj = job
    try:
        tr = ta.TATrajectory(a.root, a.env, traj, a.level, scale=a.scale, dedup_us=a.dedup_us, label_kw=label_kw(a),
                             max_s=a.max_s, derot_ms=a.derotate_ms)
    except Exception as e:  # noqa: BLE001
        return [dict(sid=f"{a.env}/{traj}", skipped=repr(e)[:300])]
    cfgs, meta = {}, {}
    for gi, overrides in chunk:
        impls = [m for m in a.impl if gi == 0 or any(k.startswith(PREFIX[m]) for k in (overrides or {}))]
        for impl in impls:
            key = f"{impl}#{gi}"
            cfgs[key] = configs([impl], None, overrides or None)[impl]
            meta[key] = (impl, {k: v for k, v in (overrides or {}).items() if k.startswith((PREFIX[impl], "sn_"))})
    if not cfgs:
        return []
    t0 = time.time()
    r = run_seq(tr, tr.W, tr.H, cfgs, None)
    wall = time.time() - t0
    if a.save_traces:  # per-packet alarms, so the scoring (labels, episodes, hold) can be redone without re-running
        td = os.path.join(a.out, "traces")
        os.makedirs(td, exist_ok=True)
        for key, (impl, mine) in meta.items():
            rr = r[key]
            extra = {"inv_ttc": np.asarray(rr["inv_ttc"], np.float32)} if "inv_ttc" in rr else {}
            np.savez_compressed(os.path.join(td, f"{a.env}__{traj}__{key.replace('#', '_')}.npz"), t_us=np.asarray(rr["t_us"]),
                                alarm=np.asarray(rr["alarm"], bool), proc_ms=np.asarray(rr["proc_ms"], np.float32),
                                meta=json.dumps(dict(env=a.env, traj=traj, impl=impl, setting=mine, scale=a.scale,
                                                     dedup_us=a.dedup_us, events_kept=tr.n, wall_s=wall,
                                                     derotate_ms=a.derotate_ms)), **extra)
    rows = []
    for key, (impl, mine) in meta.items():
        for rv0, extra0 in variants(impl, r[key], a):
            for rv, extra in eo.post_variants(tr, rv0, extra0, a):
                s = eo.score_trial(tr, rv)
                s.update(sid=tr.sid, impl=impl, lux=None, n_poles=0, stats=r[key]["stats"], scale=a.scale,
                         dedup_us=a.dedup_us, wall_s=wall, n_detectors=len(cfgs), **mine, **extra)
                rows.append(s)
    print(f"  {tr.sid}: {len(cfgs)} detectors, {tr.lab['t_us'][-1] / 1e6:.0f} s of flight, {tr.n / 1e6:.0f} M events kept, "
          f"{wall:.0f} s", flush=True)
    return rows


REACT_S = 0.3


def episodes(threat, dt_s, merge_s=0.5, min_s=0.2):
    """[start, end) index pairs of threat stretches; gaps shorter than merge_s are bridged."""
    idx = np.flatnonzero(np.diff(np.concatenate([[0], threat.astype(np.int8), [0]])))
    runs = [[idx[i], idx[i + 1]] for i in range(0, len(idx), 2)]
    out = []
    for r in runs:
        if out and (r[0] - out[-1][1]) * dt_s < merge_s:
            out[-1][1] = r[1]
        else:
            out.append(r)
    return [(s, e) for s, e in out if (e - s) * dt_s >= min_s]


def score_episodes(tr, t_us, alarm):
    """Per trajectory: every threat episode is one event to catch (a long flight has many); false alarms and
    alarm-on time while clear, as for ODA."""
    L = tr.at(t_us)
    alarm = np.asarray(alarm, bool)
    dt = float(np.median(np.diff(t_us))) * 1e-6 if len(t_us) > 1 else 0.01
    eps = episodes(L["state"] == 1, dt)
    k = int(round(REACT_S / dt))
    hits, ttcs = 0, []
    for s0, e0 in eps:
        w = np.flatnonzero(alarm[s0:min(len(alarm), e0 + k)])
        if w.size:
            hits += 1
            j = s0 + w[0]
            ttcs.append(float(L["ttc"][j]) if j < e0 and np.isfinite(L["ttc"][j]) else 0.0)
    clear = L["state"] == 0
    on = np.flatnonzero(np.diff(np.concatenate([[0], alarm.astype(np.int8)])) == 1)
    turning = L["gyro"] > eo.TURN_RADS
    fo = [i for i in on if clear[i]]
    return dict(episodes=len(eps), episode_hits=hits, first_alarm_ttc=ttcs, clear_minutes=float(clear.sum() * dt / 60),
                false_onsets=len(fo), clear_packets=int(clear.sum()), alarm_clear_packets=int((alarm & clear).sum()),
                false_onsets_turning=int(sum(turning[i] for i in fo)), turning_minutes=float((clear & turning).sum() * dt / 60),
                threat_minutes=float((L["state"] == 1).sum() * dt / 60))


def summarise_ep(rows):
    ep = sum(r["episodes"] for r in rows)
    hit = sum(r["episode_hits"] for r in rows)
    ttc = [x for r in rows for x in r["first_alarm_ttc"]]
    cm = sum(r["clear_minutes"] for r in rows)
    tm = sum(r["turning_minutes"] for r in rows)
    fo = sum(r["false_onsets"] for r in rows)
    ft = sum(r["false_onsets_turning"] for r in rows)
    return dict(trajectories=len(rows), episodes=ep, hits=hit, hit_rate=hit / ep if ep else None,
                median_first_alarm_ttc_s=float(np.median(ttc)) if ttc else None,
                share_alarm_ttc_ge_1s=float(np.mean(np.asarray(ttc) >= 1.0)) if ttc else None,
                false_per_min=fo / cm if cm else None,
                false_per_min_turning=ft / tm if tm else None,
                false_per_min_straight=(fo - ft) / (cm - tm) if cm - tm > 0 else None,
                alarm_on_share_clear=sum(r["alarm_clear_packets"] for r in rows) / max(1, sum(r["clear_packets"] for r in rows)),
                clear_minutes=cm, threat_minutes=sum(r["threat_minutes"] for r in rows))


def cmd_score(a):
    """Score saved traces (from `run --save-traces`) against labels with the given r_hit / threat_s, with the
    alarm hold variants; then cross-validate over trajectories (choose on the other folds: episode hit rate >=
    --min-hit, then the least alarm-on time while clear; score on the held-out fold)."""
    import glob
    tdirs = a.traces if isinstance(a.traces, list) else [a.traces]  # several folders: their grids are pooled
    paths = sorted(p for t in tdirs for p in glob.glob(os.path.join(t, "*.npz")))
    by_traj = {}
    for p in paths:
        d = np.load(p, allow_pickle=False)
        m = json.loads(str(d["meta"]))
        by_traj.setdefault((m["env"], m["traj"]), []).append((m, d["t_us"], d["alarm"], d["inv_ttc"] if "inv_ttc" in d.files else None))
    rows = []
    for (env, traj), items in sorted(by_traj.items()):
        tr = ta.TATrajectory(a.root, env, traj, a.level, label_kw=label_kw(a))
        for m, t_us, alarm, inv in items:
            variants_ = [(alarm, {})]
            if m["impl"] in ("classical", "depth") and inv is not None and a.tau_grid:
                variants_ = []
                for tau in a.tau_grid:
                    b = inv >= 1.0 / tau
                    if m["impl"] == "classical":  # events: two packets in a row; depth frames (10 Hz): one is enough
                        variants_.append((b & np.concatenate([[False], b[:-1]]), {"cl_tau_alarm_s": float(tau)}))
                    else:
                        variants_.append((b, {"dp_tau_s": float(tau)}))
            for al, ex in variants_:
                for h in (a.hold_ms or [0]):
                    dtm = float(np.median(np.diff(t_us))) / 1000
                    s = score_episodes(tr, t_us, eo.hold(al, int(round(h / dtm))))
                    s.update(sid=f"{env}/{traj}", impl=m["impl"], hold_ms=h, **m["setting"], **ex)
                    rows.append(s)
        print(f"  scored {env}/{traj}", flush=True)
    os.makedirs(a.out, exist_ok=True)
    json.dump(rows, open(os.path.join(a.out, "scores.json"), "w"), default=float)
    keyf = lambda r: (r["impl"],) + tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in r.items()  # noqa: E731
                                                 if k.startswith(eo.SETTING) or k == "hold_ms"))
    groups = {}
    for r in rows:
        groups.setdefault(keyf(r), {})[r["sid"]] = r
    summ = {" ".join([k[0]] + [f"{p}={v}" for p, v in k[1:]]): summarise_ep(list(g.values())) for k, g in groups.items()}
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    # CV over trajectories, per detector
    out = {}
    for impl in sorted({k[0] for k in groups}):
        keys = [k for k in groups if k[0] == impl]
        # pooled environments can have different grids: keep the settings run on every trajectory
        all_sids = set().union(*[set(groups[k]) for k in keys])
        full = [k for k in keys if set(groups[k]) == all_sids]
        if full:
            keys = full
        else:
            most = max(len(groups[k]) for k in keys)
            keys = [k for k in keys if len(groups[k]) == most]
        sids = sorted(set.intersection(*[set(groups[k]) for k in keys]))
        rng = np.random.default_rng(0)
        fold = dict(zip(sids, rng.permutation(len(sids)) % a.folds))
        held, chosen = [], {}
        for f in range(a.folds):
            train = [s for s in sids if fold[s] != f]
            test = [s for s in sids if fold[s] == f]
            st = [(k, summarise_ep([groups[k][s] for s in train])) for k in keys]
            ok = [x for x in st if (x[1]["hit_rate"] or 0) >= a.min_hit]
            pick = (min(ok, key=lambda x: x[1]["alarm_on_share_clear"]) if ok else
                    max(st, key=lambda x: ((x[1]["hit_rate"] or 0), -x[1]["alarm_on_share_clear"])))[0]
            chosen[str(pick[1:])] = chosen.get(str(pick[1:]), 0) + 1
            held += [groups[pick][s] for s in test]
        out[impl] = dict(chosen=chosen, held_out=summarise_ep(held))
        print(impl, json.dumps(out[impl]), flush=True)
    json.dump(out, open(os.path.join(a.out, f"cv_{a.min_hit}.json"), "w"), indent=1)


def depth_one(job):
    """Classical depth-camera detector on one trajectory: every 10 Hz depth frame, every (corridor radius, noise)
    setting; traces with inv_ttc so `score` sweeps the TTC threshold (impl "depth")."""
    a, traj = job
    tr = ta.TATrajectory(a.root, a.env, traj, a.level, label_kw=label_kw(a), max_s=a.max_s)
    base = os.path.join(a.root, a.env, a.level)
    settings = [(r, c) for r in a.dp_r for c in a.dp_noise]
    inv = {s: [] for s in settings}
    t0 = time.time()
    rng = np.random.default_rng(zlib.crc32(traj.encode()))
    with zipfile.ZipFile(os.path.join(base, "depth_lcam_front.zip")) as z:
        names = sorted(n for n in z.namelist() if f"/{traj}/depth_lcam_front/" in n and n.endswith(".png"))
        nf = min(len(names), len(tr.lab["t_us"]))
        for k in range(nf):
            dep = ta.depth_from_png(z.read(names[k]))
            v = tr.v_body[min(len(tr.v_body) - 1, k * 100)]
            for r, c in settings:
                vv = v + (rng.normal(0, a.dp_vel_noise, 3) if c > 0 else 0.0)  # velocity from the flight controller
                inv[(r, c)].append(ta.depth_inv_ttc(dep, vv, r=r, noise_c=c, rng=rng, dropout=0.05 if c > 0 else 0.0))
    wall = time.time() - t0
    t_us = np.arange(nf, dtype=np.int64) * 100_000
    td = os.path.join(a.out, "traces")
    os.makedirs(td, exist_ok=True)
    for r, c in settings:
        x = np.asarray(inv[(r, c)], np.float32)
        np.savez_compressed(os.path.join(td, f"{a.env}__{traj}__depth_r{r}_n{c}.npz"), t_us=t_us, alarm=x >= 0.5,
                            proc_ms=np.zeros(nf, np.float32), inv_ttc=x,
                            meta=json.dumps(dict(env=a.env, traj=traj, impl="depth", setting={"dp_r": r, "dp_noise": c},
                                                 scale=1, dedup_us=0, events_kept=0, wall_s=wall)))
    print(f"  {a.env}/{traj}: {nf} depth frames x {len(settings)} settings, {wall:.0f} s", flush=True)
    return nf


def cmd_depth(a):
    trajs = ta.trajectories(a.root, a.env, a.level)
    t0 = time.time()
    print(f"{a.env}: {len(trajs)} trajectories, depth detector, corridor r {a.dp_r}, noise {a.dp_noise}", flush=True)
    jobs = [(a, t) for t in trajs]
    if a.workers > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(min(a.workers, len(jobs))) as pool:
            n = pool.map(depth_one, jobs, chunksize=1)
    else:
        n = [depth_one(j) for j in jobs]
    print(f"done in {time.time() - t0:.0f} s; {sum(n)} frames", flush=True)


def cmd_run(a):
    os.makedirs(a.out, exist_ok=True)
    grid = eo.load_grid(a)
    trajs = ta.trajectories(a.root, a.env, a.level)
    items = list(enumerate(grid))
    jobs = [(a, items[c:c + a.chunk], t) for t in trajs for c in range(0, len(items), a.chunk)]
    t0 = time.time()
    print(f"{a.env}: {len(trajs)} trajectories x {len(grid)} settings, impl {a.impl}, scale {a.scale}, dedup {a.dedup_us} us", flush=True)
    if a.workers > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(min(a.workers, len(jobs))) as pool:
            parts = pool.map(eval_one, jobs, chunksize=1)
    else:
        parts = [eval_one(j) for j in jobs]
    rows = [r for p in parts for r in p]
    path = os.path.join(a.out, "run.json")
    old = json.load(open(path)) if os.path.exists(path) else []
    old = [r for r in old if not r.get("sid", "").startswith(a.env + "/")]
    json.dump(old + rows, open(path, "w"), indent=0, default=float)
    print(f"done in {time.time() - t0:.0f} s; {len(rows)} rows", flush=True)
    keys = sorted({k for r in rows for k in r if k.startswith(eo.SETTING) or k in ("hold_ms", "gyro_gate")})
    summ = eo.summarise(old + rows, keys)
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    for k, s in summ.items():
        print(k, json.dumps(s), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["unpack", "labels", "run", "cv", "score", "depth"])
    ap.add_argument("--root", default=None)
    ap.add_argument("--env", default="AbandonedFactory")
    ap.add_argument("--level", default="Data_easy")
    ap.add_argument("--out", default=None)
    ap.add_argument("--impl", nargs="+", default=["spiking"], choices=["spiking", "hybrid", "classical"])
    ap.add_argument("--grid", default=None)
    ap.add_argument("--tuned", default=None)
    ap.add_argument("--tau-grid", type=float, nargs="+", default=None)
    ap.add_argument("--hold-ms", type=float, nargs="+", default=None)
    ap.add_argument("--gyro-gate", type=float, nargs="+", default=None)
    ap.add_argument("--scale", type=int, default=2, help="640x640 binned by this (2 -> 320x320)")
    ap.add_argument("--dedup-us", type=int, default=0)
    ap.add_argument("--derotate-ms", type=int, default=0, help="run: remove the camera's own rotation from the events, "
                    "reference orientation renewed every this many ms (0 = off)")
    ap.add_argument("--max-s", type=float, default=None, help="only the first seconds of each trajectory (tests)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--chunk", type=int, default=3, help="settings run together in one pass over a trajectory")
    ap.add_argument("--save-traces", action="store_true")
    ap.add_argument("--traces", nargs="+", default=None, help="score: folder(s) of saved traces (grids pooled)")
    ap.add_argument("--r-hit", type=float, default=0.3, help="on course = will pass within this of the camera (m)")
    ap.add_argument("--threat-s", type=float, default=2.0)
    ap.add_argument("--clear-s", type=float, default=4.0)
    # cv (as eval_oda)
    ap.add_argument("--runs", nargs="+", default=[])
    ap.add_argument("--param", nargs="+", default=["sp_beta"])
    ap.add_argument("--folds", type=int, default=3)
    ap.add_argument("--min-hit", type=float, default=0.85)
    ap.add_argument("--less-sensitive", choices=["higher", "lower"], default="higher")
    ap.add_argument("--dp-r", type=float, nargs="+", default=[0.3, 0.5, 0.8], help="depth: corridor radius (m)")
    ap.add_argument("--dp-noise", type=float, nargs="+", default=[0.0, 0.01], help="depth: noise sigma = c * Z^2 (0 = ideal)")
    ap.add_argument("--dp-vel-noise", type=float, default=0.1, help="depth: velocity noise (m/s) when noise > 0")
    a = ap.parse_args()
    if a.cmd == "depth":
        cmd_depth(a)
        return
    if a.cmd == "unpack":
        cmd_unpack(a)
    elif a.cmd == "labels":
        cmd_labels(a)
    elif a.cmd == "run":
        cmd_run(a)
    elif a.cmd == "score":
        cmd_score(a)
    else:
        a.impl = a.impl[0]
        eo.cmd_cv(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
