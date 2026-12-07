#!/usr/bin/env python3
"""Check the D435i's IMU (accelerometer + gyroscope). Route 1 of jetson/README.md: run it INSIDE the Isaac ROS
RealSense container, whose librealsense is built with the RSUSB backend and so reaches the IMU without the kernel
HID drivers that JetPack lacks (the host's pip pyrealsense2 shows no Motion Module and this check then fails).

    bash jetson/vio/nd_py.sh scripts/imu_check.py --level            # 20 s still on a level tripod
    bash jetson/vio/nd_py.sh scripts/imu_check.py --level --tilt-test  # + nose-down / right-side-down sign check
    bash jetson/vio/nd_py.sh scripts/imu_check.py --seconds 10800 --csv  # 3 h still: raw data (Allan variance, stage 6)

What it reports (camera still): device, firmware, sample rates from the camera's time stamps, mean and spread of the
accelerometer and gyroscope, the size of gravity, the gyro bias, and roll/pitch from the accelerometer the way the
guard levels its corridor (neurodrone.realsense.attitude_from_accel: camera axes x right, y down, z forward; level
and still it reads about (0, -9.8, 0)).

Passes when: accel and gyro both stream, at >= --min-accel-hz / --min-gyro-hz; |g| = 9.81 +- 0.3 m/s^2 (the BMI055's
offset is up to about +-0.15 m/s^2 per axis before calibration); gyro bias < 0.05 rad/s (about 3 deg/s); with --level,
roll and pitch within 2 deg of 0. --tilt-test asks you to tilt the camera nose-down and then right-side-down by about
30 deg: pitch must go negative and roll positive (FRD), or the axis convention is wrong for this camera.
"""
import _path  # noqa: F401
import argparse
import collections
import csv
import json
import math
import os
import sys
import threading
import time

import numpy as np

from neurodrone.realsense import attitude_from_accel

G = 9.80665


# ----------------------------------------------------------------------------- pure helpers (tested)
def imu_stats(samples):
    """samples: (t_wall, ts_ms, kind, x, y, z) with kind 'a' (m/s^2) or 'g' (rad/s) -> per-kind statistics, |g|,
    gyro bias and roll/pitch from the mean accelerometer."""
    out = {}
    for kind, name in (("a", "accel"), ("g", "gyro")):
        rows = [s for s in samples if s[2] == kind]
        if not rows:
            out[name] = dict(n=0)
            continue
        xyz = np.array([s[3:6] for s in rows], dtype=float)
        ts = np.array([s[1] for s in rows], dtype=float)
        span_s = (ts[-1] - ts[0]) / 1000.0 if len(ts) > 1 else 0.0
        out[name] = dict(n=len(rows), rate_hz=(len(rows) - 1) / span_s if span_s > 0 else None,
                         mean=[round(float(v), 5) for v in xyz.mean(axis=0)],
                         std=[round(float(v), 5) for v in xyz.std(axis=0)])
    if out["accel"].get("n"):
        a = np.array(out["accel"]["mean"])
        out["g_norm"] = round(float(np.linalg.norm(a)), 4)
        roll, pitch = attitude_from_accel(a)
        out["roll_deg"], out["pitch_deg"] = round(roll, 2), round(pitch, 2)
    if out["gyro"].get("n"):
        out["gyro_bias_norm"] = round(float(np.linalg.norm(out["gyro"]["mean"])), 5)
    return out


def checks(st, level=False, min_accel_hz=50.0, min_gyro_hz=150.0, g_tol=0.3, max_gyro_bias=0.05, max_tilt_deg=2.0):
    """-> list of (name, ok, detail)."""
    res = []
    for name, lo in (("accel", min_accel_hz), ("gyro", min_gyro_hz)):
        s = st.get(name, {})
        rate = s.get("rate_hz")
        res.append((f"{name} streams", bool(s.get("n")), f"{s.get('n', 0)} samples"))
        res.append((f"{name} rate >= {lo:g} Hz", rate is not None and rate >= lo,
                    "no samples" if rate is None else f"{rate:.1f} Hz"))
    if "g_norm" in st:
        res.append((f"|g| = {G:.2f} +- {g_tol:g} m/s^2", abs(st["g_norm"] - G) <= g_tol, f"{st['g_norm']:.3f} m/s^2"))
    if "gyro_bias_norm" in st:
        res.append((f"gyro bias < {max_gyro_bias:g} rad/s", st["gyro_bias_norm"] < max_gyro_bias,
                    f"{st['gyro_bias_norm']:.4f} rad/s ({math.degrees(st['gyro_bias_norm']):.2f} deg/s)"))
    if level and "roll_deg" in st:
        res.append((f"level: roll and pitch within {max_tilt_deg:g} deg", abs(st["roll_deg"]) <= max_tilt_deg
                    and abs(st["pitch_deg"]) <= max_tilt_deg, f"roll {st['roll_deg']:+.2f}, pitch {st['pitch_deg']:+.2f} deg"))
    return res


def tilt_ok(kind, roll, pitch, min_deg=10.0):
    """Sign check after tilting: 'nose_down' -> pitch < -min_deg; 'right_down' -> roll > +min_deg (FRD)."""
    return pitch < -min_deg if kind == "nose_down" else roll > min_deg


# ----------------------------------------------------------------------------- live
class Collector:
    """IMU callback target: keeps the last `keep_s` seconds (for the statistics) and optionally writes every sample."""

    def __init__(self, keep_s=120.0, csv_path=None):
        self.keep_s, self.lock = keep_s, threading.Lock()
        self.buf = collections.deque()
        self.n_total = 0
        self.fh = open(csv_path, "w", newline="") if csv_path else None
        self.w = csv.writer(self.fh) if self.fh else None
        if self.w:
            self.w.writerow(["t_wall", "ts_ms", "kind", "x", "y", "z"])

    def __call__(self, rec):
        with self.lock:
            self.buf.append(rec)
            self.n_total += 1
            while self.buf and rec[0] - self.buf[0][0] > self.keep_s:
                self.buf.popleft()
            if self.w:
                self.w.writerow(rec)

    def since(self, t0):
        with self.lock:
            return [s for s in self.buf if s[0] >= t0]

    def close(self):
        if self.fh:
            self.fh.close()


def open_camera(on_imu):
    from neurodrone.realsense import RealSenseCameras
    return RealSenseCameras(color=(640, 480, 15), depth=(640, 480, 15), imu=True, on_imu=on_imu)


def run(a, open_cams=open_camera, ask=input):
    os.makedirs(a.out, exist_ok=True)
    col = Collector(csv_path=os.path.join(a.out, f"imu_{time.strftime('%Y%m%d_%H%M%S')}.csv") if a.csv else None)
    cams = open_cams(col)
    report = dict(device=getattr(cams, "device", None), has_imu=bool(getattr(cams, "has_imu", True)))
    try:
        if not report["has_imu"]:
            print("FAIL: no Motion Module - this librealsense cannot read the IMU. Run this check inside the Isaac ROS "
                  "container (bash jetson/vio/nd_py.sh scripts/imu_check.py), see jetson/README.md route 1.", flush=True)
            report["checks"] = [("Motion Module present", False, "no IMU in this librealsense build")]
            return report, 1
        dev = report["device"] or {}
        print(f"camera {dev.get('name')}  serial {dev.get('serial')}  firmware {dev.get('firmware')}", flush=True)
        print(f"keep the camera still for {a.seconds:g} s ...", flush=True)
        t0 = time.time() + a.settle
        end = t0 + a.seconds
        last_print = time.time()
        while time.time() < end:
            time.sleep(0.2)
            if a.seconds > 120 and time.time() - last_print > 600:  # long recordings: a line every 10 min
                print(f"  {time.strftime('%H:%M:%S')}  {col.n_total} samples", flush=True)
                last_print = time.time()
        st = imu_stats(col.since(max(t0, end - col.keep_s)))
        res = checks(st, level=a.level, min_accel_hz=a.min_accel_hz, min_gyro_hz=a.min_gyro_hz)
        report.update(stats=st, samples_total=col.n_total)
        if a.tilt_test:
            for kind, text in (("nose_down", "Tilt the camera NOSE DOWN (looking at the floor) by about 30 deg"),
                               ("right_down", "Now level again, then tilt it RIGHT SIDE DOWN (roll) by about 30 deg")):
                ask(f"{text}, hold it still and press Enter: ")
                t1 = time.time() + 0.5
                time.sleep(2.5)
                s2 = imu_stats(col.since(t1))
                r2, p2 = s2.get("roll_deg"), s2.get("pitch_deg")
                ok = r2 is not None and tilt_ok(kind, r2, p2)
                res.append((f"tilt test {kind.replace('_', ' ')}", ok, f"roll {r2:+.1f}, pitch {p2:+.1f} deg"
                            if r2 is not None else "no accel samples"))
                report[f"tilt_{kind}"] = dict(roll_deg=r2, pitch_deg=p2)
        report["checks"] = res
        return report, (0 if all(ok for _n, ok, _d in res) else 1)
    finally:
        try:
            cams.stop()
        finally:
            col.close()


def main(argv=None, open_cams=open_camera, ask=input):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=20.0, help="still recording time")
    ap.add_argument("--settle", type=float, default=1.0, help="s skipped at the start (streams starting)")
    ap.add_argument("--level", action="store_true", help="the camera stands level: roll/pitch must be ~0")
    ap.add_argument("--tilt-test", action="store_true", help="afterwards: nose-down and right-side-down sign check")
    ap.add_argument("--csv", action="store_true", help="also write every sample to imu_<time>.csv in --out")
    ap.add_argument("--min-accel-hz", type=float, default=50.0)
    ap.add_argument("--min-gyro-hz", type=float, default=150.0)
    ap.add_argument("--out", default=os.path.expanduser("~/nd_results/stage3/imu"))
    a = ap.parse_args(argv)
    a.out = os.path.expanduser(a.out)
    report, code = run(a, open_cams=open_cams, ask=ask)
    for name, ok, detail in report.get("checks", []):
        print(f"  {'OK  ' if ok else 'FAIL'}  {name}: {detail}", flush=True)
    st = report.get("stats", {})
    for k in ("accel", "gyro"):
        if st.get(k, {}).get("n"):
            print(f"  {k}: mean {st[k]['mean']}  std {st[k]['std']}", flush=True)
    path = os.path.join(a.out, f"imu_check_{time.strftime('%Y%m%d_%H%M%S')}.json")
    json.dump(report, open(path, "w"), indent=1, default=str)
    print(("PASS" if code == 0 else "FAIL") + f" - {path}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
