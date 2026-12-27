# Jetson: every stage, with every command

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

**Without the workstation (from 15 Jan 2027).** The Windows laptop is the screen and keyboard: USB-C from the Jetson to
the laptop, PowerShell, `ssh essa04@192.168.55.1` (to be tested while the workstation is still there). The internet
comes over the Jetson's own Wi-Fi card (part of the developer kit), e.g. from a phone hotspot. [JETSON], once:

```
nmcli dev wifi list                                  # is the hotspot listed? (no list at all = card or antenna missing)
sudo nmcli --ask dev wifi connect "HOTSPOT NAME"     # asks for the hotspot's password
ping -c 2 github.com
```

It reconnects by itself after a restart, and the clock then sets itself. If the workstation's internet lines were run
since the last start, restart the Jetson first (they send all traffic to the workstation).

**The flight itself needs no Wi-Fi and no internet:** VLM, VIO, guard and mission program all run on the Jetson. A link
is only used on the ground, to start the mission (inside `screen`, so it goes on when the link ends) and to fetch the
logs: over USB-C before the propellers turn, or over Wi-Fi (`hostname -I` shows the address). For the thesis the Wi-Fi
is switched off before take-off (`nmcli radio wifi off`), so the flights show that nothing on the ground takes part. The
emergency stop uses the telemetry radio (433 MHz), which is separate from the Wi-Fi and stays on for safety.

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

**Camera set-up (7 Dec 2026):** D435i, firmware 5.16.0.1 as delivered, on a blue USB-A port (USB 3.2). librealsense's
udev rules: `sudo wget -O /etc/udev/rules.d/99-realsense-libusb.rules https://raw.githubusercontent.com/IntelRealSense/librealsense/master/config/99-realsense-libusb.rules && sudo udevadm control --reload-rules && sudo udevadm trigger`.
The pip `pyrealsense2` (2.59.2) on the host gives colour + depth but **no IMU**: it reads the IMU through kernel
HID-sensor drivers that JetPack does not ship (`modinfo hid_sensor_accel_3d`: not found), so no "Motion Module" appears.
On a level tripod the tools can do without it (`--no-imu --roll 0 --pitch 0`).

### Route 1 (decided 7 Dec, done before the stage-3 tests): the IMU through the Isaac ROS container

NVIDIA's Isaac ROS 3.2 RealSense image (the VIO container of stage 6, Bernas's set-up) builds librealsense 2.55.1 from
source with `-DFORCE_RSUSB_BACKEND=true` and the Python bindings (`isaac_ros_common` release-3.2,
`docker/scripts/build-librealsense.sh`): RSUSB talks to the camera through libusb and needs no kernel drivers, so the IMU
works inside the container. Doing it now also tests the stage-6 container early. Isaac ROS 3.2 is still NVIDIA's
supported path for Orin on JetPack 6.2 (NVIDIA forum, July 2026; 4.x needs JetPack 7.2). It **requires D435i firmware
5.13.0.50** with librealsense 2.55.1 ("any deviation from these versions will break Isaac ROS examples"; release notes:
firmware 5.16.0.1 brought breaking changes), and our camera came with 5.16.0.1, so the firmware goes back first.
**Not on the Jetson:** firmware updates on JetPack 6 with IMU cameras can hang in the update mode ("bad optional
access", RealSense support forum) - use a PC.

**A. [LAPTOP] Firmware 5.16.0.1 -> 5.13.0.50** (Windows, ~15 min; the viewer is a single program file, no installation)
1. Download `Intel.RealSense.Viewer.exe` of SDK 2.55.1 (the container's version):
   https://github.com/realsenseai/librealsense/releases/download/v2.55.1/Intel.RealSense.Viewer.exe
2. Download firmware 5.13.0.50: https://dev.realsenseai.com/docs/firmware-releases-d400/ - the row "5.13.0.50"
   (Sep 2022, download ID 19295); unzip it: you need `Signed_Image_UVC_5_13_0_50.bin`.
3. Unplug the camera from the Jetson and plug it into the laptop (USB 3 port, the camera's own cable).
4. Start `Intel.RealSense.Viewer.exe`. If it offers to update to the "recommended" firmware: **no** (that would go to
   the newest). In the camera's panel open the menu **More (the ≡ button) -> Update Firmware...**, choose the `.bin`,
   wait for 100 % (about a minute) without touching the cable. **Info** must then show firmware 5.13.0.50.
5. Close the viewer, plug the camera back into the Jetson's blue USB-A port.
   If the camera shows up as "recovery" after a failed update: same menu again, or
   `Intel.RealSense.FW.Update.exe -r -f Signed_Image_UVC_5_13_0_50.bin` (same release page).

**A' (instead of A, no laptop needed). [WORKSTATION] Firmware with `neurodrone/scripts/rs_fw_update.py`** (pip
pyrealsense2, does what Intel's rs-fw-update does): firmware zip from the page in A.2 into ~/Downloads, camera on a
blue USB port of the workstation, then `python3 -m venv ~/rs_venv && ~/rs_venv/bin/pip install pyrealsense2`, the udev
rules (command under "Camera set-up" above) and `~/rs_venv/bin/python ~/Thesis/neurodrone/scripts/rs_fw_update.py ~/Downloads/<the zip>`.

**B. [WORKSTATION] internet for the Jetson** (only if the workstation or the Jetson restarted since the last time): the
two blocks under "Internet through the workstation" at the top of this file. Check **[JETSON]** `ping -c 2 nvcr.io`.

**C. [JETSON] host set-up** (normal ssh window, ~10 min + downloads)
```
cd /ssd/Thesis && git pull
bash jetson/setup_vio.sh --check      # what is missing; changes nothing
bash jetson/setup_vio.sh              # asks for the sudo password
```
It sets Docker's storage to `/ssd/docker` with the NVIDIA runtime, installs buildx if missing, raises the USB buffer for
the camera (usbfs 1000 MB, service `nd-usbfs`), installs the udev rules, clones `isaac_ros_common` (release-3.2) and
Bernas's VSLAM-UAV into `/ssd/workspaces/isaac_ros-dev`, writes the image key `ros2_humble.realsense`, and mounts
`/ssd/Thesis` and `/ssd/nd_results` into the container (`~/.isaac_ros_dev-dockerargs`). Step 8 must report
**firmware 5.13.0.50**. If it says "log out and in again (docker group)": `exit`, ssh in again, run it once more.
Then `source ~/.bashrc`.

**D. [JETSON] build and enter the container** (first time 30-90 min: NVIDIA's base image, then librealsense compiles)
```
screen -S ros                         # a dropped ssh must not stop the build
cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS
```
The camera must be plugged in **before** the container starts. At the end the prompt is
`admin@jetson:/workspaces/isaac_ros-dev$` = inside the container. A second shell in the same container: in `screen`
Ctrl+A C, then the same `run_dev.sh` line (it attaches to the running container). `exit` leaves the container (it is
deleted; the image stays, so the next start takes seconds).

**E. [JETSON, in the container] IMU check** (camera on its tripod, level - phone spirit level on top of the camera)
```
bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/imu_check.py --level --tilt-test
```
First lines: the camera with firmware 5.13.0.50, USB 3.2 and a sensor list that includes **Motion Module**. Then 20 s
still, then it asks you to tilt the camera nose-down and right-side-down. Must end with `PASS` (rates, gravity
9.81 +- 0.3 m/s^2, gyro bias < 0.05 rad/s, roll/pitch within 2 deg when level, tilt signs right). A FAIL on the level
or tilt check means the axis convention in `neurodrone/realsense.py` (`attitude_from_accel`) is wrong for this camera:
stop and fix it before the IMU levels the guard. The ROS driver as the VIO will use it (same container):
```
ros2 launch realsense2_camera rs_launch.py enable_gyro:=true enable_accel:=true unite_imu_method:=2 enable_color:=false enable_depth:=false
# second shell in the container:
ros2 topic list | grep imu && ros2 topic hz /camera/camera/imu      # about 200 Hz
```
Ctrl+C both. **F (optional, overnight): still IMU data for the Allan variance** (only needed if the VIO with IMU fusion
is unstable on the default noise values, which NVIDIA advises to keep):
`bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/imu_check.py --seconds 10800 --csv --out ~/nd_results/stage6/imu_static`
(camera on a firm table, nothing touching it, nothing else running).

If route 1 fails (no Motion Module even in the container): (a) JetsonHacks' prebuilt RealSense kernel modules
(github.com/jetsonhacks/jetson-orin-librealsense; built for L4T 36.4.3, kernel 5.15.148-tegra = ours, but we run 36.4.7),
or (b) Intel's RSUSB build on the host (`scripts/libuvc_installation.sh` in librealsense, plus
`-DBUILD_PYTHON_BINDINGS=true -DPYTHON_EXECUTABLE=$HOME/nd_venv/bin/python`). The drone itself flies on the Pixhawk 6C's
own IMUs; the camera's IMU serves the VIO's IMU fusion (optional in Isaac ROS VSLAM) and the levelling of the guard.

**Result 8 Dec 2026 (route 1 done):** firmware 5.13.0.50 flashed on the Windows laptop with the RealSense Viewer
2.55.1; Docker 29 needed `"features": {"containerd-snapshotter": false}` (else the image filled the SD card; now in
`setup_vio.sh`); container built in ~50 min. `rs-enumerate-devices`: Motion Module, accel 100/200 Hz, gyro 200/400 Hz.
ROS driver: `/camera/imu` (not `/camera/camera/imu`) at 198-200 Hz; still: gyro ~0.005 rad/s; upright and level the
accelerometer reads **(0.25, -9.70, -0.13) m/s^2** (|g| 9.70), lenses down z = -10.2: the "up" convention that
`attitude_from_accel` assumes - confirmed. (On the lab's printed bracket the camera hangs upside down: y = +9.2.)
**But** the container's librealsense build installs only `pyrsutils`, not the `pyrealsense2` module itself, so
`nd_py.sh` / `imu_check.py` cannot run there; stage 3 runs on the host with `--no-imu` (level tripod). If our own
tools need the IMU later (stage 4 recordings), either build the Python wrapper into `/ssd` or read `/camera/imu` via ROS.

**Host or container?** Only one process can own the camera. The stage-3 tools run in either: in the container with
`bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/realsense_bench.py ...` (IMU levelling), or on the host with
`$PY $ND/realsense_bench.py ... --no-imu` (level tripod). The host's Ollama serves both (the container uses the host
network). If the host tools find no camera after the container used it, unplug and replug it.

### The stage-3 tests

How many, in which order and how to set them up: **docs/PLAN.md, "Stage 3 measurement protocol"**. The commands
(in the container put `bash /ssd/Thesis/jetson/vio/nd_py.sh` in front; on the host write `$PY $ND/realsense_bench.py`
instead of `scripts/realsense_bench.py` and add `--no-imu`):

```
scripts/realsense_bench.py depth  --emitter both --surface "plain wall" --out ~/nd_results/stage3/depth
scripts/realsense_bench.py vlm    --instructions "the red box" "the green box" "the blue barrel" --condition "distractors" --out ~/nd_results/stage3/vlm
scripts/realsense_bench.py vlm-score ~/nd_results/stage3/vlm/review.csv
scripts/realsense_bench.py guard  --duration 180 --out ~/nd_results/stage3/guard_box_on
scripts/realsense_bench.py timing --duration 60 --out ~/nd_results/stage3/timing            # then again with --vlm-load
```

- `depth`: camera square on to a wall or board; type the distance measured with the tape **from the camera's front
  glass** (0.5, 1, 1.5, 2, 3, 4, 5, 6 m); the script adds the 4.2 mm by which the depth origin lies behind the glass
  (D400 datasheet). The same distance typed again = a repetition. Measures error, noise, spread and fill with the dot
  projector on AND off (the visual odometry wants it off, so this decides what the guard loses - fill on plain walls!),
  saves a depth-over-colour overlay per distance (RGB-depth alignment) and ends with the noise model sigma = a Z^2.
- `vlm`: the three targets (+ distractors) in view; per target type its **forward** distance (along the floor line
  straight ahead of the camera, front glass to the object's front face) or `absent`; 5 answers per position; one run
  per arrangement, all into the same folder (positions keep counting). Then open `index.html`, fill `correct` (y/n)
  in `review.csv` and run `vlm-score` (found rate, wrong-object rate, not-found when absent, per position whether most
  answers were right - what the 2-of-3 consensus needs - and distance from box + depth against the truth).
- `guard`: move an object towards the camera; it beeps at the first stop; compare with the tape (should be 1.2 m or
  the 2 s time to contact at `--speed`). Pointed at an empty floor or wall it must not block (false stops).
- `timing`: frame age, frames missed, the guard's time per frame and the gaps between frames, with and without the VLM
  running: `loop_20hz_ok` must be true with `--vlm-load` (the 20 Hz check stage 2 left open). Also roll/pitch from the
  IMU - **on a level tripod both near 0**.

## Stage 4a: missions carried by hand (camera + Jetson, no drone)

The complete system of the flight - camera, VIO, VLM, search, goal, guard, go-around - on the real computer, with you in place of the motors. First step 8 of stage 6a
must have worked once. About 3 minutes per run, 21 runs. If the drone comes too late, this is the real-world part of the thesis.

**Set-up.** Camera and Jetson on one board, as in stage 6a, held level at about 1.2 m, camera looking forward; the phone reads the orders aloud. A tape mark on the floor = start, always the same place. The object 4-5 m away. **Run 1 of every case: camera towards the object; run 2: the object at your right-hand
side; run 3: the object behind your back** (only then the search has something to do). For the pole runs a thin pole on the straight line from the start to the object, 2.5 m from the start.

**One run.** Window 1: the VIO as in "The flight program" below (`nd_vslam.sh full`); start it while the camera stands level on the start mark (tripod, or on a box on the floor), because it takes this
moment for "level"; leave it running for all runs. Window 2 [JETSON], camera standing still on the start mark:
```
$PY $ND/fly_mission.py carry --no-px4 --phone --instruction "the black box" --out ~/nd_results/stage4a/black_free_1
```
Do only what it says: `turn right slowly` (on the spot, about 20 degrees per second), `hold still` (the VLM is looking, about 5 s per answer), `walk forward slowly`, `walk forward and to the right`
(keep looking at the object, step sideways), `STOP`. When it says `ARRIVED`, stand still, measure from the camera to the nearest face of the object with the tape and type the number in (`1.62`).

| Runs | `--instruction` | `--out .../stage4a/` |
|---|---|---|
| 3 with a free path, 3 with the pole | `"the black box"` | `black_free_1` ... `black_pole_3` |
| 3 + 3 | `"the cardboard box"` | `cardboard_free_1` ... |
| 3 + 3 | `"the wooden chair"` | `chair_free_1` ... |
| 3 with something that is **not there** | `"the yellow ball"` | `absent_1` ... `absent_3` |

Write down what the log cannot know: if it stopped at the wrong object, if you touched the pole. In the last three it has you turn once all the way round (two to three minutes) and must then say `NOT FOUND`; if it "arrives" somewhere, note
where: that is the invented-object problem of Chapter 4 in the real world.

**Afterwards** [JETSON]:
```
$PY $ND/analyze_flights.py ~/nd_results/stage4a
cd ~/nd_results && tar czf ~/stage4a.tgz stage4a
```
The first line shows one line per run. Send me `~/stage4a.tgz` (about 1 MB per run, with the VLM's pictures).

## Stage 4b: record and replay (camera + Jetson on a cart)

Plan: `docs/PLAN.md`, step 5; pass check: its section 7. The camera and the Jetson ride on a cart at flight height; the Jetson
records colour, aligned depth **and the raw depth** (the depth camera's own 87-degree picture, for the stage-5 guard)
to `/ssd/nd_rec/`. Afterwards the recordings are replayed through the mission code on the Jetson, unattended.
Everything runs on the Jetson's host (`$PY`); the IMU is not recorded there (host librealsense has none), so keep the
camera level on the cart.

**A. Before the cart day, at the workstation (Jetson on its desk, internet via NAT):**

1. [JETSON] `cd /ssd/Thesis && git pull`
2. [JETSON] a 20-s test recording with the camera on the desk, to see that the writer keeps up:
   ```
   PY=~/nd_venv/bin/python; ND=neurodrone/scripts
   $PY $ND/record_replay.py record --out /ssd/nd_rec/test01 --instruction "the cardboard box" --duration 20
   $PY $ND/record_replay.py info /ssd/nd_rec/test01
   ```
   Good: about 300 frames (15/s), `dropped` 0 (at most a few), `raw_depth: true`. If more than 5 % are dropped:
   add `--writers 4` to every record command.
3. [LAPTOP] the link test: plug the Jetson's USB-C into the Windows laptop, open PowerShell, `ssh essa04@192.168.55.1`.
   If it asks for the password, the laptop can drive the cart. If not: a long data USB-C cable (5 m) to the
   workstation instead.

**B. The cart (about 30 min):**

- Camera on its tripod on the cart, lens at about **1.2 m** above the floor, level, looking forward over the front
  edge (nothing of the cart in the picture). Measure the height once: it goes into the replay as `--alt`.
- Jetson on the cart, camera in its **blue** USB port, power through an extension lead long enough for 8 m of travel.
  Laptop on the cart, USB-C to the Jetson. Tape the cables so they cannot catch in the wheels.
- [LAPTOP, PowerShell] `ssh essa04@192.168.55.1`, then [JETSON] `sudo jetson_clocks`,
  `cd /ssd/Thesis`, `PY=~/nd_venv/bin/python; ND=neurodrone/scripts`, and **`screen -S rec`**: the recording keeps
  going if the laptop's link drops (`screen -r rec` gets back in; Ctrl+A then D leaves it running).

**C. The floor:** the target at the end of a clear strip; tape lines across the strip at **6.0, 4.0, 2.5 and 1.5 m**
from the target's front, measured once along the floor. For the pole runs a thin stand-alone pole (coat stand, lamp
stand) on the centre line **3.0 m** from the target. Only one of each target in view; keep office chairs out of the
picture for the chair runs.

**D. The 8 recordings** (one folder each; the command refuses a folder that is not empty):

| run | `--out` | `--instruction` | what |
|---|---|---|---|
| 1 | `/ssd/nd_rec/run01_black_free` | "the black box" | straight to the target |
| 2 | `/ssd/nd_rec/run02_black_pole` | "the black box" | pole in the way |
| 3 | `/ssd/nd_rec/run03_cardboard_free` | "the cardboard box" | straight |
| 4 | `/ssd/nd_rec/run04_cardboard_pole` | "the cardboard box" | pole |
| 5 | `/ssd/nd_rec/run05_chair_free` | "the wooden chair" | straight |
| 6 | `/ssd/nd_rec/run06_chair_pole` | "the wooden chair" | pole |
| 7 | `/ssd/nd_rec/run07_turn_black` | "the black box" | turning on the spot at the 6.0 line |
| 8 | `/ssd/nd_rec/run08_turn_chair` | "the wooden chair" | turning on the spot at the 6.0 line |

```
$PY $ND/record_replay.py record --out /ssd/nd_rec/run01_black_free --instruction "the black box" --notes "free path"
```

While it records (a status line every 5 s: frames written, dropped, GB free), push the cart slowly (half walking
pace) and type a mark + Enter whenever the **camera is over a tape line, on the centre line**:

- free path: `d=6.0` at the start, `d=4.0`, `d=2.5`, `d=1.5`, then `q`.
- pole: `d=6.0 o=3.0`, then `d=4.0 o=1.0` (the guard should block here), then push the cart 1 m to the side, past the
  pole, back onto the centre line, `d=2.5`, `d=1.5`, `q`.
- turning: at the 6.0 line, turn the cart slowly once round (about a minute); type `d=6.0` while the target is
  straight ahead and `absent` while it is out of the picture; `q`.

**E. Replay (unattended, about 10 min per recording; in `screen`):** each recording twice - as in stage 3 (aligned
depth, median in the box) and with the stage-3 fixes (raw depth for guard and box, 20th percentile in the box).

First empty the file cache and restart Ollama. The recordings leave GBs of files in the page cache, and on the Jetson
the GPU cannot take that memory back: on 11 Dec Ollama failed with `cudaMalloc failed: out of memory` (322 MB for the
vision encoder) with 4.5 GB free and 2.4 GB in buff/cache. (The replay itself lets go of the files it reads.)

```
sync && sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'
sudo systemctl restart ollama
free -h          # buff/cache should be a few hundred MB
```

```
for r in /ssd/nd_rec/run0*; do
  $PY $ND/record_replay.py replay $r --alt 1.2 --out $r/replay_aligned
  $PY $ND/record_replay.py replay $r --alt 1.2 --use-depth raw --box-q 20 --out $r/replay_raw_q20
done
```

(`--alt` = the measured camera height.) Each replay folder has `summary.json`, `marks.csv` (truth at each mark
against what the stack saw) and `replay.jsonl` (every decision). To bring them home:
[LAPTOP, PowerShell] `scp -r essa04@192.168.55.1:/ssd/nd_rec ./nd_rec_replays` copies everything (about 2-3 GB per
recording); for the results only, copy the `replay_*` folders.

The replay runs the mission's own functions: guard on every frame (with the 2-pictures-in-a-row confirmation), VLM ->
box -> edge rule -> depth -> goal -> 2-of-3 consensus every `--vlm-period` s (2 s). Without odometry the camera
position is unknown, so compare at the marks (cart standing on the line). With stage 6 running, `--pose` takes the
VIO track. Recordings are plain files (JPEG, 16-bit PNG, CSV) and also replay on the laptop.

## The flight program: how everything is started

One picture of what runs on the drone. Everything is on the Jetson; the only cable to the Pixhawk is USB.

```
[container]  camera + VIO + nd_bridge.py
                 | pictures (/dev/shm)          | positions (60 per second)
                 v                              v
[Jetson]     fly_mission.py  --commands-->  px4_link.py  ==USB==>  Pixhawk (PX4)
                 | asks                         ^
                 v                              '-- "I am alive", 20 per second, from fly_mission.py
             Ollama (VLM)
```

`px4_link.py` is started by `fly_mission.py`. It gives PX4 every position of the VIO at once, and it orders the landing when `fly_mission.py`
is silent for 0.5 s. No MAVROS, no second container, no USB-serial adapter. Tried in PX4's own simulator with the whole program and with
failures on purpose (`neurodrone/results/sim_flight_program/README.md`); **not yet tried on the Jetson**.

**Before every session**, two windows on the Jetson, each inside `screen` (so that nothing stops when the connection is gone):

Window 1 [JETSON]: `screen -S vio`, then
```
cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS
```
[JETSON, in the container]
```
bash /ssd/Thesis/jetson/vio/nd_vslam.sh full
```
Every 10 s it must say about `per second: 60 positions, 6 colour pictures, 60 depth pictures`. Leave it running. Out of `screen`: Ctrl+A, then D.

**Start it only while the drone (or the camera) stands level on the floor, nose into the fly zone.** The VIO takes this moment for its zero and for "level". Started
with the nose down by 8 degrees, the simulated drone sank from 1.07 m to 0.7 m on 2.9 m of "level" flight. `fly_mission.py` compares both with the Pixhawk before every
take-off (`level`, `heading`) and says `NO` when they do not fit. Where on the floor does not matter, and the height does not either: it is measured before the take-off.

**Whenever the VIO was started again, restart the Pixhawk too** (USB and battery off, 5 s, on again): it keeps the old heading otherwise.

Window 2 [JETSON]: `screen -S flight`, then
```
cd /ssd/Thesis && PY=~/nd_venv/bin/python; ND=neurodrone/scripts
sudo jetson_clocks && bash jetson/vio/nd_priority.sh on
```

**The modes, in the order in which they are used:**

| Command (window 2) | What happens | Propellers |
|---|---|---|
| `$PY $ND/fly_mission.py carry --no-px4 --instruction "the black box"` | camera and Jetson in your hands: it says what the drone would do (`turn right slowly`, `walk forward slowly, 2.3 m to go`, `STOP: ...`). Needs no drone | - |
| `$PY $ND/fly_mission.py carry --instruction "the black box"` | the same with the finished drone; PX4 gets the positions, nothing is armed | OFF |
| `$PY $ND/fly_mission.py bench --propellers-off` | motors turn on the bench at zero speed, for the "take away" list below | **OFF** |
| `$PY $ND/fly_mission.py hover --alt 0.7 --seconds 10` | PX4's own take-off, holds, lands. With `--instruction "..."` the VLM answers meanwhile | on |
| `$PY $ND/fly_mission.py square --side 1` | four corners, back to the start | on |
| `$PY $ND/fly_mission.py line --dist 3` | straight ahead; the guard must stop it before an obstacle. `--avoid`: it goes around | on |
| `$PY $ND/fly_mission.py mission --instruction "the black box"` | search, fly there, land | on |

**Where it looks** while it does not see the object: `--search active` (the default since 27 Dec) turns to where the answers so far leave most, and towards a box that is cut off; `--search sweep` goes
from side to side, as in the Gazebo flights. With the object anywhere around the drone the first found it after 33 s on average in the simulator, the second after 65 s
(`neurodrone/results/search_directions/README.md`). The lab series flies both. After a full look round without the object the program says `looked in every direction, the black box is not here` and lands.

**What you see.** First a list of checks, each `ok`, `WARN` or `NO`. One `NO` = it does not fly and says why. Then:
```
GO. Everybody out of the fly zone. In QGroundControl leave the panel behind the status word (top left) open: EMERGENCY STOP is there while the drone flies.
>>> Now ARM in QGroundControl: the drone takes off 2 s later. Ctrl+C: no flight. <<<
```
**The three buttons** are in QGroundControl on the laptop, in one place: click on the status word at the top left (`Ready To Fly`, `Armed`, `Flying`), a
panel opens. It has **Arm**; once armed on the ground **Disarm**; and while the drone flies, in its place, **Emergency Stop** (press and hold; older versions: a slider).
Leave the panel open during the flight, then the emergency stop is one movement away. *Look for the three once on the bench before the first flight.*

- **You start every flight with Arm.** It goes over the same radio as the emergency stop: if arming works, the emergency stop works too. Then hands off.
- **Ctrl+C in window 2 = land.** The normal way to break off.
- **Emergency Stop = motors off at once, the drone falls.** Only when landing does not help (it flies at somebody or into the net).
  **And when the drone stands on the ground and the motors do not stop:** normally they are off 4-6 s after the touch-down; after 12 s the program says `the motors are still on ...`. This happened in
  the simulator when the VIO and the barometer were both gone: PX4 then does not know its height and does not notice the ground.

The program ends when the motors are off. The logs are in `~/nd_results/flights/<date>_<mode>/`.

If you switch PX4 to another mode in QGroundControl (Hold, Land), the program lets go and only passes the positions on: the drone is yours.

**Without internet.** Once, while window 1 runs and the internet is there [JETSON, window 2]:
```
bash jetson/vio/nd_save_container.sh
```
From then on window 1 starts without internet (undo: the same line with `undo`).

**Only one program can use the USB cable to the Pixhawk.** `px4_params.py` and `vio_check.py` need it for themselves: first end `fly_mission.py`
(and check with `pgrep -af px4_link` that nothing is left).

## Stage 5: Pixhawk on the bench, propellers OFF

What has to be true before a propeller goes on. The settings and the numbers come from PX4 v1.17.0's own simulator
(26 Dec 2026, `neurodrone/results/sim_vio_gaps/README.md` and `neurodrone/results/sim_flight_program/README.md`); here they are checked on the real Pixhawk.

**0. Once** [JETSON]: `sudo systemctl mask --now ModemManager` (Linux otherwise takes the Pixhawk for a modem and talks to it after every plugging in).

**1. Settings** [JETSON], Pixhawk on USB, no battery. X = how far the camera sits in front of the drone's centre in metres, Y to the right,
Z below (measured with a ruler on the built drone):
```
$PY $ND/px4_params.py apply --profile vio --cam 0.15 0 0.05 --yes
$PY $ND/px4_params.py apply --profile failsafe --fence 3 2 --yes
```
`--fence R H`: PX4 lands when the drone is more than R m from its take-off point or higher than H m; R = half the width of the fly zone less 1.5 m.
Then restart the Pixhawk (unplug USB, wait, plug in; many of these settings work only after that) and run the same two lines with `show` instead of `apply`
(without `--yes`): every line must say `ok`. The compass is switched off with them (`SYS_HAS_MAG 0`): it is not used, and near steel PX4 would refuse to arm because of it.
So is the GPS (`SYS_HAS_GPS 0`): with a good fix near a window PX4 could take the middle of its fence from it. The GPS module stays on the drone all the same.
`failsafe` means: whatever is lost, the drone lands at once. PX4's own defaults do not: they wait 5 s and then
switch to modes that need sticks or GPS.

**2. The position reaches PX4.** Both windows as above, then `carry`:
```
$PY $ND/fly_mission.py carry
```
The check "PX4 follows the VIO" must be `ok`, and "VIO's age" tells how old a position is when it arrives, in ms. If it says `NO`, it also shows the line that
tells PX4 the right number (`px4_params.py apply --profile vio --cam ... --lag ... --yes`; end `fly_mission.py` first). In QGroundControl (Analyze > MAVLink Inspector)
`LOCAL_POSITION_NED` follows when the drone is pushed by hand: forward = x up, right = y up, up = z down.

**3. Arming on VIO only.** The flight program gives PX4 a made-up place on the map first, otherwise PX4
answers "Resolve system health failures first". Its altitude is 0 on purpose: with the real 370 m PX4's height jumps by 370 m after a
pause of the VIO. If PX4 still refuses, QGroundControl shows the reason in the panel behind the status word. The GPS module's safety button is not needed with
this PX4 version (`CBRK_IO_SAFETY`); if QGroundControl does ask for it, press it for a second.

**4. Take something away, one thing at a time.** Drone tied to the table, battery on, propellers OFF:
```
$PY $ND/fly_mission.py bench --propellers-off --seconds 60
```
Arm in QGroundControl: the motors turn slowly. Take one thing away; the program writes each change with its time, and the link writes its own
in `link.log`. PX4 must go to Land by itself each time. The motors go on turning then, because PX4 knows that it never took off: end every try with
**Disarm** in QGroundControl. (The program switches PX4's "motors off after 10 s on the ground" off for the bench and on again afterwards; if it was killed, its next
start does that.) A program that hangs stays in the memory: end it before the next try with `pkill -9 -f fly_mission`.

| take away | expected | in the simulator |
|---|---|---|
| the VIO (Ctrl+C in window 1) | Land | after 1.0 s |
| the camera's cable | the same | the same |
| the flight program: `pkill -9 -f fly_mission` in a third window, and once `pkill -STOP -f fly_mission` (it hangs) | the link orders Land after 0.5 s | in Land after 1.0 s (killed), 1.1 s (hangs) |
| the link: `pkill -9 -f px4_link` | PX4 lands by itself | after 1.0 s |
| the USB cable between Jetson and Pixhawk | the same | the same |
| the Jetson's power | the same | after 1.1 s |
| QGroundControl (close it; the program keeps running) | Land after 10-15 s | after 13 s |
| Disarm in QGroundControl | the motors stop at once | they stop |

The emergency stop itself cannot be tried on the bench: QGroundControl shows it only in the air. It takes the same way as Disarm (radio, same command, with
"by force" added); in the simulator the drone was on the ground 0.6 s after the press, from 1.2 m (2 of 2). Look at the first hover whether the button is there; do not press it for a test.

Only when every line has worked twice does the drone get its propellers.

## Stage 6a: do the VIO and the VLM fit on the Jetson together? (first lab day in January, no drone needed)

Needs only the Jetson and the D435i. Nobody we know of has run a 4B VLM and the visual odometry together on this board,
so this is tested before the drone is assembled around it. About 1-2 hours, most of it the installation.

**What the VIO is.** A program on the Jetson, in the Docker container of 8-9 December (NVIDIA's Isaac ROS Visual SLAM). The camera only gives pictures and
movement data; the program compares every picture with the one before and works out how the camera has moved.

**The set-up: camera and Jetson on one board.** No tripod, no cart, no long camera cable:
- a piece of wood or a stiff box lid, about 40 x 30 cm. Camera at the front edge, level, looking forward, nothing in front of the lenses; the Jetson behind it, nothing over its fan. Fix both with tape
  or cable ties, the camera's cable too: it goes into a blue USB port and must not slip out;
- power: the Jetson's own power supply on an extension lead, its cable taped to the board as well;
- you hold the board like a tray, about 1.2 m high, and move everything together, as on the drone later;
- the mark is the board's outline, taped on the table (or the floor): start there, put it back into the outline at the end.

**Laptop and phone instead of the cable to the workstation.** Once, with the Jetson beside the computer (the short USB-C cable is enough): connect it to your phone's hotspot, see "Without the
workstation" at the top of this file, then `hostname -I` shows its address, for example `192.168.43.17`. From then on: phone hotspot on, laptop in the same hotspot, and wherever a line below
says `ssh essa04@192.168.55.1`, use that address instead [LAPTOP, PowerShell]. The first `git pull` loads about 60 MB.

**The phone tells you what to do.** Every test below takes `--phone`: it prints a line like `PHONE: open http://192.168.43.17:8091`. Open that address in the phone's browser, press START, switch the
phone's screen lock off for that time and the sound on. It shows the newest order in big letters and reads it aloud (`turn right slowly`, `STOP`, `BACK ON THE MARK`). It turns red and says
`NO CONNECTION, stand still` when the Wi-Fi breaks.

**The rule: the VIO goes first.** It is the drone's sense of its own movement; the VLM may answer later, never at the
VIO's cost. Three layers keep it:

| layer | what | how sure |
|---|---|---|
| processor and memory | `nd_priority.sh on`: Ollama gets 2 of the 6 cores at the lowest priority; if memory runs out, Linux ends Ollama first | set by Linux, does not depend on our program |
| GPU | a Jetson has no priority setting for it (NVIDIA); the driver gives each program ~1 ms in turn. So the program calling the VLM watches the VIO (`vio_gate.py`): no call while it is weak, a call under way is cut off at < 45 poses/s, a 0.1 s gap or lost tracking - before the drone's own limit of 30/s | reacts within ~0.1 s; tested here |
| flight | `--vlm-when search`: no VLM call at all once the goal is confirmed | the only full guarantee while flying towards the goal; during the search (hovering, turning on the spot) both still share the GPU |

**0. Connect:** camera in the Jetson's blue USB port, power last. Then either laptop and phone hotspot (above), or [WORKSTATION] USB-C and the
two blocks under "Internet through the workstation" at the top of this file (again after every restart).

**1. Window 1** [LAPTOP or WORKSTATION, new terminal], one line at a time:
```
ssh essa04@192.168.55.1
sudo jetson_clocks
cd /ssd/Thesis && git pull
sync && sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'
bash jetson/vio/nd_priority.sh on
bash jetson/setup_vio.sh --check
```
The `drop_caches` line empties the file cache (it can block the GPU's memory, 11 Dec). `nd_priority.sh on` also
restarts Ollama and should show `cores 4,5, nice 15` for it; it stays on until `nd_priority.sh off`.

**2. Same window: start the container and the VIO, infrared only** (the easy case, exactly Bernas's set-up):
```
cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS
```
The prompt changes to `admin@...`: [JETSON, in the container]
```
bash /ssd/Thesis/jetson/vio/nd_vslam.sh ir
```
The first start in a new container installs the packages (internet, a few minutes). Leave this window running.

**3. Window 2** [LAPTOP or WORKSTATION, new terminal]: the test. The board lies on the table, its outline taped.
```
ssh essa04@192.168.55.1
cd /ssd/Thesis
PY=~/nd_venv/bin/python; ND=neurodrone/scripts
$PY $ND/vio_load_test.py --config ir --phone --out ~/nd_results/stage6a/ir_1
```
Press Enter when the board lies on its mark, then take it in your hands. 5 minutes in three phases: VIO alone (1 min), VIO + VLM non-stop
(3 min), VIO alone (1 min). Besides rate and gaps it measures how old the positions are when they arrive (`lag`) and how
far off the position is when the camera is back on the mark (`drift`): the VIO can go wrong without saying so. In each phase move the board slowly in a loop of a metre or two, the camera looking into the room and not at you, and lay it back
into its outline when it says `BACK ON THE MARK`. Then about 20 s for a last check: whether cutting off a VLM call really
frees the GPU. It ends with a table and `RESULT: PASS` or the reasons why not.

**4. The case the flight needs:** window 1: Ctrl+C, then `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full` (also colour for
the VLM and depth for the guard; 60 infrared pictures per second, no map, a longer queue for the motion sensor: see the
head of `nd_vslam_realsense.py`). Window 2:
```
$PY $ND/vio_load_test.py --config full --phone --out ~/nd_results/stage6a/full_1
```
Repeat each test once more if the result was close to a limit (`ir_2`, `full_2`). If `full` fails on rate, gaps or drift, try
half the pictures: window 1 `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full 30`, window 2 the same line with
`--min-hz 25 --gate-hz 22 --out ~/nd_results/stage6a/full30_1`. If only that passes, every `fly_mission.py` line needs `--min-hz 22` as well.

**5. For the thesis, the same without the rule** (shows what the rule is worth): window 1 stays as it is; window 2:
```
bash jetson/vio/nd_priority.sh off
$PY $ND/vio_load_test.py --config full --rule off --phone --out ~/nd_results/stage6a/full_norule
bash jetson/vio/nd_priority.sh on
```

**What the results mean:**

| ir | full | then |
|---|---|---|
| pass | pass | both fit. The first flights still use `--vlm-when search`; `always` (the VLM refines the goal in flight, under the rule) only after those went well |
| pass | fails only on rate/gaps/tracking | the VLM takes turns: `--vlm-when search` (it stops once the goal is confirmed; the drone only hovers or turns on the spot until then). The VIO must still hold in the hover: look at how bad the `with VLM` column is |
| any | fails on memory | smaller VLM (LFM3-VL 2B) or a lower colour rate, then again |
| pass, but many calls cut off or few answers | - | the VIO is safe but the VLM hardly gets a turn: `--vlm-when search`, or a smaller VLM |
| "cutting does NOT help" | - | the GPU layer does not work with this Ollama version: then only `--vlm-when search` protects the VIO |
| fails in `before` | - | the VIO itself has a problem (camera, USB, lighting): nothing to do with the VLM |

What it does not cover: the flight program running beside it (step 8), and the vibration of a flying drone. A pass is
necessary, not sufficient.

**5b. What does the VIO do after a loss?** (10 minutes, camera on the table, `full` still running in window 1.) After a loss of the tracking NVIDIA promises nothing about
the coordinates. In PX4's simulator a VIO that began again with another heading made the drone fly off with 3 m/s; now the flight program lands in this case. Here we
find out what the real one does. Window 2, and do what it says (it tells you when to turn the camera and when to cover its lenses):
```
$PY $ND/vio_frame_test.py
```
`GOES ON where it was` = a mission can go on after a loss. `BEGINS AGAIN` = every loss ends the flight (safely): tell me, then the link gets a correction. Then the second question,
what it takes for "level" (needs a book; it says when to start window 1 again):
```
$PY $ND/vio_frame_test.py --tilted
```

**6. Can the guard see a blank wall?** (10 minutes; the VIO off: Ctrl+C in window 1, then `exit`.) The VIO needs the dot projector
off. Without the dots a plain white wall can come back without any depth, and the guard takes "nothing measured" for "nothing
there". Take the plainest smooth surface there is, at least about 1.5 m wide: a white wall, a door, a cupboard, a whiteboard. A cardboard box does not count: it has edges and texture, and the
guard has already stopped for it. Stand 3 m in front of it with the board, level and about 1 m high. Window 2, one line at a time:
```
$PY $ND/realsense_bench.py guard --no-imu --emitter off --duration 90 --phone --out ~/nd_results/stage6a/wall_off
$PY $ND/realsense_bench.py guard --no-imu --emitter on --duration 90 --phone --out ~/nd_results/stage6a/wall_on
```
In each run walk slowly with the board to 0.5 m from the surface and back, 5 times. It must say `BLOCKED` at about 1.2 m every time;
`measured_share_min` at the end is the share of the picture that had a depth. No `BLOCKED` with the projector off = the guard gets
a rule "too little measured = stop" before anything flies, and plain walls get posters or coloured tape.

**7. Does the VIO hold where the drone will fly?** (30 minutes, in the fly zone, the Jetson's power on an extension lead.)
Start `nd_vslam.sh full` again. Tape the board's outline on the floor. Hold the board at about 1.2 m, walk a square of 3 x 3 m at a
slow walking pace and lay it back exactly into the outline; then once turn on the spot (half a turn in about 10 s) and back:
```
$PY $ND/vio_load_test.py --config full --phone --out ~/nd_results/stage6a/flyzone_1
```
Do it three times (`flyzone_2`, `flyzone_3`), one of them close to the net and the walls. Good: tracking never lost, less than 0.2 m off
at the mark. Bad: more texture on the floor and walls (posters, printed patterns, coloured tape), more light, then again; still bad = order
the optical-flow sensor now (docs/PLAN.md).

**8. The whole flight program without a drone** (30 minutes, same day, the VIO running as `full`; start it while the board lies level). You carry the board, the phone lies on it or hangs on you,
the black box is about 4 m away, first in view, then behind your back:
```
$PY $ND/fly_mission.py carry --no-px4 --phone --instruction "the black box" --out ~/nd_results/stage6a/carry_1
```
Do what the phone says: turn when it says turn, stand still when it says hold still (then the VLM looks, about 5 s per answer), walk when it says walk. Cover the lens for
two seconds once while walking: it must say that the VIO is not to be trusted and start to search again. Hold a hand or a board in front of the camera: `STOP`.
It ends with `ARRIVED` about 1.5-2 m before the box. Three times. This tests everything of the flight program except the Pixhawk.

**--vlm-when search, what it costs** (from the 60 logged flights of stage 2, perfect depth): the goal at the first
confirmation and the goal at the end differ by 0.26 m in the median, 0.69 m at the 90th percentile, 1.34 m at most.
With the real camera's depth error at 5-6 m it will be more: stage 4's recordings show how much.

## Stage 6: indoor position by visual-inertial odometry

The VIO is the one of Andrew Bernas (Hackster.io, June 2025; github.com/bandofpv/VSLAM-UAV) on the same Orin Nano + D435i:
Isaac ROS Visual SLAM 3.2 in Docker on the infrared images + IMU. He sends the pose through MAVROS and a USB-to-serial
adapter into the Pixhawk's TELEM2; since 26 Dec 2026 ours goes over the USB cable instead (`px4_link.py`, see "The flight program").
His way stays possible as plan B: `bash jetson/setup_vio.sh --build-mavros`, `px4_params.py apply --profile telem2`, `bash jetson/vio/run_mavros_vio.sh`.

1. Host and workspace: `bash jetson/setup_vio.sh --check`, then `bash jetson/setup_vio.sh`. It sets MAXN SUPER, the Docker NVIDIA runtime and GPU CDI
   spec, the RealSense udev rules, clones isaac_ros_common (release-3.2) and VSLAM-UAV (pinned commit 037198f), writes
   `CONFIG_IMAGE_KEY=ros2_humble.realsense`. By hand: D435i firmware 5.13.0.50 (`rs-fw-update -l`).
2. PX4: the two `apply` lines of stage 5, then restart it.
3. Optional, better: IMU noise by Allan variance (>= 3 h of the D435i lying still, `allan_ros2`), values into the VSLAM launch file.
4. **GPS indoors, measured** (works with our settings too: PX4 passes the GPS on without using it). Drone standing still on a
   table, GPS connected, 5 minutes, once near a window and once in the middle of the lab:
   `$PY $ND/vio_check.py gps --note "middle of the lab" --out ~/nd_results/stage6/gps_middle`.
   Nothing moves, so every metre the position wanders (and every jump) is GPS error: the evidence in Chapter 6 for
   why the drone flies on visual odometry. QGroundControl shows the satellites and HDOP live meanwhile.
5. Carried by hand, propellers off: `$PY $ND/fly_mission.py carry --instruction "the black box" --max-time 600`. Walk round the room and put the drone back onto
   its floor mark: the last line says how far it believes to be from the start. **Turn it on the spot** by half a turn: the position may move by a few
   centimetres only, else the camera's place (`--cam`) is wrong. **Carry it 3 m straight ahead at the same height:** its height may change by 10 cm at most, else the camera
   is not mounted level (2 degrees = 10 cm). Three times.
6. First hover: `$PY $ND/fly_mission.py hover --alt 0.7 --seconds 10`, three times; then `--alt 1.0 --seconds 120`; then the same with
   `--instruction "the black box"`: the VLM is asked again and again during the whole hover (`--vlm-when always` is the default here). Pass: within 0.3 m of the spot, the VIO at 45 per second or more.
