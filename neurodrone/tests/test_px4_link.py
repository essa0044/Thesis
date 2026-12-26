"""neurodrone/px4_link.py: the process between the visual odometry, the flight program (MAVSDK) and the Pixhawk's one USB cable."""
import asyncio
import json
import math
import os
import signal
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ["MAVLINK20"] = "1"
mv = pytest.importorskip("pymavlink.dialects.v20.common")
from neurodrone import px4_link as L  # noqa: E402
from neurodrone.vehicle import Px4Vehicle  # noqa: E402
from neurodrone.types import VelocityCmd  # noqa: E402


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


class Rig:
    """A link with a wire that remembers. px4 / mavsdk: what they would say."""

    def __init__(self, **kw):
        self.c, self.out, self.up = Clock(), [], []
        self.link = L.Link(self.out.append, self.up.append, sysid=1, clock=self.c, deadman_s=0.5, log=lambda t: None, **kw)
        self.px4, self.sdk = mv.MAVLink(None, srcSystem=1, srcComponent=1), mv.MAVLink(None, srcSystem=245, srcComponent=190)

    def sent(self, kind=None):
        got = mv.MAVLink(None).parse_buffer(b"".join(self.out)) or []
        return [m for m in got if kind is None or m.get_type() == kind]

    def pose(self, p, taken=None, q=(0, 0, 0, 1)):
        taken = self.c.t - 0.05 if taken is None else taken
        self.link.on_vio(json.dumps(dict(k="pose", s=taken, t=self.c.t, p=list(p), q=list(q))).encode())

    def px4_says(self, armed=True, mode=(6, 0)):
        self.link.from_px4(self.px4.heartbeat_encode(2, 12, (128 if armed else 0) | 1, mode[0] << 16 | mode[1] << 24, 4).pack(self.px4))

    def velocity(self, vx=0.5):
        self.link.from_mavsdk(self.sdk.set_position_target_local_ned_encode(0, 1, 1, 8, 0, 0, 0, 0, vx, 0, 0, 0, 0, 0, 0, 0).pack(self.sdk))

    def run(self, seconds, beat=None, step=0.05, velocity=False):
        t_end = self.c.t + seconds
        while self.c.t < t_end - 1e-9:
            self.c.t += step
            if beat:
                self.link.on_beat(beat)
            if velocity:
                self.velocity()
            self.link.tick()


# ---------------------------------------------------------------- the VIO's positions
def test_the_position_goes_to_px4_in_its_axes():
    r = Rig()
    r.pose((1.0, 2.0, 0.5), taken=999.95, q=(0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)))
    v, = r.sent("VISION_POSITION_ESTIMATE")
    assert (v.x, v.y, v.z) == (1.0, -2.0, -0.5) and v.yaw == pytest.approx(-math.pi / 2, abs=1e-6)
    assert v.usec == 999950000 and v.reset_counter == 0 and v.get_srcSystem() == 1


def test_px4_is_told_about_a_jump():
    """MAVROS never says so; PX4 then refuses the new positions for a second and believes them afterwards."""
    r = Rig()
    for k in range(5):
        r.c.t += 1 / 60
        r.pose((0.01 * k, 0, 0))
    for _ in range(2):
        r.c.t += 1 / 60
        r.pose((1.0, 0, 0))
    assert [v.reset_counter for v in r.sent("VISION_POSITION_ESTIMATE")] == [0, 0, 0, 0, 0, 1, 1]


def test_a_position_that_is_too_old_is_not_sent():
    r = Rig()
    r.pose((0, 0, 0), taken=r.c.t - 0.7)
    r.link.on_vio(b"no json")
    assert r.sent("VISION_POSITION_ESTIMATE") == [] and r.link.too_old == 1


# ---------------------------------------------------------------- what passes between MAVSDK and PX4
def test_px4s_words_reach_mavsdk_unchanged():
    r = Rig()
    r.px4_says()
    assert b"".join(r.up) == mv.MAVLink(None, srcSystem=1, srcComponent=1).heartbeat_encode(2, 12, 129, 6 << 16, 4).pack(mv.MAVLink(None, srcSystem=1, srcComponent=1))
    assert r.link.armed is True and r.link.mode == "OFFBOARD"


def test_no_piece_is_too_long_for_mavsdk():
    """Its server reads at most 2048 bytes of a datagram and drops the rest (3.17.4). When the link was held up for a moment, more than that waits in the cable."""
    r = Rig()
    words = bytes(range(256)) * 20
    r.link.from_px4(words)
    assert b"".join(r.up) == words and max(map(len, r.up)) <= 1400


def test_px4_must_not_take_mavsdk_for_the_ground_station():
    """MAVSDK introduces itself as a ground station, every second, whatever --compid says (3.17.4). PX4 would then believe that somebody
    is at the Kill button as long as the Jetson is connected: NAV_DLL_ACT would never land the drone."""
    r = Rig()
    for _ in range(5):
        r.link.from_mavsdk(r.sdk.heartbeat_encode(mv.MAV_TYPE_GCS, mv.MAV_AUTOPILOT_INVALID, 0, 0, 4).pack(r.sdk))
        r.run(1.0, beat=b"p")
    beats = r.sent("HEARTBEAT")
    assert 4 <= len(beats) <= 7 and all(b.type == mv.MAV_TYPE_ONBOARD_CONTROLLER for b in beats)  # its own instead
    r.link.from_mavsdk(r.sdk.command_long_encode(1, 1, 400, 0, 1, 0, 0, 0, 0, 0, 0).pack(r.sdk))
    assert r.sent("COMMAND_LONG")[-1].command == 400  # everything else passes


def test_setpoints_pass_only_while_the_program_commands():
    """MAVSDK repeats the last velocity for ever, also after a person has taken over."""
    r = Rig()
    r.velocity()
    assert r.sent("SET_POSITION_TARGET_LOCAL_NED") == []
    r.link.on_beat(b"k")
    r.velocity()
    assert len(r.sent("SET_POSITION_TARGET_LOCAL_NED")) == 1
    r.link.on_beat(b"p")
    r.velocity()
    assert len(r.sent("SET_POSITION_TARGET_LOCAL_NED")) == 1


# ---------------------------------------------------------------- the dead-man's switch
def test_the_drone_lands_when_the_flight_program_falls_silent():
    r = Rig()
    r.px4_says(mode=(6, 0))
    r.run(1.0, beat=b"k", velocity=True)
    n = len(r.sent("SET_POSITION_TARGET_LOCAL_NED"))
    assert n >= 19 and r.sent("COMMAND_LONG") == []
    r.run(0.4, velocity=True)
    assert r.sent("COMMAND_LONG") == []
    r.run(0.3, velocity=True)
    assert r.sent("COMMAND_LONG")[-1].command == 21 and r.link.landing is not None  # MAV_CMD_NAV_LAND
    n = len(r.sent("SET_POSITION_TARGET_LOCAL_NED"))
    r.run(2.0, velocity=True)
    assert len(r.sent("SET_POSITION_TARGET_LOCAL_NED")) == n and 3 <= len(r.sent("COMMAND_LONG")) <= 6  # until PX4 does it
    r.px4_says(mode=(4, 6))
    n = len(r.sent("COMMAND_LONG"))
    r.run(2.0)
    assert len(r.sent("COMMAND_LONG")) == n
    r.pose((0, 0, 0))
    assert len(r.sent("VISION_POSITION_ESTIMATE")) == 1  # the positions go on during the landing


def test_a_program_that_wakes_up_again_does_not_take_over():
    r = Rig()
    r.px4_says()
    r.run(1.0, beat=b"k")
    r.run(1.0)
    r.link.on_beat(b"k")
    r.velocity()
    r.link.from_mavsdk(r.sdk.command_long_encode(1, 1, 176, 0, 1, 6, 0, 0, 0, 0, 0).pack(r.sdk))  # "back to OFFBOARD"
    assert r.sent("SET_POSITION_TARGET_LOCAL_NED") == [] and all(m.command == 21 for m in r.sent("COMMAND_LONG"))


def test_silence_on_purpose_is_no_reason_to_land():
    r = Rig()
    r.run(5)  # the flight program has not commanded yet
    r.link.on_beat(b"k")
    r.link.on_beat(b"p")
    r.run(5)
    assert r.sent("COMMAND_LONG") == [] and r.link.landing is None


# ---------------------------------------------------------------- when it ends
def test_it_ends_only_on_the_ground():
    r = Rig()
    r.px4_says(armed=True)
    r.link.on_beat(b"q")
    assert not r.link.done()
    r.px4_says(armed=False)
    assert r.link.done()


def test_the_link_does_not_outlive_a_flight_program_that_never_flew():
    r = Rig()
    r.px4_says(armed=False, mode=(4, 3))
    r.run(20, beat=b"p", step=0.1)
    assert not r.link.done()
    r.run(20, step=0.1)
    assert r.link.done() and r.sent("COMMAND_LONG") == []


def test_a_person_flies_and_the_program_is_gone():
    """Somebody has taken over in QGroundControl; the program has ended. The positions go on until he has landed."""
    r = Rig()
    r.px4_says()
    r.link.on_beat(b"k")
    r.link.on_beat(b"p")
    r.run(60, step=0.1)
    assert not r.link.done() and r.sent("COMMAND_LONG") == []
    r.px4_says(armed=False)
    assert r.link.done()


# ---------------------------------------------------------------- the wires
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
def test_the_usb_cable():
    import pty

    async def go():
        master, slave = pty.openpty()
        got, lost = [], []
        w = L.open_wire("serial://" + os.ttyname(slave) + ":921600", got.append, lambda: lost.append(1))
        os.write(master, b"\x00\x0a\x0d\xff\x11\x13abc")  # nothing may be translated or swallowed
        await asyncio.sleep(0.1)
        assert b"".join(got) == b"\x00\x0a\x0d\xff\x11\x13abc"
        w.write(b"\n\r\x03\x04xyz")
        await asyncio.sleep(0.1)
        assert os.read(master, 100) == b"\n\r\x03\x04xyz"
        blob = bytes(range(256)) * 200  # more than the line takes at once: in order, complete
        w.write(blob)
        w.write(b"END")
        back = b""
        while not back.endswith(b"END") and len(back) < 60000:
            await asyncio.sleep(0.002)
            back += os.read(master, 65536)
        assert back == blob + b"END"
        assert w.backlog() == 0
        os.close(slave)
        os.close(master)  # the cable is pulled
        await asyncio.sleep(0.2)
        assert lost
        w.close()
    asyncio.run(go())


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
def test_mavsdk_ends_when_the_link_is_killed():
    code = ("import sys, time; sys.path.insert(0, %r); from neurodrone.px4_link import start_server; "
            "p = start_server(['sleep', '60'], None); print(p.pid, flush=True); time.sleep(60)" % os.path.join(HERE, ".."))
    link = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    pid = int(link.stdout.readline())
    os.kill(pid, 0)  # alive
    link.send_signal(signal.SIGKILL)
    link.wait()
    t0 = time.time()
    while time.time() - t0 < 3:
        state = open(f"/proc/{pid}/stat").read().split()[2] if os.path.exists(f"/proc/{pid}") else "gone"
        if state in ("gone", "Z"):
            break
        time.sleep(0.05)
    assert state in ("gone", "Z")


# ---------------------------------------------------------------- the flight program's side
class FakeSystem:
    def __init__(self):
        self.offboard, self.action, self.calls = self, self, []

    async def set_velocity_body(self, x):
        self.calls.append("velocity")

    async def start(self):
        self.calls.append("start")

    async def land(self):
        self.calls.append("land")


def test_signs_of_life_follow_the_control_loop_in_offboard():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.setblocking(False)
    v = Px4Vehicle(link_beat_port=s.getsockname()[1])
    v._sys, v._Vel, v._OffErr = FakeSystem(), (lambda *a: a), RuntimeError

    def beats():
        out = b""
        while True:
            try:
                out += s.recv(10)
            except BlockingIOError:
                return out

    async def go():
        v._start_beats()
        await asyncio.sleep(0.25)
        ground = beats()
        v._phase = "auto"  # take-off: PX4 flies by itself, the program only has to be alive
        await v.get_state()
        await asyncio.sleep(0.35)
        auto = beats()
        await v.start_offboard()
        assert v._sys.calls[-1] == "start" and v._sys.calls.count("velocity") >= 5  # PX4 wants to see setpoints first
        await v.send_velocity(VelocityCmd())
        assert b"p" not in beats()
        await asyncio.sleep(0.35)  # the control loop hangs although the program is alive
        hung = beats()
        await v.land()
        await v.get_state()
        await asyncio.sleep(0.35)
        landing = beats()
        v._stop_beats()
        return ground, auto, hung, landing
    ground, auto, hung, landing = asyncio.run(go())
    assert set(ground) == {ord("p")} and auto.count(b"k") >= 2 and hung == b"" and landing.count(b"k") >= 2


def test_alive_means_that_the_program_goes_on_not_that_its_clock_ticks():
    """A call to MAVSDK that never comes back stops the program, but not the task that says "alive". The drone would climb and hold for ever, and Ctrl+C would do nothing."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.setblocking(False)
    v = Px4Vehicle(link_beat_port=s.getsockname()[1])
    v.ASKED_S = 0.3

    async def go():
        v._start_beats()
        v._phase = "auto"
        await v.get_state()  # the control loop's last look
        await asyncio.sleep(0.6)
        n = 0
        while True:
            try:
                n += len(s.recv(10))
            except BlockingIOError:
                break
        await asyncio.sleep(0.3)
        try:
            late = s.recv(10)
        except BlockingIOError:
            late = b""
        v._stop_beats()
        return n, late
    n, late = asyncio.run(go())
    assert n >= 2 and late == b""


def test_the_pixhawks_port_is_found():
    """Restarted while a program still held the old port, the Pixhawk comes back as /dev/ttyACM1."""
    assert L.usb_url(["/dev/ttyACM0"]) == "serial:///dev/ttyACM0:57600"
    assert L.usb_url(["/dev/ttyACM1"]) == "serial:///dev/ttyACM1:57600"
    assert L.usb_url(["/dev/ttyACM1", "/dev/ttyACM0"]) == L.usb_url([]) == "serial:///dev/ttyACM0:57600"


def test_a_dead_link_is_told_once_and_in_one_line(capsys):
    """Every telemetry stream ends with it, each with four lines of gRPC: the person needs one."""
    class Err(Exception):
        def code(self):
            return "StatusCode.UNAVAILABLE"

    async def stream():
        raise Err("a\nb\nc")
        yield  # noqa: unreachable, makes it a stream

    async def go():
        v = Px4Vehicle()
        await v._pump(stream, print)
        await v._pump(stream, print)
    asyncio.run(go())
    out = capsys.readouterr()
    lines = [x for x in (out.out + out.err).splitlines() if x]
    assert len(lines) == 1 and "no more data from PX4" in lines[0] and "UNAVAILABLE" in lines[0]
