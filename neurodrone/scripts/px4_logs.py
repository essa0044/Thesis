#!/usr/bin/env python3
"""Fetch PX4's own flight logs from the Pixhawk's SD card over the USB cable. [JETSON, window 2, propellers off, no flight program running]

    python scripts/px4_logs.py list                                          # what is on the card
    python scripts/px4_logs.py get --last 5 --out ~/nd_results/stage7/px4    # the five newest
    python scripts/analyze_ulog.py ~/nd_results/stage7/px4                   # and what they say

PX4 writes one log from every arming to the disarming. It knows what our logs cannot: vibration, the motors, the battery, and what happened after the Jetson was gone.
Without internet PX4 learns the date only from QGroundControl; a log of 1970 was written before the two were connected. A log that is there already with the same size is skipped.
The other way: QGroundControl > Analyze Tools > Log Download (slow over the radio; take the Pixhawk's USB cable to the laptop)."""
import _path  # noqa: F401
import argparse
import asyncio
import os
import sys

from neurodrone.px4_link import usb_url


def name_of(e) -> str:
    day = "".join(c for c in str(e.date)[:19] if c.isdigit())
    return f"px4_{e.id:04d}_{day[:8]}_{day[8:14] or '000000'}.ulg"


async def fetch(log_files, e, folder, say=print) -> str:
    path = os.path.join(folder, name_of(e))
    if os.path.exists(path) and os.path.getsize(path) == e.size_bytes:
        say(f"  {os.path.basename(path)} is there already")
        return path
    part, shown = path + ".part", 0.0
    if os.path.exists(part):
        os.remove(part)
    async for p in log_files.download_log_file(e, part):
        if p.progress - shown >= 0.1:
            shown = p.progress
            say(f"  {os.path.basename(path)}  {100 * shown:.0f} % of {e.size_bytes / 1e6:.1f} MB")
    os.replace(part, path)
    return path


async def run(a) -> int:
    from neurodrone.vehicle import _mavsdk
    drone = _mavsdk()[0]()
    await drone.connect(system_address=a.connect)

    async def connected():
        async for s in drone.core.connection_state():
            if s.is_connected:
                return
    try:
        await asyncio.wait_for(connected(), 20)
    except (TimeoutError, asyncio.TimeoutError):
        print(f"no Pixhawk at {a.connect}. Is the cable in? Is a flight program still running (pgrep -af px4_link)?")
        return 1
    try:
        found = sorted(await asyncio.wait_for(drone.log_files.get_entries(), 60), key=lambda e: e.id)
    except Exception as e:  # noqa: BLE001  the card is empty or missing
        print(f"PX4 gives no list of logs: {e!r}")
        return 1
    if a.cmd == "list":
        for e in found:
            print(f"{e.id:5d}  {e.date}  {e.size_bytes / 1e6:7.1f} MB")
        print(f"{len(found)} logs")
        return 0
    out = os.path.expanduser(a.out)
    os.makedirs(out, exist_ok=True)
    for e in found[-a.last:]:
        print(await fetch(drone.log_files, e, out))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "get"])
    ap.add_argument("--last", type=int, default=1, help="how many of the newest logs")
    ap.add_argument("--out", default="~/nd_results/px4_logs")
    ap.add_argument("--connect", default=usb_url())
    return asyncio.run(run(ap.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
