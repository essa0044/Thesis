# Plan to the end of the thesis

State of **26 Dec 2026**. This is the single plan from now to the submitted thesis: what happens when, how far the drone is
built at each point, what is needed for it and what decides whether a step passed. Update it whenever something changes and note the
change at the bottom. Operating manuals with every command: `jetson/README.md` (Jetson, camera, all stages on the real hardware),
`neurodrone/sim/README.md` (simulation). Running record: `docs/Report_for_Thesis.md`. The older version with the detailed protocol of
stages 1-3 (all done): this file at commit `0307ae8`.

**Two dates decide the order:** the lab workstation is there until **Thu 14 Jan 2027**; the drone kit has not arrived ("day 0" = the day it
does). Submission: proposed Fri 9 Apr 2027, latest Fri 30 Apr (no fixed deadline; to be agreed with the supervisor).

## 0. Where we are

| Stage | Result | Where |
|---|---|---|
| 0 Simulation, VLM on a slow CPU | 57 of 60 flights reached the target without a collision | Ch. 5, Report 15.8 |
| 1 VLM on the Jetson | 4.69 s per answer, accuracy as on the workstation, 1.7 GB left free | Ch. 6, Report 18.2 |
| 2a The Jetson's VLM in the simulated mission | 60 of 60; 32 s to the goal instead of 212 s | Ch. 6, Report 18.3 |
| 3 The real camera on a tripod | passed with limits: right object 99 of 105, guard stopped 5 of 5 for box, pole and person | Ch. 6, Report 18.5 |
| VIO late, lost or gone, in PX4's own simulator | balance never affected; seven traps found, the settings and code against them ready except one (step 6) | section 3, Report 18.6 |
| Not done | 2c (waits for the graphics card), 4 (cart), 6a (VIO + VLM on the Jetson); 5-8 need the drone | below |

## 1. The steps

### Now, without the drone

**Step 1. Let stage 2c finish** - workstation, runs alone, about 4 h once the graphics card is free.
It flies 132 simulated missions: 60 with a fast VLM (for the comparison "computer on the ground against computer on board", RQ3), 60 with
today's flight code, 12 with an object that does not exist. It waits by itself until the card has been free for 10 minutes and shows
`ALL DONE` at the end. Do **not** `git pull` on the workstation before that (it flies with the code it started with). Then copy
`~/stage2c.tgz` to the laptop. This is the only job left that needs the workstation's graphics card.

**Step 2. VIO and VLM together on the Jetson** - camera + Jetson on a table, 1-2 h, any day now, at the latest 7-8 Jan.
This answers the main open question: do the positions still come in time while the VLM computes on the same chip? Start the VIO, start
`vio_load_test.py`, move the camera in a loop and put it back on its mark, once with infrared only and once with everything the flight needs.
It measures positions per second, the longest pause, how old they are and how far off at the mark, without and with the VLM.
*Good:* at least 30 per second, no pause over 0.2 s, less than 0.2 m off. *Not good:* 30 pictures per second instead of 60, then a smaller VLM.
Commands: `jetson/README.md`, stage 6a, steps 0-5.

**Step 3. White wall, and a walk through the fly zone** - same day, ~1 h.
Push the camera 5 times towards a plain wall with its dot projector off: the guard must say `BLOCKED` at about 1.2 m (found on 26 Dec: where the camera
measures nothing, the guard believes there is nothing). Then carry camera and Jetson through the fly zone, three times round a 3 x 3 m square and once
half a turn on the spot, back onto the mark. *Good:* less than 0.2 m off, tracking never lost. *Not good:* posters or coloured tape on the floor and
walls, more light, again; still not good: order the optical-flow sensor the same day (section 5), it then arrives before the first hover.
Commands: stage 6a, steps 6-7.

**Step 4. Leave the workstation** - half a day, done by **Thu 14 Jan**.
Copy what exists only there onto an external disk (`~/ssd_backup`, `~/stage3_vlm`, `~/stage3_guard`, the VLM pictures of stage 2, the benchmark folder on
its Windows side) and make the image of the Jetson's SD card. Then connect the Jetson to the Windows laptop instead: `ssh` over USB-C, internet over
the phone's hotspot, QGroundControl installed. From then on the laptop does everything the workstation did, and nothing on the drone needs either of
them in flight. Commands: `jetson/README.md`, "Without the workstation".

**Step 5. Cart recordings** - laptop + Jetson + camera, half a day, any time in January.
Push the camera towards the black box, the cardboard box and the wooden chair, each once with a free path and once with a pole in the way, plus two
half turns: 8 recordings. The Jetson then replays them through the flight software: does it pick the right goal, and does the guard stop at the pole and
nowhere else? This is also the real-world part of the thesis if the drone comes too late. Commands: stage 4.

**Step 6. The flight program for the real drone** - Claude, January, nothing for Essa to do but say yes.
Still missing: reading colour, depth and positions from the VIO's camera node, each judged by the time it was taken; a bench mode (commands without taking
off); the rules of section 3 (throw the goal away and search again after a loss or a jump, land when the position is gone or PX4 has changed the mode, "too little
measured = stop"). Everything is tried in the simulator first. The dead-man's switch, the fence and the safe settings are done (26 Dec).

### When the kit arrives (day 0)

**Step 7. Build it completely, the propellers stay in the bag** - days 1-3.
Assemble frame, motors, Pixhawk, GPS, radio; Jetson on the plate; camera at the front, level, on something soft (vibration is the known enemy of the
VIO). Everything is powered over USB at first: PX4 v1.17.0, calibration, our settings. Measure with a ruler how far the camera sits from the centre
and give it to PX4 (`--cam`), otherwise every turn on the spot looks like a sideways movement. Only then the battery, and before the Jetson's plug goes in:
measure its voltage and polarity with a multimeter.

**Step 8. Take something away, propellers OFF** - days 4-6.
The drone is tied to the table, the motors turn without propellers. Then the VIO is stopped, the camera pulled, the program killed, the cable between Jetson
and Pixhawk pulled, QGroundControl closed, the Kill button pressed. Each time the motors must stop or PX4 must go to Land by itself within a few
seconds. Every line of the list must have worked twice. Commands and list: `jetson/README.md`, stage 5.

**Step 9. Carry the finished drone through the fly zone, propellers OFF** - days 7-8.
The same walk as in step 3, now with the whole drone, on its battery, with all programs running and the VLM answering. Back on the mark less than 0.2 m
off, three times; on the spot half a turn: a few centimetres. This is the last check that can break nothing. **Only after it do the propellers go on.**

**Step 10. First hover, propellers ON** - fly zone only, week 2-3.
Fly zone closed, nobody inside, Kill button in QGroundControl under the mouse, Wi-Fi off. The program takes off to 0.7 m with PX4's own take-off, holds 10 s, lands;
three times, then 1.0-1.5 m for 2 minutes, then with the VLM answering. Once the VIO is stopped on purpose at 0.7 m: it must land by itself.
Propellers off again after every session. **Decision:** the drone stays within 0.3 m of its spot with the VLM answering -> step 11; it does not -> the
optical-flow sensor.

**Step 11. Small flights** - week 3-4, at most 0.5 m/s.
One new thing at a time: a square of 1 m sides, then flying towards a foam block (the guard must stop), then around a soft pole, then the first whole
mission with the VLM's goal. Each one first in the simulator with the same settings, then once slowly, then three times. Everything is logged on the
Jetson and filmed with a phone.

**Step 12. The lab series** - week 4-5.
3 targets x {free path, pole in the way} x {sweep, active search} x 3 = **36 flights**, or 24 with 2 each if time is short. Counted as in the simulation: target
reached, time, distance to the target, closest pass; plus the drift of the VIO. About 5 flights per battery, so 2-3 days. Wi-Fi off in every flight: that
is the proof that nothing on the ground takes part.

**Step 13 (optional). Outdoors, carried by hand** - half a day, dry weather.
Carry the drone (propellers OFF) along a marked path on the campus and compare the end point with the mark, with the VLM looking for a real object. It shows
that the method does not depend on the lab, without needing a permission to fly outdoors.

**Step 14. Writing** - alongside, and the last 4 weeks full time.
After every step its results go into Chapter 6 the same week. The corrections in section 6 first, they need no new data. Complete draft to the supervisor, one
week for corrections, submission.

## 2. How far the drone is built, and the propellers

| State | Built | Power | Propellers | Ends when |
|---|---|---|---|---|
| A, on the table | complete: frame, motors, Pixhawk, GPS, radio, Jetson, camera | USB only | **OFF**, in the bag | calibrated, our settings read back without differences (step 7) |
| B, on the table, tied down | the same | battery (Jetson's plug measured first) | **OFF** | every "take away" test worked twice (step 8) |
| C, carried by hand | the same | battery | **OFF** | back on the mark < 0.2 m, three times, with the VLM (step 9) |
| D, in the fly zone only | the same | battery | **ON** as the very last thing, **OFF** after the session | steps 10-12 |

The drone is never built "half": what flies later is what is tested. The only thing that comes late is the propellers. In states A-C a mistake costs nothing.

## 3. VIO and VLM: what happens when the position is late or gone

**The balance does not depend on the VIO.** The Pixhawk keeps the drone level with its own motion sensors, several hundred times per second. The VIO only
says *where* the drone is. Measured in PX4 v1.17.0's own simulator (26 Dec, 125 flights, `neurodrone/results/sim_vio_gaps/README.md`):

| What happens | What the drone does |
|---|---|
| the VIO pauses for 0.5 s while hovering | position off by 1 cm (little sensor noise) to 6 cm (a lot, worst case 16 cm); balance unchanged; right again as soon as the VIO is back |
| ... for 1 s / 3 s | off by 2-15 cm / 8-69 cm (median); balance unchanged |
| the VIO is up to 0.4 s late, or sends only 3 positions per second | flies on, a little less steady |
| the tracking was lost meanwhile | what it moved in that time is missing **for good**: the goal is then wrong by that much |
| the VIO is gone, PX4's own settings | waits 5 s, then drifts: up to 36 m away, 3 of 15 flights never landed |
| the VIO or the whole Jetson is gone, our settings | lands by itself: on the ground after 4-5 s, 0.1-1.9 m from its spot (12 of 12) |
| the flight program freezes while flying | without protection it **flies on for ever**; with the new dead-man's switch on the ground after 4 s, 1 m further |

**The rules that follow:**

1. The VLM only computes while the drone hovers or turns on the spot; once the goal is confirmed it is not asked again (`--vlm-when search`).
2. While it computes, a watcher looks at the VIO: fewer than 45 of the 60 positions per second, or 0.1 s without one -> the VLM's answer is cut off.
3. A pause up to about 1 s: nothing happens, the motion sensors bridge it.
4. More than 0.5 s without a position, tracking lost, or a jump of the position: stop, **throw the goal away**, search again. The place of the goal was measured in positions
   that may now be wrong.
5. About 2 s without a position, or 1 s without commands from the program: PX4 lands by itself. No program on the Jetson is needed for that.
6. Hovering means "zero speed", not "back to the spot": after a jump of the VIO by 1 m the drone then moves 0.1 m; holding the spot it would fly the whole metre.
7. The search turns slowly (20 degrees per second), because turning is the hardest movement for the VIO.

What nobody on board notices is a VIO that slowly runs away without saying so (seen by others when it loses motion-sensor data): the drone then drifts
while every number looks right. Against that: the drift test in step 2, slow speed, low height, a closed fly zone, and a hand at the Kill button. (The fence does not help here: it uses the
same wrong position.)

**What others did** (`docs/related_work/onboard_vio_and_vlm.md`): we found nobody who measured VIO and VLM together on one Jetson in flight. SINGER flies on
our board and takes its position from a small optical-flow sensor; GRaD-Nav++, also on it, does not say where its speed comes from; the others use LiDAR or motion capture.
The optical-flow sensor is our fallback, and step 2 is a result for the thesis whatever comes out.

## 4. Dates

| When | What |
|---|---|
| until Wed 6 Jan | step 1 (runs alone); the corrections of section 6; step 6 in the simulator |
| **7-8 Jan** (earlier if possible) | steps 2 and 3 -> decision about the optical-flow sensor |
| **until Thu 14 Jan** | step 4: last day the workstation is needed |
| 15-29 Jan | step 5, writing Chapter 6 (stages 2c, 4, 6a) |
| day 0 to day 8 | steps 7-9 (propellers off) |
| weeks 2-3 after day 0 | step 10 |
| weeks 3-4 | step 11 |
| weeks 4-5 | step 12 |
| the 3 weeks after that | complete draft to the supervisor, corrections, submission |

| The kit arrives by | then |
|---|---|
| Fri 12 Feb | everything incl. the lab series (5 weeks, until 19 Mar); submission in April |
| Fri 26 Feb | hover and a few demonstration flights (3 weeks), no series |
| later | no flights: steps 2, 3, 5 and 13 are the real-world part, and the thesis says so. The supervisor should agree to this **now** |

## 5. To order or to ask now

1. **The shop:** when does the kit come? The answer decides between the three lines above.
2. **The supervisor (email this week):** the dates, the fallback without flights, the fly zone and its rules, the rules for using AI tools in the text, page limit,
   German abstract, declaration.
3. Small things: a USB-to-serial adapter (3.3 V) + JST-GH 6-pin cable (~15 EUR; the VIO's own wire to the Pixhawk, so it does not share the USB cable with the
   commands), vibration-damping foam or rubber dampers for the camera, foam mats or a foam block, a LiPo bag, a multimeter (the lab has one?).
4. **Optical-flow sensor** (Holybro H-Flow, ~230 EUR): only if step 2 or 3 fails, then the same day. It gives the Pixhawk its speed over the ground without the Jetson.
5. Not needed: a remote control (Kill button over the 433 MHz radio instead; PX4's own take-off, hold and landing work on the VIO alone in the simulator). A USB gamepad on
   the laptop is a cheap extra for a hand landing.

## 6. Writing: what is left

The whole text was checked against the raw files on 26 Dec by a checker that had not written it: **the main numbers are right, several explanations are not.** The list with
26 points, line numbers and new wording: `docs/TEXT_CORRECTIONS.md`. The weightiest:

1. The "2 of 3 answers" rule does **not** filter invented objects (same picture, same mistake): 49 % accepted against 51 % with one answer.
2. The two close passes in the simulation came from a stalled simulator, not from a missing memory of the obstacle.
3. The active search has no proven advantage beyond about one answer, and none over all flights on the Jetson.
4. "Same code, same request as in the benchmark" is not true (system prompt, picture size).
5. "Nobody flies on the 8 GB Orin Nano" is not true (SINGER, GRaD-Nav++): the claim becomes "no generative VLM of this size on it, and nobody measured VIO and VLM together".

| Chapter | State | Remaining | When |
|---|---|---|---|
| Abstract | draft | rewrite at the end; German one if required | last 4 weeks |
| 1 Introduction | drafted | corrections; contributions once the results are in | January |
| 2 Related work | drafted | corrections; the works in `docs/related_work/onboard_vio_and_vlm.md` | January |
| 3 System design | drafted | corrections; hardware table as built; section 3 of this plan | January |
| 4 VLM evaluation | done | corrections 1, 4, 8, 11 | January |
| 5 Simulation | done | corrections 2, 3, 7, 10; stage 2c | January |
| 6 Deployment | up to stage 3 | stages 2c, 4, 6a, then 5-8 as they finish; the failure tests of 26 Dec | continuous |
| 7 Discussion, 8 Conclusion | drafts | answers to RQ1-3, limits, simulation against reality | last 4 weeks |

Essa has to look through the 140 answers of stage 3 (`review.csv`, column `correct`): so far only Claude has judged them.

## 7. Protocols of the remaining tests

- **Stage 4 (step 5):** `jetson/README.md`, stage 4. Pass: accepted goals within ~0.5 m of the target; the guard blocks at the pole and nowhere on the free paths.
- **Stage 6a (steps 2, 3):** `jetson/README.md`, stage 6a.
- **Stage 5 (steps 7, 8):** `jetson/README.md`, stage 5. QGroundControl: airframe Holybro X500 V2, calibration (accelerometer, gyro, compass, level), battery 4S. Jetson power:
  XT30 from the power board to the 5.5 x 2.5 mm barrel plug, 13-16.8 V, polarity measured first. Clocks: `listener vehicle_visual_odometry` in the MAVLink console must show
  `timestamp - timestamp_sample` of about 30-100 ms (others flew with 554 ms without knowing).
- **Stage 6 (steps 9, 10):** `jetson/README.md`, stage 6. Before the VIO settings go in: 5 minutes of GPS standing still indoors (why the drone flies on the VIO).
- **Stage 7 (step 11):** (a) square, 1 m sides; (b) guard towards the foam block, stop distance by tape and video; (c) around a soft pole; (d) the whole mission.
- **Stage 8 (step 12):** the simulation's test list, 3 runs per case (simulation: 5).

## 8. Risks

| Risk | Early sign | What then | Decided by |
|---|---|---|---|
| VIO and VLM do not fit together | step 2 fails | 30 pictures/s; VLM only while hovering; smaller VLM; optical-flow sensor | 8 Jan |
| The fly zone has too little to see | step 3 fails | posters, tape, light; optical-flow sensor | 8 Jan |
| Vibration spoils the VIO in flight | step 9 good, step 10 bad | softer camera mount; optical-flow sensor | first hover |
| The kit comes late | no delivery date by mid-January | table in section 4 | 12 / 26 Feb |
| Crash | - | spare propellers, net, 0.5 m/s, 0.7-1.5 m height, logs copied after every session | - |
| Time slips | a step more than a week late | 24 instead of 36 flights; no step 13 | each step |

## 9. Working rules

- One step at a time; its check before the next. Every step keeps its raw logs (`~/nd_results/<stage>/` on the Jetson) and a summary in
  `results/jetson/<stage>/` on GitHub.
- Write-ups: a low-effort subagent drafts from the summary files; the orchestrator checks every number against the raw files before it is pushed.
- Instructions to Essa: every command labelled **[WORKSTATION]**, **[JETSON]**, **[JETSON, in the container]** or **[LAPTOP]**, with which window to use and
  whether to stop something first; long runs inside `screen`.
- GitHub (`essa0044/Thesis`) is where all changes are made.

## Changes to this plan

- 26 Dec 2026 (afternoon): **plan rewritten** after Essa's question how the VIO and the VLM share the Jetson and what a late VIO does. New: the steps in 3-4 sentences each, the
  build states with the propellers, the dates counted from the day the kit arrives, the VIO/VLM rules. Behind it: 125 flights in PX4's own simulator (Report 18.6,
  `neurodrone/results/sim_vio_gaps/`), a check of the whole thesis text against the raw files (`docs/TEXT_CORRECTIONS.md`), a look at what others fly with
  (`docs/related_work/onboard_vio_and_vlm.md`). Code: dead-man's switch and indoor origin in `vehicle.py`; `px4_params.py` with `--profile failsafe`, `--cam`, `--fence`; the VIO at 60 instead of
  90 pictures/s, without map, with a longer motion-sensor queue (untested on the Jetson); `vio_load_test.py` measures lag and drift; the guard bench writes how much of the picture was measured.
  Corrected: the first hover does **not** need a gamepad or remote control (said on 26 Dec at noon): PX4's own take-off, hold and landing worked on the VIO alone in the simulator.
  The milestones M1-M7 of 7 Dec are replaced by section 4.

- 26 Dec 2026 (later): **the flights run without Wi-Fi** (Essa): everything needed is on board; a link is only for
  starting and for fetching logs, and the Wi-Fi is switched off before take-off as evidence. Only the telemetry radio for
  the kill button stays on. Stage 2c is one command now: `neurodrone/sim/stage2c.sh start` (A: 60 runs with a fast GPU,
  same settings as 7 Dec; B: 60 runs with the flight code of 22 Dec; C: 12 runs with absent targets).
  First try 26 Dec 12:41: another job of Essa's was using the workstation's GPU, Ollama put 3 % of the model on it (16.6 s
  per answer); nothing flown. The script now waits until the GPU has been free for 10 minutes.

- 26 Dec 2026: **no access to the lab workstation from 15 Jan 2027.** Nothing on the drone needs it: the Windows laptop
  takes over as the Jetson's screen, as ground station (QGroundControl + telemetry radio) and, if needed, for the
  simulator (it flew the 15 Nov series; with the VLM on the Jetson its small GPU only draws Gazebo). The Jetson gets its
  internet over Wi-Fi (jetson/README.md, "Without the workstation").
  **To do on the workstation while it is there (lab days 7-14 Jan), in this order:**
  1. stage 2c, pipeline B in simulation: the only job that needs its fast GPU (RQ3); unattended, can run beside the
     Jetson tests;
  2. simulation with the changed guard (`--guard-confirm 2`), with `--vlm-when search`, and with an absent target;
  3. copy what exists only there to an external disk: `~/ssd_backup`, `~/stage3_vlm`, `~/stage3_guard`, the VLM
     pictures of stage 2 (not on GitHub), and the Windows side's benchmark folder;
  4. the image of the Jetson's SD card (item 9), onto the external disk, not the workstation;
  5. test the laptop link, the Jetson's Wi-Fi, and QGroundControl with the radio on the laptop.

- 22 Dec 2026 (rule, Essa): **the VIO has priority; the VLM may answer later but never at the VIO's cost.** Kept in three
  layers: processor cores and memory (`jetson/vio/nd_priority.sh`), GPU (`neurodrone/vio_gate.py`: no VLM call while the
  VIO is weak, a running call is cut off), flight (`--vlm-when search`: no VLM call once the goal is confirmed). A Jetson
  has no GPU priority setting (NVIDIA forum; the default driver gives equal ~1 ms slices, arXiv 2406.05221), so only the
  third layer is a full guarantee in flight: **the first flights use `--vlm-when search`**, whatever stage 6a shows.
  The flight program takes the gate already; it gets the VIO's poses from the ROS 2 camera class still to be written.

- 22 Dec 2026 (later): **no motion capture** (Essa's decision), neither for flying nor as a reference. The drone's own
  movement comes from the VIO; fallback if the VIO fails: the H-Flow optical-flow sensor. Accuracy is measured with floor
  marks and a tape (`vio_check.py drift`, `vio_load_test.py`).

- 22 Dec 2026: **stage 6a added and moved to the first lab day in January, before the assembly:** VIO + VLM non-stop on
  the Jetson with only the camera (`vio_load_test.py`, jetson/README.md "Stage 6a"). If the VIO slows down, the VLM
  takes turns (`sim_mission.py --vlm-when search`: no calls once the goal is confirmed). `GuardConfirm` was so far only
  in the bench and replay tools; it is now in the flight program too (`--guard-confirm 2`). The simulation series of
  15 Nov and 7 Dec flew without it: repeat a short series in the simulator before the first flight.
  `nd_vslam_realsense.py`: the colour profile had a parameter name the 4.51.1 driver ignores; fixed.
  Still to write: a camera class reading colour and depth from the ROS 2 topics (the VIO owns the camera).
  Status: no recordings (stage 4) or assembly in the repository since 11 Dec; M1 (18 Dec) is open.

- 11 Dec 2026: stage 3 done, passed with limits (Chapter 6 @sec:stage3, Report 18.5, results/jetson/stage3/report.md).
  Guard: 2-pictures-in-a-row confirmation added (GuardConfirm). Edge test dropped from the write-up (set-up flawed;
  the blind spot is shown by geometry); TTC test at 1 m/s run 11 Dec evening. For stage 5: align depth only for VLM frames and run the guard on raw depth (87 deg, removes the
  side blind spot below 1.14 m); goal distance from a near percentile in the box; unique target names.

- 10 Dec 2026 (later): flights in the lab's dedicated fly zone; no RC transmitter planned (Essa: control from the PC).
  Stop path independent of the Jetson: QGroundControl on the PC over a telemetry radio pair (Pixhawk TELEM1),
  its Kill button (decided 10 Dec; the lab has no RC requirement). The X500 V2 kit ordered (item 1) includes a SiK
  Telemetry Radio V3, 433 MHz (EU-legal): nothing extra to buy. Propellers stay off through stage 5; fitted for the first hover (stage 6). Camera mount ordered, screws available.
  Stage 3.2 done (7 of 12 set-ups, enough: every object at every distance and lane). Code still to write for stage 5:
  RealSense camera option in the mission program, a bench mode (OFFBOARD without take-off), failsafe test logging.

- 10 Dec 2026: stage 3.1 depth accuracy ends with the 9 Dec data (0.5-2 m usable after the 6 cm floor-mark offset).
  No far-range (3-6 m) depth test: the guard stops at 1.2 m (time-to-contact 2 s), so the range it acts on is
  covered; beyond 2 m the thesis cites the D400 datasheet. Stage 3.2 uses the lab objects (black box, cardboard box,
  chair; "the yellow ball" absent) in 12 arrangements, distances read from the floor marks.

- 8 Dec 2026: route 1 done (firmware 5.13.0.50, container built, IMU at 200 Hz, axis convention confirmed). The
  container has no pyrealsense2 module, so stage 3 runs on the host with `--no-imu`; IMU for our own tools later via ROS.

- 7 Dec 2026: first version (after stage 2a).
- 7 Dec 2026: USB-to-serial adapter moved from "arrange now" to "only if the free ways fail" (stage 6).
