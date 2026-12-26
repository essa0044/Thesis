"""The link to the Pixhawk: one small process that owns the one USB cable, between three partners:

    visual odometry (bridge)  --positions------------> [ link ] <==USB cable==> PX4
    flight program --> MAVSDK's server --commands----> [ link ]
    flight program            --"I am alive"---------> [ link ]

    python -m neurodrone.px4_link --connect serial:///dev/ttyACM0:57600       (fly_mission.py starts it by itself)

1. Every position of the VIO goes to PX4 at once (MAVLink VISION_POSITION_ESTIMATE): no MAVROS, no second container, no serial
   adapter. PX4 is also told when the position was lost or jumped (reset counter), which MAVROS never does.
2. Dead-man's switch. MAVSDK's server repeats the last velocity until it is told otherwise, also when the flight program hangs or is
   gone. The link passes velocities on only while the program shows, several times per second, that it is commanding. After 0.5 s
   of silence it orders PX4 to land and lets nothing of MAVSDK through any more; the positions go on until the drone is down.
3. MAVSDK introduces itself to PX4 as a ground station. PX4 would then think that somebody is at the Kill button as long as the
   Jetson is connected, and would not land any more when the real ground station is out of reach (NAV_DLL_ACT). The link keeps
   these messages back and introduces the Jetson as the computer on board instead.
4. If the link itself dies, PX4 gets no positions and no commands and lands by itself (px4_params.py, profile failsafe).

All of it was tried in PX4 v1.17.0's own simulator: results/sim_flight_program."""
from __future__ import annotations

import argparse
import asyncio
import glob
import importlib
import json
import os
import socket
import subprocess
import sys
import time
from typing import Callable, Optional
from urllib.parse import urlsplit

from . import mavlink_mini as mm
from .bridge import LINK_PORT
from .vio_feed import VioWatch, pose_ned

BEAT_PORT, GRPC_PORT, MAV_PORT = 17703, 50051, 17704
ONBOARD_COMPUTER = 191  # MAVLink's component number for the computer on board


class Link:
    """What passes, and what does not. No input or output of its own: write_px4 and write_mavsdk do that."""

    def __init__(self, write_px4: Callable[[bytes], object], write_mavsdk: Callable[[bytes], object], deadman_s: float = 0.5, max_age_s: float = 0.5,
                 sysid: int = 1, clock: Callable[[], float] = time.time, mono: Optional[Callable[[], float]] = None, log=None):
        self.write_px4, self.write_mavsdk = write_px4, write_mavsdk
        self.deadman_s, self.max_age_s, self.sysid = deadman_s, max_age_s, sysid
        self.clock, self.mono = clock, mono or (time.monotonic if clock is time.time else clock)
        self.log = log or (lambda text: print(f"[link] {text}", file=sys.stderr, flush=True))
        self._talk = mm.Talker(sysid, ONBOARD_COMPUTER)
        self._from_px4, self._from_sdk = mm.Framer(), mm.Framer()
        self._watch = VioWatch(settle_s=0.0, clock=self.mono)
        self.sent, self.too_old = 0, 0
        self._beat: Optional[float] = None  # last sign of life while commanding (None: not commanding)
        self._any = self.mono()  # last word from the flight program at all
        self._t_hb = self._t_land = -1e9
        self.landing: Optional[float] = None  # since when, because the flight program fell silent
        self.quit = False
        self.armed: Optional[bool] = None
        self.mode = ""
        self.px4_seen: Optional[float] = None

    # ---- positions
    def on_vio(self, raw: bytes) -> None:
        try:
            m = json.loads(raw)
            if m["k"] == "status":
                self._watch.status(int(m["vo"]) == 1)
                return
            if m["k"] != "pose":
                return
            taken = float(m["s"])
            p, rpy = pose_ned(m["p"], m["q"])
        except (ValueError, KeyError, TypeError):
            return
        self._watch.pose(taken, p)
        if self.clock() - taken > self.max_age_s:  # PX4 takes the time of arrival for the time it was measured
            self.too_old += 1
            return
        self.write_px4(self._talk.vision(int(round(taken * 1e6)), p, rpy, len(self._watch.breaks)))
        self.sent += 1

    # ---- PX4 <-> MAVSDK
    def from_px4(self, data: bytes) -> None:
        for i in range(0, len(data), 1400):  # MAVSDK reads 2048 bytes of a datagram and drops the rest
            self.write_mavsdk(data[i:i + 1400])
        for f in self._from_px4.feed(data):
            if f.msgid == mm.HEARTBEAT and f.compid == 1:
                h = mm.heartbeat_fields(f)
                armed, mode = bool(h["base_mode"] & 128), mm.px4_mode(h["custom_mode"])
                self.px4_seen = self.mono()
                if (armed, mode) != (self.armed, self.mode):
                    self.log(f"PX4: {mode}, {'ARMED' if armed else 'disarmed'}")
                self.armed, self.mode = armed, mode

    def from_mavsdk(self, data: bytes) -> None:
        for f in self._from_sdk.feed(data):
            if f.msgid == mm.HEARTBEAT and mm.heartbeat_fields(f)["type"] == mm.TYPE_GCS:
                continue
            if self.landing is not None or (f.msgid in mm.SETPOINTS and self._beat is None):
                continue
            self.write_px4(f.raw)

    # ---- the flight program
    def on_beat(self, raw: bytes) -> None:
        """k: a command was just sent (or the program is alive while PX4 flies by itself); p: silence on purpose; q: finished."""
        c = raw[-1:]
        self._any = self.mono()
        if c == b"k":
            self._beat = self.mono()
        elif c in (b"p", b"q"):
            self._beat = None
            self.quit = self.quit or c == b"q"

    def tick(self) -> None:
        now = self.mono()
        if now - self._t_hb >= 1.0:  # PX4 also opens its USB port only after it has heard one of these
            self._t_hb = now
            self.write_px4(self._talk.heartbeat())
        if self.landing is None and self._beat is not None and now - self._beat > self.deadman_s:
            self.landing = now
            self.log(f"DEAD-MAN'S SWITCH: no sign of life from the flight program for {self.deadman_s:g} s - landing")
        if self.landing is not None and self.mode != "LAND" and self.armed is not False and now - self._t_land >= 0.5:
            self._t_land = now
            self.write_px4(self._talk.command(mm.CMD_LAND, self.sysid, 1))

    def done(self) -> bool:
        """On the ground, and nobody needs the link any more."""
        return not self.armed and (self.quit or self.mono() - self._any > 15.0)


# ----------------------------------------------------------------------------- the wires
class SerialWire:
    """USB or serial port, raw bytes. What the line does not take at once waits in order."""

    def __init__(self, path: str, baud: int, on_data, on_lost):
        import termios
        import tty
        self.loop, self.on_data, self.on_lost = asyncio.get_running_loop(), on_data, on_lost
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        at = termios.tcgetattr(self.fd)
        at[2] = (at[2] | termios.CLOCAL | termios.CREAD) & ~termios.HUPCL & ~getattr(termios, "CRTSCTS", 0)
        speed = getattr(termios, f"B{baud}", None)  # without meaning on USB
        if speed is not None:
            at[4] = at[5] = speed
        termios.tcsetattr(self.fd, termios.TCSANOW, at)
        self._wait = bytearray()
        self.loop.add_reader(self.fd, self._read)

    def _gone(self) -> None:
        self.close()
        self.on_lost()

    def _read(self) -> None:
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if data:
            self.on_data(data)
        else:
            self._gone()

    def backlog(self) -> int:
        return len(self._wait)

    def write(self, data: bytes) -> None:
        if self.fd < 0:
            return
        busy = bool(self._wait)
        self._wait += data
        if not busy:
            self._flush()
            if self._wait and self.fd >= 0:
                self.loop.add_writer(self.fd, self._flush)

    def _flush(self) -> None:
        try:
            n = os.write(self.fd, self._wait[:4096])
        except BlockingIOError:
            n = 0
        except OSError:
            self._gone()
            return
        del self._wait[:n]
        if not self._wait:
            self.loop.remove_writer(self.fd)

    def close(self) -> None:
        if self.fd >= 0:
            self.loop.remove_reader(self.fd)
            self.loop.remove_writer(self.fd)
            os.close(self.fd)
            self.fd = -1
            self._wait.clear()


class UdpWire:
    """PX4's simulator: it sends first, we answer to where it came from."""

    def __init__(self, host: str, port: int, on_data):
        self.loop, self.on_data, self.peer = asyncio.get_running_loop(), on_data, None
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.setblocking(False)
        self.s.bind((host, port))
        self.loop.add_reader(self.s.fileno(), self._read)

    def _read(self) -> None:
        try:
            while True:
                data, self.peer = self.s.recvfrom(65536)
                self.on_data(data)
        except (BlockingIOError, ConnectionError):
            pass

    def backlog(self) -> int:
        return 0

    def write(self, data: bytes) -> None:
        if self.peer is not None:
            try:
                self.s.sendto(data, self.peer)
            except OSError:
                pass

    def close(self) -> None:
        self.loop.remove_reader(self.s.fileno())
        self.s.close()


def usb_url(ports=None) -> str:
    """The Pixhawk's USB port. Restarted while a program still held the old port, it comes back as /dev/ttyACM1 instead of 0."""
    ports = sorted(glob.glob("/dev/ttyACM*") if ports is None else ports)
    return f"serial://{ports[0] if ports else '/dev/ttyACM0'}:57600"


def open_wire(url: str, on_data, on_lost):
    """serial:///dev/ttyACM0:57600 (USB) or udpin://0.0.0.0:14540 (simulator), as MAVSDK writes them."""
    if url.startswith("serial://"):
        path, _, baud = url[len("serial://"):].rpartition(":")
        return SerialWire(path, int(baud), on_data, on_lost)
    u = urlsplit(url)
    if u.scheme not in ("udpin", "udp"):
        raise ValueError(f"{url}: serial:///dev/ttyACM0:57600 or udpin://0.0.0.0:14540")
    return UdpWire(u.hostname or "0.0.0.0", u.port, on_data)


# ----------------------------------------------------------------------------- MAVSDK's server
def server_command(port: int, connect: str):
    from .vehicle import _mavsdk
    pkg = importlib.import_module(_mavsdk()[0].__module__.split(".")[0])
    exe = os.path.join(os.path.dirname(pkg.__file__), "bin", "mavsdk_server" + (".exe" if sys.platform.startswith("win") else ""))
    return [exe, "-p", str(port), connect]


def _die_with_parent() -> None:
    import ctypes
    ctypes.CDLL(None).prctl(1, 9)  # PR_SET_PDEATHSIG, SIGKILL


def start_server(cmd, log: Optional[str]) -> subprocess.Popen:
    """The system ends the server together with the link, however the link ends."""
    out = open(log, "a") if log else subprocess.DEVNULL
    try:
        return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None)
    finally:
        if log:
            out.close()


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, take):
        self.take = take

    def datagram_received(self, data, addr):
        self.take(data)


async def run(a) -> int:
    t0 = time.monotonic()
    logfile = open(a.log, "a", buffering=1) if a.log else None

    def log(text):
        line = f"[link] {text}"
        try:
            print(line, file=sys.stderr, flush=True)
        except OSError:
            pass  # the terminal is gone
        if logfile:
            logfile.write(f"{time.time():.3f} {line}\n")
    if hasattr(os, "sched_setaffinity") and (os.cpu_count() or 1) >= 6:
        os.sched_setaffinity(0, {0, 1, 2, 3})  # cores 4 and 5 belong to the VLM (nd_priority.sh)
    loop = asyncio.get_running_loop()
    lost, wire, server, transports = asyncio.Event(), None, None, []
    try:
        to_sdk, _ = await loop.create_datagram_endpoint(lambda: _Udp(lambda d: link.from_mavsdk(d)), remote_addr=("127.0.0.1", a.mav_port))
        transports.append(to_sdk)
        link = Link(lambda d: wire.write(d), to_sdk.sendto, deadman_s=a.deadman, sysid=a.sysid, log=log)
        wire = open_wire(a.connect, link.from_px4, lost.set)
        for port, take in ((a.vio_port, link.on_vio), (a.beat_port, link.on_beat)):
            transports.append((await loop.create_datagram_endpoint(lambda t=take: _Udp(t), local_addr=("127.0.0.1", port)))[0])
        server = start_server(server_command(a.grpc_port, f"udpin://127.0.0.1:{a.mav_port}"), a.log and a.log + ".mavsdk")
        ready, t_rate, n_rate = False, time.monotonic(), 0
        while not link.done():
            link.tick()
            now = time.monotonic()
            if lost.is_set():
                log("the cable to the Pixhawk is gone")
                return 3
            if not ready:
                link._any = now  # the flight program connects only after READY
                if link.px4_seen is not None and now - t0 > 1.0:
                    ready = True
                    print("READY", flush=True)
                elif now - t0 > a.timeout:
                    log(f"no Pixhawk at {a.connect} within {a.timeout:.0f} s")
                    return 2
            if server.poll() is not None and link.landing is None and not link.quit:
                log("MAVSDK's server has ended")
                link.landing = now  # no commands can come any more
            if now - t_rate >= 10:
                if a.verbose or link.armed:
                    log(f"{(link.sent - n_rate) / (now - t_rate):.0f} positions/s to PX4, {link.too_old} too old so far, {wire.backlog()} bytes waiting")
                t_rate, n_rate = now, link.sent
            await asyncio.sleep(0.05)
        return 0
    finally:
        for t in transports:
            t.close()
        if wire is not None:
            wire.close()
        if server is not None:
            server.kill()
        log("ended")
        if logfile:
            logfile.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--connect", default=usb_url())
    ap.add_argument("--grpc-port", type=int, default=GRPC_PORT)
    ap.add_argument("--mav-port", type=int, default=MAV_PORT, help="between the link and MAVSDK's server")
    ap.add_argument("--vio-port", type=int, default=LINK_PORT)
    ap.add_argument("--beat-port", type=int, default=BEAT_PORT)
    ap.add_argument("--deadman", type=float, default=0.5, help="s without a sign of life from the flight program before it lands")
    ap.add_argument("--sysid", type=int, default=1, help="PX4's MAV_SYS_ID")
    ap.add_argument("--timeout", type=float, default=30.0, help="s to wait for the Pixhawk")
    ap.add_argument("--log", default=None, help="file for the link's messages (MAVSDK's go to <file>.mavsdk)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    try:
        return asyncio.run(run(a))
    except KeyboardInterrupt:
        return 0
    except OSError as e:
        print(f"[link] {a.connect}: {e}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
