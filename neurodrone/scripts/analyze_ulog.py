#!/usr/bin/env python3
"""What does PX4's own log say about a flight? One block of text per log, with everything that is out of the ordinary marked and explained. [any computer; pip install pyulog]

    python scripts/analyze_ulog.py ~/nd_results/stage7/px4                          # every .ulg in the folder; also written to px4.csv and px4.json in it
    python scripts/analyze_ulog.py flight.ulg --figure flight.png                   # and a picture: height, place, vibration, visual position, battery

Fetch the logs with scripts/px4_logs.py. The limits, and where they come from:
  vibration    PX4's Flight Review colours accel_vibration_metric green below 4.9 m/s2 and red above 9.8 (configured_plots.py)
  test ratio   PX4 throws a visual position away when its innovation test ratio is above 1; 0.5 is our early warning
  hover        within 0.3 m of the spot (docs/PLAN.md, step 10); only told for flights that stood still
  motors       the strongest and the weakest differ by more than 20 % of the mean: centre of gravity, a turned motor or a damaged propeller (our limit)
  battery      3.5 V per cell under load is the end of a 4S pack's useful range (our limit)"""
import _path  # noqa: F401
import argparse
import csv
import glob
import json
import math
import os
import sys

import numpy as np

MODES = {0: "MANUAL", 1: "ALTITUDE", 2: "POSITION", 3: "MISSION", 4: "HOLD", 5: "RETURN", 10: "ACRO", 12: "DESCEND", 13: "TERMINATION", 14: "OFFBOARD", 15: "STABILIZED",
         17: "TAKEOFF", 18: "LAND"}
# PX4's src/lib/events/enums.json (arm_disarm_reason_t), which its code uses; the comments in VehicleStatus.msg count differently
DISARMED_BY = {3: "PX4 itself", 4: "a command (QGroundControl or the Jetson)", 6: "PX4, after the landing", 7: "PX4, because nothing took off", 8: "the emergency stop",
               9: "lockdown", 10: "PX4's failure detector", 11: "shutdown"}
VIBRATION, REJECT, EARLY, HOVER_M, MOTORS, CELL_V = (4.905, 9.81), 1.0, 0.5, 0.3, 0.2, 3.5


class Log:
    """Topics as {field: array}, with the time in seconds since the log began."""

    def __init__(self, u):
        self.u, self.t0 = u, u.start_timestamp

    def topic(self, name, i=0):
        for d in self.u.data_list:
            if d.name == name and d.multi_id == i:
                return dict(d.data, t=(d.data["timestamp"].astype(float) - self.t0) / 1e6)
        return None

    def param(self, name, default=None):
        return self.u.initial_parameters.get(name, default)


def changes(t, v):
    """[(time, new value)] with the first value."""
    keep = np.r_[True, np.asarray(v)[1:] != np.asarray(v)[:-1]]
    return [(float(a), b) for a, b in zip(np.asarray(t)[keep], np.asarray(v)[keep])]


def version(u) -> str:
    v = int(u.msg_info_dict.get("ver_sw_release", 0))
    return f"v{v >> 24}.{(v >> 16) & 255}.{(v >> 8) & 255}" if v else "?"


def r2(v, n=2):
    return None if v is None or not np.isfinite(v) else round(float(v), n)


def analyse(u) -> dict:
    """u: pyulog.ULog -> what happened. None = not in the log."""
    g, look = Log(u), []
    end = (u.last_timestamp - u.start_timestamp) / 1e6
    r = dict(px4=version(u), hardware=u.msg_info_dict.get("ver_hw"), airframe=g.param("SYS_AUTOSTART"), length_s=r2(end, 1))
    st = g.topic("vehicle_status")
    r["modes"], r["disarmed_by"], up = [], None, None
    if st is not None:
        r["modes"] = [(max(0.0, round(t, 1)), MODES.get(int(m), str(int(m)))) for t, m in changes(st["t"], st["nav_state"])]
        armed = changes(st["t"], st["arming_state"] == 2)
        on = [t for t, a in armed if a]
        off = [t for t, a in armed if not a and on and t > on[0]]
        r["armed_s"] = r2((off[-1] if off else end) - on[0], 1) if on else 0.0
        if off:
            r["disarmed_by"] = DISARMED_BY.get(int(st["latest_disarming_reason"][-1]), str(int(st["latest_disarming_reason"][-1])))
        up = (on[0], off[-1] if off else end) if on else None
        if (st["failsafe"] > 0).any():
            t = float(st["t"][np.argmax(st["failsafe"] > 0)])
            f = g.topic("failsafe_flags")
            now = [] if f is None else [k for k in ("local_position_invalid", "local_altitude_invalid", "offboard_control_signal_lost", "gcs_connection_lost", "battery_warning", "battery_unhealthy",
                                                    "geofence_breached", "fd_critical_failure", "fd_motor_failure", "attitude_invalid") if k in f and f[k][min(len(f["t"]) - 1, np.searchsorted(f["t"], t))] > 0]
            r["failsafe"] = dict(at_s=r2(t, 1), because=now)
            look.append(f"PX4 acted by itself after {t:.1f} s: " + (", ".join(now).replace("_", " ") or "reason not in the log"))

    def flown(d):
        return np.ones(len(d["t"]), bool) if up is None else (d["t"] >= up[0]) & (d["t"] <= up[1])

    # the visual position
    vo, land = g.topic("vehicle_visual_odometry"), next((t for t, m in r["modes"] if m in ("LAND", "DESCEND")), None)
    if vo is None:
        look.append("no visual position in this log. On the real Pixhawk: px4_params.py apply --profile log --yes, then restart it")
    else:
        t = vo["t"][flown(vo)]
        r["vio_longest_pause_s"] = r2(np.diff(t).max(), 2) if len(t) > 1 else None
        r["vio_restarts"] = int(vo["reset_counter"][-1]) - int(vo["reset_counter"][0]) if "reset_counter" in vo else None
        if land is not None and len(t):
            before = t[t <= land]
            r["land_after_last_vio_s"] = r2(land - before[-1], 2) if len(before) else None
        if up is not None and len(t) and up[1] - t[-1] > 1.0:
            r["vio_ended_s"] = r2(t[-1], 1)
            look.append(f"the last visual position came at {t[-1]:.1f} s, {up[1] - t[-1]:.1f} s before the motors went off")
        if (r["vio_longest_pause_s"] or 0) > 0.5:
            look.append(f"{r['vio_longest_pause_s']} s without a visual position")
    for name, key in (("ev_pos", "vio_test_ratio"), ("ev_hgt", "vio_height_test_ratio"), ("ev_yaw", "vio_heading_test_ratio")):
        d = g.topic(f"estimator_aid_src_{name}")
        if d is None:
            continue
        k = flown(d)
        x = np.max([d[c][k] for c in d if c.startswith("test_ratio") and "filtered" not in c], axis=0) if k.any() else np.array([])
        if len(x):
            r[key] = r2(np.nanmax(x), 2)
            if r[key] > EARLY:
                look.append(f"PX4 and the {dict(ev_pos='visual position', ev_hgt='visual height', ev_yaw='visual heading')[name]} disagree: test ratio up to {r[key]}"
                            + (" (above 1 PX4 throws them away)" if r[key] > REJECT else "") + ". Camera's place (--cam), --lag, vibration, or the VIO itself")

    # vibration
    vib = []
    for i in range(4):
        d = g.topic("vehicle_imu_status", i)
        if d is not None and flown(d).any():
            vib.append(float(np.percentile(d["accel_vibration_metric"][flown(d)], 95)))
            clip = sum(int(d[f"accel_clipping[{a}]"][-1]) - int(d[f"accel_clipping[{a}]"][0]) for a in range(3) if f"accel_clipping[{a}]" in d)
            if clip > 20:  # a few come from the touch-down
                look.append(f"motion sensor {i} was overloaded {clip} times (clipping): something hits or shakes the Pixhawk")
    r["vibration"] = [r2(v, 1) for v in vib] or None
    if vib and max(vib) > VIBRATION[0]:
        look.append(f"vibration {max(vib):.1f} m/s2 ({'red' if max(vib) > VIBRATION[1] else 'orange'} in PX4's Flight Review): propellers, motor screws, something loose, softer mounts")

    # place, height, attitude
    lp, off_t = g.topic("vehicle_local_position"), next((t for t, m in r["modes"] if m == "OFFBOARD"), None)
    if lp is not None and up is not None:
        k = flown(lp)
        r["highest_m"], r["fastest_m_s"] = r2(-(lp["z"][k].min() - lp["z"][k][0])), r2(np.hypot(lp["vx"][k], lp["vy"][k]).max())
        for f, what in (("xy_reset_counter", "place"), ("heading_reset_counter", "heading")):
            n = int(lp[f][k][-1]) - int(lp[f][k][0])
            if n:
                look.append(f"PX4 set its {what} anew {n} times in the flight")
        if off_t is not None:
            s = (lp["t"] > off_t + 2) & (lp["t"] < (land or up[1]))
            if s.sum() > 20:
                n, e = lp["x"][s], lp["y"][s]
                d = np.hypot(n - np.median(n), e - np.median(e))
                r["spread_m"] = r2(d.max())
                if d.max() < 1.0:  # it stood still, or tried to
                    r["hover_rms_m"], r["hover_max_m"], r["hover_height_m"] = r2(math.sqrt(np.mean(d ** 2))), r2(d.max()), r2(np.ptp(lp["z"][s]))
                    if d.max() > HOVER_M:
                        look.append(f"it wandered up to {d.max():.2f} m from its spot (limit {HOVER_M})")
    at = g.topic("vehicle_attitude")
    if at is not None and flown(at).any():
        q = [at[f"q[{i}]"][flown(at)] for i in range(4)]
        r["tilt_max_deg"] = r2(np.degrees(np.arccos(np.clip(1 - 2 * (q[1] ** 2 + q[2] ** 2), -1, 1))).max(), 1)

    # motors, battery, computer
    mo = g.topic("actuator_motors")
    if mo is not None and off_t is not None:
        s = (mo["t"] > off_t) & (mo["t"] < (land or end))
        m = np.array([np.nanmean(mo[f"control[{i}]"][s]) for i in range(4)]) if s.any() else np.array([])
        if len(m) and np.isfinite(m).all():
            r["motors"], r["motors_apart"] = [r2(v) for v in m], r2(np.ptp(m) / m.mean())
            if np.ptp(m) / m.mean() > MOTORS:
                look.append(f"the motors work unequally ({', '.join(f'{v:.2f}' for v in m)} for motors 1 to 4): centre of gravity, a turned motor, a damaged propeller")
    ba = g.topic("sensor_baro")
    if ba is not None and up is not None and up[1] - ba["t"][-1] > 4.0:  # logged once per second
        look.append(f"the barometer fell silent at {ba['t'][-1]:.1f} s. Without it and without the visual position PX4 does not notice the ground: EMERGENCY STOP after the landing")
    ht = g.topic("hover_thrust_estimate")
    if ht is not None and len(ht["t"]) and np.isfinite(ht["hover_thrust"][-1]):
        r["hover_thrust"] = r2(ht["hover_thrust"][-1])
        if r["hover_thrust"] > 0.7:
            look.append(f"it needs {100 * r['hover_thrust']:.0f} % of its thrust to hover: too heavy, battery empty, or weak motors")
    b = g.topic("battery_status")
    if b is not None and flown(b).any():
        k, cells = flown(b), int(b["cell_count"][-1]) or 4
        amp = b["current_a"][k].mean()
        r["cell_v_min"], r["battery_left"] = r2(b["voltage_v"][k].min() / cells), r2(b["remaining"][k][-1])
        r["current_a"], r["used_mah"] = (r2(amp, 1), r2(b["discharged_mah"][k][-1], 0)) if amp > 0 else (None, None)  # -1: not measured
        if r["cell_v_min"] and 2.0 < r["cell_v_min"] < CELL_V:
            look.append(f"the battery fell to {r['cell_v_min']} V per cell: land earlier")
    c = g.topic("cpuload")
    if c is not None and len(c["t"]):
        r["pixhawk_load"] = r2(c["load"].max())
        if c["load"].max() > 0.85:
            look.append(f"the Pixhawk's processor was busy up to {100 * c['load'].max():.0f} %")

    # settings of this flight against scripts/px4_params.py
    import px4_params
    par = {k: ("int" if isinstance(v, (int, np.integer)) else "float", v) for k, v in u.initial_parameters.items()}
    wrong = [x for p in ("vio", "failsafe") for x in px4_params.compare(p, par) if x[3] == "differs" and x[0] not in ("EKF2_REQ_NSATS", "MAV_USEHILGPS")]
    r["settings_differ"] = {x[0]: [r2(x[2], 3), x[1]] for x in wrong}
    if wrong:
        look.append("settings not as in px4_params.py: " + ", ".join(f"{x[0]} = {r2(x[2], 3)} instead of {x[1]}" for x in wrong[:8]))
    seen = []
    for m in u.logged_messages:
        if m.log_level_str() in ("WARNING", "ERROR", "CRITICAL", "ALERT", "EMERGENCY"):
            text = m.message.strip()
            if text not in seen:
                seen.append(text)
    r["warnings"], r["look"] = seen[:20], look
    return r


def show(name, r) -> None:
    def f(k, unit=""):
        v = r.get(k)
        return "-" if v is None else f"{v}{unit}"
    print(f"\n== {name}   PX4 {r['px4']} on {r['hardware']}, airframe {r['airframe']}, {f('length_s', ' s')}, armed {f('armed_s', ' s')}, motors off by: {f('disarmed_by')}")
    print("   modes: " + " > ".join(f"{m} ({t:g} s)" for t, m in r["modes"]))
    print(f"   visual position: longest pause {f('vio_longest_pause_s', ' s')}, test ratio place {f('vio_test_ratio')}, height {f('vio_height_test_ratio')}, heading {f('vio_heading_test_ratio')}; "
          f"Land came {f('land_after_last_vio_s', ' s')} after the last one")
    print(f"   flight: highest {f('highest_m', ' m')}, fastest {f('fastest_m_s', ' m/s')}, tilt {f('tilt_max_deg', ' deg')}, spread {f('spread_m', ' m')}"
          + (f"; hover: {f('hover_rms_m')} m root mean square, {f('hover_max_m')} m at most, height within {f('hover_height_m')} m" if "hover_max_m" in r else ""))
    print(f"   vibration {f('vibration')} m/s2, motors {f('motors')}, hover thrust {f('hover_thrust')}, battery {f('cell_v_min', ' V per cell at least')}, {f('current_a', ' A')}, {f('used_mah', ' mAh')}")
    for x in r["look"]:
        print(f"   LOOK: {x}")
    for x in r["warnings"][:6]:
        print(f"   PX4 said: {x}")


def figure(u, r, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    g = Log(u)
    fig, ax = plt.subplots(5, 1, figsize=(7.2, 8), sharex=True, layout="constrained")
    lp, sp = g.topic("vehicle_local_position"), g.topic("trajectory_setpoint")
    if lp is not None:
        ax[0].plot(lp["t"], -lp["z"], color="#2a78d6")
        ax[1].plot(lp["t"], lp["x"], color="#2a78d6", label="north")
        ax[1].plot(lp["t"], lp["y"], color="#d9541e", ls="--", label="east")
        ax[1].legend(frameon=False, ncols=2, fontsize=8)
    for i in range(4):
        d = g.topic("vehicle_imu_status", i)
        if d is not None:
            ax[2].plot(d["t"], d["accel_vibration_metric"], label=f"sensor {i + 1}")
    ax[2].axhline(VIBRATION[0], color="0.4", ls=":", lw=1)
    d = g.topic("estimator_aid_src_ev_pos")
    if d is not None:
        ax[3].plot(d["t"], np.clip(np.max([d["test_ratio[0]"], d["test_ratio[1]"]], axis=0), 0, 1.5), color="#2a78d6")
    ax[3].axhline(1.0, color="0.4", ls=":", lw=1)
    b = g.topic("battery_status")
    if b is not None:
        ax[4].plot(b["t"], b["voltage_v"], color="#2a78d6")
    for a, y in zip(ax, ("height (m)", "place (m)", "vibration (m/s²)", "visual position,\ntest ratio", "battery (V)")):
        a.set_ylabel(y, fontsize=9)
        a.spines[["top", "right"]].set_visible(False)
        for t, _m in r["modes"]:
            a.axvline(t, color="0.85", lw=0.8, zorder=0)
    st = g.topic("vehicle_status")
    if st is not None and (st["arming_state"] == 2).any():  # from arming to a little after the landing
        on = st["t"][st["arming_state"] == 2]
        land = next((t for t, m in r["modes"] if m in ("LAND", "DESCEND")), on[-1])
        ax[0].set_xlim(on[0] - 2, min(on[-1], land + 15) + 1)
    low, high = ax[0].get_xlim()
    for k, (t, m) in enumerate(x for x in r["modes"] if low <= x[0] <= high):
        ax[0].annotate(m, (t, 1.0 + 0.11 * (k % 3)), xycoords=("data", "axes fraction"), fontsize=7, ha="left", va="bottom", annotation_clip=False)
    ax[-1].set_xlabel("time (s)")
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+", help=".ulg files or folders")
    ap.add_argument("--figure", default=None, help="picture of the (first) log")
    a = ap.parse_args(argv)
    from pyulog import ULog
    paths = [p for x in map(os.path.expanduser, a.logs) for p in (sorted(glob.glob(os.path.join(x, "**", "*.ulg"), recursive=True)) if os.path.isdir(x) else [x])]
    if not paths:
        print("no .ulg file there")
        return 1
    rows = {}
    for p in paths:
        try:
            u = ULog(p)
        except Exception as e:  # noqa: BLE001  a log that was cut off by pulling the battery is usually still readable
            print(f"\n== {os.path.basename(p)}: cannot be read ({e!r})")
            continue
        rows[os.path.basename(p)] = r = analyse(u)
        show(os.path.basename(p), r)
        if a.figure and len(rows) == 1:
            figure(u, r, a.figure)
            print(f"   picture: {a.figure}")
    folder = os.path.expanduser(a.logs[0])
    if os.path.isdir(folder) and rows:
        json.dump(rows, open(os.path.join(folder, "px4.json"), "w"), indent=1)
        keys = sorted({k for r in rows.values() for k, v in r.items() if not isinstance(v, (list, dict))})
        with open(os.path.join(folder, "px4.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, ["log"] + keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(dict(r, log=n) for n, r in rows.items())
        print(f"\nalso in {os.path.join(folder, 'px4.csv')} and px4.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
