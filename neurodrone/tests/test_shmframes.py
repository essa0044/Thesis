"""neurodrone/shmframes.py: pictures from the VIO's container to the flight program through shared memory (/dev/shm)."""
import os
import struct
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from neurodrone.shmframes import FrameReader, FrameWriter  # noqa: E402


def _pic(v, shape=(6, 8), dtype=np.uint16):
    return np.full(shape, v, dtype)


def test_the_reader_gets_the_newest_picture_with_its_time(tmp_path):
    p = str(tmp_path / "depth")
    w = FrameWriter(p, (6, 8), np.uint16, meta=dict(fx=4.0))
    r = FrameReader(p)
    assert r.latest() is None  # nothing written yet
    w.write(_pic(1), stamp=10.0)
    w.write(_pic(2), stamp=11.5)
    f = r.latest()
    assert f.seq == 2 and f.stamp == 11.5 and (f.data == 2).all() and f.data.dtype == np.uint16
    assert r.meta == dict(fx=4.0)


def test_the_same_picture_is_the_same_object(tmp_path):
    """GuardConfirm counts pictures by object identity."""
    p = str(tmp_path / "depth")
    w = FrameWriter(p, (6, 8), np.uint16)
    r = FrameReader(p)
    w.write(_pic(1), stamp=1.0)
    a = r.latest()
    assert r.latest().data is a.data
    w.write(_pic(1), stamp=2.0)
    assert r.latest().data is not a.data


def test_a_picture_that_was_read_does_not_change_later(tmp_path):
    p = str(tmp_path / "depth")
    w = FrameWriter(p, (6, 8), np.uint16, slots=3)
    r = FrameReader(p)
    w.write(_pic(7), stamp=1.0)
    f = r.latest()
    for k in range(10):
        w.write(_pic(100 + k), stamp=2.0 + k)
    assert (f.data == 7).all()


def test_a_half_written_picture_is_not_handed_out(tmp_path):
    p = str(tmp_path / "depth")
    w = FrameWriter(p, (6, 8), np.uint16, slots=2)
    r = FrameReader(p)
    w.write(_pic(1), stamp=1.0)
    # the writer is in the middle of overwriting the slot that holds picture 1 (as if the reader were very slow)
    w._begin(3)
    assert r.latest() is None


def test_colour_pictures_and_a_reader_that_starts_first(tmp_path):
    p = str(tmp_path / "color")
    r = FrameReader(p)
    assert r.latest() is None  # the bridge is not running yet
    w = FrameWriter(p, (4, 5, 3), np.uint8)
    img = np.arange(60, dtype=np.uint8).reshape(4, 5, 3)
    w.write(img, stamp=3.0)
    assert (r.latest().data == img).all()


def test_the_bridge_can_be_restarted(tmp_path):
    """The container is started anew: another size of picture, counting from 1 again."""
    p = str(tmp_path / "depth")
    w = FrameWriter(p, (6, 8), np.uint16)
    for k in range(5):
        w.write(_pic(k), stamp=float(k))
    r = FrameReader(p)
    assert r.latest().seq == 5
    w.close()
    w2 = FrameWriter(p, (3, 4), np.uint16)
    w2.write(_pic(9, (3, 4)), stamp=100.0)
    f = r.latest()
    assert f.seq == 1 and f.data.shape == (3, 4) and f.stamp == 100.0


def test_wrong_size_is_refused(tmp_path):
    w = FrameWriter(str(tmp_path / "depth"), (6, 8), np.uint16)
    with pytest.raises(ValueError, match="6, 8"):
        w.write(_pic(1, (5, 8)), stamp=1.0)


def test_between_two_processes(tmp_path):
    p = str(tmp_path / "depth")
    code = ("import sys, time, numpy as np; sys.path.insert(0, %r)\n"
            "from neurodrone.shmframes import FrameWriter\n"
            "w = FrameWriter(%r, (360, 640), np.uint16)\n"
            "for k in range(1, 301): w.write(np.full((360, 640), k, np.uint16), stamp=float(k)); time.sleep(0.001)\n" % (os.path.join(HERE, ".."), p))
    proc = subprocess.Popen([sys.executable, "-c", code])
    r, seen, last = FrameReader(p), 0, 0
    while proc.poll() is None or last < 300:
        f = r.latest()
        if f is not None and f.seq != last:
            assert f.seq > last and (f.data == f.seq).all() and f.stamp == f.seq  # never torn, never backwards
            last, seen = f.seq, seen + 1
        if proc.poll() is not None and last >= 300:
            break
    assert last == 300 and seen > 20
