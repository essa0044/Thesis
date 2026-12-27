"""GO or NO GO: what has to be true before the drone may arm. judge() only judges; scripts/fly_mission.py collects the facts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

LIMITS = dict(color_age_s=0.6, depth_age_s=0.3, vio_hz=45.0, vio_gap_s=0.2, vio_still_m=0.05, lag_ms=200.0, lag_diff_ms=30.0,
              apart_m=0.3, turned_deg=5.0, tilted_deg=3.0, battery=0.5, ram_mb=500.0, disk_gb=2.0, measured=0.2)
FLIES = ("hover", "line", "square", "mission")


@dataclass
class Check:
    name: str
    level: str  # ok, warn, NO
    text: str


def judge(f: dict, mode: str, vlm: bool, lim: dict = LIMITS) -> List[Check]:
    """f: the facts (None = not known or not there). vlm: does this run ask the VLM?"""
    out: List[Check] = []

    def add(name, good, text, bad="NO"):
        out.append(Check(name, "ok" if good else bad, text))

    def num(v, fmt):
        return "?" if v is None else format(v, fmt)
    flies, hand = mode in FLIES, mode == "carry"
    ca, da = f["color_age"], f["depth_age"]
    add("camera", ca <= lim["color_age_s"] and da <= lim["depth_age_s"],
        f"colour picture {ca:.2f} s old, depth {da:.2f} s (at most {lim['color_age_s']} / {lim['depth_age_s']})")
    add("depth", (f["measured"] or 0) >= lim["measured"], f"{100 * (f['measured'] or 0):.0f} % of the way ahead measured", "warn")
    add("VIO", f["vio_ok"] and f["vio_hz"] >= lim["vio_hz"] and f["vio_gap"] <= lim["vio_gap_s"],
        f"{f['vio_hz']:.0f} positions/s (at least {lim['vio_hz']:.0f}), longest pause {f['vio_gap']:.2f} s, tracking {'ok' if f['vio_ok'] else 'NOT ok'}")
    add("VIO at rest", f["vio_still_m"] <= lim["vio_still_m"], f"moved by {100 * f['vio_still_m']:.0f} cm while the drone stood still "
        f"(at most {100 * lim['vio_still_m']:.0f})", "warn" if hand else "NO")
    lag, told = f["vio_lag_ms"], f["ev_delay"]
    if told is None:
        add("VIO's age", lag <= lim["lag_ms"], f"a position is {lag:.0f} ms old when it arrives")
    else:
        add("VIO's age", lag <= lim["lag_ms"] and abs(lag - told) <= lim["lag_diff_ms"],
            f"a position is {lag:.0f} ms old when it arrives, PX4 was told {told:.0f} (px4_params.py apply --profile vio --cam ... --lag {lag:.0f} --yes, then restart the Pixhawk)")
    if f["px4"] is not None:
        add("PX4", bool(f["px4"]), f"connected, mode {f['mode'] or '?'}" if f["px4"] else "no connection")
        ap = f["apart"]
        add("PX4 follows the VIO", ap is not None and ap <= lim["apart_m"], f"their positions differ by {num(ap, '.2f')} m (at most {lim['apart_m']})")
        if f["askew"] is not None:
            turned, tilted = f["askew"]
            add("heading", turned <= lim["turned_deg"], f"PX4 and the VIO look {turned:.0f} deg apart (at most {lim['turned_deg']:.0f})" + (
                "" if turned <= lim["turned_deg"] else ". The VIO was started again while PX4 went on: restart the Pixhawk (px4_params.py reboot, wait 15 s)"),
                "warn" if hand else "NO")
            add("level", tilted <= lim["tilted_deg"], f"what is level for the VIO is tilted by {tilted:.1f} deg (at most {lim['tilted_deg']:.0f})" + (
                "" if tilted <= lim["tilted_deg"] else ". Start the VIO again while the drone stands level on the floor. The same again: the camera is not mounted level"),
                "warn" if hand else "NO")
        wrong = [r for r in (f["params"] or []) if r[3] != "ok"]
        add("PX4's settings", f["params"] is not None and not wrong, "as in px4_params.py" if not wrong else
            "different from px4_params.py: " + ", ".join(f"{r[0]} = {r[2]} instead of {r[1]}" for r in wrong[:6]), "NO" if flies else "warn")
        add("camera's place", f["cam_offset"] is not None and any(abs(v) > 1e-6 for v in f["cam_offset"]),
            f"PX4 was told {f['cam_offset']} m in front of / right of / below the centre", "warn")
        add("fence", bool(f["fence"]), "PX4 lands outside the fence" if f["fence"] else "no fence set (px4_params.py --profile failsafe --fence R H)", "warn")
        if f.get("px4_log") is not None:
            add("PX4's log", f["px4_log"], "keeps the visual positions" if f["px4_log"] else "would leave the visual positions out: px4_params.py apply --profile log --yes, then restart the Pixhawk", "warn")
        b = f["battery"]
        # with the USB cable in, PX4 v1.17.0 skips its power check (powerCheck.cpp): it arms without a battery, and the motors start when somebody plugs one in
        add("battery", b is not None and b >= lim["battery"], "PX4 sees none: battery in first, then arm" if b is None else f"{100 * b:.0f} % (at least {100 * lim['battery']:.0f})",
            "NO" if flies or (b is None and mode == "bench") else "warn")
    if vlm:
        add("VLM", f["vlm_s"] is not None, "no answer" if f["vlm_s"] is None else f"answered in {f['vlm_s']:.1f} s: {f['vlm_text'][:80]}")
        add("VLM's priority", bool(f["priority"]), "last in line for the processor" if f["priority"] else "not set: bash jetson/vio/nd_priority.sh on", "warn")
    add("memory", f["ram_free_mb"] >= lim["ram_mb"], f"{f['ram_free_mb']:.0f} MB free (at least {lim['ram_mb']:.0f})")
    add("disk", f["disk_free_gb"] >= lim["disk_gb"], f"{f['disk_free_gb']:.0f} GB free for the logs")
    if flies:
        add("Wi-Fi", not f["wifi"] or f.get("wifi_goes_off"), "off" if not f["wifi"] else "goes off when you arm, and on again after the landing" if f.get("wifi_goes_off")
            else "still on (--wifi-off switches it off for the flight)", "warn")
    return out
