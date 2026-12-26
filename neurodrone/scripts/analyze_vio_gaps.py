#!/usr/bin/env python3
"""Tables for scripts/sim_vio_gaps.py: what a pause, a loss or a delay of the visual odometry (VIO) does to the drone.

    python scripts/analyze_vio_gaps.py results/sim_vio_gaps

Per pause (gaps.csv):
  believed_err_m  how far PX4's position had moved away from the true one when the VIO came back (the offset before the
                  pause taken off): the blind flight on the motion sensors alone
  moved_m         how far the drone really was from where the pause began, when the VIO came back
  moved_max_m     the largest distance up to 3 s after that
  later_m         the distance 8-10 s after the pause
  tilt_deg        the largest tilt from the start of the pause to 2 s after its end
  quiet_moved_m / quiet_tilt_deg   the same without a pause: over the 4 s before it
Flights in which something stopped for good (end.csv): time and mode of PX4's reaction, distance and height at the
touchdown. levels.csv: hovering with a later or slower VIO. moves.csv: turning on the spot, and a jump of the VIO's position.
stream.csv: the longest time between two poses that was NOT asked for (the computer was busy): the flights' own quality."""
import argparse
import csv
import glob
import json
import math
import os
import statistics
import sys

import numpy as np


def load(d, name):
    z = np.load(os.path.join(d, name + "_truth.npz"))
    j = json.load(open(os.path.join(d, name + ".json")))
    est = np.array(j["est"], float) if j["est"] else np.zeros((0, 7))
    return z["truth"], json.loads(str(z["events"])), est, j, z["sent"]


def at(a, t0, t1):
    return a[(a[:, 0] >= t0) & (a[:, 0] < t1)]


def tilt(w):
    return np.degrees(np.arccos(np.clip(np.cos(w[:, 7]) * np.cos(w[:, 8]), -1, 1)))


def believed_minus_true(truth, est, t0, t1):
    """Mean horizontal difference between PX4's estimate and the truth (truth interpolated to the estimate's times)."""
    e = at(est, t0, t1)
    if not len(e):
        return None
    n, x = np.interp(e[:, 0], truth[:, 0], truth[:, 1]), np.interp(e[:, 0], truth[:, 0], truth[:, 2])
    return np.array([np.mean(e[:, 1] - n), np.mean(e[:, 2] - x)])


def one_gap(truth, est, t0, T, offset):
    p0 = at(truth, t0 - 0.25, t0)[:, 1:4].mean(axis=0)
    dist = lambda w: np.hypot(w[:, 1] - p0[0], w[:, 2] - p0[1])  # noqa: E731
    te = t0 + T
    before = believed_minus_true(truth, est, t0 - 0.3, t0)
    after = believed_minus_true(truth, est, max(t0, te - 0.06), te + 0.02)
    quiet = at(truth, t0 - 4, t0)
    late = at(truth, te + 8, te + 10)
    during = at(truth, t0, te + 2)
    return dict(gap_s=T, believed_err_m=None if before is None or after is None else float(np.linalg.norm(after - before)),
                moved_m=float(dist(at(truth, te - 0.03, te + 0.03)).mean()), moved_max_m=float(dist(at(truth, t0, te + 3)).max()),
                later_m=float(dist(late).mean()) if len(late) else None, tilt_deg=float(tilt(during).max()),
                height_max_m=float(np.abs(during[:, 3] - p0[2]).max()),
                quiet_moved_m=float(np.hypot(quiet[:, 1] - quiet[0, 1], quiet[:, 2] - quiet[0, 2]).max()),
                quiet_tilt_deg=float(tilt(quiet).max()), frame_offset_m=float(np.hypot(*offset[:2])))


def gaps_of(d, name):
    truth, ev, est, j, _ = load(d, name)
    out = []
    for i, e in enumerate(ev):
        if e.get("gap"):
            end = next((x for x in ev[i:] if x.get("gap_end")), None)
            if end is None or truth[-1, 0] < end["t"] + 3:
                continue
            r = one_gap(truth, est, e["t"], end["t"] - e["t"], end["offset"])
            r.update(flight=name, kind=e["kind"], wanted_s=e["gap"], noise=j["args"]["imu_noise"], hold=j["args"]["hold"], case=j["case"])
            out.append(r)
    return out


def fail_of(args):
    """What stopped (the first series had --dies for "VIO gone, program hangs")."""
    return args.get("fail") or ("vio+program" if args.get("dies") else "vio")


def end_of(d, name):
    """Something stopped for good: the VIO, the program, or both."""
    truth, ev, est, j, _ = load(d, name)
    t0 = next((e["t"] for e in ev if ("gap" in e and e["gap"] is None) or e.get("note") == "the program stops"), None)
    if t0 is None:
        return None
    p0 = at(truth, t0 - 0.25, t0)[:, 1:4].mean(axis=0)
    ground = truth[0, 3]
    w = truth[truth[:, 0] >= t0]
    dist = np.hypot(w[:, 1] - p0[0], w[:, 2] - p0[1])
    down = np.nonzero(w[:, 3] > ground - 0.03)[0]  # d is down: on the ground again
    modes = [(t - t0, m[0]) for t, m in j["modes"] if t > t0]
    k = int(down[0]) if len(down) else None
    return dict(flight=name, fail=fail_of(j["args"]), deadman=bool(j["args"].get("deadman")),
                fence_m=float((j.get("params") or {}).get("GF_MAX_HOR_DIST", 0)), noise=j["args"]["imu_noise"],
                baro=str(j["px4_params"].get("EKF2_BARO_CTRL", int(j["args"]["baro"]))) != "0", action=str(j["px4_params"].get("COM_OBL_RC_ACT", "?")),
                noaid_s=float(j["px4_params"].get("EKF2_NOAID_TOUT", 0)) / 1e6, land_after_s=j["args"].get("land_after"),
                react_s=modes[0][0] if modes else None, reaction=" > ".join(m for _, m in modes[:3]),
                drift_at_reaction_m=float(np.interp(modes[0][0], w[:, 0] - t0, dist)) if modes else None,
                landed=k is not None, down_s=float(w[k, 0] - t0) if k is not None else None,
                drift_m=float(dist[k] if k is not None else dist.max()), touchdown_speed=float(np.abs(w[max(0, k - 12):k, 6]).max()) if k else None,
                highest_m=float(-(w[:, 3].min() - ground)), watched_s=float(w[-1, 0] - t0))


def windows_of(d, name, key):
    """Hover quality per level of the delay / rate cases: the last 15 s of each 20-s window."""
    truth, ev, est, j, sent = load(d, name)
    lv = [(e["t"], e[key]) for e in ev if key in e]
    out = []
    for i, (t, v) in enumerate(lv):
        t1 = lv[i + 1][0] if i + 1 < len(lv) else min(t + 20, truth[-1, 0])
        w = at(truth, t + 5, t1)
        if len(w) < 50:
            continue
        s = sent[(sent >= t + 5) & (sent < t1)]
        out.append(dict(flight=name, noise=j["args"]["imu_noise"], level=v, sent_hz=len(s) / max(1e-6, t1 - t - 5),
                        ev_delay=j["px4_params"].get("EKF2_EV_DELAY"),
                        spread_m=float(np.hypot(w[:, 1] - w[:, 1].mean(), w[:, 2] - w[:, 2].mean()).max()),
                        speed_rms=float(np.sqrt(np.mean(w[:, 4] ** 2 + w[:, 5] ** 2))), tilt_deg=float(tilt(w).max()),
                        height_m=float(np.ptp(w[:, 3])), mode=next((m[0] for tt, m in reversed(j["modes"]) if tt < t1), "?")))
    return out


def moves_of(d, name):
    """Turning on the spot, and a jump of the VIO: how far the drone really went, how far PX4 thought it went."""
    truth, ev, est, j, _ = load(d, name)
    marks = [(e["t"], e) for e in ev if "jump" in e or str(e.get("note", "")).startswith("turn to")]
    out = []
    for i, (t, e) in enumerate(marks):
        t1 = min(marks[i + 1][0] if i + 1 < len(marks) else t + 18, truth[-1, 0])
        p0, w = at(truth, t - 0.5, t)[:, 1:3].mean(axis=0), at(truth, t, t1)
        q0, q = at(est, t - 0.5, t)[:, 1:3].mean(axis=0), at(est, t, t1)
        d_true, d_est = np.hypot(*(w[:, 1:3] - p0).T), np.hypot(*(q[:, 1:3] - q0).T)
        out.append(dict(flight=name, case=j["case"], what=f"jump {e['jump']:g} m" if "jump" in e else e["note"], noise=j["args"]["imu_noise"],
                        hold=j["args"]["hold"], cam_x=j["args"].get("cam", [0])[0], told_x=j["params"].get("EKF2_EV_POS_X", 0), true_max_m=float(d_true.max()),
                        true_end_m=float(d_true[-100:].mean()), est_max_m=float(d_est.max()), speed_max=float(np.hypot(w[:, 4], w[:, 5]).max()),
                        tilt_deg=float(tilt(w).max()), mode=next((m[0] for tt, m in reversed(j["modes"]) if tt < t1), "?")))
    return out


def stream_of(d, name):
    """The longest pause between two poses while none was asked for."""
    truth, ev, est, j, sent = load(d, name)
    off, t0 = [], None
    for e in ev:
        if "gap" in e:
            t0 = e["t"]
            if e["gap"] is None:
                off.append((t0 - 0.02, float("inf")))
        elif e.get("gap_end"):
            off.append((t0 - 0.02, e["t"] + 0.12))
    # from the end of the take-off on, and not where the rate itself was the test
    start = next((t for t, m in j["modes"] if m[0] == "OFFBOARD"), sent[0])
    s = sent[sent > start]
    if j["case"] in ("rate", "delay") or len(s) < 3:
        return None
    dt = np.diff(s)
    ok = np.array([not any(a < x1 and x0 < b for a, b in off) for x0, x1 in zip(s[:-1], s[1:])])
    return dict(flight=name, poses_hz=float(1 / np.median(dt)), longest_unasked_s=float(dt[ok].max()) if ok.any() else None,
                over_100ms=int((dt[ok] > 0.1).sum()), truth_longest_s=float(np.diff(truth[truth[:, 0] > start, 0]).max()))


def med(x):
    x = [v for v in x if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return statistics.median(x) if x else float("nan")


def write_csv(path, rows):
    if rows:
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    a = ap.parse_args(argv)
    names = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(a.dir, "*.json")) if os.path.exists(p[:-5] + "_truth.npz"))
    G, E, W, V, S, bad = [], [], [], [], [], []
    for n in names:
        j = json.load(open(os.path.join(a.dir, n + ".json")))
        if j["error"]:
            bad.append((n, j["error"][:100]))
        try:
            if j["case"] in ("hover_late", "hover_lost", "fly_late"):
                G += gaps_of(a.dir, n)
            elif j["case"] == "end":
                r = end_of(a.dir, n)
                E += [r] if r else []
            elif j["case"] in ("turn", "jump"):
                V += moves_of(a.dir, n)
            else:
                W += windows_of(a.dir, n, "delay_ms" if j["case"] == "delay" else "hz")
            S += [r for r in [stream_of(a.dir, n)] if r]
        except Exception as e:  # noqa: BLE001
            bad.append((n, repr(e)[:100]))
    write_csv(os.path.join(a.dir, "gaps.csv"), G)
    write_csv(os.path.join(a.dir, "end.csv"), E)
    write_csv(os.path.join(a.dir, "levels.csv"), W)
    write_csv(os.path.join(a.dir, "moves.csv"), V)
    write_csv(os.path.join(a.dir, "stream.csv"), S)
    print(f"{len(names)} flights, {len(G)} pauses" + (f"; problems: {bad}" if bad else ""))
    print("\n## Pauses (median, largest)\n")
    print("| case | noise | hover by | pause (s) | n | believed - true (cm) | moved at the end (cm) | largest within 3 s (cm) | 8-10 s later (cm) | "
          "tilt (deg) | without a pause: moves in 4 s (cm), tilt (deg) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    keys = sorted({(r["case"], -r["noise"], r["hold"], r["wanted_s"]) for r in G})
    for c, n, h, T in keys:
        q = [r for r in G if (r["case"], -r["noise"], r["hold"], r["wanted_s"]) == (c, n, h, T)]
        f = lambda k: f"{100 * med([r[k] for r in q]):.0f}, {100 * max((r[k] for r in q if r[k] is not None), default=float('nan')):.0f}"  # noqa: E731
        print(f"| {c} | {-n:g} | {h} | {T:g} | {len(q)} | {f('believed_err_m')} | {f('moved_m')} | {f('moved_max_m')} | {f('later_m')} | "
              f"{med([r['tilt_deg'] for r in q]):.1f}, {max(r['tilt_deg'] for r in q):.1f} | {100 * med([r['quiet_moved_m'] for r in q]):.0f}, "
              f"{med([r['quiet_tilt_deg'] for r in q]):.1f} |")
    print("\n## Something stops for good\n")
    print("| what stops | dead-man's switch | fence (m) | offboard-loss action | barometer | blind limit (s) | program lands after (s) | noise | n | PX4 reacts after (s) | with | "
          "landed | on the ground after (s) | drift (m) | touchdown (m/s) | highest (m) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    key_of = lambda r: (r["fail"], r["deadman"], r["fence_m"], r["action"], r["baro"], r["noaid_s"], str(r["land_after_s"]), -r["noise"])  # noqa: E731
    for key in sorted({key_of(r) for r in E}):
        q = [r for r in E if key_of(r) == key]
        print(f"| {key[0]} | {'on' if key[1] else 'off'} | {key[2] or '-'} | {key[3]} | {'on' if key[4] else 'off'} | {key[5]:g} | {key[6]} | {-key[7]:g} | "
              f"{len(q)} | "
              f"{med([r['react_s'] for r in q]):.1f} | {'; '.join(sorted({r['reaction'] for r in q}))} | {sum(r['landed'] for r in q)}/{len(q)} | "
              f"{med([r['down_s'] for r in q]):.1f} | {med([r['drift_m'] for r in q]):.1f}, max {max(r['drift_m'] for r in q):.1f} | "
              f"{med([r['touchdown_speed'] for r in q]):.1f} | {max(r['highest_m'] for r in q):.1f} |")
    if V:
        print("\n## Turning on the spot, and a jump of the VIO\n")
        print("| what | noise | hover by | camera in front (m) | PX4 told (m) | n | really moved, largest (cm) | and at the end (cm) | PX4 thought (cm) | fastest (m/s) | tilt (deg) |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        kv = lambda r: (r["case"], r["what"], -r["noise"], r["hold"], r["cam_x"], float(r["told_x"]))  # noqa: E731
        for key in sorted({kv(r) for r in V}):
            q = [r for r in V if kv(r) == key]
            f = lambda k: f"{100 * med([r[k] for r in q]):.0f}, {100 * max(r[k] for r in q):.0f}"  # noqa: E731
            print(f"| {key[1]} | {-key[2]:g} | {key[3]} | {key[4]:g} | {key[5]:g} | {len(q)} | {f('true_max_m')} | {f('true_end_m')} | {f('est_max_m')} | "
                  f"{max(r['speed_max'] for r in q):.2f} | {max(r['tilt_deg'] for r in q):.1f} |")
    print("\n## Slower or later VIO (hover, last 15 s of each step)\n")
    print("| flight | noise | step | poses/s sent | PX4 told (ms) | spread (m) | speed rms (m/s) | tilt max (deg) | height range (m) | mode |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in W:
        print(f"| {r['flight']} | {r['noise']:g} | {r['level']:g} | {r['sent_hz']:.0f} | {r['ev_delay']} | {r['spread_m']:.2f} | {r['speed_rms']:.2f} | "
              f"{r['tilt_deg']:.1f} | {r['height_m']:.2f} | {r['mode']} |")
    worst = max(S, key=lambda r: r["longest_unasked_s"] or 0, default=None)
    if worst:
        print(f"\nPoses that came late without being asked to: longest {worst['longest_unasked_s']:.2f} s ({worst['flight']}); "
              f"flights with one over 0.2 s: {[r['flight'] for r in S if (r['longest_unasked_s'] or 0) > 0.2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
