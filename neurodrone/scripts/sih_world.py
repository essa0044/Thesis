#!/usr/bin/env python3
"""The world around PX4's simulated drone, so that the program of the REAL drone (scripts/fly_mission.py) can fly in it unchanged.

PX4's own simulator (SIH) flies the drone; it has no cameras. This program plays everything that sits on the real drone in front
of the flight program:

    the VIO       the simulator's true pose of the CAMERA + noise, in ROS axes, some ms late, 60 per second
    the camera    colour and depth pictures of a few coloured boxes in a room, drawn from the true pose
    the bridge    neurodrone/bridge.py itself, with the pictures as the same bytes ROS 2 would deliver
    the VLM       a small server that answers like Ollama after some seconds and finds coloured things (--vlm-port)

and it can make each of them fail while the drone flies. Commands on its standard input, one JSON object per line:
    {"pause": 0.8}      no positions for 0.8 s, then right again
    {"lost": 0.8}       the same, but way and turn in the meantime are missing for good: it goes on where it was
    {"newframe": 0.8}   the same, but it begins again at zero, with the way the camera looks now as its new "north"
    {"jump": 1.0}       all positions shifted by 1 m from now on;  {"jump_up": 0.5} the height
    {"gone": true}      no positions any more
    {"tracking": 1.5}   "tracking lost" is reported for 1.5 s, positions go on
    {"depth": "stop"}   depth pictures stop; "freeze" the same picture again and again, "blank" nothing measured, "ok"
    {"vlm": "hang"}     the VLM never answers; "ok"
Used by scripts/sim_flight_tests.py."""
import _path  # noqa: F401
import argparse
import base64
import io
import json
import math
import multiprocessing as mp
import os
import struct
import sys
import threading
import time
import zlib
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from neurodrone import mission as M
from neurodrone.bridge import BridgeCore

Box = namedtuple("Box", "centre half colour")  # NED (m), half size (m), RGB
COLOURS = {"red": (200, 20, 20), "blue": (20, 40, 200), "green": (20, 160, 40), "yellow": (210, 190, 20), "wall": (170, 165, 150)}
DEPTH_CAM = M.Pinhole(640, 360, 2 * math.atan(320 / 322.0))  # the D435i's depth beside the VIO: 640x360, 89.6 deg
COLOR_CAM = M.Pinhole(1280, 720, math.radians(69.4))
ROOM = [Box((9.0, 0.0, -2.0), (0.2, 7.0, 2.0), COLOURS["wall"]), Box((-5.0, 0.0, -2.0), (0.2, 7.0, 2.0), COLOURS["wall"]),
        Box((2.0, 7.0, -2.0), (7.0, 0.2, 2.0), COLOURS["wall"]), Box((2.0, -7.0, -2.0), (7.0, 0.2, 2.0), COLOURS["wall"])]
WORLDS = {
    "free": ROOM + [Box((5.0, -1.8, -0.4), (0.25, 0.25, 0.4), COLOURS["red"]), Box((4.5, 3.5, -0.4), (0.25, 0.25, 0.4), COLOURS["blue"])],
    # a pole 2.5 m ahead on the straight way to the red box
    "pole": ROOM + [Box((5.5, -1.0, -0.4), (0.25, 0.25, 0.4), COLOURS["red"]), Box((2.7, -0.1, -1.25), (0.08, 0.08, 1.25), COLOURS["yellow"])],
    # what the drone looks for (the red box) is not there
    "notthere": ROOM + [Box((4.5, 3.5, -0.4), (0.25, 0.25, 0.4), COLOURS["blue"]), Box((-2.0, -3.0, -0.4), (0.25, 0.25, 0.4), COLOURS["green"])],
    "poleonly": ROOM + [Box((2.7, -0.1, -1.25), (0.08, 0.08, 1.25), COLOURS["yellow"])],
    # the red box behind the drone's right shoulder: the search has to turn
    "behind": ROOM + [Box((-1.5, 4.5, -0.4), (0.25, 0.25, 0.4), COLOURS["red"])],
    # a wall straight ahead, 3.5 m
    "wall": ROOM + [Box((3.7, 0.0, -1.5), (0.2, 3.0, 1.5), COLOURS["wall"])],
    # the red box 4 m away, so many degrees to the right of straight ahead: how long does the search take?
    **{f"at{deg}": ROOM + [Box((4 * math.cos(math.radians(deg)), 4 * math.sin(math.radians(deg)), -0.4), (0.25, 0.25, 0.4), COLOURS["red"])] for deg in range(0, 360, 15)},
}


# ----------------------------------------------------------------------------- the VIO
def _quat(R):
    """Rotation matrix -> (x, y, z, w), w >= 0."""
    K = np.array([[R[0, 0] - R[1, 1] - R[2, 2], 0, 0, 0], [R[0, 1] + R[1, 0], R[1, 1] - R[0, 0] - R[2, 2], 0, 0],
                  [R[0, 2] + R[2, 0], R[1, 2] + R[2, 1], R[2, 2] - R[0, 0] - R[1, 1], 0],
                  [R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1], R[0, 0] + R[1, 1] + R[2, 2]]]) / 3.0
    q = np.linalg.eigh(K, UPLO="L")[1][:, 3]
    return tuple(q if q[3] >= 0 else -q)


def vio_pose(now, start, cam):
    """True poses (n, e, d, roll, pitch, yaw; m, rad) now and at the start -> what cuVSLAM reports: the camera's way since the start,
    ROS axes (x forward, y left, z up), quaternion (x, y, z, w). Its axes are level and point where the camera looked at the start."""
    def R(p):
        return M.R_ned_from_frd(*np.degrees(p[3:6]))
    cam = np.asarray(cam, float)
    Rz = M.R_ned_from_frd(0, 0, math.degrees(start[5]))
    p = Rz.T @ ((np.asarray(now[:3]) + R(now) @ cam) - (np.asarray(start[:3]) + R(start) @ cam))
    D = np.diag([1.0, -1.0, -1.0])
    return (float(p[0]), float(-p[1]), float(-p[2])), tuple(float(v) for v in _quat(D @ (Rz.T @ R(now)) @ D))


def _mul(a, b):
    """Two quaternions (x, y, z, w): first b, then a."""
    (ax, ay, az, aw), (bx, by, bz, bw) = a, b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _heading(q):
    x, y, z, w = q
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


class Frame:
    """The coordinate system in which the VIO reports. Nothing ties it to the floor, to "level" or to PX4's heading: its zero and its axes are where the camera
    was when the VIO was started, and after a loss of the tracking NVIDIA does not promise the same system any more (cuvslam.h, release 3.2)."""

    def __init__(self, above: float = 0.0, nose_down_deg: float = 0.0):
        """above: the VIO was started so much higher than where the drone stands at the take-off (m); nose_down_deg: and tilted."""
        a = math.radians(nose_down_deg)
        self.A = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])  # ROS axes: x forward, z up
        self.t = np.array([0.0, 0.0, -above])
        self.q = _quat(self.A)

    def of(self, p, q):
        """A pose in the ideal system (vio_pose) -> as it is reported."""
        return tuple(float(v) for v in self.A @ np.asarray(p, float) + self.t), _mul(self.q, q)

    def _turned(self, a: float):
        self.A = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
        self.q = _quat(self.A)

    def go_on_from(self, before, now) -> None:
        """before: the last pose as it was reported; now: the ideal one after the loss."""
        self._turned(_heading(before[1]) - _heading(now[1]))
        self.t = np.asarray(before[0], float) - self.A @ np.asarray(now[0], float)

    def begin_again(self, now) -> None:
        self._turned(-_heading(now[1]))
        self.t = -self.A @ np.asarray(now[0], float)


# ----------------------------------------------------------------------------- the camera
def image_bytes(stamp: float, enc: str, a: np.ndarray) -> bytes:
    """A picture as ROS 2 sends it: sensor_msgs/Image, CDR little-endian."""
    out = bytearray()

    def u32(v):
        out.extend(b"\0" * (-len(out) % 4) + struct.pack("<I", v))

    def text(t):
        u32(len(t) + 1)
        out.extend(t.encode() + b"\0")
    sec = int(math.floor(stamp))
    u32(sec)
    u32(int(round((stamp - sec) * 1e9)))
    text("camera_optical_frame")
    u32(a.shape[0])
    u32(a.shape[1])
    text(enc)
    out.append(0)
    u32(a.strides[0])
    u32(a.nbytes)
    return b"\x00\x01\x00\x00" + bytes(out) + a.tobytes()


def draw(pos, R, cam, boxes, far=30.0):
    """What a camera at pos (NED) with the attitude R (FRD -> NED) sees: (depth along its axis in m, inf = nothing; RGB)."""
    cx, cy = cam.c
    y = ((np.arange(cam.width) + 0.5 - cx) / cam.f)[None, :]
    z = ((np.arange(cam.height) + 0.5 - cy) / cam.f)[:, None]
    d = np.stack(np.broadcast_arrays(1.0, y, z), -1) @ R.T  # x-component of the ray = 1, so t = depth
    d = np.where(np.abs(d) < 1e-9, 1e-9, d)
    best = np.where(d[..., 2] > 1e-6, -pos[2] / d[..., 2], np.inf)  # the floor
    best = np.where((best > 0) & (best < far), best, np.inf)
    hit = pos[None, None, :2] + np.where(np.isfinite(best), best, 0.0)[..., None] * d[..., :2]
    tiles = ((np.floor(hit[..., 0] / 0.5) + np.floor(hit[..., 1] / 0.5)) % 2).astype(bool)
    rgb = np.where(tiles[..., None], 120, 90).astype(np.uint8).repeat(3, -1)
    rgb[~np.isfinite(best)] = (205, 210, 215)
    for b in boxes:
        lo, hi = np.asarray(b.centre) - b.half, np.asarray(b.centre) + b.half
        t1, t2 = (lo - pos) / d, (hi - pos) / d
        tn, tf = np.minimum(t1, t2).max(-1), np.maximum(t1, t2).min(-1)
        see = (tf >= tn) & (tn > 0) & (tn < best)
        best = np.where(see, tn, best)
        rgb[see] = b.colour
    return best, rgb


def depth_mm(z, scale, rng, dropout=0.05, noise=0.005, near=0.25, far=10.0):
    """Drawn depth -> the D435i's picture: enlarged, noise growing with the square of the distance, holes, whole millimetres."""
    z = np.repeat(np.repeat(np.asarray(z, np.float32), scale, 0), scale, 1)
    ok = np.isfinite(z) & (z >= near) & (z <= far) & (rng.random(z.shape, np.float32) >= dropout)
    z = np.where(ok, z, 0.0)
    return np.clip((z + rng.standard_normal(z.shape, np.float32) * noise * z * z) * 1000.0, 0, 65535).astype(np.uint16)


# ----------------------------------------------------------------------------- the VLM
def find_colour(jpeg: bytes, instruction: str) -> str:
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"), np.int16)
    name = next((c for c in COLOURS if c in instruction.lower()), None)
    if name is None:
        return '{"found": false}'
    see = (np.abs(a - np.array(COLOURS[name], np.int16)) < 60).all(-1)
    v, u = np.nonzero(see)
    if u.size < 0.0002 * see.size:
        return '{"found": false}'
    h, w = see.shape
    lo, hi = np.percentile(u, [1, 99]), np.percentile(v, [1, 99])
    return json.dumps(dict(found=True, box=[int(round(1000 * x)) for x in (lo[0] / w, hi[0] / h, (lo[1] + 1) / w, (hi[1] + 1) / h)]))


def missed(text: str, miss: float, rng) -> str:
    """The answer of a VLM that does not see the object in this share of the pictures, each time by chance."""
    return '{"found": false}' if miss > 0 and rng.random() < miss else text


def vlm_server(port, delay_s, hang, miss=0.0, seed=0):
    """Answers like Ollama. hang: a multiprocessing Event; while it is set nothing is answered."""
    model, rng = "qwen3-vl:4b-instruct", np.random.default_rng(seed)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj):
            b = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            info = dict(name=model, size=4_000_000_000, size_vram=4_000_000_000, digest="stand-in", context_length=2048, details={})
            self._send({"version": "stand-in"} if self.path == "/api/version" else {"models": [info]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
            if self.path != "/api/chat":
                return self._send({"done": True})
            msg = body["messages"][-1]
            text = missed(find_colour(base64.b64decode(msg["images"][0]), msg["content"]), miss, rng)
            time.sleep(delay_s)
            while hang.is_set():
                time.sleep(0.1)
            try:
                self._send({"message": {"role": "assistant", "content": text}, "done": True})
            except OSError:
                pass  # the flight program has cut the call off
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    s.daemon_threads, s.timeout, parent = True, 0.5, os.getppid()
    while os.getppid() == parent:
        s.handle_request()


# ----------------------------------------------------------------------------- everything together
def pictures(a, pose, state, stop):
    """Own process: draws colour and depth from the newest true pose. pose: 7 shared numbers (time, n, e, d, r, p, y)."""
    core = BridgeCore(shm_dir=a.shm_dir, ports=())
    rng = np.random.default_rng(a.seed)
    boxes, cam = WORLDS[a.world], np.asarray(a.cam, float)
    small_d = M.Pinhole(DEPTH_CAM.width // 4, DEPTH_CAM.height // 4, DEPTH_CAM.hfov_rad)
    small_c = M.Pinhole(COLOR_CAM.width // 4, COLOR_CAM.height // 4, COLOR_CAM.hfov_rad)
    for name, c in (("color", COLOR_CAM), ("depth", DEPTH_CAM)):
        core.on_info(name, c.width, c.height, c.f, *c.c)
    frozen = None
    k, t_next, parent = 0, time.monotonic(), os.getppid()
    while not stop.is_set() and os.getppid() == parent:
        with pose.get_lock():
            p = np.array(pose[:])
        if p[0] == 0:
            time.sleep(0.05)
            continue
        R = M.R_ned_from_frd(*np.degrees(p[4:7]))
        eye = p[1:4] + R @ cam
        what = state.value.decode()
        if what != "stop":
            if what != "freeze" or frozen is None:
                frozen = depth_mm(draw(eye, R, small_d, boxes)[0], 4, rng, dropout=1.0 if what == "blank" else 0.05)
            core.on_image("depth", image_bytes(p[0], "16UC1", frozen))
        if k % max(1, int(round(a.depth_hz / a.color_hz))) == 0:
            rgb = draw(eye, R, small_c, boxes)[1]
            core.on_image("color", image_bytes(p[0], "rgb8", np.repeat(np.repeat(rgb, 4, 0), 4, 1)))
        k += 1
        t_next = max(t_next + 1 / a.depth_hz, time.monotonic() - 0.1)
        time.sleep(max(0.0, t_next - time.monotonic()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instance", type=int, default=0)
    ap.add_argument("--world", choices=sorted(WORLDS), default="free")
    ap.add_argument("--cam", type=float, nargs=3, default=[0.15, 0.0, 0.05], help="camera in front of / right of / below the centre (m)")
    ap.add_argument("--shm-dir", default=None)
    ap.add_argument("--ports", type=int, nargs="*", default=None, help="who gets the positions")
    ap.add_argument("--vlm-port", type=int, default=0)
    ap.add_argument("--vlm-s", type=float, default=4.7, help="seconds per answer (the Jetson: 4.69)")
    ap.add_argument("--vlm-miss", type=float, default=0.0, help="in this share of the pictures it does not see the object, by chance")
    ap.add_argument("--vio-hz", type=float, default=60.0)
    ap.add_argument("--vio-lag-ms", type=float, default=50.0)
    ap.add_argument("--vio-above", type=float, default=0.0, help="the VIO was started so much higher than where the drone now stands, e.g. on a table (m)")
    ap.add_argument("--vio-nose-down", type=float, default=0.0, help="the VIO was started with the camera tilted (deg)")
    ap.add_argument("--noise-m", type=float, default=0.005)
    ap.add_argument("--noise-deg", type=float, default=0.2)
    ap.add_argument("--depth-hz", type=float, default=30.0)
    ap.add_argument("--color-hz", type=float, default=6.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="world.npz", help="the truth and the events")
    a = ap.parse_args(argv)
    from sim_vio_gaps import euler
    a.shm_dir = a.shm_dir or f"/dev/shm/nd_sim_{a.instance}"
    os.makedirs(a.shm_dir, exist_ok=True)
    ports = a.ports if a.ports is not None else [17701 + 10 * a.instance, 17702 + 10 * a.instance]
    os.environ["MAVLINK20"] = "1"
    from pymavlink import mavutil
    pose, state, stop, hang = mp.Array("d", 7), mp.Array("c", 16), mp.Event(), mp.Event()
    state.value = b"ok"
    kids = [mp.Process(target=pictures, args=(a, pose, state, stop), daemon=True)]
    if a.vlm_port:
        by_chance = [a.seed, zlib.crc32(a.world.encode())]  # the same misses for every search with the same seed and world
        kids.append(mp.Process(target=vlm_server, args=(a.vlm_port, a.vlm_s, hang, a.vlm_miss, by_chance), daemon=True))
    for p in kids:
        p.start()
    orders, events, truth = [], [], []

    def listen():
        for line in sys.stdin:
            try:
                orders.append(json.loads(line))
            except ValueError:
                print("not understood:", line, file=sys.stderr)
        stop.set()  # whoever started us is gone
    threading.Thread(target=listen, daemon=True).start()
    gt = mavutil.mavlink_connection(f"udpin:127.0.0.1:{19410 + a.instance}")
    core = BridgeCore(shm_dir=None, ports=ports)
    rng = np.random.default_rng(a.seed + 1)
    ref = start = cur = None
    frame = Frame(a.vio_above, a.vio_nose_down)
    silent_until, loss, before, no_track_until = -1.0, None, None, -1.0
    pending, t_next, t_status = [], time.monotonic(), 0.0
    print("WORLD READY", flush=True)
    while not stop.is_set():
        m = gt.recv_match(type="HIL_STATE_QUATERNION", blocking=True, timeout=0.002)
        now, wall = time.monotonic(), time.time()
        if m is not None:
            ref = ref or (m.lat, m.lon, m.alt)
            n = (m.lat - ref[0]) * 1e-7 * 111194.93
            e = (m.lon - ref[1]) * 1e-7 * 111194.93 * math.cos(math.radians(ref[0] * 1e-7))
            cur = np.array([n, e, -(m.alt - ref[2]) * 1e-3, *euler(m.attitude_quaternion)])
            start = cur if start is None else start
            truth.append((wall, *cur))
            with pose.get_lock():
                pose[:] = [wall, *cur]
        while orders:
            c = orders.pop(0)
            events.append(dict(t=wall, **c))
            for how in ("pause", "lost", "newframe"):
                if how in c and cur is not None:
                    silent_until, loss = now + float(c[how]), how
                    before = frame.of(*vio_pose(cur, start, a.cam))
            if "gone" in c:
                silent_until = float("inf")
            if "jump" in c:
                frame.t = frame.t + np.array([float(c["jump"]), 0.0, 0.0])
            if "jump_up" in c:
                frame.t = frame.t + np.array([0.0, 0.0, float(c["jump_up"])])
            if "tracking" in c:
                no_track_until = now + float(c["tracking"])
            if "depth" in c:
                state.value = str(c["depth"]).encode()
            if "vlm" in c:
                (hang.set if c["vlm"] == "hang" else hang.clear)()
            if "stop" in c:
                stop.set()
        if cur is not None and now >= t_next:
            t_next = max(t_next + 1 / a.vio_hz, now - 1 / a.vio_hz)
            if now >= silent_until:
                p, q = vio_pose(cur, start, a.cam)
                if loss == "lost":
                    frame.go_on_from(before, (p, q))
                elif loss == "newframe":
                    frame.begin_again((p, q))
                loss = None
                p, q = frame.of(p, q)
                p = np.array(p) + rng.normal(0, a.noise_m, 3)
                half = np.radians(rng.normal(0, a.noise_deg, 3)) / 2  # a small turn on top
                x, y, z, w = q
                q = (x + w * half[0] + y * half[2] - z * half[1], y + w * half[1] + z * half[0] - x * half[2],
                     z + w * half[2] + x * half[1] - y * half[0], w - x * half[0] - y * half[1] - z * half[2])
                pending.append((now + a.vio_lag_ms / 1000, wall, tuple(p), q))
        while pending and pending[0][0] <= now:
            _, stamp, p, q = pending.pop(0)
            core.on_pose(stamp, p, q)
        if now >= t_status and now >= silent_until:
            t_status = now + 1 / a.vio_hz
            core.on_status(2 if now < no_track_until else 1, 0.012)
    np.savez_compressed(a.out, truth=np.array(truth), events=json.dumps(events), world=a.world)
    return 0


if __name__ == "__main__":
    sys.exit(main())
