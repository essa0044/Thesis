"""From the visual odometry's container to the flight program: the part without ROS (tested on any computer).

The node jetson/vio/nd_bridge.py runs inside the Isaac ROS container and only passes ROS 2 messages on to BridgeCore:
  pictures   -> shared memory (/dev/shm/nd_color, /dev/shm/nd_depth), each with the time it was TAKEN
  positions  -> one small UDP packet each to the flight program and to the link to PX4 (this computer only), at once
Only numpy and the standard library. The pictures are taken out of the raw message bytes: building ROS's Python message
for a 2.8 MB colour picture first would cost another copy."""
from __future__ import annotations

import collections
import json
import math
import os
import socket
import struct
import time
from typing import Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from .shmframes import FrameWriter

SHM_DIR = "/dev/shm"
LINK_PORT, FLIGHT_PORT = 17701, 17702  # who listens for the positions: neurodrone/px4_link.py, the flight program
FORMATS = {"rgb8": (np.uint8, 3), "bgr8": (np.uint8, 3), "mono8": (np.uint8, 1), "16UC1": (np.uint16, 1), "mono16": (np.uint16, 1)}


def parse_image(raw: bytes) -> Tuple[float, str, np.ndarray]:
    """The bytes of a sensor_msgs/Image as ROS 2 sends it (CDR, little-endian) -> (time taken, encoding, pixels)."""
    if raw[1] != 1:
        raise ValueError("not a little-endian ROS 2 message")
    b = memoryview(raw)[4:]  # alignment counts from here
    o = 0

    def u32():
        nonlocal o
        o = (o + 3) // 4 * 4
        v = struct.unpack_from("<I", b, o)[0]
        o += 4
        return v

    def text():
        nonlocal o
        n = u32()
        s = bytes(b[o:o + n]).rstrip(b"\x00").decode()
        o += n
        return s
    sec, nsec = u32(), u32()
    text()  # frame name
    h, w = u32(), u32()
    enc = text()
    o += 1  # is_bigendian
    step, n = u32(), u32()
    if enc not in FORMATS:
        raise ValueError(f"picture format {enc} is not supported ({', '.join(FORMATS)})")
    dtype, ch = FORMATS[enc]
    a = np.frombuffer(b, np.uint8, n, o).reshape(h, step)[:, :w * ch * np.dtype(dtype).itemsize]
    a = np.ascontiguousarray(a).view(dtype).reshape((h, w, ch) if ch > 1 else (h, w))
    return sec + 1e-9 * nsec, enc, a


def quat_mul(a, b):
    """Two quaternions (x, y, z, w): first b, then a."""
    (ax, ay, az, aw), (bx, by, bz, bw) = a, b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def quat_turn(q, v):
    """v turned by q."""
    x, y, z, _ = quat_mul(quat_mul(q, (*v, 0.0)), (-q[0], -q[1], -q[2], q[3]))
    return x, y, z


class Anchor:
    """For a VIO that begins again at zero after a loss of its tracking (scripts/vio_frame_test.py says whether ours does). Its new coordinates are then laid onto the old ones: the
    flight goes on where it was, instead of landing because PX4's heading and the VIO's do not fit any more (neurodrone/flight.py, Rules).

    Only when it really begins again: the new pose is near zero, and that is not where it was before. A VIO that goes on where it was is left alone. What the drone did during the
    loss nobody has seen: it is taken to have gone on as before for CARRY_S, the time until the flight program stops it (VioWatch.gap_s = 0.5 s) and it obeys. Without that a loss
    in the middle of a turn left the heading 15 degrees wrong, and the drone landed after all (PX4's simulator). The goal is thrown away in any case. Off unless ND_REANCHOR=1 is
    set where the VIO is started; tried in PX4's own simulator, 27 Dec 2026 (results/sim_flight_program/README.md)."""
    GAP_S, ZERO_M, ZERO_DEG, MOVED_M, MOVED_DEG, CARRY_S, RATE_S = 0.5, 0.5, 15.0, 0.3, 10.0, 0.7, 0.2

    def __init__(self):
        self.q, self.t = (0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0)  # old pose = q * new pose + t
        self.last = None  # (taken, p, q) as handed on while the tracking was good
        self.recent = collections.deque()  # the same of the last RATE_S, for its speed and its turn
        self.ok, self.lost, self.times = True, False, 0

    def status(self, ok: bool) -> None:
        self.ok, self.lost = ok, self.lost or not ok

    @staticmethod
    def _angle_deg(q) -> float:
        return math.degrees(2 * math.atan2(math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2), abs(q[3])))

    def _begun_again(self, p, q) -> bool:
        if math.hypot(*p) > self.ZERO_M or self._angle_deg(q) > self.ZERO_DEG:
            return False
        here = tuple(a + b for a, b in zip(quat_turn(self.q, p), self.t))
        _, p0, q0 = self.last
        between = quat_mul(quat_mul(self.q, q), (-q0[0], -q0[1], -q0[2], q0[3]))
        return math.dist(here, p0) > self.MOVED_M or self._angle_deg(between) > self.MOVED_DEG

    def _carried_on(self, taken: float):
        """Where it was at the loss, and so much further as it goes before it stands."""
        t0, p0, q0 = self.last
        ta, pa, qa = self.recent[0]
        if t0 - ta < 0.05:
            return p0, q0
        dt, k = max(0.0, min(taken - t0, self.CARRY_S)), 1.0 / (t0 - ta)
        d = quat_mul(q0, (-qa[0], -qa[1], -qa[2], qa[3]))
        half = 0.5 * 2 * math.atan2(d[2], d[3]) * k * dt  # only the turn about the vertical
        return tuple(b + (b - a) * k * dt for a, b in zip(pa, p0)), quat_mul((0.0, 0.0, math.sin(half), math.cos(half)), q0)

    def pose(self, taken: float, p, q):
        """The VIO's pose -> the pose to hand on."""
        if self.last is not None and self.ok and (self.lost or taken - self.last[0] > self.GAP_S) and self._begun_again(p, q):
            p0, q0 = self._carried_on(taken)
            self.recent.clear()
            self.q = quat_mul(q0, (-q[0], -q[1], -q[2], q[3]))
            self.t = tuple(a - b for a, b in zip(p0, quat_turn(self.q, p)))
            self.times += 1
        if self.times:
            p, q = tuple(a + b for a, b in zip(quat_turn(self.q, p), self.t)), quat_mul(self.q, q)
        if self.ok:
            if self.lost or self.last is not None and taken - self.last[0] > self.GAP_S:
                self.recent.clear()
            self.last, self.lost = (taken, p, q), False
            self.recent.append(self.last)
            while taken - self.recent[0][0] > self.RATE_S:
                self.recent.popleft()
        return p, q


class BridgeCore:
    def __init__(self, shm_dir: Optional[str] = SHM_DIR, ports: Sequence[int] = (LINK_PORT, FLIGHT_PORT), depth_every: int = 1,
                 clock: Callable[[], float] = time.time, reanchor: Optional[bool] = None):
        """reanchor: see Anchor; default: ND_REANCHOR=1 in the environment."""
        self.anchor = Anchor() if (os.environ.get("ND_REANCHOR") == "1" if reanchor is None else reanchor) else None
        self.shm_dir, self.ports, self.clock = shm_dir, list(ports), clock
        self.every = dict(color=1, depth=max(1, int(depth_every)))
        self.info: Dict[str, dict] = {}
        self.writers: Dict[str, FrameWriter] = {}
        self.counts = dict(color=0, depth=0, pose=0, status=0)
        self.written = dict(color=0, depth=0)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def on_info(self, name: str, width: int, height: int, fx: float, ppx: float, ppy: float) -> None:
        """The camera's calibration (sensor_msgs/CameraInfo: K[0], K[2], K[5]). Pictures are handed on only with it."""
        self.info[name] = dict(width=int(width), height=int(height), fx=float(fx), ppx=float(ppx), ppy=float(ppy))

    def on_image(self, name: str, raw: bytes) -> None:
        self.counts[name] += 1
        if name not in self.info or (self.counts[name] - 1) % self.every[name]:
            return
        stamp, enc, a = parse_image(raw)
        if enc == "bgr8":
            a = a[..., ::-1]
        w = self.writers.get(name)
        if w is None or w.shape != a.shape:
            w = self.writers[name] = FrameWriter(os.path.join(self.shm_dir, f"nd_{name}"), a.shape, a.dtype, meta=dict(self.info[name], encoding=enc))
        w.write(a, stamp)
        self.written[name] += 1

    def _send(self, **kw) -> None:
        d = json.dumps(kw).encode()
        for p in self.ports:
            try:
                self._sock.sendto(d, ("127.0.0.1", p))
            except OSError:
                pass  # nobody listens

    def on_pose(self, stamp: float, p: Sequence[float], q: Sequence[float]) -> None:
        """stamp: when the picture behind this position was taken; p, q: position and orientation (x, y, z, w), ROS axes."""
        self.counts["pose"] += 1
        if self.anchor is not None:
            p, q = self.anchor.pose(stamp, p, q)
        self._send(k="pose", s=stamp, t=self.clock(), p=[float(v) for v in p], q=[float(v) for v in q])

    def on_status(self, vo: int, track_s: float) -> None:
        self.counts["status"] += 1
        if self.anchor is not None:
            self.anchor.status(int(vo) == 1)
        self._send(k="status", t=self.clock(), vo=int(vo), ms=round(1e3 * float(track_s), 2))
