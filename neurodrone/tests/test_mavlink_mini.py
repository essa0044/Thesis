"""neurodrone/mavlink_mini.py against the official MAVLink implementation (pymavlink)."""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ["MAVLINK20"] = "1"
mv = pytest.importorskip("pymavlink.dialects.v20.common")
from neurodrone import mavlink_mini as mm  # noqa: E402


def _decode(raw):
    p = mv.MAVLink(None)
    return p.parse_buffer(raw)


def test_what_we_send_is_mavlink():
    t = mm.Talker(sysid=1, compid=191)
    raw = t.heartbeat() + t.vision(1798290640250000, (1.0, -2.0, -0.5), (0.1, -0.2, 1.5), 3) + t.command(21, 1, 1, p5=48.5)
    hb, v, c = _decode(raw)
    assert hb.get_type() == "HEARTBEAT" and hb.type == mv.MAV_TYPE_ONBOARD_CONTROLLER and hb.autopilot == mv.MAV_AUTOPILOT_INVALID
    assert (hb.get_srcSystem(), hb.get_srcComponent()) == (1, 191)
    assert v.get_type() == "VISION_POSITION_ESTIMATE" and v.usec == 1798290640250000 and (v.x, v.y, v.z) == (1.0, -2.0, -0.5)
    assert (v.roll, v.pitch, v.yaw) == pytest.approx((0.1, -0.2, 1.5), abs=1e-6) and v.reset_counter == 3
    assert all(math.isnan(x) for x in v.covariance) and len(v.covariance) == 21
    assert c.get_type() == "COMMAND_LONG" and (c.command, c.target_system, c.target_component, c.param5) == (21, 1, 1, 48.5)
    assert [m.get_seq() for m in (hb, v, c)] == [0, 1, 2]


def _px4():
    m = mv.MAVLink(None, srcSystem=1, srcComponent=1)
    return m, m.heartbeat_encode(2, 12, 128 | 1, (6 << 16), 4).pack(m), m.attitude_encode(5, 0.1, 0.2, 0.3, 0, 0, 0).pack(m)


def test_takes_a_stream_apart_wherever_it_is_cut():
    m, hb, att = _px4()
    stream = b"\x00\x13garbage\xfd" + att + hb + b"\xfd\x03" + att + hb
    for cut in (1, 3, 7, 50, 1000):
        f, got = mm.Framer(), []
        for i in range(0, len(stream), cut):
            got += f.feed(stream[i:i + cut])
        beats = [x for x in got if x.msgid == 0]
        assert len(beats) == 2 and beats[0].raw == hb and (beats[0].sysid, beats[0].compid) == (1, 1)
        assert mm.heartbeat_fields(beats[0]) == dict(type=2, base_mode=129, custom_mode=6 << 16)


def test_the_older_version_of_the_language():
    """PX4 speaks MAVLink 1 until it hears version 2."""
    m1 = pytest.importorskip("pymavlink.dialects.v10.common")
    m = m1.MAVLink(None, srcSystem=1, srcComponent=1)
    m.robust_parsing = True
    hb = m.heartbeat_encode(2, 12, 129, 4 << 16 | 6 << 24, 4).pack(m)
    got = mm.Framer().feed(hb)
    assert len(got) == 1 and got[0].msgid == 0 and mm.heartbeat_fields(got[0])["custom_mode"] == 4 << 16 | 6 << 24


def test_a_damaged_heartbeat_is_no_heartbeat():
    _, hb, _ = _px4()
    bad = bytearray(hb)
    bad[12] ^= 0x40
    assert [x for x in mm.Framer().feed(bytes(bad) + hb) if x.msgid == 0][-1].raw == hb
    assert len([x for x in mm.Framer().feed(bytes(bad)) if x.msgid == 0]) == 0


@pytest.mark.parametrize("main, sub, name", [(6, 0, "OFFBOARD"), (4, 2, "TAKEOFF"), (4, 3, "HOLD"), (4, 6, "LAND"), (4, 5, "RETURN_TO_LAUNCH"),
                                             (3, 0, "POSCTL"), (9, 0, "9:0")])
def test_px4s_modes_have_mavsdks_names(main, sub, name):
    assert mm.px4_mode(main << 16 | sub << 24) == name
