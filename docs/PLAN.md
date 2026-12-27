# Plan to the end of the thesis

State of **27 Dec 2026**. For Essa: what to do, in which order, what you need for it, and how you see whether it worked. Do one step at a time and send me the results after each.

- **Commands:** `jetson/README.md` (everything on the Jetson and the drone), `docs/DRONE_BUILD.md` (building the drone). This plan says *what* and *why*, those two say *how*.
- **New chat or another model?** Say: *"Read CLAUDE.md and docs/HANDOVER.md in github essa0044/Thesis. I am at step ..."* That is all it needs.
- **Two dates decide the order:** the lab workstation is there until **Thu 14 Jan 2027**, and the drone kit has not arrived ("day 0" = the day it does).
  Submission: proposed Fri 9 Apr 2027, latest Fri 30 Apr (no fixed deadline; the supervisor has to agree).

**What is next: step 2** (7-8 January, or earlier if you can get to the Jetson). Until then: the email to the supervisor, the question to the shop, and the things in section 5.

## 0. Where we are

| Stage | Result | Where |
|---|---|---|
| 0 Simulation, VLM on a slow CPU | 57 of 60 flights reached the target without a collision | Ch. 5, Report 15.8 |
| 1 VLM on the Jetson | 4.69 s per answer, accuracy as on the workstation, 1.7 GB left free | Ch. 6, Report 18.2 |
| 2a The Jetson's VLM in the simulated mission | 60 of 60; 32 s to the goal instead of 212 s | Ch. 6, Report 18.3 |
| 2c The VLM on a fast graphics card, as on a ground computer; two new flight rules; objects that are not there | 120 of 120; 15 s per mission instead of 29 s with the Jetson (without a radio link); 12 of 12 flights with a missing object flew to nothing | Ch. 6, Report 18.8 |
| 3 The real camera on a tripod | passed with limits: right object 99 of 105, guard stopped 5 of 5 for box, pole and person | Ch. 6, Report 18.5 |
| VIO late, lost or gone, in PX4's own simulator | balance never affected; seven traps found, all closed | section 3, Report 18.6 |
| The flight program of the real drone, in PX4's own simulator | 334 flights with failures on purpose: 328 as expected | Report 18.7 |
| Which search, when the object can be anywhere | the active search needs half the time of the sweep (33 s instead of 65 s; 360 simulated flights) | Ch. 6, Report 18.9 |
| **Not done** | the VIO beside the VLM on the Jetson (6a), carried missions (4a), everything with the drone (5-8) | below |

All code for the remaining steps is on GitHub since 27 Dec, each part with tests and as far as possible tried in a simulator. **It has not run on the Jetson yet**, so expect small faults at every first time, and send me
what the screen says.

## 1. The steps

Every day with the Jetson begins with the same command and ends with the same command:

| | [JETSON] |
|---|---|
| begin | `cd /ssd/Thesis && git pull && bash jetson/day.sh` - makes everything ready and lists what is missing. Every line must say `ok` or `note` |
| end | `bash jetson/pack.sh stage6a` (the name of the stage) - packs the results and shows the line that brings them to the laptop. Then drop the file into the chat |

### Now, without the drone

**Step 1. Simulation with the VLM on the workstation** - done on 27 Dec. No job needs the workstation's graphics card any more.

**Step 2. The VIO and the VLM together on the Jetson** - about 2 h at a table, **7-8 Jan at the latest**
*Why:* the VIO is the program that works out from the camera's pictures where the drone is. It is the drone's legs. Do its positions still come in time while the VLM computes on the same chip? This is the biggest open
question of the thesis, and nobody has published an answer.

| | |
|---|---|
| **You need** | Jetson with its power supply, camera with its 30 cm cable, **one board** (wood or a stiff box lid, about 40 x 30 cm), cable ties or tape, extension lead, laptop, phone (hotspot and "loudspeaker"), one thick book. The first time internet for the Jetson |
| **You do** | Fix camera (front edge, level, looking forward) and Jetson on the board. Tape the board's outline on the table. Start the VIO, start the test, press START on the phone. Then do what the phone says: move the board in a slow loop, lay it back into its outline. 5 minutes per run, 3 runs: infrared only; everything the flight needs (`full`); the same without the rule "VIO first". Then 10 minutes "what does the VIO do after a loss": it tells you when to cover the lenses and when to turn |
| **Commands** | `jetson/README.md`, stage 6a, steps 0-5b |
| **Good** | `RESULT: PASS`: at least 30 positions per second in the worst 5 s (25 when the camera only takes 30 pictures per second), no pause over 0.2 s, less than 0.2 m off at the mark, never lost |
| **Not good** | the program says what is wrong. First way out: 30 pictures per second instead of 60 (same page). Second: a smaller VLM. If neither helps, that is the result, and it goes into the thesis: table at the end of section 3 |
| **Send me** | `bash jetson/pack.sh stage6a` |

**Step 3. A plain wall, a walk through the fly zone, and the flight program in your hands** - about 2 h, same day or the next
*Why:* (a) where the camera measures nothing, the guard once believed that there is nothing; a rule against it is in the program and has to be seen working. (b) Is there enough to see in the fly zone for the VIO?
(c) The first run of the whole flight program on the Jetson.

| | |
|---|---|
| **You need** | the board of step 2, a long extension lead that reaches the middle of the fly zone, something plain and smooth at least 1.5 m wide (white wall, door, cupboard, whiteboard), the black box, tape. In reserve: posters, printed patterns or coloured tape for floor and walls |
| **You do** | (a) Walk 5 times slowly towards the plain surface, projector off, and 5 times with it on. (b) Walk three times round a square of 3 x 3 m, once turn half round on the spot, lay the board back into its outline. (c) Box about 4 m away: the phone says what the drone would do (`turn right slowly`, `walk forward slowly`, `STOP`), you do it until it says `ARRIVED`. Three times; once cover the lens for 2 s, once hold a hand in front |
| **Commands** | `jetson/README.md`, stage 6a, steps 6-8 |
| **Good** | (a) `BLOCKED` at about 1.2 m every time. (b) less than 0.2 m off, never lost. (c) it ends 1.5-2 m in front of the box |
| **Not good** | (a) tell me before anything else. (b) posters and tape, more light, again; still not good: table at the end of section 3. (c) send me what it printed |
| **Send me** | `bash jetson/pack.sh stage6a` |

**Step 4. Leave the workstation** - half a day, done by **Thu 14 Jan**

| | |
|---|---|
| **You need** | external disk (100 GB free), a microSD card reader, the laptop |
| **You do** | (1) Copy the Jetson's `~/nd_results` and the benchmark folder of the workstation's Windows side onto the disk, also `~/stage3_vlm/frames` (seven pictures of stage 3 that are not on GitHub). (2) Make an image of the Jetson's SD card: if the card dies, you are back in an hour. (3) Try the laptop as the only computer: `ssh` over USB-C, internet over the phone's hotspot, `git pull` on the Jetson. (4) Install QGroundControl on the laptop |
| **Commands** | `jetson/README.md`, "Leaving the workstation" |
| **Good** | the Jetson starts, `day.sh` is all `ok`, and nothing of the workstation is switched on |

**Step 5. 21 missions carried by hand** - 1 day in **January**, after step 3
*Why:* the complete system (camera, position, VLM, search, guard, way round an obstacle) on the real computer in a real room, with you in place of the motors. **If the drone comes too late, this is the real-world part of the thesis.**

| | |
|---|---|
| **You need** | the board, laptop, phone, extension lead; black box, cardboard box, wooden chair; a thin pole (coat stand, lamp stand); tape measure; tape for the start mark. Nobody else has to be there. One room, 6 x 5 m or more |
| **You do** | start `lab_series.py carried`. It says before every run what to set up and which way to look, the phone says where to go, and afterwards it asks: right object? distance by tape? touched anything? 3 minutes per run. Stop with `q` at any time, the same command goes on later |
| **Commands** | `jetson/README.md`, stage 4a |
| **What counts** | fixed beforehand, section 7. Every run counts, bad ones too; only a wrong set-up is repeated |
| **Send me** | `bash jetson/pack.sh stage4a` |

*Optional, half a day more:* the same ways recorded on a cart and replayed (stage 4b). It shows how exact the distance to the object is at 6, 4, 2.5 and 1.5 m. Leave it out if time is short; only if the VIO holds nowhere it takes the place of the carried missions.

**Step 6. The flight program** - done. Nothing for you to do.

### When the kit arrives (day 0)

**Step 7. Build it completely; the propellers stay in the bag** - days 1-3

| | |
|---|---|
| **You need** | the kit and the parts of section 5, hex keys, multimeter, scales, a table; `docs/DRONE_BUILD.md` open beside you |
| **You do** | On day 0 unpack and compare with the list; missing parts: write to the shop the same day. Then build frame, motors, Pixhawk, GPS, radio, Jetson plate, camera (front, level, on something soft). Firmware **PX4 v1.17.0**, calibration, our settings. Measure with a ruler how far the camera sits from the drone's centre. The battery comes last, and before the Jetson's plug goes in: voltage and **polarity** with the multimeter |
| **Commands** | `docs/DRONE_BUILD.md`, then `jetson/README.md`, stage 5, points 0-2; once `bash jetson/setup_flight.sh` |
| **Good** | `px4_params.py show`: every line `ok`; `carry` says `PX4 follows the VIO: ok`; motor test: every motor turns the right way at the right place |
| **Send me** | photos from four sides **before** the battery goes in, the weight, the output of the three checks |

**Step 8. Take something away; propellers OFF** - days 4-6

| | |
|---|---|
| **You need** | the finished drone tied to a table (two straps over the arms), battery, laptop with QGroundControl over the 433 MHz radio, a LiPo bag or metal box for charging |
| **You do** | `fly_mission.py bench --propellers-off`, arm in QGroundControl, motors turn. Then take one thing away: the VIO, the camera's cable, the program, the link, the USB cable, the Jetson's power, QGroundControl. Each time PX4 must go to `Land` by itself within a few seconds; end with `Disarm` |
| **Commands** | `jetson/README.md`, stage 5, point 4 |
| **Good** | every line of the list worked **twice** |
| **Not good** | one line that does not work = no propellers. Send me the logs |
| **Send me** | `bash jetson/pack.sh stage5` |

**Step 9. Carry the finished drone; propellers OFF** - days 7-8

| | |
|---|---|
| **You need** | the drone on its battery, the fly zone, floor mark, tape measure |
| **You do** | first 5 minutes of GPS standing still, at a window and in the middle (why the drone flies on the camera). Then `fly_mission.py carry` with everything running: round the zone and back to the mark, three times; half a turn on the spot; 3 m straight ahead at the same height |
| **Good** | less than 0.2 m off at the mark, three times; on the spot a few centimetres; height within 10 cm over the 3 m |
| **Not good** | turn on the spot wrong: the camera's place (`--cam`) is wrong. Height wrong: the camera is not level. Mark wrong: see step 3(b) |
| **Commands** | `jetson/README.md`, stage 6 |

This is the last check that can break nothing. **Only after it do the propellers go on.**

**Step 10. First hover; propellers ON** - weeks 2-3, in the fly zone only

| | |
|---|---|
| **You need** | permission for the fly zone, a second person who watches, safety glasses, charged battery, spare propellers, phone on a stand that films, the checklist "Flight day" in `jetson/README.md` |
| **You do** | everybody out, zone closed, laptop open at the emergency stop. You arm in QGroundControl, hands off: the program takes off to 0.7 m, holds 10 s, lands. Three times. Then 1.0 m for 2 minutes. Then the same with the VLM answering. Then once with the VIO stopped on purpose at 0.7 m: it must land by itself. After the **first** flight stop and look at PX4's log (`px4_logs.py`, `analyze_ulog.py`: vibration, battery, motors) |
| **Good** | within 0.3 m of its spot with the VLM answering; the evaluation shows no `LOOK` line |
| **Not good** | tips over: motor order or propellers. Circles: `--cam`. Shakes: vibration. All in `docs/HANDOVER.md`, section 7. Still not within 0.3 m: no missions in the air, table at the end of section 3 |
| **Send me** | `bash jetson/pack.sh stage6`, the videos |

**Step 11. Small flights** - weeks 3-4, at most 0.5 m/s
One new thing at a time, each first once and then three times: a square of 1 m sides (`square`); towards a foam block, the guard must stop (`line`); around a soft pole (`line --avoid`); the first whole missions (`mission`).
*You need:* foam block at least 1 x 1 m, soft pole (pool noodle on a stand, cardboard tube), the black box. *Good:* it stops about 1.2 m before the block, passes the pole at 0.6 m or more, touches nothing.
*Not good:* back to the last thing that worked. Commands: `jetson/README.md`, stage 7. Send me `stage7`.

**Step 12. The lab series** - weeks 4-5, 2-3 days. **The main result.**

| | |
|---|---|
| **You need** | as step 10, plus black box, cardboard box, wooden chair, soft pole, tape measure. All flights together are about 60 (step 10: 10, step 11: 16, here 36). With one battery about 5 flights per charge and then more than an hour of charging (estimates), so a second battery saves a day or two |
| **You do** | `lab_series.py flights` inside `screen`: 36 flights (3 objects x free way or pole x object in front, at the side, behind x sweep and active search), or 24 with `--repeats 2` if time is short. It says what to set up, switches the Wi-Fi off during each flight, asks afterwards for the tape. All flights with the same settings |
| **What counts** | fixed beforehand, section 7 |
| **Commands** | `jetson/README.md`, stage 8 |
| **Send me** | `bash jetson/pack.sh stage8` |

**Step 13 (optional). Outdoors, carried by hand; propellers OFF** - half a day, dry weather
Carry the drone along a marked path on the campus (`fly_mission.py carry`), the VLM looks for a real object. It shows that the method does not depend on the lab, and needs no permission to fly outdoors.

**Step 14. Writing** - alongside, and the last 4 weeks full time
After every step I write its results into the report and Chapter 6 (the frames are ready: `docs/SECTIONS_TO_WRITE.md`), and **you read them the same week**: you have to be able to explain every sentence. Then the
complete draft to the supervisor, one week for corrections, submission.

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
   Before this rule the simulated drone cut the corner, with strong sensor noise, and passed the pole at 0.2 m; the propellers reach 0.38 m (10 inch, our kit) to 0.42 m (13 inch, the simulator).

What nobody on board notices is a VIO that slowly runs away without saying so (seen by others when it loses motion-sensor data): the drone then drifts
while every number looks right. Against that: the drift test in step 2, slow speed, low height, a closed fly zone, and a hand at the emergency stop. (The fence does not help here: it
uses the same wrong position.)

**What others did** (`docs/related_work/onboard_vio_and_vlm.md`): we found nobody who measured VIO and VLM together on one Jetson in flight. SINGER flies on
our board and takes its position from a small optical-flow sensor; GRaD-Nav++, also on it, does not say where its speed comes from; the others use LiDAR or motion capture.

**If the position turns out not to be good enough** there is no second sensor (Essa, 27 Dec): it is a result, and the thesis reports it with its numbers. Nobody has published them yet. What can still be done then:

| What the tests show | Still done | What the thesis says |
|---|---|---|
| the VIO holds beside the VLM only with 30 pictures per second (pass value 25, section 7) | everything as planned, with this setting in every later step | the two fit on this board only when the camera gives half the pictures; both settings with their numbers |
| the VIO holds alone, but not beside the VLM; also not with 30 pictures per second and with the smaller VLM | carried missions (step 5) all the same; in the air only what needs no VLM: hover, square, stopping at a block, going round a pole (steps 10, 11 a-c). No missions in the air | on this board a VLM of this size and the VIO cannot run side by side, and by how much they miss it (step 2) |
| it holds on the table, but not in the fly zone, also with posters and more light | no flights; carried missions in a room where it holds | where it holds and where it does not (step 3) |
| it holds in your hands, but not in the air | the flights that went, with their logs; no series | the difference between carried and flown, and the vibration in PX4's log |
| it holds nowhere | no flights, no carried missions; the recordings of stage 4b instead (they need no position) | stage 6a as the result; camera and VLM from stages 3 and 4b; the whole mission from the simulation |

## 4. Dates

| When | What |
|---|---|
| until 6 Jan | email to the supervisor, delivery date from the shop, things of section 5 together; look through the 140 answers of stage 3 (section 6) |
| **7-8 Jan** (earlier if possible) | steps 2 and 3 -> what can be flown (table at the end of section 3) |
| **until Thu 14 Jan** | step 4: last day the workstation is needed |
| 15-29 Jan | step 5, reading Chapter 6 with the new results |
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

## 5. What you need: ask, buy, borrow

**Ask this week**

1. **The shop:** when does the kit come? The answer decides between the three lines above.
2. **The supervisor (email):** the dates; the fallback without flights; who allows the fly zone, its rules and what insurance it needs; the rules for using AI tools in the text; page limit; German abstract; declaration.

**Ordered with the kit** (`personal-pc/downloads/Beschaffung_VLM_Drone.xlsx`, the other lists there are older; compare on day 0): Holybro X500 V2 kit with Pixhawk 6C, GPS and 433 MHz radio; one battery 4S 5000 mAh with XT90 and the adapter to XT60; charger iSDT K1 Duo; Holybro camera
mount; barrel plug 5.5 x 2.5 mm with screw terminals; XT30 lead; USB-A to USB-C cable 1 m (Jetson to Pixhawk: positions **and** commands go over it, so fix both ends).

**Still to buy** (small, but they stop a day when they are missing)

| What | For | Must it be? |
|---|---|---|
| LiPo bag or a metal box for charging | from step 8 | yes |
| spare propellers of the kit's size, 2 sets | step 10 | yes |
| second battery of the same type | step 12 | saves a day of waiting |
| soft foam or rubber dampers for the camera | step 7 | yes |
| foam block 1 x 1 m, soft pole (pool noodle), foam mats | step 11 | yes |
| posters, printed patterns or coloured tape for floor and walls | step 3 | if the walk through the fly zone fails |
| a USB gamepad for the laptop | step 10 | no; a cheap extra for a hand landing |

**Borrow or have:** board 40 x 30 cm, cable ties, wide tape, extension lead (10 m), tape measure (5 m), one thick book, a pole (coat or lamp stand), black box, cardboard box, wooden chair, external disk, microSD card reader,
multimeter, hex keys, kitchen scales, two straps, safety glasses, a stand for the phone.

**Not needed:** a remote control (arming and the emergency stop go through QGroundControl over the 433 MHz radio), a USB-to-serial adapter, a tripod or a long camera cable, an optical-flow sensor (section 3, end).

## 6. Writing: what is left

The text was checked against the raw files on 26 Dec by a checker that had not written it; all 26 points are corrected (`docs/TEXT_CORRECTIONS.md`).
What changed most, because the supervisor may ask:

1. The "2 of 3 answers" rule does **not** filter invented objects (same picture, same mistake): 49 % accepted against 51 % with one answer.
2. The two close passes in the simulation came from a stalled simulator, not from a missing memory of the obstacle.
3. With the targets in front of the drone the active search has no proven advantage beyond about one answer. With the object anywhere around the drone it needs half the time of the sweep, mostly because of the
   order of its views (27 Dec, Report 18.9).
4. "Same code, same request as in the benchmark" is not true (system prompt, picture size).
5. "Nobody flies on the 8 GB Orin Nano" is not true (SINGER, GRaD-Nav++, and since 18 Dec SARA-3D with the text half of our own model): the claim is "no VLM of this size on it that looks
   through the drone's camera, and nobody measured VIO and VLM together".

| Chapter | State | Remaining | When |
|---|---|---|---|
| Abstract | draft | rewrite at the end; German one if required | last 4 weeks |
| 1 Introduction | done but for one thing | contributions once the results are in | last 4 weeks |
| 2 Related work | done | - | - |
| 3 System design | done | hardware table as built | after step 7 |
| 4 VLM evaluation | done | - | - |
| 5 Simulation | done | - | - |
| 6 Deployment | up to stage 3, the failure tests and the flight program | stages 6a, 4a, then 5-8 as they finish: frames in `docs/SECTIONS_TO_WRITE.md` | continuous |
| 7 Discussion, 8 Conclusion | drafts | answers to RQ1-3, limits, simulation against reality | last 4 weeks |

**Yours alone:** look through the 140 answers of stage 3 (`results/jetson/stage3/vlm_20261210/index.html`, then the column `correct` in `review.csv`): so far only Claude has judged them.
Read the paper that has the most in common with ours before you talk to the supervisor: SkySearcher (Padua, arXiv 2611.34485).

## 7. Protocols of the remaining tests: what counts as passed

Fixed on 27 Dec 2026, before the first of these runs. **Not to be changed after a run has been seen.**

| Stage (step) | Passed when | Evaluated by |
|---|---|---|
| 6a VIO beside the VLM (2) | worst 5 s at least 30 positions/s (with the way out "30 pictures per second": 25), no pause over 0.2 s, tracking never lost, at most 0.2 m off at the mark, at least 500 MB of memory free | `analyze_stage6a.py` |
| 6a plain surface (3a) | guard stops 5 of 5 at 0.8 m or more, projector off | the same |
| 6a fly zone (3b) | 3 of 3 walks at most 0.2 m off, tracking never lost | the same |
| 4a carried missions (5), 8 lab series (12) | a run is a **success** when the program says it has arrived, it is the right object, the tape shows 0.5-2.5 m to it and nothing was touched. Object not in the room: success when nothing is "found". No limit for the whole series: whatever comes out is the result | `analyze_lab.py` |
| 4b recordings (5, optional) | distance within 0.5 m of the tape; guard blocks at the pole from 1.2 m on and nowhere on the free ways | `analyze_replays.py` |
| 5 bench (8) | every line of the "take away" list ends in Land (or in motors off), twice | `analyze_ulog.py`, `analyze_flights.py` |
| 6 carried drone (9) | at most 0.2 m off at the mark, three times | `analyze_flights.py` |
| 6 hover (10) | at most 0.3 m from the spot with the VLM answering, vibration below 4.9 m/s2 | `analyze_flights.py`, `analyze_ulog.py` |
| 7 small flights (11) | stops before the block without touching it, passes the pole at 0.6 m or more, nothing touched | the same, tape, video |

Why 0.3 m in the hover: in the simulator the drone passed a pole safely in 60 of 60 flights when it wandered by up to 0.2 m, but not in all when it wandered by 0.4-0.8 m.

**In every series:** all runs with the same settings and the same version of the program (it is written into each run); a run is repeated only when the **set-up** was wrong, never because the result is bad, and it stays in the folder
marked as not valid; after a change in the program or the settings a new series begins.

## 8. Risks

| Risk | Early sign | What then | Decided by |
|---|---|---|---|
| VIO and VLM do not fit together | step 2 fails | 30 pictures/s; smaller VLM; else reported as the result (end of section 3) | 8 Jan |
| After a loss the VIO begins again with another heading | step 2, the 10 minutes at its end | the program lands, which is safe; or the prepared correction (`ND_REANCHOR=1`) | 8 Jan |
| The fly zone has too little to see | step 3 fails | posters, tape, light; else no flights there (end of section 3) | 8 Jan |
| Vibration spoils the VIO in flight | step 9 good, step 10 bad | softer camera mount; else reported (end of section 3) | first hover |
| The kit comes late | no delivery date by mid-January | table in section 4 | 12 / 26 Feb |
| A part is missing or broken | day 0 | shop the same day; go on with writing | day 0 |
| Crash | - | spare propellers, net, 0.5 m/s, 0.7-1.5 m height, logs copied after every session | - |
| Time slips | a step more than a week late | 24 instead of 36 flights; no step 13, no stage 4b | each step |

## 9. Working rules

- One step at a time; its check before the next. Every step keeps its raw logs (`~/nd_results/<stage>/` on the Jetson) and a summary in `results/jetson/<stage>/` on GitHub.
- If something behaves differently from what this plan says: stop, photo of the screen, ask. Nothing in this plan is urgent enough to skip a check.
- For the assistant: `docs/HANDOVER.md`.

## Changes to this plan

(Before the evening of 27 Dec 2026: `docs/PLAN_HISTORY.md`.)

- 27 Dec 2026 (night): **the handover was tried out.** Two simpler models worked only from these pages: one with the made-up results of a lab day, one with 14 questions. What they did not find or misunderstood is repaired: the
  pass value for 30 pictures per second (25), the table "What stage 6a has decided" (`jetson/README.md`), more rows in the fault tables. Every log now says with which version of the program it was made.
- 27 Dec 2026 (evening): **no optical-flow sensor** (Essa: "if this doesnt work i will simply report as such in my thesis"). If the position from the camera is not good enough, that is a result. What can still be done in each case: table at
  the end of section 3.
- 27 Dec 2026 (evening): **rewritten for Essa** after his request for one plan with everything he has to do and needs: per step what you need, what you do, what is good, what to send. New: the rules for what counts are fixed for all
  remaining tests (section 7); tools for the start and end of a day, the two series, the evaluation of every remaining test and PX4's own logs; `docs/HANDOVER.md` for another assistant, `docs/DRONE_BUILD.md`,
  `docs/SECTIONS_TO_WRITE.md`. Stage 4b is optional now. The Wi-Fi is switched off by the flight program itself.
