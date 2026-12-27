#!/usr/bin/env python3
"""Does the visual odometry (VIO) keep up while the VLM answers non-stop on the same Jetson? Needs only the Jetson and
the D435i: no drone, no Pixhawk. First test of stage 6 (thesis Chapter 6), jetson/README.md "Stage 6a".

    # [JETSON, in the container] the VIO is running:  bash /ssd/Thesis/jetson/vio/nd_vslam.sh ir      (or: full)
    # [JETSON] on the host:
    python scripts/vio_load_test.py --config ir   --out ~/nd_results/stage6a/ir_1
    python scripts/vio_load_test.py --config full --out ~/nd_results/stage6a/full_1

The VIO has priority (--rule on, the default): a VLM call starts only while the VIO is healthy and is cut off as soon as
it is not (neurodrone/vio_gate.py). --rule off shows what happens without it, for comparison. Run
`bash jetson/vio/nd_priority.sh on` first, which does the same for the processor cores and the memory.

Three phases, without stopping in between: VIO alone, VIO + VLM non-stop, VIO alone again. In each phase move the
camera slowly in a loop and put it back on its mark before the phase ends: the distance between the start and end of a
phase is the drift. Measured in every phase:
  rate      VIO poses per second, in windows of 5 s (the worst window counts, not the average)
  lag       how old a pose is when it arrives (arrival minus the picture's time stamp): PX4 is told one fixed value
            (EKF2_EV_DELAY); what the VLM adds on top makes the drone's position old without PX4 knowing
  gap       the longest time without a new pose
  tracking  share of cuVSLAM's status messages that say "success"
  memory    least free RAM, swap used (tegrastats)
  VLM       answers, errors, seconds per answer, calls cut off for the VIO, time spent waiting for it
After the last phase it also checks that cutting a call really frees the GPU: a call is cut after 1.5 s and the next one
timed (Ollama finished dropped calls anyway in our November runs on the laptop).
The verdict PASS needs, while the VLM runs: worst 5-s window >= --min-hz (30), longest gap <= --max-gap (0.2 s),
tracking lost never, >= --min-free-mb (500) MB RAM free, swap not growing by more than 200 MB, no VLM error, at least
3 VLM answers; with --config full also colour and depth pictures arriving. Since 26 Dec also: the lag grows by at most
--max-extra-lag (0.1 s, 99 % of the poses) and the position back on the mark is off by at most --max-drift (0.2 m) and
twice the error without the VLM: cuVSLAM can run away without reporting lost tracking when it loses IMU messages. The 30 Hz come from the plan (PX4 wants
30-50 Hz); the other limits are ours, set before the first run.
Not covered: the flight program, MAVROS and flight vibration. A PASS here is necessary, not sufficient."""
import _path  # noqa: F401
import argparse
import json
import math
import os
import queue
import statistics
import subprocess
import sys
import threading
import time

import numpy as np

from neurodrone import jetson as J
from neurodrone.ollama import Cancelled
from neurodrone.vio_gate import VioGate

LOGGER = "/ssd/Thesis/jetson/vio/nd_vio_logger.py"


# ----------------------------------------------------------------------------- pure helpers (tested)
def window_rates(times, t0, t1, win=5.0):
    """Messages per second in consecutive windows of `win` s between t0 and t1 (a last, shorter window is left out)."""
    n = int((t1 - t0) / win + 1e-6)
    t = np.asarray(times, float)
    return [float(np.sum((t >= t0 + k * win) & (t < t0 + (k + 1) * win)) / win) for k in range(n)]


def longest_gap(times, t0, t1):
    """Longest time without a message, the edges of the phase included."""
    t = [x for x in times if t0 <= x <= t1]
    return float(np.diff([t0] + t + [t1]).max())


def loop_error(poses, t0, t1, average_s=2.0):
    """Distance between the mean position of the first and the last average_s of the phase, and how far the camera got
    from the start in between (a loop error means nothing if the camera never moved)."""
    p = np.array([[r["t"], r["x"], r["y"], r["z"]] for r in poses if t0 <= r["t"] <= t1], float)
    if len(p) < 10:
        return dict(drift_m=None, moved_m=None)
    a, b = p[p[:, 0] <= t0 + average_s][:, 1:], p[p[:, 0] >= t1 - average_s][:, 1:]
    if not len(a) or not len(b):
        return dict(drift_m=None, moved_m=None)
    s = a.mean(axis=0)
    return dict(drift_m=float(np.linalg.norm(b.mean(axis=0) - s)),
                moved_m=float(np.linalg.norm(p[:, 1:] - s, axis=1).max()))


def phase_summary(recs, t0, t1, tegra=(), win=5.0):
    inside = [r for r in recs if t0 <= r["t"] <= t1]
    poses = [r for r in inside if r["k"] == "pose"]
    status = [r for r in inside if r["k"] == "status"]
    rates = window_rates([r["t"] for r in poses], t0, t1, win)
    s = dict(duration_s=round(t1 - t0, 1), poses=len(poses), rate_hz_mean=len(poses) / (t1 - t0),
             rate_hz_worst_window=min(rates) if rates else None, longest_gap_s=longest_gap([r["t"] for r in poses], t0, t1),
             tracking_ok_share=(sum(r["vo"] == 1 for r in status) / len(status)) if status else None,
             track_ms_median=statistics.median(r["track_ms"] for r in status) if status else None,
             track_ms_max=max(r["track_ms"] for r in status) if status else None)
    lag = [r["lag"] for r in poses if r.get("lag") is not None]
    s.update(lag_s_median=float(np.median(lag)) if lag else None, lag_s_p99=float(np.quantile(lag, 0.99)) if lag else None,
             lag_s_max=float(max(lag)) if lag else None)
    s.update(loop_error(poses, t0, t1))
    for k in ("color", "depth", "infra"):
        s[f"{k}_hz"] = sum(r["k"] == k for r in inside) / (t1 - t0)
    tg = J.summarize([r for r in tegra if t0 <= r["t"] <= t1])
    for k in ("ram_total_mb", "ram_free_mb_min", "swap_used_mb_max", "temp_max_c", "power_mean_w"):
        s[k] = tg.get(k)
    gpu = [r["gpu_load_pct"] for r in tegra if t0 <= r["t"] <= t1 and "gpu_load_pct" in r]
    s["gpu_load_pct_mean"] = float(np.mean(gpu)) if gpu else None
    return s


def verdict(before, load, a):
    """-> (passed, [reasons why not])."""
    bad = []

    def need(ok, text):
        if not ok:
            bad.append(text)
    r = load["rate_hz_worst_window"]
    need(r is not None and r >= a.min_hz, f"VIO rate fell to {0 if r is None else r:.1f} Hz (needs {a.min_hz:.0f})")
    need(load["longest_gap_s"] <= a.max_gap, f"{load['longest_gap_s']:.2f} s without a position (limit {a.max_gap} s)")
    t = load["tracking_ok_share"]
    if t is None:
        bad.append("no tracking status received")
    else:
        need(t == 1.0, f"tracking lost in {100 * (1 - t):.1f} % of the messages")
    m = load["ram_free_mb_min"]
    if m is None:
        bad.append("no memory reading (tegrastats)")
    else:
        need(m >= a.min_free_mb, f"only {m:.0f} MB RAM free (limit {a.min_free_mb:.0f})")
    s0, s1 = before.get("swap_used_mb_max") or 0, load.get("swap_used_mb_max") or 0
    need(s1 - s0 <= 200, f"swap grew by {s1 - s0:.0f} MB")
    need(load["vlm_errors"] == 0, f"{load['vlm_errors']} VLM error(s)")
    need(load["vlm_answers"] >= 3, f"only {load['vlm_answers']} VLM answers: not a load test")
    if load.get("lag_s_p99") is not None and before.get("lag_s_median") is not None:
        extra = load["lag_s_p99"] - before["lag_s_median"]
        need(extra <= a.max_extra_lag, f"the positions came up to {1000 * extra:.0f} ms later than without the VLM "
                                       f"(limit {1000 * a.max_extra_lag:.0f})")
    d0, d1 = before.get("drift_m"), load.get("drift_m")
    if d1 is not None and (load.get("moved_m") or 0) > 0.3:  # an error at the mark means nothing if the camera never moved
        need(d1 <= max(a.max_drift, 2 * (d0 or 0.0)), f"back on the mark the position was {d1:.2f} m off "
                                                     f"({'?' if d0 is None else format(d0, '.2f')} m without the VLM)")
    if a.config == "full":
        need(load["color_hz"] >= 4 and load["depth_hz"] >= 15,  # the camera sends 6 and 60
             f"colour {load['color_hz']:.1f} / depth {load['depth_hz']:.1f} pictures/s (needs 4 / 15 for the flight)")
    return not bad, bad


# ----------------------------------------------------------------------------- running it
class VioStream:
    """The in-container logger as a background process: every JSON line goes to .recs and to the file."""

    def __init__(self, cmd, path, gate=None):
        self.gate = gate
        self.recs, self.err, self._fh = [], queue.Queue(), open(path, "w")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self._threads = [threading.Thread(target=self._read, daemon=True), threading.Thread(target=self._read_err, daemon=True)]
        for th in self._threads:
            th.start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            self.recs.append(r)
            self._fh.write(line)
            if self.gate is not None:
                if r["k"] == "pose":
                    self.gate.pose(r["t"])
                elif r["k"] == "status":
                    self.gate.status(r["vo"] == 1)

    def _read_err(self):
        for line in self.proc.stderr:
            self.err.put(line.rstrip())

    def poses(self):
        return sum(r["k"] == "pose" for r in list(self.recs))

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        for th in self._threads:
            th.join(timeout=5)
        self._fh.close()


def docker_cmd(a, seconds):
    # as the container's user "admin": ROS 2 on one machine passes messages through shared memory, which a second
    # user (root) can fail to open - topics are then listed but stay silent
    return ["docker", "exec", "-u", a.container_user, a.container, "bash", "-c",
            f"source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID={a.domain_id} && "
            f"exec python3 -u {a.logger} --seconds {int(seconds)}" + (" --no-images" if a.no_images else "")]


def default_vlm(a):
    from jetson_vlm_bench import synthetic_picture
    from neurodrone import ollama as O
    from neurodrone.vlm import encode_jpeg

    def ask(k, abort=None):
        jpeg, _ = encode_jpeg(synthetic_picture(k), max_side=896, quality=90)
        return O.chat(a.ollama, a.model, jpeg, "the red box", num_ctx=a.num_ctx, abort=abort)["latency_s"]
    return ask


def vlm_loop(ask, stop, lat, errors, gate=None, cuts=None, waited=None, calls=None):
    """VLM calls one after the other until `stop`. With a gate the VIO goes first: wait while it is weak, cut the call
    that is under way when it becomes weak (cuts: (time, reason); waited: seconds spent waiting; calls: (begin, end, how it ended))."""
    calls = [] if calls is None else calls
    k = int(time.time()) % 1_000_000
    while not stop.is_set():
        if gate is not None and not gate.may_start():
            t0 = time.time()
            while not stop.is_set() and not gate.may_start():
                time.sleep(0.02)
            waited.append(time.time() - t0)
            continue
        k += 1
        t0 = time.time()
        try:
            lat.append(ask(k, gate.must_stop if gate is not None else None))
            calls.append((t0, time.time(), "answer"))
        except Cancelled:
            calls.append((t0, time.time(), "cut off"))
            cuts.append((time.time(), gate.reason))
            print(f"  VLM call cut off, the VIO goes first ({gate.reason})", flush=True)
        except Exception as e:  # noqa: BLE001
            calls.append((t0, time.time(), "error"))
            errors.append(str(e)[:300])
            print(f"  VLM error: {str(e)[:160]}", flush=True)
            stop.wait(2.0)


def cut_check(ask, cut_after_s=1.5):
    """Does cutting a call free the GPU? normal: one whole call; cut one after cut_after_s; next: the call right after
    it. If the server really stopped, next takes as long as normal; if it finished the dropped call first, longer."""
    k = int(time.time()) % 1_000_000 + 500_000
    ask(k)  # so that `normal` is not a first call
    normal = ask(k + 1)
    t0 = time.time()
    try:
        ask(k + 2, lambda: time.time() - t0 > cut_after_s)
        return dict(normal_s=normal, note="the call was over before it could be cut")
    except Cancelled:
        pass
    nxt = ask(k + 3)
    return dict(normal_s=normal, next_after_cut_s=nxt, extra_wait_s=nxt - normal, cut_after_s=cut_after_s,
                frees_gpu=bool(nxt - normal < 0.5 * max(0.2, normal - cut_after_s)))


def main(argv=None, stream_cmd=None, ask_vlm=None, tegra=None, ask=input):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", choices=["ir", "full"], required=True, help="how the VIO was started (nd_vslam.sh)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--before", type=float, default=60.0, help="s of VIO alone at the start")
    ap.add_argument("--load", type=float, default=180.0, help="s with the VLM answering non-stop")
    ap.add_argument("--after", type=float, default=60.0, help="s of VIO alone at the end")
    ap.add_argument("--rule", choices=["on", "off"], default="on",
                    help="on: the VIO goes first, the VLM waits or is cut off; off: both compete (comparison)")
    ap.add_argument("--gate-hz", type=float, default=45.0, help="the VLM yields below this many poses/s")
    ap.add_argument("--gate-gap", type=float, default=0.1, help="the VLM yields after this long without a pose (s)")
    ap.add_argument("--min-hz", type=float, default=30.0)
    ap.add_argument("--max-gap", type=float, default=0.2)
    ap.add_argument("--min-free-mb", type=float, default=500.0)
    ap.add_argument("--max-extra-lag", type=float, default=0.1, help="s the positions may come later than without the VLM")
    ap.add_argument("--max-drift", type=float, default=0.2, help="m the position may be off when back on the mark")
    ap.add_argument("--container", default="isaac_ros_dev-aarch64-container")
    ap.add_argument("--container-user", default="admin")
    ap.add_argument("--domain-id", type=int, default=1, help="ROS_DOMAIN_ID of the VIO (nd_vslam.sh uses 1)")
    ap.add_argument("--logger", default=LOGGER)
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="qwen3-vl:4b-instruct")
    ap.add_argument("--num-ctx", type=int, default=2048)
    ap.add_argument("--wait-s", type=float, default=20.0, help="how long to wait for the first pose")
    ap.add_argument("--note", default="")
    ap.add_argument("--phone", action="store_true", help="show and read aloud on a phone what to do (neurodrone/phone.py)")
    a = ap.parse_args(argv)
    if a.phone:
        from neurodrone import phone
        phone.attach()
    a.out = os.path.expanduser(a.out)
    if os.path.exists(os.path.join(a.out, "summary.json")):
        raise SystemExit(f"{a.out} already holds a result: use a new folder (ir_2, full_2, ...)")
    os.makedirs(a.out, exist_ok=True)
    ask_vlm = ask_vlm or default_vlm(a)
    total = a.before + a.load + a.after

    gate = VioGate(min_hz=a.gate_hz, max_gap_s=a.gate_gap) if a.rule == "on" else None
    vio = VioStream(stream_cmd or docker_cmd(a, total + 900), os.path.join(a.out, "vio.jsonl"), gate)
    tl = tegra or J.TegraLogger(interval_ms=1000, path=os.path.join(a.out, "tegra.jsonl"))
    stop, lat, errors, phases = threading.Event(), [], [], {}
    cuts, waited, calls, cut_result = [], [], [], None
    try:
        t_wait = time.time()
        while vio.poses() < 5:
            if vio.proc.poll() is not None or time.time() - t_wait > a.wait_s:
                msgs = []
                while not vio.err.empty():
                    msgs.append(vio.err.get())
                raise SystemExit("no position from the VIO. Is nd_vslam.sh running in the container, and is the camera "
                                 "plugged in?\n" + "\n".join(msgs[-8:]))
            time.sleep(0.1)
        tl.start()
        tl.wait_first(5.0)
        print("VIO is running. Put the camera on its mark and hold it still.", flush=True)
        ask("Enter to start (then keep going, there is no pause between the phases): ")
        for name, seconds, what in (("before", a.before, "VIO alone"), ("load", a.load, "VIO + VLM non-stop"),
                                    ("after", a.after, "VIO alone again")):
            th = None
            if name == "load":
                stop.clear()
                th = threading.Thread(target=vlm_loop, args=(ask_vlm, stop, lat, errors, gate, cuts, waited, calls), daemon=True)
                th.start()
            t0 = time.time()
            print(f"\n[{name}] {seconds:.0f} s, {what}: move the camera slowly in a loop, back on the mark for the last "
                  f"5 s", flush=True)
            warned, last = False, t0
            while time.time() - t0 < seconds:
                time.sleep(min(0.25, max(0.01, seconds / 20)))
                left = seconds - (time.time() - t0)
                if vio.proc.poll() is not None:
                    raise SystemExit("the VIO logger stopped - is the container still running?")
                if not warned and left < 12 and seconds > 20:
                    print("  >>> BACK ON THE MARK, hold still", flush=True)
                    warned = True
                elif time.time() - last >= 10:
                    n = sum(1 for r in list(vio.recs)[-4000:] if r["k"] == "pose" and r["t"] >= last)
                    print(f"  {n / (time.time() - last):5.1f} poses/s   {len(lat)} VLM answers   {left:.0f} s left", flush=True)
                    last = time.time()
            t1 = time.time()
            phases[name] = (t0, t1)
            if th:  # an answer already under way still ends in the next phase: wait for it, then start that phase
                stop.set()
                n_in_phase, e_in_phase = len(lat), len(errors)
                th.join(timeout=120)
        time.sleep(0.6)  # the logger writes in blocks of 0.25 s
        if not errors:
            print("\nLast check: does cutting a VLM call free the GPU? (about 20 s, the camera may stay)", flush=True)
            try:
                cut_result = cut_check(ask_vlm)
            except Exception as e:  # noqa: BLE001
                cut_result = dict(note=f"check failed: {str(e)[:200]}")
    finally:
        stop.set()
        vio.close()
        tl.stop()
    recs = list(vio.recs)
    s = {k: phase_summary(recs, t0, t1, tl.records) for k, (t0, t1) in phases.items()}
    s["load"].update(vlm_answers=n_in_phase, vlm_errors=e_in_phase, vlm_error_texts=errors[:5],
                     vlm_median_s=statistics.median(lat[:n_in_phase]) if n_in_phase else None,
                     vlm_cut_off=len(cuts), vlm_cut_reasons=[r for _, r in cuts][:10], vlm_waited_s=sum(waited))
    ok, why = verdict(s["before"], s["load"], a)
    s.update(config=a.config, rule=a.rule, cut_check=cut_result, note=a.note, passed=ok, reasons=why, times=phases, vlm_calls=calls, at=time.strftime("%Y-%m-%d %H:%M"),
             limits=dict(min_hz=a.min_hz, max_gap_s=a.max_gap, min_free_mb=a.min_free_mb, max_extra_lag_s=a.max_extra_lag,
                         max_drift_m=a.max_drift))
    json.dump(s, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    print_table(s)
    return s


def print_table(s):
    def f(v, d=1):
        return "-" if v is None else (f"{v:.{d}f}" if isinstance(v, float) else str(v))
    rows = [("VIO rate, worst 5 s (Hz)", "rate_hz_worst_window", 1), ("VIO rate, mean (Hz)", "rate_hz_mean", 1),
            ("longest gap (s)", "longest_gap_s", 2), ("lag, median (s)", "lag_s_median", 3), ("lag, 99 % (s)", "lag_s_p99", 3),
            ("tracking OK (share)", "tracking_ok_share", 3),
            ("camera moved (m)", "moved_m", 2), ("drift at the mark (m)", "drift_m", 3),
            ("free RAM, least (MB)", "ram_free_mb_min", 0), ("swap used (MB)", "swap_used_mb_max", 0),
            ("GPU load, mean (%)", "gpu_load_pct_mean", 0), ("colour pictures/s", "color_hz", 1),
            ("depth pictures/s", "depth_hz", 1), ("VLM answers", "vlm_answers", 0), ("VLM errors", "vlm_errors", 0),
            ("VLM seconds per answer", "vlm_median_s", 2), ("VLM calls cut off", "vlm_cut_off", 0),
            ("VLM waited for VIO (s)", "vlm_waited_s", 1)]
    print(f"\n{s['config']:24s} {'before':>10s} {'with VLM':>10s} {'after':>10s}")
    for name, key, d in rows:
        print(f"{name:24s} " + " ".join(f"{f(s[p].get(key), d):>10s}" for p in ("before", "load", "after")))
    c = s.get("cut_check") or {}
    if "extra_wait_s" in c:
        print(f"\nCutting a VLM call: the next answer took {c['next_after_cut_s']:.1f} s (normal {c['normal_s']:.1f} s) -> "
              + ("the GPU is freed" if c["frees_gpu"] else "the server finished the dropped call first: cutting does NOT help"))
    elif c.get("note"):
        print(f"\nCutting a VLM call: {c['note']}")
    print(f"Priority rule for the VIO: {s.get('rule')}")
    print("RESULT: " + ("PASS" if s["passed"] else "NOT PASSED - " + "; ".join(s["reasons"])), flush=True)


if __name__ == "__main__":
    main()
    sys.exit(0)
