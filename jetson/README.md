# Jetson day one: stages 1-4 and 6

Tools to start the deployment plan (thesis Chapter 6, Table 6.2) the day the hardware arrives. Everything is tested
on fakes (camera, Ollama, PX4) in `neurodrone/tests/`; check every first result on the real board for plausibility.

## 0. Once

**As set up on 3-4 Dec 2026** (SD-card route; the NVMe route with SDK Manager is the alternative):

| Part | State |
|---|---|
| System | JetPack 6.2.1 (L4T R36.4.4) SD-card image on a 32 GB microSD; user `essa04`, host name `jetson` |
| Work SSD | Lexar NM620 2 TB, one ext4 partition `work`, mounted at **`/ssd`** by `/etc/fstab` (UUID, `nofail`) |
| Link | USB-C to the workstation: `ssh essa04@192.168.55.1` (the Jetson is 192.168.55.1, the PC .100) |
| Internet | through the workstation (NAT), see below; redo after every restart |

The SD card has ~7 GB free, so everything big goes on `/ssd`: `~/nd_venv`, `~/nd_data`, `~/nd_results` are links to
`/ssd/...`, the repository is `/ssd/Thesis`, Ollama's models `/ssd/ollama` and Docker's storage `/ssd/docker`
(both set by the set-up scripts when `/ssd` is mounted).

**Internet through the workstation** (Ubuntu side, `enp2s0` = its network; lost when either machine restarts):

```
# on the workstation, once per workstation start
IF=$(ip route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="dev") print $(i+1)}')
sudo sysctl -w net.ipv4.ip_forward=1
sudo iptables -t nat -A POSTROUTING -s 192.168.55.0/24 -o $IF -j MASQUERADE
sudo iptables -I FORWARD 1 -s 192.168.55.0/24 -j ACCEPT
sudo iptables -I FORWARD 1 -d 192.168.55.0/24 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
# on the workstation, after every Jetson start: gateway, name server and the clock (the Jetson has no RTC battery)
DNS=$(awk '/^nameserver/{print $2; exit}' /run/systemd/resolve/resolv.conf); ssh -t essa04@192.168.55.1 "sudo ip route replace default via 192.168.55.100 dev l4tbr0 && sudo resolvectl dns l4tbr0 $DNS 1.1.1.1 && sudo resolvectl domain l4tbr0 '~.' && sudo date -u -s '$(date -u '+%Y-%m-%d %H:%M:%S')'"
```

**Steps:**

1. `sudo apt update && sudo apt upgrade -y && sudo reboot` (stays on JetPack 6.2.x), then
   `sudo apt install -y git python3-venv python3-pip screen`.
2. `mkdir -p /ssd/nd_venv /ssd/nd_data /ssd/nd_results && ln -s /ssd/nd_venv ~/nd_venv && ln -s /ssd/nd_data ~/nd_data && ln -s /ssd/nd_results ~/nd_results`
3. `cd /ssd && git clone https://github.com/essa0044/Thesis.git && cd Thesis`
4. `bash jetson/setup_tools.sh --check`, then `bash jetson/setup_tools.sh --ollama --model --data`
   (venv, Python packages, Ollama with its models on `/ssd/ollama`, `qwen3-vl:4b-instruct`, 2.2 GB of benchmark
   data, unit tests).
5. No desktop: `sudo systemctl set-default multi-user.target && sudo reboot` - the desktop takes ~1 GB of the
   8 GB the VLM needs (undo: `graphical.target`). The stage-1 report warns if it still runs.
6. Power mode MAXN SUPER: `bash jetson/setup_vio.sh` sets it (step 2), or `sudo nvpmodel -m <id of MAXN_SUPER>`
   (`grep MAXN_SUPER /etc/nvpmodel.conf`) and `sudo jetson_clocks`. Check: `nvpmodel -q`.
7. Swap on the SSD instead of zram (zram swaps into compressed RAM - counterproductive when RAM is what runs out; the
   GPU's memory, i.e. the VLM, is never swapped, so this is a safety net for the rest of the system, not more VLM memory):
   `sudo fallocate -l 16G /ssd/swapfile && sudo chmod 600 /ssd/swapfile && sudo mkswap /ssd/swapfile`,
   `echo '/ssd/swapfile none swap sw,nofail 0 0' | sudo tee -a /etc/fstab`, `sudo systemctl disable nvzramconfig`,
   `sudo reboot`; check `swapon --show` (16G file, no zram).
8. Check the tegrastats parser on the real board once:
   `tegrastats --interval 1000 | head -1 | ~/nd_venv/bin/python -c "import sys; sys.path.insert(0,'neurodrone'); from neurodrone.jetson import parse_tegrastats as p; print(p(sys.stdin.readline()))"`
   (RAM, GPU clock, temperatures and VDD_IN must all appear).

**Ollama's prompt cache must be off** (`LLAMA_ARG_CACHE_RAM=0` in its service; `setup_tools.sh` sets it). Ollama
0.40's llama-server keeps every prompt with its picture (~160 MB each) in a RAM cache of up to 8 GiB by default; with a
new picture every answer this filled the 8 GB board after ~15 answers and froze it (4 Dec 2026; found with
`bash jetson/memtest.sh`, see ollama/ollama#18264). The stage-1 report warns if the cache is still on.

Long runs (stage 1 takes 4-5 h) go inside `screen -S stage1` on the Jetson, so a dropped ssh does not stop them
(Ctrl+A D to leave it running, `screen -r stage1` to come back).

Below, `PY=~/nd_venv/bin/python` and `ND=neurodrone/scripts`.

## Stage 1: the VLM on the Jetson (no camera, no drone)

```
$PY $ND/jetson_vlm_bench.py all --data ~/nd_data --out ~/nd_results/stage1
```

About 4-5 hours, inside `screen -S stage1`; nothing else may run on the board. Phases: `info` (JetPack, power mode,
Ollama version, model digest; it warns if the power mode is not MAXN SUPER, the desktop is running, or the digest is not
the workstation's 84f7ed8042fa), `cold` (load time, first answer), `latency` (50 answers, a new picture each), `soak`
(30 min non-stop with tegrastats), `sizes` (20 answers each at 448, 640, 896 and 1024 px: what a smaller picture saves
on this board), `accuracy` (RefDrone test, all 1,304 queries, and gRefCOCO val seed 0, at 896 px through
`bench_grounding.py --api ollama`), `report`. Each phase can be run alone.

Result: `~/nd_results/stage1/report.md` with the pass checks - median answer <= 10 s, accuracy within 2 points of the
workstation (RefDrone 0.683 at 896 px), >= 1 GB memory free, no throttling - the split of every answer into
prefill (reading the prompt and the image) and decode (writing the answer), and the picture-size table.

Fallback models (not part of `all`; about 5 GB more on `/ssd`):
```
ollama pull qwen3-vl:2b-instruct && ollama pull qwen3-vl:2b-instruct-q8_0 && ollama pull lfm3-vl:2b
$PY $ND/jetson_vlm_bench.py models --out ~/nd_results/stage1 && $PY $ND/jetson_vlm_bench.py report --out ~/nd_results/stage1
```
Load time, share on the GPU, free memory and answer time of each, the main model loaded again at the end. If the 4B
fails a check, run the whole bench with the fallback (`--model ...`, a new `--out`) or with smaller pictures
(`--max-side 640`).

`vlm_warmup.py` (used by the simulation series) now prints the same prefill/decode split.

## Stage 2: the Jetson's VLM in the closed loop with Gazebo

**2a (ready): only the VLM on the Jetson.** PX4, Gazebo and the mission program run on the workstation's Ubuntu side
(its RTX 6000 renders Gazebo); every VLM answer comes from the Jetson over the USB link. The VLM is the part whose
delay changes from the workstation (0.6 s) to the Jetson (stage 1), so this gives the closed-loop result with the
real delay - the main measurement of stage 2.

1. Jetson: `bash jetson/setup_tools.sh --listen` (Ollama on 0.0.0.0:11434). Check from the workstation:
   `curl http://192.168.55.1:11434/api/version`.
2. Workstation, once: `OLLAMA_URL=http://192.168.55.1:11434 bash neurodrone/sim/setup_sim_ubuntu.sh` (PX4, Gazebo,
   `~/nd-venv`).
3. Network share of the delay: `~/nd-venv/bin/python neurodrone/scripts/vlm_warmup.py --ollama http://192.168.55.1:11434 --calls 10`
   on the workstation; compare with stage 1's latency (the same call on the Jetson itself).
4. Jetson, before the series (inside `screen -S stage2`): `sudo nvpmodel -q` (MAXN_SUPER) and `sudo jetson_clocks`
   (does not survive a reboot), then log its health for the whole series:
   `$PY $ND/jetson_tegra_log.py --out ~/nd_results/stage2/tegra_$(date +%m%d_%H%M).jsonl` (Ctrl+C after the series:
   peak memory, temperature, power, GPU busy share and whether the busy GPU clock fell, in `*_summary.json`).
5. The series, workstation, inside `screen -S series` (nothing else may use the Jetson meanwhile): the same 60 runs
   as Chapter 5's final series (3 targets x 2 worlds x 5 runs, sweep then active search), so the two tables compare
   one to one and only the VLM's delay differs (laptop CPU ~50 s, Jetson ~5 s):
   `cd neurodrone && OLLAMA=http://192.168.55.1:11434 HEADLESS=1 bash sim/run_series.sh && OLLAMA=http://192.168.55.1:11434 HEADLESS=1 SEARCH=active bash sim/run_series.sh`
   (about 80 min on 7 Dec 2026 - passed, `results/jetson/stage2/`; `RUNS=2` for a quicker subset). The table (`summary.md`) also lists the control-loop rate per group
   (slowest run's median Hz, and the largest share of steps later than 75 ms), the simulation speed (RTF; must stay
   near 1, the VLM delay is real time) and the failed VLM calls (an HTTP error or reset from the Jetson's Ollama;
   each costs an answer's time; `vlm_error` lines in the run logs carry Ollama's own reason).
   Check on the first run that the warm-up line says `all of it on the GPU` and `server http://192.168.55.1:11434`,
   and a median near 5 s (the workstation's own GPU answers in ~0.6 s, so the delay shows which machine answered).

**2b (optional, untested): the mission program on the Jetson as well** ("20 Hz held on the Jetson"). The Jetson then
needs Gazebo's transport library to receive the camera topics over the network: `python3-gz-transport13` (Gazebo
Harmonic, arm64 packages from packages.osrfoundation.org), the same `GZ_PARTITION` on both machines and
`GZ_IP=192.168.55.1` / `192.168.55.100`, and PX4's MAVLink sent to the Jetson
(`sim_mission.py --connect udpin://0.0.0.0:14540` there; in the PX4 shell a second MAVLink instance
`mavlink start -u 14581 -o 14540 -t 192.168.55.1 -m onboard -r 4000000`).
The 20 Hz loop on the Jetson is also measured in stage 4 (replay) and stage 5 (bench), with the real camera.

## Stage 3: the RealSense on a tripod (no drone)

**Camera set-up (7 Dec 2026):** D435i, firmware 5.16.0.1, on a blue USB-A port (USB 3.2). librealsense's udev rules:
`sudo wget -O /etc/udev/rules.d/99-realsense-libusb.rules https://raw.githubusercontent.com/IntelRealSense/librealsense/master/config/99-realsense-libusb.rules && sudo udevadm control --reload-rules && sudo udevadm trigger`.
The pip `pyrealsense2` (2.59.2) gives colour + depth but **no IMU**: it reads the IMU through kernel HID-sensor
drivers that JetPack does not ship (`modinfo hid_sensor_accel_3d`: not found), so no "Motion Module" appears. The tools
then fall back to colour + depth with a warning (`timing` reports no roll/pitch; `vlm` uses `--roll/--pitch`). **Decision (7 Dec):** no
host build for now - stage 3 does not need the IMU. For stage 6 first try the Isaac ROS RealSense container (Bernas's
proven set-up on the same hardware; it brings its own librealsense). Only if its IMU is missing: (a) JetsonHacks'
prebuilt RealSense kernel modules (github.com/jetsonhacks/jetson-orin-librealsense; built for L4T 36.4.3, kernel
5.15.148-tegra = ours, but we run 36.4.7), or (b) Intel's RSUSB build (`scripts/libuvc_installation.sh` in librealsense,
plus `-DBUILD_PYTHON_BINDINGS=true -DPYTHON_EXECUTABLE=$HOME/nd_venv/bin/python`). The drone itself flies on the
Pixhawk 6C's own IMUs; the camera's IMU is only for the VIO's IMU fusion (optional in Isaac ROS VSLAM, and its container
has its own librealsense) and for levelling the camera in these tests.

```
$PY $ND/realsense_bench.py depth  --emitter both --out ~/nd_results/stage3/depth
$PY $ND/realsense_bench.py vlm    --instructions "the red box" "the blue barrel" --out ~/nd_results/stage3/vlm
$PY $ND/realsense_bench.py vlm-score ~/nd_results/stage3/vlm/review.csv
$PY $ND/realsense_bench.py guard  --duration 60 --out ~/nd_results/stage3/guard
$PY $ND/realsense_bench.py timing --duration 60 --out ~/nd_results/stage3/timing [--vlm-load]
```

- `depth`: camera square on to a wall or board; type the tape distance (0.5, 1, 1.5, 2, 3, 4, 5, 6 m) at each step.
  Measures error, noise, spread and fill with the dot projector on AND off: the visual odometry wants it off, so this
  decides what the guard loses (fill on plain walls!). Ends with the noise model sigma = a Z^2.
- `vlm`: the lab's objects; per position type the tape distance or `absent`; 5 answers per position; then open
  `index.html`, fill `correct` (y/n) in `review.csv` and run `vlm-score` (found rate, wrong-object rate, not-found
  when absent, distance from box + depth vs tape).
- `guard`: move a box towards the camera; it beeps at the first stop; compare with the tape (should be 1.2 m or
  the 2 s time to contact at `--speed`). Pointed at an empty floor or wall it must not block (false stops).
- `timing`: frame age, frames missed, with and without the VLM running; also prints roll/pitch from the IMU -
  **on a level tripod both must be near 0**. If not, the IMU axis convention in `neurodrone/realsense.py`
  (`attitude_from_accel`) is wrong for this camera and must be fixed before the guard is used with the IMU
  (meanwhile `--no-imu`).

## Stage 4: record and replay (camera + Jetson carried by hand)

```
$PY $ND/record_replay.py record --out ~/nd_rec/run01 --notes "red box ahead, pole at 3 m"
    # walk the planned path; at each measured point stand still and type e.g.  d=4.0  or  d=2.5 o=1.5  or  absent
    # q + Enter stops
$PY $ND/record_replay.py info   ~/nd_rec/run01
$PY $ND/record_replay.py replay ~/nd_rec/run01 --instruction "the red box"
```

The replay runs the mission's own functions on the recording: guard on every frame, VLM -> box -> edge rule -> depth ->
goal -> 2-of-3 consensus every `--vlm-period` s. `replay/marks.csv` compares, at each mark, the target distance and the
guard's obstacle distance with the tape. Recordings are plain files (JPEG, 16-bit PNG, CSV), so they also replay on the
laptop and are the real-world data set for the sim-to-real comparison. Without odometry the camera position is
unknown: compare at the marks (standing still). With stage 6 running, `--pose` takes the VIO track.

## Stage 5: Pixhawk on the bench, propellers off

`$PY $ND/px4_params.py show --profile safety` lists the failsafe settings to check with the safety pilot
(OFFBOARD loss, RC loss, link loss). The failsafe tests themselves are by hand (kill the program, unplug USB, stale
depth) as in the plan.

## Stage 6: indoor position by visual-inertial odometry

The set-up of Andrew Bernas (Hackster.io, June 2025; github.com/bandofpv/VSLAM-UAV) on the same Orin Nano + D435i:
Isaac ROS Visual SLAM 3.2 in Docker on the infrared images + IMU; the pose goes through MAVROS and a USB-to-serial
adapter into the Pixhawk's TELEM2 (921600 baud). The mission program keeps its own MAVSDK link over USB.

1. Host and workspace: `bash jetson/setup_vio.sh --check`, then `bash jetson/setup_vio.sh` and
   `bash jetson/setup_vio.sh --build-mavros`. It sets MAXN SUPER, the Docker NVIDIA runtime and GPU CDI spec, the
   RealSense udev rules, clones isaac_ros_common (release-3.2) and VSLAM-UAV (pinned commit 037198f), writes
   `CONFIG_IMAGE_KEY=ros2_humble.realsense`, builds Bernas's MAVROS image. By hand: D435i firmware 5.13.0.50
   (`rs-fw-update -l`).
2. PX4 (Pixhawk on USB): `$PY $ND/px4_params.py show --profile vio`, then `apply --yes`, then reboot. Bernas's values
   plus `EKF2_EV_CTRL = 15`; `nsh` prints them as `param set` lines for QGC's MAVLink console instead.
3. Start the VIO: `cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS`, inside
   `cd /workspaces/isaac_ros-dev/VSLAM-UAV/vslam && ./vslam_launch.sh` (Bernas's: infrared + IMU only).
4. Start MAVROS + the pose relay **only**: `bash jetson/vio/run_mavros_vio.sh`. Do not use Bernas's
   `mavrospy.launch.py` here: it also starts a node that flies OFFBOARD patterns.
5. Optional, better: IMU noise by Allan variance (>= 3 h of the D435i lying still, `allan_ros2`), values into the
   VSLAM launch file.
6. Before step 2 (still on PX4's default GPS parameters): **GPS indoors, measured.** Drone standing still on a
   table, GPS connected, 5 minutes, once near a window and once in the middle of the lab:
   `$PY $ND/vio_check.py gps --note "middle of the lab" --out ~/nd_results/stage6/gps_middle`.
   Nothing moves, so every metre the position wanders (and every jump) is GPS error: the evidence in Chapter 6 for
   why the drone flies on visual odometry. QGroundControl shows the satellites and HDOP live meanwhile.
7. Checks (propellers off first): `$PY $ND/vio_check.py drift --laps 3` (carry the drone around the room and back onto
   the floor mark); then with the safety pilot hovering in Position mode `$PY $ND/vio_check.py log --duration 120`;
   then the same with `--vlm-load --ros-hz-container isaac_ros_dev-aarch64-container` - the pass check is
   VIO >= 30 Hz and stable hold while the VLM answers non-stop.

**Camera sharing (for stage 6b/7).** Only one process can own the D435i. Once the VIO runs, the mission cannot open
the camera with pyrealsense2 any more; it must take colour and depth from the RealSense ROS 2 node. 
`jetson/vio/nd_vslam_realsense.py` is Bernas's launch file with colour and depth switched on for that (untested:
check that VSLAM stays at >= 30 Hz). The mission side - a camera class reading those ROS 2 topics with the interface
of `GzCameras` / `RealSenseCameras` - is the next piece of code to write.
