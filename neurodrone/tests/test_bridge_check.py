"""scripts/bridge_check.py with a bridge that runs well, and one that does not."""
import os
import socket
import sys
import threading
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import bridge_check as C  # noqa: E402
from neurodrone.bridge import BridgeCore  # noqa: E402
from neurodrone.shmframes import FrameWriter  # noqa: E402

META = dict(width=64, height=36, fx=40.0, ppx=32.0, ppy=18.0)


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture
def bridge(tmp_path):
    """60 positions, 30 depth and 6 colour pictures per second, until the test is over."""
    port, stop, how = _free_port(), threading.Event(), dict(vio=True, vo=1)
    core = BridgeCore(shm_dir=None, ports=[port], reanchor=False)
    color, depth = FrameWriter(str(tmp_path / "nd_color"), (36, 64, 3), np.uint8, META), FrameWriter(str(tmp_path / "nd_depth"), (36, 64), np.uint16, META)

    def run():
        k = 0
        while not stop.is_set():
            now = time.time()
            if how["vio"]:
                core.on_pose(now - 0.06, (1.0, -0.5, 0.2), (0.0, 0.0, 0.0, 1.0))
                core.on_status(how["vo"], 0.01)
            if k % 2 == 0:
                depth.write(np.full((36, 64), 2000, np.uint16), now - 0.03)
            if k % 10 == 0:
                color.write(np.full((36, 64, 3), 90, np.uint8), now - 0.1)
            k += 1
            time.sleep(1 / 60)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    yield tmp_path, port, how
    stop.set()
    th.join()


def _run(tmp_path, port, *more):
    return C.main(["--shm-dir", str(tmp_path), "--port", str(port), "--seconds", "1.2", "--out", str(tmp_path / "out"), *more])


def test_all_is_well(bridge, capsys):
    tmp_path, port, _ = bridge
    assert _run(tmp_path, port) == 0
    out = capsys.readouterr().out
    assert out.count("  ok ") == 3 and "64x36" in out and "forward +1.00 m, right +0.50 m, up +0.20 m" in out and "100 % of it measured" in out
    assert {"look_color.jpg", "look_depth.jpg"} <= set(os.listdir(tmp_path / "out"))


def test_the_vio_says_that_it_is_lost(bridge, capsys):
    tmp_path, port, how = bridge
    how["vo"] = 2
    assert _run(tmp_path, port) == 1
    assert "tracking LOST" in capsys.readouterr().out


def test_nothing_comes(tmp_path, capsys):
    assert _run(tmp_path, _free_port()) == 1
    out = capsys.readouterr().out
    assert out.count("  NO ") == 3 and "nd_vslam.sh full" in out and "vo_pose_covariance" in out


def test_a_file_from_yesterday(tmp_path, capsys):
    FrameWriter(str(tmp_path / "nd_color"), (36, 64, 3), np.uint8, META).write(np.zeros((36, 64, 3), np.uint8), time.time() - 5000)
    _run(tmp_path, _free_port())
    assert "from an earlier run" in capsys.readouterr().out


def test_somebody_else_listens(tmp_path, capsys):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    assert _run(tmp_path, s.getsockname()[1]) == 1 and "pkill -9 -f fly_mission" in capsys.readouterr().out
    s.close()
