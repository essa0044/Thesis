"""neurodrone/phone.py: what a test program says, big and aloud on a phone, for somebody who carries the camera and cannot read a laptop."""
import io
import json
import os
import socket
import sys
import urllib.error
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import fly_mission as fm  # noqa: E402

from neurodrone import phone as P  # noqa: E402


@pytest.mark.parametrize("line, text", [
    (">> turn right slowly (turning to +30 deg)", "turn right slowly (turning to +30 deg)"),
    (">> walk forward slowly, 2.3 m to go", "walk forward slowly, 2.3 m to go"),
    ("  >>> BACK ON THE MARK, hold still", "BACK ON THE MARK, hold still"),
    ("\aBLOCKED: obstacle at 1.18 m (obstacle 1.2 m ahead)", "BLOCKED: obstacle at 1.18 m (obstacle 1.2 m ahead)"),
    ("[with VLM] 180 s, VIO + VLM: move the camera slowly in a loop", "[with VLM] 180 s, VIO + VLM: move the camera slowly in a loop"),
    ("ARRIVED: at (+2.51, +0.40) m from the start", "ARRIVED: at (+2.51, +0.40) m from the start"),
    ("NOT FOUND: looked in every direction, the red box is not here; at (+0.00, +0.00) m from the start",
     "NOT FOUND: looked in every direction, the red box is not here; at (+0.00, +0.00) m from the start"),
    ("RESULT: PASS", "RESULT: PASS"), ("   COVER them now", "COVER them now"), ("   take your HAND AWAY", "take your HAND AWAY"),
    ("[ctl] search   pos=(+0.0,+0.0,1.2) yaw=+3", None), ("[vlm] 4.71 s  found=False", None), ("  ok   camera: 30 pictures/s", None),
    ("   59.8 poses/s   3 VLM answers   20 s left", None), ("", None)])
def test_what_is_read_aloud(line, text):
    assert P.important(line) == text


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as r:
        return r.read().decode()


def _attach(monkeypatch):  # not in a fixture: pytest puts its own sys.stdout back before the test itself begins
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    return P.attach(port=0), out


def test_the_terminal_still_shows_everything(monkeypatch):
    s, out = _attach(monkeypatch)
    print(">> hold still (looking at +0 deg)", flush=True)
    print("[ctl] search", flush=True)
    assert ">> hold still (looking at +0 deg)\n[ctl] search\n" in out.getvalue()
    assert sys.stdout.isatty() is False and sys.stdout.flush() is None


def test_the_phone_gets_the_newest_line(monkeypatch):
    s, out = _attach(monkeypatch)
    assert "START" in _get(s.port, "/") and json.loads(_get(s.port, "/now"))["say"] == ""
    print(">> turn left slowly (towards the goal)", flush=True)
    a = json.loads(_get(s.port, "/now"))
    print("   59.8 poses/s   3 VLM answers   20 s left", flush=True)
    b = json.loads(_get(s.port, "/now"))
    assert a["say"] == b["say"] == "turn left slowly (towards the goal)" and a["n"] == b["n"] and "59.8" in b["small"]
    print(">> turn left slowly (towards the goal)", flush=True)
    assert json.loads(_get(s.port, "/now"))["n"] == a["n"] + 1  # said again
    sys.stdout.write(">> half a li")
    assert json.loads(_get(s.port, "/now"))["n"] == a["n"] + 1
    sys.stdout.write("ne\n")
    assert json.loads(_get(s.port, "/now"))["say"] == "half a line"
    with pytest.raises(urllib.error.HTTPError):
        _get(s.port, "/etc/passwd")


def test_a_port_in_use_does_not_stop_the_test(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    with socket.socket() as busy:
        busy.bind(("0.0.0.0", 0))
        busy.listen()
        assert P.attach(port=busy.getsockname()[1]) is None
    assert sys.stdout is out and "no phone" in out.getvalue()


def test_only_for_carrying():
    assert fm.arguments(["carry", "--instruction", "x", "--phone"]).phone and not fm.arguments(["carry", "--instruction", "x"]).phone
    with pytest.raises(SystemExit):
        fm.arguments(["mission", "--instruction", "x", "--phone"])
