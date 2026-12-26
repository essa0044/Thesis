"""Pictures from one process to another through a file in shared memory (/dev/shm), without copies over a socket.

On the drone the camera belongs to the visual odometry, inside NVIDIA's container; the flight program runs outside it.
Both see the same /dev/shm (the container is started with --ipc=host). The bridge in the container writes every picture
into a small ring of slots, the flight program takes the newest one, together with the time at which it was TAKEN.
Only numpy and the standard library: the container has no more.

    file = header (4096 bytes: fixed fields, then a JSON text with shape, dtype and the camera's calibration)
           + slots x (64 bytes: number at the start, number at the end, time of the picture; the pixels)
A slot whose two numbers differ is being written: it is never handed out."""
from __future__ import annotations

import json
import mmap
import os
import struct
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

MAGIC = b"NDFRAME1"
HEADER, SLOT_HEADER = 4096, 64
_LATEST = 64  # offset of the number of the newest complete picture


@dataclass
class SharedFrame:
    seq: int
    stamp: float  # when the picture was taken (system clock, s)
    data: np.ndarray


def _slot_bytes(shape, dtype) -> int:
    n = SLOT_HEADER + int(np.prod(shape)) * np.dtype(dtype).itemsize
    return (n + 4095) // 4096 * 4096


class FrameWriter:
    def __init__(self, path: str, shape, dtype, meta: Optional[dict] = None, slots: int = 4):
        self.path, self.shape, self.dtype, self.slots = path, tuple(int(s) for s in shape), np.dtype(dtype), int(slots)
        self.slot_bytes = _slot_bytes(self.shape, self.dtype)
        info = json.dumps(dict(shape=self.shape, dtype=self.dtype.str, slots=self.slots, slot_bytes=self.slot_bytes, meta=meta or {})).encode()
        if len(info) > HEADER - 256:
            raise ValueError("too much meta information for the header")
        # a new file each time, put in place in one step: a reader of an older one notices the change
        tmp = f"{path}.{os.getpid()}.new"
        with open(tmp, "wb") as f:
            f.write(MAGIC + struct.pack("<I", len(info)))
            f.seek(128)
            f.write(info)
            f.truncate(HEADER + self.slots * self.slot_bytes)
        self._f = open(tmp, "r+b")
        self._m = mmap.mmap(self._f.fileno(), 0)
        os.replace(tmp, path)
        self.seq = 0

    def _slot(self, seq: int) -> int:
        return HEADER + (seq % self.slots) * self.slot_bytes

    def _begin(self, seq: int) -> None:
        struct.pack_into("<Q", self._m, self._slot(seq), seq)

    def write(self, data: np.ndarray, stamp: float) -> int:
        if tuple(data.shape) != self.shape:
            raise ValueError(f"picture of size {tuple(data.shape)}, expected {self.shape}")
        seq = self.seq + 1
        o = self._slot(seq)
        self._begin(seq)
        np.frombuffer(self._m, self.dtype, int(np.prod(self.shape)), o + SLOT_HEADER).reshape(self.shape)[...] = data
        struct.pack_into("<Qdd", self._m, o + 8, seq, float(stamp), time.time())
        struct.pack_into("<Q", self._m, _LATEST, seq)
        self.seq = seq
        return seq

    def close(self) -> None:
        try:
            self._m.close()
        except BufferError:
            pass
        self._f.close()


class FrameReader:
    """latest() -> the newest complete picture, or None. The same picture is the same object until a new one arrives."""

    def __init__(self, path: str):
        self.path = path
        self._ino = None
        self._m = None
        self._cache: Optional[SharedFrame] = None
        self.meta: dict = {}

    def _open(self) -> bool:
        """(Re)open the file if there is a new one."""
        try:
            ino = os.stat(self.path).st_ino
        except OSError:
            return self._m is not None
        if ino == self._ino:
            return True
        try:
            with open(self.path, "rb") as f:
                m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            return self._m is not None
        if m[:8] != MAGIC:
            return self._m is not None
        n = struct.unpack_from("<I", m, 8)[0]
        info = json.loads(m[128:128 + n])
        self._m, self._ino, self._cache = m, ino, None
        self.shape, self.dtype = tuple(info["shape"]), np.dtype(info["dtype"])
        self.slots, self.slot_bytes, self.meta = info["slots"], info["slot_bytes"], info["meta"]
        return True

    def latest(self) -> Optional[SharedFrame]:
        if not self._open():
            return None
        for _ in range(4):
            seq = struct.unpack_from("<Q", self._m, _LATEST)[0]
            if seq == 0:
                return None
            if self._cache is not None and self._cache.seq == seq:
                return self._cache
            o = HEADER + (seq % self.slots) * self.slot_bytes
            stamp = struct.unpack_from("<d", self._m, o + 16)[0]
            data = np.frombuffer(self._m, self.dtype, int(np.prod(self.shape)), o + SLOT_HEADER).reshape(self.shape).copy()
            first, last = struct.unpack_from("<QQ", self._m, o)
            if first == last == seq:  # nobody touched it while it was copied
                self._cache = SharedFrame(int(seq), float(stamp), data)
                return self._cache
        return self._cache
