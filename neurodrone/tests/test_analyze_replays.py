"""scripts/analyze_replays.py: with what record_replay.py really writes, and with made-up marks."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)
import analyze_replays as A  # noqa: E402
import fakes  # noqa: E402
import record_replay as rr  # noqa: E402


def test_from_the_recording_to_the_table(tmp_path, capsys):
    out = str(tmp_path / "run01_chair_free")

    def lines():
        import time
        time.sleep(0.4)
        yield "d=3.0"
        time.sleep(0.4)
        yield "q"
    rr.main(["record", "--out", out, "--instruction", "the wooden chair", "--min-free-gb", "0"], lines=lines(),
            open_cams=lambda f, i: fakes.FakeRealSense(wall_m=9.0, target_m=3.0, noise_m=0.0, fps=40, on_frame=f, on_imu=i))
    rec = rr.Recording(out)
    for name, more in (("replay_aligned", []), ("replay_raw_q20", ["--use-depth", "raw", "--box-q", "20"])):
        a = rr.build_parser().parse_args(["replay", out, "--vlm-period", "0.05"] + more)
        rr.replay(rec, a, ask=lambda rgb: ('{"found": true, "box": [440, 420, 560, 580]}', (160, 120), 0.5), out_dir=os.path.join(out, name))
    assert A.main([str(tmp_path), "--figure", str(tmp_path / "f.png")]) == 0
    text = capsys.readouterr().out
    assert "| aligned | 1 |" in text and "| raw_q20 | 1 |" in text and "| the wooden chair | 3.0 m | 3.00 (+0.00) | 3.00 (+0.00) |" in text and (tmp_path / "f.png").exists()


def test_what_counts_for_the_guard_and_for_missing_objects():
    m = dict(setting="aligned", target="x", absent=False, answers=2, found=1.0, seen=None, error=None, guard=1.0, blocked=False, tape=None, pole=None)
    s = A.summary([dict(m, tape=4.0, pole=1.0, blocked=True), dict(m, tape=6.0, pole=3.0), dict(m, tape=4.0, blocked=True), dict(m, tape=1.5, blocked=True), dict(m, absent=True, found=0.5),
                   dict(m, tape=2.5, seen=3.2, error=0.7), dict(m, tape=6.0, seen=6.1, error=0.1)])
    assert (s["blocked_at_pole"], s["at_pole"]) == (1, 1) and (s["blocked_free"], s["free"]) == (1, 3)  # 1.5 m before the object the guard may block
    assert s["invented"] == 0.5 and s["within"] == 1 and s["n"] == 2 and s["worst"] == 0.7


def test_an_empty_folder(tmp_path, capsys):
    assert A.main([str(tmp_path)]) == 1 and "no run" in capsys.readouterr().out
    json.dumps({})
