"""The visual odometry (VIO) on the flight program's side: its positions as they come from the bridge, and the judgement
whether what was measured before still fits what is measured now.

Why it matters: the goal is a place in the VIO's coordinates. If the tracking was lost, the movement in the meantime is
missing for good; after a jump all coordinates are shifted. The goal then lies somewhere else, and the drone would fly
there with confidence. So every such event is counted as a "break", and the flight program throws the goal away."""
from __future__ import annotations

import json
import math
import socket
import threading
import time
from typing import Callable, List, Optional, Sequence, Tuple

from .bridge import FLIGHT_PORT
from .types import VehicleState


def pose_ned(p: Sequence[float], q: Sequence[float]) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """ROS axes (x forward, y left, z up; q = x, y, z, w) -> PX4's (north = forward at the start, east = right, down), and
    roll, pitch, yaw in rad (nose up and turning right are positive)."""
    x, y, z, w = q[0], -q[1], -q[2], q[3]
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return (float(p[0]), -float(p[1]), -float(p[2])), (roll, pitch, yaw)


class VioWatch:
    """Fed with every position and tracking status. ok(): use it; breaks: [(time, reason)], one entry per loss or jump.
    Times of arrival are monotonic (a correction of the system clock must not look like a loss, or hide one); the time a
    position was taken is only compared with the one before."""

    def __init__(self, gap_s: float = 0.5, jump_m: float = 0.3, vmax: float = 3.0, settle_s: float = 1.0,
                 clock: Callable[[], float] = time.monotonic):
        self.gap_s, self.jump_m, self.vmax, self.settle_s, self.clock = gap_s, jump_m, vmax, settle_s, clock
        self.breaks: List[Tuple[float, str]] = []
        self.tracking = True
        self._last: Optional[Tuple[float, float, Tuple[float, ...]]] = None  # (arrived, taken, position)
        self._good_since: Optional[float] = None
        self._gap_counted = False
        self._lock = threading.Lock()

    def _break(self, now: float, why: str) -> None:
        self.breaks.append((now, why))
        self._good_since = None

    def _look_for_gap(self, now: float) -> None:
        if self._last is not None and not self._gap_counted and now - self._last[0] > self.gap_s:
            self._gap_counted = True
            self._break(now, f"no position for more than {self.gap_s:g} s")

    def pose(self, taken: float, p: Sequence[float], now: Optional[float] = None) -> None:
        now = self.clock() if now is None else now
        with self._lock:
            self._look_for_gap(now)
            if self._last is not None and not self._gap_counted:
                step = math.dist(p, self._last[2])
                if step > self.jump_m + self.vmax * max(0.0, taken - self._last[1]):
                    self._break(now, f"position jumped by {step:.2f} m")
            self._last, self._gap_counted = (now, taken, tuple(p)), False
            if self._good_since is None and self.tracking:
                self._good_since = now

    def status(self, ok: bool, now: Optional[float] = None) -> None:
        now = self.clock() if now is None else now
        with self._lock:
            if self.tracking and not ok:
                self._break(now, "tracking lost")
                self._gap_counted = True  # that no positions come now, or that the next one is elsewhere, is the same loss
            self.tracking = bool(ok)

    def ok(self, now: Optional[float] = None) -> bool:
        now = self.clock() if now is None else now
        with self._lock:
            self._look_for_gap(now)
            return (self._last is not None and self.tracking and not self._gap_counted
                    and self._good_since is not None and now - self._good_since >= self.settle_s)

    def gone_s(self, now: Optional[float] = None) -> float:
        """Seconds since the last position (inf: none yet)."""
        now = self.clock() if now is None else now
        with self._lock:
            return float("inf") if self._last is None else now - self._last[0]


class VioFeed:
    """Receives the bridge's packets in a thread and feeds the watch and the VLM's gate (vio_gate.VioGate)."""

    def __init__(self, port: int = FLIGHT_PORT, watch: Optional[VioWatch] = None, gate=None, clock: Callable[[], float] = time.time):
        self.watch, self.gate, self.clock = watch or VioWatch(), gate, clock
        self.ned: Optional[Tuple[float, float, float]] = None
        self.rpy = (0.0, 0.0, 0.0)
        self.vel = (0.0, 0.0, 0.0)
        self.lag_s = float("inf")  # how old the last position was when it arrived
        self.track_ms: Optional[float] = None
        self.n = 0
        self._taken = None
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("127.0.0.1", port))
        self._sock.settimeout(0.5)
        self.port = self._sock.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="vio-feed", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop:
            try:
                raw = self._sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                self._take(json.loads(raw))
            except (ValueError, KeyError, TypeError):
                continue

    def _take(self, m: dict) -> None:
        now = self.clock()
        if m["k"] == "pose":
            taken = float(m["s"])
            ned, rpy = pose_ned(m["p"], m["q"])
            if self._taken is not None and 0 < taken - self._taken < 0.5:
                dt, a = taken - self._taken, 0.3
                self.vel = tuple((1 - a) * v + a * (x - x0) / dt for v, x, x0 in zip(self.vel, ned, self.ned))
            else:
                self.vel = (0.0, 0.0, 0.0)
            self.ned, self.rpy, self._taken, self.lag_s = ned, rpy, taken, now - taken
            self.n += 1
            self.watch.pose(taken, ned)
            if self.gate is not None:
                self.gate.pose()
        elif m["k"] == "status":
            ok = int(m["vo"]) == 1
            self.track_ms = m.get("ms")
            self.watch.status(ok)
            if self.gate is not None:
                self.gate.status(ok)

    def position(self) -> Optional[Tuple[float, float, float]]:
        return self.ned

    def close(self) -> None:
        self._stop = True
        self._thread.join(timeout=2)
        self._sock.close()


def state_from_vio(feed: VioFeed) -> Optional[VehicleState]:
    """The "drone's" state without a Pixhawk: camera and Jetson carried by hand (fly_mission.py carry --no-px4)."""
    if feed.ned is None:
        return None
    r, p, y = (math.degrees(a) for a in feed.rpy)
    n, e, d = feed.ned
    return VehicleState(armed=False, in_air=True, engaged=True, yaw_deg=y, roll_deg=r, pitch_deg=p, north_m=n, east_m=e, down_m=d,
                        alt_m=-d, dist_home_m=math.hypot(n, e), vn=feed.vel[0], ve=feed.vel[1], vd=feed.vel[2])
