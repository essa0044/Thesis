#!/usr/bin/env python3
"""Two questions about the VIO (Isaac ROS Visual SLAM) that no manual answers and that decide how the drone may be used. Camera and Jetson on a table, 10 minutes,
the VIO running in window 1 (bash /ssd/Thesis/jetson/vio/nd_vslam.sh full). No Pixhawk, no drone.

    python scripts/vio_frame_test.py            # 1. The tracking was lost and is back: does it go on where it was, or does it begin again at zero?
    python scripts/vio_frame_test.py --tilted   # 2. Started with the camera tilted: what does it take for "level"?

Why it matters. The positions count from where the camera was when the VIO was started, along the axes that it had then. NVIDIA promises the same coordinates only
"until a loss of tracking". 1: if it begins again, PX4's heading and the VIO's do not fit any more; in PX4's simulator the drone then flew off (26 Dec 2026).
fly_mission.py lands when the two are more than 15 degrees apart, so the drone is safe, but every loss would end the mission. 2: started tilted by 8 degrees,
a drone that flies "level" sinks by 14 cm per metre; fly_mission.py does not take off then.

It says what to do, step by step, and writes ~/nd_results/stage6a/frame_loss.json or frame_tilted.json."""
import _path  # noqa: F401
import argparse
import json
import math
import os
import sys
import time

import numpy as np

from neurodrone.bridge import FLIGHT_PORT
from neurodrone.vio_feed import VioFeed


def _angle(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def look(feed, seconds: float = 1.0) -> dict:
    """Mean of what the VIO says for a second, from 0.3 s after now (its positions come late)."""
    time.sleep(0.3)
    p, a, t0 = [], [], time.monotonic()
    while time.monotonic() - t0 < seconds:
        p.append(feed.ned)
        a.append(feed.rpy)
        time.sleep(0.02)
    a = np.unwrap(np.array(a), axis=0)
    (n, e, d), (r, pi, y) = np.mean(p, 0), np.degrees(np.mean(a, 0))
    return dict(north_m=round(float(n), 3), east_m=round(float(e), 3), down_m=round(float(d), 3), roll_deg=round(float(r), 1), pitch_deg=round(float(pi), 1),
                heading_deg=round(_angle(float(y)), 1))


def wait_ok(feed, limit_s: float) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        if feed.ned is not None and feed.watch.ok():
            return True
        time.sleep(0.02)
    return False


def _far(a, b) -> float:
    return math.dist((a["north_m"], a["east_m"], a["down_m"]), (b["north_m"], b["east_m"], b["down_m"]))


def after_a_loss(feed, ask, say, times: int = 3, cover_s: float = 2.0, wait_s: float = 20.0) -> dict:
    out = dict(test="after a loss", tries=[])
    ask("1. Camera level on the table, looking at something with structure, 1-3 m away (not a white wall). Then Enter")
    if not wait_ok(feed, wait_s):
        raise SystemExit("no positions from the VIO. Is window 1 running, and does it say 60 positions per second?")
    first = look(feed)
    ask("2. Turn the camera slowly by a quarter turn to the right, still on the table, and let go of it. Then Enter")
    if not wait_ok(feed, wait_s):
        raise SystemExit("the tracking was lost while turning: turn more slowly, more light, more structure. Begin again")
    before = look(feed)
    out["turned_deg"] = round(_angle(before["heading_deg"] - first["heading_deg"]), 1)
    say(f"   it says: turned by {out['turned_deg']:.0f} degrees")
    if abs(out["turned_deg"]) < 45:
        raise SystemExit("less than 45 degrees: nothing could be seen from that. Begin again")
    for k in range(times):
        ask(f"3. Try {k + 1} of {times}. After Enter: COVER both infrared lenses (the two outer ones) with your hand, do not move the camera. Then Enter")
        n = len(feed.watch.breaks)
        say("   COVER them now")
        t0 = time.monotonic()
        while len(feed.watch.breaks) == n and time.monotonic() - t0 < wait_s:
            time.sleep(0.02)
        lost = len(feed.watch.breaks) > n
        after_s = round(time.monotonic() - t0, 2)
        say(f"   lost after {after_s:.1f} s" if lost else f"   not lost within {wait_s:.0f} s")
        time.sleep(cover_s)
        say("   take your HAND AWAY")
        back = wait_ok(feed, wait_s)
        after = look(feed) if back else None
        x = dict(lost=lost, lost_after_s=after_s, back=back, before=before, after=after)
        if back:
            x.update(heading_change_deg=round(_angle(after["heading_deg"] - before["heading_deg"]), 1), moved_m=round(_far(after, before), 3),
                     from_zero_m=round(_far(after, dict(north_m=0, east_m=0, down_m=0)), 3))
            say(f"   back: heading changed by {x['heading_change_deg']:.0f} degrees, position by {100 * x['moved_m']:.0f} cm, although nothing moved")
            before = after
        else:
            say("   it does not come back: start the VIO again (window 1), then this test")
        out["tries"].append(x)
        if not back:
            break
    seen = [x for x in out["tries"] if x["lost"] and x["back"]]
    if not seen:
        v = ("NO LOSS was reported: the motion sensor alone carried it on. Look at how far the position ran away above; cover the lenses for longer (--cover 6)"
             if out["tries"][-1]["back"] else "IT DOES NOT COME BACK by itself after a loss: every loss ends the flight")
    elif max(abs(x["heading_change_deg"]) for x in seen) <= 15 and max(x["moved_m"] for x in seen) <= 0.3:
        v = "it GOES ON where it was. A mission can go on after a loss (the goal is measured again)"
    elif any(abs(x["heading_change_deg"]) > 15 for x in seen):
        v = ("it BEGINS AGAIN with another heading. The drone would land after every loss once it has turned by more than 15 degrees. The way out is prepared: start the VIO with "
             "`ND_REANCHOR=1 bash /ssd/Thesis/jetson/vio/nd_vslam.sh full` (`full 30` if that is your setting; its new coordinates are laid onto the old ones) and run this test again: it must then say GOES ON")
    else:
        v = "the heading stays, but the position jumps. The drone flies on, and the goal is measured again"
    out["verdict"] = v
    say(f"\nRESULT: {v}")
    return out


def started_tilted(feed, ask, say, wait_s: float = 20.0) -> dict:
    ask("1. Window 1: end the VIO (Ctrl+C). Put a book under the BACK of the camera, so that it looks down by 10-20 degrees. Start the VIO again, wait until it says 60 positions. Then Enter")
    if not wait_ok(feed, wait_s):
        raise SystemExit("no positions from the VIO")
    tilted = look(feed)
    say(f"   tilted, it says: nose {tilted['pitch_deg']:+.1f} degrees")
    ask("2. Take the book away: the camera stands level, looking the same way. Then Enter")
    if not wait_ok(feed, wait_s):
        raise SystemExit("the tracking was lost: begin again, move it more slowly")
    level = look(feed)
    say(f"   level, it says: nose {level['pitch_deg']:+.1f} degrees")
    if abs(level["pitch_deg"] - tilted["pitch_deg"]) < 5:
        v = "the two are less than 5 degrees apart: use a thicker book"
    elif abs(level["pitch_deg"]) < 3:
        v = "it finds out by itself what is level (from the motion sensor). It may be started in any position"
    elif abs(tilted["pitch_deg"]) < 3:
        v = "it takes for level what the camera was AT THE START. Always start it while the drone stands level on the floor"
    else:
        v = "neither the one nor the other: send me this file"
    say(f"\nRESULT: {v}")
    return dict(test="started tilted", tilted=tilted, level=level, verdict=v)


def keep_older(path: str) -> None:
    """An earlier result (before ND_REANCHOR=1, for example) becomes <name>_1.json, _2.json, ..."""
    base, k = path[:-len(".json")], 1
    while os.path.exists(f"{base}_{k}.json"):
        k += 1
    if os.path.exists(path):
        os.rename(path, f"{base}_{k}.json")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tilted", action="store_true", help="the second question")
    ap.add_argument("--times", type=int, default=3)
    ap.add_argument("--cover", type=float, default=2.0, help="keep the lenses covered for so long after the loss (s)")
    ap.add_argument("--out", default="~/nd_results/stage6a")
    ap.add_argument("--phone", action="store_true", help="show and read aloud on a phone what to do (neurodrone/phone.py)")
    a = ap.parse_args(argv)
    if a.phone:
        from neurodrone import phone
        phone.attach()
    try:
        feed = VioFeed(port=FLIGHT_PORT)
    except OSError as e:
        raise SystemExit(f"another program is reading the positions ({e}): pgrep -af fly_mission") from None

    def ask(text):
        input(text + " ")
    try:
        r = started_tilted(feed, ask, print) if a.tilted else after_a_loss(feed, ask, print, a.times, a.cover)
    finally:
        feed.close()
    out = os.path.expanduser(a.out)
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "frame_tilted.json" if a.tilted else "frame_loss.json")
    keep_older(path)
    with open(path, "w") as f:
        json.dump(r, f, indent=1)
    print(f"written: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
