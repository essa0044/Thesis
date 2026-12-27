# Plan to the end of the thesis

State of **27 Dec 2026**. This is the single plan from now to the submitted thesis: what happens when, how far the drone is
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
| 2c The VLM on a fast graphics card, as on a ground computer; two new flight rules; objects that are not there | 120 of 120; 15 s per mission instead of 29 s with the Jetson (without a radio link); 12 of 12 flights with a missing object flew to nothing | Ch. 6, Report 18.8 |
| 3 The real camera on a tripod | passed with limits: right object 99 of 105, guard stopped 5 of 5 for box, pole and person | Ch. 6, Report 18.5 |
| VIO late, lost or gone, in PX4's own simulator | balance never affected; seven traps found, all closed | section 3, Report 18.6 |
| The flight program of the real drone, in PX4's own simulator | written, 334 flights with failures on purpose: 328 as expected; five of the others met a pole with ten times the sensor noise, in one the motors did not stop. Not yet run on the Jetson | step 6, Report 18.7 |
| Which search, when the object can be anywhere | the active search finds it in half the time of the sweep (33 s instead of 65 s; 360 simulated flights); it is now the default of the flight program | Ch. 6, Report 18.9 |
| Not done | 4 (cart), 6a (VIO + VLM on the Jetson); 5-8 need the drone | below |

## 1. The steps

### Now, without the drone

**Step 1. Stage 2c** - done on 27 Dec, nothing left to do.
132 simulated missions on the workstation, all evaluated (`neurodrone/results/stage2c/`). *Computer on the ground against computer on board (RQ3):* the answer comes 12 times faster (0.42 s
instead of 5.1 s), the mission takes 15 s instead of 29 s, success is the same (60 of 60). So the Jetson costs about 14 s per mission, and the drone needs no Wi-Fi. *The rules of 22 December:* as
successful and as fast; the drone stops about 2.0 m from the target instead of 1.6 m. *Objects that are not there:* 12 of 12 flights right, but the scenes were simple. **No job needs the
workstation's graphics card any more, and `git pull` there is fine again.**

**The set-up for steps 2, 3 and 5:** camera and Jetson fixed on **one board** (wood or a stiff box lid, about 40 x 30 cm; camera at the front edge). Its 30 cm cable is then long enough, you carry the
board like a tray, and no tripod, cart or helper is needed. Power: the Jetson's own supply on an extension lead. Commands from the laptop over the phone's hotspot. The phone shows in big letters what to
do and reads it aloud (`--phone`). All of it is described at the beginning of stage 6a in `jetson/README.md`.

**Step 2. VIO and VLM together on the Jetson** - on a table, 1-2 h, any day now, at the latest 7-8 Jan.
The VIO is the program on the Jetson that works out from the camera's pictures how the camera has moved. This step answers the main open question: do its positions still come in time while the VLM
computes on the same chip? Start the VIO, start `vio_load_test.py`, take the board, move it in a loop and lay it back into its outline (tape on the table), once with infrared only and once with
everything the flight needs. It measures positions per second, the longest pause, how old they are and how far off at the mark, without and with the VLM.
*Good:* at least 30 per second, no pause over 0.2 s, less than 0.2 m off. *Not good:* 30 pictures per second instead of 60, then a smaller VLM.
Then 10 minutes on the table, a small program says what to do: does the VIO go on where it was after a loss, or does it begin again at zero? If it begins again, every loss ends the
flight (with a landing) until I have added a correction.
Commands: `jetson/README.md`, stage 6a, steps 0-5b.

**Step 3. A plain surface, a walk through the fly zone, and the flight program in your hands** - same day, ~1.5 h.
Walk 5 times with the board towards something smooth and plain (white wall, door, cupboard, whiteboard), the camera's dot projector off: the guard must say `BLOCKED` at about 1.2 m. A cardboard box does
not count, it has edges and texture. (Found on 26 Dec: where the camera measures nothing, the guard believed that there is nothing.) Then carry the board through the fly zone, three times round a 3 x 3 m
square and once half a turn on the spot, back into its outline. *Good:* less than 0.2 m off, tracking never lost. *Not good:* posters or coloured tape on the floor and
walls, more light, again; still not good: order the optical-flow sensor the same day (section 5), it then arrives before the first hover.
Last, the whole flight program without a drone: the phone says what the drone would do ("turn right slowly", "walk forward slowly, 2.3 m to go", "STOP"), and you do
it until it says `ARRIVED`. Three times. That is the first run of the new program on the Jetson: expect small faults, and send me what it prints.
Commands: stage 6a, steps 6-8.

**Step 4. Leave the workstation** - half a day, done by **Thu 14 Jan**.
Everything of the workstation's Ubuntu side that the thesis needs is on GitHub since 27 Dec (logs and pictures of stages 2, 2c and 3). Not on GitHub: seven pictures of stage 3 with other people in them
(`~/stage3_vlm/frames`, the repository is public), the benchmark folder on its Windows side, and on the Jetson `~/nd_results` (raw answers of stage 1, timing and depth logs of stage 3): copy these onto an external disk and make the image of the Jetson's SD card. Then connect the Jetson to the Windows laptop instead: `ssh` over USB-C, internet over
the phone's hotspot, QGroundControl installed. From then on the laptop does everything the workstation did, and nothing on the drone needs either of
them in flight. Commands: `jetson/README.md`, "Without the workstation".

**Step 5. Carried missions and cart recordings** - laptop + Jetson + camera, 1-2 days, any time in January after step 3.
*Carried missions (new, the more important half):* the program of step 3, with you in place of the motors: black box, cardboard box and wooden chair, each with a free path and with a pole
in the way, 3 times each = 18 runs of about 3 minutes (first with the camera towards the object, then with the object at your side, then with your back to it: only there the search has something to do), and 3 runs with an object that is not there. At the end you type in the distance to the object by tape. This is the complete system on the real computer with the real
camera, VLM, position and guard: does it find the right thing, where does it stop, does it stop or go round at the pole, how often is the position lost? **If the drone comes too late, this is the
real-world part of the thesis.** *Cart recordings:* the same 6 cases once each, plus two half turns, recorded and replayed (half a day). Commands: stages 4a and 4b.

**Step 6. The flight program for the real drone** - written on 26 Dec (`neurodrone/scripts/fly_mission.py`), nothing for Essa to do.
One program with the modes carry, bench, hover, square, line and mission. It takes pictures and positions from the VIO's camera node, checks everything before the
take-off (GO / NO GO), and lets a person arm. A second small program owns the USB cable to the Pixhawk and lands the drone when the first one hangs. Everything goes over
this one cable: **the USB-to-serial adapter and MAVROS are no longer needed.** The final version has flown 334 times in PX4's own simulator, most of them with something broken on
purpose. Still open: its first run on the Jetson (step 3). How it is used: `jetson/README.md`, "The flight program".

### When the kit arrives (day 0)

**Step 7. Build it completely, the propellers stay in the bag** - days 1-3.
Assemble frame, motors, Pixhawk, GPS, radio; Jetson on the plate; camera at the front, level, on something soft (vibration is the known enemy of the
VIO). Everything is powered over USB at first: PX4 v1.17.0, calibration, our settings. Measure with a ruler how far the camera sits from the centre
and give it to PX4 (`--cam`), otherwise every turn on the spot looks like a sideways movement. Only then the battery, and before the Jetson's plug goes in:
measure its voltage and polarity with a multimeter.

**Step 8. Take something away, propellers OFF** - days 4-6.
The drone is tied to the table, the motors turn without propellers. Then the VIO is stopped, the camera pulled, the program killed, the cable between Jetson
and Pixhawk pulled, QGroundControl closed. Each time PX4 must go to Land by itself within a few seconds, and `Disarm` in QGroundControl must stop the motors.
Every line of the list must have worked twice. Commands and list: `jetson/README.md`, stage 5 (`fly_mission.py bench --propellers-off`).

**Step 9. Carry the finished drone through the fly zone, propellers OFF** - days 7-8.
The same walk as in step 3, now with the whole drone, on its battery, with all programs running and the VLM answering (`fly_mission.py carry`). Back on the mark less
than 0.2 m off, three times; on the spot half a turn: a few centimetres; 3 m straight ahead: the height may not change by more than 10 cm (else the camera is not level).
This is the last check that can break nothing. **Only after it do the propellers go on.**

**Step 10. First hover, propellers ON** - fly zone only, week 2-3.
Fly zone closed, nobody inside, QGroundControl open at the emergency stop, Wi-Fi off. You arm in QGroundControl; the program takes off to 0.7 m, holds 10 s, lands
(`fly_mission.py hover --alt 0.7 --seconds 10`); three times, then 1.0 m for 2 minutes, then with the VLM answering. Once the VIO is stopped on purpose at 0.7 m: it must
land by itself. Propellers off again after every session. **Decision:** the drone stays within 0.3 m of its spot with the VLM answering -> step 11; it does not -> the
optical-flow sensor. (Why 0.3 m: in the simulator the drone passed a pole safely in 60 of 60 flights when it wandered by up to 0.2 m in the hover, but not in all when it wandered by 0.4-0.8 m.)

**Step 11. Small flights** - week 3-4, at most 0.5 m/s.
One new thing at a time: a square of 1 m sides (`square`), then flying towards a foam block (`line`: the guard must stop), then around a soft pole (`line --avoid`), then
the first whole mission with the VLM's goal (`mission`). Each one first in the simulator with the same settings, then once slowly, then three times. Everything is logged on the
Jetson and filmed with a phone.

**Step 12. The lab series** - week 4-5.
3 targets x {free path, pole in the way} x {sweep, active search} x 3 = **36 flights**, or 24 with 2 each if time is short. The three flights of a case begin with the object in front of the drone, at its side and behind it: with objects in front the two searches hardly differ (found on 27 Dec in 144 simulated flights). Counted as in the simulation: target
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
says *where* the drone is. Measured in PX4 v1.17.0's own simulator (26-27 Dec, 161 flights, `neurodrone/results/sim_vio_gaps/README.md`):

| What happens | What the drone does |
|---|---|
| the VIO pauses for 0.5 s while hovering | position off by 1 cm (little sensor noise) to 4 cm (a lot, worst case 15 cm); balance unchanged; right again as soon as the VIO is back |
| ... for 1 s / 3 s | off by 2-12 cm / 8-68 cm (median); balance unchanged |
| the VIO is up to 0.4 s late, or sends only 3 positions per second | flies on, a little less steady |
| the tracking was lost meanwhile | what it moved in that time is missing **for good**: the goal is then wrong by that much |
| the VIO is gone, PX4's own settings | waits 5 s, then drifts and comes down somehow, up to 25 s later; 1 of 19 flights was still in the air after a minute, 43 m away |
| the VIO or the whole Jetson is gone, our settings | lands by itself: on the ground after 3-5 s, 0.1-1.2 m from its spot (15 of 15) |
| the flight program freezes while flying | without protection it **flies on for ever**; with the dead-man's switch on the ground after 2.8 s, 0.5 m away (3 of 3) |

**The rules that follow:**

1. The VLM only computes while the drone hovers or turns on the spot; once the goal is confirmed it is not asked again (`--vlm-when search`).
2. While it computes, a watcher looks at the VIO: fewer than 45 of the 60 positions per second, or 0.1 s without one -> the VLM's answer is cut off.
3. A pause up to about 1 s: nothing happens, the motion sensors bridge it.
4. More than 0.5 s without a position, tracking lost, or a jump of the position: stop, **throw the goal away**, search again. The place of the goal was measured in positions
   that may now be wrong.
5. After 1 s without a position, 4 s of bad ones, or the fourth loss the program lands. If nothing on the Jetson lives any more, PX4 lands by itself after about 1.5 s.
6. Hovering means "back to the spot" (0.5 m/s at most). With "zero speed" alone the drone crept on from 1.0 m to 0.5-0.7 m before a wall within 20 s. After a loss or a jump of the VIO the
   drone takes a new spot, so it does not fly after a wrong position.
7. The search turns slowly (20 degrees per second), because turning is the hardest movement for the VIO.
8. The VIO's coordinates are its own: zero, "level" and "straight ahead" are what the camera had when the VIO was started, and after a loss it may begin again. So the program compares
   heading and level with the Pixhawk's before the take-off (at most 5 and 3 degrees apart) and all the time in flight (15 and 6 degrees, else it lands), and it counts the height from
   the floor on which the drone stands. Without this the simulated drone flew off with 3 m/s after a loss, sank by 0.35 m on 3 m of way, or did not take off.
9. What has left the camera's view counts for 10 s more. The camera looks forward only, so a pole that the drone flies around leaves the picture while it is still beside the drone.
   Before this rule the simulated drone cut the corner, with strong sensor noise, and passed the pole at 0.2 m; its propellers reach 0.42 m.

What nobody on board notices is a VIO that slowly runs away without saying so (seen by others when it loses motion-sensor data): the drone then drifts
while every number looks right. Against that: the drift test in step 2, slow speed, low height, a closed fly zone, and a hand at the emergency stop. (The fence does not help here: it
uses the same wrong position.)

**What others did** (`docs/related_work/onboard_vio_and_vlm.md`): we found nobody who measured VIO and VLM together on one Jetson in flight. SINGER flies on
our board and takes its position from a small optical-flow sensor; GRaD-Nav++, also on it, does not say where its speed comes from; the others use LiDAR or motion capture.
The optical-flow sensor is our fallback, and step 2 is a result for the thesis whatever comes out.

## 4. Dates

| When | What |
|---|---|
| done on 27 Dec | step 1 |
| **7-8 Jan** (earlier if possible) | steps 2 and 3 -> decision about the optical-flow sensor |
| **until Thu 14 Jan** | step 4: last day the workstation is needed |
| 15-29 Jan | step 5 (carried missions first), writing Chapter 6 (stages 4, 6a) |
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
3. Small things: an extension lead and a board for camera and Jetson (steps 2, 3, 5), a short USB-A to USB-C cable for the Pixhawk, fixed with tape or a cable tie (it carries positions **and** commands: if it slips out, the drone lands), vibration-damping
   foam or rubber dampers for the camera, foam mats or a foam block, a LiPo bag, a multimeter (the lab has one?). The USB-to-serial adapter is **no longer needed**.
4. **Optical-flow sensor** (Holybro H-Flow, ~230 EUR): only if step 2 or 3 fails, then the same day. It gives the Pixhawk its speed over the ground without the Jetson.
5. Not needed: a remote control (QGroundControl's emergency stop over the 433 MHz radio instead; PX4's own take-off, hold and landing work on the VIO alone in the simulator). A USB gamepad on
   the laptop is a cheap extra for a hand landing.

## 6. Writing: what is left

The whole text was checked against the raw files on 26 Dec by a checker that had not written it: the main numbers were right, several explanations were not. **All 26 points are
corrected in the text** (list: `docs/TEXT_CORRECTIONS.md`); one of them still waits: your own look at the 140 answers (below).
What changed most, because the supervisor may ask:

1. The "2 of 3 answers" rule does **not** filter invented objects (same picture, same mistake): 49 % accepted against 51 % with one answer.
2. The two close passes in the simulation came from a stalled simulator, not from a missing memory of the obstacle.
3. With the targets in front of the drone the active search has no proven advantage beyond about one answer. With the object anywhere around the drone it needs half the time of the sweep, mostly because of the
   order of its views (27 Dec, Report 18.9).
4. "Same code, same request as in the benchmark" is not true (system prompt, picture size).
5. "Nobody flies on the 8 GB Orin Nano" is not true (SINGER, GRaD-Nav++, and since 18 Dec SARA-3D with the text half of our own model): the claim becomes "no VLM of this size on it that looks
   through the drone's camera, and nobody measured VIO and VLM together".

| Chapter | State | Remaining | When |
|---|---|---|---|
| Abstract | draft | rewrite at the end; German one if required | last 4 weeks |
| 1 Introduction | done but for one thing | contributions once the results are in | last 4 weeks |
| 2 Related work | done | - | - |
| 3 System design | done | hardware table as built | after step 7 |
| 4 VLM evaluation | done | - | - |
| 5 Simulation | done | - | - |
| 6 Deployment | up to stage 3 (with 2c), the failure tests and the flight program of 26 Dec | stages 4, 6a, then 5-8 as they finish | continuous |
| 7 Discussion, 8 Conclusion | drafts | answers to RQ1-3, limits, simulation against reality | last 4 weeks |

Essa has to look through the 140 answers of stage 3 (`review.csv`, column `correct`): so far only Claude has judged them.

## 7. Protocols of the remaining tests

- **Stage 4 (step 5):** `jetson/README.md`, stages 4a (carried missions) and 4b (cart). Pass: the run ends 1-2 m before the right object (tape); accepted goals within ~0.5 m of the target; the guard blocks or
  goes round at the pole and does nothing on the free paths.
- **Stage 6a (steps 2, 3):** `jetson/README.md`, stage 6a.
- **Stage 5 (steps 7, 8):** `jetson/README.md`, stage 5. QGroundControl: airframe Holybro X500 V2, calibration (accelerometer, gyro, compass, level), battery 4S. Jetson power:
  XT30 from the power board to the 5.5 x 2.5 mm barrel plug, 13-16.8 V, polarity measured first. Clocks: PX4 takes a position for as old as `EKF2_EV_DELAY` says when it arrives; the check
  "VIO's age" compares this with the true age before every flight (others flew with 554 ms without knowing).
- **Stage 6 (steps 9, 10):** `jetson/README.md`, stage 6. Before the VIO settings go in: 5 minutes of GPS standing still indoors (why the drone flies on the VIO).
- **Stage 7 (step 11):** (a) square, 1 m sides; (b) guard towards the foam block, stop distance by tape and video; (c) around a soft pole; (d) the whole mission.
- **Stage 8 (step 12):** the simulation's test list, 3 runs per case (simulation: 5).

## 8. Risks

| Risk | Early sign | What then | Decided by |
|---|---|---|---|
| VIO and VLM do not fit together | step 2 fails | 30 pictures/s; VLM only while hovering; smaller VLM; optical-flow sensor | 8 Jan |
| After a loss the VIO begins again with another heading | step 2, the test on the table | the program lands (tried in the simulator); a correction in the link to PX4, half a day | 8 Jan |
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

- 27 Dec 2026 (afternoon): **the active search is now the default of the flight program.** With the object anywhere around the drone it needs half the time of the sweep (33 s instead of 65 s, 360 simulated flights,
  Report 18.9). With the object in front only, the two hardly differ. So the carried missions (step 5) and the lab flights (step 12) begin with the object in front, at the side and behind.
  The whole list of failures was flown a second time, with the active search: 334 flights together, 328 as expected (Report 18.7). New: in one flight the motors did not stop after the landing. PX4 had
  neither a position nor a barometer (the simulated one had failed by itself) and did not notice the ground. On the real drone this needs two failures at once, and only a person can then stop the motors.
  After 12 s the program now says that the motors are still on, and that the emergency stop in QGroundControl is to be used if the drone stands on the ground.
- 27 Dec 2026 (noon): **"not found" is in the flight program, and every view of the search costs one answer again.** When every direction was in two pictures without the object, the drone says so and lands (`--looks 2`).
  Flying it on the workstation showed an older fault: PX4 turns on a little after a turn, to 5 degrees past the wanted heading, just more than the tolerance, so every view cost two VLM answers instead of one. Corrected.
  Steps 2, 3 and 5 need no tripod, no cart and no helper any more: one board, laptop over the hotspot, and the phone reads the orders aloud (Essa's camera cable is 30 cm long).
- 27 Dec 2026: **stage 2c is flown and evaluated (step 1 done)**, correction 17 is closed: Chapter 6 has a new section and the numbers in the table of the two pipelines, Chapters 0, 1, 5, 7 and 8 one
  sentence each. New: `neurodrone/scripts/compare_series.py`, `neurodrone/results/stage2c/` (Report 18.8). Seen on the way: the program has no rule for "the object is not here". In the 12 flights
  with a missing object the drone had looked everywhere after 64 s and went on turning until its time was up (180 s). A small change, not made yet: once around without a box -> land and say so.
- 26-27 Dec 2026 (night): **the flight program for the real drone is written (step 6) and the 26 corrections are in the thesis text**, after Essa's "do whatever you can". Everything goes over the
  one USB cable to the Pixhawk: no adapter, no MAVROS, one order less. New in step 3: the whole program carried by hand, without a drone, in January. "Kill button" is now called what
  QGroundControl calls it: `Disarm` on the ground, `Emergency Stop` in the air. Hovering means "back to the spot" again, with limits (section 3, rule 6). Behind it: 160 flights in PX4's own
  simulator with the unchanged program, most with something broken on purpose (Report 18.7, `neurodrone/results/sim_flight_program/`).
  **A checker who had not written the program read it before anything flies.** It found twelve points that 105 flights had not shown, because the simulated VIO was too good: after a loss the
  real one may begin again with another heading (the simulated drone then flew off with 3 m/s), it may be started tilted (the drone sinks) or on a table (it does not take off). All are corrected
  and flown again. New in step 2: 10 minutes that show what the real VIO does after a loss.
  **One of the next 129 flights came within 0.24 m of a pole** (ten times the sensor noise; the propellers reach 0.42 m): the pole had left the camera's view while it was still beside the drone. The guard
  now remembers for 10 s what has left the view (section 3, rule 9). On the way it turned out that PX4's simulator gives every flight the same sensor noise; now every flight has its own,
  and the 36 flights with strong noise behind the tables of 26 Dec were flown again (section 3 has the new numbers: PX4's own settings are less bad than they looked, ours better). With little and
  medium noise the pole was passed at 0.8 m or more in 20 of 20 flights, with ten times the noise one of 10 still came too near: the hover test in step 10 therefore decides whether the drone may fly near
  anything.
  **Chapter 2 has a more precise gap statement:** a paper of 18 Dec 2026 (SARA-3D, arXiv 2612.30970) runs the text part of our model on our Jetson on an indoor drone, but with a map made
  beforehand on a server and with motion capture. "The first with a model of this size on the Orin Nano" can no longer be said; "the first whose VLM looks through the drone's camera on this board,
  with the position from the same camera" still can (search of 26 Dec, `docs/related_work/onboard_vio_and_vlm.md`). **The paper with the most in common is SkySearcher** (Padua, arXiv 2611.34485, Nov 2026):
  our VLM, our frame, our camera, an active search; but a Jetson with twice the memory, GPS, and a person who flies the drone. The supervisor may know it: read it before you talk to him.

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
