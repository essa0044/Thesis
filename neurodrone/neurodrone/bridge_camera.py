"""The D435i's colour and depth pictures in the flight program, taken from the visual odometry's container (see bridge.py).

Same interface as gz_camera.GzCameras and realsense.RealSenseCameras: rgb() / depth() -> (newest picture, age in s).
The age counts from when the picture was TAKEN. On 15 Nov the simulator delivered fresh-looking depth pictures that were
1.7 s old, the guard trusted them, and the drone passed a pole at 0.04 m."""
from __future__ import annotations

import os
import time
from typing import Callable, Optional, Tuple

import numpy as np

from .bridge import SHM_DIR
from .mission import Pinhole
from .shmframes import FrameReader


class BridgeCameras:
    def __init__(self, shm_dir: str = SHM_DIR, clock: Callable[[], float] = time.time):
        self.clock = clock
        self._color, self._depth = FrameReader(os.path.join(shm_dir, "nd_color")), FrameReader(os.path.join(shm_dir, "nd_depth"))
        self._metres = (None, None)  # (shared picture it was made from, array in metres)
        self.cam: Optional[Pinhole] = None  # colour camera
        self.depth_cam: Optional[Pinhole] = None  # depth camera, its own pixels (87 deg wide)

    @staticmethod
    def _pinhole(m: dict) -> Pinhole:
        return Pinhole.from_intrinsics(m["width"], m["height"], m["fx"], m["ppx"], m["ppy"])

    def _age(self, stamp: float) -> float:
        """A picture from the future: the computer's clock was set back, and nobody knows how old it is."""
        age = self.clock() - stamp
        return max(0.0, age) if age > -0.5 else float("inf")

    def rgb(self) -> Tuple[Optional[np.ndarray], float]:
        f = self._color.latest()
        if f is None:
            return None, float("inf")
        self.cam = self._pinhole(self._color.meta)
        return f.data, self._age(f.stamp)

    def depth(self) -> Tuple[Optional[np.ndarray], float]:
        f = self._depth.latest()
        if f is None:
            return None, float("inf")
        self.depth_cam = self._pinhole(self._depth.meta)
        if self._metres[0] is not f:
            d = f.data.astype(np.float32) * 0.001
            d[f.data == 0] = np.nan  # not measured
            self._metres = (f, d)
        return self._metres[1], self._age(f.stamp)

    def wait(self, timeout_s: float = 20.0) -> None:
        t0 = time.monotonic()
        while True:
            missing = [n for n, a in (("colour", self.rgb()[0]), ("depth", self.depth()[0])) if a is None]
            if not missing:
                return
            if time.monotonic() - t0 > timeout_s:
                raise TimeoutError(f"no {' and '.join(missing)} pictures from the VIO's container. In the container: bash /ssd/Thesis/jetson/vio/nd_vslam.sh full")
            time.sleep(0.05)
