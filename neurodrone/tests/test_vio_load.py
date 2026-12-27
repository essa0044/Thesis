"""vio_load_test.py (does the VIO keep up beside the VLM?), the per-picture guard confirmation in the go-around, and
the flight program's --vlm-when search (22 Dec 2026)."""
import argparse
import json
import math
import os
import sys
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import vio_load_test as V  # noqa: E402
from neurodrone import mission as M  # noqa: E402
from neurodrone import ollama as O  # noqa: E402
from neurodrone.ollama import Cancelled  # noqa: E402
from neurodrone.vio_gate import VioGate  # noqa: E402

# a stand-in for the in-container logger: poses at 60 Hz; during [slow_from, slow_to] s only at `hz`, `vo` as status
FAKE = r'''
import json, sys, time
hz, slow_from, slow_to, vo = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
t0 = time.time()
while time.time() - t0 < 60:
    t = time.time() - t0
    slow = slow_from <= t < slow_to
    for k in ("color", "depth"):
        print(json.dumps(dict(k=k, t=time.time())))
    print(json.dumps(dict(k="pose", t=time.time(), x=0.0, y=0.0, z=0.0)))
    print(json.dumps(dict(k="status", t=time.time(), vo=vo if slow else 1, track_ms=2.0, cb_ms=3.0)), flush=True)
    time.sleep(1.0 / (hz if slow else 60.0))
'''


class FakeTegra:
    def __init__(self, used=5000):
        self.used, self.records = used, []

    def start(self):
        self.run = True

        def loop():
            while self.run:
                self.records.append(dict(t=time.time(), ram_used_mb=self.used, ram_total_mb=7620, swap_used_mb=0, gpu_load_pct=60))
                time.sleep(0.05)
        self.th = threading.Thread(target=loop, daemon=True)
        self.th.start()
        return self

    def wait_first(self, t):
        return True

    def stop(self):
        self.run = False


def _run(tmp_path, hz=60, vo=1, used=5000, ask_vlm=None, slow=(0.0, 0.0), config="ir", rule="off", answer_s=0.2):
    def vlm(k, abort=None):
        t0 = time.time()
        while time.time() - t0 < answer_s:
            if abort is not None and abort():
                raise Cancelled()
            time.sleep(0.005)
        return 0.2
    return V.main(["--config", config, "--rule", rule, "--out", str(tmp_path / "r"), "--before", "1.5", "--load", "6", "--after", "1.5"],
                  stream_cmd=[sys.executable, "-u", "-c", FAKE, str(hz), str(slow[0]), str(slow[1]), str(vo)],
                  ask_vlm=ask_vlm or vlm, tegra=FakeTegra(used), ask=lambda _: "")


def test_load_test_passes_and_writes_summary(tmp_path):
    s = _run(tmp_path, config="full")
    assert s["passed"], s["reasons"]
    d = json.load(open(tmp_path / "r" / "summary.json"))
    assert d["load"]["vlm_answers"] >= 10 and d["load"]["ram_free_mb_min"] == 2620 and d["after"]["poses"] > 0
    with pytest.raises(SystemExit, match="new folder"):
        _run(tmp_path)


def test_load_test_fails_on_slow_vio_and_lost_tracking(tmp_path):
    s = _run(tmp_path, hz=4, vo=2, slow=(1.0, 30.0))
    assert not s["passed"]
    text = "; ".join(s["reasons"])
    assert "VIO rate" in text and "without a position" in text and "tracking lost" in text


def test_load_test_fails_on_memory_and_vlm_errors(tmp_path):
    def broken(k, abort=None):
        raise RuntimeError("cudaMalloc failed: out of memory")
    s = _run(tmp_path, used=7300, ask_vlm=broken)
    text = "; ".join(s["reasons"])
    assert not s["passed"] and "MB RAM free" in text and "VLM error" in text


def test_load_test_says_when_no_vio(tmp_path):
    with pytest.raises(SystemExit, match="no position from the VIO"):
        V.main(["--config", "ir", "--out", str(tmp_path / "x"), "--wait-s", "1"],
               stream_cmd=[sys.executable, "-c", "import sys; print('boom', file=sys.stderr)"], ask_vlm=lambda k: 1.0,
               tegra=FakeTegra(), ask=lambda _: "")


def test_worst_window_gap_and_loop_error():
    t = list(np.arange(0, 5, 1 / 60)) + list(np.arange(5, 10, 1 / 20))  # 60 Hz, then 20 Hz
    r = V.window_rates(t, 0, 10)
    assert r[0] == pytest.approx(60, abs=0.5) and r[1] == pytest.approx(20, abs=0.5)
    assert V.longest_gap([0.1, 0.2, 1.5], 0, 2) == pytest.approx(1.3)
    ph = np.linspace(0, 2 * math.pi, 400)
    poses = [dict(t=2 + 6 * i / 399, x=math.sin(p) + (0.1 if i > 200 else 0), y=1 - math.cos(p), z=0) for i, p in enumerate(ph)]
    still = [dict(t=k / 50, x=0, y=0, z=0) for k in range(100)]
    end = [dict(t=8 + k / 50, x=0.1, y=0, z=0) for k in range(101)]
    e = V.loop_error(still + poses + end, 0, 10)
    assert e["drift_m"] == pytest.approx(0.1, abs=0.01) and e["moved_m"] > 1.9


# ----------------------------------------------------------------------------- guard confirmation in the flight
def test_confirm_counts_a_picture_once():
    hit, clear = M.GuardResult(0.5, 1.0, True, "x"), M.GuardResult(9.0, 9.0, False)
    a, b, c = np.zeros((2, 2)), np.zeros((2, 2)), np.zeros((2, 2))
    g = M.GuardConfirm(2)
    assert not g(hit, a).blocked and not g(hit, a).blocked  # the 20 Hz loop saw the same picture twice
    assert g(hit, b).blocked and g(hit, b).blocked
    assert not g(clear, c).blocked and not g(hit, c).blocked


def test_avoider_needs_two_pictures_with_confirm():
    cam = M.Pinhole.from_intrinsics(160, 120, 110.0, 80.0, 60.0)
    free, wall = np.full((120, 160), 9.0, np.float32), np.full((120, 160), 0.9, np.float32)
    cmd = M.Command(0.5, 0, 0, 0, "fly")
    av, cf = M.Avoider(), M.GuardConfirm(2)
    kw = dict(att_deg=(0.0, 0.0), confirm=cf)
    assert av.step(cmd, free, cam, 0.0, 0.0, **kw)[0].vx == 0.5
    assert av.step(cmd, wall, cam, 0.0, 0.05, **kw)[0].vx == 0.5  # one picture: fly on
    out, g = av.step(cmd, wall.copy(), cam, 0.0, 0.1, **kw)  # a second picture: stop (no way round a wall)
    assert g.blocked and out.vx == 0 and out.phase == "blocked"
    assert av.step(cmd, None, cam, 9.0, 0.15, **kw)[1].blocked  # blind: at once
    assert M.Avoider().step(cmd, wall, cam, 0.0, 0.0, att_deg=(0.0, 0.0))[1].blocked  # without confirm: as before


def _worker(monkeypatch, when):
    import sim_mission as S
    from neurodrone import flight

    class Cams:
        def rgb(self):
            return np.zeros((108, 192, 3), np.uint8), 0.0

        def depth(self):
            return np.full((480, 640), 5.0, np.float32), 0.0

    class Log:
        rows = []

        def log(self, kind, **kw):
            self.rows.append(kind)
    calls = {"n": 0}

    def fake_ask(*_a, **_k):
        calls["n"] += 1
        return '{"found": true, "box": [440, 420, 560, 580]}', 0.01
    monkeypatch.setattr(flight, "ask_ollama", fake_ask)
    a = argparse.Namespace(consensus_need=2, consensus_window=3, consensus_tol=1.5, max_side=896, ollama="", model="",
                           instruction="the red box", standoff=1.5, alt=2.0, vlm_period=0.0, save_frames=None, vlm_when=when)
    from neurodrone.types import VehicleState
    log = Log()
    log.rows = []
    w = S.VlmWorker(a, Cams(), lambda: VehicleState(down_m=-2.0), log)
    w.start()
    time.sleep(2.0)
    w.stop = True
    w.join(timeout=3)
    return calls["n"], w.goal, log.rows


def test_vlm_when_search_stops_after_the_goal_is_confirmed(monkeypatch):
    pytest.importorskip("PIL")
    n, goal, rows = _worker(monkeypatch, "search")
    assert n == 2 and goal is not None and rows.count("vlm_paused") == 1  # 2 agreeing answers, then silence
    n, goal, rows = _worker(monkeypatch, "always")
    assert n > 3 and "vlm_paused" not in rows


# ----------------------------------------------------------------------------- the VIO goes first
def test_gate_yields_early_and_waits_for_recovery():
    now = {"t": 100.0}
    g = VioGate(clock=lambda: now["t"])
    assert g.must_stop() and g.reason == "no position yet"

    def run(seconds, hz):
        for _ in range(int(seconds * hz)):
            now["t"] += 1.0 / hz
            g.pose()
    run(0.6, 90)
    assert g.healthy() and not g.may_start()  # healthy again, but not yet for a whole second
    run(1.1, 90)
    assert g.may_start()
    run(1.0, 35)  # still above the drone's 30/s, but the VLM must already be off
    assert g.must_stop() and "positions/s" in g.reason
    run(1.5, 90)
    assert g.may_start()
    now["t"] += 0.15
    assert g.must_stop() and "no position for" in g.reason
    run(2.0, 90)
    g.status(False)
    assert g.must_stop() and g.reason == "tracking lost"


def test_rule_cuts_the_vlm_when_the_vio_gets_weak(tmp_path):
    # 1 s per answer: with 0.2 s the last call can be over, and the next one not be allowed, before the rate is low enough for a cut
    s = _run(tmp_path, hz=20, slow=(3.0, 5.0), rule="on", answer_s=1.0)
    assert s["load"]["vlm_cut_off"] >= 1 and s["load"]["vlm_waited_s"] > 1.0 and s["load"]["vlm_errors"] == 0
    assert s["rule"] == "on" and s["cut_check"]["normal_s"] == 0.2


class _Slow(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.calls += 1
        time.sleep(self.server.delay)
        out = json.dumps({"message": {"content": "hi"}}).encode()
        try:
            self.send_response(self.server.code)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        except OSError:
            pass

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
    s.delay, s.code, s.calls = 0.1, 200, 0
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


def test_chat_can_be_cut_off(server):
    url = f"http://127.0.0.1:{server.server_port}"
    assert O.chat(url, "m", b"x", "the box", abort=lambda: False)["text"] == "hi"
    server.delay = 3.0
    t0 = time.time()
    with pytest.raises(Cancelled):
        O.chat(url, "m", b"x", "the box", abort=lambda: time.time() - t0 > 0.3)
    assert time.time() - t0 < 1.0  # at once, not after the server's 3 s
    server.delay, server.code = 0.0, 500
    with pytest.raises(urllib.error.HTTPError, match="500"):
        O.chat(url, "m", b"x", "the box", abort=lambda: False)


def test_cut_check_tells_a_freed_gpu_from_a_busy_one():
    busy = {"until": 0.0}

    def server(frees):
        def ask(k, abort=None):
            t0 = time.time()
            wait = max(0.0, busy["until"] - t0)
            busy["until"] = t0 + wait + 0.5
            while time.time() - t0 < wait + 0.5:
                if abort is not None and abort():
                    if frees:
                        busy["until"] = time.time()
                    raise Cancelled()
                time.sleep(0.005)
            return time.time() - t0
        return ask
    assert V.cut_check(server(True), cut_after_s=0.1)["frees_gpu"] is True
    busy["until"] = 0.0
    assert V.cut_check(server(False), cut_after_s=0.1)["frees_gpu"] is False


def test_verdict_on_lag_and_drift():
    """26 Dec 2026: positions that come late, or a VIO that ran away without reporting lost tracking, must not pass."""
    a = argparse.Namespace(min_hz=30.0, max_gap=0.2, min_free_mb=500.0, max_extra_lag=0.1, max_drift=0.2, config="ir")
    before = dict(lag_s_median=0.04, drift_m=0.03, swap_used_mb_max=0)
    load = dict(rate_hz_worst_window=55.0, longest_gap_s=0.05, tracking_ok_share=1.0, ram_free_mb_min=900, swap_used_mb_max=0,
                vlm_errors=0, vlm_answers=20, lag_s_p99=0.09, drift_m=0.05, moved_m=2.0)
    assert V.verdict(before, load, a) == (True, [])
    ok, why = V.verdict(before, dict(load, lag_s_p99=0.25), a)
    assert not ok and "210 ms later" in why[0]
    ok, why = V.verdict(before, dict(load, drift_m=1.4), a)
    assert not ok and "1.40 m off" in why[0]
    assert V.verdict(before, dict(load, drift_m=1.4, moved_m=0.1), a)[0]  # the camera never moved: says nothing
    s = V.phase_summary([dict(k="pose", t=k / 50, lag=0.04 + (0.2 if k == 90 else 0), x=0, y=0, z=0) for k in range(100)], 0, 2)
    assert s["lag_s_median"] == pytest.approx(0.04) and s["lag_s_max"] == pytest.approx(0.24)
