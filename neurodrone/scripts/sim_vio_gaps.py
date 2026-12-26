#!/usr/bin/env python3
"""What happens to the drone when the visual odometry (VIO) is late, missing or lost? PX4's own simulator, no Gazebo.

    bash sim/run_vio_gaps.sh                 # builds PX4 once, then flies every case below
    python scripts/sim_vio_gaps.py --case hover_late --instance 0 --px4 ~/px4-sih --out results/sim_vio_gaps

PX4 v1.17 flies the simulated quadrotor (SIH) on external vision ONLY, with the parameters the real drone gets
(scripts/px4_params.py --profile vio: no GPS, no compass, no barometer unless the case says so). The "VIO" is the
simulator's true pose + noise, sent like MAVROS sends it (VISION_POSITION_ESTIMATE, no reset counter) at --vio-hz,
--vio-delay-ms late. The flight commands come from the thesis code itself (neurodrone.vehicle, neurodrone.mission).
Then the VIO is disturbed on purpose:

  late   poses are missing for T s, afterwards the VIO is right again (the GPU was busy, tracking went on)
  lost   poses are missing for T s, afterwards the VIO goes on from where it stopped: whatever the drone moved
         meanwhile is missing for good (visual tracking lost; cuVSLAM publishes nothing while it is lost)

Cases:
  hover_late, hover_lost   hovering as in the search, zero speed commanded
  fly_late                 0.5 m/s towards a goal 8 m away
  delay, rate              the VIO gets later than PX4 was told; fewer poses per second
  turn                     half a turn on the spot and back; --cam: the VIO reports the camera's place, not the centre's
  jump                     the VIO's position jumps by --jump m from one pose to the next and stays there
  end                      something stops for good (--fail): which failsafe, how far until the drone is on the ground
      vio           the VIO stops, the program does not notice (--land-after: it does, and lands)
      vio+program   the VIO stops and the program hangs; MAVSDK goes on repeating the last command
      jetson        everything stops at once
      program       the program hangs while it flies forward at 0.5 m/s; the VIO goes on, MAVSDK repeats the last command
      killed        the same, but Linux ended the program (kill -9)
Truth = the simulator's own state, 200 Hz. The simulator's motion sensor noise is white and strong (0.5-1.7 m/s^2,
0.03-0.14 rad/s per sample), there is no wind and no wall: the numbers show the mechanism and the order of size, the
real drone's are measured in stage 6."""
import _path  # noqa: F401
import argparse
import asyncio
import functools
import json
import math
import multiprocessing as mp
import os
import queue
import random
import subprocess
import sys
import threading
import time

import numpy as np

from neurodrone import mission as M
from neurodrone.types import VelocityCmd

AIRFRAME = 10099
PX4_MODES = {1: "MANUAL", 2: "ALTCTL", 3: "POSCTL", 4: "AUTO", 5: "ACRO", 6: "OFFBOARD", 7: "STABILIZED"}
PX4_AUTO = {1: "READY", 2: "TAKEOFF", 3: "HOLD", 4: "MISSION", 5: "RTL", 6: "LAND", 8: "FOLLOW", 9: "PRECLAND"}


# ----------------------------------------------------------------------------- the simulated VIO (own process)
def euler(q):
    w, x, y, z = q
    return (math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)),
            math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x)))),
            math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def rot(r, p, y):
    """Body (forward, right, down) -> NED."""
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def vio_process(inst, cmds, stop, path, hz, delay_ms, noise_m, noise_deg, seed, cam=(0.0, 0.0, 0.0)):
    """Truth in (HIL_STATE_QUATERNION), VISION_POSITION_ESTIMATE out. Writes the truth and the events to `path`."""
    os.environ["MAVLINK20"] = "1"
    from pymavlink import mavutil
    rng = np.random.default_rng(seed)
    gt = mavutil.mavlink_connection(f"udpin:127.0.0.1:{19410 + inst}")
    out = mavutil.mavlink_connection(f"udpout:127.0.0.1:{14280 + inst}", source_system=1, source_component=197)
    truth, events, sent = [], [], []
    ref = None
    offset = np.zeros(3)
    last_pose = None
    gap_until, gap_kind, gap_start_pose = -1.0, None, None
    delay = delay_ms / 1000.0
    cam = np.asarray(cam, float)  # the VIO reports the camera's position, not the drone's centre
    period = 1.0 / hz
    next_tick = time.monotonic()
    pending = []  # (send time, pose)
    cur = None
    while not stop.is_set():
        m = gt.recv_match(type="HIL_STATE_QUATERNION", blocking=True, timeout=0.002)
        now = time.monotonic()
        if m is not None:
            if ref is None:
                ref = (m.lat, m.lon, m.alt)
            n = (m.lat - ref[0]) * 1e-7 * 111194.93
            e = (m.lon - ref[1]) * 1e-7 * 111194.93 * math.cos(math.radians(ref[0] * 1e-7))
            d = -(m.alt - ref[2]) * 1e-3
            r, p, y = euler(m.attitude_quaternion)
            cur = np.array([n, e, d, r, p, y])
            truth.append((now, n, e, d, m.vx / 100.0, m.vy / 100.0, m.vz / 100.0, r, p, y))
        try:
            while True:
                c = cmds.get_nowait()
                if "gap" in c:
                    gap_until = now + c["gap"] if c["gap"] is not None else float("inf")
                    gap_kind = c["kind"]
                    gap_start_pose = None if last_pose is None else last_pose.copy()
                    events.append(dict(t=now, **c))
                if "delay_ms" in c:
                    delay = c["delay_ms"] / 1000.0
                    events.append(dict(t=now, **c))
                if "hz" in c:
                    period = 1.0 / c["hz"]
                    events.append(dict(t=now, **c))
                if "jump" in c:
                    offset = offset + np.array([c["jump"], 0.0, 0.0])
                    events.append(dict(t=now, **c))
                if "note" in c:
                    events.append(dict(t=now, note=c["note"]))
        except queue.Empty:
            pass
        if cur is not None and now >= next_tick:
            next_tick = max(next_tick + period, now - period)
            if now >= gap_until and gap_kind is not None:
                if gap_kind == "lost" and gap_start_pose is not None:  # goes on from the last pose it knew
                    offset = gap_start_pose[:3] - cur[:3]
                gap_kind = None
                events.append(dict(t=now, gap_end=True, offset=offset.tolist()))
            if gap_kind is None:
                pose = cur.copy()
                pose[:3] += offset + rot(*cur[3:]) @ cam - cam + rng.normal(0, noise_m, 3)  # zero where it started
                pose[3:] += np.radians(rng.normal(0, noise_deg, 3))
                last_pose = np.concatenate([cur[:3] + offset, cur[3:]])
                pending.append((now + delay, now, pose))
        while pending and pending[0][0] <= now:
            _, t_cap, q = pending.pop(0)
            cov = [float("nan")] * 21  # unknown: PX4 then uses EKF2_EVP_NOISE / EKF2_EVA_NOISE
            out.mav.vision_position_estimate_send(int(t_cap * 1e6), *[float(v) for v in q], cov, 0)
            sent.append(now)
    np.savez_compressed(path, truth=np.array(truth), sent=np.array(sent), events=json.dumps(events))


# ----------------------------------------------------------------------------- what PX4 says (ground-station link)
class Watcher(threading.Thread):
    """Plays the ground station: heartbeat, and logs PX4's mode, its position estimate and its messages."""

    def __init__(self, inst):
        super().__init__(daemon=True)
        os.environ["MAVLINK20"] = "1"
        from pymavlink import mavutil
        self.mavutil = mavutil
        self.c = mavutil.mavlink_connection(f"udpout:127.0.0.1:{18570 + inst}", source_system=255)
        self.est, self.modes, self.texts, self.armed, self.landed = [], [], [], None, None
        self.air = []  # (when it was told, 1 on the ground / 2 in the air / 3 taking off / 4 landing)
        self.stop = False

    def run(self):
        hb = 0.0
        while not self.stop:
            now = time.monotonic()
            if now - hb > 0.5:
                self.c.mav.heartbeat_send(self.mavutil.mavlink.MAV_TYPE_GCS, self.mavutil.mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0)
                hb = now
            m = self.c.recv_match(blocking=True, timeout=0.1)
            if m is None:
                continue
            now, k = time.monotonic(), m.get_type()
            if k == "LOCAL_POSITION_NED":
                self.est.append((now, m.x, m.y, m.z, m.vx, m.vy, m.vz))
            elif k == "HEARTBEAT" and m.get_srcComponent() == 1:
                cm = m.custom_mode
                main, sub = (cm >> 16) & 0xFF, (cm >> 24) & 0xFF
                name = PX4_MODES.get(main, str(main)) + (":" + PX4_AUTO.get(sub, str(sub)) if main == 4 else "")
                self.armed = bool(m.base_mode & 128)
                if not self.modes or self.modes[-1][1] != (name, self.armed):
                    self.modes.append((now, (name, self.armed)))
            elif k == "STATUSTEXT":
                self.texts.append((now, m.text))
            elif k == "EXTENDED_SYS_STATE":
                if self.landed != m.landed_state:
                    self.air.append((now, m.landed_state))
                self.landed = m.landed_state


# ----------------------------------------------------------------------------- PX4
def start_px4(a, params):
    build = os.path.join(a.px4, "build", "px4_sitl_default")
    wd = os.path.join(build, f"nd_inst_{a.instance}")
    subprocess.run(["rm", "-rf", wd], check=False)
    os.makedirs(wd)
    env = dict(os.environ, PX4_SYS_AUTOSTART=str(AIRFRAME), PX4_SIM_MODEL="sihsim_quadx", PX4_SIMULATOR="sihsim",
               ND_SIH_NOISE=str(a.imu_noise),  # needs sim/sih_noise.patch, else the simulator's full noise
               ND_SIH_SEED=str(getattr(a, "noise_seed", 1234)))  # PX4's own seed is always 1234: the same noise in every flight
    for k, v in params.items():
        env[f"PX4_PARAM_{k}"] = str(v)
    log = open(os.path.join(a.out, f"{a.name}_px4.log"), "w")
    p = subprocess.Popen([os.path.join(build, "bin", "px4"), "-i", str(a.instance), "-d", os.path.join(build, "etc")], cwd=wd, env=env,
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    return p, log.name, build


def px4_cmd(build, inst, tool, *args):
    r = subprocess.run([os.path.join(build, "bin", f"px4-{tool}"), "--instance", str(inst), *args], capture_output=True, text=True,
                       timeout=20)
    return r.stdout + r.stderr


def vio_params(baro):
    from px4_params import PROFILES
    skip = {"MAV_0_FORWARD", "EKF2_REQ_NSATS", "MAV_USEHILGPS"}  # the radio, GPS leftovers
    p = {k: v for k, (v, _w) in PROFILES["vio"].items() if k not in skip}
    p["EKF2_BARO_CTRL"] = 1 if baro else 0  # the profile has it on since 26 Dec 2026; Bernas had it off
    return p


async def fly(a, w, cmds):
    from neurodrone import vehicle as V
    System, Vel, Err, FM = V._mavsdk()
    V._mavsdk = lambda: (functools.partial(System, port=50051 + a.instance), Vel, Err, FM)
    veh = V.Px4Vehicle(f"udpin://0.0.0.0:{14540 + a.instance}")
    veh.DEADMAN_S = 0.5 if a.deadman else 0.0
    await veh.connect()
    if a.origin_alt == 0:
        await veh.set_indoor_origin()  # without it PX4 refuses to arm on vision only
    else:  # only to show what a real altitude does (Px4Vehicle refuses it)
        await veh._sys.action.set_gps_global_origin(48.7665, 11.4258, a.origin_alt)
    await veh.arm_and_takeoff(a.alt, arm_wait_s=40)
    await veh.start_offboard()
    log = []
    spot = None  # where to hover with --hold pos

    async def step(goal=None, vmax=0.5):
        nonlocal spot
        t = time.monotonic()
        s = await veh.get_state()
        if goal is None:  # as in the search: no horizontal speed, the altitude held (sim_mission.py)
            vx = vy = 0.0
            if a.hold == "pos":  # and back to the spot where the hover began
                if spot is None:
                    spot = (s.north_m, s.east_m)
                dn, de, y = spot[0] - s.north_m, spot[1] - s.east_m, math.radians(s.yaw_deg)
                k = min(0.8, 0.3 / max(1e-6, math.hypot(dn, de)))  # at most 0.3 m/s
                vx, vy = k * (dn * math.cos(y) + de * math.sin(y)), k * (-dn * math.sin(y) + de * math.cos(y))
            c = M.Command(vx, vy, M.hold_altitude(s.down_m, a.alt), 0.0, "search")
        else:
            c = M.steer(goal, s, vmax=vmax)
        await veh.send_velocity(VelocityCmd(c.vx, c.vy, c.vz, c.yaw_rate))
        log.append((t, s.north_m, s.east_m, s.down_m, c.vx, c.vz, float(s.engaged)))
        await asyncio.sleep(max(0.0, 0.05 - (time.monotonic() - t)))
        return s, c

    async def hold(sec, goal=None):
        t = time.monotonic()
        while time.monotonic() - t < sec:
            s, c = await step(goal)
        return s, c

    rng = random.Random(a.seed)
    await hold(12)
    if a.case in ("hover_late", "hover_lost"):
        gaps = [g for g in a.gaps for _ in range(a.repeats)]
        rng.shuffle(gaps)
        for g in gaps:
            cmds.put(dict(note="control window"))
            await hold(4)
            cmds.put(dict(gap=g, kind=a.case.split("_")[1]))
            await hold(g + 10)
            if not w.armed or w.modes[-1][1][0] != "OFFBOARD":
                break
    elif a.case == "fly_late":
        for g in [x for x in a.gaps for _ in range(a.repeats)]:
            s, _ = await hold(3)
            yaw = math.radians(s.yaw_deg)
            goal = np.array([s.north_m + 8 * math.cos(yaw), s.east_m + 8 * math.sin(yaw), -a.alt])
            cmds.put(dict(note="leg", goal=goal.tolist()))
            t = time.monotonic()
            fired = False
            while time.monotonic() - t < 45:
                s, c = await step(goal)
                if not fired and time.monotonic() - t > 7:  # at full speed, about 3 m into the leg
                    cmds.put(dict(gap=g, kind="late"))
                    fired = True
                if c.phase == "arrived":
                    break
                if w.modes[-1][1][0] != "OFFBOARD":
                    return veh, log
            await hold(4, goal)
            cmds.put(dict(note="leg end"))
            # turn round for the next leg
            back = np.array([s.north_m - 8 * math.cos(yaw), s.east_m - 8 * math.sin(yaw), -a.alt])
            t = time.monotonic()
            while time.monotonic() - t < 8:
                s = await veh.get_state()
                b = math.degrees(math.atan2(back[1] - s.east_m, back[0] - s.north_m))
                err = (b - s.yaw_deg + 180) % 360 - 180
                await veh.send_velocity(VelocityCmd(0, 0, M.hold_altitude(s.down_m, a.alt), max(-40, min(40, 1.5 * err))))
                await asyncio.sleep(0.05)
    elif a.case == "delay":
        for ms in a.levels:
            cmds.put(dict(delay_ms=ms))
            await hold(20)
            if w.modes[-1][1][0] != "OFFBOARD":
                break
    elif a.case == "rate":
        for hz in a.levels:
            cmds.put(dict(hz=hz))
            await hold(20)
            if w.modes[-1][1][0] != "OFFBOARD":
                break
    elif a.case == "turn":  # half a turn at the search's 20 deg/s and back, no horizontal speed commanded
        for target in (180.0, 0.0):
            s, _ = await hold(4)
            cmds.put(dict(note=f"turn to {target:.0f}"))
            t = time.monotonic()
            while time.monotonic() - t < 14:
                s = await veh.get_state()
                err = target - s.yaw_deg if target > 0 else -s.yaw_deg
                err = (err + 180) % 360 - 180 if target == 0 else (err % 360 if err % 360 < 270 else err % 360 - 360)
                await veh.send_velocity(VelocityCmd(0, 0, M.hold_altitude(s.down_m, a.alt), max(-20, min(20, 1.5 * err))))
                await asyncio.sleep(0.05)
        await hold(4)
    elif a.case == "jump":
        for _ in range(a.repeats):
            cmds.put(dict(jump=a.jump))
            await hold(10)
    elif a.case == "end":
        forward = a.fail in ("program", "killed")
        if forward:
            t = time.monotonic()
            while time.monotonic() - t < 3:
                s = await veh.get_state()
                await veh.send_velocity(VelocityCmd(0.5, 0, M.hold_altitude(s.down_m, a.alt), 0))
                await asyncio.sleep(0.05)
            cmds.put(dict(note="the program stops"))
            if a.fail == "killed" and veh._deadman is not None:
                veh._deadman.stdin.close()  # what the switch sees when Linux ends the program
        else:
            cmds.put(dict(gap=None, kind="late"))
        if a.fail == "jetson":
            veh._sys._server_process.kill()
        t = time.monotonic()
        landing = False
        while time.monotonic() - t < a.watch and w.armed is not False:
            gone = time.monotonic() - t
            if a.fail != "vio":  # nobody commands any more; MAVSDK (if it is alive) repeats the last command
                await asyncio.sleep(0.1)
            elif a.land_after is not None and gone >= a.land_after:  # the program notices and lands
                if not landing:
                    landing = True
                    try:
                        await veh.land()
                    except Exception as e:  # noqa: BLE001
                        print("land refused", repr(e)[:80], file=sys.stderr)
                await asyncio.sleep(0.1)
            else:  # the mission program does not know: it keeps commanding
                await step()
        await asyncio.sleep(1)
    return veh, log


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", required=True, choices=["hover_late", "hover_lost", "fly_late", "delay", "rate", "turn", "jump", "end"])
    ap.add_argument("--px4", default=os.path.expanduser("~/px4-sih"))
    ap.add_argument("--out", default="results/sim_vio_gaps")
    ap.add_argument("--name", default=None)
    ap.add_argument("--instance", type=int, default=0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--noise-seed", type=int, default=1234, help="for the motion sensors' noise (1234: PX4's own, as in the series of 22-26 Dec 2026)")
    ap.add_argument("--alt", type=float, default=1.5)
    ap.add_argument("--gaps", type=float, nargs="+", default=[0.1, 0.2, 0.5, 1.0, 2.0, 3.0])
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--levels", type=float, nargs="+", default=[50, 100, 150, 200, 300])
    ap.add_argument("--vio-hz", type=float, default=60.0)
    ap.add_argument("--vio-delay-ms", type=float, default=50.0)
    ap.add_argument("--noise-m", type=float, default=0.005)
    ap.add_argument("--noise-deg", type=float, default=0.2)
    ap.add_argument("--imu-noise", type=float, default=1.0, help="in-flight motion sensor noise, times the simulator's own")
    ap.add_argument("--hold", choices=["vel", "pos"], default="vel", help="hover by zero speed (as the mission did until "
                                                                         "26 Dec 2026) or by going back to the spot")
    ap.add_argument("--fail", choices=["vio", "vio+program", "jetson", "program", "killed"], default="vio", help="case end: what stops")
    ap.add_argument("--deadman", action="store_true", help="with the dead-man's switch of Px4Vehicle (0.5 s)")
    ap.add_argument("--watch", type=float, default=60.0, help="case end: s to watch what happens")
    ap.add_argument("--jump", type=float, default=1.0, help="case jump: m")
    ap.add_argument("--land-after", type=float, default=None, help="case end: the flight program lands when the VIO is gone this long (s)")
    ap.add_argument("--origin-alt", type=float, default=0.0, help="altitude of PX4's origin (m); anything but 0 shows the height jump")
    ap.add_argument("--cam", type=float, nargs=3, default=[0.0, 0.0, 0.0], help="camera in front of / right of / below the centre (m)")
    ap.add_argument("--profile", nargs="*", default=[], help="more profiles of px4_params.py to apply (failsafe)")
    ap.add_argument("--baro", action="store_true", help="keep the barometer as a second height source")
    ap.add_argument("--param", nargs="*", action="extend", default=[], help="NAME=VALUE, more PX4 parameters")
    a = ap.parse_args(argv)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    a.name = a.name or f"{a.case}{'_baro' if a.baro else ''}_s{a.seed}"
    params = vio_params(a.baro)
    from px4_params import PROFILES
    for prof in a.profile:
        params.update({k: v for k, (v, _w) in PROFILES[prof].items() if v is not None})
    params.update(dict(x.split("=", 1) for x in a.param))
    px4, px4log, build = start_px4(a, params)
    cmds, stop = mp.Queue(), mp.Event()
    vio = w = None
    veh_log, error = [], None
    try:
        for _ in range(60):
            if "Startup script returned successfully" in open(px4log, errors="replace").read():
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("PX4 did not start")
        px4_cmd(build, a.instance, "mavlink", "stream", "-u", str(19450 + a.instance), "-s", "HIL_STATE_QUATERNION", "-r", "200")
        vio = mp.Process(target=vio_process, args=(a.instance, cmds, stop, os.path.join(a.out, a.name + "_truth.npz"), a.vio_hz,
                                                   a.vio_delay_ms, a.noise_m, a.noise_deg, a.seed, a.cam), daemon=True)
        vio.start()
        w = Watcher(a.instance)
        w.start()
        time.sleep(6)
        veh, veh_log = asyncio.run(fly(a, w, cmds))
    except Exception as e:  # noqa: BLE001
        error = repr(e)
        print("ERROR", error, file=sys.stderr)
    finally:
        got = {k: px4_cmd(build, a.instance, "param", "show", "-q", k).strip().split("\n")[-1] for k in
               ("EKF2_EV_CTRL", "EKF2_HGT_REF", "EKF2_EV_DELAY", "EKF2_GPS_CTRL", "EKF2_BARO_CTRL", "EKF2_MAG_TYPE", "EKF2_NOAID_TOUT",
                "COM_OBL_RC_ACT", "NAV_RCL_ACT", "NAV_DLL_ACT", "COM_OF_LOSS_T", "COM_FAIL_ACT_T")} if px4.poll() is None else {}
        subprocess.run(["pkill", "-f", f"mavsdk_server.*-p {50051 + a.instance}"], check=False)  # it would go on complaining
        stop.set()
        if vio is not None:
            vio.join(10)
        if w is not None:
            w.stop = True
            time.sleep(0.3)
        px4.terminate()
        try:
            px4.wait(5)
        except subprocess.TimeoutExpired:
            px4.kill()
        json.dump(dict(case=a.case, args={k: v for k, v in vars(a).items()}, params=params, px4_params=got, error=error,
                       modes=w.modes if w else [], texts=w.texts if w else [], est=w.est if w else [], ctl=veh_log),
                  open(os.path.join(a.out, a.name + ".json"), "w"))
    print(f"{a.name}: {'ok' if error is None else error}; modes {[m[1][0] + ('' if m[1][1] else ' (disarmed)') for m in (w.modes if w else [])]}")
    return 0 if error is None else 1


if __name__ == "__main__":
    sys.exit(main())
