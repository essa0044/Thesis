#!/usr/bin/env python3
"""Stage 3 of the deployment plan: the RealSense D435i on a table or tripod with the Jetson, no drone (Chapter 6).

    python scripts/realsense_bench.py depth   --out ~/nd_results/stage3/depth  [--emitter both]
    python scripts/realsense_bench.py vlm     --out ~/nd_results/stage3/vlm --instructions "the red box" "the blue barrel"
    python scripts/realsense_bench.py vlm-score ~/nd_results/stage3/vlm/review.csv
    python scripts/realsense_bench.py guard   --out ~/nd_results/stage3/guard --duration 60
    python scripts/realsense_bench.py timing  --out ~/nd_results/stage3/timing --duration 60 [--vlm-load]

depth      Camera facing a flat target (wall, board) square on. For each distance you measured with the tape from the
           camera's FRONT GLASS (type it, press Enter) the script takes --frames pictures and reports, for the centre of
           the image: measured depth, error against the truth (tape + --glass-offset, the depth origin 4.2 mm behind
           the glass), noise (frame to frame), spread across the target and the share of pixels with a depth. Typing
           the same distance again (after moving the camera away and back) is a repetition. With --emitter both every
           distance is measured with the IR dot projector on and off (the visual odometry wants it off). Also saves an
           overlay of depth on colour per distance (RGB-depth alignment check). At the end: error and noise against
           distance, and the noise model sigma = a * Z^2 compared with the one the cloud SIH test assumed (a = 0.01).
vlm        The lab's objects in front of the camera. For each target and each position you type the FORWARD distance
           (along the camera's axis, from the front glass to the object's front face; e.g. a floor line straight ahead
           of the camera with cross lines every metre) or 'absent' if the target is not in view; the script asks the VLM
           --shots times (a new picture each time), draws the box, takes the distance from the aligned depth in the box
           exactly as the mission does, and writes review.csv + index.html. Open index.html, fill the column 'correct'
           in review.csv (y = box on the named object, n = on something else), then run vlm-score.
vlm-score  Found rate on present targets, wrong-object rate, "not found" rate on absent targets, distance from box +
           depth against the truth, per target and per --condition, and per position whether most shots were right
           (the consensus rule needs 2 of 3).
guard      The mission's depth guard on the live depth (corridor 0.8 m, stop 1.2 m, time to contact 2 s at --speed),
           levelled with the camera's IMU. Move an object towards the camera (or carry the camera towards it): the
           script beeps and logs the distance when the guard first blocks; type the tape distance when it beeps.
           Point it at an empty floor/wall to count false stops.
timing     Frame age (camera time stamp to now), frame rate, frames missed - optionally while the VLM answers non-stop
           (--vlm-load) - the time the depth guard takes on every frame and the gaps between frames (loop_20hz_ok:
           the 20 Hz control loop holds on this computer), and the camera attitude from the IMU (check: level tripod
           -> roll and pitch near 0).

Needs pyrealsense2 (librealsense) and, for vlm, Ollama with the model loaded (scripts/jetson_vlm_bench.py cold).
"""
import _path  # noqa: F401
import argparse
import csv
import html
import json
import math
import os
import sys
import threading
import time
import warnings

import numpy as np

from neurodrone import mission as M
from neurodrone import ollama as O
from neurodrone.realsense import attitude_from_accel
from neurodrone.vlm import encode_jpeg, parse_goal

LATE_STEP_S = 0.075  # a control step later than this after the one before counts as late (as in analyze_series)
D435_GLASS_OFFSET_M = 0.0042  # D435/D435i depth origin behind the front cover glass (D400 datasheet, Mar 2026)


# ----------------------------------------------------------------------------- pure helpers (tested)
def roi_slice(shape, frac=0.1, centre=(0.5, 0.5)):
    h, w = shape[:2]
    hw, hh = max(1, int(w * frac / 2)), max(1, int(h * frac / 2))
    cx, cy = int(w * centre[0]), int(h * centre[1])
    return slice(max(0, cy - hh), min(h, cy + hh)), slice(max(0, cx - hw), min(w, cx + hw))


def depth_stats(frames, frac=0.1):
    """Centre region of several depth pictures (m, NaN = none) -> measured distance (median over frames of the
    per-frame median), noise (median over pixels of the frame-to-frame std), spread across the region (std of the
    time-averaged region) and fill (share of pixels with a depth)."""
    sl = roi_slice(frames[0].shape, frac)
    stack = np.stack([f[sl] for f in frames]).astype(np.float64)
    valid = np.isfinite(stack) & (stack > 0)
    fill = float(valid.mean())
    per_frame = [np.median(s[v]) for s, v in zip(stack, valid) if v.sum() >= 5]
    if not per_frame:
        return dict(measured_m=None, noise_m=None, spread_m=None, fill=fill, n_frames=len(frames))
    all_valid = valid.all(axis=0)
    noise = float(np.median(stack[:, all_valid].std(axis=0))) if all_valid.sum() >= 5 else None
    mean_img = np.where(valid, stack, np.nan)
    with warnings.catch_warnings():  # pixels with no depth in any frame: NaN, that is fine
        warnings.simplefilter("ignore", RuntimeWarning)
        avg = np.nanmean(mean_img, axis=0)
    spread = float(np.nanstd(avg)) if np.isfinite(avg).sum() >= 5 else None
    return dict(measured_m=float(np.median(per_frame)), noise_m=noise, spread_m=spread, fill=fill, n_frames=len(frames))


def truth(r):
    """Ground-truth depth of a row: 'truth_m' (tape + the depth origin's offset behind the front glass) if present,
    else the tape distance itself (rows written before 7 Dec 2026)."""
    v = r.get("truth_m")
    return v if v not in (None, "") else r.get("tape_m")


def noise_fit(rows):
    """sigma = a * Z^2 by least squares over the rows with a noise value; bias and RMS of the error."""
    pts = [(truth(r), r["noise_m"]) for r in rows if r.get("noise_m") is not None and truth(r)]
    errs = [r["measured_m"] - truth(r) for r in rows if r.get("measured_m") is not None and truth(r)]
    out = {}
    if pts:
        z, s = np.array(pts).T
        out["a_sigma_z2"] = float(np.sum(s * z ** 2) / np.sum(z ** 4))
    if errs:
        e = np.array(errs)
        out.update(bias_m=float(e.mean()), rms_error_m=float(np.sqrt((e ** 2).mean())), max_abs_error_m=float(np.abs(e).max()))
    return out


def box_distance(depth_m, cam, box):
    """Distance of the object in a normalised box, as the mission computes it (median depth in the central half),
    on depth aligned to the colour picture (so the colour camera model serves both)."""
    return M.box_depth(depth_m, cam, cam, box)


def score_review(rows):
    """review.csv rows (with 'correct' filled) -> found rate, wrong-object rate, not-found-when-absent, distance error."""
    present = [r for r in rows if r.get("absent", "").lower() not in ("1", "true", "y", "yes")]
    absent = [r for r in rows if r not in present]
    out = dict(n_present=len(present), n_absent=len(absent))
    found = [r for r in present if r["found"] == "True"]
    if present:
        right = [r for r in found if r.get("correct", "").strip().lower() in ("y", "yes", "1")]
        wrong = [r for r in found if r.get("correct", "").strip().lower() in ("n", "no", "0")]
        unreviewed = len(found) - len(right) - len(wrong)
        out.update(found_rate=len(found) / len(present), correct_rate=len(right) / len(present),
                   wrong_object_rate=len(wrong) / len(present), unreviewed=unreviewed)
        errs = [float(r["dist_m"]) - float(truth(r)) for r in right if r.get("dist_m") and truth(r)]
        if errs:
            e = np.array(errs)
            out.update(dist_bias_m=float(e.mean()), dist_rms_m=float(np.sqrt((e ** 2).mean())), n_dist=len(errs))
    if absent:
        out["not_found_when_absent"] = sum(r["found"] == "False" for r in absent) / len(absent)

    def rates(v):
        return dict(n=len(v), found_rate=sum(x["found"] == "True" for x in v) / len(v),
                    correct_rate=sum(x.get("correct", "").strip().lower() in ("y", "yes", "1") for x in v) / len(v))
    by = {}
    for r in present:
        by.setdefault(r["instruction"], []).append(r)
    out["by_target"] = {k: rates(v) for k, v in by.items()}
    conds = {}
    for r in present:
        conds.setdefault(r.get("condition") or "", []).append(r)
    if len(conds) > 1 or "" not in conds:
        out["by_condition"] = {k: rates(v) for k, v in conds.items()}
    # Per position (the unit of analysis: the shots at one position share the scene) - how often the consensus rule
    # (2 matching answers out of 3) would get a right answer from this position's shots.
    pos = {}
    for r in present:
        pos.setdefault((r["instruction"], r["position"]), []).append(r.get("correct", "").strip().lower() in ("y", "yes", "1"))
    if pos:
        shares = [sum(v) / len(v) for v in pos.values()]
        out["positions"] = len(shares)
        out["positions_right_majority"] = sum(s > 0.5 for s in shares) / len(shares)
    return out


def level_att(accel):
    return attitude_from_accel(accel) if accel is not None else (0.0, 0.0)


# ----------------------------------------------------------------------------- camera
def open_camera(a, imu=False):
    from neurodrone.realsense import RealSenseCameras
    cams = RealSenseCameras(color=tuple(a.color), depth=tuple(a.depth), emitter=a.emitter != "off", imu=imu)
    cams.wait()
    print(f"camera {cams.device}  colour {cams.intrinsics['width']}x{cams.intrinsics['height']} "
          f"fx {cams.intrinsics['fx']:.1f}  depth scale {cams.depth_scale}", flush=True)
    return cams


def grab(cams, n, after=None):
    frames, last = [], (after if after is not None else (cams.frame().idx if cams.frame() else 0))
    while len(frames) < n:
        f = cams.wait_new(last)
        if f is None:
            raise TimeoutError("camera stopped delivering frames")
        frames.append(f)
        last = f.idx
    return frames


def save_jpg(path, rgb, box=None, text=None):
    """JPEG with an optional red box and a caption. Pillow if present, else OpenCV (the Isaac ROS container has
    OpenCV but not necessarily Pillow)."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        import cv2  # type: ignore
        im = np.ascontiguousarray(rgb[:, :, ::-1])
        h, w = im.shape[:2]
        if box:
            cv2.rectangle(im, (int(box[0] * w), int(box[1] * h)), (int(box[2] * w), int(box[3] * h)), (0, 0, 255), 4)
        if text:
            cv2.putText(im, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        cv2.imwrite(path, im, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return
    im = Image.fromarray(rgb)
    if box:
        w, h = im.size
        ImageDraw.Draw(im).rectangle([box[0] * w, box[1] * h, box[2] * w, box[3] * h], outline=(255, 0, 0), width=4)
    if text:
        ImageDraw.Draw(im).text((10, 10), text, fill=(255, 255, 0))
    im.save(path, quality=88)


def depth_overlay(rgb, depth_m, near=0.3, far=6.0, alpha=0.5):
    """Colour picture with the aligned depth blended over it (near = red, far = blue, no depth = no tint): object
    edges in the depth must sit on the object edges in the colour picture, or the RGB-depth alignment is off."""
    d = np.asarray(depth_m, dtype=np.float32)
    ok = np.isfinite(d) & (d > 0)
    t = np.clip((np.where(ok, d, far) - near) / max(1e-6, far - near), 0.0, 1.0)
    tint = np.stack([1.0 - t, 1.0 - np.abs(2.0 * t - 1.0), t], axis=-1) * 255.0
    out = rgb.astype(np.float32)
    out[ok] = (1.0 - alpha) * out[ok] + alpha * tint[ok]
    return np.clip(out, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------------------- subcommands
def cmd_depth(a, cams, ask=input):
    os.makedirs(a.out, exist_ok=True)
    rows, modes = [], (["on", "off"] if a.emitter == "both" else [a.emitter])
    print("Camera square on to a flat target. Type the tape distance in m and press Enter; empty line = done.", flush=True)
    while True:
        s = ask("tape distance (m): ").strip()
        if not s:
            break
        try:
            tape = float(s.replace(",", "."))
        except ValueError:
            print("  not a number", flush=True)
            continue
        true_m = tape + a.glass_offset  # the depth origin lies behind the front glass (D435/D435i: 4.2 mm)
        rep = 1 + sum(1 for r in rows if r["tape_m"] == tape and r["emitter"] == modes[0])
        for mode in modes:
            cams.set_emitter(mode == "on")
            time.sleep(a.settle)
            fr = grab(cams, a.frames)
            st = depth_stats([f.depth_m for f in fr], a.roi)
            st.update(tape_m=tape, truth_m=round(true_m, 4), emitter=mode, surface=a.surface, rep=rep,
                      error_m=None if st["measured_m"] is None else st["measured_m"] - true_m)
            tag = f"{tape:.2f}m_emitter_{mode}_{rep}"
            save_jpg(os.path.join(a.out, f"rgb_{tag}.jpg"), fr[-1].rgb)
            save_jpg(os.path.join(a.out, f"overlay_{tag}.jpg"), depth_overlay(fr[-1].rgb, fr[-1].depth_m))
            np.save(os.path.join(a.out, f"depth_{tag}.npy"), fr[-1].depth_m.astype(np.float32))
            rows.append(st)
            print(f"  emitter {mode}: measured {st['measured_m']} m, error {st['error_m']}, noise {st['noise_m']}, "
                  f"spread {st['spread_m']}, fill {st['fill']:.2f}", flush=True)
    keys = ["tape_m", "truth_m", "surface", "rep", "emitter", "measured_m", "error_m", "noise_m", "spread_m", "fill",
            "n_frames"]
    with open(os.path.join(a.out, "depth.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})
    summ = {m: noise_fit([r for r in rows if r["emitter"] == m]) for m in modes}
    summ["sim_assumption_a"] = 0.01
    json.dump(dict(rows=rows, fit=summ, camera=cams.meta()), open(os.path.join(a.out, "depth.json"), "w"), indent=1, default=str)
    print(json.dumps(summ, indent=1), flush=True)
    return rows, summ


def cmd_vlm(a, cams, ask=input):
    os.makedirs(os.path.join(a.out, "frames"), exist_ok=True)
    review = os.path.join(a.out, "review.csv")
    keys = ["instruction", "condition", "position", "tape_m", "truth_m", "absent", "shot", "found", "box", "dist_m",
            "range_m", "latency_s", "prefill_s", "decode_s", "frame", "text", "correct"]
    new = not os.path.exists(review)
    pos = 0  # positions keep counting across runs into the same review.csv (one run per arrangement of the objects)
    if not new:
        old = list(csv.DictReader(open(review)))
        pos = max([int(r["position"]) for r in old if str(r.get("position", "")).isdigit()] or [0])
        if old and "truth_m" not in old[0]:
            raise SystemExit(f"{review} was written by an older version (no truth_m column): use a new --out folder")
    fh = open(review, "a", newline="")
    w = csv.DictWriter(fh, fieldnames=keys)
    if new:
        w.writeheader()
    print("For each position type the tape distance to the target in m, 'p' if it is in view but not measured, "
          "'absent' if it is not in view, or an empty line to go to the next target.", flush=True)
    for instr in a.instructions:
        while True:
            s = ask(f"[{instr}] tape distance (m) / p = present, not measured / absent / empty = next target: ").strip().lower()
            if not s:
                break
            absent = s == "absent"
            try:  # 'p' / 'present': the target is in view, distance not measured (found and right-object rates only)
                tape = None if absent or s in ("p", "present") else float(s.replace(",", "."))
            except ValueError:
                print("  not a number", flush=True)
                continue
            pos += 1
            last = cams.frame().idx if cams.frame() else 0
            for shot in range(a.shots):
                f = grab(cams, 1, after=last)[0]
                last = f.idx + a.skip  # the next shot uses a later picture
                jpeg, sent = encode_jpeg(f.rgb, max_side=a.max_side, quality=90)
                r = O.chat(a.ollama, a.model, jpeg, instr, num_ctx=a.num_ctx)
                p = parse_goal(r["text"], sent, "norm1000")
                box = dist = rng = None
                if p is not None and p.found and p.w is not None:
                    box = [p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2]
                    dist = box_distance(f.depth_m, cams.cam, box)
                    if dist is not None:  # straight-line distance to the box centre at that depth
                        u, v = (box[0] + box[2]) / 2 * cams.cam.width, (box[1] + box[3]) / 2 * cams.cam.height
                        rng = float(np.linalg.norm(cams.cam.ray(u, v) * dist))
                name = f"p{pos:03d}_s{shot}_{instr.replace(' ', '_')[:30]}.jpg"
                save_jpg(os.path.join(a.out, "frames", name), f.rgb, box, f"{instr} | tape {tape} | depth {dist}")
                row = dict(instruction=instr, condition=a.condition, position=pos, tape_m=tape,
                           truth_m=None if tape is None else round(tape + a.glass_offset, 4), absent=absent, shot=shot,
                           found=bool(p and p.found), box=None if box is None else [round(v, 4) for v in box],
                           dist_m=None if dist is None else round(dist, 3),
                           range_m=None if rng is None else round(rng, 3), latency_s=round(r["latency_s"], 3),
                           prefill_s=r.get("prefill_s"), decode_s=r.get("decode_s"), frame=os.path.join("frames", name),
                           text=r["text"][:200], correct="")
                w.writerow(row)
                fh.flush()
                print(f"  shot {shot}: found={row['found']} dist={row['dist_m']} ({r['latency_s']:.1f} s)", flush=True)
    fh.close()
    write_review_html(review)
    print(f"Now open {os.path.join(a.out, 'index.html')}, fill 'correct' (y/n) in {review}, then run vlm-score.", flush=True)
    return review


def write_review_html(review):
    rows = list(csv.DictReader(open(review)))
    d = os.path.dirname(review)
    cells = []
    for i, r in enumerate(rows):
        cap = html.escape(f"#{i + 2} {r['instruction']} | pos {r['position']} | tape {r['tape_m'] or 'absent'} | "
                          f"found {r['found']} | depth {r['dist_m']}")
        cells.append(f'<figure><img src="{html.escape(r["frame"])}" loading="lazy"><figcaption>{cap}</figcaption></figure>')
    page = ("<!doctype html><meta charset=utf-8><title>VLM review</title><style>body{font-family:sans-serif;margin:16px}"
            "figure{display:inline-block;width:420px;margin:6px}img{width:100%}figcaption{font-size:12px}</style>"
            "<p>#n = line in review.csv. Fill 'correct': y = the red box is on the named object, n = on something else."
            "</p>" + "".join(cells))
    open(os.path.join(d, "index.html"), "w").write(page)


def cmd_vlm_score(path):
    rows = list(csv.DictReader(open(path)))
    s = score_review(rows)
    json.dump(s, open(os.path.join(os.path.dirname(path), "vlm_score.json"), "w"), indent=1)
    print(json.dumps(s, indent=1), flush=True)
    return s


def tube_points(depth_m, cam, dir_frd, radius_m, max_s, R_level=None, step=4):
    """Pixels (u, v) and along-track distances of the depth points inside the guard's corridor and closer than max_s:
    what made the guard block. Same geometry as mission.corridor_distance."""
    d = np.asarray(depth_m, np.float32)
    h, w = d.shape[:2]
    ds = d[::step, ::step]
    ok = np.isfinite(ds) & (ds >= 0.2) & (ds <= 15.0)
    vs, us = np.nonzero(ok)
    Z = ds[ok]
    P = np.stack([Z, (us * step + 0.5 - w / 2) / cam.f * Z, (vs * step + 0.5 - h / 2) / cam.f * Z], axis=1)
    if R_level is not None:
        P = P @ R_level.T.astype(np.float32)
    dv = np.asarray(dir_frd, np.float32) / np.float32(np.linalg.norm(dir_frd))
    sa = P @ dv
    miss2 = np.einsum("ij,ij->i", P, P) - sa * sa
    sel = (sa > 0) & (miss2 < radius_m * radius_m) & (sa <= max_s)
    return us[sel] * step, vs[sel] * step, sa[sel]


def where_in_image(u, v, w, h):
    """'bottom-left', 'centre', ... for the median of the points (for the terminal)."""
    if len(u) == 0:
        return "nowhere"
    x, y = float(np.median(u)) / w, float(np.median(v)) / h
    row = "top" if y < 1 / 3 else ("bottom" if y > 2 / 3 else "middle")
    col = "left" if x < 1 / 3 else ("right" if x > 2 / 3 else "centre")
    return "centre" if (row, col) == ("middle", "centre") else f"{row}-{col}"


def save_block_jpg(path, rgb, u, v, text):
    """The colour picture with the points that made the guard block painted red (6x6 px each)."""
    im = np.array(rgb, copy=True)
    h, w = im.shape[:2]
    for x, y in zip(u[:20000], v[:20000]):
        im[max(0, y - 3):min(h, y + 3), max(0, x - 3):min(w, x + 3)] = (255, 0, 0)
    save_jpg(path, im, text=text)


def measured_share(depth):
    """Share of the middle third of the picture that has a depth at all. A blank wall with the projector off can give (almost)
    none, and the guard takes "nothing measured" for "nothing there" (26 Dec 2026: the white-wall test, docs/PLAN.md)."""
    if depth is None:
        return None
    h, w = depth.shape[:2]
    m = depth[h // 3:2 * h // 3:4, w // 3:2 * w // 3:4]
    return round(float((np.isfinite(m) & (m > 0)).mean()), 3)


def guard_loop(a, cams, out_path, duration_s):
    """Run the mission's guard on every new depth picture; log, beep and ask for the tape distance on each new block."""
    v = np.array([a.speed, 0.0, 0.0])
    recs, blocked_before, events = [], False, []
    confirm = M.GuardConfirm(getattr(a, "confirm", 2))
    t_end, last = time.monotonic() + duration_s, 0
    with open(out_path, "w") as fh:
        while time.monotonic() < t_end:
            f = cams.wait_new(last, timeout_s=2.0)
            if f is None:
                break
            last = f.idx
            depth, age = cams.depth()
            att = level_att(cams.accel_mean()) if a.imu and getattr(cams, "has_imu", True) else (a.roll, a.pitch)
            graw = M.guard(depth, cams.cam, v, age, radius_m=a.radius, stop_dist_m=a.stop_dist, ttc_s=a.ttc, att_deg=att,
                           min_measured=getattr(a, "min_measured", 0.0))
            g = confirm(graw)
            rec = dict(raw_blocked=graw.blocked, t=time.time(), idx=f.idx, dist_m=None if not math.isfinite(g.dist_ahead_m) else round(g.dist_ahead_m, 3),
                       ttc_s=None if not math.isfinite(g.ttc_s) else round(g.ttc_s, 2), blocked=g.blocked, reason=g.reason,
                       age_s=round(age, 3), roll=round(att[0], 1), pitch=round(att[1], 1), measured=measured_share(depth))
            recs.append(rec)
            fh.write(json.dumps(rec) + "\n")
            if g.blocked and not blocked_before:
                where = ""
                if depth is not None and f.rgb is not None and depth.shape[:2] == f.rgb.shape[:2]:
                    u, vv, sa = tube_points(depth, cams.cam, v, a.radius, max(a.stop_dist, a.speed * a.ttc),
                                            R_level=M.level_rotation(att))
                    where = f", {len(u)} points, {where_in_image(u, vv, depth.shape[1], depth.shape[0])} of the picture"
                    rec["n_points"], rec["where"] = int(len(u)), where_in_image(u, vv, depth.shape[1], depth.shape[0])
                    save_block_jpg(os.path.join(os.path.dirname(out_path), f"block_{len(events) + 1:03d}.jpg"), f.rgb,
                                   u, vv, f"BLOCKED at {rec['dist_m']} m: {len(u)} points in the tube (red)")
                print(f"\aBLOCKED: obstacle at {rec['dist_m']} m ({g.reason}){where}", flush=True)
                events.append(dict(rec))
            blocked_before = g.blocked
    return recs, events


def guard_summary(recs, events):
    if not recs:
        return dict(n=0)
    d = [r["dist_m"] for r in recs if r["dist_m"] is not None]
    raw = [r.get("raw_blocked", r["blocked"]) for r in recs]
    m = [r["measured"] for r in recs if r.get("measured") is not None]
    return dict(n=len(recs), blocked_share=sum(r["blocked"] for r in recs) / len(recs), block_events=len(events),
                raw_blocked_share=sum(raw) / len(recs), raw_block_events=sum(1 for i, b in enumerate(raw) if b and (i == 0 or not raw[i - 1])),
                first_block_dist_m=[e["dist_m"] for e in events], dist_min_m=min(d) if d else None, block_reasons=[e["reason"] for e in events],
                age_median_s=float(np.median([r["age_s"] for r in recs])),
                measured_share_min=min(m) if m else None, measured_share_median=float(np.median(m)) if m else None)


def cmd_guard(a, cams, ask=input):
    os.makedirs(a.out, exist_ok=True)
    print(f"Guard running for {a.duration:.0f} s (corridor {a.radius} m, stop {a.stop_dist} m, TTC {a.ttc} s at "
          f"{a.speed} m/s, block confirmed in {a.confirm} pictures in a row). Move an object towards the camera.", flush=True)
    recs, events = guard_loop(a, cams, os.path.join(a.out, "guard.jsonl"), a.duration)
    s = guard_summary(recs, events)
    if events and not a.no_ask:
        tapes = ask("tape distances at the BLOCKED beeps, comma separated (empty = skip): ").strip()
        if tapes:
            s["tape_at_block_m"] = [float(x) for x in tapes.replace(";", ",").split(",") if x.strip()]
    json.dump(s, open(os.path.join(a.out, "guard_summary.json"), "w"), indent=1)
    print(json.dumps(s, indent=1), flush=True)
    return s


def cmd_timing(a, cams):
    os.makedirs(a.out, exist_ok=True)
    stop = threading.Event()
    vlm_lat = []

    def vlm_load():  # a new camera picture every call, as in flight
        while not stop.is_set():
            f = cams.frame()
            if f is None:
                time.sleep(0.1)
                continue
            jpeg, _ = encode_jpeg(f.rgb, max_side=a.max_side, quality=90)
            try:
                r = O.chat(a.ollama, a.model, jpeg, "the red box", num_ctx=a.num_ctx)
                vlm_lat.append(r["latency_s"])
            except Exception as e:  # noqa: BLE001
                print(f"vlm error {e!r}", flush=True)
                time.sleep(1)

    th = threading.Thread(target=vlm_load, daemon=True) if a.vlm_load else None
    if th:
        th.start()
    use_imu = a.imu and getattr(cams, "has_imu", True)
    v = np.array([a.speed, 0.0, 0.0])
    ages, idx, nos, guard_ms, t0, last = [], [], [], [], time.monotonic(), 0
    while time.monotonic() - t0 < a.duration:
        f = cams.wait_new(last, timeout_s=2.0)
        if f is None:
            break
        last = f.idx
        age = time.time() - f.depth_ts_ms / 1000.0
        ages.append(age)
        idx.append(time.monotonic())
        nos.append(f.depth_no)
        # The control loop's own work on every new depth picture, timed: the depth guard as the mission runs it.
        # Its time per frame, with the VLM answering in the same process (--vlm-load), shows whether the 20 Hz loop
        # holds on the Jetson (stage 2 left this check to stage 3).
        att = level_att(cams.accel_mean()) if use_imu else (a.roll, a.pitch)
        tg = time.perf_counter()
        M.guard(f.depth_m, cams.cam, v, age, radius_m=a.radius, stop_dist_m=a.stop_dist, ttc_s=a.ttc, att_deg=att)
        guard_ms.append((time.perf_counter() - tg) * 1000.0)
    stop.set()
    att = level_att(cams.accel_mean()) if use_imu else None
    nos = np.array(nos)
    step = float(np.median(np.diff(nos))) if len(nos) > 2 else 1.0
    gaps = np.diff(np.array(idx)) if len(idx) > 1 else np.array([])
    gm = np.array(guard_ms)
    s = dict(frames=len(ages), fps=(len(idx) - 1) / (idx[-1] - idx[0]) if len(idx) > 1 else None,
             age_median_s=float(np.median(ages)) if ages else None, age_p99_s=float(np.percentile(ages, 99)) if ages else None,
             age_max_s=float(max(ages)) if ages else None,
             camera_frames_missed=int(np.sum(np.maximum(0, np.diff(nos) - step)) // max(1, step)) if len(nos) > 2 else None,
             processing_dropped=getattr(cams, "n_dropped", None), vlm_load=bool(a.vlm_load),
             vlm_answers=len(vlm_lat), vlm_median_s=float(np.median(vlm_lat)) if vlm_lat else None,
             guard_ms_median=float(np.median(gm)) if gm.size else None,
             guard_ms_p99=float(np.percentile(gm, 99)) if gm.size else None,
             guard_ms_max=float(gm.max()) if gm.size else None,
             step_p99_s=float(np.percentile(gaps, 99)) if gaps.size else None,
             late_share=float(np.mean(gaps > LATE_STEP_S)) if gaps.size else None,
             imu_roll_pitch_deg=att)
    # 20 Hz control loop (50 ms per step) holds if the guard needs at most half a step and almost no new depth
    # picture comes later than 75 ms after the one before (the threshold analyze_series uses for late steps)
    s["loop_20hz_ok"] = (s["guard_ms_p99"] is not None and s["guard_ms_p99"] <= 25.0
                         and s["late_share"] is not None and s["late_share"] <= 0.01)
    json.dump(s, open(os.path.join(a.out, f"timing{'_vlm' if a.vlm_load else ''}.json"), "w"), indent=1)
    print(json.dumps(s, indent=1), flush=True)
    return s


# ----------------------------------------------------------------------------- main
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["depth", "vlm", "vlm-score", "guard", "timing"])
    ap.add_argument("review", nargs="?", help="review.csv (vlm-score)")
    ap.add_argument("--out", default="stage3")
    ap.add_argument("--color", type=int, nargs=3, default=[1280, 720, 15], metavar=("W", "H", "FPS"))
    ap.add_argument("--depth", type=int, nargs=3, default=[848, 480, 30], metavar=("W", "H", "FPS"))
    ap.add_argument("--emitter", choices=["on", "off", "both"], default="on")
    ap.add_argument("--settle", type=float, default=1.0, help="s to wait after switching the emitter")
    ap.add_argument("--frames", type=int, default=30)
    ap.add_argument("--roi", type=float, default=0.1, help="centre region, fraction of the image width/height")
    ap.add_argument("--glass-offset", type=float, default=D435_GLASS_OFFSET_M,
                    help="m to add to a tape distance measured from the camera's front glass (depth origin)")
    ap.add_argument("--surface", default="", help="depth: label of the target surface (e.g. 'white wall', 'board')")
    ap.add_argument("--preview", type=int, nargs="?", const=8090, default=None, metavar="PORT",
                    help="depth/vlm/guard: live preview in the browser meanwhile (http://192.168.55.1:8090)")
    ap.add_argument("--condition", default="", help="vlm: label of the condition (e.g. 'lights on', 'distractors')")
    ap.add_argument("--instructions", nargs="+", default=["the red box"])
    ap.add_argument("--shots", type=int, default=5)
    ap.add_argument("--skip", type=int, default=5, help="frames between two shots")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="qwen3-vl:4b-instruct")
    ap.add_argument("--num-ctx", type=int, default=2048)
    ap.add_argument("--max-side", type=int, default=896)
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--speed", type=float, default=0.5, help="assumed forward speed for the time to contact (m/s)")
    ap.add_argument("--radius", type=float, default=0.8)
    ap.add_argument("--stop-dist", type=float, default=1.2)
    ap.add_argument("--ttc", type=float, default=2.0)
    ap.add_argument("--phone", action="store_true", help="show and read aloud on a phone what the program says (neurodrone/phone.py)")
    ap.add_argument("--confirm", type=int, default=2, help="guard: depth pictures in a row before a block counts (1 = off)")
    ap.add_argument("--min-measured", type=float, default=0.2, help="guard: less of the way ahead has a depth: BLOCKED as well, as in fly_mission.py (0 = off, as in December 2026)")
    ap.add_argument("--no-imu", dest="imu", action="store_false", help="do not level with the IMU (use --roll/--pitch)")
    ap.add_argument("--roll", type=float, default=0.0)
    ap.add_argument("--pitch", type=float, default=0.0)
    ap.add_argument("--no-ask", action="store_true")
    ap.add_argument("--vlm-load", action="store_true", help="timing: the VLM answers non-stop meanwhile")
    return ap


def main(argv=None, cams=None, ask=input):
    a = build_parser().parse_args(argv)
    if a.cmd == "vlm-score":
        return 0 if cmd_vlm_score(a.review) else 1
    a.out = os.path.expanduser(a.out)
    if a.phone:
        from neurodrone import phone
        phone.attach()
    own = cams is None
    cams = cams or open_camera(a, imu=a.imu)  # --no-imu switches it off; without a Motion Module it falls back
    stop_preview = None
    if a.preview and a.cmd != "timing":  # timing measures the loop: no extra load there
        import rs_preview
        stop_preview = rs_preview.start(cams, roi=a.roi, port=a.preview)
    try:
        if a.cmd == "depth":
            cmd_depth(a, cams, ask)
        elif a.cmd == "vlm":
            cmd_vlm(a, cams, ask)
        elif a.cmd == "guard":
            cmd_guard(a, cams, ask)
        elif a.cmd == "timing":
            cmd_timing(a, cams)
    finally:
        if stop_preview:
            stop_preview()
        if own:
            cams.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
