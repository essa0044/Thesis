#!/usr/bin/env python3
"""The whole lab day of stage 6a in one text: do VIO and VLM fit on the Jetson together, and what follows? [any computer]

    python scripts/analyze_stage6a.py ~/nd_results/stage6a --figure fig_stage6a.png

Reads everything that the steps of jetson/README.md, stage 6a, have written into the folder: the load tests (ir_1, full_1, full_norule, flyzone_1 ...), what the VIO does after a loss
(frame_loss.json, frame_tilted.json), the blank wall (wall_off, wall_on) and the carried runs (carry_1 ...). Whatever is missing is named. Written: stage6a.md, stage6a.json.
Limits (set before the first run, scripts/vio_load_test.py): while the VLM computes at least 30 positions per second (25 when the camera takes only 30 pictures) in the worst 5 s, no pause over 0.2 s, tracking never lost, at least
500 MB free, at most 0.2 m off at the mark. The blank wall: 5 stops in 5 approaches."""
import _path  # noqa: F401
import argparse
import glob
import json
import os
import sys

import numpy as np

from analyze_flights import one

PHASES = (("before", "alone"), ("load", "with the VLM"), ("after", "alone again"))


def _json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def collect(folder) -> dict:
    """Everything that is there: load tests, walls, carried runs, the two questions about the coordinates."""
    out = dict(load={}, wall={}, carry={}, loss=_json(os.path.join(folder, "frame_loss.json")), tilted=_json(os.path.join(folder, "frame_tilted.json")))
    for d in sorted(glob.glob(os.path.join(folder, "*/"))):
        name = os.path.basename(os.path.normpath(d))
        s, g = _json(os.path.join(d, "summary.json")), _json(os.path.join(d, "guard_summary.json"))
        if s and "load" in s and "config" in s:
            out["load"][name] = s
        elif g:
            out["wall"][name] = g
        elif glob.glob(os.path.join(d, "flight.jsonl*")):
            out["carry"][name] = one(d)
    return out


def f(v, d=1, unit="") -> str:
    return "-" if v is None else f"{v:.{d}f}{unit}"


def load_table(load) -> str:
    head = ["test", "phase", "positions/s, worst 5 s", "longest pause", "age, median / 99 %", "tracking ok", "off at the mark", "free memory", "VLM answers", "s per answer", "cut off"]
    rows = []
    for name, s in load.items():
        for key, words in PHASES:
            p = s[key]
            t = p.get("tracking_ok_share")
            rows.append([f"{name} ({s['config']}, rule {s['rule']})" if key == "before" else "", words, f(p["rate_hz_worst_window"]), f(p["longest_gap_s"], 2, " s"),
                         f"{f(None if p['lag_s_median'] is None else 1000 * p['lag_s_median'], 0)} / {f(None if p['lag_s_p99'] is None else 1000 * p['lag_s_p99'], 0)} ms",
                         "-" if t is None else f"{100 * t:.1f} %", f(p["drift_m"], 2, " m"), f(p["ram_free_mb_min"], 0, " MB"),
                         str(p.get("vlm_answers", "")), f(p["vlm_median_s"]) if key == "load" else "", str(p.get("vlm_cut_off", ""))])
        rows.append(["", "**" + ("PASS" if s["passed"] else "NOT PASSED") + "**"] + [""] * 4 + ["" if s["passed"] else "; ".join(s["reasons"])] + [""] * 4)
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def decide(c) -> list:
    """What follows from the results: the table "What the results mean" of jetson/README.md, stage 6a, in words."""
    out, load = [], c["load"]

    def tests(word):
        return {n: s for n, s in load.items() if n.startswith(word) and s["rule"] == "on"}
    ir, full, half, zone = tests("ir"), {n: s for n, s in tests("full").items() if not n.startswith("full30")}, tests("full30"), tests("flyzone")

    def ok(ts):
        return bool(ts) and all(s["passed"] for s in ts.values())

    def why(ts):
        return "; ".join(dict.fromkeys(r for s in ts.values() for r in s["reasons"]))
    if not full:
        out.append("MISSING: the test that decides, full_1 (step 4)")
    elif ok(full):
        out.append("VIO and VLM fit together in the way the flight needs it (full passed). First flights still with --vlm-when search, which is the default of a mission")
    elif any("without the VLM" not in r and ("RAM" in r or "swap" in r) for s in full.values() for r in s["reasons"]):
        out.append(f"MEMORY is short ({why(full)}): smaller VLM, first qwen3-vl:2b-instruct-q8_0 (every script takes --model), then again")
    elif any((s["before"]["rate_hz_worst_window"] or 0) < 30 or s["before"]["longest_gap_s"] > 0.2 or (s["before"]["tracking_ok_share"] or 0) < 1 for s in full.values()):
        out.append(f"The VIO is weak even without the VLM ({why(full)}): camera, blue USB port, light, clocks (bash jetson/day.sh). Nothing to do with the VLM")
    elif ok(half):
        out.append("Only 30 pictures per second pass: start the VIO with `nd_vslam.sh full 30`, and give every fly_mission.py and lab_series.py --min-hz 22")
    else:
        out.append(f"They do NOT fit at 60 pictures per second ({why(full)}). " + ("30 per second neither: " + why(half) + ". Then a smaller VLM (--model qwen3-vl:2b-instruct-q8_0). That neither: this is the result; what can still be done: docs/PLAN.md, end of section 3" if half else "Next: step 4 with `full 30`"))
    use = half if not ok(full) and ok(half) else full  # the setting that will be flown: its numbers count from here on
    if ir and not ok(ir):
        out.append(f"Infrared only did not pass either: {why(ir)}")
    cut = [s["cut_check"]["frees_gpu"] for s in load.values() if (s.get("cut_check") or {}).get("frees_gpu") is not None]
    if cut and not all(cut):
        out.append("Cutting a VLM call does not free the GPU: only --vlm-when search protects the VIO")
    if any(s["load"].get("vlm_cut_off", 0) > s["load"].get("vlm_answers", 0) for s in use.values()):
        out.append("More VLM calls were cut off than answered: the VIO is safe, but the search will be slow")
    lag = [s["load"]["lag_s_median"] for s in use.values() if s["load"].get("lag_s_median") is not None]
    if lag:
        out.append(f"A position is {1000 * np.median(lag):.0f} ms old when it arrives: this number for `px4_params.py apply --profile vio --lag` (fly_mission.py measures it again with the Pixhawk)")
    if not zone:
        out.append("MISSING: the walk through the fly zone (flyzone_1 to 3, step 7)")
    else:
        off = [p for s in zone.values() for p in (s["before"]["drift_m"], s["load"]["drift_m"], s["after"]["drift_m"]) if p is not None]
        out.append(f"Fly zone: {'good' if ok(zone) else 'NOT good: ' + why(zone)}; back at the mark {f(min(off), 2)} to {f(max(off), 2)} m off ({len(off)} rounds)"
                   + ("" if ok(zone) else ". Posters, tape on the floor, more light, again; still bad: this is the result, docs/PLAN.md, end of section 3") if off else "Fly zone: no loop measured")
    if c["loss"] is None:
        out.append("MISSING: what the VIO does after a loss (vio_frame_test.py, step 5b)")
    else:
        out.append(f"After a loss: {c['loss']['verdict']}")
    out.append("MISSING: what it takes for level (vio_frame_test.py --tilted, step 5b)" if c["tilted"] is None else f"Level: {c['tilted']['verdict']}")
    w = c["wall"].get("wall_off")
    if w is None:
        out.append("MISSING: the blank wall with the projector off (wall_off, step 6)")
    else:
        d = [x for x in w["first_block_dist_m"] if x is not None]
        little = sum("measured" in r for r in w.get("block_reasons", []))
        out.append(f"Blank wall, projector off: {w['block_events']} stops" + (f" at {min(d):.2f} to {max(d):.2f} m" if d else "") + (f", {little} of them because too little was measured" if little else "")
                   + f"; least share of the picture with a depth: {f(w.get('measured_share_min'), 2)}. " + ("Good" if w["block_events"] >= 5 and min(d, default=9.9) >= 0.8 else "NOT good: posters or tape on plain walls before anything flies"))
    n = len(c["carry"])
    good = sum(r["outcome"].startswith("arrived") for r in c["carry"].values())
    out.append(f"The flight program in your hands: {good} of {n} arrived" if n else "MISSING: the flight program carried by hand (carry_1 to 3, step 8)")
    return out


def report(c) -> str:
    out = ["# Stage 6a: VIO and VLM together on the Jetson", "", "## What follows", ""] + [f"- {x}" for x in decide(c)] + [""]
    if c["load"]:
        out += ["## Load tests", "", load_table(c["load"]), ""]
    if c["loss"]:
        out += ["## After a loss of the tracking", ""] + [f"- try {k}: " + (f"lost after {x['lost_after_s']} s, back: heading changed by {x['heading_change_deg']} degrees, place by {x['moved_m']} m" if x["lost"] and x["back"] else
                                                          "did not come back" if x["lost"] else f"not lost; place changed by {x.get('moved_m')} m") for k, x in enumerate(c["loss"]["tries"], 1)] + [""]
    if c["wall"]:
        out += ["## Blank wall", ""] + [f"- {n}: {w['block_events']} stops at {w['first_block_dist_m']} m; share with a depth: least {w.get('measured_share_min')}, median {w.get('measured_share_median')}" for n, w in c["wall"].items()] + [""]
    if c["carry"]:
        out += ["## Carried by hand", ""] + [f"- {n}: {r['outcome']}, {r['seconds']} s, {r['answers']} answers, VIO lost {r['vio_lost']} times, tape {r['tape_m']} m" for n, r in c["carry"].items()] + [""]
    return "\n".join(out)


def figure(folder, names, path) -> None:
    """Positions per second and the age of the positions over time, with the VLM's calls in grey: with the rule and without it."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(2, len(names), figsize=(7.2, 3.8), sharex="col", sharey="row", squeeze=False, layout="constrained")
    for k, name in enumerate(names):
        s = _json(os.path.join(folder, name, "summary.json"))
        with open(os.path.join(folder, name, "vio.jsonl")) as fh:
            p = [(r["t"], r.get("lag")) for r in map(json.loads, fh) if r["k"] == "pose"]
        t0 = s["times"]["before"][0]
        t = np.array([x[0] for x in p]) - t0
        edges = np.arange(0, s["times"]["after"][1] - t0, 1.0)
        n, _ = np.histogram(t, edges)
        for a in ax[:, k]:
            for b, e, _how in s.get("vlm_calls", []):
                a.axvspan(b - t0, e - t0, color="0.88", lw=0, zorder=0)
        ax[0, k].plot(edges[:-1] + 0.5, n, color="#2a78d6", lw=1)
        ax[0, k].axhline(30, color="0.4", ls=":", lw=1)
        ax[1, k].plot(t, [1000 * (x[1] or np.nan) for x in p], color="#2a78d6", lw=0.5)
        ax[0, k].set_title(f"{name}, " + ("the VIO goes first" if s["rule"] == "on" else "without the rule"), loc="left", fontsize=9)
        ax[1, k].set_xlabel("time (s); grey: the VLM computes")
    ax[0, 0].set(ylabel="positions per second", ylim=(0, None))
    ax[1, 0].set(ylabel="age on arrival (ms)", ylim=(0, None))
    fig.savefig(path, dpi=400)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--figure", default=None)
    a = ap.parse_args(argv)
    folder = os.path.expanduser(a.folder)
    c = collect(folder)
    if not any(c.values()):
        print(f"nothing of stage 6a in {folder}")
        return 1
    text = report(c)
    print(text)
    with open(os.path.join(folder, "stage6a.md"), "w") as fh:
        fh.write(text + "\n")
    with open(os.path.join(folder, "stage6a.json"), "w") as fh:
        json.dump(dict(follows=decide(c), **{k: v for k, v in c.items() if k != "load"}, load={n: {k: v for k, v in s.items() if k != "vlm_calls"} for n, s in c["load"].items()}), fh, indent=1)
    if a.figure:
        names = [n for n in ("full_1", "full30_1", "full_norule") if n in c["load"]] or list(c["load"])[:2]
        if names:
            figure(folder, names, a.figure)
    return 0


if __name__ == "__main__":
    sys.exit(main())
