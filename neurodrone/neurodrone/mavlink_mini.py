"""The few MAVLink 2 messages that the link to PX4 writes and reads itself (px4_link.py). Only the standard library.

MAVLink frame, version 2: 0xFD, payload length, flags, flags, number, system, component, message id (3 bytes), payload without its
trailing zeros, checksum (CRC-16/MCRF4XX over everything after 0xFD plus one byte that belongs to the message type)."""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import List, Sequence

HEARTBEAT, COMMAND_LONG, SET_MODE, VISION_POSITION_ESTIMATE = 0, 76, 11, 102
SETPOINTS = (82, 84, 86)  # SET_ATTITUDE_TARGET, SET_POSITION_TARGET_LOCAL_NED, SET_POSITION_TARGET_GLOBAL_INT
CRC_EXTRA = {HEARTBEAT: 50, COMMAND_LONG: 152, VISION_POSITION_ESTIMATE: 158}
TYPE_GCS, TYPE_ONBOARD = 6, 18
CMD_LAND = 21
NAN21 = struct.pack("<21f", *[math.nan] * 21)
_MODES = {(1, 0): "MANUAL", (2, 0): "ALTCTL", (3, 0): "POSCTL", (5, 0): "ACRO", (6, 0): "OFFBOARD", (7, 0): "STABILIZED", (4, 1): "READY",
          (4, 2): "TAKEOFF", (4, 3): "HOLD", (4, 4): "MISSION", (4, 5): "RETURN_TO_LAUNCH", (4, 6): "LAND", (4, 8): "FOLLOW_ME"}


def crc(data: bytes, extra: int) -> int:
    c = 0xFFFF
    for b in data + bytes([extra]):
        t = b ^ (c & 0xFF)
        t ^= (t << 4) & 0xFF
        c = (c >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)
        c &= 0xFFFF
    return c


class Talker:
    """Writes messages as one system and component."""

    def __init__(self, sysid: int, compid: int):
        self.sysid, self.compid, self.seq = sysid, compid, 0

    def _pack(self, msgid: int, payload: bytes) -> bytes:
        payload = payload.rstrip(b"\0") or b"\0"
        head = struct.pack("<BBBBBBHB", len(payload), 0, 0, self.seq, self.sysid, self.compid, msgid & 0xFFFF, msgid >> 16)
        self.seq = (self.seq + 1) % 256
        return b"\xfd" + head + payload + struct.pack("<H", crc(head + payload, CRC_EXTRA[msgid]))

    def heartbeat(self) -> bytes:
        return self._pack(HEARTBEAT, struct.pack("<IBBBBB", 0, TYPE_ONBOARD, 8, 0, 4, 3))  # no autopilot, active

    def vision(self, usec: int, p: Sequence[float], rpy: Sequence[float], reset_counter: int) -> bytes:
        """Position (NED, m) and attitude (rad) from the visual odometry; accuracy unknown: PX4 then takes its own parameters."""
        return self._pack(VISION_POSITION_ESTIMATE, struct.pack("<Q6f", int(usec), *p, *rpy) + NAN21 + bytes([reset_counter % 256]))

    def command(self, cmd: int, target_sys: int, target_comp: int, p1=0.0, p2=0.0, p3=0.0, p4=0.0, p5=0.0, p6=0.0, p7=0.0) -> bytes:
        return self._pack(COMMAND_LONG, struct.pack("<7fHBBB", p1, p2, p3, p4, p5, p6, p7, cmd, target_sys, target_comp, 0))


@dataclass
class Frame:
    msgid: int
    sysid: int
    compid: int
    payload: bytes
    raw: bytes


class Framer:
    """Takes a stream of bytes apart into messages, wherever the pieces are cut. Checksums are only looked at for the messages above."""

    def __init__(self):
        self._b = bytearray()

    def feed(self, data: bytes) -> List[Frame]:
        self._b += data
        b, out, i = self._b, [], 0
        while i < len(b):
            if b[i] == 0xFD:
                if len(b) - i < 10:
                    break
                n = 12 + b[i + 1] + (13 if b[i + 2] & 1 else 0)
                sysid, compid, msgid, at = b[i + 5], b[i + 6], b[i + 7] | b[i + 8] << 8 | b[i + 9] << 16, 10
            elif b[i] == 0xFE:
                if len(b) - i < 6:
                    break
                n = 8 + b[i + 1]
                sysid, compid, msgid, at = b[i + 3], b[i + 4], b[i + 5], 6
            else:
                i += 1
                continue
            if len(b) - i < n:
                if self._stuck(i, n):
                    i += 1
                    continue
                break
            raw = bytes(b[i:i + n])
            ln = raw[1]
            good = True
            if msgid in CRC_EXTRA:
                good = crc(raw[1:at + ln], CRC_EXTRA[msgid]) == raw[at + ln] | raw[at + ln + 1] << 8
            elif len(b) - i > n:
                good = b[i + n] in (0xFD, 0xFE)
            if not good:
                i += 1
                continue
            out.append(Frame(msgid, sysid, compid, raw[at:at + ln], raw))
            i += n
        del b[:i]
        return out

    def _stuck(self, i: int, n: int) -> bool:
        """A start byte by chance would make us wait for up to 280 bytes: give up if a whole good heartbeat lies inside."""
        j = self._b.find(b"\xfd\x09", i + 1)
        while 0 <= j and j + 21 <= len(self._b):
            f = self._b[j:j + 21]
            if f[7] == f[8] == f[9] == 0 and crc(bytes(f[1:19]), CRC_EXTRA[HEARTBEAT]) == f[19] | f[20] << 8:
                return True
            j = self._b.find(b"\xfd\x09", j + 1)
        return False


def heartbeat_fields(f: Frame) -> dict:
    p = f.payload.ljust(9, b"\0")
    custom, typ, _autopilot, base = struct.unpack_from("<IBBB", p)
    return dict(type=typ, base_mode=base, custom_mode=custom)


def px4_mode(custom_mode: int) -> str:
    main, sub = (custom_mode >> 16) & 0xFF, (custom_mode >> 24) & 0xFF
    return _MODES.get((main, sub if main == 4 else 0), f"{main}:{sub}")
