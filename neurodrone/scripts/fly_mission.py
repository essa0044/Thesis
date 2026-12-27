#!/usr/bin/env python3
"""The flight program of the REAL drone. [JETSON, on the host, inside `screen`]

Needs the visual odometry (VIO) running in its container (bash /ssd/Thesis/jetson/vio/nd_vslam.sh full) and, except with
--no-px4, the Pixhawk on the USB cable. Modes, in the order in which they are used:

    carry    camera (and drone) carried by hand: says what the drone would do. Never arms.  --no-px4: camera and Jetson only
    bench    drone tied down, propellers OFF: arms on the ground and commands zero speed, to take things away
    hover    PX4's own take-off, holds for --seconds, lands. With --instruction the VLM answers meanwhile
    line     straight ahead for --dist m, guard on (--avoid: also goes around)
    square   four corners of --side m, back to the start, guard on
    mission  search with the VLM, fly to the goal, land

    python scripts/fly_mission.py carry --no-px4 --instruction "the black box"
    python scripts/fly_mission.py hover --alt 0.7 --seconds 10
    python scripts/fly_mission.py mission --instruction "the black box"

Order of a flight: check of everything (GO / NO GO) -> a person presses ARM in QGroundControl (--start qgc; its EMERGENCY
STOP uses the same radio, so this also proves that it works) -> take-off by PX4 -> OFFBOARD -> landing -> motors off.
QGroundControl: click on the status word at the top left; there are ARM, DISARM (on the ground) and EMERGENCY STOP (in the air).
Ctrl+C lands. The flight goes on when the terminal or the Wi-Fi is gone.

When not to go on (neurodrone/flight.py, Rules): VIO lost or jumped -> stop, throw the goal away, search again; no position
for 1 s, more than 3 losses, PX4 and the VIO 0.5 m apart, or PX4 landing by itself -> land; a person switches PX4 to
another mode -> let go. If this program hangs or dies, neurodrone/px4_link.py lands the drone.
Everything is written to --out (default ~/nd_results/flights/<time>_<mode>): flight.jsonl, link.log, the VLM's pictures."""
import _path  # noqa: F401
import argparse
import asyncio
import math
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import numpy as np

from neurodrone import flight as F
from neurodrone import mission as M
from neurodrone import preflight as P
from neurodrone.px4_link import usb_url
from neurodrone.types import VelocityCmd
from neurodrone.vio_feed import VioFeed, VioWatch, state_from_vio
from neurodrone.vio_gate import VioGate
from neurodrone.wifi import Wifi, state as wifi_state

IN_THE_AIR = ("OFFBOARD",)


# ----------------------------------------------------------------------------- options
# A landing from 1.2 m takes 2-4 s, then 4-6 s until PX4 switches the motors off (its own simulator). When it has no height any more - VIO gone and barometer gone - it does
# not notice the ground and never does: the drone stands there with the motors near hover thrust until a person presses the emergency stop.
MOTORS_STILL_ON_S = 12.0


def arguments(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["carry", "bench", "hover", "line", "square", "mission"])
    ap.add_argument("--instruction", default=None, help='what to look for, e.g. "the black box"')
    ap.add_argument("--no-px4", action="store_true", help="carry only: camera and Jetson without the Pixhawk")
    ap.add_argument("--phone", action="store_true", help="carry only: show and read aloud on a phone what to do (neurodrone/phone.py)")
    ap.add_argument("--propellers-off", action="store_true", help="bench: you have checked that all four propellers are off")
    ap.add_argument("--start", choices=["qgc", "now"], default="qgc", help="qgc: wait until a person arms in QGroundControl; now: arm at once (simulator)")
    ap.add_argument("--wifi-off", action="store_true",
                    help="flights: the Wi-Fi goes off when you have armed and on again after the landing (once before: bash jetson/setup_flight.sh). Run it inside `screen`")
    ap.add_argument("--note", default="", help='what is special about this run, e.g. bench: "camera pulled"; goes into the log and the tables')
    ap.add_argument("--no-questions", action="store_true", help="do not ask for the tape at the end (scripts/lab_series.py asks itself)")
    ap.add_argument("--seconds", type=float, default=10.0, help="hover, bench: how long")
    ap.add_argument("--dist", type=float, default=3.0, help="line: m")
    ap.add_argument("--side", type=float, default=1.0, help="square: m")
    ap.add_argument("--alt", type=float, default=1.0, help="height of the flight (m)")
    ap.add_argument("--vmax", type=float, default=0.5, help="m/s")
    ap.add_argument("--yaw-rate", type=float, default=20.0, help="fastest turn (deg/s): turning is the hardest movement for the VIO")
    ap.add_argument("--max-time", type=float, default=None, help="land after this many s in the air (default 180; carry: end after 300)")
    ap.add_argument("--hover-s", type=float, default=3.0, help="stay this long at the goal")
    ap.add_argument("--standoff", type=float, default=1.5, help="stop this far before the target (m)")
    ap.add_argument("--search", choices=["active", "sweep", "round"], default="active",
                    help="where to look while the object is not seen: where the answers so far leave most, and towards a box that is cut off (active); from side to side (sweep); once around "
                         "(round). With the box in 24 directions, PX4's own simulator, 27 Dec 2026: found after 33, 65 and 40 s on average (results/search_directions)")
    ap.add_argument("--looks", type=int, default=2,
                    help='every direction was in so many pictures and the VLM never saw the object: "not found", land (2 = once around, about 2 minutes; 0 = search until --max-time)')
    ap.add_argument("--vlm-when", choices=["search", "always"], default=None,
                    help="search (mission, carry): the VLM is not asked again once the goal is confirmed; always (hover, bench): it computes all the time")
    g = ap.add_argument_group("guard")
    g.add_argument("--radius", type=float, default=0.8)
    g.add_argument("--stop-dist", type=float, default=1.2)
    g.add_argument("--ttc", type=float, default=2.0)
    g.add_argument("--guard-confirm", type=int, default=2)
    g.add_argument("--min-measured", type=float, default=0.2, help="less of the way ahead has a depth: stop (blank wall, too close)")
    g.add_argument("--avoid", action="store_true", help="line: go around obstacles")
    g.add_argument("--no-avoid", action="store_true", help="mission: only stop")
    g.add_argument("--avoid-angle", type=float, default=30.0)
    g.add_argument("--avoid-speed", type=float, default=0.4)
    g.add_argument("--avoid-start", type=float, default=2.5, help="go around as soon as something in the way is nearer than this (m)")
    g.add_argument("--remember", type=float, default=10.0, help="what has left the camera's view still stands there for so long (s); 0 = only the present picture counts")
    g.add_argument("--leave-m", type=float, default=0.3, help="arrived: it stays there until it is so much further from the goal than --arrive-m (m)")
    g.add_argument("--hold", choices=["spot", "speed"], default="spot", help="standing: back to the spot, or only zero speed (as in the simulated series)")
    v = ap.add_argument_group("VLM")
    v.add_argument("--ollama", default="http://127.0.0.1:11434")
    v.add_argument("--model", default="qwen3-vl:4b-instruct")
    v.add_argument("--max-side", type=int, default=896)
    v.add_argument("--num-ctx", type=int, default=2048)
    v.add_argument("--vlm-timeout", type=float, default=120.0)
    v.add_argument("--vlm-period", type=float, default=0.5)
    v.add_argument("--box-q", type=float, default=20.0, help="percentile of the depth inside the box that counts as the target's distance")
    r = ap.add_argument_group("VIO")
    r.add_argument("--min-hz", type=float, default=45.0, help="fewer positions per second: no VLM")
    r.add_argument("--no-rules", action="store_true", help="bench only: see what PX4 does alone when something fails")
    s = ap.add_argument_group("connections")
    s.add_argument("--connect", default=None, help="default: the Pixhawk's USB port, serial:///dev/ttyACM0:57600")
    s.add_argument("--sim-instance", type=int, default=None, help="PX4 simulator number (scripts/sih_world.py): shifts all ports")
    s.add_argument("--no-link", action="store_true", help=argparse.SUPPRESS)  # tests
    s.add_argument("--skip", nargs="*", default=[], help='checks to leave out, by name, e.g. --skip "battery"')
    s.add_argument("--rate", type=float, default=20.0)
    s.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.mode == "bench" and not a.propellers_off:
        ap.error("bench arms the motors: take all four propellers off, look again, then add --propellers-off")
    if a.mode == "mission" and not a.instruction:
        ap.error('mission needs --instruction "what to fly to"')
    if a.no_px4 and a.mode != "carry":
        ap.error("--no-px4 belongs to carry")
    if a.phone and a.mode != "carry":
        ap.error("--phone belongs to carry: before a flight the Wi-Fi goes off")
    if a.wifi_off and a.mode in ("carry", "bench"):
        ap.error("--wifi-off belongs to flights")
    if a.no_rules and a.mode != "bench":
        ap.error("--no-rules belongs to bench")
    if not 0.4 <= a.alt <= 3.0 or not 0.1 <= a.vmax <= 1.0:
        ap.error("--alt 0.4 to 3 m, --vmax 0.1 to 1 m/s")
    a.no_avoid = a.no_avoid or (a.mode in ("line", "square", "hover") and not a.avoid)
    a.search_yaw = a.yaw_rate if a.mode in ("mission", "carry") else 0.0
    a.vlm_when = a.vlm_when or ("search" if a.mode in ("mission", "carry") else "always")
    a.max_time = a.max_time or (300.0 if a.mode == "carry" else 180.0)
    a.arrive_m = 0.2 if a.mode in ("line", "square") else 0.5  # how close counts as there (m)
    a.consensus_need, a.consensus_window, a.consensus_tol = 2, 3, 1.5
    a.cam_offset = (0.0, 0.0, 0.0)  # read from PX4's parameters later
    k = 10 * (a.sim_instance or 0)
    a.link_port, a.flight_port, a.beat_port, a.mav_port, a.grpc_port = 17701 + k, 17702 + k, 17703 + k, 17704 + k, 50051 + (a.sim_instance or 0)
    a.sysid, a.shm_dir = 1, "/dev/shm"
    if a.sim_instance is not None:
        a.connect = a.connect or f"udpin://0.0.0.0:{14540 + a.sim_instance}"
        a.sysid, a.shm_dir = a.sim_instance + 1, f"/dev/shm/nd_sim_{a.sim_instance}"
    a.connect = a.connect or usb_url()
    a.out = os.path.abspath(os.path.expanduser(a.out or f"~/nd_results/flights/{time.strftime('%Y%m%d_%H%M%S')}_{a.mode}"))
    a.save_frames = os.path.join(a.out, "vlm")
    return a


def what_to_do(c: M.Command, s, goal) -> str:
    """carry: the drone's command, as words for the person who carries it."""
    if c.phase == "blocked":
        return f"STOP: {c.note}"
    if abs(c.yaw_rate) > (15.0 if c.phase == "fly" else 0.5):  # on the way: only from 10 degrees on, nobody walks straighter than that
        return f"turn {'right' if c.yaw_rate > 0 else 'left'} slowly ({c.note or 'towards the goal'})"
    if c.phase == "arrived":
        return "ARRIVED: here the drone would hover and land"
    if c.phase == "avoid":
        return f"walk forward and to the {'right' if c.vy > 0 else 'left'} ({c.note})"
    if c.phase == "fly":
        left = "" if goal is None else f", {math.hypot(goal[0] - s.north_m, goal[1] - s.east_m):.1f} m to go"
        return f"walk forward slowly{left}"
    return f"hold still ({c.note})"


def wants_tape(a, outcome: str) -> bool:
    """Is there a distance that only a tape can tell? Carried and flown missions: to the target. line: to the obstacle in front of which the guard held the drone until its time was up."""
    return not a.no_questions and (a.mode in ("carry", "mission") and outcome == "arrived" or a.mode == "line" and outcome == "timeout")


def ask_tape(ask, say, mode: str = "carry"):
    """At the end: the true distance (m), typed in by the person; None: not measured."""
    what = {"carry": "from the camera to the object", "line": "from the middle of the drone to the obstacle"}.get(mode, "from the middle of the drone to the nearest side of the object")
    while True:
        t = ask(f"Tape: distance {what}, in m (Enter: not measured): ").strip().replace(",", ".")
        if not t:
            return None
        try:
            v = float(t)
        except ValueError:
            say("a number, please, for example 1.62")
            continue
        return v / 100 if v > 20 else v  # typed in cm


# ----------------------------------------------------------------------------- a flight
CALL_S = 5.0  # a call to MAVSDK that takes longer does not come back


class Flight:
    """veh: neurodrone.vehicle.Px4Vehicle; cams: colour and depth; feed: the VIO (watch, position(), rpy)."""
    FINGER_S = 2.0  # between arming and take-off: his finger is still on the button

    def __init__(self, a, veh, cams, feed, log, say, gate=None):
        self.a, self.veh, self.cams, self.feed, self.log, self.say, self.gate = a, veh, cams, feed, log, say, gate
        self.rgb_cam, self.depth_cam = F.camera_models(cams)
        self.pilot = F.Pilot(a, self.depth_cam, hfov_deg=math.degrees(self.rgb_cam.hfov_rad))
        self.rules = F.Rules()
        self.state = None  # newest, also for the VLM's thread
        self.worker = None
        self.outcome, self.why = "error", ""
        self.radio = None  # neurodrone.wifi.Wifi with --wifi-off: radio(on) -> what the Wi-Fi is now
        self._radio_off = None  # the task that switches it off
        self._stop, self._pressed = None, 0
        self._breaks0 = 0
        self._armed = False  # seen armed
        self._unheard = False  # a command could not be sent
        self._ordered_up = False  # a take-off was ordered
        self.ground = 0.0  # height of the place where it stands, in the VIO's coordinates: their zero is where the camera was when the VIO was started

    def stop(self, why: str) -> None:
        self._stop, self._pressed = self._stop or why, self._pressed + 1

    async def _call(self, what: str, call, limit_s: float = CALL_S):
        try:
            return await asyncio.wait_for(call, limit_s)
        except (TimeoutError, asyncio.TimeoutError):  # two different things before Python 3.11
            raise RuntimeError(f"PX4 does not answer to: {what}") from None

    def event(self, what: str, **kw) -> None:
        self.log.log("event", what=what, **kw)

    async def _wifi(self, on: bool) -> None:
        """Nothing of the flight waits for this or depends on it."""
        try:
            state = await asyncio.wait_for(asyncio.to_thread(self.radio, on), 30)
        except Exception as e:  # noqa: BLE001
            state = repr(e)[:100]
        self.event("wifi", wanted="on" if on else "off", state=state)
        if not on and state != "disabled":
            self.say("the Wi-Fi is still on (once: bash jetson/setup_flight.sh); the flight goes on")

    async def _send(self, c: VelocityCmd) -> None:
        """A command that does not get through ends nothing here: the rules see that PX4 is silent, and land."""
        try:
            await self.veh.send_velocity(c)
        except Exception as e:  # noqa: BLE001
            if not self._unheard:
                self._unheard = True
                self.event("command not sent", error=repr(e)[:200])

    async def _look(self, allowed=IN_THE_AIR):
        """The newest state, and whether to go on."""
        s = self.state = await self.veh.get_state()
        self._armed = self._armed or s.armed
        if self._armed and not s.armed:
            return s, "land", "the motors are off (EMERGENCY STOP?)"
        if self._stop:
            return s, "land", self._stop
        w = self.feed.watch
        if self.a.no_rules:
            return s, "go", ""
        askew = F.askew_deg(s, self.feed.rpy) if w.gone_s() < 0.2 else None
        act, why = self.rules.step(time.monotonic(), s.mode, s.pos_age_s < 1.0, w.ok(), w.gone_s(), len(w.breaks) - self._breaks0,
                                   F.apart_m(s, self.feed.position(), self.a.cam_offset), allowed, askew)
        return s, act, why

    async def run(self) -> str:
        try:
            if await self._get_up():
                await self._work()
        except Exception as e:  # noqa: BLE001  whatever happens: down
            self.outcome, self.why = "error", repr(e)[:300]
            self.say(f"ERROR {self.why}")
        finally:
            if self.worker is not None:
                self.worker.stop = True
            if self.outcome == "handed over":
                await self._let_go()
            else:
                await self._come_down()
            self.event("end", outcome=self.outcome, why=self.why, n=self.state and self.state.north_m, e=self.state and self.state.east_m,
                       d=self.state and self.state.down_m)
            if self._radio_off is not None:
                await self._radio_off
                await self._wifi(True)
        return self.outcome

    async def _wait_for_a_person(self) -> bool:
        if self.a.mode == "bench":
            self.say("GO. Propellers off? Drone tied down?")
            self.say(">>> Now ARM in QGroundControl: the motors turn. Ctrl+C: no test. <<<")
        else:
            self.say("GO. Everybody out of the fly zone. In QGroundControl leave the panel behind the status word (top left) open: "
                     "EMERGENCY STOP is there while the drone flies.")
            self.say(">>> Now ARM in QGroundControl: the drone takes off 2 s later. Ctrl+C: no flight. <<<")
        self.event("waiting for arming")
        told = 0.0
        while True:
            s = self.state = await self.veh.get_state()
            if self._stop:
                self.outcome, self.why = "not started", self._stop
                return False
            if s.armed:
                break
            if not self.feed.watch.ok() and time.monotonic() - told > 5:
                told = time.monotonic()
                self.say("WAIT, do not arm: the VIO is not to be trusted at the moment")
            await asyncio.sleep(0.05)
        self.event("armed by a person")
        if self.radio is not None:
            self._radio_off = asyncio.create_task(self._wifi(False))
        t0 = time.monotonic()
        while time.monotonic() - t0 < self.FINGER_S:
            s, act, why = await self._look(("HOLD", "READY"))
            if not s.armed:
                act, why = "land", "disarmed again"
            if act != "go":
                self.outcome, self.why = "not started", why
                return False
            await asyncio.sleep(0.05)
        return True

    async def _on_the_ground(self) -> bool:
        """PX4 arms in HOLD only. After a flight it is back in OFFBOARD, on the ground, and would refuse without a word to the person."""
        t0 = time.monotonic()
        while (await self.veh.get_state()).mode != "HOLD":
            if time.monotonic() - t0 > 10:
                self.outcome, self.why = "not started", "PX4 does not go to HOLD"
                return False
            await self._hold_mode()
            await asyncio.sleep(0.5)
        return True

    async def _hold_mode(self) -> None:
        try:
            await asyncio.wait_for(self.veh.ready_to_arm(), 2.0)
        except Exception as e:  # noqa: BLE001
            self.event("hold refused", error=repr(e)[:200])

    async def _get_up(self) -> bool:
        self._breaks0 = len(self.feed.watch.breaks)
        if not await self._on_the_ground():
            return False
        if self.a.start == "qgc":
            if not await self._wait_for_a_person():
                return False
        else:
            await self.veh.arm(wait_s=40.0)
        self._breaks0 = len(self.feed.watch.breaks)
        self.state = await self.veh.get_state()
        self.ground = self.state.alt_m
        self.pilot.alt = self.ground + self.a.alt
        self.say(f"take-off to {self.a.alt} m")
        self.event("takeoff", alt=self.a.alt, ground=round(self.ground, 3))
        self._ordered_up = True
        await self._call("take-off", self.veh.takeoff(self.a.alt))
        t0 = time.monotonic()
        while True:
            s, act, why = await self._look(("TAKEOFF", "HOLD", "READY"))
            if act == "wait":
                act = "land"  # during the take-off there is nothing to wait for
            if act == "go" and time.monotonic() - t0 > 20:
                act, why = "land", "the take-off took more than 20 s"
            if act != "go":
                return self._give_up(act, why)
            if s.alt_m - self.ground >= 0.9 * self.a.alt:
                break
            await asyncio.sleep(0.05)
        await self._call("OFFBOARD", self.veh.start_offboard())
        t0 = time.monotonic()
        while True:
            s, act, why = await self._look(("TAKEOFF", "HOLD", "OFFBOARD"))
            if act not in ("go", "wait"):
                return self._give_up(act, why)
            if s.mode == "OFFBOARD":
                break
            if time.monotonic() - t0 > 4:
                return self._give_up("land", "PX4 did not switch to OFFBOARD")
            await self._send(VelocityCmd())
            await asyncio.sleep(0.05)
        self.event("offboard")
        return True

    def _give_up(self, act: str, why: str) -> bool:
        self.outcome, self.why = ("handed over" if act == "leave" else "aborted"), why
        self.say(f"{'LETTING GO' if act == 'leave' else 'LANDING'}: {why}")
        return False

    def _corners(self, s):
        """line, square: points in PX4's coordinates, from the place and heading at the start."""
        y = math.radians(s.yaw_deg)
        pts = {"line": [(self.a.dist, 0)], "square": [(self.a.side, 0), (self.a.side, self.a.side), (0, self.a.side), (0, 0)]}.get(self.a.mode, [])
        return [np.array([s.north_m + f * math.cos(y) - r * math.sin(y), s.east_m + f * math.sin(y) + r * math.cos(y), -self.pilot.alt]) for f, r in pts]

    def _not_here(self) -> str:
        return f"looked in every direction, {self.a.instruction} is not here"

    def _ask_the_vlm(self):
        w = self.worker = F.VlmWorker(self.a, self.cams, lambda: self.state, self.log, gate=self.gate, say=self.say)
        w.alt = self.pilot.alt
        w.release_t = time.monotonic() + F.SETTLE_S  # a picture from before the first control step does not count for the search
        w.start()
        return w

    async def _work(self) -> None:
        a, pilot = self.a, self.pilot
        s = self.state
        points = self._corners(s)
        w = self._ask_the_vlm() if a.instruction else None
        t_start, t_print, arrived, waiting = time.monotonic(), 0.0, None, False
        while True:
            t0 = time.monotonic()
            s, act, why = await self._look()
            if act in ("leave", "land"):
                self._give_up(act, why)
                return
            if t0 - t_start > a.max_time:
                self.outcome, self.why = "timeout", f"{a.max_time:.0f} s in the air"
                self.say("LANDING: time is up")
                return
            if a.mode == "hover" and t0 - t_start > a.seconds:
                self.outcome = "done"
                self.say("done - landing")
                return
            depth, dage = self.cams.depth()
            if act == "wait":
                if not waiting:
                    waiting = True
                    self.event("vio lost", why=self.feed.watch.breaks[-1][1] if self.feed.watch.breaks else why)
                    self.say(f"STOP: {why}" + ("; the goal is thrown away" if a.mode == "mission" else ""))
                    if points:
                        self.outcome, self.why = "aborted", "the VIO was lost: the points of this test are no longer where they were"
                        self.say(f"LANDING: {self.why}")
                        return
                    pilot.new_search()
                if w is not None:
                    w.forget()
                cmd, g, turning = M.Command(0, 0, 0, 0, "wait", why), None, True
            else:
                if waiting:  # the height may have jumped as well: stay at the height we have now
                    waiting = False
                    pilot.alt = -s.down_m
                    if w is not None:
                        w.forget()
                        w.alt = pilot.alt
                    pilot.new_spot()
                    self.event("vio back", alt=pilot.alt)
                    self.say("the VIO is back" + (": searching again" if a.mode == "mission" else ""))
                goal = points[0] if points else (w.goal if a.mode == "mission" and w is not None else None)
                cmd, g, turning = pilot.step(s, goal, None if w is None else w.last, depth, dage, time.monotonic())
                if a.mode == "hover":
                    cmd.phase, cmd.note = "hover", ""
                if a.mode == "mission" and pilot.not_here():
                    self.outcome, self.why = "not found", self._not_here()
                    self.say(f"LANDING: {self.why}")
                    return
            if w is not None:
                if w.hold and not turning:
                    w.release_t = time.monotonic() + F.SETTLE_S
                w.hold = turning
            await self._send(VelocityCmd(cmd.vx, cmd.vy, cmd.vz, cmd.yaw_rate))
            self._note(s, cmd, g, dage, points[0] if points else None if w is None else w.goal)
            if cmd.phase == "arrived":
                arrived = arrived or time.monotonic()
                if time.monotonic() - arrived > (a.hover_s if a.mode == "mission" else 1.0):
                    arrived = None
                    if a.mode == "mission":
                        self.outcome = "arrived"
                        self.say("ARRIVED - landing")
                        return
                    points.pop(0)
                    self.event("point reached", left=len(points))
                    if not points:
                        self.outcome = "done"
                        self.say("done - landing")
                        return
            else:
                arrived = None
            if time.monotonic() - t_print > 1.0:
                t_print = time.monotonic()
                ahead = "" if g is None else f" ahead={g.dist_ahead_m:.1f} m"
                self.say(f"[ctl] {cmd.phase:8s} pos=({s.north_m:+.1f},{s.east_m:+.1f},{-s.down_m:.1f}) yaw={s.yaw_deg:+.0f} "
                         f"v=({cmd.vx:.2f},{cmd.vy:+.2f}){ahead} {cmd.note}")
            await asyncio.sleep(max(0.0, 1.0 / a.rate - (time.monotonic() - t0)))

    def _note(self, s, cmd, g, dage, goal) -> None:
        p = self.feed.position()
        self.log.log("ctl", phase=cmd.phase, note=cmd.note, mode=s.mode, armed=s.armed, vx=cmd.vx, vy=cmd.vy, vz=cmd.vz, yaw_rate=cmd.yaw_rate,
                     n=s.north_m, e=s.east_m, d=s.down_m, vn=s.vn, ve=s.ve, yaw=s.yaw_deg, roll=s.roll_deg, pitch=s.pitch_deg, vio=p,
                     vio_rpy=[round(math.degrees(v), 2) for v in self.feed.rpy],
                     apart=F.apart_m(s, p, self.a.cam_offset), vio_ok=self.feed.watch.ok(), breaks=len(self.feed.watch.breaks),
                     depth_age=None if math.isinf(dage) else round(dage, 3), depth_frozen=self.pilot.watchdog.frozen,
                     guard_dist=None if g is None or math.isinf(g.dist_ahead_m) else round(g.dist_ahead_m, 3),
                     guard_blocked=None if g is None else g.blocked, guard_reason=None if g is None else g.reason, battery=s.battery_frac,
                     goal=None if goal is None else [float(v) for v in goal])

    async def _let_go(self) -> None:
        """A person has the drone. The positions go on (px4_link.py); wait until it is on the ground."""
        self.veh.release()
        self.event("let go", mode=self.state.mode)
        self.say(f"PX4 is in {self.state.mode}: the drone is yours. This program sends nothing more, only the positions go on. "
                 "Land with QGroundControl.")
        pressed = self._pressed
        while True:
            s = self.state = await self.veh.get_state()
            if not s.armed:
                self.say("motors off")
                return
            if s.pos_age_s > 10.0:
                self._no_contact()
                return
            if self._pressed > pressed:
                self.say("this program ends; the positions go on until the motors are off")
                return
            await asyncio.sleep(0.2)

    def _no_contact(self) -> None:
        self.event("no contact")
        self.say("no contact with PX4 any more (cable?): it lands by itself; if it does not: EMERGENCY STOP in QGroundControl")

    async def _come_down(self) -> None:
        """Order the landing until PX4 does it, and wait until the motors are off."""
        t0, ordered, landed_by_us, told = time.monotonic(), -1e9, False, time.monotonic()
        s = self.state = await self.veh.get_state()
        if not s.armed:
            if self._ordered_up:
                await self._hold_mode()  # PX4 remembers TAKEOFF or OFFBOARD: the next arming, by whomever and for whatever, would make it fly
            return
        if not self._ordered_up or s.alt_m - self.ground < 0.1:  # still on the floor: motors off at once. PX4 refuses this order in the air
            self.event("disarm", why=self.why)
            try:
                await asyncio.wait_for(self.veh.disarm(), 1.0)
                ordered = time.monotonic()
            except Exception as e:  # noqa: BLE001
                self.event("disarming refused", error=repr(e)[:200])
        self.event("landing", why=self.why or self.outcome)
        while True:
            now = time.monotonic()
            s = self.state = await self.veh.get_state()
            if not s.armed:
                self.event("motors off", after_s=round(now - t0, 1))
                self.say(f"on the ground, motors off ({now - t0:.0f} s)")
                await self._hold_mode()
                return
            if s.pos_age_s > 10.0:
                self._no_contact()
                return
            if s.mode == "LAND":
                landed_by_us = True
            elif landed_by_us and s.mode not in ("OFFBOARD", "TAKEOFF", "RETURN_TO_LAUNCH"):
                self.outcome, self.why = "handed over", f"somebody has switched PX4 to {s.mode} during the landing"
                await self._let_go()
                return
            if (s.mode != "LAND" or ordered < 0) and now - ordered > 1.5:  # once also when PX4 lands by itself already
                ordered = now
                try:
                    await asyncio.wait_for(self.veh.land(), 1.0)
                except Exception as e:  # noqa: BLE001
                    self.event("landing refused", error=repr(e)[:200])
            if now - told > MOTORS_STILL_ON_S:
                told = now
                self.say(f"the motors are still on, {now - t0:.0f} s after the order to land. If the drone stands on the ground, or if something is wrong: EMERGENCY STOP in QGroundControl")
            await asyncio.sleep(0.05)

    async def bench(self) -> None:
        """Propellers off, tied down: OFFBOARD at zero speed on the ground, so that things can be taken away."""
        if not await self._on_the_ground():
            return
        if self.a.start == "qgc":
            if not await self._wait_for_a_person():
                return
        self._breaks0 = len(self.feed.watch.breaks)
        await self._call("OFFBOARD", self.veh.start_offboard())
        if self.a.start == "now":
            await self.veh.arm(wait_s=40.0)
        self.event("bench")
        self.say("the motors turn. Now take something away (list: jetson/README.md, stage 5). DISARM in QGroundControl ends the test.")
        t0, last, over, ordered, pressed = time.monotonic(), None, None, False, 0
        while True:
            s, act, why = await self._look(("OFFBOARD", "HOLD", "TAKEOFF", "READY") if time.monotonic() - t0 < 3 else IN_THE_AIR)
            now = (s.mode, s.armed, self.feed.watch.ok())
            if now != last:
                last = now
                self.event("bench state", mode=s.mode, armed=s.armed, vio_ok=now[2], t=round(time.monotonic() - t0, 2))
                self.say(f"{time.monotonic() - t0:6.1f} s  PX4: {s.mode}, motors {'ON' if s.armed else 'OFF'}, VIO {'ok' if now[2] else 'NOT ok'}")
            if not s.armed and time.monotonic() - t0 > 2:
                self.outcome, self.why = "done", "motors off"
                await self._hold_mode()
                return
            if over is not None and (s.pos_age_s > 10.0 or self._pressed > pressed):
                self.outcome, self.why = "done", over if self._pressed > pressed else f"{over}; no contact any more"
                self.event("bench left", why=self.why)
                self.say("this test ends here, but the motors may still be on: DISARM in QGroundControl")
                return
            if over is None and (act == "land" or time.monotonic() - t0 > self.a.seconds):
                over, pressed = why or "time is up", self._pressed
                self.event("bench over", why=over, t=round(time.monotonic() - t0, 2))
                self.say(f"{time.monotonic() - t0:6.1f} s  LAND ordered: {over}. On the bench the motors go on: press DISARM in QGroundControl.")
            if over is not None:
                if s.mode != "LAND" or not ordered:  # once also when PX4 went there by itself: else the link takes this program for dead
                    ordered = True
                    try:
                        await asyncio.wait_for(self.veh.land(), 1.0)
                    except Exception as e:  # noqa: BLE001
                        self.event("landing refused", error=repr(e)[:200])
                    await asyncio.sleep(0.5)
            else:
                await self._send(VelocityCmd())
            await asyncio.sleep(0.05)

    async def carry(self, get_state) -> None:
        """Nothing is sent. get_state: from PX4 or, without one, from the VIO alone."""
        a, pilot = self.a, self.pilot
        self.state = await get_state()
        pilot.alt = -self.state.down_m
        w = self._ask_the_vlm() if a.instruction else None
        t_start, t_print, arrived, waiting, told = time.monotonic(), 0.0, None, False, ""
        while not self._stop and time.monotonic() - t_start < a.max_time:
            t0 = time.monotonic()
            s = self.state = await get_state()
            depth, dage = self.cams.depth()
            pilot.alt = -s.down_m  # nobody holds a height by hand
            if w is not None:
                w.alt = pilot.alt
            if not self.feed.watch.ok():
                if not waiting:
                    waiting = True
                    self.event("vio lost", why=self.feed.watch.breaks[-1][1] if self.feed.watch.breaks else "")
                    pilot.new_search()
                if w is not None:
                    w.forget()
                cmd, g, turning = M.Command(0, 0, 0, 0, "blocked", "the VIO is not to be trusted at the moment"), None, True
            else:
                if waiting:
                    waiting = False
                    self.event("vio back")
                    if w is not None:
                        w.forget()
                cmd, g, turning = pilot.step(s, None if w is None else w.goal, None if w is None else w.last, depth, dage, time.monotonic())
            if w is not None:
                if w.hold and not turning:
                    w.release_t = time.monotonic() + F.SETTLE_S
                w.hold = turning
            self._note(s, cmd, g, dage, None if w is None else w.goal)
            if w is not None and pilot.not_here():
                self.outcome, self.why = "not found", self._not_here()
                break
            text = what_to_do(cmd, s, None if w is None else w.goal)
            if text.split("(")[0] != told or time.monotonic() - t_print > 2.0:
                told, t_print = text.split("(")[0], time.monotonic()
                self.say(f">> {text}")
            if cmd.phase == "arrived":
                arrived = arrived or time.monotonic()
                if time.monotonic() - arrived > a.hover_s:
                    self.outcome = "arrived"
                    break
            else:
                arrived = None
            await asyncio.sleep(max(0.0, 1.0 / a.rate - (time.monotonic() - t0)))
        else:
            self.outcome, self.why = "stopped", self._stop or "time is up"
        if w is not None:
            w.stop = True
        s = self.state
        self.event("end", outcome=self.outcome, why=self.why, n=s.north_m, e=s.east_m, d=s.down_m)
        self.say(f"{self.outcome.upper()}: " + (f"{self.why}; " if self.outcome == "not found" else "") + f"at ({s.north_m:+.2f}, {s.east_m:+.2f}) m from the start")


# ----------------------------------------------------------------------------- before the flight
def limits(a) -> dict:
    return {**P.LIMITS, "vio_hz": a.min_hz}


def open_feed(a, gate) -> VioFeed:
    try:
        return VioFeed(port=a.flight_port, watch=VioWatch(), gate=gate)
    except OSError as e:
        raise SystemExit(f"another flight program is still there ({e}). Look: pgrep -af fly_mission    End it: pkill -9 -f fly_mission") from None


def _ram_free_mb() -> float:
    try:
        with open("/proc/meminfo") as f:
            return next(int(x.split()[1]) for x in f if x.startswith("MemAvailable")) / 1024.0
    except (OSError, StopIteration):
        return float("nan")


async def facts(a, veh, cams, feed, say) -> dict:
    """5 s of looking, then one question to the VLM."""
    pos, stamps, t0 = [], [], time.monotonic()
    n0 = feed.n
    last_n, gap, t_last = feed.n, 0.0, time.monotonic()
    while time.monotonic() - t0 < 5.0:
        if feed.n != last_n:
            gap, t_last, last_n = max(gap, time.monotonic() - t_last), time.monotonic(), feed.n
            pos.append(feed.position())
            stamps.append(feed.lag_s)
        await asyncio.sleep(0.004)
    gap = max(gap, time.monotonic() - t_last)
    p = np.array(pos) if pos else np.zeros((1, 3))
    f = dict(vio_hz=(feed.n - n0) / (time.monotonic() - t0), vio_gap=gap, vio_ok=feed.watch.ok(), vio_lag_ms=1000 * float(np.median(stamps)) if stamps else float("inf"),
             vio_still_m=float(np.linalg.norm(p - p.mean(0), axis=1).max()) if pos else float("inf"))
    depth, dage = cams.depth()
    f.update(color_age=cams.rgb()[1], depth_age=dage,
             measured=None if depth is None else M.measured_share(depth, F.camera_models(cams)[1], np.array([1.0, 0, 0]), a.radius))
    f.update(px4=None, mode="", apart=None, askew=None, params=None, ev_delay=None, cam_offset=None, fence=None, battery=None, px4_log=None)
    if veh is not None:
        from px4_params import PROFILES, compare
        cur = await veh.read_params()
        num = {k: v for k, (_t, v) in cur.items()}
        a.cam_offset = tuple(float(num.get(f"EKF2_EV_POS_{x}", 0.0)) for x in "XYZ")
        both = []  # PX4 and the VIO side by side, for a second
        for _ in range(20):
            s = await veh.get_state()
            if feed.position() is not None:
                both.append((F.apart_m(s, feed.position(), a.cam_offset), *F.askew_deg(s, feed.rpy)))
            await asyncio.sleep(0.05)
        apart, turned, tilted = np.median(both, 0) if both else (None, None, None)
        rows = [r for prof in ("vio", "failsafe") for r in compare(prof, cur) if r[0] not in ("EKF2_EV_DELAY", "MAV_USEHILGPS", "EKF2_REQ_NSATS")]
        f.update(px4=s.pos_age_s < 2.0, mode=s.mode, apart=None if apart is None else float(apart),
                 askew=None if turned is None else (float(turned), float(tilted)), params=rows, ev_delay=num.get("EKF2_EV_DELAY"),
                 cam_offset=a.cam_offset, fence=num.get("GF_ACTION") == 5 and (num.get("GF_MAX_HOR_DIST") or 0) > 0, battery=veh.battery(),
                 px4_log=None if "SDLOG_PROFILE" not in num else bool(int(num["SDLOG_PROFILE"]) & 128))
    f.update(vlm_s=None, vlm_text="")
    if a.instruction:
        rgb, _ = cams.rgb()
        from neurodrone.vlm import encode_jpeg
        try:
            jpeg = (await asyncio.to_thread(encode_jpeg, rgb, a.max_side, 90))[0]
            say("asking the VLM once (the first answer after a start takes longer) ...")
            text, lat = await asyncio.to_thread(F.ask_ollama, a.ollama, a.model, jpeg, a.instruction, a.vlm_timeout, a.num_ctx)
            f.update(vlm_s=lat, vlm_text=" ".join(text.split()))
        except Exception as e:  # noqa: BLE001
            f.update(vlm_text=repr(e)[:200])
    f.update(ram_free_mb=_ram_free_mb(), disk_free_gb=shutil.disk_usage(a.out).free / 1e9, wifi=wifi_state() == "enabled", wifi_goes_off=a.wifi_off,
             priority=os.path.exists("/etc/systemd/system/ollama.service.d/nd-priority.conf"))
    return f


# ----------------------------------------------------------------------------- everything together
def start_link(a, say):
    """neurodrone/px4_link.py as a process of its own that outlives this one."""
    log = os.path.join(a.out, "link.log")
    cmd = [sys.executable, "-m", "neurodrone.px4_link", "--connect", a.connect, "--grpc-port", str(a.grpc_port), "--mav-port", str(a.mav_port),
           "--vio-port", str(a.link_port), "--beat-port", str(a.beat_port), "--sysid", str(a.sysid), "--log", log]
    p = subprocess.Popen(cmd, cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True, text=True)
    line = p.stdout.readline().strip()
    if line != "READY":
        p.wait()
        tail = "".join(open(log).readlines()[-3:]) if os.path.exists(log) else ""
        raise SystemExit(f"no connection to the Pixhawk ({a.connect}). {tail}\nIs the USB cable in? Is another program using it "
                         "(pgrep -af px4_link; px4_params.py, vio_check.py, QGroundControl on this cable)?")
    return p


LIMIT = "COM_DISARM_PRFLT"


async def limit_back(veh, say) -> None:
    """PX4 switches the motors off when they have been on for 10 s without a take-off. bench must switch this off, and what is done to the program
    there (killed, cable pulled) keeps it from switching it on again. So every start of this program looks as well."""
    try:
        if await asyncio.wait_for(veh.get_param(LIMIT), 10.0) < 0:
            await asyncio.wait_for(veh.set_param(LIMIT, 10.0), 10.0)
            say(f"{LIMIT} is back at 10 s (off only for bench tests)")
    except Exception:  # noqa: BLE001
        say(f"no contact with the Pixhawk: {LIMIT} stays off (motors that are on without a take-off stay on) until the next start of this program sets it back")


def outside_say(log):
    lock = threading.Lock()

    def say(text):
        log.log("say", text=text)
        with lock:
            try:
                print(text, flush=True)
            except OSError:
                pass  # the terminal is gone; the flight goes on
    return say


def start_record(a) -> dict:
    """The first line of every log: with which options and which version of the program."""
    from neurodrone.telemetry import program_version
    return dict(argv=sys.argv, settings=dict(vars(a)), version=program_version())


async def main_async(a) -> int:
    from neurodrone.bridge_camera import BridgeCameras
    from neurodrone.telemetry import JsonlLogger
    os.makedirs(a.out, exist_ok=True)
    log = JsonlLogger(os.path.join(a.out, "flight.jsonl"))
    say = outside_say(log)
    if a.phone:
        from neurodrone import phone
        phone.attach()
    log.log("start", **start_record(a))
    say(f"{a.mode}: logs in {a.out}")
    gate = VioGate(min_hz=a.min_hz)
    feed = open_feed(a, gate)
    cams = BridgeCameras(a.shm_dir)
    cams.wait()
    link = veh = None
    try:
        if not a.no_px4:
            from neurodrone.vehicle import Px4Vehicle
            link = start_link(a, say)
            veh = Px4Vehicle(link_beat_port=a.beat_port, grpc_port=a.grpc_port)
            await veh.connect()
            await veh.set_indoor_origin()
            await limit_back(veh, say)
            await asyncio.sleep(2.0)
        f = await facts(a, veh, cams, feed, say)
        log.log("facts", **{k: v for k, v in f.items() if k != "params"}, params=[r[:4] for r in f["params"] or []])
        checks = P.judge(f, a.mode, vlm=bool(a.instruction), lim=limits(a))
        bad = [c for c in checks if c.level == "NO" and c.name not in a.skip]
        for c in checks:
            say(f"  {'ok  ' if c.level == 'ok' else 'WARN' if c.level == 'warn' else 'SKIP' if c.name in a.skip else 'NO  '} {c.name}: {c.text}")
        log.log("checks", checks=[vars(c) for c in checks], skipped=a.skip)
        if bad:
            say("NO GO: " + ", ".join(c.name for c in bad))
            log.log("event", what="no go", names=[c.name for c in bad])
            return 1
        fl = Flight(a, veh, cams, feed, log, say, gate=gate)
        fl.radio = Wifi() if a.wifi_off else None
        loop = asyncio.get_running_loop()
        if sys.platform != "win32":
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, fl.stop, "stopped by hand")
            signal.signal(signal.SIGHUP, signal.SIG_IGN)  # the terminal or the Wi-Fi is gone: fly on
        if a.mode == "carry":
            async def from_vio():
                return state_from_vio(feed)
            await fl.carry(veh.get_state if veh is not None else from_vio)
        elif a.mode == "bench":
            await veh.set_param(LIMIT, -1.0)
            try:
                await fl.bench()
            finally:
                await limit_back(veh, say)
            log.log("event", what="end", outcome=fl.outcome, why=fl.why)
        else:
            await fl.run()
        say(f"outcome: {fl.outcome}{' - ' + fl.why if fl.why else ''}")
        if wants_tape(a, fl.outcome) and sys.stdin.isatty():
            log.log("tape", target_m=await asyncio.to_thread(ask_tape, input, say, a.mode))
        return 0 if fl.outcome in ("done", "arrived") else 3
    finally:
        if veh is not None:
            await veh.close()
        feed.close()
        if link is not None:
            try:
                link.wait(timeout=3)
            except subprocess.TimeoutExpired:
                say("the link to PX4 stays until the drone is on the ground and disarmed")
        log.close()


def main(argv=None) -> int:
    a = arguments(argv)
    try:
        return asyncio.run(main_async(a))
    except (TimeoutError, asyncio.TimeoutError) as e:  # two different things before Python 3.11
        print(f"NO GO: {e or 'no answer from PX4'}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
