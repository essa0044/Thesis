"""The link to the Pixhawk, a process of its own between three partners:

    visual odometry (bridge) --positions--> [ link ] --USB cable--> PX4
    flight program           --commands---> [ MAVSDK's server, started and owned by the link ]
    flight program           --"I am alive", 20 per second--> [ link ]

    python -m neurodrone.px4_link --connect serial:///dev/ttyACM0:57600       (fly_mission.py starts it by itself)

1. Every position of the VIO goes on to PX4 at once (VISION_POSITION_ESTIMATE through MAVSDK). One USB cable is enough: no
   MAVROS, no second container, no serial adapter. PX4 is also told when the position jumped (reset counter).
2. Dead-man's switch. MAVSDK's server repeats the last velocity until it is told otherwise. If the flight program hangs or is
   gone, the link orders PX4 to land and goes on sending positions until the drone is on the ground. If PX4 does not answer,
   the link ends MAVSDK's server; then all commands stop and PX4 lands by itself (px4_params.py, profile failsafe).
3. If the link itself dies, PX4 gets no more positions and lands by itself."""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import math
import os
import subprocess
import sys
import time
from typing import Callable, Optional

from .bridge import LINK_PORT
from .vio_feed import VioWatch, pose_ned

BEAT_PORT, GRPC_PORT = 17703, 50051


def _mocap():
    for pkg in ("mavsdk_grpc", "mavsdk"):
        try:
            return importlib.import_module(pkg + ".mocap")
        except Exception:  # noqa: BLE001
            continue
    raise ImportError("MAVSDK-Python (gRPC) is missing: pip install 'mavsdk<4'")


class Link:
    def __init__(self, drone, kill_server: Callable[[], None], deadman_s: float = 0.5, land_timeout_s: float = 1.0, max_age_s: float = 0.5,
                 clock: Callable[[], float] = time.time, mono: Optional[Callable[[], float]] = None, log=None):
        self.drone, self.kill_server = drone, kill_server
        self.deadman_s, self.land_timeout_s, self.max_age_s = deadman_s, land_timeout_s, max_age_s
        self.clock, self.mono = clock, mono or (time.monotonic if clock is time.time else clock)
        self.log = log or (lambda text: print(f"[link] {text}", file=sys.stderr, flush=True))
        self._m = _mocap()
        self._watch = VioWatch(settle_s=0.0, clock=self.mono)
        self.sent, self.too_old = 0, 0
        self._beat: Optional[float] = None  # last sign of life while commanding (None: not commanding)
        self.landing: Optional[float] = None  # since when, because the flight program fell silent
        self.quit = False
        self.armed: Optional[bool] = None

    async def on_vio(self, raw: bytes) -> None:
        try:
            m = json.loads(raw)
            if m["k"] == "status":
                self._watch.status(int(m["vo"]) == 1)
                return
            if m["k"] != "pose":
                return
            taken = float(m["s"])
            (n, e, d), (r, p, y) = pose_ned(m["p"], m["q"])
        except (ValueError, KeyError, TypeError):
            return
        self._watch.pose(taken, (n, e, d))
        if self.clock() - taken > self.max_age_s:  # PX4 takes the time of arrival for the time it was measured
            self.too_old += 1
            return
        jumps = sum("jumped" in why for _t, why in self._watch.breaks)
        v = self._m.VisionPositionEstimate(int(round(taken * 1e6)), self._m.PositionBody(n, e, d), self._m.AngleBody(r, p, y),
                                           self._m.Covariance([math.nan] * 21), jumps % 256)
        await self.drone.mocap.set_vision_position_estimate(v)
        self.sent += 1

    def on_beat(self, raw: bytes) -> None:
        """k: a command was just sent (or the program is alive while PX4 flies by itself); p: silence on purpose; q: finished."""
        c = raw[-1:]
        if c == b"k":
            self._beat = self.mono()
        elif c in (b"p", b"q"):
            self._beat = None
            self.quit = self.quit or c == b"q"

    async def tick(self) -> None:
        if self.landing is not None or self._beat is None or self.mono() - self._beat <= self.deadman_s:
            return
        self.landing = self.mono()
        self.log(f"DEAD-MAN'S SWITCH: no sign of life from the flight program for {self.deadman_s:g} s - landing")
        try:
            await asyncio.wait_for(self.drone.action.land(), self.land_timeout_s)
        except Exception as e:  # noqa: BLE001  (refused, no answer, server gone)
            self.log(f"PX4 did not take the landing order ({type(e).__name__}): ending MAVSDK, PX4 lands by itself")
            self.kill_server()

    def done(self) -> bool:
        """On the ground, and nobody needs the link any more."""
        if self.armed:
            return False
        return self.quit or (self.landing is not None and self.mono() - self.landing > 15.0)


def server_command(port: int, connect: str):
    """MAVSDK's own server program, as its Python package starts it."""
    from .vehicle import _mavsdk
    pkg = importlib.import_module(_mavsdk()[0].__module__.split(".")[0])
    exe = os.path.join(os.path.dirname(pkg.__file__), "bin", "mavsdk_server" + (".exe" if sys.platform.startswith("win") else ""))
    return [exe, "-p", str(port), connect]


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, take):
        self.take = take

    def datagram_received(self, data, addr):
        self.take(data)


async def run(a) -> int:
    from .vehicle import _mavsdk
    System = _mavsdk()[0]
    out = open(a.log, "a") if a.log else subprocess.DEVNULL
    server = subprocess.Popen(server_command(a.grpc_port, a.connect), stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    loop = asyncio.get_running_loop()
    transports, tasks = [], []
    try:
        if hasattr(os, "sched_setaffinity") and (os.cpu_count() or 1) >= 6:
            os.sched_setaffinity(0, {0, 1, 2, 3})  # cores 4 and 5 belong to the VLM (nd_priority.sh)
        drone = System(mavsdk_server_address="localhost", port=a.grpc_port)
        await drone.connect()

        async def connected():
            async for s in drone.core.connection_state():
                if s.is_connected:
                    return
        await asyncio.wait_for(connected(), a.timeout)
        link = Link(drone, kill_server=server.kill, deadman_s=a.deadman)
        vio: asyncio.Queue = asyncio.Queue(maxsize=8)

        def take_vio(d):
            if vio.full():  # never let old positions queue up
                vio.get_nowait()
            vio.put_nowait(d)

        async def forward():
            while True:
                try:
                    await asyncio.wait_for(link.on_vio(await vio.get()), 0.5)
                except asyncio.TimeoutError:
                    link.log("PX4's link took more than 0.5 s for a position")

        async def armed():
            async for v in drone.telemetry.armed():
                link.armed = bool(v)
        for port, take in ((a.vio_port, take_vio), (a.beat_port, link.on_beat)):
            transports.append((await loop.create_datagram_endpoint(lambda t=take: _Udp(t), local_addr=("127.0.0.1", port)))[0])
        tasks = [asyncio.create_task(forward()), asyncio.create_task(armed())]
        print("READY", flush=True)
        last = (time.monotonic(), 0)
        while not link.done():
            await link.tick()
            if server.poll() is not None:
                link.log("MAVSDK's server has ended")
                break
            if time.monotonic() - last[0] > 10 and a.verbose:
                link.log(f"{(link.sent - last[1]) / (time.monotonic() - last[0]):.0f} positions/s to PX4, {link.too_old} too old so far")
                last = (time.monotonic(), link.sent)
            if any(t.done() for t in tasks):
                link.log("lost the connection to MAVSDK's server")
                break
            await asyncio.sleep(0.05)
        return 0
    finally:
        for t in tasks:
            t.cancel()
        for t in transports:
            t.close()
        server.kill()
        if a.log:
            out.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--connect", default="serial:///dev/ttyACM0:57600")
    ap.add_argument("--grpc-port", type=int, default=GRPC_PORT)
    ap.add_argument("--vio-port", type=int, default=LINK_PORT)
    ap.add_argument("--beat-port", type=int, default=BEAT_PORT)
    ap.add_argument("--deadman", type=float, default=0.5, help="s without a sign of life from the flight program before it lands")
    ap.add_argument("--timeout", type=float, default=30.0, help="s to wait for the Pixhawk")
    ap.add_argument("--log", default=None, help="file for MAVSDK's own messages")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    try:
        return asyncio.run(run(a))
    except asyncio.TimeoutError:
        print(f"[link] no Pixhawk at {a.connect} within {a.timeout:.0f} s", file=sys.stderr, flush=True)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
