"""scripts/analyze_stage6a.py: what follows from the results of the lab day, for every way it can go."""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_stage6a as A  # noqa: E402

PH = dict(rate_hz_worst_window=58.0, longest_gap_s=0.05, lag_s_median=0.062, lag_s_p99=0.08, tracking_ok_share=1.0, drift_m=0.05, ram_free_mb_min=900)
GOOD = dict(config="full", rule="on", passed=True, reasons=[], before=PH, load=dict(PH, vlm_answers=30, vlm_median_s=5.1, vlm_cut_off=1), after=PH, cut_check=dict(frees_gpu=True))


def _bad(*reasons, **load):
    s = copy.deepcopy(GOOD)
    s.update(passed=False, reasons=list(reasons))
    s["load"].update(load)
    return s


def _day(folder, **tests):
    for name, s in tests.items():
        (folder / name).mkdir(parents=True)
        with open(folder / name / ("guard_summary.json" if name.startswith("wall") else "summary.json"), "w") as f:
            json.dump(s, f)
    return A.decide(A.collect(str(folder)))


def _has(lines, *words):
    return any(all(w in x for w in words) for x in lines)


WALL = dict(n=100, block_events=5, first_block_dist_m=[1.21, 1.19, None, 1.2, 1.18], block_reasons=["obstacle 1.2 m ahead"] * 4 + ["only 12 % of the way ahead measured"], measured_share_min=0.12, measured_share_median=0.9)


def test_a_good_day(tmp_path):
    (tmp_path / "frame_loss.json").write_text(json.dumps(dict(verdict="it GOES ON where it was.", tries=[dict(lost=True, back=True, lost_after_s=1.2, heading_change_deg=0.5, moved_m=0.02)])))
    (tmp_path / "frame_tilted.json").write_text(json.dumps(dict(verdict="it takes for level what the camera was AT THE START.")))
    out = _day(tmp_path, ir_1=dict(GOOD, config="ir"), full_1=GOOD, full_norule=dict(_bad("VIO rate fell to 20 Hz"), rule="off"), flyzone_1=GOOD, wall_off=WALL)
    assert _has(out, "fit together") and _has(out, "62 ms old", "--lag") and _has(out, "Fly zone: good") and _has(out, "GOES ON") and _has(out, "5 stops at 1.18 to 1.21 m", "1 of them because too little")
    assert _has(out, "MISSING", "carry_1") and sum("MISSING" in x for x in out) == 1  # the run without the rule is no failure of the day
    text = A.report(A.collect(str(tmp_path)))
    assert "| full_1 (full, rule on) |" in text and "NOT PASSED" in text and "heading changed by 0.5" in text


@pytest.mark.parametrize("tests, words", [
    (dict(), ("MISSING", "full_1")),
    (dict(full_1=_bad("only 120 MB RAM free (limit 500)")), ("MEMORY", "2b")),
    (dict(full_1=_bad("VIO rate fell to 22.0 Hz (needs 30)")), ("do NOT fit", "`full 30`")),
    (dict(full_1=_bad("VIO rate fell to 22.0 Hz (needs 30)"), full30_1=GOOD), ("Only 30", "--min-hz 22")),
    (dict(full_1=_bad("VIO rate fell to 22.0 Hz"), full30_1=_bad("tracking lost in 3.0 % of the messages")), ("smaller VLM", "this is the result")),
    (dict(full_1=dict(_bad("VIO rate fell"), before=dict(PH, rate_hz_worst_window=20.0))), ("weak even without the VLM",)),
    (dict(full_1=GOOD, flyzone_1=_bad("back on the mark the position was 0.60 m off", drift_m=0.6)), ("NOT good", "Posters")),
    (dict(full_1=dict(GOOD, cut_check=dict(frees_gpu=False))), ("does not free the GPU",)),
    (dict(full_1=_bad("x", vlm_cut_off=40, vlm_answers=3)), ("More VLM calls were cut off",)),
    (dict(full_1=GOOD, wall_off=dict(WALL, block_events=2)), ("NOT good: posters or tape on plain walls",)),
    (dict(full_1=GOOD, wall_off=dict(WALL, first_block_dist_m=[1.2, 0.6, 1.1, 1.2, 1.1])), ("NOT good: posters or tape on plain walls",))])  # docs/PLAN.md, section 7: at 0.8 m or more
def test_what_follows(tmp_path, tests, words):
    assert _has(_day(tmp_path, **tests), *words)


def test_the_numbers_are_those_of_the_setting_that_will_be_flown(tmp_path):
    slow = _bad("VIO rate fell to 24 Hz (needs 30)", lag_s_median=0.097, vlm_cut_off=27, vlm_answers=9)
    out = _day(tmp_path, full_1=slow, full30_1=dict(GOOD, load=dict(GOOD["load"], lag_s_median=0.066)))
    assert _has(out, "66 ms old") and not _has(out, "More VLM calls were cut off")


def test_from_the_load_test_to_the_picture(tmp_path):
    """With what vio_load_test.py really writes."""
    import test_vio_load as T
    for name, rule in (("full_1", "on"), ("full_norule", "off")):
        T._run(tmp_path / name, config="full", rule=rule)
        os.rename(tmp_path / name / "r", tmp_path / (name + "_"))
        os.rmdir(tmp_path / name)
        os.rename(tmp_path / (name + "_"), tmp_path / name)
    assert A.main([str(tmp_path), "--figure", str(tmp_path / "f.png")]) == 0
    assert (tmp_path / "f.png").stat().st_size > 20000 and "full_1 (full, rule on)" in (tmp_path / "stage6a.md").read_text()
    s = json.load(open(tmp_path / "full_1" / "summary.json"))
    assert s["times"]["load"][0] - 0.1 < s["vlm_calls"][0][0] < s["times"]["load"][1] and s["vlm_calls"][0][2] == "answer"
