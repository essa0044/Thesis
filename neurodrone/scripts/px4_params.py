#!/usr/bin/env python3
"""PX4 parameters for indoor flight on visual-inertial odometry (stage 6, thesis Chapter 6), read and set over MAVLink.

    python scripts/px4_params.py show  --profile vio      # read and compare, change nothing
    python scripts/px4_params.py apply --profile vio --cam 0.15 -0.02 0.05 --yes   # set what differs, read back, REBOOT the Pixhawk
    python scripts/px4_params.py apply --profile vio --cam 0.15 -0.02 0.05 --lag 62 --yes   # the measured age of the positions (ms)
    python scripts/px4_params.py apply --profile failsafe --fence 3 2 --yes    # what PX4 does when something is lost
    python scripts/px4_params.py apply --profile log --yes     # PX4's own log also keeps the visual positions (needed by scripts/analyze_ulog.py)
    python scripts/px4_params.py show  --profile safety     # values to know before the first flight (read only)
    python scripts/px4_params.py nsh   --profile vio        # the same as `param set` lines for QGC's MAVLink console
    python scripts/px4_params.py reboot     # restart the Pixhawk without touching a plug (the drone's battery feeds the Jetson too). Only while disarmed

The vio profile is the set Bernas used on the same hardware (Orin Nano + D435i + Isaac ROS VSLAM, PX4 v1.15.4), plus
EKF2_EV_CTRL, which the PX4 VIO guide requires and his list does not show. Differences since 26 Dec 2026: the barometer
stays on as a second source of height, --cam tells PX4 where the camera sits, --lag how old a position is when it
arrives, and the positions come in over the USB cable (neurodrone/px4_link.py) instead of MAVROS and TELEM2; his way is
the profile telem2. The failsafe profile is ours. Both were flown in PX4 v1.17's own simulator with the odometry
interrupted, lost, and the whole Jetson "dead": results/sim_vio_gaps, results/sim_flight_program.
A parameter the installed PX4 does not have is reported, not set. Stop fly_mission.py first: only one program can use the cable.

Connection: USB to the Pixhawk 6C, found by itself; else --connect serial:///dev/ttyACM0:57600 (the baud rate is ignored on USB).
"""
import _path  # noqa: F401
import argparse
import asyncio
import sys

from neurodrone.px4_link import usb_url

# name: (value, why). Integers are written as int, floats as float; the type PX4 reports wins when setting.
PROFILES = {
    "vio": {
        "MAV_0_FORWARD": (0, "do not hand the positions that come in over USB on to the radio: they would fill it (7.7 kB/s, it takes 5.8), "
                             "and the emergency stop uses it"),
        "EKF2_EV_CTRL": (15, "fuse vision: horizontal position + vertical position + velocity + yaw (bits 0-3)"),
        "EKF2_HGT_REF": (3, "height reference = vision"),
        "EKF2_EV_DELAY": (50.0, "age of a position when it arrives (ms): --lag, measured by fly_mission.py and vio_load_test.py"),
        "EKF2_GPS_CTRL": (0, "no GPS indoors"),
        "SYS_HAS_GPS": (0, "PX4 must not look at the GPS at all: by a window it could take its home, the middle of the fence, from it"),
        "EKF2_BARO_CTRL": (1, "barometer on, second to the vision: without it PX4 has no height at all once the vision is gone"),
        "EKF2_RNG_CTRL": (0, "no range sensor"),
        "EKF2_MAG_TYPE": (5, "no magnetometer (steel and cables indoors); heading from vision"),
        "SYS_HAS_MAG": (0, "PX4 must not ask for a compass that is not used: it would not arm while its two compasses disagree near steel"),
        "EKF2_REQ_NSATS": (5, "as in Bernas's set (irrelevant with GPS off)"),
        "MAV_USEHILGPS": (1, "as in Bernas's set"),
    },
    # only for the way through MAVROS and a USB-to-serial adapter (jetson/vio/run_mavros_vio.sh)
    "telem2": {
        "MAV_1_CONFIG": (102, "MAVLink instance 1 on TELEM2 (the VIO pose from MAVROS on the Jetson)"),
        "SER_TEL2_BAUD": (921600, "TELEM2 at 921600 baud (USB-to-serial adapter on the Jetson)"),
        "UXRCE_DDS_CFG": (0, "uXRCE-DDS off: it would otherwise claim TELEM2"),
    },
    # no remote control, no GPS: whatever is lost, the drone goes down, at once
    "failsafe": {
        "COM_OBL_RC_ACT": (4, "program stopped or position gone: Land. Default 0 (Position mode) needs sticks: it drifted for up to 36 m in the simulator"),
        "COM_FAIL_ACT_T": (0.0, "act at once; default: 5 s of Hold first"),
        "COM_DISARM_PRFLT": (10.0, "armed but not taken off for this long: motors off (s); fly_mission.py bench switches it off for the bench only"),
        "EKF2_NOAID_TOUT": (2000000, "microseconds without the vision until its position counts as lost; default 5 s. PX4 takes 1 s off it, "
                                     "so this bridges pauses of about 1 s; with 1 s it began to land after a pause of 0.5 s"),
        "NAV_DLL_ACT": (3, "ground station, and with it the emergency stop, out of reach: Land; default: nothing"),
        "NAV_RCL_ACT": (3, "a gamepad was used and is gone: Land; default Return needs GPS"),
        "COM_LOW_BAT_ACT": (2, "battery critical: Land; default: only a warning"),
        "MPC_XY_VEL_MAX": (1.5, "a wrong position must not make it fast (m/s); default 12"),
        "MPC_Z_VEL_MAX_UP": (1.0, "the same upwards (m/s); default 3"),
        "MPC_TILTMAX_AIR": (20.0, "largest tilt (deg); default 45"),
    },
    # PX4 writes a log of every flight onto its SD card, from arming to disarming. By default it leaves the visual positions out, and then nobody can see from the
    # log when the last one arrived before a landing. (PX4's simulator has them in: that is how the flights of 27 Dec 2026 were explained.)
    "log": {
        "SDLOG_PROFILE": (129, "default topics (bit 0) and those for computer vision (bit 7)"),
        "SDLOG_MODE": (0, "from arming to disarming"),
    },
    # read-only: what the safety pilot must know before the first flight (never set by this script)
    "safety": {
        "COM_OF_LOSS_T": (None, "s without OFFBOARD setpoints before the failsafe"),
        "COM_OBL_RC_ACT": (None, "what PX4 does when OFFBOARD setpoints stop (0 Position, 1 Altitude, 2 Manual, 3 Return, 4 Land, 5 Hold)"),
        "COM_RC_IN_MODE": (None, "RC required? (the safety pilot's transmitter)"),
        "NAV_RCL_ACT": (None, "action on RC loss"),
        "NAV_DLL_ACT": (None, "action on ground-station link loss"),
        "COM_ARM_WO_GPS": (None, "arming without GPS allowed?"),
        "MPC_XY_VEL_MAX": (None, "max horizontal speed (m/s)"),
        "COM_DISARM_LAND": (None, "auto-disarm after landing (s)"),
    },
}
# "reboot required" in PX4 v1.17.0's own list
REBOOT_NEEDED = {"SDLOG_PROFILE", "SDLOG_MODE", "MAV_0_FORWARD", "EKF2_EV_DELAY", "EKF2_HGT_REF", "EKF2_MAG_TYPE", "SYS_HAS_MAG", "SYS_HAS_GPS", "MAV_1_CONFIG", "SER_TEL2_BAUD", "UXRCE_DDS_CFG"}


GIVEN = set()  # values that the command line gave


def add_camera(profile, cam):
    """--cam x y z: the camera's place in front of / right of / below the drone's centre (m), measured on the built drone.
    Without it PX4 takes the camera's circle for a movement of the drone whenever it turns on the spot."""
    if cam is None:
        return
    if profile != "vio":
        raise SystemExit("--cam belongs to --profile vio")
    for name, v in zip(("EKF2_EV_POS_X", "EKF2_EV_POS_Y", "EKF2_EV_POS_Z"), cam):
        if not -0.5 <= v <= 0.5:
            raise SystemExit(f"--cam is in metres: {v} cannot be right")
        PROFILES["vio"][name] = (float(v), "the camera's place on the drone (m)")


def add_lag(profile, lag_ms):
    """--lag ms: how old a position is when it arrives. PX4 takes the time of arrival minus this for the time of the picture."""
    if lag_ms is None:
        return
    if profile != "vio":
        raise SystemExit("--lag belongs to --profile vio")
    if not 5 <= lag_ms <= 300:
        raise SystemExit(f"--lag is in milliseconds: {lag_ms} cannot be right")
    PROFILES["vio"]["EKF2_EV_DELAY"] = (float(lag_ms), "age of a position when it arrives (ms), measured")
    GIVEN.add("EKF2_EV_DELAY")


def add_fence(profile, fence):
    """--fence r h: PX4 lands when its position is more than r m from the take-off point or higher than h m, whatever the flight
    program says. r = what the fly zone allows, less the ~1.5 m that the drone needs to come down."""
    if fence is None:
        return
    if profile != "failsafe":
        raise SystemExit("--fence belongs to --profile failsafe")
    r, h = fence
    if not (1.0 <= r <= 50.0 and 1.0 <= h <= 10.0):
        raise SystemExit(f"--fence is in metres: {r} {h} cannot be right")
    PROFILES["failsafe"].update({"GF_ACTION": (5, "outside the fence: Land"),
                                 "GF_MAX_HOR_DIST": (float(r), "fence: distance from the take-off point (m)"),
                                 "GF_MAX_VER_DIST": (float(h), "fence: height (m)")})


def nsh_lines(profile):
    out = [f"param set {k} {v}" for k, (v, _why) in PROFILES[profile].items() if v is not None]
    if profile == "vio":
        out.append("reboot")
    return out


def compare(profile, current):
    """current: {name: (type 'int'|'float', value)} -> rows (name, wanted, current, status, why)."""
    rows = []
    for name, (want, why) in PROFILES[profile].items():
        if name not in current:
            rows.append((name, want, None, "missing in this PX4", why))
            continue
        typ, val = current[name]
        if want is None:
            rows.append((name, None, val, "info", why))
        elif name == "EKF2_EV_DELAY" and name not in GIVEN and 5 <= float(val) <= 300:  # set before, perhaps measured: stays
            rows.append((name, val, val, "ok", why))
        elif (typ == "float" and abs(float(val) - float(want)) < 1e-6) or (typ == "int" and int(val) == int(want)):
            rows.append((name, want, val, "ok", why))
        else:
            rows.append((name, want, val, "differs", why))
    return rows


def print_rows(rows):
    for name, want, val, status, why in rows:
        print(f"{name:16s} {str(val):>10s} -> {str(want):>10s}  {status:20s} {why}", flush=True)


async def read_all(param):
    allp = await param.get_all_params()
    cur = {p.name: ("int", p.value) for p in allp.int_params}
    cur.update({p.name: ("float", p.value) for p in allp.float_params})
    return cur


async def run(a):
    from neurodrone.vehicle import _mavsdk
    System = _mavsdk()[0]
    drone = System()
    await drone.connect(system_address=a.connect)
    async for s in drone.core.connection_state():
        if s.is_connected:
            break
    if a.cmd == "reboot":
        try:
            await asyncio.wait_for(drone.action.reboot(), 10)
        except Exception as e:  # noqa: BLE001  it is armed, or it was gone before it could answer
            print(f"PX4 refuses or did not answer ({' '.join(repr(e).split())[:120]}). Is it armed? Then disarm first. Another way: QGroundControl > Vehicle Setup > Parameters > Tools > "
                  "Reboot Vehicle. (PX4's simulator always refuses.)", flush=True)
            return 1
        print("the Pixhawk restarts; wait 15 s", flush=True)
        return 0
    cur = await read_all(drone.param)
    rows = compare(a.profile, cur)
    print_rows(rows)
    if a.cmd != "apply":
        return 0
    if a.profile == "safety":
        print("the safety profile is read-only", flush=True)
        return 1
    todo = [r for r in rows if r[3] == "differs"]
    if not todo:
        print("nothing to change", flush=True)
        return 0
    if not a.yes:
        print(f"{len(todo)} parameters differ; run again with --yes to set them", flush=True)
        return 1
    for name, want, _val, _st, _why in todo:
        if cur[name][0] == "int":
            await drone.param.set_param_int(name, int(want))
        else:
            await drone.param.set_param_float(name, float(want))
    rows = compare(a.profile, await read_all(drone.param))
    print("\nafter setting:", flush=True)
    print_rows(rows)
    if any(r[0] in REBOOT_NEEDED for r in todo):
        print("\nRESTART the Pixhawk now (px4_params.py reboot, then wait 15 s): " + ", ".join(r[0] for r in todo if r[0] in REBOOT_NEEDED)
              + " take effect only then.", flush=True)
    return 0 if all(r[3] in ("ok", "missing in this PX4") for r in rows) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show", "apply", "nsh", "reboot"])
    ap.add_argument("--profile", choices=list(PROFILES), default="vio")
    ap.add_argument("--cam", type=float, nargs=3, metavar=("X", "Y", "Z"), default=None,
                    help="camera in front of / right of / below the drone's centre (m)")
    ap.add_argument("--fence", type=float, nargs=2, metavar=("R", "H"), default=None,
                    help="land when further than R m from the take-off point or higher than H m")
    ap.add_argument("--lag", type=float, default=None, metavar="MS", help="measured age of the VIO's positions on arrival (ms)")
    ap.add_argument("--connect", default=usb_url())
    ap.add_argument("--yes", action="store_true", help="really set the parameters (apply)")
    a = ap.parse_args(argv)
    add_camera(a.profile, a.cam)
    add_lag(a.profile, a.lag)
    add_fence(a.profile, a.fence)
    if a.cmd == "nsh":
        print("\n".join(nsh_lines(a.profile)), flush=True)
        return 0
    return asyncio.run(run(a))


if __name__ == "__main__":
    sys.exit(main())
