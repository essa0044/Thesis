"""jetson/day.sh, setup_flight.sh and pack.sh with stand-ins for the Jetson's commands: what do they say, and which orders do they give?"""
import os
import re
import subprocess
import tarfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
JETSON = os.path.join(HERE, "..", "..", "jetson")

# Every stand-in writes down how it was called; what it answers comes from the environment.
FAKES = {
    "sudo": '''
if [ "$1" = -n ] && [ "$2" = -l ]; then [ -e "$ND_HOME/rule" ]; exit; fi
[ "$1" = -v ] && exit 0
[ "$1" = visudo ] && { grep -q "NOPASSWD: /usr/bin/nmcli radio wifi on, /usr/bin/nmcli radio wifi off$" "$3"; exit; }
[ "$1" = install ] && { cp "$8" "$ND_HOME/rule"; exit; }
[ "$1" = tee ] && { cat > "$2"; exit; }
exit 0''',
    "nvpmodel": 'echo "NV Power Mode: ${ND_POWER:-MAXN_SUPER}"',
    "systemctl": '''
[ "$1" = get-default ] && { echo multi-user.target; exit; }
[ "$1" = show ] && { echo "Environment=LLAMA_ARG_CACHE_RAM=${ND_CACHE:-0}"; exit; }
[ "$1" = is-active ] && { [ -n "${ND_MODEM:-}" ]; exit; }
exit 0''',
    "curl": '[ -n "${ND_NO_OLLAMA:-}" ] || echo \'{"models":[{"name":"qwen3-vl:4b-instruct"}]}\'',
    "swapon": "echo /ssd/swapfile",
    "docker": '[ "$1" = ps ] && { echo isaac_ros_dev-aarch64-container; exit; }; exit 0',
    "nmcli": 'echo "${ND_WIFI:-enabled}"',
    "hostname": 'echo "192.168.55.1 192.168.43.17 172.17.0.1 fe80::1"',
    "pgrep": '[ -n "${ND_RUNS:-}" ] && { echo "123 python scripts/fly_mission.py mission"; exit 0; }; exit 1',
    "jetson_clocks": "exit 0",
    "git": '''
case "$*" in *fetch*) [ -z "${ND_OFFLINE:-}" ]; exit ;; *rev-list*) echo "${ND_BEHIND:-0}" ;; *log*) echo "abc1234, 2026-12-28" ;; *status*) printf "${ND_DIRTY:-}" ;; esac
exit 0''',
}


@pytest.fixture
def jetson(tmp_path):
    b, root = tmp_path / "bin", tmp_path / "root"
    b.mkdir()
    for name, body in FAKES.items():
        (b / name).write_text(f'#!/bin/bash\necho "{name} $*" >> "$ND_LOG"\n{body}\n')
        (b / name).chmod(0o755)
    for d in ("proc/sys/vm", "etc/systemd/system/ollama.service.d", "etc/sudoers.d", "sys/bus/usb/devices/2-1", "dev"):
        (root / d).mkdir(parents=True)
    (root / "proc/meminfo").write_text("MemAvailable:  6291456 kB\n")
    (root / "etc/systemd/system/ollama.service.d/nd-priority.conf").write_text("")
    for k, v in dict(idVendor="8086", idProduct="0b3a", speed="5000").items():
        (root / "sys/bus/usb/devices/2-1" / k).write_text(v + "\n")
    (tmp_path / "log").write_text("")

    def run(script, *args, **env):
        e = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", HOME=str(tmp_path), ND_HOME=str(tmp_path), ND_LOG=str(tmp_path / "log"), ND_ROOT=str(root), ND_SSD="/",
                 USER="essa04", ND_VENV=str(tmp_path / "venv"), **env)
        r = subprocess.run(["bash", os.path.join(JETSON, script), *args], capture_output=True, text=True, env=e, timeout=60)
        return r, (tmp_path / "log").read_text()
    run.home, run.root = tmp_path, root
    return run


def _noes(r):
    return set(re.findall(r"^  NO    (\S+(?: \S+)?)  ", r.stdout, re.M))


def test_a_good_day(jetson):
    r, log = jetson("day.sh", "--look")
    assert r.returncode == 0 and _noes(r) == set() and "READY" in r.stdout, r.stdout + r.stderr
    assert "ssh " in r.stdout and "192.168.43.17" in r.stdout and "172.17.0.1" not in r.stdout  # Docker's own address helps nobody
    assert "sudo" not in log and "jetson_clocks" not in log  # --look changes nothing


@pytest.mark.parametrize("env, name, says", [
    (dict(ND_BEHIND="3"), "program", "git pull"), (dict(ND_POWER="15W"), "power mode", "setup_vio.sh"), (dict(ND_CACHE="8192"), "prompt cache", "setup_tools.sh"),
    (dict(ND_NO_OLLAMA="1"), "Ollama", "restart ollama"), (dict(ND_RUNS="1"), "leftovers", "pkill -9 -f fly_mission"), (dict(ND_DIRTY=" M a.py\\n"), "program", "changed on the Jetson")])
def test_what_is_wrong_is_said_with_the_way_out(jetson, env, name, says):
    r, _ = jetson("day.sh", "--look", **env)
    assert r.returncode == 1 and _noes(r) == {name} and says in r.stdout, r.stdout


def test_the_camera_on_the_slow_port(jetson):
    (jetson.root / "sys/bus/usb/devices/2-1/speed").write_text("480\n")
    r, _ = jetson("day.sh", "--look")
    assert _noes(r) == {"camera"} and "USB 2" in r.stdout


def test_no_internet_is_no_reason_to_stop(jetson):
    r, _ = jetson("day.sh", "--look", ND_OFFLINE="1")
    assert r.returncode == 0 and "nobody knows whether it is the newest" in r.stdout


def test_a_running_test_is_not_disturbed(jetson):
    """The script restarts Ollama."""
    r, log = jetson("day.sh", ND_RUNS="1")
    assert r.returncode == 1 and "A test is running" in r.stdout and "jetson_clocks" not in log


def test_the_wifi_rule_allows_two_commands_and_nothing_else(jetson):
    r, log = jetson("setup_flight.sh")
    rule = (jetson.home / "rule").read_text()
    assert rule == "essa04 ALL=(root) NOPASSWD: /usr/bin/nmcli radio wifi on, /usr/bin/nmcli radio wifi off\n"
    assert log.index("sudo visudo -cf") < log.index("sudo install -m 0440")  # a broken rule would lock everybody out of sudo
    r, _ = jetson("setup_flight.sh", "--check")
    assert "ok    the Wi-Fi may be switched without a password" in r.stdout


def test_check_changes_nothing(jetson):
    r, log = jetson("setup_flight.sh", "--check", ND_MODEM="1")
    assert r.returncode == 1 and not (jetson.home / "rule").exists() and "mask" not in log and r.stdout.count("TODO") >= 2


def test_results_are_packed_and_the_way_to_the_laptop_is_shown(jetson):
    d = jetson.home / "nd_results" / "stage6a" / "full_1"
    d.mkdir(parents=True)
    (d / "summary.json").write_text("{}")
    r, _ = jetson("pack.sh", "stage6a")
    f = [x for x in os.listdir(jetson.home) if x.endswith(".tgz")]
    assert r.returncode == 0 and len(f) == 1 and f[0].startswith("stage6a_")
    assert "stage6a/full_1/summary.json" in tarfile.open(jetson.home / f[0]).getnames()
    lines = [x for x in r.stdout.splitlines() if "scp " in x]
    assert len(lines) == 2 and "192.168.55.1" in lines[0] and lines[0].endswith("$HOME\\Downloads") and "192.168.43.17" in lines[1]


def test_a_wrong_name_says_what_there_is(jetson):
    (jetson.home / "nd_results" / "stage6a").mkdir(parents=True)
    r, _ = jetson("pack.sh", "stage7")
    assert r.returncode == 1 and "stage6a" in r.stdout
    assert "stage6a" in jetson("pack.sh")[0].stdout
