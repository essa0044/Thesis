# Deployment on the Quadrotor {#sec:deploy}

This chapter answers RQ3: how the software is deployed on a standard quadrotor platform. It compares the two pipeline architectures, describes how the parts are connected and what runs where, how the drone knows its position indoors and what it does when this position fails, and the staged plan by which the system goes from the simulation to flights in the lab. State of 27 December 2026: the Jetson and the camera are in the lab and stages 1 to 3 are done, except for the parts named below. The quadrotor kit is ordered and has not arrived yet. The results of the later stages will complete this chapter.

## Two pipelines {#sec:pipelines}

Section @sec:arch introduced the two architectures. Table @tbl:pipelines compares them.

Table: Pipeline A (VLM on board) and pipeline B (VLM on a ground station). {#tbl:pipelines}

| | Pipeline A: on board | Pipeline B: ground station |
|---|---|---|
| Where the VLM runs | Jetson Orin Nano (8 GB, shared with everything else) | desktop GPU on the ground |
| Data sent over the radio | none needed (telemetry only) | the RGB stream (e.g. RTSP, H.264) down, goal candidates up |
| Model size | about 4 B parameters at 4 bit (5.1 GB in use, stage 1) | any; e.g. a 30 B model |
| VLM delay | 4.7 s per answer (stage 1), 5.1 s in the simulated mission (stage 2) | 0.4 s on the GPU in the simulated mission (stage 2c), plus network and video encoding (not measured) |
| Time to the target in the simulated mission | 29 s (mean of 60 flights, stage 2) | 15 s (mean of 60 flights, stage 2c), without a radio link |
| Behaviour if the link fails | unaffected | no new goals; the guard and the control loop stay on board, so the drone stops or holds |
| Depth guard | on board | on board (never over the network) |
| Suits | independent operation, no infrastructure | large models, development, debugging |

In both pipelines the safety-relevant part — the depth guard and the control loop — stays on board, so the network can only delay the goal, never the reaction to an obstacle. Chapter 4 showed that for drone views a larger model gives no better boxes (69 % for the 4B, 69 % for the 30B), so the larger models that pipeline B allows buy little for this task; they would help mainly with the correct "not found" answers (66–72 % against 49 %). What pipeline B gains is time. In stage 2c (Section @sec:stage2c) the simulated flights were repeated with the VLM on a fast GPU: an answer took 0.4 s instead of 5.1 s, and a mission 15 s instead of 29 s, with the same success. This is the best case, because no radio link was simulated. The price is a computer on the ground and a link that must hold until the goal is found. The thesis deploys **pipeline A**, because the drone should work without a network, and 14 s per mission are a small price for that. The same program can run pipeline B, because the VLM is reached over HTTP.

## Hardware integration

Figure @fig:wiring shows how the parts are to be connected. The drone is not built yet.

- **Flight controller.** The Pixhawk 6C runs PX4 and keeps the drone stable. One USB cable connects it with the Jetson. It carries the commands of the flight program, which uses MAVSDK as in simulation, and the positions of the visual odometry (both MAVLink).
- **Companion computer.** The Jetson Orin Nano Super developer kit sits on the X500's payload platform. Its system runs from a microSD card (JetPack 6.2.x); a 2 TB NVMe SSD (Lexar NM620) is mounted as a work disk for the models, the Docker storage and the data. It is fed from the battery through an XT30 output of the power board and a 5.5 × 2.5 mm barrel plug. The voltage and the polarity of this plug are measured with a multimeter before it is connected for the first time (stage 5).
- **Camera.** The RealSense D435i is mounted forward-looking on the depth-camera mount and connected to the Jetson by USB 3. It provides the RGB image (VLM), the depth image (3-D goal and guard), the two infrared images and the IMU (visual-inertial odometry).
- **Battery.** A 4S 5000 mAh LiPo powers motors, flight controller and Jetson.
- **Stop path.** There is no remote control. The telemetry radio of the kit (433 MHz) connects the Pixhawk with the ground station program QGroundControl on a laptop. There a person arms the drone before every flight and can stop the motors: with "Disarm" on the ground and "Emergency Stop" in the air. This path does not run through the Jetson. The Wi-Fi is switched off before take-off.

![Connections on the quadrotor as planned: power (red), data (blue) and what runs on each computer. There is no remote control; the laptop on the ground arms the drone and can stop its motors over the telemetry radio.](figures/fig_wiring.png){#fig:wiring width=100%}

## Software on the Jetson

The Python modules for the goal, the search and the guard are the same as in simulation. The flight program for the real drone was written on 26 December 2026. It has been flown in PX4's own simulator (Section @sec:flightprogram) but has not run on the Jetson yet; in particular its connection to the RealSense has not been tried. The VLM, the camera and the guard have run on the Jetson in test programs that call the same functions. The software stack is:

- JetPack 6.2.x (Ubuntu with CUDA), headless, on the microSD card; models, Docker storage and data on the NVMe SSD;
- the VLM server: Ollama [@ollama], which uses llama.cpp [@ggml_llamacpp], with CUDA, Qwen3-VL-4B-Instruct q4_K_M (3.3 GB), kept loaded;
- the RealSense SDK (librealsense) for RGB, depth, infrared and IMU streams with hardware time stamps;
- visual-inertial odometry (below), and beside it a small program that hands the camera's colour and depth pictures and the odometry's positions to the flight program, because only one program can open the camera;
- the flight program: checks before the take-off, VLM worker, control loop at 20 Hz, logs;
- the link to PX4: a process of its own with the dead-man's switch of Section @sec:viofirst.

**Memory budget.** The 8 GB are shared between CPU and GPU. The model file is 3.3 GB. With the vision encoder's work memory and a 2,048-token context the VLM takes about 5.1 GB (stage 1), more than the 4–5 GB expected before. Beside the operating system and the VLM about 1.7 GB are left for the visual odometry and the flight program. This is tight: NVIDIA's own TensorRT benchmarks list Qwen3-VL-2B, but not the 4B, for the Orin Nano [@nvidia2026trtedgellm], and community guides give about 4 B at 4 bit as the board's limit [@adsahu2026orinnanoguide]. Whether the visual odometry fits beside the VLM is measured in stage 6a. If it does not, the fallbacks are LFM3-VL 2B (1.1 GB, Chapter 4) or the 2B Qwen3-VL at 8 bit (2.7 GB). Neither of them has been run on the Jetson.

## Indoor positioning by visual-inertial odometry {#sec:vio}

The control loop commands velocities, and PX4 needs a position estimate to hold them; indoors there is no GPS, and the Pixhawk's IMUs alone drift within seconds. VLN on the Fly [@tayar2026vln], with the same flight controller and camera and a larger Jetson Orin NX, used an OptiTrack motion-capture system fused by EKF2. The lab has none, so the drone estimates its own motion from its camera: **visual-inertial odometry (VIO)** from the D435i's two infrared images and its IMU, running on the Jetson. The first choice is NVIDIA's Isaac ROS Visual SLAM (cuVSLAM), which supports the RealSense on Jetson; OpenVINS [@geneva2020openvins] is the alternative. The VIO's pose (position and attitude, but no velocity) is sent to PX4, and PX4's estimator (EKF2) fuses it as external vision, with GPS and compass switched off, as described in PX4's visual-inertial-odometry guide [@px4_vio]. If the VIO fails the tests of stage 6, the drone flies only what this position allows, and the failure is reported as a result. SINGER goes another way on the same Jetson: an optical-flow sensor wired to the flight controller [@adang2025singer]. It would leave the Jetson to the VLM, but it is not part of this thesis.

Why not GPS? Indoors the satellite signals are weak and arrive mostly reflected from walls and ceilings, so the position wanders and jumps by metres; even outdoors the X500's M10 receiver is accurate to only one to a few metres, while the drone passes obstacles with about half a metre of clearance. Stage 6 measures this directly in the lab: with the drone standing still on PX4's default GPS settings for five minutes, every metre that PX4's position wanders is error.

Why not fly without any position source? PX4 can hold a velocity only if it can estimate it. The IMUs alone integrate small biases into position errors of metres within seconds, so OFFBOARD velocity commands - including "velocity zero" - cannot be executed, and PX4 does not accept OFFBOARD or Position mode without a valid local position estimate. The mission needs the position as well: goals are points in the room, and arrival is decided by the distance between the drone's position and the goal.

This choice has four consequences for the thesis:

1. The D435i's infrared dot projector improves depth but disturbs VIO feature tracking; it is either switched on every other frame or off, at some cost to the depth image.
2. VIO and the VLM share the Jetson's GPU and memory. VIO must never stall; the VLM can wait. The rules that follow from this are listed in Section @sec:viofirst.
3. Without motion capture there is no external ground truth. Distances (stopping distance, clearance, stand-off) are measured with floor markings, a tape measure and video; VIO drift with return-to-start tests.
4. VIO can lose track in plain or dark rooms. PX4 must then land the drone by itself. Section @sec:viogaps shows what happens and which settings this needs.

**A working recipe on the same hardware.** Bernas [@bernas2025gpsdenied] built a GPS-free PX4 quadrotor with exactly this combination — a Jetson Orin Nano, a RealSense D435i and Isaac ROS Visual SLAM — and published the code. It runs no VLM, so it shows that the VIO part works on the Orin Nano, not that it still works with a 4B VLM beside it. Its set-up is adopted for stage 6, with the changes named here:

- **Jetson:** JetPack 6.2, MAXN SUPER power mode, NVMe SSD with the Docker storage moved onto it.
- **VIO:** Isaac ROS Visual SLAM (release 3.2, ROS 2 Humble) in NVIDIA's Docker container with the RealSense image; D435i firmware 5.13.0.50. Optional IMU calibration: at least 3 h of static IMU recording, noise parameters by Allan variance, entered in the VSLAM launch file.
- **Link to PX4:** Bernas sends the pose through MAVROS, in a second container, and a USB-to-serial adapter into the Pixhawk's TELEM2 port. Here the link of Section @sec:viofirst passes every pose to PX4 over the USB cable that also carries the commands, as MAVLink messages, without MAVROS and without the adapter. One cable less can fail, and a pulled cable has the same result as a lost position: PX4 lands. The way through MAVROS stays as plan B.
- **PX4 parameters** (his PX4 v1.15.4; checked against v1.17.0): `EKF2_HGT_REF` = vision, `EKF2_EV_DELAY` = 50 ms (then tuned), `EKF2_GPS_CTRL` = 0, `EKF2_BARO_CTRL` = off, `EKF2_RNG_CTRL` = off, `EKF2_MAG_TYPE` = none; in addition `EKF2_EV_CTRL` to fuse vision position, velocity and yaw, as the PX4 guide requires [@px4_vio]; as no velocity is sent, only the position and the yaw have an effect. Four settings differ from his since 26 December 2026 (Sections @sec:viogaps and @sec:flightprogram): the barometer stays on as a second source of height, the camera's place on the drone is entered (`EKF2_EV_POS_X`, `_Y`, `_Z`), the positions are not handed on to the telemetry radio (`MAV_0_FORWARD` = 0), and PX4 does not ask for a compass before it arms (`SYS_HAS_MAG` = 0).
- **Order of tests** (changed, because there is no remote control): carry the camera, and later the finished drone, through the fly zone with the propellers off and compare the estimate with a mark on the floor; then a first hover with PX4's own take-off, hold and landing; only then OFFBOARD with a simple pattern (a square) before any mission code.

What the thesis adds to this recipe is the measurement it does not report: drift (return-to-start and tape), and whether VIO keeps 30 Hz and its tracking while the VLM runs on the same GPU and memory. We found no published work that measured a visual position and a VLM of this size together on one Jetson in flight (Section @sec:rw-shared).

## When the visual position is late, lost or gone {#sec:viogaps}

**Why.** VIO and VLM share one chip, so a position can come late, and in a plain or dark room the tracking can be lost. Does this upset the drone's balance or push it off its place? And does the drone come down safely when the position, the flight program or the whole Jetson is gone?

**How.** On 26 and 27 December 2026, 161 flights were flown in PX4 v1.17.0's own simulator, which has no pictures, with the vehicle code of this thesis. The drone flew 1.5 m high without GPS and compass. Its position came only from a simulated VIO: the simulator's true pose with 5 mm of noise, 60 times per second and 50 ms late. This VIO was interrupted for 0.1 to 3 s, delayed, slowed down, shifted by 1 m or stopped for good, or the flight program was frozen or killed. The motion sensors had one of two strengths of noise. "Strong" is the simulator's own, with which the drone wandered by 0.5 m within 4 s even without a pause (median). "Weak" is a tenth of it, with 5 cm. The real drone should lie between the two. The simulator starts its noise from a fixed number, so the first 125 flights all had the same noise and were not independent tries. The 36 flights with strong noise on which the two tables rest were therefore flown again, each with a noise of its own, and only these are given here.

**A pause does not affect the balance, but the position.** The Pixhawk keeps the drone level with its own motion sensors, so the tilt during a pause was that of an undisturbed hover (Table @tbl:viogaps-pause). What goes wrong is the position that PX4 believes, and the longer the pause, the more (Figure @fig:viogaps a). When the VIO is right again, so is PX4. If the tracking was lost in the meantime, the movement during the pause is missing for good, and a goal set before is wrong by the same amount. With positions up to 0.4 s late, or only three per second, the tilt stayed below 5° and the drone within 0.2 m (weak noise) or 0.5–1.6 m (strong noise) of its spot.

Table: Pauses of the visual position while hovering, with PX4's default settings (n = 14–15 pauses per cell, 15 flights). Error of the position that PX4 believes at the end of the pause, median (largest), and largest tilt, median. {#tbl:viogaps-pause}

| Pause | Position error, weak noise | Position error, strong noise | Tilt, weak / strong noise |
|---|---|---|---|
| none | – | – | 0.3° / 2.7° |
| 0.1 s | 0.5 cm (1 cm) | 2 cm (3 cm) | 0.3° / 2.2° |
| 0.5 s | 1 cm (2 cm) | 4 cm (15 cm) | 0.3° / 2.5° |
| 1 s | 2 cm (3 cm) | 12 cm (22 cm) | 0.3° / 2.4° |
| 3 s | 8 cm (21 cm) | 68 cm (193 cm) | 0.5° / 3.4° |

**PX4's default settings do not always bring the drone down.** When the position stops for good, PX4 waits about 5 s and then changes to modes that need a pilot with a stick. Most drones then came down somehow, up to 25 s later, but one of 19 was still flying when the recording ended after one minute, 43 m away (Table @tbl:viogaps-stop, Figure @fig:viogaps b). With the settings chosen here all 15 flights landed, 2.8–4.6 s after the position was gone. A frozen flight program is a different case. PX4 does not notice it, because MAVSDK, the program's link to PX4, is a process of its own and goes on repeating the last velocity: the drone simply flew on.

Table: Something stops for good: the position (alone, or with the flight program or the whole Jetson) while the drone hovers, or the flight program while it flies at 0.5 m/s. Time until the drone is on the ground, and its distance then from the place where it happened; for flights that had not landed, the largest distance recorded. {#tbl:viogaps-stop}

| Case | Landed | On the ground after, median | Distance, median (largest) |
|---|---|---|---|
| Position gone, PX4's defaults, strong noise | 11 of 12 | 5.8 s | 2.4 m (42.8 m) |
| Position gone, PX4's defaults, weak noise | 7 of 7 | 17.6 s | 0.8 m (0.9 m) |
| Position gone, settings chosen here, strong noise | 12 of 12 | 3.8 s | 0.5 m (1.2 m) |
| Position gone, settings chosen here, weak noise | 3 of 3 | 4.0 s | 0.1 m (0.1 m) |
| Program frozen, settings chosen here | 0 of 2 | – (26 s recorded) | 12.2 m, 12.6 m |
| Program frozen or killed, with dead-man's switch | 5 of 5 | 4.1 s | 1.2 m (1.2 m) |

![The longer the visual position is missing, the more wrong is the position that PX4 believes; when it stays away, the drone lands within about 5 s with the settings of this thesis, but not always with PX4's defaults. (a) Pauses while hovering, with PX4's default settings: single pauses (small marks, n = 14–15 per point, 15 flights) and medians (large marks). (b) The position stops for good, alone or with the flight program or the whole Jetson: 19 flights with PX4's defaults, 15 with the settings of this thesis. Open marks had not landed after 60 s and show the largest distance. PX4 v1.17.0's own simulator, 1.5 m high, two strengths of sensor noise, simulated VIO with 60 positions per second, 50 ms late, 5 mm noise.](figures/fig_vio_gaps.png){#fig:viogaps width=100%}

**What was changed because of it.**

- *Landing.* PX4 now lands at once when the position is gone or the commands stop, and the barometer stays on as a second source of height. Pauses of 0.5–1.3 s pass without a reaction (16 of 16), pauses of 1.6 s lead to a landing (4 of 4).
- *Dead-man's switch.* In these flights a small second process ended MAVSDK when the flight program had sent no new command for 0.5 s. The commands stopped and PX4 landed. The link of Section @sec:viofirst has since taken over this task. A fence, beyond which PX4 lands as well, is the second safeguard.
- *Hovering.* After a jump of the VIO by 1 m the drone moved 0.1 m when it held "zero speed", but 1.0 m when it held "this spot" (weak noise; with strong noise there was no clear difference). The next section shows why "zero speed" alone is not enough either.
- *Settings.* PX4 is told where the camera sits. With the camera 15 cm in front of the centre, half a turn on the spot otherwise moved the drone by 25–37 cm instead of 9–11 cm. The made-up place on the map that PX4 wants before it arms gets the altitude zero. With the lab's real 370 m, PX4's height jumped from 1.5 m to −368.5 m after a pause of 0.5 s (one flight).

**Limits.** The simulator has no pictures, no wind, no walls and no ground effect, its VIO never drifts away unnoticed, and there are few flights per case. The numbers show the mechanism and the order of magnitude, not what the real drone will do. Stage 6a measures how often positions really come late with the VLM on the same chip, and stage 5 repeats the failures on the real drone with the propellers off.

## The flight program, flown with failures {#sec:flightprogram}

**Why.** The flights of Section @sec:viogaps tested PX4 and the vehicle code, not the program that will fly the real drone. This section tests that program as a whole. Does it reach the goal? Does the drone come down when a part of the system fails?

**How.** The simulator and PX4's settings are those of Section @sec:viogaps; the VIO's positions came 60 ms late instead of 50. The flight program, its link and MAVSDK ran unchanged, as they will on the Jetson. New are drawn colour and depth pictures and a stand-in for the VLM, which finds a red box by its colour and answers after 4.7 s, the Jetson's time. The VLM's own mistakes are therefore not tested. The drone flew at 0.5 m/s and 1.2 m high to a box 5 m ahead, in some flights with a pole in the way. The rules for judging were fixed before the flights and use the simulator's true positions. A mission has to land 1–2 m from the target's surface, with the drone's centre never closer than 0.45 m to anything. After a loss of the position or the program, the drone has to be on the ground within 9 s and 2 m. The final version flew through the whole list of cases twice on 27 December 2026, once with the sweep and once with the active search of Section @sec:search: 334 flights. Besides "weak" and "strong" sensor noise there was a "medium" one, 0.3 of the simulator's own.

**328 of 334 flights went as expected.** Five of the others met the pole with strong noise; in the sixth the motors did not stop after the landing (Table @tbl:fp-all).

Table: The 334 flights of the final program. Sensor noise is weak except in the last two rows. {#tbl:fp-all}

| Group | Flights | As expected |
|---|---|---|
| Nothing fails (hover, line, square, mission) | 64 | 64 |
| Object not there | 14 | 14 |
| VIO disturbed, comes back | 30 | 30 |
| VIO with other coordinates, GPS with a fix | 26 | 26 |
| Failure on the way up | 22 | 22 |
| VIO gone for good | 22 | 21 |
| Depth pictures missing, frozen or empty | 12 | 12 |
| Program, link, cable, Jetson or VLM fails | 32 | 32 |
| Person, radio, fence | 18 | 18 |
| On the bench, without propellers | 16 | 16 |
| Medium or strong noise, without the pole | 38 | 38 |
| Medium / strong noise, pole in the way | 20 / 20 | 20 / 15 |

**When the position, the program or the computer was gone for good, the drone was on the ground within 5 s.** This holds for all 78 flights in which the position, the program, the link, the cable or the Jetson failed in the air, or the VIO began again with other coordinates. With weak noise it took at most 3.6 s, with strong noise at most 4.7 s. The largest distance from the place of the failure was 1.35 m (Table @tbl:fp-gone, Figure @fig:flightprogram c, d). Rules 4 (comparison with PX4), 5 (no position) and 6 (dead-man's switch) of Section @sec:viofirst are made for these cases. Without the radio it took 15 s. Without depth pictures the drone stopped at once and stood until its time was up (twelve of twelve). When the VIO was only disturbed on the way to the goal, the drone went on or searched again (rule 3) and landed at the target.

Table: Something fails while the drone flies to the goal or searches. Time until it is on the ground and distance then from the place of the failure, median (largest). {#tbl:fp-gone}

| Failure | Flights | On the ground after | Distance |
|---|---|---|---|
| VIO gone, flying, weak noise | 6 | 3.5 s (3.5 s) | 0.50 m (0.56 m) |
| VIO gone, flying, strong noise | 6 | 3.4 s (4.7 s) | 0.55 m (1.35 m) |
| VIO begins again, turned, searching | 6 | 3.5 s (3.6 s) | 0.07 m (0.10 m) |
| Program killed, flying, weak noise | 6 | 2.8 s (2.8 s) | 0.48 m (0.50 m) |
| Program hangs, flying | 6 | 2.8 s (2.9 s) | 0.48 m (0.51 m) |
| Link killed, flying | 4 | 3.5 s (3.6 s) | 0.77 m (0.89 m) |
| USB cable pulled, flying | 4 | 3.5 s (3.5 s) | 0.80 m (0.82 m) |
| Jetson dead, flying | 6 | 3.5 s (3.5 s) | 0.82 m (0.91 m) |
| Radio gone, searching | 4 | 14.6 s (14.8 s) | 0.07 m (0.09 m) |

![The real drone's flight program in PX4's own simulator. When the position, the program, the link or the computer failed for good, the drone was on the ground within 5 s, and without the radio after 15 s. With strong sensor noise it did not always keep its distance from a pole. (a) Nearest distance between the drone's centre and the pole's surface, 20 flights per column for the final program, 10 for the version before the last correction. (b) The visual position is silent for 0.8 s and begins again at zero after the drone has turned: distance from the place of the loss, before the independent check (2 flights) and with the final program (6 flights), each up to the landing. (c, d) Time until the drone was on the ground and its distance then, one mark per flight; failures while flying or searching at 1.2 m. PX4 v1.17.0's own simulator, simulated VIO and VLM.](figures/fig_flight_program.png){#fig:flightprogram width=100%}

**An independent check found three dangers that 105 flights had not shown.** A second instance of the AI assistant (Claude), which had not written the program, read it together with the source code of PX4 and NVIDIA. The simulated VIO had been too good: its coordinates were always level, began on the floor and kept their heading after a loss. The old program was then flown again with a VIO that behaves badly. When the VIO began again with another heading, the drone flew off in two of two flights and came down 4.9 m and 3.8 m away (Figure @fig:flightprogram b). When the VIO had been started on a table, the program broke off the take-off (two of two). When it had been started with the camera tilted by 8°, the drone sank from 1.1 m to 0.7 m on the way (two of two). Rule 4 was written for these three cases. In the final series the drone landed in the first case, flew at the right height in the second and was refused the take-off in the third.

**A mission can go on when the VIO begins again.** Landing is safe, but it ends the mission, and nobody knows yet how often the real VIO begins again. A correction is therefore prepared. It lays the new coordinates onto the old ones: it lets the last speed and turn go on for 0.7 s and puts the first position after the loss there. With it twelve of twelve missions in PX4's simulator reached the target after a VIO that had been silent for 0.8 s and then begun again at zero; without it four of four landed. PX4's position was then wrong by 0.05 m in the median (at most 0.10 m) and its heading by 1° (at most 5°). The correction is switched on only if stage 6a shows that the real VIO needs it.

**With strong sensor noise the drone does not keep its distance from the pole.** In an earlier series, one flight passed the pole at 0.24 m, nearer than the propellers reach (0.42 m). The guard then got its memory (Section @sec:safety). With weak and medium noise all flights stayed clear (Table @tbl:fp-pole). With strong noise neither version did so reliably: in the final series two of 20 flights passed the pole at 0.26 m. With the memory 3 of 30 flights with strong noise came nearer than 0.42 m (the final series and the one before it, which had the same guard), without it 2 of 10. This is no clear difference. The cause that remains is the position itself: with strong noise the drone was up to 0.77 m off its place even while hovering. The guard cannot repair this.

Table: Flying around a pole. Nearest distance between the drone's centre and the pole's surface while the program steered. {#tbl:fp-pole}

| Noise | Version | Smallest / median / largest | Nearer than 0.42 m |
|---|---|---|---|
| weak | final | 0.78 / 0.85 / 0.91 m | 0 of 20 |
| medium | before the memory | 0.76 / 0.88 / 0.94 m | 0 of 10 |
| medium | final | 0.75 / 0.87 / 0.97 m | 0 of 20 |
| strong | before the memory | 0.22 / 0.67 / 1.74 m | 2 of 10 |
| strong | with the memory, series before | 0.37 / 0.66 / 0.90 m | 1 of 10 |
| strong | final | 0.26 / 0.79 / 1.10 m | 2 of 20 |

**When the object was not there, the drone said so in fourteen of fourteen flights.** It looked in every direction and landed. With the sweep this took twelve answers and 138–141 s in the air, with the active search eleven answers and 101–105 s. The stand-in for the VLM never errs, so this tests the rule (Section @sec:search) and not the VLM.

**Without position and barometer PX4 does not notice the ground.** In one flight the VIO was taken away 0.5 s after the order to land. The drone was on the ground after 1.8 s, but its motors were still on when the test ended more than three minutes later. The simulated barometer had stopped sending data long before, a fault of the simulator. Without both PX4 has no height: it lowers the drone by thrust alone, and its land detector never reports the ground. In 80 more flights with the VIO gone during the landing, the motors stopped in 76 of 76 with the barometer and in 0 of 4 without it. On the real drone this needs two failures at once, and then only a person can stop the motors, with the emergency stop. The flight program now says so when the motors are still on after 12 s.

**What was changed because of the flights.**

- *Go-around.* It now begins at 2.5 m. With the old rule the drone never got past the pole (three of three flights).
- *Standing still.* With "zero speed" the drone stood 1.0 m before a wall and crept on to 0.5–0.7 m within 19 s (three of three). Now it flies back to its spot, and takes a new spot after a loss or a jump.
- *Radio.* PX4 passed every position from the USB cable on to the radio: 7.7 kB/s, where the radio takes 5.8 kB/s. The emergency stop needs this radio. The forwarding is now off.
- *Ground station.* MAVSDK reports itself as a ground station, so PX4 would not have noticed the loss of the real one. The link now holds these messages back.
- *Search.* Every view had cost two answers. After the order to stop PX4 turns the drone on a little, to about 5° past the wanted heading. The program allowed 3°, and so it threw the first answer of every new view away. Now it waits 0.5 s after a turn and allows 10° while it looks. With the target behind the drone the sweep took 83 s and 7 answers instead of 109 s and 12–14 answers. In the Gazebo flights this fault did not occur.

**Limits.** As in Section @sec:viogaps, the flights before the last two versions of the program all had the same sensor noise, so repeated flights were not independent tries. In the final series and the one before it, and in the comparison of Table @tbl:fp-pole, every flight has its own. The limits of Section @sec:viogaps hold here too, the pictures are drawn, and the VLM never errs. There are few flights per case. Nothing of this has run on the Jetson yet, and what the real VIO does after a loss is not known. Before the real drone flies near anything, it must hover within 0.3 m of its spot.

## Which search, when the object can be anywhere {#sec:directions}

**Why.** In the simulated series of Chapter 5 and of stage 2 the targets stood in front of the drone, at most just out of the picture. There the sweep and the active search of Section @sec:search hardly differed. In a real room the object can be anywhere.

**How.** The flight program flew in PX4's own simulator as in the last section, but nothing failed. The red box stood 4 m from the drone in 24 directions, 15° apart, counted to the right from straight ahead. The stand-in for the VLM saw the box whenever it was in the picture (48 flights per search), or missed it by chance in 3 of 10 pictures (72 flights per search). A third search was added as a fair opponent for the active one, "once around": a fixed list that goes to the right in steps of 55° and then a second time between the first views. It turns as little as possible and uses an answer only to decide whether to go on. The time runs from the beginning of the search until two answers agree on the place.

Table: Three searches with the object in 24 directions around the drone, 360 flights in PX4's own simulator. {#tbl:directions}

| | Sweep | Once around | Active search |
|---|---|---|---|
| *The VLM always sees the box* | 48 flights | 48 flights | 48 flights |
| Time until the place is confirmed, mean (longest) | 65 s (135 s) | 40 s (102 s) | 33 s (56 s) |
| VLM answers, mean | 6.9 | 5.5 | 4.4 |
| Turned on the spot, mean | 509° | 190° | 169° |
| *The VLM misses it in 3 of 10 pictures* | 72 flights | 72 flights | 72 flights |
| Found within 180 s | 54 | 61 | 66 |
| Time of these, mean | 79 s | 62 s | 49 s |
| Said wrongly that it is not there | 4 | 2 | 6 |

![Three searches with the object anywhere around the drone. (a) Time until the place of the object is confirmed, against its direction; the VLM always sees it; one mark per flight, lines through the means. (b) Share of the flights in which the place was confirmed by then, all directions together. Dashed: the VLM always sees the object (48 flights per search). Solid: it misses it in 3 of 10 pictures (72 flights per search).](figures/fig_directions.png){#fig:directions width=100%}

**The active search needed half the time of the sweep:** 33 s instead of 65 s on average (permutation test over the 24 directions, p < 0.001). With the box up to 45° from straight ahead the sweep was as good (17 s against 21 s). With the box behind the drone, from 120° on, it needed 112 s and the active search 38 s (Table @tbl:directions, Figure @fig:directions a).

**With a VLM that always sees the object, most of this comes from the order of the views.** The sweep turns from side to side. Its views are 30° apart and 69° wide, so it sees most directions twice before it has seen all of them once. The list that goes once around avoids both and came close to the active search; the difference of 7 s is not significant (p = 0.15). It was slow where the box stood at the edge of two views (30°, 195°, 315° and 330°, 62–102 s). There the list goes on and comes back late, while the active search turns towards the box.

**With a VLM that misses the object now and then, choosing by the answers pays.** The active search found the box in 66 of 72 flights within the 180 s that a flight may take, the sweep in 54 (Fisher's exact test, p = 0.013). Once around found it in 61 flights and needed 16 s longer than the active search (p = 0.02). After a first sight the active search stays with this direction. The lists go on after the next miss.

**The rule "not found" has a price.** When the VLM missed the box in 3 of 10 pictures, the active search said in 6 of 72 flights that it is not there. Looking at every direction three times instead of twice would lower this number and lengthen the search for things that really are missing. With nothing there the active search ended after 101 s, the sweep after 138 s.

**What follows.** The active search is now the default of the flight program. The comparison in the lab will begin with the object in front of the drone, at its side and behind it.

**Limits.** There was one red box without rivals, always 4 m away, in an empty room. The stand-in misses it by pure chance, while a real VLM may miss the same view again and again, and it never invents anything.

## Staged test plan

The step from a laptop simulation to flights in the lab is split into stages (Table @tbl:stages). Each stage changes one or two things compared with the one before and has a pass check; the next stage starts only when it passes, and every stage keeps its logs as thesis data. Stages 1–4 and 6a need no drone. The propellers stay off until the finished drone has been carried through the fly zone in stage 6.

Table: Staged test plan from simulation to lab flights. {#tbl:stages}

| # | Stage | What changes | Measured | Pass check |
|---|---|---|---|---|
| 0 | Laptop simulation | – | Chapter 5 | done |
| 1 | VLM bench on the Jetson | the computer | latency per answer on new pictures (50+ calls), first-call time, memory, temperature and clock throttling over 30 min, power; accuracy on the Chapter 4 samples at 896 px | median ≤ 10 s; accuracy within about 2 points of the workstation; ≥ 1 GB free; no throttling - passed |
| 2 | Jetson in the loop with Gazebo | VLM (2a) or mission code and VLM (2b) on the Jetson; PX4 and Gazebo on the lab workstation, over the USB-C link; 2c: the VLM on a fast GPU, the flight code of 22 December, and missing targets | the Chapter 5 series with the real VLM delay | success comparable to stage 0; 20 Hz held on the Jetson - 2a and 2c passed; 2b was not run, the 20 Hz check moves to stages 3 and 5 |
| 3 | RealSense bench | real RGB and depth, camera on a tripod | depth against tape at 0.5–5 m; VLM found rate and wrong-object rate on real pictures; guard distance with an object moved towards the camera; frame time stamps; dot projector on/off; the goal distance against tape was planned but not measured | errors and found rate known; guard stops at the set distance - passed, with limits (Section @sec:stage3) |
| 4 | Carried missions (4a); record and replay (4b) | camera and Jetson on one board; a person carries it and does what the flight program orders; the same paths recorded on a cart | 4a, the complete system without the drone: right object found, stops and detours at a pole, distance at the end against tape, losses of the position; the object in front, at the side, behind and missing. 4b: the recordings replayed through the mission code, goals and guard decisions against measured truth | 4a: stops 1–2 m before the right object, says so when it is missing; 4b: goals within about 0.5 m, guard triggers only where it should |
| 5 | Flight controller on the bench, propellers off | real Pixhawk 6C and Jetson, drone tied down | link and message rates; OFFBOARD accepted; 20 Hz with the complete flight program; what happens when the VIO is stopped, the camera pulled, the program killed, the USB cable unplugged, the ground station closed | every failsafe behaves as set, twice; the ground station stops the motors |
| 6a | VIO and VLM together on the Jetson, camera only | the visual odometry beside the VLM; needs no drone | positions per second, longest pause, age of the positions, drift back to a mark, without and with the VLM; whether the odometry goes on where it was after a loss of the tracking, or begins again; then the complete flight program, carried by hand: it says what the drone would do | at least 30 positions per second, no pause over 0.2 s, less than 0.2 m off; the person who follows its orders arrives at the target |
| 6 | Indoor position on the finished drone | first GPS standing still (why not GPS), then VIO into PX4 (set-up of Section @sec:vio); first carried by hand with the propellers off, then a first hover in the lab's fly zone with PX4's own take-off, hold and landing | GPS wander and jumps with the drone standing still; drift back to a mark; hover for 2 min, without and with the VLM answering | less than 0.2 m off when carried; within 0.3 m of its spot in the hover with the VLM answering |
| 7 | First flights, step by step | the full drone, at most 0.5 m/s, fly zone closed, a person at the emergency stop | (a) scripted moves; (b) guard only, towards a foam obstacle, with the stopping distance; (c) go-around a soft pole; (d) VLM goal from hover with turn-stop-look search; (e) the full test list | each sub-step safe before the next |
| 8 | Lab test series | Wi-Fi off in every flight | the Chapter 5 test list (targets, with and without an obstacle, sweep and active) with three flights per case, which begin with the target in front of the drone, at its side and behind it; same metrics | simulation-to-reality comparison |

Stages 3 and 4 also provide the real-depth data for the sim-to-real comparison if the flights are delayed or do not take place.

## Results of the stages {#sec:stage-results}

This section gives the results of the stages run so far. The other stages follow.

### Stage 1: the VLM on the Jetson {#sec:stage1}

The Jetson ran JetPack 6.2.x (L4T 36.4.7) in the MAXN SUPER power mode, with Ollama 0.40.21 and the same model file as the workstation (Qwen3-VL-4B-Instruct q4_K_M, digest 84f7ed8042fa). Pictures were sent at 896 px with a 2,048-token context; the desktop was switched off and a 16 GB swap file lay on the SSD. Table @tbl:stage1 compares the result with the workstation of Chapter 4.

Table: Stage 1: Qwen3-VL-4B-Instruct on the Jetson Orin Nano Super and on the workstation (Chapter 4, RTX 6000 Ada). Accuracy at IoU ≥ 0.5 with 95 % confidence interval. {#tbl:stage1}

| | Jetson Orin Nano Super | Workstation |
|---|---|---|
| Answer time, median (p90) | 4.69 s (5.24 s) | 0.6 s |
| of which prefill / decode | 3.19 s / 1.43 s (1,142 / 29 tokens; 20.4 tokens/s) | – |
| RefDrone test, target present | 68.1 % (65–71 %), n = 1,102 | 68.3 %, n = 1,002 |
| gRefCOCO val, target present (n = 252) | 88.5 % (84–92 %) | 88.9 % |
| Target absent, answered "not found": RefDrone / gRefCOCO | 52.0 % / 70.2 % | 51.3 % / 70.6 % |
| Model load (cold) | 5.3 s | – |
| Memory | 5.9 GB used at most, ≥ 1.7 GB free, no swap | – |
| 30-min soak | 367 answers, median flat at 4.69 s, max 65 °C, 17 W mean | – |

**Accuracy carries over.** The same model file gives the same accuracy on the Jetson within what this test can show: the differences are 0.2 and 0.4 points. The workstation's RefDrone value rests on 1,002 of the 1,102 targets, and with these numbers a difference of less than about 4 points on RefDrone would not be seen. The weakness carries over as well: the model still draws a box for about half of the absent drone targets. All five pass checks of stage 1 were met.

**About eight times slower.** An answer takes 4.69 s against 0.6 s on the workstation. Two thirds of it is prefill, the reading of the prompt and the picture (3.19 s); writing the short answer takes 1.43 s.

**Picture size does not change the cost.** At 448 and 896 px the prompt held 1,142 tokens and the prefill took about 3.2 s; at 640 and 1,024 px 1,185 tokens and about 3.4 s. As on the workstation (Chapter 4), Ollama scales every picture to roughly the same number of image tokens, so smaller pictures save nothing. A lower image-token setting in the runner or another runtime might shorten the prefill. Neither was tried, and their effect on accuracy would have to be measured.

**The prompt cache froze the board.** In the first attempt the board ran out of memory after about 15 answers and the watchdog restarted it. The llama-server inside Ollama 0.40 keeps each prompt with its picture (about 160 MB) in a RAM cache of up to 8 GiB by default; with a new picture for every answer, this fills the 8 GB board. Setting `LLAMA_ARG_CACHE_RAM=0` switches the cache off, and memory then stayed flat over more than 400 answers (ollama/ollama#18264).

**Files in the cache can block the GPU.** On 11 December, while recordings were replayed, Ollama stopped with an out-of-memory error for 322 MB of the vision encoder, although 4.5 GB were free. A further 2.4 GB held files that had been read before, and the Jetson's GPU cannot take this cache back. Emptying the cache and restarting Ollama before a test avoids it, and the replay program now lets go of the files it has read.

**Memory is the tightest point.** The VLM takes about 5.1 GB. Beside it and the operating system about 1.7 GB are left for the VIO and the flight program. Whether that is enough shows in stage 6a, where the VIO runs beside the VLM.

**Caveat.** On this L4T version `tegrastats` printed no GPU clock, so the throttling check rested on the temperature (at most 65 °C, far from the limit of about 99 °C) and on the answer time, which stayed at 4.69 s through all 30 minutes. Later runs read the GPU clock from sysfs, but in stage 2 the GPU was busy only 38 % of the time, so the clock under continuous load has not been logged yet.

### Stage 2: the Jetson's VLM in the simulated mission {#sec:stage2}

In stage 2a only the VLM moved to the Jetson. It ran as in stage 1 (MAXN SUPER with jetson_clocks, Ollama 0.40.21, the same model file, 2,048-token context, prompt cache off) and was reached over the USB-C link. PX4 v1.17.0, Gazebo Harmonic 8.15.0 (headless) and the mission program ran on the lab workstation. The series repeated the 60 runs of the Chapter 5 final series: two worlds (nd_test, and nd_obstacles with a pole in the way), three targets and five runs each, once with the sweep search and once with the active search, with a 360 s limit and a consensus of 2 of 3 answers. PX4 and Gazebo were restarted for every run. Table @tbl:stage2 compares the result with Chapter 5, where the VLM ran on the laptop's CPU; the full tables are in `results/jetson/stage2/`.

Table: Stage 2a against the Chapter 5 final series (60 runs each). Ranges are over the group medians (world × target × search). {#tbl:stage2}

| | Stage 2: Jetson VLM, lab workstation | Chapter 5: laptop CPU |
|---|---|---|
| Success, sweep / active | 30/30 / 30/30 | 28/30 / 29/30 |
| Time to goal | 20.6–38.7 s | 113.0–262.7 s |
| VLM answer time | 4.61–5.19 s | 49.2–55.2 s |
| VLM answers until the goal was accepted | 2–5 | 2–6 |
| VLM answers per run, with those in flight | 4–7 | 2–6 |
| Closest propeller pass at the pole | 0.40 m | 0.04 m (depth pictures 1.8 s late, Section @sec:simfail) |
| Stand-off (aim 1.5 m) | 1.57–2.11 m | 1.88–2.05 m |
| Failed VLM calls | 0 | – |
| Control loop (slowest run per group) | 19.6 Hz; ≤ 0.2 % of the steps more than 75 ms after the one before | – |
| Simulation speed (real-time factor) | 0.93–0.96 | – |

**Every run reached the right target.** Success was 60/60, against 57/60 on the laptop. With 60 runs each this is not a significant difference (Fisher's exact test p = 0.24). There were no simulator errors, no frozen-depth steps and no failed VLM calls. The closest propeller pass at the pole was 0.40 m. The much closer pass on the laptop (0.04 m) came from late depth pictures, not from the slower VLM.

**The mission is about six times faster.** The median time to goal over the twelve groups fell from 211.9 s to 31.7 s; per group it was 4.9 to 11.7 times shorter. The answer itself is about ten times faster. The USB link adds nothing that can be measured. The answer time depends on how the model writes its answer: on one line it took 4.64 s (median of 132 answers), as in stage 1; the same answer spread over several lines took 5.17 s (190 answers); a "not found" took 3.45 s (26 answers).

**The answer is no longer the only big cost.** The flight and the going-around do not get faster, so the time to goal shrank less than the answer time. In nd_test, for the red box, a run took 21.1 s: two matching answers (about 10 s) before the drone set off, and about 11 s of flying.

**More answers arrive during the flight, and they move the goal.** The median number of answers per run rose from 2–6 to 4–7, but the number needed until the goal was accepted did not (2–5 against 2–6). The later answers updated the goal: at the end of a flight it lay 0.25 m (median) and up to 1.34 m from where it had first been accepted. The medians of the stand-off came closer to the aim in nd_obstacles (1.57–2.00 m against 1.92–2.05 m) and stayed about the same in nd_test, while the single runs spread more: standard deviation 0.26 m against 0.08 m. Five of the 60 runs ended closer than the aim of 1.5 m, the closest at 0.99 m. The real drone will not ask the VLM again once the goal is confirmed (Section @sec:viofirst), so this effect will be missing there; stage 2c shows what this costs.

**Over all flights the active search had no advantage.** Until the goal was accepted, both searches needed 2.0 answers for the red box, 4.0 (sweep) and 4.1 (active) for the green box, and 3.9 each for the barrel. In the empty world the barrel gave the same picture as on the laptop: 5.0 answers with the sweep against 4.2 with the active search, and 38.7 s against 32.3 s to the goal (means). In the world with the poles it was the other way round, with 2.8 against 3.6 answers. There the barrel's box lay at the 2 % limit of the edge rule: in four of the five sweep runs the goal was accepted from the first view, while the active search first turned to centre the barrel. The time to the goal was about the same for both (median of group medians 28.0 s for the sweep, 31.7 s for the active search). Turning is the smaller part of the search time: a turn of 30° took 1.8–1.9 s and one of 60° 3.4 s, an answer 4.6–5.2 s (medians).

**The Jetson had room to spare.** Over the 81 minutes it used at most 5,905 of 7,620 MB (at least 1.7 GB free), reached at most 60.4 °C and drew 10.6 W on average. The GPU clock stayed at 1,020 MHz from the first to the last minute, so there was no throttling at this load (the GPU was busy 38 % of the time).

**Caveat.** The VLM's delay is wall-clock time. At a real-time factor of 0.93–0.96 it was about 4–7 % shorter in simulated time than measured. This does not change the comparison.

Stage 2a passed: success was comparable to stage 0. The 20 Hz check on the Jetson is not covered, because the mission program ran on the workstation; it moves to stage 3 (frame timing and the depth guard on the Jetson while the VLM answers non-stop) and stage 5 (the full program on the Jetson with the real flight controller). Stage 2b, the mission program on the Jetson against the simulator, was not run.

### Stage 2c: the VLM on a fast GPU, two new flight rules and missing objects {#sec:stage2c}

**Stage 2c was 132 simulated flights in three parts.** Part A repeated the 60 flights of stage 2a (Section @sec:stage2) with the same model file and the same flight rules, but with the VLM on a fast GPU (NVIDIA RTX 6000 Ada). Part B repeated them with two new rules: the VLM is not asked again once the goal is confirmed (Section @sec:viofirst), and the guard stops the drone only after two pictures in a row that show an obstacle. Part C was 12 flights to an object that was not there: "the yellow ball" and "the chair", each three times in both worlds. The VLM ran on the simulator's own computer. No radio link and no video encoding was simulated, so the times are the best case for a ground computer.

Table: Stage 2c against stage 2a (60 flights each). Times and stand-off are medians, with the smallest and largest value in brackets. {#tbl:stage2c}

| | Jetson (stage 2a) | Fast GPU (part A) | Fast GPU, new rules (part B) |
|---|---|---|---|
| Success | 60/60 | 60/60 | 60/60 |
| One VLM answer | 5.1 s | 0.42 s | 0.45 s |
| Time to the goal (12 cases) | 31.7 s (20.6–38.7) | 14.9 s (12.5–18.3) | 14.2 s (12.1–17.8) |
| VLM answers per flight | 4–7 | 11–14 | 2–5 |
| Stand-off (aim 1.5 m) | 1.94 m (0.99–2.35) | 1.55 m (1.10–1.78) | 1.96 m (1.54–2.07) |
| Closest propeller pass at a pole | 0.40 m | 0.43 m | 0.42 m |

![Where the time of a mission goes, and where it ends. (a) Mean time per flight until the target. (b) Distance from the target's surface at the end, for the laptop of Chapter 5, the Jetson of stage 2a and parts A and B of stage 2c: one point per successful flight, line: median.](figures/fig_stage2c.png){#fig:stage2c width=100%}

**A fast ground computer makes the answer 12 times faster, but the mission only 1.5 to 2.2 times shorter.** Success was the same (Table @tbl:stage2c). The mean time fell from 29.0 s to 15.3 s, and what was saved was time spent waiting for answers (Figure @fig:stage2c a). Flying took 10 s in both. A radio link could add 4.7 s to every answer before the ground computer would be as slow as the Jetson. Its weak point is therefore not the delay of the link but its loss: without the link there is no goal.

**The new rules save 73 % of the VLM's answers (197 instead of 717), but the drone stops farther away.** Success and the distance to the poles stayed the same, and the mean time was 0.5 s shorter because the drone stops earlier. On the Jetson the first rule would have saved 149 of the 348 answers of stage 2a, all of them given after the goal was confirmed, when the drone flies and depends on the visual odometry. The median stand-off was 1.96 m instead of 1.55 m, always inside the allowed 0.5–2.5 m (Figure @fig:stage2c b). The reason is that the first goal is the least exact one. It is computed from 9–12 m away, where the heading error of 6° in this simulation puts it 0.9 m to the side. In part A the later answers, given from nearer, corrected this to 0.4 m. In part B the first goal stays. The real drone takes heading and position from the same visual odometry, so this error is not expected there, but that has not been measured.

**The rule of two agreeing answers kept the wrong ones out.** Of the 495 answers in part A that gave a goal, 7 put it more than 2.75 m from the target's surface, because a pole stood in the box or the depth came from behind the target. None of them became the goal that was flown to; the same held for 18 of 252 answers in stage 2a. The rule does not help when two answers agree on the same wrong depth, as in two flights of Chapter 5. Under the new rules such a goal would no longer be corrected once it is confirmed. This did not happen in the 72 flights.

**The drone never flew to an object that was not there.** All 372 answers of part C were "not found". The test was easy: simple scenes and only 48 different views. On drone photographs the same model draws a box for about half of the missing targets (Chapter 4). With 0 of 12 flights the true rate can still be as high as 26 % (95 % confidence interval), and higher if the three flights of a case count as one. The drone had looked in all 12 directions after 64 s, but it searched on until the limit of 180 s, because the program had no rule that says "it is not here". It has one now (Section @sec:search).

**The active search saves one answer, for one target.** In the empty world it found the barrel with four answers instead of five: its ten flights took 13.7–14.5 s, the ten with the sweep 17.7–18.4 s. For the two boxes both searches were the same. In the world with the poles the barrel gave no clear picture: the sweep either took it from the first view (12–14 s) or had to search for it (20 s), and the active search needed 12–17 s. On average over the 120 flights of parts A and B the active search was 0.9 s faster (14.6 s against 15.5 s; permutation test within the cases, p < 0.001). The flights of a case are nearly copies of each other, so this holds for these scenes and says little about others.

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

**The 20 Hz loop is not yet proven on the Jetson.** With the VLM answering, 0.77 % and 1.04 % of the steps came more than 75 ms after the one before, against a limit of 1 %, so the check was passed in one of the two runs. The guard's own time rose as well: its 99th percentile from 6 ms to 19–21 ms, and the longest single frame took 124 ms. In the guard tests of 11 December, which ran without the VLM, 1.9–3.7 % of the steps were late by the same measure, in all nine runs. The reason is not known; the live picture for the browser may have been on. With the VLM the likely cause is the software alignment of depth to colour, done for every frame on the CPU while the VLM competes for it. The guard was never blind: the oldest frame it used was 0.155 s old, against the limit of 0.5 s. For stage 5 the alignment should be done only for the frames the VLM needs, and the complete flight program has to be measured there again.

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

**At 4 and 5 m the test measured the background.** The box was about 20 cm wide, about 18 pixels in the depth picture, narrower than the centre region. At 5 m the region saw the background at 5.7-6.6 m. The far range was not measured again, and this leaves a gap. The guard reacts at 1.2 m, or at 2.0 m when the drone flies at 1 m/s, but the go-around asks for 2.5 m of free path, and the goal uses the depth at the target's distance. Beyond 2 m the thesis so far has only the datasheet and the spread of the distances in the VLM test below.

**The dot projector made little difference on cardboard up to 1 m.** The fill was 0.95-1.0 with the projector on and off. At 0.5 and 1 m the readings agreed within 1.2 cm; at 2 m the readings with the projector on lay 2.6-3.8 cm further than without it.

Table: Stage 3 VLM answers on real objects, 7 set-ups, 5 answers per position (140 answers). {#tbl:stage3-vlm}

| | Black box | Cardboard box | Wooden chair | All |
|---|---|---|---|---|
| Found | 35/35 | 34/35 | 35/35 | 104/105 (99.0 %) |
| Box on the right object | 35/35 | 34/35 | 30/35 | 99/105 (94.3 %) |
| Positions right by majority | 7/7 | 7/7 | 6/7 | 20/21 |
| "The yellow ball" (absent): not found | | | | 35/35 |

The objects were a black plastic storage box, a cardboard box and a wooden lab chair; "the yellow ball" was never in the room. Seven of the twelve planned set-ups were run, enough to put every object at every distance class (1.5, 3, 4.5 and 6 m, eyeballed) and in every lane at least once. The lab was in normal use, with people walking and other furniture in view. Whether a box was on the right object was judged from the saved pictures by an AI assistant (Claude). The author's own check of these judgements is still open.

**The VLM found the real objects and invented none.** It found 104 of 105 present objects and never reported the absent ball. The one miss was right: a person had walked in front of the cardboard box and hidden it, but the score counts it as a miss. The five answers of a position are not independent, because the camera stood still: their boxes differ by at most 0.5 % of the picture. Counted by position, the VLM boxed the right object in 20 of 21 cases (95 % confidence interval 76–99.9 %). The absent object was tested with one phrase in seven set-ups, which is too little to say that the model does not invent objects in the lab.

**The wrong boxes came from an ambiguous instruction.** All five wrong answers were at one position: "the chair" boxed a blue office chair about 7.5 m away instead of the wooden chair at about 6 m. Office chairs were in view in every set-up, and every other chair answer picked the wooden chair. All five answers at this position agreed, so the 2-of-3 rule would have accepted the wrong goal. For the flight tests the targets must be named uniquely, for example "the wooden chair".

**An answer took 4.90 s.** This is the median with a box found (at most 4.94 s); a "not found" answer took 3.68 s. The first call took 12.3 s while the model warmed up.

**The distance to the goal is uncertain beyond 2 m.** The distance under the box was steady only close to the camera. At the three positions of the two boxes nearer than 2.1 m it varied by 1–10 cm between the five shots. At their eleven positions between 2.8 and 5.8 m it varied by 7–100 cm (median 39 cm), although the VLM's box did not move. On the open frame of the chair the median depth in the box partly saw through to the background: 7.8-8.5 m for a chair at about 6 m. The goal distance should therefore use a near percentile in the box. These distances were not compared with a tape, so the accuracy of the goal is still open. It is measured in stage 4.

Table: Stage 3 depth guard on the real camera: corridor radius 0.8 m, stop at 1.2 m, a block confirmed in 2 pictures in a row. Raw: without the confirmation. The camera stood still and the object was moved towards it at 0.3–0.5 m/s; the distance is the one at which the guard reported the block. {#tbl:stage3-guard}

| Run | Stops (raw) | Distance at the stop | Note |
|---|---|---|---|
| Empty strip, 2 min, projector on | 0 (0) | - | nearest point in the tube 3.38 m |
| Empty strip, 2 min, projector off | 0 (0) | - | nearest point in the tube 2.35 m |
| Cardboard box, 5 approaches | 5/5 (5) | 1.155-1.183 m | |
| Cardboard box, 5 approaches, guard set to a drone speed of 1 m/s | 5/5 (13) | 1.927-1.971 m | stop by time to contact (2 s) |
| Broom handle, 5 approaches | 5/5 (5) | 1.149-1.191 m | handle alone in 3, holding hand in 2 |
| Person walking, 5 approaches | 5/5 (6) | 1.00-1.173 m | leading hand or knee |

The lens was about 1 m above the floor, level, looking down a clear strip of the lab. The guard ran as in the mission at about 22 Hz, with a median depth age of 0.051-0.053 s.

**Two set-up checks changed the test and the code.** With the lens too low and furniture beside it, the floor and the furniture fell inside the tube and caused 6 stops at 0.69-0.92 m; the camera was raised to 1 m and moved into the open aisle. In the next check, 18 stray points at 0.46 m on a dark board about 4 m away caused one stop in one picture out of 468. A block must now be seen in two pictures in a row. This costs one picture, 2-5 cm at 0.5-1 m/s; missing fresh depth still stops the drone at once.

**No false stops, and a stop in every approach.** The empty strip gave no stop in 2 x 2 min, with and without the projector, also without the confirmation. Four minutes are short: up to 0.75 false stops per minute would still fit this result (95 % confidence). In all five approaches with the box the guard reported it 2-5 cm inside 1.2 m.

**The time-to-contact rule works as set.** With the guard told that the drone flies at 1 m/s, the 2 s rule should react at 2.0 m. In all five approaches it did so at 1.927-1.971 m. The box itself moved at 0.3–0.5 m/s as before, so this tests the rule, not a fast approach. Close to the 2.0 m line the distance flickered across it in single pictures: 13 raw blocks became 5 confirmed stops. A sixth stop at the start of the run was the author walking out to the start position and is not counted.

**A thin pole is seen.** The broom handle alone triggered the stop in 3 of 3 clean approaches. In the other 2 the holding hand, at the same distance, triggered it, so those do not count for the pole. Three approaches are enough to show that it can be seen, not how reliably.

**A person is stopped by the nearest limb.** All five approaches stopped on the leading hand or knee. Two stops at 1.00-1.01 m came from a hand swinging forward within one picture while the body was tracked at 1.23 m.

**These are distances of detection, not stopping distances.** The camera stood still. How far a flying drone still moves after the guard has reacted is measured in stage 7.

**The side of the tube is blind close in.** After alignment the depth has the colour camera's field of view, 70° wide (fx 912.3 px over 1,280 px), which at 1 m covers only ±0.70 m to the side. The camera therefore covers the full tube width of 0.8 m only from 1.14 m on, just inside the stop distance; closer, an object entering from the side is in a blind spot. Head-on approaches are not affected. Running the guard on the raw depth, 87° wide, covers the tube from 0.84 m and also takes the alignment out of the guard's path. One attempt to test the side of the tube with the box failed as a test, because the box was mostly outside the picture. Held 1 m ahead and 0.6 m to the side, it was reported for the whole 5.5 s in the first of three holds, but only for 2.3 s and 1.3 s in the other two.

**Caveat.** The depth distances carry the unmeasured offset between the floor marks and the camera glass, so stage 3 shows how far the readings lie from the marks, not the absolute error. The VLM distances were eyeballed from floor marks. The width of the tube was not measured with an object at its edge; it follows from the geometry above.

Stage 3 passed, with limits: the found rate on real objects is known, and the guard reacted at the set distance in every approach. Three things stay open: the absolute depth error (the offset of the floor marks was not measured), the accuracy of the goal's distance (stage 4) and the 20 Hz loop on the Jetson, whose check was met in one of the two runs with the VLM answering and just missed in the other (1.04 % late steps against 1 %). Stage 4 records the planned paths on a cart. For stage 5 three changes follow: the depth is aligned only for the frames the VLM needs and the guard runs on the raw depth, the goal distance uses a near percentile in the box, and the targets are named uniquely.
