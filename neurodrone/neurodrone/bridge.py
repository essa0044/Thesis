"""From the visual odometry's container to the flight program: the part without ROS (tested on any computer).

The node jetson/vio/nd_bridge.py runs inside the Isaac ROS container and only passes ROS 2 messages on to BridgeCore:
  pictures   -> shared memory (/dev/shm/nd_color, /dev/shm/nd_depth), each with the time it was TAKEN
  positions  -> one small UDP packet each to the flight program and to the link to PX4 (this computer only), at once
Only numpy and the standard library. The pictures are taken out of the raw message bytes: building ROS's Python message
for a 2.8 MB colour picture first would cost another copy."""
from __future__ import annotations

import json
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


class BridgeCore:
    def __init__(self, shm_dir: Optional[str] = SHM_DIR, ports: Sequence[int] = (LINK_PORT, FLIGHT_PORT), depth_every: int = 1,
                 clock: Callable[[], float] = time.time):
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
        self._send(k="pose", s=stamp, t=self.clock(), p=[float(v) for v in p], q=[float(v) for v in q])

    def on_status(self, vo: int, track_s: float) -> None:
        self.counts["status"] += 1
        self._send(k="status", t=self.clock(), vo=int(vo), ms=round(1e3 * float(track_s), 2))
