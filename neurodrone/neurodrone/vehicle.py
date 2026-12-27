"""Vehicle layer: the only place that talks to the autopilot.

The autopilot (PX4 on a Pixhawk) does ALL the stabilisation and runs its own failsafes.
This layer only streams velocity setpoints to it in OFFBOARD mode and reads telemetry back.

* SimVehicle - kinematic stand-in (dry runs, tests).
* Px4Vehicle - MAVSDK-Python.  [Written against the verified MAVSDK-Python 3.17 gRPC API;
  NOT yet run against PX4 SITL or a real Pixhawk - do SITL first.]
"""
from __future__ import annotations

import asyncio
import importlib
import math
import socket
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from typing import List, Optional

from .sim import PointMassDrone
from .types import VehicleState, VelocityCmd


class Vehicle(ABC):
    @abstractmethod
    async def connect(self) -> None: ...
    @abstractmethod
    async def get_state(self) -> VehicleState: ...
    @abstractmethod
    async def send_velocity(self, cmd: VelocityCmd) -> None: ...
    @abstractmethod
    async def start_offboard(self) -> None: ...
    @abstractmethod
    async def hold(self) -> None: ...
    @abstractmethod
    async def land(self) -> None: ...
    @abstractmethod
    async def arm_and_takeoff(self, alt_m: float) -> None: ...

    async def close(self) -> None:
        pass


# ----------------------------------------------------------------------------- simulated
class SimVehicle(Vehicle):
    """Point-mass vehicle integrated on the wall clock. `engaged` mimics OFFBOARD being active."""

    def __init__(self, drone: Optional[PointMassDrone] = None, engaged: bool = True, verbose: bool = False):
        self.drone = drone or PointMassDrone()
        self.engaged = engaged
        self.verbose = verbose
        self.mode = "OFFBOARD" if engaged else "POSCTL"
        self.commands: List[VelocityCmd] = []
        self._cmd = VelocityCmd()
        self._t: Optional[float] = None

    def _advance(self) -> None:
        now = time.monotonic()
        if self._t is not None:
            dt = min(now - self._t, 0.25)
            n = max(1, int(dt / 0.01))
            for _ in range(n):
                self.drone.step(self._cmd, dt / n)
        self._t = now

    async def connect(self) -> None:
        self._t = time.monotonic()

    async def get_state(self) -> VehicleState:
        self._advance()
        d = self.drone
        return VehicleState(armed=True, in_air=True, engaged=self.engaged, yaw_deg=d.yaw_deg,
                            rot_rate_deg_s=abs(math.degrees(d.yaw_rate)), battery_frac=1.0,
                            dist_home_m=math.hypot(d.x, d.y), alt_m=d.z)

    async def send_velocity(self, cmd: VelocityCmd) -> None:
        self._advance()
        self._cmd = cmd
        self.commands.append(cmd)
        if self.verbose:
            print(f"[sim] vx={cmd.vx:+.2f} vy={cmd.vy:+.2f} vz={cmd.vz:+.2f} yaw_rate={cmd.yaw_rate:+.1f}")

    async def start_offboard(self) -> None:
        self.engaged, self.mode = True, "OFFBOARD"

    async def hold(self) -> None:
        self._advance()
        self._cmd, self.engaged, self.mode = VelocityCmd(), False, "HOLD"
        if self.verbose:
            print("[sim] HOLD")

    async def land(self) -> None:
        self._advance()
        self._cmd, self.engaged, self.mode = VelocityCmd(), False, "LAND"
        if self.verbose:
            print("[sim] LAND")

    async def arm_and_takeoff(self, alt_m: float) -> None:
        self.drone.z = alt_m


# ----------------------------------------------------------------------------- PX4
def _mavsdk():
    """Import the gRPC-based MAVSDK-Python under either of its names. (mavsdk>=4 is a
    different, native API and is NOT supported here.)"""
    for pkg in ("mavsdk_grpc", "mavsdk"):
        try:
            mod = importlib.import_module(pkg)
            off = importlib.import_module(pkg + ".offboard")
            tel = importlib.import_module(pkg + ".telemetry")
            return mod.System, off.VelocityBodyYawspeed, off.OffboardError, tel.FlightMode
        except Exception:
            continue
    raise ImportError("Px4Vehicle needs the gRPC MAVSDK-Python wrapper:  pip install mavsdk-grpc   "
                      "(or: pip install 'mavsdk<4').  Plain mavsdk>=4 has a different API.")


# Runs as its own small process. k = a new command was sent, p = the program stops commanding on purpose.
_DEADMAN = """
import os, select, signal, sys
pid, limit = int(sys.argv[1]), float(sys.argv[2])
watching = False
while True:
    ready = select.select([0], [], [], limit if watching else None)[0]
    data = os.read(0, 4096) if ready else None
    if data:
        watching = data[-1:] == b"k"
        continue
    if data == b"" and not watching:
        sys.exit(0)            # the program ended after it had stopped commanding
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        sys.exit(0)
    sys.stderr.write("[px4] DEAD-MAN'S SWITCH: %s; stopped MAVSDK, PX4 lands by itself (COM_OBL_RC_ACT)\\n"
                     % ("the flight program is gone" if data == b"" else "no new command for %.1f s" % limit))
    sys.exit(1)
"""


class Px4Vehicle(Vehicle):
    """address examples:  SITL  udpin://0.0.0.0:14540   |   Jetson UART  serial:///dev/ttyTHS1:921600"""

    TELEMETRY_TIMEOUT_S = 1.0  # no telemetry for this long -> report engaged=False (fail closed)
    # MAVSDK runs as its own process and repeats the last velocity at 20 Hz until it is told otherwise. If the flight
    # program hangs, or Linux kills it, the drone would go on with its last command (0.5 m/s forward) without end and
    # PX4 would notice nothing. So a third, small process watches the program: no new command for this long, or the
    # program gone -> it ends MAVSDK, the commands stop, PX4 lands after COM_OF_LOSS_T.
    DEADMAN_S = 0.5
    ASKED_S = 1.5  # take-off and landing: the program counts as alive only while it goes on asking for the state (get_state)

    def __init__(self, address: str = "udpin://0.0.0.0:14540", link_beat_port: Optional[int] = None, grpc_port: int = 50051):
        """link_beat_port: on the real drone neurodrone/px4_link.py owns MAVSDK's server (port grpc_port) and watches this
        program's signs of life there. None (simulation): MAVSDK's server is ours, watched by the small process below."""
        self.address = address
        self.link_beat_port, self.grpc_port = link_beat_port, grpc_port
        self._beat_sock = None if link_beat_port is None else socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._beat_task: Optional[asyncio.Task] = None
        # who has to show that it is alive: "ground" nobody; "auto" PX4 flies by itself (take-off, landing): this program;
        # "offboard" the control loop: only a new command counts
        self._phase = "ground"
        self._asked = -math.inf
        self._sys = None
        self._st = VehicleState()
        self._tasks: List[asyncio.Task] = []
        self._last_msg = 0.0
        self._last_pos = -math.inf
        self._origin = None
        self._mods = None
        self._deadman = None
        self._told_dead = False
        self._battery_known = False

    def _start_deadman(self) -> None:
        server = getattr(self._sys, "_server_process", None)
        if not self.DEADMAN_S or server is None or not sys.platform.startswith("linux"):
            return
        self._deadman = subprocess.Popen([sys.executable, "-c", _DEADMAN, str(server.pid), str(self.DEADMAN_S)],
                                         stdin=subprocess.PIPE, bufsize=0, start_new_session=True)  # survives Ctrl+C

    def _beat(self, c: bytes) -> None:
        if self._beat_sock is not None:
            try:
                self._beat_sock.sendto(c, ("127.0.0.1", self.link_beat_port))
            except OSError:
                pass

    def _start_beats(self) -> None:
        async def go():
            while True:
                if self._phase == "auto":
                    if time.monotonic() - self._asked < self.ASKED_S:  # else a call to MAVSDK does not come back: the link lands the drone
                        self._beat(b"k")
                elif self._phase == "ground":
                    self._beat(b"p")
                await asyncio.sleep(0.1)
        if self._beat_sock is not None and self._beat_task is None:
            self._beat_task = asyncio.create_task(go())

    def _stop_beats(self) -> None:
        if self._beat_task is not None:
            self._beat_task.cancel()
            self._beat_task = None

    def _alive(self, commanding: bool) -> None:
        if commanding:
            self._beat(b"k")
        if self._deadman is not None:
            try:
                self._deadman.stdin.write(b"k" if commanding else b"p")
            except (BrokenPipeError, ValueError):
                self._deadman = None  # it has already ended MAVSDK

    async def connect(self, timeout_s: float = 30.0) -> None:
        System, self._Vel, self._OffErr, self._FlightMode = _mavsdk()
        if self.link_beat_port is None:
            self._sys = System()
            await self._sys.connect(system_address=self.address)
        else:
            self._sys = System(mavsdk_server_address="localhost", port=self.grpc_port)
            await self._sys.connect()

        async def _wait():
            async for s in self._sys.core.connection_state():
                if s.is_connected:
                    return
        await asyncio.wait_for(_wait(), timeout_s)
        self._start_deadman()
        self._start_beats()

        t = self._sys.telemetry
        await self._set_rates(t)
        for stream, handler in ((t.attitude_euler, self._on_att),
                                (t.attitude_angular_velocity_body, self._on_rate),
                                (t.armed, self._on_armed), (t.in_air, self._on_in_air),
                                (t.flight_mode, self._on_mode), (t.battery, self._on_batt),
                                (t.position_velocity_ned, self._on_pos)):
            self._tasks.append(asyncio.create_task(self._pump(stream, handler)))

    TELEMETRY_HZ = 25.0  # enough for a 20 Hz control loop; PX4 SITL streams some of these at 50-250 Hz

    async def _set_rates(self, t) -> None:
        """Ask PX4 for the streams we use at TELEMETRY_HZ only. Faster streams fill MAVSDK's callback queue when
        the Python process is busy (camera frames, VLM image encoding): 'User callback queue slow'. Each call is
        optional: an unsupported one is skipped."""
        for name in ("set_rate_position_velocity_ned", "set_rate_attitude_euler", "set_rate_attitude_quaternion",
                     "set_rate_attitude_angular_velocity_body", "set_rate_position", "set_rate_velocity_ned",
                     "set_rate_imu", "set_rate_odometry"):
            fn = getattr(t, name, None)
            if fn is None:
                continue
            try:
                await asyncio.wait_for(fn(self.TELEMETRY_HZ), 3.0)
            except Exception:  # noqa: BLE001
                pass
        for name in ("set_rate_battery", "set_rate_in_air"):
            fn = getattr(t, name, None)
            if fn is not None:
                try:
                    await asyncio.wait_for(fn(2.0), 3.0)
                except Exception:  # noqa: BLE001
                    pass

    async def _pump(self, stream, handler) -> None:
        try:
            async for item in stream():
                self._last_msg = time.monotonic()
                handler(item)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # a dead stream makes telemetry go stale -> engaged=False
            if not self._told_dead:  # all streams end together
                self._told_dead = True
                code = getattr(e, "code", None)
                print(f"[px4] no more data from PX4: {code() if callable(code) else ' '.join(repr(e).split())[:150]}", file=sys.stderr, flush=True)

    # telemetry handlers -------------------------------------------------------
    def _on_att(self, a):
        self._st.yaw_deg, self._st.roll_deg, self._st.pitch_deg = float(a.yaw_deg), float(a.roll_deg), float(a.pitch_deg)
    def _on_armed(self, v): self._st.armed = bool(v)
    def _on_in_air(self, v): self._st.in_air = bool(v)

    def _on_mode(self, m):
        self._st.engaged = (m == self._FlightMode.OFFBOARD)
        self._st.mode = str(getattr(m, "name", m))

    def _on_rate(self, w):
        self._st.rot_rate_deg_s = math.degrees(math.sqrt(w.roll_rad_s ** 2 + w.pitch_rad_s ** 2 + w.yaw_rad_s ** 2))

    def _on_batt(self, b):
        r = b.remaining_percent  # 0 to 100 (MAVSDK 2 and 3); -1: PX4 sees no battery
        self._battery_known = r is not None and not math.isnan(r) and r >= 0
        if self._battery_known:
            self._st.battery_frac = r / 100.0

    def _on_pos(self, pv):
        self._last_pos = time.monotonic()
        n, e, d = pv.position.north_m, pv.position.east_m, pv.position.down_m
        if self._origin is None:
            self._origin = (n, e)  # first sample ~ takeoff point if you connect on the ground
        self._st.dist_home_m = math.hypot(n - self._origin[0], e - self._origin[1])
        self._st.alt_m = -float(d)
        self._st.north_m, self._st.east_m, self._st.down_m = float(n), float(e), float(d)
        v = pv.velocity
        self._st.vn, self._st.ve, self._st.vd = float(v.north_m_s), float(v.east_m_s), float(v.down_m_s)

    def battery(self) -> Optional[float]:
        """Share that is left (0 to 1), None: PX4 has not said anything yet, or sees none."""
        return self._st.battery_frac if self._battery_known else None

    # interface ----------------------------------------------------------------
    async def get_state(self) -> VehicleState:
        self._asked = time.monotonic()
        s = self._st
        fresh = (time.monotonic() - self._last_msg) < self.TELEMETRY_TIMEOUT_S
        return VehicleState(armed=s.armed, in_air=s.in_air, engaged=s.engaged and fresh,
                            yaw_deg=s.yaw_deg, rot_rate_deg_s=s.rot_rate_deg_s,
                            battery_frac=s.battery_frac, dist_home_m=s.dist_home_m, alt_m=s.alt_m,
                            north_m=s.north_m, east_m=s.east_m, down_m=s.down_m, vn=s.vn, ve=s.ve, vd=s.vd,
                            roll_deg=s.roll_deg, pitch_deg=s.pitch_deg, mode=s.mode,
                            pos_age_s=time.monotonic() - self._last_pos)

    async def send_velocity(self, cmd: VelocityCmd) -> None:
        await self._sys.offboard.set_velocity_body(self._Vel(cmd.vx, cmd.vy, cmd.vz, cmd.yaw_rate))
        self._alive(True)

    async def start_offboard(self) -> None:
        before, self._phase = self._phase, "offboard"
        await self.send_velocity(VelocityCmd())  # PX4 refuses OFFBOARD without a prior setpoint
        if self.link_beat_port is not None:  # the link passes setpoints on only after the first sign of life
            for _ in range(8):
                await asyncio.sleep(0.05)
                await self.send_velocity(VelocityCmd())
        try:
            await self._sys.offboard.start()
        except self._OffErr as e:
            self._phase = before
            raise RuntimeError(f"offboard start refused: {e}") from e

    async def hold(self) -> None:
        self._alive(False)
        self._phase = "auto"
        await self._sys.action.hold()

    async def land(self) -> None:
        self._alive(False)
        self._phase = "auto"
        await self._sys.action.land()

    async def set_indoor_origin(self, lat_deg: float = 48.7665, lon_deg: float = 11.4258, alt_m: float = 0.0) -> None:
        """Indoors on visual odometry only: give PX4 a made-up place on the map for its local (0, 0, 0). Without it PX4
        has no global position, its Hold and Return modes cannot run, and because a disarmed PX4 sits in Hold it refuses
        to arm at all ("Resolve system health failures first"). Afterwards PX4 needs some seconds before it arms.
        alt_m MUST stay 0: when the visual odometry comes back after more than about 0.4 s, PX4 v1.17.0 sets its absolute
        altitude to the odometry's LOCAL height (ev_height_control.cpp, resetAltitudeTo(-measurement)) and forgets the
        origin's altitude. With the lab's real 370 m the height estimate jumped by 370 m and the drone climbed without end
        (PX4's own simulator, 26 Dec 2026, results/sim_vio_gaps)."""
        if alt_m != 0.0:
            raise ValueError("the origin's altitude must be 0 (PX4 v1.17.0 height jump after a pause of the vision data)")
        await self._sys.action.set_gps_global_origin(lat_deg, lon_deg, alt_m)

    async def arm(self, wait_s: float = 0.0) -> None:
        """wait_s: keep trying for this long (the position settles for a few seconds after set_indoor_origin)."""
        t0 = time.monotonic()
        while True:
            try:
                await self._sys.action.arm()
                return
            except Exception:  # noqa: BLE001  (MAVSDK's ActionError: PX4 refused)
                if time.monotonic() - t0 >= wait_s:
                    raise
                await asyncio.sleep(1.0)

    async def disarm(self) -> None:
        """Motors off. PX4 refuses it in the air (only the emergency stop works there)."""
        await self._sys.action.disarm()

    async def ready_to_arm(self) -> None:
        """On the ground: into HOLD, the mode in which PX4 arms."""
        await self._sys.action.hold()

    async def takeoff(self, alt_m: float) -> None:
        """PX4's own take-off of the armed drone; does not wait until it is up."""
        self._phase = "auto"
        await self._sys.action.set_takeoff_altitude(float(alt_m))
        await self._sys.action.takeoff()

    def release(self) -> None:
        """A person has taken over: nothing more is commanded, and the silence is on purpose."""
        self._phase = "ground"
        self._alive(False)
        self._beat(b"p")

    async def read_params(self) -> dict:
        """All parameters of PX4: {name: ("int" or "float", value)}."""
        allp = await self._sys.param.get_all_params()
        out = {p.name: ("int", p.value) for p in allp.int_params}
        out.update({p.name: ("float", p.value) for p in allp.float_params})
        return out

    async def get_param(self, name: str) -> float:
        return float(await self._sys.param.get_param_float(name))

    async def set_param(self, name: str, value: float) -> None:
        await self._sys.param.set_param_float(name, float(value))

    async def arm_and_takeoff(self, alt_m: float, timeout_s: float = 30.0, arm_wait_s: float = 0.0) -> None:
        await self._sys.action.set_takeoff_altitude(float(alt_m))
        await self.arm(arm_wait_s)
        self._phase = "auto"
        await self._sys.action.takeoff()
        t0 = time.monotonic()
        while self._st.alt_m < 0.9 * alt_m:
            if time.monotonic() - t0 > timeout_s:
                raise RuntimeError("takeoff timed out")
            await asyncio.sleep(0.2)

    async def close(self) -> None:
        self._alive(False)
        self._stop_beats()
        if self._phase == "ground" or not self._st.armed:
            self._beat(b"q")
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
