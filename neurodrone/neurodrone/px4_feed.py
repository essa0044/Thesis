"""The plan's way out when the visual odometry (VIO) is not good enough to fly on: an optical-flow sensor under the drone (Holybro H-Flow) gives the Pixhawk its speed over the floor, and
PX4's own position takes the VIO's place (fly_mission.py --position px4, settings: px4_params.py --profile flow).

Px4Feed looks like vio_feed.VioFeed to the flight program, so that the rules, the checks and the search stay the same: a pause, a jump, or PX4 saying that it no longer knows its place
counts as a loss, and the goal is thrown away. What is different: nothing compares two sources any more (there is only one), and the heading comes from the gyro alone. It drifts, by degrees
in a few minutes; so flights stay short, and the goal is always one that was seen in the same flight."""
from __future__ import annotations

import math
import time
from typing import Callable, Optional, Sequence, Tuple

import numpy as np

from . import mission as M
from .vio_feed import VioWatch


class Px4Feed:
    """take() is called for every position that PX4 sends (vehicle.Px4Vehicle.on_position)."""

    def __init__(self, watch: Optional[VioWatch] = None, cam_offset: Sequence[float] = (0.0, 0.0, 0.0), clock: Callable[[], float] = time.monotonic):
        self.watch, self.cam_offset, self.clock = watch or VioWatch(), tuple(cam_offset), clock
        self.ned: Optional[Tuple[float, float, float]] = None
        self.rpy, self.vel = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        self.n, self.lag_s, self.track_ms = 0, 0.0, None
        self._ok: Optional[bool] = None

    def take(self, s) -> None:
        """s: VehicleState. The VIO says where the camera is, PX4 where the drone's centre is: the camera's place is worked out, so that the rest of the program sees no difference."""
        camera = np.array([s.north_m, s.east_m, s.down_m]) + M.R_ned_from_frd(s.roll_deg, s.pitch_deg, s.yaw_deg) @ np.asarray(self.cam_offset, float)
        self.ned, self.rpy, self.vel = tuple(float(v) for v in camera), (math.radians(s.roll_deg), math.radians(s.pitch_deg), math.radians(s.yaw_deg)), (s.vn, s.ve, s.vd)
        self.n += 1
        now = self.clock()
        self.watch.pose(now, self.ned, now)

    def health(self, position_ok: bool) -> None:
        """PX4's own word on whether its position is good."""
        if position_ok != self._ok:
            self._ok = position_ok
            self.watch.status(position_ok)

    def position(self) -> Optional[Tuple[float, float, float]]:
        return self.ned

    def close(self) -> None:
        pass
