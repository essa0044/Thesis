"""Stage 3 additions of 7 Dec 2026: the IMU check (route 1, Isaac ROS container), the depth origin behind the front
glass, the RGB-depth overlay, conditions and positions in the VLM score, and the 20 Hz guard timing - on fakes."""
import csv
import json
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import imu_check as ic  # noqa: E402
import realsense_bench as rb  # noqa: E402


# ----------------------------------------------------------------------------- IMU check
def _samples(accel=(0.0, -9.81, 0.0), gyro=(0.001, -0.002, 0.0005), seconds=2.0, a_hz=250.0, g_hz=200.0):
    out = []
    for kind, hz, v in (("a", a_hz, accel), ("g", g_hz, gyro)):
        n = int(seconds * hz)
        for i in range(n):
            t = i / hz
            out.append((1000.0 + t, 5000.0 + 1000.0 * t, kind) + tuple(v))
    return sorted(out, key=lambda s: s[0])


def test_imu_stats_level_and_rates():
    st = ic.imu_stats(_samples())
    assert st["accel"]["rate_hz"] == pytest.approx(250.0, rel=0.01) and st["gyro"]["rate_hz"] == pytest.approx(200.0, rel=0.01)
    assert st["g_norm"] == pytest.approx(9.81, abs=1e-3) and (st["roll_deg"], st["pitch_deg"]) == pytest.approx((0.0, 0.0))
    res = ic.checks(st, level=True)
    assert all(ok for _n, ok, _d in res), res


def test_imu_checks_catch_problems():
    # tilted 5 deg nose-up, gravity 2 % too large, gyro bias 0.1 rad/s, gyro at 100 Hz
    p = math.radians(5)
    acc = (0.0, -10.0 * math.cos(p), 10.0 * math.sin(p))
    st = ic.imu_stats(_samples(accel=acc, gyro=(0.1, 0.0, 0.0), g_hz=100.0))
    assert st["pitch_deg"] == pytest.approx(5.0, abs=0.01)
    failed = {n for n, ok, _d in ic.checks(st, level=True) if not ok}
    assert failed == {"gyro rate >= 150 Hz", "gyro bias < 0.05 rad/s", "level: roll and pitch within 2 deg"}
    assert ic.checks(ic.imu_stats([s for s in _samples() if s[2] == "a"]))[2][1] is False  # no gyro samples


def test_tilt_signs():
    assert ic.tilt_ok("nose_down", 0.0, -30.0) and not ic.tilt_ok("nose_down", 0.0, 30.0)
    assert ic.tilt_ok("right_down", 25.0, 0.0) and not ic.tilt_ok("right_down", -25.0, 0.0)


def test_imu_check_on_fake_camera(tmp_path):
    def open_cams(on_imu):
        return fakes.FakeRealSense(fps=200, on_imu=on_imu)
    code = ic.main(["--seconds", "0.6", "--settle", "0.1", "--level", "--csv", "--min-accel-hz", "30",
                    "--min-gyro-hz", "30", "--out", str(tmp_path)], open_cams=open_cams)
    assert code == 0
    rep = json.load(open(next(tmp_path.glob("imu_check_*.json"))))
    assert rep["has_imu"] and rep["stats"]["g_norm"] == pytest.approx(9.81, abs=1e-3)
    rows = list(csv.DictReader(open(next(tmp_path.glob("imu_*.csv")))))
    assert len(rows) > 20 and {r["kind"] for r in rows} == {"a", "g"}


def test_imu_check_without_motion_module(tmp_path):
    class NoImu:
        has_imu, device = False, dict(name="D435I", serial="1", firmware="5.16.0.1")

        def stop(self):
            pass
    assert ic.main(["--seconds", "0.1", "--out", str(tmp_path)], open_cams=lambda on_imu: NoImu()) == 1


# ----------------------------------------------------------------------------- depth origin, overlay
def test_depth_truth_includes_glass_offset_and_repetitions(tmp_path):
    cams = fakes.FakeRealSense(wall_m=2.0042, noise_m=0.0)
    try:
        answers = iter(["2.0", "2.0", ""])
        rb.main(["depth", "--out", str(tmp_path), "--frames", "3", "--settle", "0", "--surface", "white wall"],
                cams=cams, ask=lambda _p: next(answers))
    finally:
        cams.stop()
    rows = list(csv.DictReader(open(tmp_path / "depth.csv")))
    assert [r["rep"] for r in rows] == ["1", "2"] and rows[0]["surface"] == "white wall"
    assert float(rows[0]["truth_m"]) == pytest.approx(2.0042) and abs(float(rows[0]["error_m"])) < 1e-3
    assert (tmp_path / "overlay_2.00m_emitter_on_1.jpg").exists()


def test_depth_overlay():
    rgb = np.full((4, 6, 3), 100, np.uint8)
    d = np.full((4, 6), 1.0, np.float32)
    d[0, 0] = np.nan
    out = rb.depth_overlay(rgb, d)
    assert out.shape == rgb.shape and out.dtype == np.uint8
    assert (out[0, 0] == rgb[0, 0]).all() and not (out[1, 1] == rgb[1, 1]).all()  # no depth: no tint


def test_save_jpg_without_pillow(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    monkeypatch.setitem(sys.modules, "PIL", None)  # as in a container without Pillow
    p = tmp_path / "x.jpg"
    rb.save_jpg(str(p), np.zeros((40, 60, 3), np.uint8), box=[0.1, 0.1, 0.5, 0.5], text="t")
    assert p.exists() and p.stat().st_size > 100


# ----------------------------------------------------------------------------- VLM score
def test_vlm_rows_condition_range_and_positions(tmp_path):
    cams = fakes.FakeRealSense(wall_m=6.0, target_m=2.5, noise_m=0.0)
    try:
        with fakes.FakeOllama(lambda instr, img: '{"found": true, "box": [440, 420, 560, 580]}') as srv:
            answers = iter(["2.5", ""])
            rb.main(["vlm", "--out", str(tmp_path), "--ollama", srv.url, "--shots", "3", "--skip", "1",
                     "--condition", "lights on", "--instructions", "the red box"], cams=cams, ask=lambda _p: next(answers))
    finally:
        cams.stop()
    review = tmp_path / "review.csv"
    rows = list(csv.DictReader(open(review)))
    assert rows[0]["condition"] == "lights on" and float(rows[0]["truth_m"]) == pytest.approx(2.5042)
    assert float(rows[0]["range_m"]) == pytest.approx(float(rows[0]["dist_m"]), abs=0.01)  # centred box: range ~ depth
    for r, c in zip(rows, ("y", "y", "n")):  # 2 of 3 shots right -> the position counts as right by majority
        r["correct"] = c
    with open(review, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    s = rb.cmd_vlm_score(str(review))
    assert s["by_condition"]["lights on"]["correct_rate"] == pytest.approx(2 / 3)
    assert s["positions"] == 1 and s["positions_right_majority"] == 1.0
    assert s["dist_bias_m"] == pytest.approx(2.5 - 2.5042, abs=0.01)


def test_score_old_rows_without_truth():
    rows = [dict(instruction="the red box", position="1", tape_m="2.0", absent="False", found="True", dist_m="2.1",
                 correct="y")]
    s = rb.score_review(rows)
    assert s["dist_bias_m"] == pytest.approx(0.1) and "by_condition" not in s


# ----------------------------------------------------------------------------- 20 Hz guard timing
def test_timing_reports_guard_time_and_loop(tmp_path):
    cams = fakes.FakeRealSense(fps=60)
    try:
        rb.main(["timing", "--out", str(tmp_path), "--duration", "0.5"], cams=cams)
    finally:
        cams.stop()
    s = json.load(open(tmp_path / "timing.json"))
    assert s["guard_ms_median"] is not None and s["guard_ms_p99"] < 25.0
    # frame gaps depend on how busy the test machine is: only check they are measured (the Jetson run decides)
    assert 0.0 <= s["late_share"] <= 1.0 and isinstance(s["loop_20hz_ok"], bool)


def test_vlm_positions_continue_across_runs(tmp_path):
    """One run per arrangement of the objects, all into one review.csv: position numbers must not repeat."""
    for run in range(2):
        cams = fakes.FakeRealSense(wall_m=6.0, target_m=3.0, noise_m=0.0)
        try:
            with fakes.FakeOllama(lambda instr, img: '{"found": true, "box": [440, 420, 560, 580]}') as srv:
                answers = iter(["3.0", "", "absent", ""])
                rb.main(["vlm", "--out", str(tmp_path), "--ollama", srv.url, "--shots", "1", "--skip", "1",
                         "--instructions", "the red box", "the green box"], cams=cams, ask=lambda _p: next(answers))
        finally:
            cams.stop()
    rows = list(csv.DictReader(open(tmp_path / "review.csv")))
    assert [int(r["position"]) for r in rows] == [1, 2, 3, 4]
    assert [r["instruction"] for r in rows] == ["the red box", "the green box"] * 2


def test_rs_fw_update_loads_zip_and_bin(tmp_path):
    import zipfile
    import rs_fw_update as fw
    z = tmp_path / "D400_Series_FW_5_13_0_50.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("D400_Series_FW_5_13_0_50/Signed_Image_UVC_5_13_0_50.bin", b"\x01\x02\x03")
        f.writestr("D400_Series_FW_5_13_0_50/ReleaseNotes.pdf", b"x")
    assert fw.load_image(str(z)) == ("Signed_Image_UVC_5_13_0_50.bin", b"\x01\x02\x03")
    b = tmp_path / "Signed_Image_UVC_5_13_0_50.bin"
    b.write_bytes(b"\x04")
    assert fw.load_image(str(b)) == ("Signed_Image_UVC_5_13_0_50.bin", b"\x04")


def test_rs_preview_serves_a_stream(tmp_path):
    import threading
    import time
    import urllib.request
    import rs_preview as pv
    cams = fakes.FakeRealSense(wall_m=2.0, noise_m=0.0)
    th = threading.Thread(target=pv.main, args=(["--port", "18090", "--seconds", "2.0", "--roi", "0.05"],),
                          kwargs=dict(cams=cams), daemon=True)
    th.start()
    time.sleep(1.0)
    assert b"<img" in urllib.request.urlopen("http://127.0.0.1:18090/", timeout=3).read()
    with urllib.request.urlopen("http://127.0.0.1:18090/stream", timeout=3) as r:
        head = r.read(2000)
    assert b"--frame" in head and b"image/jpeg" in head
    th.join(5)
    jpg, med = pv.render(np.zeros((120, 160, 3), np.uint8), np.full((120, 160), 1.5, np.float32), 0.05)
    assert med == pytest.approx(1.5) and jpg[:2] == b"\xff\xd8"


def test_depth_with_preview(tmp_path):
    """depth --preview: the browser preview runs while the test uses the same camera."""
    import threading
    import time
    import urllib.request
    cams = fakes.FakeRealSense(wall_m=1.0042, noise_m=0.0)
    seen = {}

    def ask(_p):
        if "page" not in seen:
            time.sleep(0.8)
            seen["page"] = urllib.request.urlopen("http://127.0.0.1:18091/stream", timeout=3).read(500)
            return "1.0"
        return ""
    try:
        rb.main(["depth", "--out", str(tmp_path), "--frames", "3", "--settle", "0", "--roi", "0.05",
                 "--preview", "18091"], cams=cams, ask=ask)
    finally:
        cams.stop()
    assert b"image/jpeg" in seen["page"]
    assert (tmp_path / "depth.csv").exists()


def test_vlm_present_without_distance(tmp_path):
    cams = fakes.FakeRealSense(wall_m=6.0, target_m=2.5, noise_m=0.0)
    try:
        with fakes.FakeOllama(lambda instr, img: '{"found": true, "box": [440, 420, 560, 580]}') as srv:
            answers = iter(["p", ""])
            rb.main(["vlm", "--out", str(tmp_path), "--ollama", srv.url, "--shots", "2", "--skip", "1",
                     "--instructions", "the red box"], cams=cams, ask=lambda _p: next(answers))
    finally:
        cams.stop()
    rows = list(csv.DictReader(open(tmp_path / "review.csv")))
    assert [r["absent"] for r in rows] == ["False", "False"] and rows[0]["tape_m"] == "" and rows[0]["dist_m"]
    for r in rows:
        r["correct"] = "y"
    s = rb.score_review(rows)
    assert s["by_target"]["the red box"]["correct_rate"] == 1.0 and "dist_bias_m" not in s


# ----------------------------------------------------------------------------- guard: what made it block (11 Dec)
def test_guard_saves_picture_of_blocking_points(tmp_path):
    """On each new BLOCKED the tool saves block_NNN.jpg with the points inside the tube painted red and says where in
    the picture they are (11 Dec: blocks at 0.7-0.9 m with nothing visible in the preview)."""
    cams = fakes.FakeRealSense(wall_m=6.0, target_m=0.8, noise_m=0.0)
    try:
        rb.main(["guard", "--no-imu", "--out", str(tmp_path), "--duration", "0.4", "--no-ask"], cams=cams)
    finally:
        cams.stop()
    s = json.load(open(tmp_path / "guard_summary.json"))
    assert s["block_events"] == 1 and (tmp_path / "block_001.jpg").exists()
    ev = [json.loads(line) for line in open(tmp_path / "guard.jsonl") if json.loads(line)["blocked"]][0]
    assert ev["dist_m"] == pytest.approx(0.8, abs=0.01)


def test_tube_points_and_where():
    from neurodrone.mission import Pinhole
    cam = Pinhole.from_intrinsics(160, 120, 110.0, 80.0, 60.0)
    d = np.full((120, 160), 6.0, np.float32)
    d[90:120, 0:40] = 0.8  # something near, bottom-left
    u, v, s = rb.tube_points(d, cam, np.array([0.5, 0.0, 0.0]), 0.8, 1.2, step=2)
    assert len(u) > 0 and np.all(s <= 1.2) and rb.where_in_image(u, v, 160, 120) == "bottom-left"
    assert rb.where_in_image(np.array([]), np.array([]), 160, 120) == "nowhere"


def test_guard_confirm_ignores_single_picture():
    from neurodrone.mission import GuardConfirm, GuardResult
    c = GuardConfirm(2)
    hit, clear = GuardResult(0.46, 0.9, True, "obstacle 0.5 m ahead"), GuardResult(float("inf"), float("inf"), False)
    assert [c(x).blocked for x in (hit, clear, hit, hit, hit, clear)] == [False, False, False, True, True, False]
    assert GuardConfirm(2)(GuardResult(float("inf"), float("inf"), True, "no fresh depth")).blocked  # blind: at once
    assert GuardConfirm(1)(hit).blocked
