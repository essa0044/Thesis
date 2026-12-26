"""jetson/vio/nd_save_container.sh with a stand-in for docker: which orders does it give?"""
import os
import stat
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "jetson", "vio", "nd_save_container.sh")
FAKE = r'''#!/bin/bash
echo "docker $*" >> "$ND_LOG"
case "$1 $2" in
  "ps "*) [ -n "$ND_RUNNING" ] && echo isaac_ros_dev-aarch64-container; exit 0 ;;
  "exec "*) exit ${ND_NO_VSLAM:-0} ;;
  "image inspect") [ -e "$ND_HOME/tagged" ]; exit $? ;;
  "tag "*) [ "$3" = isaac_ros_dev-aarch64:before_nd ] && touch "$ND_HOME/tagged"; exit 0 ;;
esac
'''


def _run(tmp_path, *args, **env):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "docker").write_text(FAKE)
    (b / "docker").chmod(0o755 | stat.S_IEXEC)
    log = tmp_path / "log"
    log.write_text("")
    e = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", HOME=str(tmp_path), ND_HOME=str(tmp_path), ND_LOG=str(log), **env)
    r = subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=e)
    return r, log.read_text().splitlines()


def test_keeps_the_running_container_and_skips_the_build_from_then_on(tmp_path):
    cfg = tmp_path / ".isaac_ros_common-config"
    cfg.write_text("CONFIG_IMAGE_KEY=ros2_humble.realsense\n")
    for _ in range(2):
        r, log = _run(tmp_path, ND_RUNNING="1")
        assert r.returncode == 0, r.stdout + r.stderr
        assert any(x.startswith("docker commit isaac_ros_dev-aarch64-container isaac_ros_dev-aarch64:latest") for x in log)
    assert not any(x.startswith("docker tag") for x in log)  # the first image is kept once, not overwritten the second time
    assert cfg.read_text().splitlines() == ["CONFIG_IMAGE_KEY=ros2_humble.realsense", "CONFIG_SKIP_IMAGE_BUILD=1"]
    r, log = _run(tmp_path, "undo")
    assert "docker tag isaac_ros_dev-aarch64:before_nd isaac_ros_dev-aarch64:latest" in log
    assert cfg.read_text().splitlines() == ["CONFIG_IMAGE_KEY=ros2_humble.realsense"]


def test_refuses_without_a_container_or_without_the_vio(tmp_path):
    r, log = _run(tmp_path)
    assert r.returncode != 0 and "not running" in r.stdout and not any("commit" in x for x in log)
    r, log = _run(tmp_path, ND_RUNNING="1", ND_NO_VSLAM="1")
    assert r.returncode != 0 and "nd_vslam.sh" in r.stdout and not any("commit" in x for x in log)
