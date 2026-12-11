# Deployment on the Quadrotor {#sec:deploy}

This chapter answers RQ3: how the software is deployed on a standard quadrotor platform. It compares the two pipeline architectures, describes how the parts are connected and what runs where, how the drone knows its position indoors, and the staged plan by which the system goes from the simulation to flights in the lab. The hardware was ordered in November 2026; the results of the stages will complete this chapter.

## Two pipelines {#sec:pipelines}

Section @sec:arch introduced the two architectures. Table @tbl:pipelines compares them.

Table: Pipeline A (VLM on board) and pipeline B (VLM on a ground station). {#tbl:pipelines}

| | Pipeline A: on board | Pipeline B: ground station |
|---|---|---|
| Where the VLM runs | Jetson Orin Nano (8 GB, shared with everything else) | desktop GPU on the ground |
| Data sent over the radio | none needed (telemetry only) | the RGB stream (e.g. RTSP, H.264) down, goal candidates up |
| Model size | ≤ 4 B parameters at 4 bit (Chapter 4) | any; e.g. a 30 B model |
| Expected VLM delay | 4.7 s per answer (measured, stage 1) | about 0.6 s on the GPU plus network and video encoding |
| Behaviour if the link fails | unaffected | no new goals; the guard and the control loop stay on board, so the drone stops or holds |
| Depth guard | on board | on board (never over the network) |
| Suits | independent operation, no infrastructure | large models, development, debugging |

In both pipelines the safety-relevant part — the depth guard and the control loop — stays on board, so the network can only delay the goal, never the reaction to an obstacle. Chapter 4 showed that for drone views a larger model gives no better boxes (69 % for the 4B, 69 % for the 30B), so pipeline B's main advantage, model size, buys little for this task; it would help mainly with the correct "not found" answers. The thesis therefore deploys **pipeline A**. Pipeline B is supported by the code (the VLM is reached over HTTP, so the same program can use a model on another machine); stage 2 of the plan below uses the same path, with the mission program on the lab workstation and the VLM on the Jetson.

## Hardware integration

Figure @fig:wiring shows how the parts are connected.

- **Flight controller.** The Pixhawk 6C runs PX4 and keeps the drone stable. It is connected to the Jetson by USB (MAVLink); the mission code uses MAVSDK as in simulation.
- **Companion computer.** The Jetson Orin Nano Super developer kit sits on the X500's payload platform. Its system runs from a microSD card (JetPack 6.2.x); a 2 TB NVMe SSD (Lexar NM620) is mounted as a work disk for the models, the Docker storage and the data. It is fed from the battery through an XT30 output of the power board and a 5.5 × 2.5 mm barrel plug. The voltage at the carrier board's DC input is checked with a bench supply before the first connection (stage 5).
- **Camera.** The RealSense D435i is mounted forward-looking on the depth-camera mount and connected to the Jetson by USB 3. It provides the RGB image (VLM), the depth image (3-D goal and guard), the two infrared images and the IMU (visual-inertial odometry).
- **Battery.** A 4S 5000 mAh LiPo powers motors, flight controller and Jetson.

![Connections on the quadrotor: power (red), data (blue) and what runs on each computer.](figures/fig_wiring.png){#fig:wiring width=95%}

## Software on the Jetson

The same Python code as in simulation runs on the Jetson; only the camera source changes (the RealSense SDK instead of Gazebo's transport). The software stack is:

- JetPack 6.2.x (Ubuntu with CUDA), headless, on the microSD card; models, Docker storage and data on the NVMe SSD;
- the VLM server: Ollama or llama.cpp [@ggml_llamacpp] with CUDA, Qwen3-VL-4B-Instruct q4_K_M (3.3 GB), kept loaded;
- the RealSense SDK (librealsense) for RGB, depth, infrared and IMU streams with hardware time stamps;
- visual-inertial odometry (below);
- the mission program: VLM worker, control loop at 20 Hz, logs.

**Memory budget.** The 8 GB are shared between CPU and GPU. The model file is 3.3 GB; with the vision encoder's work memory and a 2,048-token context, the VLM is expected to need 4–5 GB. The operating system, the visual odometry and the mission program have to fit in the rest. This is tight: NVIDIA's own TensorRT benchmarks list Qwen3-VL-2B, but not the 4B, for the Orin Nano [@nvidia2026trtedgellm], and community guides give about 4 B at 4 bit as the board's limit [@adsahu2026orinnanoguide]. It is therefore measured first (stage 1). If it does not fit, the fallbacks are LFM3-VL 2B (1.1 GB, Chapter 4) or the 2B Qwen3-VL at 8 bit (2.7 GB).

## Indoor positioning by visual-inertial odometry {#sec:vio}

The control loop commands velocities, and PX4 needs a position estimate to hold them; indoors there is no GPS, and the Pixhawk's IMUs alone drift within seconds. VLN on the Fly [@tayar2026vln], with the same flight controller and camera and a larger Jetson Orin NX, used an OptiTrack motion-capture system fused by EKF2. The lab has none, and nothing is to be bought, so the drone estimates its own motion from its camera: **visual-inertial odometry (VIO)** from the D435i's two infrared images and its IMU, running on the Jetson. The first choice is NVIDIA's Isaac ROS Visual SLAM (cuVSLAM), which supports the RealSense on Jetson; OpenVINS [@geneva2020openvins] is the alternative. The VIO pose and velocity are sent to PX4 as MAVLink odometry messages, and PX4's estimator (EKF2) fuses them as external vision, with GPS and compass switched off, as described in PX4's visual-inertial-odometry guide [@px4_vio].

Why not GPS? Indoors the satellite signals are weak and arrive mostly reflected from walls and ceilings, so the position wanders and jumps by metres; even outdoors the X500's M10 receiver is accurate to only one to a few metres, while the drone passes obstacles with about half a metre of clearance. Stage 6 measures this directly in the lab: with the drone standing still on PX4's default GPS settings for five minutes, every metre that PX4's position wanders is error.

Why not fly without any position source? PX4 can hold a velocity only if it can estimate it. The IMUs alone integrate small biases into position errors of metres within seconds, so OFFBOARD velocity commands - including "velocity zero" - cannot be executed, and PX4 does not accept OFFBOARD or Position mode without a valid local position estimate. The mission needs the position as well: goals are points in the room, and arrival is decided by the distance between the drone's position and the goal.

This choice has four consequences for the thesis:

1. The D435i's infrared dot projector improves depth but disturbs VIO feature tracking; it is either switched on every other frame or off, at some cost to the depth image.
2. VIO and the VLM share the Jetson's GPU and memory. VIO must never stall; the VLM can wait.
3. Without motion capture there is no external ground truth. Distances (stopping distance, clearance, stand-off) are measured with floor markings, a tape measure and video; VIO drift with return-to-start tests.
4. VIO can lose track in plain or dark rooms; the safety pilot and PX4's failsafes must be ready to take over.

**A working recipe on the same hardware.** Bernas [@bernas2025gpsdenied] built a GPS-free PX4 quadrotor with exactly this combination — a Jetson Orin Nano, a RealSense D435i and Isaac ROS Visual SLAM — and published the code. It runs no VLM, so it shows that the VIO part works on the Orin Nano, not that it still works with a 4B VLM beside it. Its set-up is adopted for stage 6:

- **Jetson:** JetPack 6.2, MAXN SUPER power mode, NVMe SSD with the Docker storage moved onto it.
- **VIO:** Isaac ROS Visual SLAM (release 3.2, ROS 2 Humble) in NVIDIA's Docker container with the RealSense image; D435i firmware 5.13.0.50. Optional IMU calibration: at least 3 h of static IMU recording, noise parameters by Allan variance, entered in the VSLAM launch file.
- **Link to PX4:** the pose goes through MAVROS (`/mavros/vision_pose/pose_cov`) over a USB-to-serial adapter into the Pixhawk's TELEM2 port at 921,600 baud (the Jetson's GPIO serial pins proved unreliable). The mission program keeps its own MAVLink link through MAVSDK over USB, so the two paths are independent and the mission code does not change.
- **PX4 parameters** (his PX4 v1.15.4; names to be checked against the installed version): `MAV_1_CONFIG` = TELEM2, `SER_TEL2_BAUD` = 921600, `UXRCE_DDS_CFG` = 0, `EKF2_HGT_REF` = vision, `EKF2_EV_DELAY` = 50 ms (then tuned), `EKF2_GPS_CTRL` = 0, `EKF2_BARO_CTRL` = off, `EKF2_RNG_CTRL` = off, `EKF2_MAG_TYPE` = none; in addition `EKF2_EV_CTRL` to fuse vision position, velocity and yaw, as the PX4 guide requires [@px4_vio].
- **Order of tests:** check the estimate in the ground station while carrying the drone; fly in Position mode on VIO with the safety pilot; only then OFFBOARD with simple patterns (square, circle) before any mission code.

What the thesis adds to this recipe is the measurement it does not report: drift (return-to-start and tape), and whether VIO keeps 30 Hz and its tracking while the VLM runs on the same GPU and memory.

## Staged test plan

The step from a laptop simulation to flights in the lab is split into stages (Table @tbl:stages). Each stage changes one or two things compared with the one before and has a pass check; the next stage starts only when it passes, and every stage keeps its logs as thesis data. Stages 1–5 need no flying and can start the day the hardware arrives.

Table: Staged test plan from simulation to lab flights. {#tbl:stages}

| # | Stage | What changes | Measured | Pass check |
|---|---|---|---|---|
| 0 | Laptop simulation | – | Chapter 5 | done |
| 1 | VLM bench on the Jetson | the computer | latency per answer on new pictures (50+ calls), first-call time, memory, temperature and clock throttling over 30 min, power; accuracy on the Chapter 4 samples at 896 px | median ≤ 10 s; accuracy within about 2 points of the workstation; ≥ 1 GB free; no throttling - passed |
| 2 | Jetson in the loop with Gazebo | VLM (2a) or mission code and VLM (2b) on the Jetson; PX4 and Gazebo on the lab workstation, over the USB-C link | a subset of the Chapter 5 series with the real VLM delay | success comparable to stage 0; 20 Hz held on the Jetson - 2a passed; the 20 Hz check moves to stages 3 and 5 |
| 3 | RealSense bench | real RGB and depth, camera on a tripod | depth error against tape at 0.5–6 m on the lab's objects; RGB–depth alignment; VLM found rate and wrong-object rate on real pictures; goal distance against tape; guard stop distance with an object moved towards the camera; frame time stamps; dot projector on/off | errors and found rate known; guard stops at the set distance - passed, with limits (Section @sec:stage3) |
| 4 | Record and replay | camera and Jetson carried by hand along the planned paths | recorded sequences replayed through the mission code: goals, consensus and guard decisions against measured truth | goals within about 0.5 m; guard triggers only where it should |
| 5 | Flight controller on the bench, propellers off | real Pixhawk 6C and Jetson | link and message rates; OFFBOARD accepted; failsafes when the program is killed, the USB cable unplugged, the depth stale | every failsafe behaves as set |
| 6 | Indoor position, first without and then with the VLM running | first GPS standing still (why not GPS), then VIO into PX4 (set-up of Section @sec:vio) | GPS wander and jumps with the drone standing still; VIO drift by hand and on a cart; hover and position hold with a safety pilot; drift over 2 min; VIO rate and tracking losses with the VLM answering continuously | stable hold; drift known; VIO ≥ 30 Hz with the VLM running |
| 7 | First flights, step by step | the full drone, safety pilot, low speed | (a) scripted moves; (b) guard only, towards a foam obstacle; (c) go-around a soft pole; (d) VLM goal from hover with turn-stop-look search; (e) the full test list | each sub-step safe before the next |
| 8 | Lab test series | – | the Chapter 5 test list (targets, with and without an obstacle, sweep and active), same metrics | simulation-to-reality comparison |

Stage 3 also provides the real-depth data for the sim-to-real comparison even if flights are delayed.

## Results of the stages {#sec:stage-results}

This section gives the results of the stages run so far. The other stages follow.

### Stage 1: the VLM on the Jetson {#sec:stage1}

The Jetson ran JetPack 6.2.x (L4T 36.4.7) in the MAXN SUPER power mode, with Ollama 0.40.21 and the same model file as the workstation (Qwen3-VL-4B-Instruct q4_K_M, digest 84f7ed8042fa). Pictures were sent at 896 px with a 2,048-token context; the desktop was switched off and a 16 GB swap file lay on the SSD. Table @tbl:stage1 compares the result with the workstation of Chapter 4.

Table: Stage 1: Qwen3-VL-4B-Instruct on the Jetson Orin Nano Super and on the workstation (Chapter 4, RTX 6000 Ada). Accuracy at IoU ≥ 0.5 with 95 % confidence interval. {#tbl:stage1}

| | Jetson Orin Nano Super | Workstation |
|---|---|---|
| Answer time, median (p90) | 4.69 s (5.24 s) | 0.6 s |
| of which prefill / decode | 3.19 s / 1.43 s (1,142 / 29 tokens; 20.4 tokens/s) | – |
| RefDrone test (n = 1,102) | 68.1 % (65–71 %) | 68.3 % |
| gRefCOCO val (n = 252) | 88.5 % (84–92 %) | 88.9 % |
| Model load (cold) | 5.3 s | – |
| Memory | 5.9 GB used at most, ≥ 1.7 GB free, no swap | – |
| 30-min soak | 367 answers, median flat at 4.69 s, max 65 °C, 17 W mean | – |

**Accuracy carries over.** The same model file gives the same accuracy on the Jetson: the differences are 0.2 and 0.4 points, well inside the confidence intervals. All five pass checks of stage 1 were met.

**About eight times slower.** An answer takes 4.69 s against 0.6 s on the workstation. Two thirds of it is prefill, the reading of the prompt and the picture (3.19 s); writing the short answer takes 1.43 s.

**Picture size does not change the cost.** At 448 and 896 px the prompt held 1,142 tokens and the prefill took about 3.2 s; at 640 and 1,024 px 1,185 tokens and about 3.4 s. As on the workstation (Chapter 4), Ollama scales every picture to roughly the same number of image tokens, so smaller pictures save nothing. Only a lower image-token setting in the runner could shorten the prefill, and its effect on accuracy would have to be measured.

**The prompt cache froze the board.** In the first attempt the board ran out of memory after about 15 answers and the watchdog restarted it. The llama-server inside Ollama 0.40 keeps each prompt with its picture (about 160 MB) in a RAM cache of up to 8 GiB by default; with a new picture for every answer, this fills the 8 GB board. Setting `LLAMA_ARG_CACHE_RAM=0` switches the cache off, and memory then stayed flat over more than 400 answers (ollama/ollama#18264).

**Memory is the tightest point.** The VLM takes about 5.1 GB. About 1.7 GB is left for the operating system, the VIO and the mission program. This is the tightest point for stage 6, where the VIO runs beside the VLM.

**Caveat.** On this L4T version `tegrastats` printed no GPU clock, so the throttling check rested on the temperature (at most 65 °C, far from the limit of about 99 °C) and on the answer time, which stayed at 4.69 s through all 30 minutes. Later runs read the GPU clock from sysfs.

### Stage 2: the Jetson's VLM in the simulated mission {#sec:stage2}

In stage 2a only the VLM moved to the Jetson. It ran as in stage 1 (MAXN SUPER with jetson_clocks, Ollama 0.40.21, the same model file, 2,048-token context, prompt cache off) and was reached over the USB-C link. PX4 v1.17.0, Gazebo Harmonic 8.15.0 (headless) and the mission program ran on the lab workstation. The series repeated the 60 runs of the Chapter 5 final series: two worlds (nd_test, and nd_obstacles with a pole in the way), three targets and five runs each, once with the sweep search and once with the active search, with a 360 s limit and a consensus of 2 of 3 answers. PX4 and Gazebo were restarted for every run. Table @tbl:stage2 compares the result with Chapter 5, where the VLM ran on the laptop's CPU; the full tables are in `results/jetson/stage2/`.

Table: Stage 2a against the Chapter 5 final series (60 runs each). Ranges are over the group medians (world × target × search). {#tbl:stage2}

| | Stage 2: Jetson VLM, lab workstation | Chapter 5: laptop CPU |
|---|---|---|
| Success, sweep / active | 30/30 / 30/30 | 28/30 / 29/30 |
| Time to goal | 20.6–38.7 s | 113.0–262.7 s |
| VLM answer time | 4.61–5.19 s | 49.2–55.2 s |
| VLM answers per run | 4–7 | 2–6 |
| Closest propeller pass at the pole | 0.40 m | 0.04 m |
| Stand-off (aim 1.5 m) | 1.57–2.11 m | 1.88–2.05 m |
| Failed VLM calls | 0 | – |
| Control loop (slowest run per group) | 19.6 Hz; ≤ 0.2 % of steps > 75 ms late | – |
| Simulation speed (real-time factor) | 0.93–0.96 | – |

**Every run reached the right target.** Success was 60/60, against 57/60 on the laptop. There were no simulator errors, no frozen-depth steps and no failed VLM calls. The closest propeller pass at the pole was 0.40 m, against 0.04 m on the laptop.

**The mission is about six times faster.** The median time to goal over the twelve groups fell from 211.9 s to 31.7 s; per group it was 4.9 to 11.7 times shorter. The answer itself is about ten times faster. The USB link and the picture encoding add at most about 0.5 s to the 4.69 s of stage 1.

**The answer is no longer the only big cost.** The flight and the going-around do not get faster, so the time to goal shrank less than the answer time. In nd_test, for the red box, a run took 21.1 s: two matching answers (about 10 s) before the drone set off, and about 11 s of flying.

**More answers arrive during the flight.** The median number of answers per run rose from 2–6 to 4–7. Each accepted answer updates the goal. The stand-off was closer to the aim in nd_obstacles (1.57–2.00 m against 1.92–2.05 m) and about the same in nd_test, but with five runs per group this is not a clear difference.

**The choice of search matters much less.** On the laptop the active search saved about one answer (about 50 s) for the blue barrel. On the Jetson both searches took about the same time (median of group medians 28.0 s for the sweep, 31.7 s for the active search). With 5-s answers, a turn costs about as much as an answer.

**The Jetson had room to spare.** Over the 81 minutes it used at most 5,905 of 7,620 MB (at least 1.7 GB free), reached at most 60.4 °C and drew 10.6 W on average. The GPU clock stayed at 1,020 MHz from the first to the last minute, so there was no throttling.

**Caveat.** The VLM's delay is wall-clock time. At a real-time factor of 0.93–0.96 it was about 4–7 % shorter in simulated time than measured. This does not change the comparison.

Stage 2a passed: success was comparable to stage 0. The 20 Hz check on the Jetson is not covered, because the mission program ran on the workstation; it moves to stage 3 (frame timing and the depth guard on the Jetson while the VLM answers non-stop) and stage 5 (the full program on the Jetson with the real flight controller). Stage 2b, the mission program on the Jetson against the simulator, was not run.

### Stage 3: the RealSense camera on the bench {#sec:stage3}

The RealSense camera (firmware 5.13.0.50) stood on its tripod in the lab and was connected to the Jetson. The colour stream ran at 1280x720 and 15 frames/s, the depth stream at 848x480 and 30 frames/s. The container built for the VIO has no pyrealsense2 module, so the bench tool ran on the Jetson's host with `--no-imu`; the IMU itself had been checked through ROS on 8 Dec. Stage 3 had four parts: the timing of the guard loop with and without the VLM answering (9 Dec), depth accuracy against floor marks (9 Dec), the VLM on real objects (10 Dec) and the depth guard with objects moved towards the camera (11 Dec). The raw numbers and pictures are in `results/jetson/stage3/`.

Table: Stage 3 timing on the Jetson, 60 s per run. Late steps: loop steps more than 75 ms after the one before. Frame age: time from the camera to the guard. {#tbl:stage3-timing}

| Run | VLM answering | Guard time per frame, median / p99 | Late steps | Frame age, median / max | 20 Hz check |
|---|---|---|---|---|---|
| 1, before the fix | no | 26.6 / 29.6 ms | 0.0 % | 0.054 / 0.128 s | failed |
| 1, before the fix | yes | 33.3 / 72.6 ms | 1.6 % | 0.061 / 0.149 s | failed |
| 2, after the fix | no | 3.8 / 6.3 ms | 0.0 % | 0.053 / 0.127 s | passed |
| 2, after the fix | yes | 4.1 / 20.6 ms | 0.77 % | 0.058 / 0.132 s | passed |
| 3, after the fix | yes | 4.3 / 19.0 ms | 1.04 % | 0.061 / 0.155 s | failed (just over 1 %) |

**The guard was too slow on real pictures, and one fix solved it.** The guard sampled every second pixel of the depth after alignment to the 1280x720 colour picture, about 230,000 points and three times the simulation's 640x480. On the Jetson this took 27-33 ms per frame. The guard now takes about 320 samples whatever the picture size, which was 7 times faster on the workstation with the same distances. After the fix it needed 3.8-4.3 ms per frame (median).

**20 Hz holds, but only just with the VLM running.** With the VLM answering, 0.77 % and 1.04 % of the loop steps came more than 75 ms late, against a limit of 1 %. The cause is the software alignment of depth to colour, done for every frame on the CPU while the VLM competes for it. The guard was never blind: the oldest frame it used was 0.155 s old, against the limit of 0.5 s. For stage 5 the alignment should be done only for the frames the VLM needs.

Table: Stage 3 depth against the floor marks: median depth in the centre region of a cardboard box, two placements each. {#tbl:stage3-depth}

| Floor mark | Projector on | Projector off | Note |
|---|---|---|---|
| 0.5 m | 0.566, 0.565 m | 0.565, 0.567 m | 5.2-6.7 cm beyond the mark at 0.5-1 m: set-up offset |
| 1.0 m | 1.062, 1.052 m | 1.064, 1.058 m | |
| 2.0 m | 2.092, 2.092 m | 2.054, 2.066 m | 5.4-9.2 cm beyond the mark |
| 3.0 m | 3.147, 3.104 m | 3.090, 3.104 m | borderline |
| 4.0 m | 4.27, 4.26 m | 4.34, 4.37 m | not usable |
| 5.0 m | 5.69, 5.77 m | 5.94, 5.99 m | not usable |

**Depth is usable from 0.5 to 2 m; its absolute error is not established.** At 0.5 and 1 m every reading lay 5.2-6.7 cm beyond the floor mark, at 2 m 5.4-9.2 cm. Most of this is the gap between the zero of the floor tape and the camera's front glass, which was not measured. With 6 cm taken off, the error is -0.8 to +3.2 cm over 0.5-2 m; the largest, +3.2 cm (1.6 %), is at 2 m with the projector on.

**At 4 and 5 m the test measured the background.** The box was about 20 cm wide, about 18 pixels in the depth picture, narrower than the centre region. At 5 m the region saw the background at 5.7-6.6 m. The far range was not measured again: on 10 Dec it was decided that the guard acts within about 1.2 m (2 s to contact), so the range it uses is covered, and beyond 2 m the thesis relies on the datasheet.

**The dot projector made little difference on cardboard up to 1 m.** The fill was 0.95-1.0 with the projector on and off. At 0.5 and 1 m the readings agreed within 1.2 cm; at 2 m the readings with the projector on lay 2.6-3.8 cm further than without it.

Table: Stage 3 VLM answers on real objects, 7 set-ups, 5 answers per position (140 answers). {#tbl:stage3-vlm}

| | Black box | Cardboard box | Wooden chair | All |
|---|---|---|---|---|
| Found | 35/35 | 34/35 | 35/35 | 104/105 (99.0 %) |
| Box on the right object | 35/35 | 34/35 | 30/35 | 99/105 (94.3 %) |
| Positions right by majority | 7/7 | 7/7 | 6/7 | 20/21 |
| "The yellow ball" (absent): not found | | | | 35/35 |

The objects were a black plastic storage box, a cardboard box and a wooden lab chair; "the yellow ball" was never in the room. Seven of the twelve planned set-ups were run, enough to put every object at every distance class (1.5, 3, 4.5 and 6 m, eyeballed) and in every lane at least once. The lab was in normal use, with people walking and other furniture in view. The answers were reviewed from the saved pictures.

**The VLM found the real objects and invented none.** It found 104 of 105 present objects and never reported the absent ball. The one miss was right: a person had walked in front of the cardboard box and hidden it, but the score counts it as a miss.

**The wrong boxes came from an ambiguous instruction.** All five wrong answers were at one position: "the chair" boxed a blue office chair about 7.5 m away instead of the wooden chair at about 6 m. Office chairs were in view in every set-up, and every other chair answer picked the wooden chair. For the flight tests the targets must be named uniquely, for example "the wooden chair".

**An answer took 4.90 s.** This is the median with a box found (at most 4.94 s); a "not found" answer took 3.68 s. The first call took 12.3 s while the model warmed up.

**The goal distance needs a near percentile for open objects.** The distance under the box was steady across shots on solid objects (cardboard box 1.74-1.75 m, black box 1.67-1.69 m). On the open frame of the chair the median depth in the box partly saw through to the background: 7.8-8.5 m for a chair at about 6 m.

Table: Stage 3 depth guard on the real camera: corridor radius 0.8 m, stop at 1.2 m, a block confirmed in 2 pictures in a row. Raw: without the confirmation. {#tbl:stage3-guard}

| Run | Stops (raw) | Distance at the stop | Note |
|---|---|---|---|
| Empty strip, 2 min, projector on | 0 (0) | - | nearest point in the tube 3.38 m |
| Empty strip, 2 min, projector off | 0 (0) | - | nearest point in the tube 2.35 m |
| Cardboard box, 5 approaches | 5/5 (5) | 1.155-1.183 m | |
| Cardboard box, 5 approaches, drone speed 1 m/s | 5/5 (13) | 1.927-1.971 m | stop by time to contact (2 s) |
| Broom handle, 5 approaches | 5/5 (5) | 1.149-1.191 m | handle alone in 3, holding hand in 2 |
| Person walking, 5 approaches | 5/5 (6) | 1.00-1.173 m | leading hand or knee |

The lens was about 1 m above the floor, level, looking down a clear strip of the lab. The guard ran as in the mission at about 22 Hz, with a median depth age of 0.051-0.053 s.

**Two set-up checks changed the test and the code.** With the lens too low and furniture beside it, the floor and the furniture fell inside the tube and caused 6 stops at 0.69-0.92 m; the camera was raised to 1 m and moved into the open aisle. In the next check, 18 stray points at 0.46 m on a dark board about 4 m away caused one stop in one picture out of 468. A block must now be seen in two pictures in a row. This costs one picture, 2-5 cm at 0.5-1 m/s; missing fresh depth still stops the drone at once.

**No false stops, and every approach stopped.** The empty strip gave no stop in 2 x 2 min, with and without the projector, also without the confirmation. The box stopped all five approaches 2-5 cm inside 1.2 m.

**At higher speed the guard stops earlier.** With the drone's speed set to 1 m/s, the 2 s time-to-contact rule should stop at 2.0 m. All five approaches stopped at 1.927-1.971 m. Close to the 2.0 m line the distance flickered across it in single pictures: 13 raw blocks became 5 confirmed stops. A sixth stop at the start of the run was the author walking out to the start position and is not counted.

**A thin pole is seen.** The broom handle alone triggered the stop in 3 of 3 clean approaches. In the other 2 the holding hand, at the same distance, triggered it, so those do not count for the pole.

**A person is stopped by the nearest limb.** All five approaches stopped on the leading hand or knee. Two stops at 1.00-1.01 m came from a hand swinging forward within one picture while the body was tracked at 1.23 m.

**The side of the tube is blind close in.** After alignment the depth has the colour camera's field of view, 70° wide (fx 912.3 px over 1,280 px), which at 1 m covers only ±0.70 m to the side. The camera therefore covers the full tube width of 0.8 m only from 1.14 m on, just inside the stop distance; closer, an object entering from the side is in a blind spot. Head-on approaches are not affected. Running the guard on the raw depth, 87° wide, covers the tube from 0.84 m and also takes the alignment out of the guard's path.

**Caveat.** The depth distances carry the unmeasured offset between the floor marks and the camera glass, so stage 3 gives the depth noise and the constant offset but not the absolute error. The VLM distances were eyeballed from floor marks. The width of the tube was not measured with an object at its edge; it follows from the geometry above.

Stage 3 passed, with limits: the depth error at 0.5-2 m and the found rate on real objects are known, and the guard stopped at the set distance in every approach. The 20 Hz check was met in one of the two runs with the VLM answering after the fix and just missed in the other (1.04 % late steps against 1 %). Stage 4 records the planned paths by hand. For stage 5 three changes follow: the depth is aligned only for the frames the VLM needs and the guard runs on the raw depth, the goal distance uses a near percentile in the box, and the targets are named uniquely.
