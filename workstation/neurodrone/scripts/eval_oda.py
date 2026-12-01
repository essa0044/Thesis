#!/usr/bin/env python3
"""Looming detectors on the TU Delft ODA drone flights (see oda.py for the data and the labels).

    python scripts/eval_oda.py run --oda ..\\data\\oda --out ..\\results\\oda\\run_x --impl spiking --tuned s.json --workers 12
    python scripts/eval_oda.py cv  --runs "..\\results\\oda\\spiking\\*\\run.json" --param sp_beta sp_theta0 --out ..\\results\\oda\\cv_spiking

Per trial and detector setting:
  threat    the trial has >= 0.25 s on a collision course with a pole (oda.labels)
  hit       the alarm is on at some packet while on course (or up to 0.3 s after: reaction time);
            first_alarm_ttc_s = TTC then
  false     alarm onsets while CLEAR (pole behind, or passing > 1.0 m away, or hovering);
            false_per_min over the clear flight time; ambiguous moments are not scored.
  turning   the same false-onset count split by the gyro rate (> 0.5 rad/s = turning)
"""
import _path  # noqa: F401
import argparse
import glob
import json
import os
import sys
import time
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oda  # noqa: E402
from eval_events import PREFIX, configs, onsets, run_seq, variants  # noqa: E402

THREAT_MIN_S = 0.25
REACT_S = 0.3
TURN_RADS = 0.3  # smoothed turn rate (rad/s) above which a moment counts as turning (oda.ODATrial.turn_rate)


def score_trial(tr, r):
    t = r["t_us"]
    L = tr.at(t)
    alarm = np.asarray(r["alarm"], bool)
    on_course = L["state"] == 1
    dt = float(np.median(np.diff(t))) * 1e-6 if len(t) > 1 else 0.01
    threat_s = float(on_course.sum() * dt)
    # window: on course, extended by the reaction time after each on-course stretch
    k = int(round(REACT_S / max(dt, 1e-3)))
    win = on_course.copy()
    if k and win.any():
        idx = np.flatnonzero(on_course)
        for i in idx:
            win[i:i + k + 1] = True
    hit_idx = np.flatnonzero(win & alarm)
    first_ttc = None
    if hit_idx.size:
        j = hit_idx[0]
        jj = j if np.isfinite(L["ttc"][j]) else (np.flatnonzero(on_course & (np.arange(len(t)) <= j))[-1:] if on_course[:j + 1].any() else [j])
        jj = int(np.atleast_1d(jj)[0])
        first_ttc = float(L["ttc"][jj]) if np.isfinite(L["ttc"][jj]) else None
    on = onsets(alarm)
    clear = L["state"] == 0
    false_on = [i for i in on if clear[i]]
    turning = L["gyro"] > TURN_RADS
    clear_min = float(clear.sum() * dt / 60)
    turn_min = float((clear & turning).sum() * dt / 60)
    alarm_clear = int((alarm & clear).sum())
    wall = L["state"] == 2  # heading for the arena's net/wall (only with --arena): neither threat nor clear
    wall_extra = dict(wall_packets=int(wall.sum()), alarm_wall_packets=int((alarm & wall).sum()),
                      wall_onsets=int(sum(1 for i in on if wall[i])), wall_minutes=float(wall.sum() * dt / 60))
    return dict(**wall_extra, threat=threat_s >= THREAT_MIN_S, threat_s=threat_s, clear_packets=int(clear.sum()), alarm_clear_packets=alarm_clear, hit=bool(hit_idx.size) if threat_s >= THREAT_MIN_S else None,
                first_alarm_ttc_s=first_ttc, onsets_total=int(len(on)), false_onsets=len(false_on), clear_minutes=clear_min,
                false_onsets_turning=int(sum(turning[i] for i in false_on)), turning_minutes=turn_min,
                min_dist_m=float(np.min(L["dist"])) if len(L["dist"]) else None,
                proc_ms_mean=float(np.mean(r["proc_ms"])) if len(r["proc_ms"]) else None,
                proc_ms_p95=float(np.percentile(r["proc_ms"], 95)) if len(r["proc_ms"]) else None,
                events=int(tr.n), ev_rate_k_s=float(tr.n / max(1e-6, (tr.d["t_ns"][-1] - tr.d["t_ns"][0]) * 1e-9) / 1e3) if tr.n else 0.0)


def trial_list(root):
    ov = oda.read_overview(os.path.join(root, "trial_overview.csv"))
    out = []
    for sid, info in sorted(ov.items()):
        bag = os.path.join(root, str(sid), f"{sid}.bag")
        if os.path.exists(bag) and info["poles"]:
            out.append((sid, bag, info))
    return out


SETTING = ("sp_", "hy_", "cl_", "sn_", "dp_")


def hold(alarm, n):
    """Keep the alarm on for n more packets after it was last on (removes on/off flicker)."""
    a = np.asarray(alarm, bool)
    if n <= 0 or not a.any():
        return a
    idx = np.flatnonzero(a)
    out = np.zeros_like(a)
    for i in idx:
        out[i:i + n + 1] = True
    return out


def post_variants(tr, r, extra, a):
    """Post-processing of a detector's alarm, scored as extra settings (the detector is not re-run):
    hold_ms = minimum on-time after a spike of alarm; gyro_gate = alarm ignored while the gyro rate is above
    this (rad/s): the cheapest use of the IMU against rotation-induced false alarms."""
    holds = getattr(a, "hold_ms", None) or [0]
    gates = getattr(a, "gyro_gate", None) or [0]
    if holds == [0] and gates == [0]:
        yield r, extra
        return
    t = np.asarray(r["t_us"])
    dt_ms = float(np.median(np.diff(t))) / 1000 if len(t) > 1 else 10.0
    gyro = tr.at(t)["gyro"] if any(gates) else None
    for h in holds:
        al = hold(r["alarm"], int(round(h / dt_ms)))
        for g in gates:
            alg = al & ~(gyro > g) if g else al
            yield dict(r, alarm=alg), dict(extra, hold_ms=h, gyro_gate=g)


def eval_one(job):
    """One trial, every detector setting in the grid (the bag is read once)."""
    a, grid, sid, bag, info = job
    try:
        tr = oda.ODATrial(bag, sid, info["poles"], info["lux"], arena=a.arena_box)
    except Exception as e:  # noqa: BLE001  a corrupted bag must not stop the run
        return [dict(sid=sid, skipped=repr(e)[:300])]
    if tr.lab is None or tr.n < 1000:
        return [dict(sid=sid, skipped="no pose / too few events")]
    far = float(np.mean(np.abs(np.asarray(tr.d["pos"])[:, [0, 2]]).max(axis=1) > 20)) if len(tr.d["pos"]) else 1.0
    if far > 0.05:  # the Cyber Zoo is ~10 x 10 m: a track that far out is broken, its labels would be meaningless
        return [dict(sid=sid, skipped=f"broken OptiTrack track ({far:.0%} of samples beyond 20 m)")]
    rows = []
    for gi, overrides in enumerate(grid):
        # a detector whose settings are not in this grid entry only needs to run once
        impls = [m for m in a.impl if gi == 0 or any(k.startswith(PREFIX[m]) for k in (overrides or {}))]
        if not impls:
            continue
        try:
            r = run_seq(tr, tr.W, tr.H, configs(impls, None, overrides or None), None)
        except Exception as e:  # noqa: BLE001
            rows.append(dict(sid=sid, skipped=repr(e)[:300], setting=overrides))
            continue
        for impl in impls:
            mine = {k: v for k, v in (overrides or {}).items() if k.startswith((PREFIX[impl], "sn_"))}
            for rv0, extra0 in variants(impl, r[impl], a):
              for rv, extra in post_variants(tr, rv0, extra0, a):
                s = score_trial(tr, rv)
                s.update(sid=sid, impl=impl, lux=info["lux"], n_poles=len(info["poles"]), stats=r[impl]["stats"],
                         events_dropped=tr.dropped_events, pos_in_mm=tr.pos_in_mm,
                         **mine, **extra)
                rows.append(s)
    return rows


def load_grid(a):
    """--grid: a JSON list of setting dicts (or {name: dict}); --tuned: one tuned-settings file."""
    if a.grid:
        g = json.load(open(a.grid))
        return list(g.values()) if isinstance(g, dict) else g
    if a.tuned:
        ov = {}
        for _, d in json.load(open(a.tuned)).items():
            ov.update({k: v for k, v in d.items() if k.startswith(SETTING)})
        return [ov]
    return [{}]


def cmd_run(a):
    os.makedirs(a.out, exist_ok=True)
    grid = load_grid(a)
    trials = trial_list(a.oda)
    if a.limit:
        trials = trials[: a.limit]
    jobs = [(a, grid, sid, bag, info) for sid, bag, info in trials]
    t0 = time.time()
    print(f"{len(jobs)} trials x {len(grid)} settings, impl {a.impl}", flush=True)
    rows = []
    if a.workers > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(a.workers, maxtasksperchild=50) as pool:
            for i, part in enumerate(pool.imap_unordered(eval_one, jobs, chunksize=1)):
                rows += part
                if (i + 1) % 100 == 0:
                    print(f"  {i + 1}/{len(jobs)} trials, {time.time() - t0:.0f} s", flush=True)
    else:
        for j in jobs:
            rows += eval_one(j)
    rows.sort(key=lambda r: (r["sid"], r.get("impl", "")))
    json.dump(rows, open(os.path.join(a.out, "run.json"), "w"), indent=0, default=float)
    sk = [r for r in rows if "skipped" in r]
    print(f"done in {time.time() - t0:.0f} s; {len(rows) - len(sk)} rows, {len(sk)} skipped", flush=True)
    for r in sk[:10]:
        print("  skipped", r["sid"], r["skipped"][:120], flush=True)
    keys = sorted({k for r in rows for k in r if k.startswith(SETTING) or k in ("hold_ms", "gyro_gate")})
    summ = summarise(rows, keys)
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    for k, s in summ.items():
        print(k, json.dumps(s), flush=True)


def summarise(rows, key=None):
    out = {}
    for r in rows:
        if "skipped" in r:
            continue
        k = (r["impl"],) + tuple(tuple(v) if isinstance(v, list) else v for v in (r.get(p) for p in (key or [])))
        out.setdefault(k, []).append(r)
    res = {}
    for k, rs in out.items():
        thr = [r for r in rs if r["threat"]]
        hits = sum(r["hit"] for r in thr)
        cm = sum(r["clear_minutes"] for r in rs)
        tm = sum(r["turning_minutes"] for r in rs)
        fo = sum(r["false_onsets"] for r in rs)
        ft = sum(r["false_onsets_turning"] for r in rs)
        ttc = [r["first_alarm_ttc_s"] for r in thr if r["hit"] and r["first_alarm_ttc_s"] is not None]
        label = " ".join([k[0]] + [f"{p}={v}" for p, v in zip(key or [], k[1:]) if v is not None])
        res[label] = dict(trials=len(rs), threats=len(thr), hits=hits, hit_rate=hits / len(thr) if thr else None,
                                          median_first_alarm_ttc_s=float(np.median(ttc)) if ttc else None,
                                          false_per_min=fo / cm if cm else None,
                                          false_per_min_turning=ft / tm if tm else None,
                                          false_per_min_straight=(fo - ft) / (cm - tm) if cm - tm > 0 else None,
                                          # second view of false alarms, not inflated by a flickering alarm:
                                          # share of the clear flight time with the alarm on
                                          alarm_on_share_clear=(sum(r.get("alarm_clear_packets", 0) for r in rs) /
                                                                max(1, sum(r.get("clear_packets", 0) for r in rs))),
                                          # with --arena: time heading for the net/wall, and the alarm then
                                          wall_minutes=sum(r.get("wall_minutes", 0) for r in rs),
                                          alarm_on_share_wall=(sum(r.get("alarm_wall_packets", 0) for r in rs) /
                                                               max(1, sum(r.get("wall_packets", 0) for r in rs))),
                                          # the definition without walls (wall time counted as clear), to compare
                                          false_per_min_walls_as_clear=((fo + sum(r.get("wall_onsets", 0) for r in rs)) /
                                                                        max(1e-9, cm + sum(r.get("wall_minutes", 0) for r in rs))))
    return res


def _pose_extent(job):
    sid, bag = job
    try:
        t, p = oda.read_pose(bag)
        d = {"pos": p}
        oda.fix_mm(d)
        _, xz, ok = oda.clean_track(t, d["pos"])
        xz = xz[ok]
        return sid, (np.percentile(xz, 0.5, axis=0).tolist(), np.percentile(xz, 99.5, axis=0).tolist()) if len(xz) else None
    except Exception:  # noqa: BLE001
        return sid, None


def cmd_bounds(a):
    """Arena rectangle on the floor plane: the area every trial flew in (0.5-99.5 % of all positions), plus
    a margin for the nets beyond the farthest point flown. Written to --out/arena.json."""
    trials = trial_list(a.oda)
    jobs = [(sid, bag) for sid, bag, _ in trials]
    if a.workers > 1:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(a.workers) as pool:
            ext = pool.map(_pose_extent, jobs, chunksize=8)
    else:
        ext = [_pose_extent(j) for j in jobs]
    ok = [e for e in ext if e[1]]
    # a trial whose positions reach > 20 m from the origin has a broken track (the Cyber Zoo is ~10 x 10 m):
    # listed, and left out of the arena estimate
    bad = [sid for sid, (l, h) in ok if max(abs(v) for v in l + h) > 20]
    if bad:
        print(f"{len(bad)} trials with positions beyond 20 m (left out): {bad[:40]}", flush=True)
    ok = [e for e in ok if e[0] not in set(bad)]
    lo = np.array([e[1][0] for e in ok])
    hi = np.array([e[1][1] for e in ok])
    box = [float(np.percentile(lo[:, 0], 0.5) - a.margin), float(np.percentile(hi[:, 0], 99.5) + a.margin),
           float(np.percentile(lo[:, 1], 0.5) - a.margin), float(np.percentile(hi[:, 1], 99.5) + a.margin)]
    os.makedirs(a.out, exist_ok=True)
    json.dump(dict(xmin=box[0], xmax=box[1], zmin=box[2], zmax=box[3], margin_m=a.margin, trials=len(lo), broken_tracks=bad),
              open(os.path.join(a.out, "arena.json"), "w"), indent=1)
    print("arena (x, z):", [round(b, 2) for b in box], "from", len(lo), "trials", flush=True)


def cmd_cv(a):
    """k-fold over trials (fixed seed): pick the setting on the other folds by rule A (hit rate >= --min-hit
    on training threat trials, then fewest false alarms per clear minute, ties -> less sensitive),
    score it on the held-out fold. The held-out scores are the result."""
    paths = sorted({p for g in a.runs for p in glob.glob(g)})
    table = {}
    for p in paths:
        for r in json.load(open(p)):
            if "skipped" in r or r.get("impl") != a.impl:
                continue
            key = tuple(tuple(v) if isinstance(v, list) else v for v in (r.get(q) for q in a.param))
            table.setdefault(key, {})[r["sid"]] = r
    if not table:
        print(f"no {a.impl} rows in {paths}", flush=True)
        return
    sids = sorted(set.intersection(*[set(v) for v in table.values()]))
    rng = np.random.default_rng(0)
    fold = dict(zip(sids, rng.permutation(len(sids)) % a.folds))
    sign = 1 if a.less_sensitive == "higher" else -1

    def stats(key, ids):
        rs = [table[key][s] for s in ids]
        thr = [r for r in rs if r["threat"]]
        hr = sum(r["hit"] for r in thr) / len(thr) if thr else 0.0
        cm = sum(r["clear_minutes"] for r in rs)
        return hr, (sum(r["false_onsets"] for r in rs) / cm if cm else 0.0)

    held = []
    chosen = Counter()
    for f in range(a.folds):
        train = [s for s in sids if fold[s] != f]
        test = [s for s in sids if fold[s] == f]
        cands = [(k, *stats(k, train)) for k in table]
        ok = [c for c in cands if c[1] >= a.min_hit]
        pick = (sorted(ok, key=lambda c: (c[2], -sign * c[0][0]))[0] if ok else
                sorted(cands, key=lambda c: (-c[1], c[2], -sign * c[0][0]))[0])[0]
        chosen[str(pick)] += 1
        held += [table[pick][s] for s in test]
    res = dict(impl=a.impl, param=a.param, folds=a.folds, trials=len(sids), min_hit=a.min_hit,
               settings_tested=[list(k) for k in sorted(table)], chosen=dict(chosen),
               held_out=summarise(held)[a.impl])
    for cond, fn in (("dim light", lambda r: r["lux"] is not None and r["lux"] < 10),
                     ("full light", lambda r: r["lux"] is not None and r["lux"] >= 10),
                     ("one pole", lambda r: r["n_poles"] == 1), ("two poles", lambda r: r["n_poles"] == 2)):
        sub = [r for r in held if fn(r)]
        if sub:
            res.setdefault("by_condition", {})[cond] = summarise(sub)[a.impl]
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "cv.json"), "w"), indent=1)
    print(json.dumps(res["held_out"]), json.dumps(res["chosen"]), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "cv", "bounds"])
    ap.add_argument("--oda", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--impl", nargs="+", default=["spiking"], choices=["spiking", "hybrid", "classical"])
    ap.add_argument("--tuned", default=None)
    ap.add_argument("--grid", default=None, help="JSON list of setting dicts, all run on every trial")
    ap.add_argument("--arena", default=None, help="arena.json from `bounds`: heading for the net/wall is not 'clear'")
    ap.add_argument("--margin", type=float, default=0.5, help="bounds: metres added beyond the area flown")
    ap.add_argument("--hold-ms", type=float, nargs="+", default=None, help="also score with the alarm held on this long")
    ap.add_argument("--gyro-gate", type=float, nargs="+", default=None, help="also score with the alarm off above this gyro rate (rad/s); 0 = no gate")
    ap.add_argument("--tau-grid", type=float, nargs="+", default=None)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--runs", nargs="+", default=[])
    ap.add_argument("--param", nargs="+", default=["sp_beta"])
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--min-hit", type=float, default=0.85)
    ap.add_argument("--less-sensitive", choices=["higher", "lower"], default="higher")
    a = ap.parse_args()
    a.arena_box = None
    if getattr(a, "arena", None):
        b = json.load(open(a.arena))
        a.arena_box = (b["xmin"], b["xmax"], b["zmin"], b["zmax"])
    if a.cmd == "bounds":
        cmd_bounds(a)
    elif a.cmd == "run":
        cmd_run(a)
    else:
        a.impl = a.impl[0]
        cmd_cv(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
