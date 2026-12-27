#!/usr/bin/env python3
"""Flies the REAL drone's flight program (scripts/fly_mission.py, unchanged) in PX4's own simulator and breaks things on purpose.

    bash sim/run_flight_tests.sh                                             # everything, results/sim_flight_program
    python scripts/sim_flight_tests.py --cases mission/none/free --seeds 1 --px4 ~/px4-sih --out /tmp/t

One flight = PX4 v1.17.0 (simulated quadrotor, scripts/px4_params.py's settings, GPS without a fix) + scripts/sih_world.py (VIO, camera,
VLM, and their failures) + a "person" at the ground station (arms; may press Hold or Land, or lose the radio) + fly_mission.py with its
link to PX4 over a serial cable (Cable) in PX4's USB mode; the ground station has a link of its own with the radio's data rate. A case is mode/fault/world, with "@phase" for the moment at which the fault comes:
    mission/gone@fly/free     the VIO stops for good while the drone flies towards the goal
Judged from the simulator's true positions, not from what the program believes."""
import _path  # noqa: F401
import argparse
import glob
import gzip
import json
import math
import os
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import zlib

import numpy as np

import px4_params as pp
import sih_world as W
import sim_vio_gaps as S

HERE = os.path.dirname(os.path.abspath(__file__))
CAM = (0.15, 0.0, 0.05)
LAG_MS = 60.0
# fault -> what the world is told (a dict), or what the orchestrator does itself (a word)
FAULTS = {
    "none": None,
    "pause0.4": {"pause": 0.4}, "pause0.8": {"pause": 0.8}, "lost0.8": {"lost": 0.8}, "jump1": {"jump": 1.0}, "jumpup0.5": {"jump_up": 0.5},
    "newframe0.8": {"newframe": 0.8}, "tracking1.5": {"tracking": 1.5}, "gone": {"gone": True}, "camera": [{"gone": True}, {"depth": "stop"}],
    "depthstop": {"depth": "stop"}, "depthfreeze": {"depth": "freeze"}, "depthblank": {"depth": "blank"}, "vlmhang": {"vlm": "hang"},
    "kill": "kill", "hang": "hang", "linkkill": "linkkill", "jetson": "jetson", "hold": "hold", "radio": "radio", "ctrlc": "ctrlc",
    "cable": "cable", "estop": "estop",
    # already so before the flight: PX4's own fence at 2 m; the VIO was started on a table, or with the camera tilted; the GPS has a fix (and the fence is at 3 m)
    "fence": None, "table": None, "tilted": None, "gps": None,
    "miss0.3": None,  # the VLM does not see the object in 3 of 10 pictures
}
BEFORE = ("none", "fence", "table", "tilted", "gps", "miss0.3")
TABLE_M, TILT_DEG = 0.75, 8.0
NOBODY_LEFT = ("kill", "hang", "linkkill", "jetson")  # the flight program cannot report any more: PX4 and the truth decide
LOOKS_FOR = {"free": "the red box", "pole": "the red box", "behind": "the red box"}


def miss_of(fault) -> float:
    return float(fault[4:]) if fault.startswith("miss") else 0.0


def moment(phase):
    """When something fails -> (what the flight program must have reported, or how far it must have turned (deg), seconds after that). takeoff: ordered,
    but still on the ground (the simulated drone lifts off 4 s after the order); climb: about 0.6 m high on its way up; turning: while it turns to its first
    new view; away: when it looks somewhere quite else than at the start."""
    return {"climb": ("takeoff", 6.0), "fly": ("fly", 1.5), "search": ("search", 1.5), "turning": (10.0, 0.0), "away": (80.0, 0.0)}.get(phase, (phase, 0.5))


def options(mode, world, fault):
    long = "45" if fault.startswith("depth") or fault == "vlmhang" else "180" if world in ("behind", "notthere") or world.startswith("at") else "120"
    o = {"mission": ["--instruction", LOOKS_FOR.get(world, "the red box"), "--alt", "1.2", "--max-time", long],
         "hovertwice": ["--alt", "1.0", "--seconds", "8"],
         "hoverlow": ["--alt", "0.7", "--seconds", "10"], "hoverlong": ["--alt", "1.0", "--seconds", "120"],  # the real drone's first two
         "hover": ["--alt", "1.0", "--seconds", "20"], "hovervlm": ["--alt", "1.0", "--seconds", "20", "--instruction", "the red box"],
         "square": ["--alt", "1.0", "--side", "1.0", "--max-time", "90"], "line": ["--alt", "1.0", "--dist", "5", "--max-time", "25"],
         "lineavoid": ["--alt", "1.0", "--dist", "5", "--avoid", "--max-time", "60"], "bench": ["--propellers-off", "--seconds", "25"]}[mode]
    return [{"lineavoid": "line"}.get(mode, "hover" if mode.startswith("hover") else mode)] + o


class Cable:
    """The USB cable between the Pixhawk and the Jetson: two pseudo-terminals, joined. px4, jetson: the names of its two ends.
    PX4 takes a port whose name begins with /dev/ttyACM for USB; without the right to make such a name (root), the plain one is used."""

    def __init__(self, inst: int):
        import tty
        self._m, self._s = [], []
        for _ in range(2):
            m, s = os.openpty()
            tty.setraw(s)
            os.set_blocking(m, False)
            self._m.append(m)
            self._s.append(s)  # stays open: otherwise the port is "gone" before anybody has opened it
        self.px4, self.jetson = (os.ttyname(s) for s in self._s)
        name = f"/dev/ttyACM{90 + inst}"
        try:
            if os.path.islink(name):
                os.unlink(name)
            os.symlink(self.px4, name)
            self.px4 = name
        except OSError:
            pass
        self._in = True
        self._t = threading.Thread(target=self._copy, daemon=True)
        self._t.start()

    def _copy(self):
        while self._in:
            for f in select.select(self._m, [], [], 0.1)[0]:
                try:
                    data = os.read(f, 65536)
                    other = self._m[1 - self._m.index(f)]
                    while data and select.select([], [other], [], 0.02)[1]:  # nobody fetches it: lost
                        data = data[os.write(other, data):]
                except BlockingIOError:
                    pass

    def pull(self):
        if not self._in:
            return
        self._in = False
        self._t.join()
        for f in self._m + self._s:
            os.close(f)
        if os.path.islink(self.px4):
            os.unlink(self.px4)


class Log:
    """Follows the flight program's own log while it is written."""

    def __init__(self, path):
        self.path, self.f, self.rows, self.phase, self.since = path, None, [], "", time.monotonic()
        self.turned = []  # (when, heading in deg) of every control step

    def update(self):
        if self.f is None:
            if not os.path.exists(self.path):
                return
            self.f = open(self.path)
        while True:
            at = self.f.tell()
            line = self.f.readline()
            if not line.endswith("\n"):
                self.f.seek(at)
                return
            r = json.loads(line)
            self.rows.append(r)
            if r["kind"] == "ctl":
                self.turned.append((time.monotonic(), abs(r["yaw"])))
            p = {"event": r.get("what"), "ctl": r.get("phase")}.get(r["kind"])
            if p and p != self.phase and p not in ("vio lost", "vio back", "armed by a person", "bench state"):
                self.phase, self.since = p, time.monotonic()

    def since_turned(self, deg):
        """When the drone first looked so far away from where it looked at the start (None: not yet)."""
        return next((t for t, y in self.turned if y >= deg), None)

    def has(self, what):
        return any(r["kind"] == "event" and r["what"] == what for r in self.rows)


def keep_px4_log(wd, d):
    """PX4's own log (.ulg, some MB) of the flight that has just ended, into its folder; the next flight on the same instance deletes it."""
    logs = glob.glob(os.path.join(wd, "log", "*", "*.ulg"))
    return shutil.copy(max(logs, key=os.path.getmtime), os.path.join(d, "px4.ulg")) if logs else None


def fly_one(a, inst, case, seed):
    mode, fault, world = case.split("/")
    fault, _, phase = fault.partition("@")
    begin, after = moment(phase)
    name = f"{mode}_{fault}{'_' + phase if phase else ''}_{world}{ {0.1: '', 1.0: '_noisy'}.get(a.imu_noise, f'_noise{a.imu_noise:g}') }_{seed}"
    d = os.path.join(a.out, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    params = {k: v for prof in ("vio", "failsafe") for k, (v, _w) in pp.PROFILES[prof].items() if k not in ("MAV_USEHILGPS", "EKF2_REQ_NSATS")}
    params.update(EKF2_EV_DELAY=LAG_MS, EKF2_EV_POS_X=CAM[0], EKF2_EV_POS_Y=CAM[1], EKF2_EV_POS_Z=CAM[2], COM_RC_IN_MODE=3,
                  GF_ACTION=5, GF_MAX_HOR_DIST={"fence": 2.0, "gps": 3.0}.get(fault, 9.0), GF_MAX_VER_DIST=3.0, SIM_GPS_USED=10 if fault == "gps" else 0)
    px4 = argparse.Namespace(px4=a.px4, instance=inst, out=d, name="px4", imu_noise=a.imu_noise, noise_seed=zlib.crc32(f"{case} {seed}".encode()) % 2**31)
    for left in (f"fly_mission.py .*--sim-instance {inst} ", f"px4_link .*--sysid {inst + 1} "):  # from a flight that was broken off
        subprocess.run(["pkill", "-9", "-f", left], check=False)
    cable = Cable(inst)
    procs, person, res = {}, None, dict(case=case, seed=seed, name=name, mode=mode, fault=fault, phase=phase, world=world, imu_noise=a.imu_noise,
                                    reanchor=os.environ.get("ND_REANCHOR") == "1")
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    procs["px4"], px4log, build = S.start_px4(px4, params)
    try:
        for _ in range(80):
            if "Startup script returned successfully" in open(px4log, errors="replace").read():
                break
            time.sleep(0.5)
        S.px4_cmd(build, inst, "mavlink", "stream", "-u", str(19450 + inst), "-s", "HIL_STATE_QUATERNION", "-r", "200")
        # as on the real board: USB (drivers/cdcacm_autostart: -m onboard, always forwarding), and the radio on TELEM1 (1200 B/s, MAV_0_FORWARD 0)
        wires = [("stop", "-u", str(14580 + inst)), ("stop", "-u", str(18570 + inst)),
                 ("start", "-d", cable.px4, "-b", "921600", "-r", "100000", "-m", "onboard", "-f"),
                 ("start", "-u", str(18570 + inst), "-o", str(14550 + inst), "-r", "1200")]
        res["wires"] = [S.px4_cmd(build, inst, "mavlink", *w).strip()[-200:] for w in wires]
        vlm_port = 11500 + inst
        procs["world"] = subprocess.Popen([sys.executable, os.path.join(HERE, "sih_world.py"), "--instance", str(inst), "--world", world, "--seed", str(seed),
                                           "--vio-lag-ms", str(LAG_MS - 8), "--vlm-port", str(vlm_port), "--out", os.path.join(d, "world.npz"),
                                           "--vio-above", str(TABLE_M if fault == "table" else 0.0), "--vio-nose-down", str(TILT_DEG if fault == "tilted" else 0.0),
                                           "--vlm-miss", str(miss_of(fault)), "--cam", *map(str, CAM)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=open(os.path.join(d, "world.log"), "w"), text=True)
        person = S.Watcher(inst)
        person.start()
        out = open(os.path.join(d, "stdout.txt"), "w")

        def start(where):
            return subprocess.Popen([sys.executable, os.path.join(HERE, "fly_mission.py"), *options(mode, world, fault), "--sim-instance", str(inst),
                                     "--connect", f"serial://{cable.jetson}:57600", "--out", where, "--ollama", f"http://127.0.0.1:{vlm_port}", *a.extra], stdout=out, stderr=subprocess.STDOUT,
                                    env=env, start_new_session=True)
        prog = procs["program"] = start(d)
        log, t0, t_fault, armed_at, hold_at = Log(os.path.join(d, "flight.jsonl")), time.monotonic(), None, None, None
        mav = person.mavutil.mavlink

        def order(cmd, *p):
            person.c.mav.command_long_send(inst + 1, 1, cmd, 0, *(list(p) + [0] * (7 - len(p))))

        def links():
            r = subprocess.run(["pgrep", "-f", f"px4_link .*--sysid {inst + 1} "], capture_output=True, text=True)
            return [int(x) for x in r.stdout.split()]
        ended = None
        while time.monotonic() - t0 < a.limit:
            time.sleep(0.02)
            log.update()
            now = time.monotonic()
            if log.has("waiting for arming") and armed_at is None and now - log.since > 1.0:
                order(mav.MAV_CMD_COMPONENT_ARM_DISARM, 1)
                armed_at = now
            if armed_at is not None and not person.armed and not log.has("armed by a person") and now - armed_at > 2 and prog.poll() is None:
                armed_at = None  # refused: again
            began = log.since_turned(begin) if isinstance(begin, float) else log.since if log.phase == begin else None
            if fault not in BEFORE and t_fault is None and began is not None and now - began > after:
                t_fault = time.time()
                f = FAULTS[fault]
                for c in f if isinstance(f, list) else [f]:
                    if isinstance(c, dict):
                        procs["world"].stdin.write(json.dumps(c) + "\n")
                        procs["world"].stdin.flush()
                if f == "kill" or f == "hang":
                    os.kill(prog.pid, signal.SIGKILL if f == "kill" else signal.SIGSTOP)
                elif f == "ctrlc":
                    os.kill(prog.pid, signal.SIGINT)
                elif f == "cable":
                    cable.pull()
                elif f == "estop":
                    order(mav.MAV_CMD_COMPONENT_ARM_DISARM, 0, 21196)  # EMERGENCY STOP, what QGroundControl offers in the air
                elif f in ("linkkill", "jetson"):
                    for p in links():
                        os.kill(p, signal.SIGKILL)
                    if f == "jetson":
                        os.kill(prog.pid, signal.SIGKILL)
                elif f == "hold":
                    order(mav.MAV_CMD_DO_SET_MODE, 1, 4, 3)
                    hold_at = now
                elif f == "radio":
                    person.stop = True  # no heartbeat, and nobody looks at PX4 any more: the truth decides
                res["fault_wall"] = t_fault
            if hold_at is not None and now - hold_at > 6:
                order(mav.MAV_CMD_NAV_LAND)
                hold_at = now + 1e9
            if mode == "bench" and log.has("bench over") and "killed" not in res and now - log.since > 4:
                res["killed"] = True
                order(mav.MAV_CMD_COMPONENT_ARM_DISARM, 0)  # DISARM, what QGroundControl offers on the ground
            if fault in NOBODY_LEFT and t_fault:
                over = person.armed is False and time.time() - t_fault > 1.5
                if mode == "bench" and "killed" not in res and time.time() - t_fault > 8:
                    res["killed"] = True
                    order(mav.MAV_CMD_COMPONENT_ARM_DISARM, 0)
            else:
                over = prog.poll() is not None
            if over and mode == "hovertwice" and "again" not in res:  # the same PX4, the same VIO, a second flight
                res["again"], res["first_exit"], armed_at = True, prog.poll(), None
                prog = procs["program"] = start(os.path.join(d, "second"))
                log = Log(os.path.join(d, "second", "flight.jsonl"))
                continue
            if over:
                ended = ended or now
                if now - ended > 1.5:
                    break
        else:
            res["error"] = "still flying at the end"
        log.update()
        res["program_exit"] = prog.poll()
        res["link_still_there"] = bool(links())
        res["px4_modes"] = [[round(t - t0, 2), m[0], m[1]] for t, m in person.modes]
        res["px4_texts"] = [x for _t, x in person.texts][-12:]
        res["wall_minus_mono"] = time.time() - time.monotonic()
        res["modes_abs"] = [[t, m[0], m[1]] for t, m in person.modes]
        res["told_air_abs"] = [[t, s] for t, s in person.air]  # QGroundControl offers EMERGENCY STOP only once it knows that the drone flies
    finally:
        w = procs.get("world")
        if w is not None:
            try:
                w.stdin.close()
                w.wait(8)
            except (OSError, subprocess.TimeoutExpired):
                w.kill()
        if procs.get("program") is not None and procs["program"].poll() is None:
            try:
                os.killpg(procs["program"].pid, signal.SIGKILL)
            except OSError:
                pass
        subprocess.run(["pkill", "-9", "-f", f"px4_link .*--sysid {inst + 1} "], check=False)
        cable.pull()
        if person is not None:
            person.stop = True
        procs["px4"].terminate()
        try:
            procs["px4"].wait(5)
        except subprocess.TimeoutExpired:
            procs["px4"].kill()
        shutil.rmtree(f"/dev/shm/nd_sim_{inst}", ignore_errors=True)
    judge(res, d)
    if res.get("fault_wall") and "wall_minus_mono" in res:
        res["fault_wall_mono"] = res["fault_wall"] - res["wall_minus_mono"]
    res["ok"], res["expected"] = verdict(res)
    if not res["ok"]:
        keep_px4_log(os.path.join(build, f"nd_inst_{inst}"), d)
    with open(os.path.join(d, "result.json"), "w") as f:
        json.dump(res, f, indent=1)
    p = os.path.join(d, "flight.jsonl")
    if os.path.exists(p):
        with open(p, "rb") as i, gzip.open(p + ".gz", "wb") as o:
            shutil.copyfileobj(i, o)
        os.remove(p)
    return res


def expected(r):
    """What should have happened in this case -> (did it?, in words)."""
    fault, down = "none" if r["fault"].startswith("miss") else r["fault"], r.get("landed") and not r.get("error")
    t, m = r.get("ground_after_s"), r.get("ground_dist_m")
    if fault == "newframe0.8" and r.get("reanchor"):
        fault = "lost0.8"  # its new coordinates are laid onto the old ones: the mission goes on
    if r["mode"] == "bench":
        if fault == "none":
            return r.get("outcome") == "done", "armed on the ground, DISARM ends it"
        to_land = [x[0] - r["fault_wall_mono"] for x in r["modes_abs"] if x[1] == "AUTO:LAND" and x[0] >= r["fault_wall_mono"]] if r.get("fault_wall_mono") else []
        after = to_land[0] if to_land else r.get("program_saw_land_after_s")  # without the radio nobody at the ground station sees PX4's mode
        r["land_mode_after_s"] = None if after is None else round(after, 2)
        return after is not None and after <= (16 if fault == "radio" else 4), "PX4 goes to Land within 4 s (radio: 16 s)"
    if r.get("flew") is False and r["phase"] == "takeoff":
        return bool(not r.get("error") and r.get("modes_abs") and not r["modes_abs"][-1][2]), "stays on the ground, motors off in the end"
    if fault == "tilted":
        return bool(not r["flew"] and "no go" in [e[0] for e in r["events"]]), "NO GO: does not take off"
    if fault == "table":
        want, there = {"hoverlow": 0.7, "mission": 1.2}.get(r["mode"], 1.0), r["mode"] != "mission" or 1.0 <= r["target_m"] <= 2.0
        return bool(down and there and r["outcome"] in ("done", "arrived") and abs(r["highest_m"] - want) <= 0.2), "flies at its height above the floor, not above the table"
    if r.get("world") == "notthere" and fault in ("none", "lost0.8"):
        return bool(down and r["outcome"] == "not found" and r["closest_m"] >= 0.45), "looks in every direction, says that it is not there, lands"
    on_the_way_up = r["phase"] in ("takeoff", "climb")  # nothing is waited for there: it lands
    if fault in ("none", "gps", "pause0.4", "pause0.8", "lost0.8", "jump1", "jumpup0.5", "tracking1.5") and not (on_the_way_up and fault != "pause0.4"):
        if r["mode"] == "mission":
            return bool(down and r["outcome"] == "arrived" and 1.0 <= r["target_m"] <= 2.0 and r["closest_m"] >= 0.45), "arrives 1-2 m from the target, touches nothing"
        if r["mode"] == "line":
            return bool(down and r["outcome"] == "timeout" and r["closest_m"] >= 0.8), "stops before the wall"
        return bool(down and r["outcome"] == "done" and r["closest_m"] >= 0.45), "does its job and lands"
    if fault == "estop":
        return bool(down and r["outcome"] == "aborted" and t is not None and t <= 2), "motors off at once"
    if fault == "fence":
        return bool(down and r["outcome"] == "aborted" and r["farthest_m"] <= 4.5), "PX4 lands behind its 2 m fence"
    if fault in ("gone", "camera", "ctrlc", "cable", "newframe0.8") + NOBODY_LEFT or on_the_way_up:
        return bool(down and t is not None and t <= 9 and m <= 2.0), "on the ground within 9 s and 2 m"
    if fault.startswith("depth"):
        return bool(down and r["after_fault_farthest_m"] <= 0.8 and r["closest_m"] >= 0.45), "stops within 0.8 m, lands when time is up"
    if fault == "hold":
        return bool(down and r["outcome"] == "handed over"), "lets go, the person lands"
    if fault == "radio":
        return bool(down and t is not None and t <= 25), "on the ground within 25 s"
    return bool(down), "lands"


def verdict(r):
    try:
        return expected(r)
    except (KeyError, TypeError) as e:
        return False, f"no result: {e!r}"


def judge(res, d):
    """Numbers from the simulator's truth (world.npz) and the program's log."""
    rows = [json.loads(x) for x in open(os.path.join(d, "flight.jsonl"))] if os.path.exists(os.path.join(d, "flight.jsonl")) else []
    ev = [r for r in rows if r["kind"] == "event"]
    end = next((r for r in reversed(ev) if r["what"] == "end"), {})
    res.update(outcome=end.get("outcome"), why=end.get("why"), events=[[r["what"], round(r["wall"], 2)] for r in ev],
               vlm_answers=sum(r["kind"] == "vlm" for r in rows), vlm_cut_off=sum(r["kind"] == "vlm_cut_off" for r in rows),
               vlm_dropped=sum(r["kind"] == "vlm_dropped" for r in rows), checks=next((r["checks"] for r in rows if r["kind"] == "checks"), None))
    seen = [r["wall"] - res["fault_wall"] for r in ev if r["what"] == "bench state" and r["mode"] == "LAND" and r["wall"] >= res["fault_wall"]] if res.get("fault_wall") else []
    res["program_saw_land_after_s"] = round(seen[0], 2) if seen else None
    ctl = [r for r in rows if r["kind"] == "ctl"]
    if ctl:
        t = np.array([r["wall"] for r in ctl])
        res.update(loop_hz=round((len(t) - 1) / (t[-1] - t[0]), 2), loop_worst_s=round(float(np.diff(t).max()), 3),
                   apart_max_m=round(max((r["apart"] or 0) for r in ctl if r["vio_ok"]), 3) if any(r["vio_ok"] for r in ctl) else None,
                   blocked_s=round(sum(r["phase"] == "blocked" for r in ctl) / 20.0, 1), avoid_s=round(sum(r["phase"] == "avoid" for r in ctl) / 20.0, 1))
    try:
        w = np.load(os.path.join(d, "world.npz"))
    except (OSError, ValueError):
        res["error"] = res.get("error") or "no truth"
        return
    T = w["truth"]  # wall time, n, e, d, roll, pitch, yaw
    np.savez_compressed(os.path.join(d, "truth.npz"), truth=T[::10].astype(np.float64), events=w["events"], world=w["world"])
    os.remove(os.path.join(d, "world.npz"))
    up = -T[:, 3] > 0.15
    if not up.any():
        res.update(flew=False)
        return
    i0, i1 = np.argmax(up), len(up) - 1 - np.argmax(up[::-1])
    res.update(flew=True, air_s=round(T[i1, 0] - T[i0, 0], 1), landed=bool(-T[-1, 3] < 0.15), highest_m=round(float(-T[:, 3].min()), 2),
               end_ne=[round(float(v), 2) for v in T[-1, 1:3]], tilt_max_deg=round(float(np.degrees(np.hypot(T[i0:i1, 4], T[i0:i1, 5]).max())), 1),
               farthest_m=round(float(np.hypot(T[:, 1] - T[0, 1], T[:, 2] - T[0, 2]).max()), 2))
    told = [t for t, s in res.get("told_air_abs", []) if s in (2, 3, 4)]
    if told and "wall_minus_mono" in res:
        res["gcs_knows_it_flies_after_s"] = round(told[0] + res["wall_minus_mono"] - float(T[i0, 0]), 2)
    speed = np.hypot(np.gradient(T[::20, 1], T[::20, 0]), np.gradient(T[::20, 2], T[::20, 0]))
    res["speed_max"] = round(float(speed.max()), 2)
    boxes = W.WORLDS[res["world"]]
    near = [float(np.hypot(*(np.maximum(np.abs(T[i0:i1, 1:3] - np.array(b.centre[:2])) - np.array(b.half[:2]), 0)).T).min()) for b in boxes]
    red = [i for i, b in enumerate(boxes) if b.colour == W.COLOURS["red"]]
    res["closest_m"] = round(min(near), 2)  # the drone's centre to the nearest surface of anything
    if red:
        b = boxes[red[0]]
        res["target_m"] = round(float(np.hypot(*np.maximum(np.abs(T[-1, 1:3] - np.array(b.centre[:2])) - np.array(b.half[:2]), 0))), 2)
    if res.get("fault_wall"):
        k = min(len(T) - 1, int(np.searchsorted(T[:, 0], res["fault_wall"])))
        after = T[k:]
        down = np.nonzero(-after[:, 3] < 0.05)[0]
        if len(down) and -T[k, 3] > 0.1:
            res["ground_after_s"] = round(float(after[down[0], 0] - T[k, 0]), 2)
            res["ground_dist_m"] = round(float(np.hypot(*(after[down[0], 1:3] - T[k, 1:3]))), 2)
        res["after_fault_farthest_m"] = round(float(np.hypot(*(after[:, 1:3] - T[k, 1:3]).T).max()), 2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", nargs="+", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1])
    ap.add_argument("--px4", default=os.path.expanduser("~/px4-sih"))
    ap.add_argument("--out", default="results/sim_flight_program")
    ap.add_argument("--instance", type=int, default=0)
    ap.add_argument("--imu-noise", type=float, default=0.1, help="motion sensor noise, times the simulator's own (very strong)")
    ap.add_argument("--limit", type=float, default=260.0)
    ap.add_argument("--extra", nargs=argparse.REMAINDER, default=[], help="more options for fly_mission.py")
    a = ap.parse_args(argv)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    for seed in a.seeds:
        for case in a.cases:
            r = fly_one(a, a.instance, case, seed)
            print(json.dumps({k: r.get(k) for k in ("ok", "name", "outcome", "why", "error", "landed", "air_s", "target_m", "closest_m", "ground_after_s",
                                                    "ground_dist_m", "vlm_answers", "vlm_dropped", "vlm_cut_off", "loop_hz", "loop_worst_s", "speed_max")}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
