"""scripts/vio_frame_test.py: what the VIO's coordinate system does after a loss, and when it is started tilted. The person at the camera is played."""
import json
import math
import os
import sys
import threading
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sih_world as W  # noqa: E402
import vio_frame_test as T  # noqa: E402

from neurodrone.bridge import BridgeCore  # noqa: E402
from neurodrone.vio_feed import VioFeed  # noqa: E402


class Table:
    """Camera on a table with somebody who does what he is told, and a VIO that behaves as asked for."""

    def __init__(self, after_a_loss, nose_down=0.0, never_lost=False):
        self.how, self.never_lost = after_a_loss, never_lost
        self.true, self.start = np.array([0.0, 0, 0, 0, -math.radians(nose_down), 0]), np.zeros(6)
        self.frame, self.covered, self.said = W.Frame(nose_down_deg=nose_down), False, []
        self.feed = VioFeed(port=0)
        self.core, self.stop = BridgeCore(shm_dir=None, ports=[self.feed.port]), False
        self.t = threading.Thread(target=self._send, daemon=True)
        self.t.start()

    def _send(self):
        while not self.stop:
            if not self.covered:
                p, q = self.frame.of(*W.vio_pose(self.true, self.start, (0, 0, 0)))
                self.core.on_pose(time.time() - 0.05, p, q)
            self.core.on_status(2 if self.covered else 1, 0.012)
            time.sleep(1 / 60)

    def ask(self, text):
        self.said.append(text)
        if "quarter turn" in text:
            self.true[5] = math.radians(88)
        if "take the book away" in text.lower():
            self.true[4] = 0.0

    def say(self, text):
        self.said.append(text)
        if "COVER" in text and not self.never_lost:
            self.covered = True
        if "HAND AWAY" in text and self.covered:
            now = W.vio_pose(self.true, self.start, (0, 0, 0))
            if self.how == "again":
                self.frame.begin_again(now)
            self.covered = False

    def close(self):
        self.stop = True
        self.t.join()
        self.feed.close()


@pytest.mark.parametrize("how, word", [("on", "GOES ON"), ("again", "BEGINS AGAIN")])
def test_after_a_loss(tmp_path, how, word):
    t = Table(how)
    try:
        r = T.after_a_loss(t.feed, t.ask, t.say, times=2, cover_s=0.7, wait_s=3.0)
    finally:
        t.close()
    assert len(r["tries"]) == 2 and all(x["lost"] for x in r["tries"])
    assert r["turned_deg"] == pytest.approx(88, abs=1)
    assert word in r["verdict"] and any(word in s for s in t.said)
    if how == "again":
        assert r["tries"][0]["heading_change_deg"] == pytest.approx(-88, abs=1)
    json.dumps(r)


def test_the_motion_sensor_carries_it_over():
    t = Table("on", never_lost=True)
    try:
        r = T.after_a_loss(t.feed, t.ask, t.say, times=1, cover_s=0.7, wait_s=2.0)
    finally:
        t.close()
    assert not r["tries"][0]["lost"] and "NO LOSS" in r["verdict"]


def test_started_tilted():
    t = Table("on", nose_down=15.0)
    try:
        r = T.started_tilted(t.feed, t.ask, t.say, wait_s=3.0)
    finally:
        t.close()
    assert r["tilted"]["pitch_deg"] == pytest.approx(0, abs=0.5) and r["level"]["pitch_deg"] == pytest.approx(15, abs=0.5)
    assert "AT THE START" in r["verdict"]


def test_the_result_before_the_way_out_is_kept(tmp_path):
    """First "it BEGINS AGAIN", then the same test with ND_REANCHOR=1: both are needed for the thesis."""
    p = tmp_path / "frame_loss.json"
    T.keep_older(str(p))  # nothing there yet
    for k in (1, 2):
        p.write_text(str(k))
        T.keep_older(str(p))
        assert not p.exists() and (tmp_path / f"frame_loss_{k}.json").read_text() == str(k)
