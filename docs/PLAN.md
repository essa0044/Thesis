# Plan to the end of the thesis

State of **7 Dec 2026** (after stage 2). This is the single plan from now to the submitted thesis: what happens when,
what has to be arranged early, how each remaining test is done and what decides whether it passed. Update it whenever
something changes (dates, results, decisions) and note the change at the bottom. Operating manuals: `jetson/README.md`
(Jetson, camera, stages 1-6), `neurodrone/sim/README.md` (simulation). Running record: `docs/Report_for_Thesis.md`.

**Dates are a proposal.** There is no fixed deadline ("no strict deadline; agree on milestones", thesis to-do list,
October); the milestones below are to be agreed with the supervisor this week. The work started in early October, so
the proposed submission, **Fri 9 Apr 2027**, is about six months in, with a buffer to the end of April.

## 0. Where we are (7 Dec 2026)

| Stage | Result | Where |
|---|---|---|
| 0 Simulation (laptop, VLM on its CPU) | 57/60 runs reached the target without a collision | Ch. 5, Report 15.8 |
| 1 VLM on the Jetson | 4.69 s per answer, accuracy as on the workstation, 1.7 GB left free, no throttling | Ch. 6 `sec:stage1`, Report 18.2 |
| 2a Jetson's VLM in the simulated mission | 60/60; time to goal ~32 s instead of ~212 s; Jetson max 60 C | Ch. 6 `sec:stage2`, Report 18.3 |
| Thesis text | Ch. 1-5 drafted, Ch. 6 up to stage 2, Ch. 7-8 and abstract as drafts | `thesis/chapters/` |

Open from stage 2: the 20 Hz control loop measured on the Jetson itself (moves to stage 3 `timing` and stage 5).

## 1. Milestones (proposed)

| | Date | Done when |
|---|---|---|
| M1 | Fri 18 Dec 2026 | Camera IMU works (route 1); stage 3 measured and written up; stage 4 recordings made |
| M2 | Fri 15 Jan 2027 | Drone assembled; stage 5 (bench, propellers off) passed |
| M3 | Fri 29 Jan 2027 | Stage 6 decision: VIO holds position with the VLM running - or the fallback is chosen |
| M4 | Fri 12 Feb 2027 | Stage 7 first flights done (guard, go-around, VLM goal from hover) |
| M5 | Fri 26 Feb 2027 | Stage 8 lab series done (full or reduced) |
| M6 | Fri 19 Mar 2027 | Complete draft to the supervisor |
| M7 | Fri 9 Apr 2027 | Revised thesis submitted (latest: Fri 30 Apr) |

Holidays: university break about 23 Dec - 6 Jan (6 Jan is a holiday in Bavaria); Easter 26-29 Mar 2027.

## 2. To arrange this week (long lead times)

1. **Supervisor (email by Fri 11 Dec):** the four open questions of the Exposé (side chapter for the spiking work;
   pipeline B by measurement in simulation + argument, or in flight; **which lab space for flights (net or cage), who
   is the safety pilot, any permission needed**; a fixed set of targets as in the simulation) and these milestones.
2. **Remote control for the safety pilot.** The RadioMaster Pocket + ER8 receiver were only on the *optional* list
   (O3, O4). Check whether they were ordered; otherwise borrow the lab's or order now (about a week). Needed for
   stage 5 (RC-loss failsafe) and every flight.
3. **Not urgent - USB-to-serial adapter (3.3 V) + JST-GH 6-pin cable** (~15 EUR, not on the order list): only for
   stage 6, as a second, separate cable from the Jetson to the Pixhawk's TELEM2 port that carries the VIO position
   (Bernas's set-up; the mission keeps the USB cable). Try the free ways first in stage 6: the Jetson's own serial pins
   (`/dev/ttyTHS1`, Bernas found them noisy) or sharing the one USB link with `mavlink-router`. Buy it only if those
   fail (next-day delivery).
4. **LiPo safety bag** (optional item O6): lab safety rules, before the battery is first charged.
5. **Camera mount.** The order included the Holybro Depth Camera Mount (item 2, SKU 31110): 3D printed, 36 g,
   125 x 43 x 20 mm, clamps onto the X500's 10 mm payload rails - it is made for the drone, not to stand on a table
   (which is why the borrowed printed one tips over). Look for it in the X500 delivery. It comes as the printed part
   only, so check which camera holes it uses and get the screws: a short 1/4"-20 UNC camera screw for the tripod thread
   underneath, or two M3 screws for the threaded holes at the back (tighten to 0.4 Nm, D400 datasheet; check the thread
   depth there before choosing the length). **For stage 3 use the small tripod in the D435i box** (or any photo tripod
   with a 1/4" screw).
6. **Real targets, matching the simulation:** a red box and a green box (about 40 cm cubes: cardboard with coloured
   paper or paint, matte) and a blue barrel or bin (about 60 cm). Distractors: a brown cardboard box, a chair, a
   backpack and one red object that is not a box (bag, fire extinguisher). By Wed 9 Dec.
7. **Measuring tools:** tape measure of at least 8 m (a laser distance meter if the lab has one), masking tape for
   floor lines, a phone spirit-level app, a thin pole (3-5 cm, e.g. a broom handle on a stand) and later a foam block
   for the first guard flight.
8. **Not now:** the H-Flow optical-flow sensor (O5, ~230 EUR) is the fallback for indoor position if the VIO fails;
   decided at M3.
9. **After route 1 works:** an image of the Jetson's SD card on the workstation (`dd`), so a dead card costs an hour.

## 3. Week by week

| Week | Where | Work | Output |
|---|---|---|---|
| **Tue 8 Dec** | lab | Route 1: firmware 5.16.0.1 -> 5.13.0.50 on the laptop, `setup_vio.sh`, build the Isaac ROS container, `imu_check` (README route 1, A-E). Get the targets. | IMU PASS |
| **Wed 9 Dec** | lab | Floor lines; stage 3.1 depth, 3.4 timing. Optional overnight: 3 h still IMU (route 1 F) | depth.csv, timing |
| **Thu 10 Dec** | lab | Stage 3.2 VLM on the real targets (12 arrangements), 3.3 guard | review.csv, guard |
| **Fri 11 Dec** | lab/home | VLM review (`correct` y/n) + `vlm-score`; stage-3 write-up (subagent, checked); supervisor email | Ch. 6 stage 3 |
| **14-15 Dec** | lab | Stage 4: recordings on a cart, replay through the mission code | stage-4 report |
| **16-18 Dec** | lab | Unpack/assemble the X500 V2; Pixhawk in QGroundControl (PX4 v1.17.0 as in SITL, airframe, calibration, RC, battery, failsafes); Jetson power lead checked with a meter first; camera on the Holybro mount, level; camera offset measured. **M1** | drone on the bench |
| 21 Dec - 6 Jan | home | Break. Writing: Ch. 6 stages 3-4, Ch. 3 hardware table (as built), Ch. 5 cross-reference to stage 2, outline of Ch. 7 (answers to RQ1-3), figures (wiring, set-up photos) | text |
| 7-8 Jan | lab | Stage 5: MAVSDK over USB, OFFBOARD accepted (props off), message rates | |
| 11-15 Jan | lab | Stage 5 failsafes (program killed, USB unplugged, depth stale, RC lost); the full mission program on the Jetson with the real camera and the VLM: 20 Hz. Stage-6 preparation: TELEM2 adapter, MAVROS image (`setup_vio.sh --build-mavros`, ~1 h), PX4 VIO parameters (`px4_params.py --profile vio`). **M2** | stage-5 report |
| 18-22 Jan | lab | Stage 6: GPS wander (5 min standing); VIO in the container; drone carried by hand and on a cart (estimate in QGroundControl, return-to-start drift); VIO + VLM together (VIO >= 30 Hz, no tracking loss, memory) | |
| 25-29 Jan | lab (flight area) | Stage 6: first hover in Position mode on VIO with the safety pilot; drift over 2 min. **M3 decision** | stage-6 report |
| 1-5 Feb | flight area | Stage 7 a-c: scripted OFFBOARD moves (square), guard towards the foam block, go-around a soft pole | |
| 8-12 Feb | flight area | Stage 7 d-e: VLM goal from hover with turn-stop-look search; the full test list once. **M4** | stage-7 report |
| 15-26 Feb | flight area | Stage 8 lab series (section 4.8), then repeats of failed runs. **M5** | series table |
| 1-12 Mar | home | Ch. 6 stages 5-8 and sim-to-real; Ch. 7 discussion; Ch. 8 conclusion; abstract (+ German one if required) | full text |
| 15-19 Mar | home | Consistency pass over Ch. 1-8, figures, references, build, proofread. **M6** | draft to supervisor |
| 22 Mar - 2 Apr | | Supervisor feedback (Easter 26-29 Mar); repeats of tests if asked | |
| 5-9 Apr | | Revisions, formal checks, PDF/print. **M7** | submitted |

Optional, unattended, any time the workstation is free: **stage 2c, pipeline B in simulation** - the same 60 runs with
the VLM on a GPU machine (`OLLAMA=http://<gpu machine>:11434`, about 80 min). With the laptop CPU (~50 s), the Jetson
(~5 s) and a GPU (~0.6 s) this gives the mission time against the answer time, in closed loop: measured evidence for
RQ3 (pipeline A vs B) without a flight. First check whether the lab workstation has an NVIDIA GPU and Ollama.

## 4. The stages: how, how many, pass checks

### 4.1 Route 1: the camera's IMU (8 Dec)

Exactly as in `jetson/README.md`, "Route 1", steps A-E. Pass: `imu_check.py --level --tilt-test` ends with `PASS`
(Motion Module present; accel and gyro streaming; |g| = 9.81 +- 0.3 m/s^2; gyro bias < 0.05 rad/s; level within 2 deg;
nose-down gives negative pitch and right-side-down positive roll) and the ROS driver publishes the IMU at about 200 Hz.

### 4.2 Stage 3 measurement protocol (9-11 Dec)

**Common set-up.** Camera on its tripod on a table or stand, optical axis about 1.0-1.2 m above the floor (note the
height), levelled with the phone app; check with `imu_check.py --level` (in the container). Jetson: MAXN SUPER,
`jetson_clocks`, no desktop, Ollama with `qwen3-vl:4b-instruct` loaded. Run the tools in the container
(`bash /ssd/Thesis/jetson/vio/nd_py.sh scripts/realsense_bench.py ...`) so the IMU levels the guard; on the host add
`--no-imu`. **Floor lines:** from the point straight below the camera's front glass (plumb line or set square), a
masking-tape centre line straight ahead along the optical axis, with cross lines at 0.5, 1, 1.5, 2, 3, 4, 4.5, 5 and
6 m; mark 1/3 of the distance to the left and right on the 1.5, 3, 4.5 and 6 m lines (0.5, 1.0, 1.5, 2.0 m; if the room
is narrower than ~5 m use 1/4). **Always measure from the camera's front glass**; the tools add the 4.2 mm by which the
depth origin lies behind it (D400 datasheet, March 2026). Take a phone photo of every set-up. Note the light (lab
lights on, blinds open/closed) and the time.

**3.1 Depth accuracy** (`depth`, about 1 h)
- Target: a large flat matte wall, camera square on to it (the overlay picture must show one even colour; or the tape
  distance at the left and right edge of the view equal within 1 cm).
- Distances 0.5, 1, 1.5, 2, 3, 4, 5, 6 m; **two repetitions** on a plain wall (move the tripod away and set it up
  again: this includes the set-up error, as in practice) and, if there is one, one pass on a textured surface (posters,
  a printed board at least 1.2 x 0.8 m at 6 m): `--surface "plain wall"` / `--surface "textured"`, separate `--out`.
- `--emitter both`: every placement with the dot projector on and off (30 frames each).
- Gives per distance: error (bias) against the truth, noise (frame to frame), spread across the centre, fill (share of
  pixels with a depth). Fits sigma = a Z^2 (the simulation assumed a = 0.01). Compare with the datasheet: Z error
  within +-2 % at up to 2 m (80 % of the view, white wall, projector on).
- What it decides: how much the guard loses with the projector off (the VIO wants it off) - fill on plain walls.

**3.2 VLM on the real targets** (`vlm`, about 1.5 h + 1 h review)
- All three targets in view, plus the distractors placed at the sides/back, never in front of a target. Each target
  front-face square to the centre line, its front face on the cross line.
- **12 arrangements** (below): every target visits every distance (1.5 / 3 / 4.5 / 6 m) and every lane (centre /
  left / right) exactly once, and the three targets are always in three different lanes (no target hides another).
- Per arrangement one run into the same folder:
  `... realsense_bench.py vlm --instructions "the red box" "the green box" "the blue barrel" "the yellow ball" --condition distractors --out ~/nd_results/stage3/vlm`
  For each instruction type the target's forward distance (from the table); for "the yellow ball" (never in the
  room) type `absent`: this measures invented objects. 5 answers per position (a new picture each).
- In all: 12 x 4 x 5 = **240 answers** (~20 min of VLM time; ~5 min per arrangement with moving the objects).
- Optional: arrangements 1-4 again with the lights dimmed, `--condition dim` (same folder).
- Then copy the folder to the laptop or workstation, open `index.html`, fill `correct` (y = box on the named object,
  n = on something else) in `review.csv`, run `vlm-score`.
- Gives: found rate, correct rate, wrong-object rate (per target and condition), "not found" rate for the absent
  object, per position whether most of the 5 answers were right (what the 2-of-3 consensus needs), and the distance
  from box + depth against the truth (bias, RMS) - the 3-D goal's error on real data.

| # | the red box | the green box | the blue barrel |
|---|---|---|---|
| 1 | 1.5 m centre | 3 m left (1 m) | 4.5 m right (1.5 m) |
| 2 | 1.5 m left (0.5 m) | 3 m right (1 m) | 6 m centre |
| 3 | 1.5 m right (0.5 m) | 4.5 m centre | 6 m left (2 m) |
| 4 | 3 m centre | 4.5 m left (1.5 m) | 6 m right (2 m) |
| 5 | 3 m left (1 m) | 4.5 m right (1.5 m) | 1.5 m centre |
| 6 | 3 m right (1 m) | 6 m centre | 1.5 m left (0.5 m) |
| 7 | 4.5 m centre | 6 m left (2 m) | 1.5 m right (0.5 m) |
| 8 | 4.5 m left (1.5 m) | 6 m right (2 m) | 3 m centre |
| 9 | 4.5 m right (1.5 m) | 1.5 m centre | 3 m left (1 m) |
| 10 | 6 m centre | 1.5 m left (0.5 m) | 3 m right (1 m) |
| 11 | 6 m left (2 m) | 1.5 m right (0.5 m) | 4.5 m centre |
| 12 | 6 m right (2 m) | 3 m centre | 4.5 m left (1.5 m) |

(left/right = to the left/right of the centre line as the camera sees it, by the distance in brackets)

**3.3 Depth guard** (`guard`, about 50 min)
- Corridor 0.8 m, stop at 1.2 m, time to contact 2 s at the assumed `--speed` (0.5 m/s: time to contact = 1.0 m, so
  the 1.2 m stop decides).
- **Approaches:** move the object slowly (~0.3 m/s) along the centre line from 4 m towards the camera; at the beep
  stop, read the tape at its front face; after the run type the tape distances. Objects: the 40 cm box, the thin pole,
  a person; **5 approaches each**, with the projector on (`--emitter on --out .../guard_on`) and off (`--emitter off`):
  30 approaches. Expected: block at 1.2 m (+ reaction distance; the script logs the guard's own distance at the beep).
- **Time-to-contact branch:** 5 box approaches with `--speed 1.0` (time to contact = 2.0 m): must block at ~2.0 m.
- **Corridor edge:** the box 0.6 m to the side of the centre line, brought to 1.0 m: must block (3 times); at 1.0 m to
  the side: must not block (3 times).
- **False stops:** 120 s each looking into the empty room (projector on, off) and at a plain wall 2 m away (projector
  off, holes): `blocked_share` must be 0.

**3.4 Timing and the 20 Hz loop** (`timing`, 15 min)
- 60 s without and 60 s with `--vlm-load` (the VLM answering non-stop in the same process, as in the mission), each
  twice. Default streams (colour 1280x720 at 15 Hz, depth 848x480 at 30 Hz).
- Pass: frame age median < 0.1 s, almost no frames missed, **`loop_20hz_ok` true with the VLM running** (the guard
  needs at most 25 ms per frame at the 99th percentile, and at most 1 % of frame gaps exceed 75 ms).

**Results** go to `~/nd_results/stage3/` (Jetson) and, summarised, to `results/jetson/stage3/` on GitHub; the
subagent drafts Ch. 6 "Stage 3" and Report 18.x, checked against the raw files. **Stage-3 pass check**
(Table `tbl:stages`): errors and found rate known; the guard stops at the set distance; no false stops; 20 Hz holds
with the VLM.

### 4.3 Stage 4: record and replay (14-15 Dec)

- Camera + Jetson + Windows laptop (ssh over USB-C) on a cart, lens at ~1.2 m, Jetson on an extension lead; recorded
  on the Jetson host (no IMU there: keep the camera level) to `/ssd/nd_rec/`, colour + aligned depth + raw depth.
  Step by step: `jetson/README.md`, stage 4 (A: test recording and laptop link test before the day).
- **8 recordings:** the black box, the cardboard box and the wooden chair (unique names), each at the end of a strip
  with tape lines at 6.0 / 4.0 / 2.5 / 1.5 m, once with a free path and once with a thin pole 3.0 m from the target;
  plus 2 turning on the spot at 6 m. Marks typed on the lines (`d=4.0`, `d=4.0 o=1.0`, `absent`).
- Replay every recording twice on the Jetson, unattended: as in stage 3 (aligned depth, median) and with the stage-3
  fixes (`--use-depth raw --box-q 20`).
- Pass: accepted goals within about 0.5 m of the target's true position; the guard blocks at the pole (o=1.0 mark)
  and nowhere on the free paths.

### 4.4 Stage 5: flight controller on the bench, propellers off (16 Dec, 7-15 Jan)

- Assembly (X500 V2 is almost ready-to-fly): arms, Pixhawk 6C, GPS mast, power module, telemetry radio, receiver;
  the Jetson on the payload plate; camera on the Holybro mount at the front, **level** (as in the simulation and
  Bernas; a tilted camera made Isaac ROS's IMU fusion unstable in an NVIDIA forum case).
- **Measure the camera's position** relative to the drone's centre (forward, right, down in m, with a ruler) for
  `--cam-offset`.
- QGroundControl: PX4 v1.17.0 (the SITL version), airframe Holybro X500 V2, sensor calibration (accelerometer, gyro,
  compass, level horizon), radio calibration, flight modes (Position, Hold/Land, a kill switch), battery (4S),
  failsafes: RC loss -> Land, offboard loss -> Hold then Land, low battery -> Land.
- **Jetson power:** XT30 from the power board to the 5.5 x 2.5 mm barrel plug; measure the plug's voltage and polarity
  with a multimeter on the battery before connecting the Jetson (4S: 13-16.8 V).
- Tests (propellers OFF): MAVSDK over USB (message rates), OFFBOARD accepted with velocity setpoints, the full mission
  program with the real camera and the VLM on the Jetson (20 Hz, logged); failsafes: kill the program, unplug the USB
  cable, cover the camera (stale/empty depth -> stop), switch the remote off. Pass: every failsafe behaves as set.

### 4.5 Stage 6: indoor position (18-29 Jan)

- GPS standing still 5 min on PX4's defaults: how far the position wanders indoors (the reason for VIO).
- VIO as Bernas: Isaac ROS Visual SLAM in the container (infrared 640x360 at 90 Hz, projector off, IMU fusion with the
  default noise values, usbfs 1000), MAVROS over TELEM2 at 921600 baud, PX4 parameters from `px4_params.py --profile vio`
  (check the names against v1.17).
- Propellers off: carry the drone around (estimate in QGroundControl follows), 3 return-to-start laps on a cart
  (`vio_check.py drift --laps 3`), the same with the VLM answering non-stop: **VIO >= 30 Hz, no tracking loss, memory
  under the limit** (tegra log).
- Then in the flight area with the safety pilot: take-off in Position mode on VIO, hover 2 min, drift.
- **M3 decision (29 Jan).** VIO holds -> stage 7. If not: (a) VIO without the VLM in parallel (VLM answers only while
  hovering on a held position) if memory/GPU is the cause; (b) the H-Flow optical-flow sensor (order at once, ~1 week);
  (c) no flights: stages 3-5 and the stage-4 replays are the real-world evaluation (agreed core: bench + simulation).

### 4.6 Stage 7: first flights (1-12 Feb)

Safety pilot ready, flight area netted, slow speeds (0.3-0.5 m/s), each step safe before the next: (a) scripted
OFFBOARD moves (square, 1 m sides); (b) guard only, flying towards the foam block: stop distance against tape and video;
(c) go-around a soft pole; (d) VLM goal from hover with turn-stop-look search; (e) the full test list once.

### 4.7 Stage 8: lab series (15-26 Feb)

- The simulation's test list: 3 targets x {free path, pole in the way} x {sweep, active search} x **3 runs = 36 runs**
  (simulation: 5 runs each). One battery gives about 10 min, about 5 runs; with one battery and an hour of charging
  that is 2-3 days; a second battery (optional item O1, ~65 EUR) halves it.
- Same metrics as the simulation: success, time to goal, stand-off (tape), closest pass (video), VLM answers and
  delay; plus VIO drift per run. Reduced version if time is short: 2 runs per group (24).

## 5. Writing

| Chapter | State | Remaining | When |
|---|---|---|---|
| Abstract | draft | rewrite with hardware results (+ German abstract if required) | Mar |
| 1 Introduction | drafted | contributions updated with the results | Mar |
| 2 Related work | drafted | Bernas, Isaac ROS and any new related work | Mar |
| 3 System design | drafted | hardware table as built (microSD system, 2 TB work SSD, mount, remote) | break |
| 4 VLM evaluation | done | cross-reference to stage 1 | break |
| 5 Simulation | done | cross-reference to stage 2 (and 2c if run) | break |
| 6 Deployment | up to stage 2 | stages 3-8 as they finish (subagent drafts, checked) | continuous |
| 7 Discussion | draft | answers to RQ1-3, sim-to-real, limitations, pipeline A vs B | Mar |
| 8 Conclusion | draft | final | Mar |

To ask THI/the supervisor early: page limit, cover page, declaration of authorship, German abstract, print or digital
submission, citation style (IEEE in use).

## 6. Risks and fallbacks

| Risk | Early sign | Fallback | Decide by |
|---|---|---|---|
| Route 1 gives no IMU | no Motion Module in the container | JetsonHacks kernel modules or Intel's RSUSB host build (README); stage 3 meanwhile with `--no-imu` | 8 Dec |
| Firmware change fails | camera in recovery mode | `Intel.RealSense.FW.Update.exe -r`; or back to 5.16.0.1 | 8 Dec |
| VIO + VLM do not fit in 8 GB / one GPU | VIO < 30 Hz or tracking lost with the VLM running | VLM only while hovering; smaller VLM (LFM3-VL 2B, Ch. 4); H-Flow | 29 Jan |
| No flight space, safety pilot or permission | no answer by mid-December | stages 3-5 + replays as the real-world part (agreed scope) | 15 Jan |
| No remote control | not in the delivery | borrow from the lab / order O3+O4 | 11 Dec |
| Crash damage | - | spare propellers, netted area, slow speeds, everything logged before flights | - |
| Time slips | milestone missed by > 1 week | stage 8 with 2 runs per group; 2c dropped; writing buffer to 30 Apr | each milestone |

## 7. Working rules

- One stage at a time; its pass check before the next. Every stage keeps its raw logs (`~/nd_results/<stage>/` on the
  Jetson, series on the workstation) and a summary in `results/jetson/<stage>/` on GitHub.
- Write-ups: a low-effort subagent drafts Ch. 6 and the Report section from the summary files; the orchestrator checks
  every number against the raw files before it is pushed.
- Instructions to Essa: every command labelled **[WORKSTATION]**, **[JETSON]**, **[JETSON, in the container]** or
  **[LAPTOP]**, with which window to use and whether to stop something first; long runs inside `screen`.
- GitHub (`essa0044/Thesis`) is where all changes are made.

## Changes to this plan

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
