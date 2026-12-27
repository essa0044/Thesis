"""The mission loop's parts, the same in Gazebo (scripts/sim_mission.py) and on the real drone (scripts/fly_mission.py):

    VlmWorker  a thread: newest picture -> VLM -> goal, accepted when 2 of the last 3 answers agree
    Pilot      one control step: goal + depth picture -> velocity (steering, search, guard, go-around)
    Rules      real drone only: go on, wait, land, or let go, from what the visual odometry (VIO) and PX4 say

Pilot and Rules do no input or output and take the time as an argument: every case can be tried without a drone."""
from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional, Sequence, Tuple

import numpy as np

from . import mission as M
from .ollama import Cancelled, chat as ollama_chat
from .vlm import encode_jpeg, parse_goal

GZ_CAM_OFFSET = (0.12, -0.03, -0.24)  # the camera of Gazebo's x500_depth: in front of / right of / below the centre (m)


def ask_ollama(url, model, jpeg, instruction, timeout=240, num_ctx=2048, num_gpu=None, abort=None):
    """One VLM call -> (text, latency_s). num_ctx must be the same in every call (and in scripts/vlm_warmup.py): a
    different value makes Ollama reload the model. The timeout is long on purpose: when the client gives up, Ollama
    still finishes that request, so the next one waits behind it and times out too. (neurodrone.ollama.chat also
    returns Ollama's prefill/decode split.) abort: see neurodrone.ollama.chat."""
    r = ollama_chat(url, model, jpeg, instruction, timeout=timeout, num_ctx=num_ctx, num_gpu=num_gpu, abort=abort)
    return r["text"], r["latency_s"]


def camera_models(cams) -> Tuple[M.Pinhole, M.Pinhole]:
    """(colour camera, depth camera): the real camera's own calibration, or Gazebo's cameras."""
    from .gz_camera import DEPTH_CAM, RGB_CAM
    rgb = getattr(cams, "cam", None) or RGB_CAM
    return rgb, getattr(cams, "depth_cam", None) or (DEPTH_CAM if rgb is RGB_CAM else rgb)


SETTLE_S = 0.5  # after a turn the heading creeps on for a moment (see Searcher.keep_deg): the first picture is taken so much later


class VlmWorker(threading.Thread):
    """Every --vlm-period s: latest RGB + depth + the vehicle state at capture time -> goal -> consensus."""

    def __init__(self, a, cams, get_state, log, gate=None, say=None):
        """gate: a neurodrone.vio_gate.VioGate fed by the visual odometry. The VIO then goes first: no call while it is
        weak, and a call under way is cut off. None in the simulation (its position comes from the simulator)."""
        super().__init__(daemon=True)
        self.gate = gate
        self.say = say or (lambda text: print(text, flush=True))
        self.a, self.cams, self.get_state, self.log = a, cams, get_state, log
        self.cons = M.Consensus(need=a.consensus_need, window=a.consensus_window, tol_m=a.consensus_tol)
        self.goal = None
        self.last = {}
        self.alt = getattr(a, "alt", None)  # the goal's height; the flight program changes it after a jump of the height
        self.stop = False
        # Set by the control loop while the search turns the drone: no picture is taken then, and the first picture
        # after the turn must be newer than release_t. Without this, the picture for the next VLM call was taken
        # right after the previous answer, while the drone was still turning to the next view; the search had to throw
        # that answer away, so every view cost two answers (~100 s instead of ~50 s on the laptop CPU).
        self.hold = False
        self.release_t = 0.0
        self._epoch = 0  # raised by forget(): answers to older pictures are thrown away
        self._lock = threading.Lock()

    def forget(self) -> None:
        """The positions are no longer the ones the goal was measured in (VIO lost or jumped): goal, votes and the answer
        under way are worth nothing, and only pictures taken from now on count."""
        with self._lock:
            self._epoch += 1
            self.goal, self.last, self.cons.hist = None, {}, []
            self.release_t = time.monotonic()

    def _wait_for_still_picture(self, max_wait_s: float = 30.0):
        t_start = time.monotonic()
        while self.hold and not self.stop and time.monotonic() - t_start < max_wait_s:
            time.sleep(0.05)
        while True:
            rgb, age = self.cams.rgb()
            if rgb is None or self.stop or time.monotonic() - t_start > max_wait_s:
                return rgb, age
            if time.monotonic() - age >= self.release_t:  # taken after the drone stopped turning
                return rgb, age
            time.sleep(0.1)

    def run(self):
        k = 0
        paused = False
        while not self.stop:
            # --vlm-when search: no call once a goal is accepted. While searching the drone only hovers or turns on
            # the spot, so the VLM never shares the GPU with the visual odometry during a flight towards the goal.
            if getattr(self.a, "vlm_when", "always") == "search" and self.goal is not None:
                if not paused:
                    paused = True
                    goal = self.goal
                    self.log.log("vlm_paused", goal=None if goal is None else goal.tolist())
                    self.say("[vlm] goal confirmed - no more calls during the flight (--vlm-when search)")
                time.sleep(0.1)
                continue
            paused = False
            if self.gate is not None and not self.gate.may_start():
                time.sleep(0.02)
                continue
            epoch = self._epoch
            rgb, age = self._wait_for_still_picture()
            t0 = time.monotonic()
            t_capture = t0 - (age if age != float("inf") else 0.0)
            depth, dage = self.cams.depth()
            state = self.get_state()
            if rgb is None or depth is None or state is None:
                time.sleep(0.2)
                continue
            rgb_cam, depth_cam = camera_models(self.cams)
            jpeg, sent = encode_jpeg(rgb, max_side=self.a.max_side, quality=90)
            try:
                text, lat = ask_ollama(self.a.ollama, self.a.model, jpeg, self.a.instruction,
                                       timeout=getattr(self.a, "vlm_timeout", 240.0),
                                       num_ctx=getattr(self.a, "num_ctx", 2048),
                                       num_gpu=getattr(self.a, "num_gpu", None),
                                       **({} if self.gate is None else {"abort": self.gate.must_stop}))
            except Cancelled:
                self.log.log("vlm_cut_off", reason=self.gate.reason)
                self.say(f"[vlm] cut off, the VIO goes first ({self.gate.reason})")
                continue
            except Exception as e:  # noqa: BLE001
                self.log.log("vlm_error", error=repr(e)[:300])
                self.say(f"[vlm] error: {e!r}")
                time.sleep(1.0)
                continue
            p = parse_goal(text, sent, "norm1000")
            goal, box, dist = None, None, None
            if p is not None and p.found and p.w is not None:
                box = [p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2]
                at_edge = M.box_at_edge(box)
                dist = None if at_edge else M.box_depth(depth, depth_cam, rgb_cam, box, q=getattr(self.a, "box_q", 50.0))
                if dist is not None:
                    goal = M.goal_from_box(box, dist, rgb_cam, state, standoff_m=self.a.standoff,
                                           cam_offset_frd=getattr(self.a, "cam_offset", None) or GZ_CAM_OFFSET)
                    if self.alt:  # fly at the mission altitude, not the altitude of the moment
                        goal[2] = -float(self.alt)
            with self._lock:
                dropped = epoch != self._epoch
                if not dropped:
                    acc = self.cons.add(goal)
                    if acc is not None:
                        self.goal = acc
                    self.last = dict(found=bool(p and p.found), usable=goal is not None, box=box, dist=dist, latency_s=lat,
                                     accepted=acc is not None,
                                     t_capture=t_capture, yaw_capture=getattr(state, "yaw_deg", None))
            if dropped:
                self.log.log("vlm_dropped", text=text[:300], latency_s=lat)
                self.say("[vlm] answer to a picture from before the position was lost: thrown away")
                continue
            self.log.log("vlm", text=text[:300], box=box, dist_m=dist, goal=None if goal is None else goal.tolist(),
                         accepted=None if acc is None else acc.tolist(), latency_s=lat, rgb_age_s=age)
            self.say(f"[vlm] {lat:.2f} s  found={bool(p and p.found)}  dist={dist if dist is None else round(dist, 2)}  "
                     f"goal={'-' if goal is None else np.round(goal, 1).tolist()}  accepted={acc is not None}")
            if self.a.save_frames:
                save_frame(self.a.save_frames, k, rgb, box, text)
            k += 1
            # at least 0.25 s: the control loop needs a step or two to act on this answer (start a turn, set hold)
            # before the next picture is taken
            time.sleep(max(0.25, self.a.vlm_period - (time.monotonic() - t0)))


def save_frame(d, k, rgb, box, text):
    from PIL import Image, ImageDraw
    os.makedirs(d, exist_ok=True)
    im = Image.fromarray(rgb)
    if box:
        w, h = im.size
        ImageDraw.Draw(im).rectangle([box[0] * w, box[1] * h, box[2] * w, box[3] * h], outline=(255, 0, 0), width=5)
    im.save(os.path.join(d, f"vlm_{k:04d}.jpg"), quality=85)


# ----------------------------------------------------------------------------- one control step
class Pilot:
    """What the drone does now. Settings that Gazebo's runs did not have (min_measured, yaw_rate, arrive_m, avoid_start, hold, looks) have
    their old value by default."""

    def __init__(self, a, depth_cam: M.Pinhole, hfov_deg: float = 69.0):
        self.a, self.depth_cam, self.hfov_deg, self.alt = a, depth_cam, hfov_deg, a.alt
        self.watchdog = M.DepthWatchdog()
        self.avoider = M.Avoider(max_angle_deg=a.avoid_angle, speed=a.avoid_speed, start_m=getattr(a, "avoid_start", None))
        self.seen = M.Seen(keep_s=a.remember) if getattr(a, "remember", 0) else None
        self.at: Optional[np.ndarray] = None  # arrived at this goal
        self.confirm = M.GuardConfirm(a.guard_confirm)
        self.spot: Optional[Tuple[float, float]] = None
        self.looked = M.Looked(hfov_deg, times=getattr(a, "looks", 0))
        self.new_search()

    def new_spot(self) -> None:
        """The positions have jumped: the spot to hover on is wherever the drone is now, and nobody knows where the things seen before are."""
        self.spot = None
        if self.seen is not None:
            self.seen.forget()

    def _stay(self, cmd: M.Command, s) -> M.Command:
        """hold="spot": while no horizontal speed is commanded, back to one spot. "Zero speed" alone is no
        place: the drone creeps with every small error of its speed, also towards the obstacle that stopped it (PX4's simulator,
        26 Dec 2026: from 1.2 m to 0.5 m in 15 s). The spot is where it comes to a stand by itself, 0.6 s times its speed further on (measured there); only an
        obstacle ahead sends it back to where the stop was ordered. Without one that way back led, unseen, to 0.2 m from the pole it had just passed. A jump of
        the VIO must not be flown after: the flight program calls new_spot() then, and more than 1 m cannot be a drift."""
        if getattr(self.a, "hold", "speed") != "spot":
            return cmd
        if cmd.vx or cmd.vy:
            self.spot = None
            return cmd
        if self.spot is None or math.hypot(self.spot[0] - s.north_m, self.spot[1] - s.east_m) > 1.0:
            k = 0.0 if cmd.phase == "blocked" else 0.6 * min(1.0, 0.67 / max(1e-6, math.hypot(s.vn, s.ve)))  # 0.4 m at most
            self.spot = (s.north_m + k * s.vn, s.east_m + k * s.ve)
        dn, de = self.spot[0] - s.north_m, self.spot[1] - s.east_m
        d = math.hypot(dn, de)
        if d > 0.05:
            v, y = min(0.5, 1.0 * d) / d, math.radians(s.yaw_deg)  # 0.6 and 0.25 let it drift by up to 1.2 m with strong sensor noise
            cmd.vx, cmd.vy = v * (dn * math.cos(y) + de * math.sin(y)), v * (-dn * math.sin(y) + de * math.cos(y))
        return cmd

    def new_search(self) -> None:
        a = self.a
        self.looked.forget()  # after a loss of the VIO the headings may be others
        if not a.search_yaw:
            self.searcher = None
        elif a.search == "active":
            self.searcher = M.ActiveSearcher(max_rate=a.search_yaw, hfov_deg=self.hfov_deg)
        else:
            self.searcher = M.Searcher(max_rate=a.search_yaw, **(dict(offsets=M.ROUND) if a.search == "round" else {}))

    def step(self, s, goal: Optional[np.ndarray], last: Optional[dict], depth: Optional[np.ndarray], depth_age_s: float, now: float):
        """-> (command, what the guard saw straight ahead, is the search turning the drone?)"""
        a = self.a
        arrive_m = getattr(a, "arrive_m", 0.5)
        if self.at is not None and goal is not None and math.hypot(goal[0] - self.at[0], goal[1] - self.at[1]) < 0.3:
            arrive_m += getattr(a, "leave_m", 0.0)  # once there, a little drift is no reason to set off again
        cmd = M.steer(goal, s, vmax=a.vmax, max_yaw_rate=getattr(a, "yaw_rate", 30.0), arrive_m=arrive_m)
        self.at = goal if cmd.phase == "arrived" else None
        if self.watchdog.update(depth, s.north_m, s.east_m):
            depth_age_s = float("inf")  # frozen picture: treated as no depth, the guard stops the drone
        if self.seen is not None and depth_age_s < 0.5:
            self.seen.look(depth, self.depth_cam, s, now, getattr(a, "cam_offset", None) or (0.0, 0.0, 0.0))
        kw = dict(radius_m=a.radius, stop_dist_m=a.stop_dist, ttc_s=a.ttc, att_deg=(s.roll_deg, s.pitch_deg),
                  min_measured=getattr(a, "min_measured", 0.0))
        if a.no_avoid:
            g = M.guard(depth, self.depth_cam, np.array([cmd.vx, cmd.vy, 0.0]), depth_age_s, **kw)
            g = self.confirm(g, depth)
            cmd = M.apply_guard(cmd, g)
        else:
            to_go = math.inf if goal is None else math.hypot(goal[0] - s.north_m, goal[1] - s.east_m)
            cmd, g = self.avoider.step(cmd, depth, self.depth_cam, depth_age_s, now, confirm=self.confirm, goal_m=to_go,
                                       seen=None if self.seen is None else lambda d: self.seen.ahead(s, d, a.radius), **kw)
        turning = False
        if cmd.phase == "search":
            self.looked.answer(last)
            yr, note = (0.0, cmd.note) if self.searcher is None else self.searcher.step(s.yaw_deg, now, last)
            cmd = M.Command(0, 0, M.hold_altitude(s.down_m, self.alt), yr, "search", note)
            turning = abs(yr) > 0.5
        return self._stay(cmd, s), g, turning

    def not_here(self) -> bool:
        """The search has looked in every direction and the VLM has not seen the object."""
        return self.looked.everywhere()


# ----------------------------------------------------------------------------- when not to go on
def apart_m(s, vio_ned: Optional[Sequence[float]], cam_offset: Sequence[float]) -> Optional[float]:
    """How far PX4's position and the VIO's are apart (m). The VIO says where the camera is, PX4 where the drone's centre is."""
    if vio_ned is None:
        return None
    centre = np.asarray(vio_ned, float) - M.R_ned_from_frd(s.roll_deg, s.pitch_deg, s.yaw_deg) @ np.asarray(cam_offset, float)
    return float(np.linalg.norm(centre - np.array([s.north_m, s.east_m, s.down_m])))


def askew_deg(s, vio_rpy: Sequence[float]) -> Tuple[float, float]:
    """How far PX4's directions and the VIO's (rad) are apart: (heading, which way is down), deg. PX4 knows "down" from its accelerometers; the VIO's axes are
    those of the camera at the moment when the VIO was started, or began again after a loss."""
    r, p, y = (math.degrees(v) for v in vio_rpy)
    turned = abs((y - s.yaw_deg + 180.0) % 360.0 - 180.0)
    a, b = (M.R_ned_from_frd(*rp, 0.0)[2] for rp in ((s.roll_deg, s.pitch_deg), (r, p)))  # "down", seen from the drone
    return turned, math.degrees(math.atan2(float(np.linalg.norm(np.cross(a, b))), float(a @ b)))


class Rules:
    """step() -> (what to do, why):
         go     fly on
         wait   zero speed, height as it is, forget the goal: the positions are not to be trusted at the moment
         land   order PX4 to land. Also when PX4 lands by itself already: its own landing ends, and it takes up the old
                commands again, as soon as the VIO is back (PX4 v1.17.0, 26 Dec 2026)
         leave  a person has switched PX4 to another mode: the drone is his, send nothing more"""
    PX4_LANDS = ("LAND", "RETURN_TO_LAUNCH")

    def __init__(self, lost_land_s: float = 1.0, not_ok_land_s: float = 4.0, max_breaks: int = 3, apart_m: float = 0.5, apart_s: float = 1.0,
                 turned_deg: float = 15.0, turned_s: float = 0.3, tilted_deg: float = 6.0, tilted_s: float = 1.0):
        self.lost_land_s, self.not_ok_land_s, self.max_breaks, self.apart_m, self.apart_s = lost_land_s, not_ok_land_s, max_breaks, apart_m, apart_s
        self.turned_deg, self.turned_s, self.tilted_deg, self.tilted_s = turned_deg, turned_s, tilted_deg, tilted_s
        self._not_ok_since: Optional[float] = None
        self._since = {}  # what is wrong -> since when

    def _lasts(self, what: str, wrong: bool, now: float, limit_s: float) -> bool:
        if not wrong:
            self._since.pop(what, None)
            return False
        return now - self._since.setdefault(what, now) > limit_s

    def step(self, now: float, mode: str, fresh: bool, vio_ok: bool, gone_s: float, breaks: int, apart: Optional[float] = None,
             allowed: Sequence[str] = ("OFFBOARD",), askew: Optional[Tuple[float, float]] = None) -> Tuple[str, str]:
        """apart: apart_m(). askew: askew_deg(), None while no position comes. It counts from the first position after a loss, not only when the VIO has
        proved itself again: PX4 corrects with it at once."""
        if not fresh:
            return "land", "no data from PX4"
        if mode in self.PX4_LANDS:
            return "land", f"PX4 has switched to {mode} by itself"
        if mode not in allowed:
            return "leave", f"somebody has switched PX4 to {mode}"
        if breaks > self.max_breaks:
            return "land", f"the VIO was lost or jumped {breaks} times"
        if gone_s > self.lost_land_s:
            return "land", f"no position from the VIO for {gone_s:.1f} s"
        turned, tilted = askew or (0.0, 0.0)
        if self._lasts("turned", turned > self.turned_deg, now, self.turned_s):
            return "land", f"PX4's heading and the VIO's are {turned:.0f} deg apart"
        if self._lasts("tilted", tilted > self.tilted_deg, now, self.tilted_s):
            return "land", f"what is level for the VIO is tilted by {tilted:.0f} deg"
        if not vio_ok:
            self._since.pop("apart", None)
            if self._not_ok_since is None:
                self._not_ok_since = now
            if now - self._not_ok_since > self.not_ok_land_s:
                return "land", f"the VIO's positions cannot be trusted since {now - self._not_ok_since:.0f} s"
            return "wait", "the VIO is not to be trusted at the moment"
        self._not_ok_since = None
        if self._lasts("apart", apart is not None and apart > self.apart_m, now, self.apart_s):
            return "land", f"PX4 and the VIO disagree by {apart:.1f} m"
        return "go", ""
