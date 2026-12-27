#!/usr/bin/env python3
"""What does the flight program see? Looks for a few seconds at everything that comes out of the VIO's container and says for each part whether it is right, and if not, where to look.
The first thing to run when fly_mission.py says NO to the camera or the VIO. [JETSON, window 2, with the VIO running in window 1]

    python scripts/bridge_check.py                  # 5 s
    python scripts/bridge_check.py --watch          # one line per second until Ctrl+C: carry the camera and watch the numbers

It also saves the newest colour and depth picture (look_color.jpg, look_depth.jpg): is the lens free, is the picture upright, does something of the drone stand in it?"""
import _path  # noqa: F401
import argparse
import math
import os
import sys
import time

import numpy as np

from neurodrone.bridge import FLIGHT_PORT, SHM_DIR
from neurodrone.bridge_camera import BridgeCameras
from neurodrone.vio_feed import VioFeed

CONTAINER = "[JETSON, in the container] "
WAY_OUT = {
    "no color": f"window 1 must run `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full` (not `ir`). There, in a second shell: {CONTAINER}ros2 topic hz /camera/color/image_raw, and ls -la /dev/shm/nd_*",
    "no depth": f"as for the colour; {CONTAINER}ros2 topic hz /camera/depth/image_rect_raw",
    "old": "the file is from an earlier run: the bridge does not write any more. Look at window 1 for errors of nd_bridge.py, start the VIO again",
    "slow": "the camera sends less than it should: blue USB port? (bash jetson/day.sh --look). Is something else busy (top, tegrastats)?",
    "no vio": f"no positions. {CONTAINER}ros2 topic hz /visual_slam/tracking/vo_pose_covariance: nothing there = the VIO has not started or has lost everything (camera at rest? enough light and structure in the picture?); "
              "about 60 there = the bridge does not send",
    "tracking": "the VIO does not trust itself: more light, more structure in the picture, move more slowly, nothing in front of the two outer lenses",
    "lag": "positions come late: is the VLM's priority set (bash jetson/vio/nd_priority.sh show), are the clocks up (sudo jetson_clocks)?",
}


def look(cams, feed, seconds: float) -> dict:
    t0, n0, seen, last, gap, lags, t_pose = time.monotonic(), feed.n, dict(color=0, depth=0), dict(color=None, depth=None), 0.0, [], time.monotonic()
    n = feed.n
    while time.monotonic() - t0 < seconds:
        for name, get in (("color", cams.rgb), ("depth", cams.depth)):
            a, _age = get()
            if a is not None and a is not last[name]:
                seen[name], last[name] = seen[name] + 1, a
        if feed.n != n:
            gap, t_pose, n = max(gap, time.monotonic() - t_pose), time.monotonic(), feed.n
            lags.append(feed.lag_s)
        time.sleep(0.003)
    dt = time.monotonic() - t0
    r = dict(vio_hz=(feed.n - n0) / dt, vio_gap=max(gap, time.monotonic() - t_pose), lag_ms=1000 * float(np.median(lags)) if lags else None, tracking=feed.watch.tracking, breaks=len(feed.watch.breaks))
    for name, get in (("color", cams.rgb), ("depth", cams.depth)):
        a, age = get()
        r[name] = None if a is None else dict(hz=max(0, seen[name] - 1) / dt, size=f"{a.shape[1]}x{a.shape[0]}", age=age)
    d = cams.depth()[0]
    r["measured"] = None if d is None else float((np.isfinite(d) & (d > 0)).mean())
    return r


def judge(r) -> list:
    """[(part, fine?, what it is like, way out)]"""
    out = []
    for name, least in (("color", 4), ("depth", 15)):
        c = r[name]
        if c is None:
            out.append((name, False, "no pictures", WAY_OUT[f"no {name}"]))
            continue
        text = f"{c['hz']:.0f} per second, {c['size']}, {c['age']:.2f} s old" + (f", {100 * r['measured']:.0f} % of it measured" if name == "depth" else "")
        how = "old" if c["age"] > 2 else "slow" if c["hz"] < least else ""
        out.append((name, not how, text, WAY_OUT.get(how, "")))
    if r["vio_hz"] == 0:
        out.append(("VIO", False, "no positions", WAY_OUT["no vio"]))
    else:
        how = "tracking" if not r["tracking"] else "slow" if r["vio_hz"] < 45 or r["vio_gap"] > 0.2 else "lag" if r["lag_ms"] > 200 else ""
        out.append(("VIO", not how, f"{r['vio_hz']:.0f} positions per second, longest pause {r['vio_gap']:.2f} s, {r['lag_ms']:.0f} ms old, tracking {'ok' if r['tracking'] else 'LOST'}, lost or jumped {r['breaks']} times",
                    WAY_OUT.get(how, "")))
    return out


def where(feed) -> str:
    if feed.position() is None:
        return "no position"
    n, e, d = feed.position()
    r, p, y = (math.degrees(v) for v in feed.rpy)
    return f"forward {n:+.2f} m, right {e:+.2f} m, up {-d:+.2f} m from where the VIO was started; heading {y:+.0f}, nose {p:+.0f}, tilted to the right {r:+.0f} deg"


def save(cams, folder) -> list:
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    out = []
    a, d = cams.rgb()[0], cams.depth()[0]
    if a is not None:
        out.append(os.path.join(folder, "look_color.jpg"))
        Image.fromarray(a).save(out[-1], quality=88)
    if d is not None:
        out.append(os.path.join(folder, "look_depth.jpg"))
        g = np.where(np.isfinite(d) & (d > 0), 255 - np.clip(np.nan_to_num(d) / 6.0, 0, 1) * 225, 0).astype(np.uint8)  # near = bright, not measured = black
        Image.fromarray(g).save(out[-1], quality=88)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--out", default="~/nd_results/look")
    ap.add_argument("--shm-dir", default=SHM_DIR)
    ap.add_argument("--port", type=int, default=FLIGHT_PORT)
    a = ap.parse_args(argv)
    try:
        feed = VioFeed(port=a.port)
    except OSError:
        print("Another program is reading the positions: pgrep -af fly_mission    End it: pkill -9 -f fly_mission")
        return 1
    cams = BridgeCameras(a.shm_dir)
    try:
        if a.watch:
            while True:
                r = look(cams, feed, 1.0)
                print(f"{r['vio_hz']:3.0f} positions/s, {'tracking ok  ' if r['tracking'] else 'tracking LOST'}  {where(feed)}", flush=True)
        rows = judge(look(cams, feed, a.seconds))
        for name, fine, text, way in rows:
            print(f"  {'ok ' if fine else 'NO '} {name:6s} {text}" + (f"\n        -> {way}" if way else ""))
        print(f"       place  {where(feed)}")
        for p in save(cams, os.path.expanduser(a.out)):
            print(f"       picture {p}")
        return 0 if all(x[1] for x in rows) else 1
    except KeyboardInterrupt:
        return 0
    finally:
        feed.close()


if __name__ == "__main__":
    sys.exit(main())
