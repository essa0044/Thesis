"""sim/stage2c.sh with stand-ins for the GPU, PX4, Ollama, screen and the series (26 Dec 2026: another job had filled the
workstation's GPU, Ollama put 3 % of the model on it, and the script only said NOT STARTED)."""
import os
import shutil
import stat
import subprocess

import pytest

KIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
pytestmark = pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash")


def _exe(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _setup(tmp, gpu_lines):
    """gpu_lines: 'free used total util' per call of nvidia-smi; the last one repeats."""
    (tmp / "gpu").write_text("\n".join(gpu_lines) + "\n")
    b = tmp / "bin"
    _exe(b / "nvidia-smi", f"""#!/bin/bash
case "$*" in
  *memory.free*) head -1 {tmp}/gpu; [ $(wc -l < {tmp}/gpu) -gt 1 ] && sed -i 1d {tmp}/gpu; true;;
  *compute-apps*) echo "4242, python3, 45000 MiB";;
  *) echo "NVIDIA RTX 6000 Ada Generation, 49140 MiB";;
esac
""")
    _exe(b / "ollama", '#!/bin/sh\n[ "$1" = list ] && echo "qwen3-vl:4b-instruct  84f7ed8042fa  3.3 GB"\n')
    _exe(b / "curl", '#!/bin/sh\necho "{\\"version\\":\\"0.40.26\\"}"\n')
    _exe(b / "screen", f'#!/bin/sh\necho "$@" >> {tmp}/screen.log\n')
    _exe(tmp / "venv/bin/python", f'''#!/bin/sh
case "$*" in *warmup*) echo x >> {tmp}/speed.log; echo "on the GPU: 100 % of the model"; echo "median 0.9 s";; esac
''')
    _exe(tmp / "px4/build/px4_sitl_default/bin/px4", "#!/bin/sh\n")
    _exe(tmp / "series.sh", '#!/bin/bash\nmkdir -p "$OUT"; echo "flew $(basename $OUT)"; touch "$OUT/nd_x__1.jsonl"\n')
    shutil.copytree(os.path.join(KIT, "sim"), tmp / "kit/sim")
    (tmp / "home").mkdir()
    return dict(os.environ, HOME=str(tmp / "home"), PATH=f"{b}:{os.environ['PATH']}", PX4_DIR=str(tmp / "px4"),
                VENV=str(tmp / "venv"), SERIES=str(tmp / "series.sh"), GPU_POLL_S="0", GPU_FREE_LOOKS="3")


def _run(tmp, env, *args):
    r = subprocess.run(["bash", str(tmp / "kit/sim/stage2c.sh"), *args], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


def test_free_gpu_starts_at_once(tmp_path):
    env = _setup(tmp_path, ["47000, 2000, 49140, 1"])
    code, out = _run(tmp_path, env, "start")
    assert code == 0 and "STARTED" in out and "VLM speed" in out
    assert "_fly wait" not in (tmp_path / "screen.log").read_text()


def test_busy_gpu_names_the_program_and_waits(tmp_path):
    env = _setup(tmp_path, ["1500, 47000, 49140, 98"])
    code, out = _run(tmp_path, env, "start")
    assert code == 0 and "BUSY" in out and "python3" in out and "WAITING" in out
    assert "_fly wait" in (tmp_path / "screen.log").read_text()
    assert not (tmp_path / "speed.log").exists()  # no VLM test on top of the other job


def test_waiting_needs_several_free_looks_in_a_row(tmp_path):
    busy, free = "1500, 47000, 49140, 98", "47000, 2000, 49140, 0"
    env = _setup(tmp_path, [busy, free, free, busy, free])  # a pause of the other job is not enough
    code, out = _run(tmp_path, env, "_fly", "wait")
    assert code == 0 and "GPU free" in out and "ALL DONE" in out and out.count("flew stage2c_") == 5
    assert out.index("GPU free") < out.index("flew stage2c_A_sweep")
    assert (tmp_path / "gpu").read_text().strip() == free
