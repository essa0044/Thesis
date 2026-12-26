"""scripts/analyze_series.py on a synthetic mission log in the real nd_obstacles world."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import analyze_series as A  # noqa: E402

WORLDS = os.path.join(HERE, "..", "sim", "worlds")


def _write_log(path, final_e=10.0, lateral=-0.8, outcome="arrived", instruction="the red box"):
    rows = [dict(t=0.0, kind="start", instruction=instruction, world="nd_obstacles", settings={}),
            dict(t=10.0, kind="offboard", alt_m=2.0),
            dict(t=12.0, kind="vlm", box=[0.4, 0.4, 0.6, 0.6], latency_s=25.0, accepted=None),
            dict(t=18.0, kind="vlm", box=[0.4, 0.4, 0.6, 0.6], latency_s=6.0, accepted=[0.0, 10.0, -2.0]),
            dict(t=24.0, kind="vlm", box=None, latency_s=5.0, accepted=[0.0, 10.0, -2.0])]
    t, e = 18.0, 0.0
    while e < final_e:
        n = lateral if 4.0 < e < 8.0 else 0.0
        rows.append(dict(t=round(t, 2), kind="ctl", phase="avoid" if 4.0 < e < 8.0 else "fly", n=n, e=e, d=-2.0))
        t += 0.05
        e = round(e + 0.05, 3)
    rows.append(dict(t=round(t, 2), kind="ctl", phase="arrived", n=0.0, e=final_e, d=-2.0))
    rows.append(dict(t=round(t + 3, 2), kind="end", outcome=outcome, duration_s=round(t + 3 - 10, 1), n=0.0,
                     e=final_e, d=-2.0))
    with open(path, "w") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + "\n")


def test_world_parsing():
    w = A.load_world(os.path.join(WORLDS, "nd_obstacles.sdf"))
    assert {"red_box", "blue_barrel", "green_box", "white_box", "yellow_pole"} <= set(w)
    assert w["red_box"]["n"] == 0 and w["red_box"]["e"] == 12 and w["red_box"]["he"] == 0.5
    assert abs(A.surface_dist(w["yellow_pole"], 0.2, 7.0) - 0.85) < 1e-9


def test_run_metrics(tmp_path):
    p = tmp_path / "run.jsonl"
    _write_log(p)
    r = A.analyze_run(str(p), WORLDS)
    assert r["outcome"] == "arrived" and r["right_target"] and r["success"]
    assert r["standoff_m"] == 1.5  # red box face at east 11.5
    assert r["pole_surface_m"] == 0.85 and r["prop_clear_m"] == round(0.85 - A.PROP_RADIUS_M, 2)
    assert r["t_goal_s"] == 8.0 and r["vlm_n"] == 3 and r["vlm_first_s"] == 25.0 and r["vlm_median_s"] == 5.5
    assert 3.5 < r["avoid_s"] < 4.5


def test_collision_and_timeout_fail(tmp_path):
    p = tmp_path / "hit.jsonl"
    _write_log(p, lateral=0.0)  # straight through the pole
    r = A.analyze_run(str(p), WORLDS)
    assert r["prop_clear_m"] < 0 and not r["success"]
    p2 = tmp_path / "late.jsonl"
    _write_log(p2, outcome="timeout")
    assert not A.analyze_run(str(p2), WORLDS)["success"]


def test_summary_table(tmp_path, capsys):
    for i in range(3):
        _write_log(tmp_path / f"r{i}.jsonl")
    assert A.main([str(tmp_path / "*.jsonl"), "--worlds", WORLDS, "--out", str(tmp_path / "sum")]) == 0
    out = capsys.readouterr().out
    assert "| nd_obstacles | the red box | sweep | 3 | 3/3 |" in out
    assert (tmp_path / "sum.csv").exists() and (tmp_path / "sum.json").exists()


def test_control_loop_rate(tmp_path):
    """Stage 2's '20 Hz held' check: median loop rate and the share of late steps (> 75 ms)."""
    p = tmp_path / "run.jsonl"
    _write_log(p)  # control rows every 50 ms
    r = A.analyze_run(str(p), WORLDS)
    assert r["loop_hz_median"] == 20.0 and r["loop_late_share"] == 0.0
    rows = [json.loads(line) for line in open(p)]
    ctl = [x for x in rows if x["kind"] == "ctl"]
    for k, x in enumerate(ctl):  # every 10th step arrives 100 ms late
        x["t"] = round(x["t"] + 0.1 * (k // 10), 3)
    with open(p, "w") as f:
        f.write("\n".join(json.dumps(x) for x in rows) + "\n")
    r = A.analyze_run(str(p), WORLDS)
    assert 0.08 < r["loop_late_share"] < 0.12
    g = A.summarize([dict(r, world="nd_obstacles", instruction="the red box", search="sweep")])[0]
    assert g["loop_hz_min"] == r["loop_hz_median"] and g["loop_late_max"] == r["loop_late_share"]


def test_simulation_speed(tmp_path):
    """RTF from the simulation clock logged with each control step; the VLM delay in simulated seconds."""
    p = tmp_path / "run.jsonl"
    _write_log(p)
    rows = [json.loads(line) for line in open(p)]
    ctl = [x for x in rows if x["kind"] == "ctl"]
    t0 = ctl[0]["t"]
    for x in ctl:
        x["sim"] = round(100.0 + 0.5 * (x["t"] - t0), 4)  # half speed
    with open(p, "w") as f:
        f.write("\n".join(json.dumps(x) for x in rows) + "\n")
    r = A.analyze_run(str(p), WORLDS)
    assert r["rtf"] == 0.5
    g = A.summarize([dict(r, world="nd_obstacles", instruction="the red box", search="sweep")])[0]
    assert g["rtf_min"] == 0.5


def test_vlm_errors_counted(tmp_path):
    """A failed VLM call (HTTP 500, reset) is logged as kind=vlm_error; the table sums them per group."""
    p = tmp_path / "run.jsonl"
    _write_log(p)
    with open(p, "a") as f:
        for t in (13.0, 14.5):
            f.write(json.dumps(dict(t=t, kind="vlm_error", error="<HTTPError 500: 'Internal Server Error'>")) + "\n")
    r = A.analyze_run(str(p), WORLDS)
    assert r["vlm_errors"] == 2 and r["vlm_n"] == 3
    g = A.summarize([dict(r, world="nd_obstacles", instruction="the red box", search="sweep")] * 2)[0]
    assert g["vlm_errors"] == 4
    assert A.markdown([g]).splitlines()[2].endswith("| 4 | – |")  # last column: only for absent targets


def test_absent_target_counts_false_goals(tmp_path):
    """Missions to something that is not in the world (stage 2c): right = no goal ever accepted, i.e. a timeout."""
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    _write_log(a, outcome="timeout", instruction="the yellow ball")  # the synthetic log accepts a goal: false goal
    _write_log(b, outcome="timeout", instruction="the yellow ball")
    rows = [json.loads(x) for x in open(b)]
    for r in rows:
        if r["kind"] == "vlm":
            r["accepted"], r["box"] = None, None
    open(b, "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
    ra, rb = A.analyze_run(str(a), WORLDS), A.analyze_run(str(b), WORLDS)
    assert ra["absent"] and ra["false_goal"] and not ra["success"]
    assert rb["absent"] and rb["false_goal"] is False and rb["success"]
    g = A.summarize([ra, rb])
    assert g[0]["false_goals"] == 1 and "1/2" in A.markdown(g).splitlines()[-1]
