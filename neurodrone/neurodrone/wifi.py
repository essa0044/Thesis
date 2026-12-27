"""The Jetson's Wi-Fi off for the flight and on again afterwards (fly_mission.py --wifi-off): the proof that nothing on the ground takes part, and nobody has to be connected
to switch it.

The switch is `nmcli radio wifi on|off`. Over ssh Linux allows that only to root, so jetson/setup_flight.sh allows exactly these two commands without a password. NetworkManager
remembers "off" across a restart; so before it switches off, a small process of its own is started that switches on again after BACK_S, whatever has become of the flight program."""
from __future__ import annotations

import subprocess
from typing import Callable

NMCLI = "/usr/bin/nmcli"
BACK_S = 900.0  # longer than any flight


def state(run: Callable = subprocess.run) -> str:
    """enabled, disabled, or "" (not known: no NetworkManager)."""
    try:
        return run([NMCLI, "radio", "wifi"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


class Wifi:
    def __init__(self, run: Callable = subprocess.run, popen: Callable = subprocess.Popen, back_s: float = BACK_S):
        self.run, self.popen, self.back_s = run, popen, back_s
        self.timer = None

    def _switch(self, word: str) -> None:
        for cmd in (["sudo", "-n", NMCLI, "radio", "wifi", word], [NMCLI, "radio", "wifi", word]):
            try:
                if self.run(cmd, capture_output=True, text=True, timeout=10).returncode == 0:
                    return
            except (OSError, subprocess.TimeoutExpired):
                pass

    def __call__(self, on: bool) -> str:
        """Switch, and say what it is now (state())."""
        if not on and self.timer is None:
            try:
                self.timer = self.popen(["sh", "-c", f"sleep {self.back_s:g}; sudo -n {NMCLI} radio wifi on || {NMCLI} radio wifi on"], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                pass
        self._switch("on" if on else "off")
        now = state(self.run)
        if on and now == "enabled" and self.timer is not None:
            self.timer.kill()  # the shell; its sleep ends by itself and does nothing any more
            self.timer = None
        return now
