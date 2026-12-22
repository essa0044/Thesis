"""The visual odometry (VIO) goes first, the VLM takes what is left (design rule, 22 Dec 2026).

The VIO tells PX4 how the drone moves; without it the drone cannot hold still. The VLM only says where the target is,
and an answer that comes later costs time, not safety. Both need the Jetson's GPU, and on a Jetson the GPU cannot be
told who is more important: the driver gives every process equal slices of about 1 ms in turn and ignores the priority
the operating system gave them (Tegra driver study, arXiv 2406.05221), and NVIDIA offers no setting for it on Jetson.
So the rule is kept here, in the program that calls the VLM:

  1. a VLM call starts only while the VIO is healthy, and
  2. a call that is under way is cut off as soon as the VIO is not.

"Healthy" is set stricter than what the drone needs (30 poses/s, no gap over 0.2 s), so the VLM has already stopped
before the VIO is in trouble. The CPU cores and the memory are shared out by jetson/vio/nd_priority.sh."""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Optional


class VioGate:
    """Fed with every VIO pose (pose()) and tracking status (status()); healthy() says whether the VLM may run."""

    def __init__(self, min_hz: float = 45.0, max_gap_s: float = 0.1, window_s: float = 0.5, recover_s: float = 1.0,
                 clock: Callable[[], float] = time.time):
        self.min_hz, self.max_gap_s, self.window_s, self.recover_s = min_hz, max_gap_s, window_s, recover_s
        self.clock = clock
        self._t = deque(maxlen=512)
        self._tracking = True
        self._bad_since_ok: Optional[float] = None  # last moment the VIO was not healthy
        self._lock = threading.Lock()
        self.reason = "no position yet"

    def pose(self, t: Optional[float] = None) -> None:
        with self._lock:
            self._t.append(self.clock() if t is None else t)

    def status(self, ok: bool) -> None:
        self._tracking = bool(ok)

    def healthy(self) -> bool:
        """The VIO's state right now."""
        now = self.clock()
        with self._lock:
            t = [x for x in self._t if x > now - self.window_s]
            last = self._t[-1] if self._t else None
        why = ""
        if last is None:
            why = "no position yet"
        elif now - last > self.max_gap_s:
            why = f"no position for {now - last:.2f} s"
        elif not self._tracking:
            why = "tracking lost"
        elif len(t) / self.window_s < self.min_hz:
            why = f"{len(t) / self.window_s:.0f} positions/s"
        self.reason = why
        if why:
            self._bad_since_ok = now
        return not why

    def may_start(self) -> bool:
        """Healthy, and has been for recover_s: after a cut the VIO gets time to settle before the next VLM call."""
        ok = self.healthy()
        return ok and (self._bad_since_ok is None or self.clock() - self._bad_since_ok >= self.recover_s)

    def must_stop(self) -> bool:
        return not self.healthy()
