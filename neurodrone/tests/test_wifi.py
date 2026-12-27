"""neurodrone/wifi.py: off for the flight, and on again whatever happens."""
import subprocess
import types

from neurodrone import wifi


class System:
    """nmcli as the Jetson has it. allowed: the switch needs root, and sudo asks for no password (jetson/setup_flight.sh)."""

    def __init__(self, allowed=True):
        self.allowed, self.radio, self.timers = allowed, "enabled", []

    def run(self, cmd, **_kw):
        if cmd[-1] == "wifi":
            return types.SimpleNamespace(stdout=self.radio + "\n", returncode=0)
        if cmd[0] != "sudo" or not self.allowed:
            return types.SimpleNamespace(stdout="", returncode=8)
        self.radio = dict(on="enabled", off="disabled")[cmd[-1]]
        return types.SimpleNamespace(stdout="", returncode=0)

    def popen(self, cmd, **kw):
        t = types.SimpleNamespace(cmd=cmd, own_session=kw.get("start_new_session"), dead=False)
        t.kill = lambda: setattr(t, "dead", True)
        self.timers.append(t)
        return t


def test_off_and_on_again():
    s = System()
    w = wifi.Wifi(s.run, s.popen)
    assert w(False) == "disabled"
    assert w(True) == "enabled" and s.timers[0].dead


def test_it_comes_back_when_the_flight_program_dies():
    s = System()
    wifi.Wifi(s.run, s.popen, back_s=900)(False)
    t = s.timers[0]
    assert t.own_session and "sleep 900" in t.cmd[-1] and "radio wifi on" in t.cmd[-1]  # it does not end with the program


def test_the_timer_is_there_before_the_wifi_goes_off():
    s = System()
    seen = []
    s2 = types.SimpleNamespace(popen=lambda *a, **k: (seen.append(s.radio), s.popen(*a, **k))[1])
    wifi.Wifi(s.run, s2.popen)(False)
    assert seen == ["enabled"]


def test_not_allowed_is_said_and_harms_nothing():
    s = System(allowed=False)
    assert wifi.Wifi(s.run, s.popen)(False) == "enabled"


def test_a_computer_without_networkmanager():
    def run(*_a, **_k):
        raise FileNotFoundError("nmcli")
    assert wifi.state(run) == "" and wifi.Wifi(run, lambda *a, **k: (_ for _ in ()).throw(OSError()))(False) == ""


def test_a_hanging_nmcli_does_not_hold_the_flight():
    def run(*_a, **k):
        raise subprocess.TimeoutExpired("nmcli", k["timeout"])
    assert wifi.Wifi(run, System().popen)(True) == ""
