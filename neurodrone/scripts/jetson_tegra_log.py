#!/usr/bin/env python3
"""Log the Jetson's health (tegrastats + the GPU clock from sysfs) while something else uses it, e.g. the stage-2
simulation series that sends its VLM calls to this Jetson. Stop with Ctrl+C: prints the summary (peak memory, swap,
temperature, power, GPU busy share, whether the busy GPU clock fell = throttling) and writes it next to the log.

    $PY $ND/jetson_tegra_log.py --out ~/nd_results/stage2/tegra.jsonl          # on the Jetson, inside screen
    $PY $ND/jetson_tegra_log.py --summary ~/nd_results/stage2/tegra.jsonl      # summary of a finished log
"""
import _path  # noqa: F401
import argparse
import json
import os
import signal
import sys
import time

from neurodrone import jetson as J


def load(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def report(records, window_s):
    s = J.summarize(records, window_s=window_s)
    s["throttled"] = J.throttled(s)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="JSONL log to write (one parsed tegrastats line per interval)")
    ap.add_argument("--summary", help="print the summary of an existing log and exit")
    ap.add_argument("--interval-ms", type=int, default=1000)
    ap.add_argument("--seconds", type=float, default=None, help="stop by itself after this long")
    ap.add_argument("--window-s", type=float, default=300.0, help="first/last window for the GPU-clock comparison")
    a = ap.parse_args(argv)
    if a.summary:
        print(json.dumps(report(load(a.summary), a.window_s), indent=1))
        return 0
    if not a.out:
        ap.error("--out or --summary")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    tl = J.TegraLogger(interval_ms=a.interval_ms, path=a.out).start()
    if not tl.available or not tl.wait_first(5.0):
        print("no tegrastats output (not a Jetson?)", file=sys.stderr)
        tl.stop()
        return 1
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    print(f"logging to {a.out} every {a.interval_ms} ms - Ctrl+C to stop", flush=True)
    t0, last_print = time.monotonic(), 0.0
    try:
        while not stop["now"] and (a.seconds is None or time.monotonic() - t0 < a.seconds):
            time.sleep(0.5)
            if time.monotonic() - last_print >= 60 and tl.records:  # one status line a minute
                r = tl.records[-1]
                print(f"{time.strftime('%H:%M:%S')}  RAM {r.get('ram_used_mb')} MB  swap {r.get('swap_used_mb')} MB  "
                      f"GPU {r.get('gpu_load_pct')} % @ {r.get('gpu_freq_mhz')} MHz  "
                      f"{J.max_temp(r)} C  {J.total_power_w(r)} W", flush=True)
                last_print = time.monotonic()
    except KeyboardInterrupt:
        pass
    tl.stop()
    s = report(tl.records, a.window_s)
    with open(os.path.splitext(a.out)[0] + "_summary.json", "w") as f:
        json.dump(s, f, indent=1)
    print(json.dumps(s, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
