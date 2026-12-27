#!/usr/bin/env python3
"""The flights of sim/run_flight_tests.sh: packs them into one small folder and prints the tables for its README.

    python scripts/analyze_flight_tests.py --pack ~/ft_raw results/sim_flight_program      # raw folder -> packed folder, then the tables
    python scripts/analyze_flight_tests.py results/sim_flight_program                      # the tables again
    python scripts/analyze_flight_tests.py results/sim_flight_program results/sim_flight_program/active_search     # two series as one

Packed: flights.json (one entry per flight: what was done, what happened, was it as expected), truth_10hz.npz (one array per flight:
seconds since its start, n, e, d in m, roll, pitch, yaw in rad, the simulator's truth), logs.tar.xz (everything the programs and PX4 wrote)."""
import _path  # noqa: F401
import argparse
import glob
import gzip
import io
import json
import os
import sys
import tarfile

import numpy as np

from sim_flight_tests import verdict

LINES = [  # (name, test); the first that fits
    ("bench, nothing fails", lambda r: r["mode"] == "bench" and r["fault"] == "none"),
    ("bench: {fault}", lambda r: r["mode"] == "bench"),
    ("mission, free way", lambda r: r["mode"] == "mission" and r["fault"] == "none" and r["world"] == "free"),
    ("mission, pole in the way", lambda r: r["mode"] == "mission" and r["fault"] == "none" and r["world"] == "pole"),
    ("mission, the object is not there", lambda r: r["world"] == "notthere" and r["fault"] == "none"),
    ("mission, the object is not there; {fault} during {phase}", lambda r: r["world"] == "notthere"),
    ("mission, the object {where}", lambda r: r["world"].startswith("at") and r["fault"] == "none"),
    ("mission, the object {where}; {fault}", lambda r: r["world"].startswith("at")),
    ("mission, target behind the drone", lambda r: r["mode"] == "mission" and r["fault"] == "none"),
    ("{mode}: PX4's fence at 2 m", lambda r: r["fault"] == "fence"),
    ("{mode}: {fault}", lambda r: r["fault"] in ("table", "tilted", "gps")),
    ("{mode}", lambda r: r["fault"] == "none"),
    ("mission: {fault} during {phase}", lambda r: True),
]
WORDS = {"pause0.4": "VIO silent for 0.4 s", "pause0.8": "VIO silent for 0.8 s", "lost0.8": "VIO silent for 0.8 s, movement meanwhile lost", "newframe0.8": "VIO silent for 0.8 s, then begins again at zero", "jump1": "VIO jumps 1 m",
         "jumpup0.5": "VIO jumps 0.5 m up", "tracking1.5": "tracking lost for 1.5 s", "gone": "VIO gone", "camera": "VIO and pictures gone",
         "depthstop": "no more depth pictures", "depthfreeze": "depth picture frozen", "depthblank": "depth pictures empty", "vlmhang": "VLM never answers",
         "kill": "flight program killed", "hang": "flight program hangs", "linkkill": "link killed", "jetson": "Jetson dead", "cable": "USB cable pulled",
         "hold": "person presses Hold, then Land", "radio": "radio gone", "ctrlc": "Ctrl+C", "estop": "EMERGENCY STOP",
         "table": "VIO started on a table", "tilted": "VIO started tilted by 8 deg", "gps": "GPS with a fix, fence at 3 m",
         "miss0.3": "VLM misses it in 3 of 10 pictures"}
PHASES = {"fly": "the flight to the goal", "search": "the search", "turning": "the first turn", "away": "the search, turned by more than 80 deg", "takeoff": "the take-off (still on the ground)", "climb": "the take-off (in the air)", "landing": "the landing"}
MODES = {"hoverlow": "hover at 0.7 m for 10 s", "hover": "hover at 1 m for 20 s", "hovervlm": "hover while the VLM answers", "hovertwice": "two hovers, PX4 not restarted",
         "hoverlong": "hover at 1 m for 2 min", "square": "square of 1 m", "line": "line towards a wall", "lineavoid": "line around a pole"}
NOISE = {0.3: ", medium sensor noise", 1.0: ", strong sensor noise"}
POLE, REACH = (2.7, -0.1, 0.08), 0.42  # the world "pole" of sih_world.py: north, east, half its thickness; how far the propellers reach from the drone's centre (m)
NUMBERS = ("ground_after_s", "ground_dist_m", "land_mode_after_s", "target_m", "closest_m", "air_s", "vlm_answers", "loop_worst_s", "gcs_knows_it_flies_after_s")


def where(world: str) -> str:
    """The worlds at0 ... at345 of sih_world.py: so many degrees to the right of straight ahead."""
    deg = int(world[2:])
    return {0: "straight ahead", 180: "straight behind"}.get(deg) or (f"{deg} deg to the right" if deg < 180 else f"{360 - deg} deg to the left")


def line_of(r) -> str:
    name = next(n for n, fits in LINES if fits(r))
    mode = "line" if r["fault"] == "fence" else MODES.get(r["mode"], r["mode"])
    at = where(r["world"]) if r["world"].startswith("at") else ""
    laid = "" if not r.get("reanchor") else ", laid onto the old coordinates (ND_REANCHOR=1)" if r["fault"] == "newframe0.8" else ", ND_REANCHOR=1"
    return name.format(fault=WORDS.get(r["fault"], r["fault"]), phase=PHASES.get(r["phase"], r["phase"]), mode=mode, where=at) + laid + NOISE.get(r.get("imu_noise"), "")


def summary(rows):
    """One entry per kind of flight, in the order of flying: n, ok, and (median, largest) of every number."""
    out, seen = [], {}
    for r in rows:
        seen.setdefault(line_of(r), []).append(r)
    for name, rs in seen.items():
        x = dict(name=name, n=len(rs), ok=sum(bool(r["ok"]) for r in rs))
        for k in NUMBERS:
            v = [r[k] for r in rs if r.get(k) is not None]
            x[k] = (round(float(np.median(v)), 2), round(float(max(v)), 2)) if v else None
            x[k + "_min"] = round(float(min(v)), 2) if v else None
        out.append(x)
    return out


def markdown(table) -> str:
    def f(v):
        return "-" if v is None else f"{v[0]:g} ({v[1]:g})"
    head = ("| Case | As expected | On the ground after (s) | ... m away | PX4 in Land after (s) | From the target (m) | Closest to anything (m) | In the air (s) |\n"
            "|---|---|---|---|---|---|---|---|\n")
    return head + "".join(f"| {x['name']} | {x['ok']} of {x['n']} | {f(x['ground_after_s'])} | {f(x['ground_dist_m'])} | {f(x['land_mode_after_s'])} | {f(x['target_m'])} | "
                          f"{'-' if x['closest_m'] is None else format(x['closest_m_min'], 'g')} | {f(x['air_s'])} |\n" for x in table)


def flown(r, T):
    """The part of the true path (seconds, n, e, d, ...) in which the flight program steered: from OFFBOARD to the landing."""
    when = dict(reversed([(k, w - r["truth_t0_wall"]) for k, w in r["events"]]))
    return T[(T[:, 0] >= when.get("offboard", np.inf)) & (T[:, 0] <= when.get("landing", np.inf))]


def by_noise(rows, truth):
    """How far the drone wanders while it hovers, and how near it comes to the pole, for every strength of the motion sensors' noise."""
    out = []
    for noise in sorted({r["imu_noise"] for r in rows}):
        rs = [r for r in rows if r["imu_noise"] == noise and r["fault"] == "none" and r["name"] in truth]
        off, sd, near = [], [], []
        for r in rs:
            P = flown(r, truth[r["name"]])
            if r["mode"] == "hover":
                P = P[P[:, 0] > P[0, 0] + 2.0]
                d = np.hypot(P[:, 1] - np.median(P[:, 1]), P[:, 2] - np.median(P[:, 2]))
                off.append(float(d.max()))
                sd.append(float(np.sqrt(np.mean(d ** 2))))
            elif r["mode"] == "mission" and r["world"] == "pole":
                near.append(float((np.hypot(P[:, 1] - POLE[0], P[:, 2] - POLE[1]) - POLE[2]).min()))
        out.append(dict(noise=noise, hovers=len(off), wander_m=sd, farthest_m=off, near_m=near))
    return out


def slim(line: bytes) -> bytes:
    """One line of a log with five decimals per number: 15 digits of noise cannot be packed."""
    try:
        return json.dumps(json.loads(line, parse_float=lambda x: round(float(x), 5))).encode()
    except ValueError:  # the last line of a program that was killed
        return line


def pack(src: str, dst: str) -> None:
    os.makedirs(dst, exist_ok=True)
    dirs = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(src, "*", "result.json")))
    flights, truth = [], {}
    for d in dirs:
        with open(os.path.join(d, "result.json")) as f:
            r = json.load(f)
        was, (r["ok"], r["expected"]) = r["ok"], verdict(r)
        if r["ok"] != was:
            r["ok_as_flown"] = was  # the rule of the day of the flight said something else
        flights.append(r)
        p = os.path.join(d, "truth.npz")
        if os.path.exists(p):
            T = np.load(p)["truth"][::2]
            T[:, 0] -= T[0, 0]
            truth[os.path.basename(d)] = T.astype(np.float32)
            flights[-1]["truth_t0_wall"] = float(np.load(p)["truth"][0, 0])
    with open(os.path.join(dst, "flights.json"), "w") as f:
        json.dump(flights, f, indent=0)
    np.savez_compressed(os.path.join(dst, "truth_10hz.npz"), **truth)
    with tarfile.open(os.path.join(dst, "logs.tar.xz"), "w:xz") as t:
        for d in dirs:
            for p in sorted(glob.glob(os.path.join(d, "**", "*"), recursive=True)):
                if p.endswith(".jsonl.gz"):  # unpacked, xz saves far more
                    with gzip.open(p) as f:
                        b = b"".join(slim(x) + b"\n" for x in f.read().splitlines())
                    i = tarfile.TarInfo(os.path.relpath(p, src)[:-3])
                    i.size, i.mtime = len(b), int(os.path.getmtime(p))
                    t.addfile(i, io.BytesIO(b))
                elif os.path.isfile(p) and not p.endswith((".npz", ".jpg", ".ulg", "result.json")):
                    t.add(p, arcname=os.path.relpath(p, src))


def load(folder: str):
    with open(os.path.join(folder, "flights.json")) as f:
        return json.load(f)


def load_all(folders):
    """Several packed series as one: the flights and their true paths; with more than one folder the names begin with 1:, 2:, ..."""
    rows, truth = [], {}
    for i, folder in enumerate(folders, 1):
        first = f"{i}:" if len(folders) > 1 else ""
        rows += [dict(r, name=first + r["name"]) for r in load(folder)]
        with np.load(os.path.join(folder, "truth_10hz.npz")) as z:
            truth.update({first + k: z[k] for k in z.files})
    return rows, truth


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="+", help="packed series; several are taken together")
    ap.add_argument("--pack", metavar="RAW", default=None)
    a = ap.parse_args(argv)
    if a.pack:
        pack(a.pack, a.folder[0])
    rows, truth = load_all(a.folder)
    print(f"{len(rows)} flights, {sum(bool(r['ok']) for r in rows)} as expected\nmedian (largest)\n")
    print(markdown(summary(rows)))
    print("| Sensor noise | Hovers | off its place, root mean square (m) | farthest (m) | Flights around the pole | nearest, median (smallest) (m) | nearer than the propellers reach |\n|---|---|---|---|---|---|---|")
    for q in by_noise(rows, truth):
        if q["near_m"] or q["wander_m"]:
            print(f"| {q['noise']:g} | {q['hovers']} | " + (f"{np.mean(q['wander_m']):.2f} | {max(q['farthest_m']):.2f}" if q["wander_m"] else "- | -") + f" | {len(q['near_m'])} | "
                  + (f"{np.median(q['near_m']):.2f} ({min(q['near_m']):.2f}) | {sum(v < REACH for v in q['near_m'])} |" if q["near_m"] else "- | - |"))
    print()
    for r in rows:
        if "ok_as_flown" in r:
            print("judged again:", r["name"], "-", r["ok_as_flown"], "->", r["ok"], "-", r["expected"])
        if not r["ok"]:
            print("NOT as expected:", r["name"], "-", r.get("expected"), "-", r.get("outcome"), r.get("why"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
