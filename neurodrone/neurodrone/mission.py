"""VLM-goal mission with a classical depth guard (the thesis stack, no SNN).

    RGB  -> VLM box -> 3-D goal (box centre ray x depth)      every ~1-2 s, consensus over a few answers
    depth -> corridor check along the commanded direction     every control step (10-30 Hz)
    goal + guard -> velocity setpoint for PX4 (OFFBOARD)

Everything here is pure (no I/O, no clock): unit-tested, identical in Gazebo and on the drone.

Frames. Camera optical: x right, y down, z forward. Body FRD: x forward, y right, z down (the camera looks
along body x; cam_offset_frd is the camera position in the body frame). World: PX4 local NED.
A pinhole camera is described by its image size and horizontal field of view (square pixels).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np


# ----------------------------------------------------------------------------- geometry
@dataclass
class Pinhole:
    width: int
    height: int
    hfov_rad: float
    cx: Optional[float] = None  # principal point (pixels); None = image centre (Gazebo). A real camera's comes from
    cy: Optional[float] = None  # its calibration (RealSense: intrinsics.ppx / ppy), see Pinhole.from_intrinsics

    @classmethod
    def from_intrinsics(cls, width: int, height: int, fx: float, ppx: float, ppy: float) -> "Pinhole":
        return cls(width, height, 2.0 * math.atan(width / (2.0 * fx)), ppx, ppy)

    @property
    def f(self) -> float:
        return (self.width / 2.0) / math.tan(self.hfov_rad / 2.0)

    @property
    def c(self) -> Tuple[float, float]:
        return (self.width / 2.0 if self.cx is None else self.cx, self.height / 2.0 if self.cy is None else self.cy)

    def ray(self, u: float, v: float) -> np.ndarray:
        """Unit-depth ray (body FRD, x = 1) through pixel (u, v) (pixel centres at +0.5)."""
        cx, cy = self.c
        return np.array([1.0, (u - cx) / self.f, (v - cy) / self.f])

    def pixel(self, p_frd: np.ndarray) -> Optional[Tuple[float, float]]:
        if p_frd[0] <= 1e-6:
            return None
        cx, cy = self.c
        return (p_frd[1] / p_frd[0] * self.f + cx, p_frd[2] / p_frd[0] * self.f + cy)


def R_ned_from_frd(roll_deg: float, pitch_deg: float, yaw_deg: float) -> np.ndarray:
    """Body FRD -> local NED (ZYX Euler, as PX4/MAVSDK report it)."""
    r, p, y = (math.radians(a) for a in (roll_deg, pitch_deg, yaw_deg))
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
                     [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
                     [-sp, sr * cp, cr * cp]])


def box_depth(depth_m: np.ndarray, depth_cam: Pinhole, rgb_cam: Pinhole, box: Sequence[float],
              shrink: float = 0.5, min_valid: int = 5, dmin: float = 0.2, dmax: float = 20.0,
              q: float = 50.0) -> Optional[float]:
    """Distance (along the camera axis) of the object in a normalised RGB box [x1, y1, x2, y2] (0..1): the median
    (q = 50) or another percentile of the depth in the central part of the box (shrink = fraction of the box kept),
    mapped into the depth image by ray angle (the two cameras share an origin and axis but can differ in size and field
    of view). A near percentile (q = 20) keeps open objects - a chair frame - from reading the wall behind them
    (stage 3, 10 Dec 2026: the median gave 7.8-8.5 m for a chair at about 6 m)."""
    x1, y1, x2, y2 = box
    cx, cy, hw, hh = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * shrink / 2, (y2 - y1) * shrink / 2
    corners = []
    for ux, vy in ((cx - hw, cy - hh), (cx + hw, cy + hh)):
        corners.append(depth_cam.pixel(rgb_cam.ray(ux * rgb_cam.width, vy * rgb_cam.height)))
    (u0, v0), (u1, v1) = corners
    h, w = depth_m.shape[:2]
    a0, a1 = int(max(0, math.floor(min(u0, u1)))), int(min(w, math.ceil(max(u0, u1)) + 1))
    b0, b1 = int(max(0, math.floor(min(v0, v1)))), int(min(h, math.ceil(max(v0, v1)) + 1))
    if a0 >= a1 or b0 >= b1:
        return None
    win = depth_m[b0:b1, a0:a1].astype(np.float64)
    ok = np.isfinite(win) & (win >= dmin) & (win <= dmax)
    if ok.sum() < min_valid:
        return None
    return float(np.median(win[ok])) if q == 50.0 else float(np.percentile(win[ok], q))


def box_at_edge(box: Sequence[float], margin: float = 0.02) -> bool:
    """The box touches the left or right image edge: the object is cut off, its centre is not the object's centre, and
    the depth inside it can belong to something in front (14 Nov: the green box at the image edge behind a pole gave the
    pole's distance, and the drone stopped 1.5 m before the pole, 6 m short). No goal from such a box: turn first."""
    return box[0] <= margin or box[2] >= 1.0 - margin


def goal_from_box(box: Sequence[float], dist_m: float, rgb_cam: Pinhole, state, cam_offset_frd=(0.12, -0.03, -0.24),
                  standoff_m: float = 1.5, keep_alt: bool = True) -> np.ndarray:
    """NED point to fly to: along the ray through the box centre, `standoff_m` short of the object; at the current
    altitude if keep_alt (the VLM picks WHERE, not how high - as in VLN on the Fly)."""
    cx, cy = (box[0] + box[2]) / 2 * rgb_cam.width, (box[1] + box[3]) / 2 * rgb_cam.height
    ray = rgb_cam.ray(cx, cy)
    p_obj = np.asarray(cam_offset_frd) + ray * dist_m  # body FRD
    R = R_ned_from_frd(state.roll_deg, state.pitch_deg, state.yaw_deg)
    pos = np.array([state.north_m, state.east_m, state.down_m])
    obj = pos + R @ p_obj
    d = obj - pos
    d[2] = 0.0 if keep_alt else d[2]
    n = float(np.linalg.norm(d))
    goal = obj - d / n * min(standoff_m, n) if n > 1e-6 else pos.copy()
    if keep_alt:
        goal[2] = pos[2]
    return goal


# ----------------------------------------------------------------------------- depth guard
@dataclass
class GuardResult:
    dist_ahead_m: float  # closest obstacle in the corridor (inf = none in range)
    ttc_s: float  # dist / speed (inf if not moving towards anything)
    blocked: bool
    reason: str = ""


def level_rotation(att_deg: Optional[Tuple[float, float]]) -> Optional[np.ndarray]:
    """Camera/body FRD -> heading-aligned level frame (roll and pitch removed), from (roll_deg, pitch_deg)."""
    if att_deg is None:
        return None
    return R_ned_from_frd(float(att_deg[0]), float(att_deg[1]), 0.0)


def corridor_distance(depth_m: np.ndarray, cam: Pinhole, dir_frd: np.ndarray, radius_m: float = 0.6,
                      dmin: float = 0.2, dmax: float = 15.0, step: Optional[int] = None, k_robust: int = 8,
                      R_level: Optional[np.ndarray] = None, samples_across: int = 320) -> float:
    """Distance to the closest obstacle inside a corridor of radius_m around the direction dir_frd (body FRD, from
    the camera): the k_robust-th closest along-track distance, so single noisy pixels do not count. inf = clear
    (as far as the camera sees: only directions inside its field of view are covered)."""
    n = float(np.linalg.norm(dir_frd))
    if n < 1e-6:
        return math.inf
    dvec = np.asarray(dir_frd, np.float32) / np.float32(n)
    h, w = depth_m.shape[:2]
    # Sample about `samples_across` columns whatever the picture size: the simulation's 640x480 depth -> every 2nd
    # pixel (as before); the real D435i's depth aligned to the 1280x720 colour picture -> every 4th. At step 2 the real
    # picture gave 3x the points and the guard took 27 ms per frame on the Jetson (33 ms with the VLM running), too
    # slow for the 20 Hz loop (stage 3, 9 Dec 2026). Same angle between samples as in the simulation.
    if step is None:
        step = max(2, int(math.ceil(w / samples_across)))
    d = depth_m[::step, ::step]
    ok = np.isfinite(d) & (d >= dmin) & (d <= dmax)
    vs, us = np.nonzero(ok)
    Z = d[ok].astype(np.float32)
    P = np.empty((Z.size, 3), np.float32)  # FRD
    cx, cy = cam.c  # the picture's middle in Gazebo, the calibrated centre point of the real camera
    P[:, 0] = Z
    P[:, 1] = (us * step + 0.5 - cx) / cam.f * Z
    P[:, 2] = (vs * step + 0.5 - cy) / cam.f * Z
    if R_level is not None:  # points into the level frame, so the corridor stays horizontal when the drone tilts
        P = P @ R_level.T.astype(np.float32)
    s = P @ dvec
    miss2 = np.einsum("ij,ij->i", P, P) - s * s  # squared distance from the corridor's axis
    sel = s[(s > 0) & (miss2 < radius_m * radius_m)]
    if sel.size < k_robust:
        return math.inf
    return float(np.partition(sel, k_robust - 1)[k_robust - 1])


def measured_share(depth_m: np.ndarray, cam: Pinhole, dir_frd: np.ndarray, radius_m: float = 0.8, at_m: float = 2.0,
                   R_level: Optional[np.ndarray] = None, step: int = 6) -> float:
    """Share of the pixels in the drone's way that have a depth at all (0..1). In its way: seen inside the corridor's
    cross-section at_m ahead. 0 if that lies outside the picture."""
    n = float(np.linalg.norm(dir_frd))
    if n < 1e-6:
        return 1.0
    d = depth_m[::step, ::step]
    cx, cy = cam.c
    y = (np.arange(d.shape[1], dtype=np.float32) * step + 0.5 - cx) / cam.f
    z = (np.arange(d.shape[0], dtype=np.float32) * step + 0.5 - cy) / cam.f
    rays = np.stack(np.broadcast_arrays(np.float32(1.0), y[None, :], z[:, None]), -1)
    if R_level is not None:
        rays = rays @ R_level.T.astype(np.float32)
    along = rays @ (np.asarray(dir_frd, np.float32) / np.float32(n))
    off2 = np.einsum("ijk,ijk->ij", rays, rays) - along * along
    inside = (along > 0) & (off2 * at_m ** 2 < (radius_m * along) ** 2)
    k = int(inside.sum())
    return float((np.isfinite(d[inside]) & (d[inside] > 0)).sum() / k) if k else 0.0


def guard(depth_m: Optional[np.ndarray], cam: Pinhole, v_frd: np.ndarray, depth_age_s: float,
          radius_m: float = 0.8, stop_dist_m: float = 1.2, ttc_s: float = 2.0, max_age_s: float = 0.5,
          att_deg: Optional[Tuple[float, float]] = None, min_measured: float = 0.0) -> GuardResult:
    """Block the commanded motion if an obstacle in its corridor is closer than stop_dist_m or would be reached in
    less than ttc_s. No (fresh) depth image -> blocked: never fly blind.
    att_deg = (roll, pitch) of the drone: the corridor is then horizontal along the commanded (horizontal) velocity
    instead of tilting with the camera. Without it, a drone pitched forward 10-15 deg while accelerating at 1.2-1.4 m
    height had the floor inside its corridor and stopped in an empty world (14 Nov).
    min_measured: blocked as well if fewer than this share of the pixels in the drone's way have a depth. A blank wall
    without the camera's dot projector (off beside the visual odometry), or something closer than the camera can measure,
    gives no depth, and "nothing measured" must not count as "nothing there" (26 Dec 2026). 0 = off (Gazebo: its empty
    world has no depth either)."""
    if depth_m is None or depth_age_s > max_age_s:
        return GuardResult(math.inf, math.inf, True, "no fresh depth")
    sp = float(np.linalg.norm(v_frd))
    if sp < 0.05:
        return GuardResult(math.inf, math.inf, False, "")
    dist = corridor_distance(depth_m, cam, v_frd, radius_m, R_level=level_rotation(att_deg))
    t = dist / sp if math.isfinite(dist) else math.inf
    if dist < stop_dist_m:
        return GuardResult(dist, t, True, f"obstacle {dist:.1f} m ahead")
    if t < ttc_s:
        return GuardResult(dist, t, True, f"contact in {t:.1f} s")
    if min_measured > 0:
        share = measured_share(depth_m, cam, v_frd, radius_m, R_level=level_rotation(att_deg))
        if share < min_measured:
            return GuardResult(dist, t, True, f"only {100 * share:.0f} % of the way ahead measured")
    return GuardResult(dist, t, False, "")


class Seen:
    """What has left the camera's view. The camera looks forward only: a pole that the drone flies around leaves the picture while it still stands beside the
    drone, and a guard that knows only the present picture takes the way to the goal as free (PX4's simulator, 26 Dec 2026: 0.2 m from the pole). Kept for keep_s:
    the places (cells of cell_m, seen from above) where two pictures in a row had something at the drone's height and nearer than reach_m. Where the present
    picture measures, it alone counts."""

    def __init__(self, keep_s: float = 10.0, reach_m: float = 2.5, cell_m: float = 0.1, half_height_m: float = 0.5):
        self.keep_s, self.reach_m, self.cell_m, self.half_height_m = keep_s, reach_m, cell_m, half_height_m
        self.forget()

    def forget(self) -> None:
        """The positions have jumped: the places mean nothing any more."""
        self.cells: dict = {}  # (north, east), counted in cells -> when it was seen last
        self.place = np.zeros((0, 2))  # the same cells' centres (m)
        self.before: set = set()  # the picture before, its cells and their neighbours
        self.picture: Optional[np.ndarray] = None

    def look(self, depth_m: Optional[np.ndarray], cam: Pinhole, s, now: float, cam_offset=(0.0, 0.0, 0.0)) -> None:
        """s: position, heading and tilt of the drone. The same picture again changes nothing."""
        if depth_m is None or depth_m is self.picture:
            return
        self.picture = depth_m
        step = max(2, int(math.ceil(depth_m.shape[1] / 160)))
        d = depth_m[::step, ::step]
        ok = np.isfinite(d) & (d > 0.2)
        (cx, cy), y = cam.c, math.radians(s.yaw_deg)
        turn = np.array([[math.cos(y), math.sin(y)], [-math.sin(y), math.cos(y)]])  # row vectors, body -> north, east
        camera = np.array([s.north_m, s.east_m]) + np.asarray(cam_offset, float)[:2] @ turn
        vs, us = np.nonzero(ok & (d < self.reach_m))
        Z = d[vs, us].astype(float)
        P = np.stack([Z, (us * step + 0.5 - cx) / cam.f * Z, (vs * step + 0.5 - cy) / cam.f * Z], 1) @ level_rotation((s.roll_deg, s.pitch_deg)).T
        P = P[(np.abs(P[:, 2]) < self.half_height_m) & (np.hypot(P[:, 0], P[:, 1]) < self.reach_m)]
        c, n = np.unique(np.floor((camera + P[:, :2] @ turn) / self.cell_m).astype(np.int64) @ np.array([1 << 20, 1]), return_counts=True)
        c = c[n >= 3]
        north = (c + (1 << 19)) >> 20
        here = set(zip(north.tolist(), (c - (north << 20)).tolist()))
        if self.cells:
            place, t = np.array(list(self.cells)), np.array(list(self.cells.values()))
            q = (self.place - camera) @ turn.T
            u = np.where(q[:, 0] > 0.2, (cam.f * q[:, 1] / np.maximum(q[:, 0], 0.2) + cx) / step, -1.0)
            inside = (u > 1) & (u < d.shape[1] - 2)
            rows = slice(d.shape[0] // 4, 3 * d.shape[0] // 4)
            measured = ok[rows].mean(0)[np.clip(u.astype(int), 0, d.shape[1] - 1)] > 0.5
            stay = (now - t <= self.keep_s) & ~(inside & measured)
            self.cells = {(int(a), int(b)): float(w) for (a, b), w in zip(place[stay], t[stay])}
        self.cells.update({k: now for k in here if k in self.before})
        self.place = (np.array(list(self.cells), float).reshape(-1, 2) + 0.5) * self.cell_m
        self.before = {(a + i, b + j) for a, b in here for i in (-1, 0, 1) for j in (-1, 0, 1)}

    def ahead(self, s, dir_frd: np.ndarray, radius_m: float) -> float:
        """Distance (m, from the drone's centre) to the nearest place less than radius_m beside the way in this direction; inf = none."""
        y = math.radians(s.yaw_deg) + math.atan2(dir_frd[1], dir_frd[0])
        q = self.place - np.array([s.north_m, s.east_m])
        along, aside = q @ np.array([math.cos(y), math.sin(y)]), q @ np.array([-math.sin(y), math.cos(y)])
        near = along[(along > 0) & (np.abs(aside) < radius_m)]
        return float(near.min()) if near.size else math.inf


class DepthWatchdog:
    """Frozen-picture check for the depth camera. A depth image that still arrives on time but shows the same picture
    while the drone moves is as bad as no image: the guard is blind. On 15 Nov (after a Windows restart) Gazebo kept
    sending the same depth picture with fresh timestamps; the guard read 5.7 m for 7 m of flight and the drone passed
    poles within centimetres. Real USB cameras can freeze the same way. Rule: if the drone has moved more than
    `moved_m` since the depth picture last changed, the depth counts as stale (the guard then stops the drone)."""

    def __init__(self, moved_m: float = 0.5, stride: int = 16):
        self.moved_m, self.stride = moved_m, stride
        self._sig = None
        self._pos = None
        self.frozen = False

    def update(self, depth_m: Optional[np.ndarray], north_m: float, east_m: float) -> bool:
        """-> True if the depth picture is frozen. Call every control step."""
        if depth_m is None:
            return False
        sig = hash(np.ascontiguousarray(depth_m[::self.stride, ::self.stride]).tobytes())
        if sig != self._sig or self._pos is None:
            self._sig, self._pos = sig, (north_m, east_m)
            self.frozen = False
        else:
            self.frozen = math.hypot(north_m - self._pos[0], east_m - self._pos[1]) > self.moved_m
        return self.frozen


# ----------------------------------------------------------------------------- goal consensus
@dataclass
class Consensus:
    """Accept a VLM goal only when `need` of the last `window` answers agree within `tol_m` (VLN on the Fly uses 3
    consistent answers; a single answer is wrong too often to fly on). 'Not found' answers count as votes too."""
    need: int = 2
    window: int = 3
    tol_m: float = 1.5
    hist: List[Optional[np.ndarray]] = field(default_factory=list)

    def add(self, goal: Optional[np.ndarray]) -> Optional[np.ndarray]:
        self.hist = (self.hist + [None if goal is None else np.asarray(goal, float)])[-self.window:]
        pts = [g for g in self.hist if g is not None]
        best = None
        for g in pts:
            close = [h for h in pts if np.linalg.norm((h - g)[:2]) <= self.tol_m]
            if len(close) >= self.need and (best is None or len(close) > len(best)):
                best = close
        return np.mean(best, axis=0) if best else None


# ----------------------------------------------------------------------------- velocity command
@dataclass
class Command:
    vx: float  # body forward, m/s
    vy: float  # body right
    vz: float  # down
    yaw_rate: float  # deg/s
    phase: str
    note: str = ""


def steer(goal_ned: Optional[np.ndarray], state, vmax: float = 1.0, k_pos: float = 0.6, k_yaw: float = 1.5,
          max_yaw_rate: float = 30.0, arrive_m: float = 0.5, yaw_first_deg: float = 30.0) -> Command:
    """P-control to the goal: turn to face it (the camera, and so the guard, look forward), then fly forward with
    speed proportional to the distance, capped at vmax. Altitude held to the goal's."""
    if goal_ned is None:
        return Command(0, 0, 0, 0, "search", "no goal")
    pos = np.array([state.north_m, state.east_m, state.down_m])
    d = np.asarray(goal_ned) - pos
    dh = math.hypot(d[0], d[1])
    vz = max(-0.5, min(0.5, k_pos * d[2]))
    if dh < arrive_m:
        return Command(0, 0, vz, 0, "arrived")
    bearing = math.degrees(math.atan2(d[1], d[0]))
    err = (bearing - state.yaw_deg + 180) % 360 - 180
    yaw_rate = max(-max_yaw_rate, min(max_yaw_rate, k_yaw * err))
    if abs(err) > yaw_first_deg:
        return Command(0, 0, vz, yaw_rate, "turn")
    v = min(vmax, k_pos * dh) * math.cos(math.radians(err))
    return Command(v, 0, vz, yaw_rate, "fly")


def hold_altitude(down_m: float, alt_m: float, k: float = 0.8, vmax: float = 0.5) -> float:
    """Vertical speed (NED, + = down) that brings the drone back to alt_m. While searching, a velocity command of 0
    alone let the simulated drone drift by metres over a few minutes (15 Nov: from 1.8 m down to the ground in one
    run, up to 2.8 m in another); this P-term holds the mission altitude."""
    return max(-vmax, min(vmax, k * (-alt_m - down_m)))


class GuardConfirm:
    """A block seen in the depth must be there in `frames` depth pictures in a row before it counts. On the real D435i
    (11 Dec 2026, empty lab, camera 1 m up) single pictures had 18 stray points at 0.46 m in front of a dark screen:
    one false stop in 20 s (1 of 468 pictures). Two pictures in a row cost one frame (~33-50 ms, 2-5 cm at 0.5-1 m/s).
    "no fresh depth" blocks at once: never fly blind.
    picture: the depth array the result came from. The 20 Hz control loop can look at the same picture twice; it then
    counts once (the camera classes return the same array object until a new picture arrives)."""

    def __init__(self, frames: int = 2):
        self.frames, self.run, self._picture = max(1, int(frames)), 0, None

    def __call__(self, g: GuardResult, picture: Optional[np.ndarray] = None) -> GuardResult:
        new = picture is None or picture is not self._picture
        self._picture = picture
        if not g.blocked:
            self.run = 0
            return g
        if g.reason == "no fresh depth":
            return g
        if new or self.run == 0:
            self.run += 1
        if self.run >= self.frames:
            return g
        return GuardResult(g.dist_ahead_m, g.ttc_s, False, f"unconfirmed: {g.reason}")


def apply_guard(cmd: Command, g: GuardResult) -> Command:
    if g.blocked and (abs(cmd.vx) > 0 or abs(cmd.vy) > 0):
        return Command(0, 0, cmd.vz, cmd.yaw_rate, "blocked", g.reason)
    return cmd


@dataclass
class Avoider:
    """Reactive go-around, no map: when the guard blocks the path to the goal, try directions turned by
    step_deg, 2 * step_deg ... up to max_angle_deg to either side (body frame, heading kept towards the goal, so all
    of them stay inside the depth camera's view), and fly the first one whose corridor is free for clear_m at a
    reduced speed. A direction is only flown if the camera can see it: nothing sideways or backwards. After the
    straight path is free again, the go-around direction is kept for commit_s so the drone passes the obstacle with
    margin instead of turning back into it as soon as it leaves the camera's view. If no direction is free the drone
    stops and hovers (as without the avoider).
    start_m: go around as soon as something in the corridor is nearer than this, not only when the guard blocks. At
    1 m/s the guard blocks 2 m ahead, and 2 m x sin 30 deg = 1.0 m > the corridor's 0.8 m: there is a way around. At
    0.5 m/s it blocks at 1.2 m, where no direction within 30 deg is free of a pole: the drone stood before it until the
    time was up (PX4's simulator, 26 Dec 2026). None: only when blocked, as in the simulated series of Nov and Dec 2026."""
    max_angle_deg: float = 30.0
    step_deg: float = 10.0
    speed: float = 0.5
    clear_m: float = 2.5
    commit_s: float = 2.0
    angle: Optional[float] = None
    until: float = -1.0
    start_m: Optional[float] = None
    near: int = 0  # pictures in a row with something nearer than start_m
    picture: Optional[np.ndarray] = None

    def _is_near(self, g: GuardResult, depth_m: Optional[np.ndarray], goal_m: float) -> bool:
        if self.start_m is None:
            return False
        new = depth_m is not self.picture
        self.picture = depth_m
        if g.dist_ahead_m >= min(self.start_m, goal_m):
            self.near = 0
        elif new or self.near == 0:
            self.near += 1
        return self.near >= 2  # as the guard: one picture can be wrong

    def _candidates(self, blocked: bool):
        if not blocked:
            return [self.angle]  # inside the commit time: only the direction already chosen
        first = 1.0 if (self.angle or 0.0) >= 0 else -1.0  # keep to the side chosen before
        out = []
        k = 1
        while k * self.step_deg <= self.max_angle_deg + 1e-9:
            out += [first * k * self.step_deg, -first * k * self.step_deg]
            k += 1
        return out

    def step(self, cmd: Command, depth_m: Optional[np.ndarray], cam: Pinhole, depth_age_s: float, now: float,
             radius_m: float = 0.8, stop_dist_m: float = 1.2, ttc_s: float = 2.0,
             att_deg: Optional[Tuple[float, float]] = None, confirm: Optional["GuardConfirm"] = None, min_measured: float = 0.0,
             goal_m: float = math.inf, seen: Optional[Callable[[np.ndarray], float]] = None):
        """-> (command to send, guard result for the straight path). att_deg = (roll, pitch), min_measured: see guard().
        confirm: a GuardConfirm; a block then only counts once enough depth pictures in a row show it.
        goal_m: distance to the goal. What stands behind it (the target itself) is nothing to go around.
        seen: direction (body FRD) -> distance to something that stood there and has left the picture (class Seen); it counts like the picture."""
        v = np.array([cmd.vx, cmd.vy, 0.0])
        g = guard(depth_m, cam, v, depth_age_s, radius_m, stop_dist_m, ttc_s, att_deg=att_deg, min_measured=min_measured)
        if confirm is not None:
            g = confirm(g, depth_m)
        if seen is not None and cmd.phase == "fly" and g.reason != "no fresh depth" and (m := seen(v)) < g.dist_ahead_m:
            t = m / max(0.05, math.hypot(cmd.vx, cmd.vy))
            g = GuardResult(m, t, m < stop_dist_m or t < ttc_s, f"obstacle {m:.1f} m ahead, out of the picture")
        if cmd.phase != "fly" or g.reason == "no fresh depth":
            self.angle = None
            return apply_guard(cmd, g), g
        turn_off = self._is_near(g, depth_m, goal_m) or g.blocked
        if not turn_off and (self.angle is None or now >= self.until):
            self.angle = None
            return cmd, g
        best = None
        clear_m = self.clear_m if seen is None else min(self.clear_m, g.dist_ahead_m + 0.5 + radius_m)  # beside the obstacle: free until well past it
        for a in self._candidates(turn_off):
            d = np.array([math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0])
            R = level_rotation(att_deg)
            if corridor_distance(depth_m, cam, d, radius_m, R_level=R) < clear_m or (seen is not None and seen(d) < clear_m):
                continue
            if min_measured > 0 and measured_share(depth_m, cam, d, radius_m, R_level=R) < min_measured:
                continue
            best = a
            break
        if best is None:
            self.angle = None
            if g.blocked:
                return Command(0, 0, cmd.vz, cmd.yaw_rate, "blocked", g.reason + "; no free way around in view"), g
            return cmd, g  # committed direction no longer free but the straight one is
        if turn_off:
            self.until = now + self.commit_s
        self.angle = best
        sp = min(self.speed, max(math.hypot(cmd.vx, cmd.vy), 0.2))
        r = math.radians(best)
        return Command(sp * math.cos(r), sp * math.sin(r), cmd.vz, cmd.yaw_rate, "avoid",
                       f"going around {'right' if best > 0 else 'left'} {abs(best):.0f} deg"), g


@dataclass
class Searcher:
    """Turn-stop-look search while no goal is accepted. A VLM answer takes several seconds, so turning continuously
    means the object has left the picture before the next answer and two answers never agree (12 Nov: 0 of 6 runs).
    Instead: turn to the next heading of a sweep around the start heading (0, +30, -30, +60, -60 ... 180 deg), hold
    still until a VLM answer arrives for a picture taken after the turn ended, stay while the answers find the object
    (the goal consensus then accepts it), and turn on as soon as an answer finds nothing."""
    offsets: Tuple[float, ...] = (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180)
    max_rate: float = 20.0  # deg/s
    k_yaw: float = 1.5
    tol_deg: float = 3.0
    # Once it looks, it stays until it is this far off. PX4 turns on by about 6 degrees after the order to stop (its own simulator, 27 Dec 2026: from 27.3 to
    # 33.0 degrees within 4 s), a person who carries the camera more. With 3 degrees here too the view was corrected while the VLM was looking, its answer
    # did not count, and every view cost two answers.
    keep_deg: float = 10.0
    yaw0: Optional[float] = None
    i: int = 0
    settled_at: Optional[float] = None

    def step(self, yaw_deg: float, now: float, last: Optional[dict]):
        """-> (yaw_rate deg/s, note). last: the newest VLM answer, dict with found and t_capture (monotonic s)."""
        if self.yaw0 is None:
            self.yaw0 = yaw_deg
        off = self.offsets[self.i % len(self.offsets)]
        err = (self.yaw0 + off - yaw_deg + 180.0) % 360.0 - 180.0
        if abs(err) > (self.tol_deg if self.settled_at is None else self.keep_deg):
            self.settled_at = None
            return max(-self.max_rate, min(self.max_rate, self.k_yaw * err)), f"turning to {off:+.0f} deg"
        if self.settled_at is None:
            self.settled_at = now
        if last and last.get("t_capture") is not None and last["t_capture"] >= self.settled_at:
            if not last.get("usable", last.get("found")):  # found only at the image edge counts as not found here
                self.i += 1
                self.settled_at = None
                return 0.0, f"nothing at {off:+.0f} deg, next view"
            return 0.0, f"found at {off:+.0f} deg, waiting for agreement"
        return 0.0, f"looking at {off:+.0f} deg"


# The fixed list that turns least: once around to the right, then again between the first views. Steps of 55 deg: a view is 69 deg wide, a box of 0.5 m takes up 8 deg
# at 4 m and must not touch the picture's edge; with 60 deg a box could stand in the seam between two views and was found only on the second round. The sweep looks near
# the start heading first, but it has seen every direction once only after eleven views, and its way from side to side is longer (1,080 deg for twelve views).
ROUND = (0, 55, 110, 165, 220, 275, 330, 27.5, 82.5, 137.5, 192.5, 247.5, 302.5, 357.5)


class Looked:
    """Has the search looked everywhere? Counts for every direction in how many pictures it was that the VLM answered with "not found". When every
    direction was in `times` of them, the object is not here, and searching on costs only battery (stage 2c, 26 Dec 2026: with a missing object the
    drone had looked everywhere after 64 s and went on turning until its time was up, 180 s). Two pictures per direction = the twelve views of one
    sweep. A picture that shows the object, also one that gives no goal (cut off, no depth), sets the directions in it back to zero: it is here.
    times = 0: never."""

    def __init__(self, hfov_deg: float = 69.0, times: int = 2, bins: int = 72):
        self.hfov_deg, self.times = hfov_deg, times
        self._at = (np.arange(bins) + 0.5) * 360.0 / bins
        self.forget()

    def forget(self) -> None:
        self.n, self._last = np.zeros(len(self._at), int), None

    def answer(self, last: Optional[dict]) -> None:
        """last: the newest answer, dict with found, t_capture and yaw_capture. The control loop sees the same one for many steps; it counts once."""
        if not last or last.get("t_capture") is None or last.get("yaw_capture") is None or last["t_capture"] == self._last:
            return
        self._last = last["t_capture"]
        see = np.abs((self._at - last["yaw_capture"] + 180.0) % 360.0 - 180.0) <= self.hfov_deg / 2
        self.n = np.where(see, 0 if last.get("found") else self.n + 1, self.n)

    def everywhere(self) -> bool:
        return self.times > 0 and bool((self.n >= self.times).all())


@dataclass
class ActiveSearcher:
    """Active-sensing search: the VLM answers decide where to look next (the baseline Searcher sweeps a fixed list).

    Belief: probability that the target lies in each of `bins` directions (world bearing, uniform at the start).
    Each answer, for a picture taken at heading psi:
      * nothing found -> the directions inside the camera's view are multiplied by p_miss (the VLM sometimes misses,
        so they are not ruled out), then the belief is normalised;
      * found -> the direction of the box centre gets the belief mass (`p_hit` of it; the rest stays spread, as the
        VLM can name the wrong object), and the next look is turned so that the box is in the middle of the picture.
        The confirming answer then comes from a different picture, not a copy of the first one.
    Next view when nothing is found: the heading whose view holds the most belief, minus turn_cost per 180 deg of turn.
    Holds still until an answer for a picture taken after the last turn has arrived, like Searcher."""
    hfov_deg: float = 69.0  # RGB camera (IMX214 in Gazebo: 1.204 rad); the RealSense D435i colour camera is also ~69 deg
    bins: int = 36
    p_miss: float = 0.3
    p_hit: float = 0.8
    turn_cost: float = 0.15
    max_rate: float = 20.0
    k_yaw: float = 1.5
    tol_deg: float = 3.0
    keep_deg: float = 10.0  # as in Searcher
    center_tol_deg: float = 8.0
    belief: Optional[np.ndarray] = None
    target: Optional[float] = None
    settled_at: Optional[float] = None
    seen: Optional[float] = None  # t_capture of the last answer used

    def _centers(self) -> np.ndarray:
        return (np.arange(self.bins) + 0.5) * 360.0 / self.bins

    @staticmethod
    def _wrap(a):
        return (np.asarray(a) + 180.0) % 360.0 - 180.0

    def _in_view(self, heading: float) -> np.ndarray:
        return np.abs(self._wrap(self._centers() - heading)) <= self.hfov_deg / 2

    def box_bearing(self, box, heading: float) -> float:
        """World bearing (deg) of the centre of a normalised box [x1, y1, x2, y2] seen at `heading`."""
        u = (box[0] + box[2]) / 2.0
        half = math.radians(self.hfov_deg / 2)
        return heading + math.degrees(math.atan((2 * u - 1) * math.tan(half)))

    def update(self, found: bool, heading: float, box=None) -> None:
        if self.belief is None:
            self.belief = np.full(self.bins, 1.0 / self.bins)
        if found and box is not None:
            b = self.box_bearing(box, heading)
            near = np.abs(self._wrap(self._centers() - b)) <= 360.0 / self.bins
            self.belief = (1 - self.p_hit) * self.belief + self.p_hit * near / near.sum()
            self.target = float(self._wrap(b) % 360.0)
        else:
            self.belief = np.where(self._in_view(heading), self.belief * self.p_miss, self.belief)
            self.belief /= self.belief.sum()
            self.target = self.next_view(heading)

    def next_view(self, heading: float) -> float:
        best, best_score = heading, -1e9
        for h in self._centers():
            turn = abs(float(self._wrap(h - heading)))
            score = float(self.belief[self._in_view(h)].sum()) - self.turn_cost * turn / 180.0
            if turn < self.hfov_deg / 4:  # (almost) the view just seen: no new information
                score -= 1.0
            if score > best_score:
                best, best_score = float(h), score
        return best

    def step(self, yaw_deg: float, now: float, last: Optional[dict]):
        """-> (yaw_rate deg/s, note). last: newest VLM answer with found, box, t_capture and yaw_capture."""
        if self.belief is None:
            self.belief = np.full(self.bins, 1.0 / self.bins)
        if self.target is None:
            self.target = yaw_deg % 360.0
        fresh = (last is not None and last.get("t_capture") is not None and last.get("yaw_capture") is not None
                 and self.settled_at is not None and last["t_capture"] >= self.settled_at
                 and (self.seen is None or last["t_capture"] > self.seen))
        if fresh:
            self.seen = last["t_capture"]
            self.update(bool(last.get("found")), float(last["yaw_capture"]), last.get("box"))
            self.settled_at = None  # a new view: turn to it exactly
            if last.get("found") and abs(float(self._wrap(self.target - yaw_deg))) <= self.center_tol_deg:
                self.target = yaw_deg % 360.0  # already centred: stay and let the consensus confirm
        err = float(self._wrap(self.target - yaw_deg))
        if abs(err) > (self.tol_deg if self.settled_at is None else self.keep_deg):
            self.settled_at = None
            return max(-self.max_rate, min(self.max_rate, self.k_yaw * err)), f"turning to {self.target:.0f} deg"
        if self.settled_at is None:
            self.settled_at = now
        return 0.0, f"looking at {self.target:.0f} deg (best view {100 * float(self.belief[self._in_view(yaw_deg)].sum()):.0f} %)"
