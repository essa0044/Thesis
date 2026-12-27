# The flight program of the real drone, flown in PX4's own simulator with failures on purpose (27 Dec 2026)

334 flights of `scripts/fly_mission.py`, the final version, in PX4 v1.17.0's own simulator (SIH; no Gazebo, no graphics card). The program, its link to PX4 and MAVSDK run unchanged, as they will on the Jetson. It flew through the whole list of 167 cases twice: with the sweep (this folder, commit f487502, 165 as expected) and with the active search (`active_search/`, commit 2e966c5, 163 as expected). **328 of 334 flights went as expected.** Five of the others met a pole with strong sensor noise; in the sixth the motors did not stop after the landing.

**How it was flown.** `scripts/sih_world.py` plays the world: the VIO (true pose of the camera + 5 mm noise, 60 per second, 60 ms late), drawn colour and depth pictures, and a stand-in for the VLM that finds the red box by its colour and answers after 4.7 s. The VLM's own mistakes are therefore not part of this test. The link talks to PX4 over a serial line that PX4 takes for USB. The "person" at the ground station has a link as slow as the telemetry radio (1,200 bytes per second). PX4 has the settings of `scripts/px4_params.py`, a GPS without a fix (four flights with one) and no compass. Speed 0.5 m/s, height 1.2 m in the missions. Both series were flown on the lab workstation on 27 December, 11:58-13:26 (10 flights at a time, the second partly beside another series, processor only). Guard, landing and the rules after a loss are the same code in both. **The worlds.** Free: a red box 5 m ahead and 1.8 m to the left. Pole: a pole of 16 cm, 2.7 m ahead on the straight way to the box. Behind: the box behind the drone's right shoulder. Wall: a wall 3.5 m ahead. Nothing there: a blue and a green box, but no red one.

**How it was judged.** By rules fixed before the flights, from the simulator's true positions and not from what the program believes. A mission must land 1-2 m from the target's surface, and the centre of the drone must never be closer than 0.45 m to anything (the propellers reach 0.42 m if they are 13-inch ones, as in the Gazebo model; the real kit's 10-inch ones reach 0.38 m). After a loss of the position or of the program the drone must be on the ground within 9 s and 2 m. With nothing there the program must say "not found" and land without touching anything. **Noise of the motion sensors.** Weak = 0.1 of the simulator's own, medium = 0.3 of it, strong = the simulator's own. Weak where nothing else is said. Every flight of both series has its own noise.

![Result](fig_flight_program.png)

*The real drone's flight program in PX4's own simulator. When the position, the program, the link or the computer failed for good, the drone was on the ground within 5 s, and without the radio after 15 s. With strong sensor noise it did not always keep its distance from a pole. (a) Nearest distance between the drone's centre and the pole's surface, 20 flights per column for the final program, 10 for the version before the last correction. (b) The visual position is silent for 0.8 s and begins again at zero after the drone has turned: distance from the place of the loss, before the independent check (2 flights) and with the final program (6 flights), each up to the landing. (c, d) Time until the drone was on the ground and its distance then, one mark per flight; failures while flying or searching at 1.2 m. PX4 v1.17.0's own simulator, simulated VIO and VLM.*

## All cases

Seconds and metres: median (largest), counted from the moment of the failure. "-": the number means nothing here, for example because the mission went on and landed at the target. "Landed ... m from the target" is measured to the target's surface.

| Case | As expected | On the ground after (s) | Metres away then | Remark |
|---|---|---|---|---|
| **Nothing fails** | | | | |
| hover at 1 m for 20 s | 6 of 6 | - | - | at most 0.08 m off its place |
| hover at 1 m for 2 min | 2 of 2 | - | - | 127.3 s in the air |
| hover at 0.7 m for 10 s | 4 of 4 | - | - | |
| two hovers, PX4 not restarted | 4 of 4 | - | - | |
| hover while the VLM answers | 4 of 4 | - | - | 4 answers in each flight |
| square of 1 m | 4 of 4 | - | - | |
| line towards a wall | 4 of 4 | - | - | nearest to the wall 1.10 m |
| line around a pole | 4 of 4 | - | - | nearest to the pole 0.83 m |
| mission, free way | 6 of 6 | - | - | landed 1.63 (1.66) m from the target |
| mission, target behind the drone | 6 of 6 | - | - | landed 1.65 (1.67) m from the target |
| mission, pole in the way | 20 of 20 | - | - | landed 1.61 (1.71) m from the target |
| **The object is not there** | | | | |
| nothing fails | 10 of 10 | - | - | "not found" after 12 answers and 137.6-139.2 s in the air (sweep); 11 answers and 100.8-101.0 s in the air (active search) |
| VIO silent for 0.8 s in the search, movement lost | 4 of 4 | - | - | "not found" after 12 answers and 141.1-141.4 s in the air (sweep); 11 answers and 104.1-104.5 s in the air (active search) |
| **The VIO is disturbed and comes back** | | | | |
| silent for 0.4 s, flight to the goal | 4 of 4 | - | - | landed 1.63 (1.63) m from the target |
| silent for 0.8 s, flight to the goal | 4 of 4 | - | - | landed 1.64 (1.67) m from the target |
| silent for 0.8 s, still on the ground | 2 of 2 | - | - | stayed on the ground |
| silent for 0.8 s, movement lost, flight to the goal | 4 of 4 | - | - | landed 1.66 (1.69) m from the target |
| jumps by 1 m, flight to the goal | 4 of 4 | - | - | landed 1.64 (1.66) m from the target |
| jumps by 1 m, search | 2 of 2 | - | - | landed 1.61 (1.65) m from the target |
| jumps 0.5 m up, flight to the goal | 2 of 2 | - | - | landed 1.63 (1.64) m from the target |
| jumps 0.5 m up, search | 4 of 4 | - | - | landed 1.62 (1.63) m from the target |
| tracking lost for 1.5 s, flight to the goal | 4 of 4 | - | - | landed 1.62 (1.64) m from the target |
| **The VIO's own coordinates** | | | | |
| started on a table 0.75 m high, hover | 4 of 4 | - | - | 0.70-0.71 m high (asked for 0.7) |
| started on a table, mission | 2 of 2 | - | - | 1.18-1.19 m high (asked for 1.2); landed 1.62 (1.63) m from the target |
| started tilted by 8 deg | 4 of 4 | - | - | refused before the take-off (NO GO) |
| GPS with a fix, fence at 3 m, hover | 4 of 4 | - | - | |
| silent for 0.8 s in the first turn, turn and way lost | 4 of 4 | - | - | landed 1.64 (1.64) m from the target |
| begins again at zero, search, turned by more than 80 deg | 6 of 6 | 3.5 (3.6) | 0.07 (0.10) | headings 91-95 deg apart: lands |
| begins again at zero, flight to the goal | 2 of 2 | 3.6 (3.6) | 0.50 (0.52) | headings 20-22 deg apart: lands |
| **On the way up, about 0.6 m high** | | | | |
| VIO silent for 0.4 s | 2 of 2 | - | - | landed 1.63 (1.64) m from the target |
| VIO silent for 0.8 s | 4 of 4 | 2.2 (2.3) | 0.02 (0.03) | lands |
| VIO jumps by 1 m | 4 of 4 | 1.5 (1.6) | 0.30 (0.33) | lands |
| VIO gone | 4 of 4 | 2.4 (2.5) | 0.03 (0.05) | |
| flight program killed | 4 of 4 | 2.3 (2.3) | 0.03 (0.03) | |
| Jetson dead | 4 of 4 | 3.0 (3.1) | 0.03 (0.07) | |
| **The VIO is gone for good** | | | | |
| flight to the goal | 6 of 6 | 3.5 (3.5) | 0.50 (0.56) | |
| search | 4 of 4 | 3.4 (3.4) | 0.05 (0.09) | |
| landing | **3 of 4** | 1.8 (1.8) | 0.06 (0.06) | it was landing already; in one flight the motors did not stop, see below |
| still on the ground | 4 of 4 | - | - | stayed on the ground |
| VIO and pictures gone, flight to the goal | 4 of 4 | 3.5 (3.5) | 0.48 (0.53) | |
| **Depth pictures, flight to the goal** | | | | |
| no more pictures | 4 of 4 | 34.3 (35.4) | 0.16 (0.21) | in all twelve flights: stops at once and stands until the time limit |
| the same picture again and again | 4 of 4 | 34.3 (35.4) | 0.49 (0.52) | as above |
| empty pictures | 4 of 4 | 34.4 (35.3) | 0.07 (0.09) | as above |
| **Program, cable, Jetson** | | | | |
| flight program killed, flight to the goal | 6 of 6 | 2.8 (2.8) | 0.48 (0.50) | |
| flight program killed, search | 2 of 2 | 2.7 (2.8) | 0.03 (0.03) | |
| flight program killed, still on the ground | 2 of 2 | - | - | stayed on the ground |
| flight program hangs, flight to the goal | 6 of 6 | 2.8 (2.9) | 0.48 (0.51) | |
| link killed, flight to the goal | 4 of 4 | 3.5 (3.6) | 0.77 (0.89) | |
| USB cable pulled, flight to the goal | 4 of 4 | 3.5 (3.5) | 0.80 (0.82) | |
| Jetson dead, flight to the goal | 6 of 6 | 3.5 (3.5) | 0.82 (0.91) | |
| VLM never answers, search | 2 of 2 | 45.8 (45.8) | 0.02 (0.03) | ended by the same time limit |
| **The person, his radio and the fence** | | | | |
| Hold, then Land, flight to the goal | 4 of 4 | 8.3 (8.4) | 0.29 (0.31) | the program hands over |
| Ctrl+C, flight to the goal | 2 of 2 | 2.3 (2.4) | 0.31 (0.31) | |
| emergency stop, flight to the goal | 4 of 4 | 0.6 (0.6) | 0.17 (0.17) | motors off in the air |
| radio gone, search | 4 of 4 | 14.6 (14.8) | 0.07 (0.09) | |
| line, PX4's fence at 2 m | 4 of 4 | - | - | PX4 lands by itself |
| **On the bench, motors without propellers** | | | | |
| nothing fails | 2 of 2 | - | - | |
| VIO gone; program killed; program hangs; link killed; Jetson dead; cable pulled | 12 of 12 | - | - | two tries each; PX4 in Land after 1.1 s |
| radio gone | 2 of 2 | - | - | PX4 in Land after 12.3-12.4 s |
| **More sensor noise** | | | | |
| medium: hover at 1 m for 20 s | 6 of 6 | - | - | at most 0.23 m off its place |
| medium: mission, pole in the way | 20 of 20 | - | - | landed 1.60 (1.75) m from the target |
| strong: hover at 1 m for 20 s | 6 of 6 | - | - | at most 0.77 m off its place |
| strong: hover at 0.7 m for 10 s | 4 of 4 | - | - | |
| strong: mission, free way | 6 of 6 | - | - | landed 1.77 (1.98) m from the target |
| strong: mission, pole in the way | **15 of 20** | - | - | landed 1.70 (2.14) m from the target; see below |
| strong: VIO silent for 0.8 s, movement lost | 4 of 4 | - | - | landed 1.51 (1.61) m from the target |
| strong: VIO gone, flight to the goal | 6 of 6 | 3.4 (4.7) | 0.55 (1.35) | |
| strong: flight program killed, flight to the goal | 6 of 6 | 3.0 (3.1) | 0.58 (0.79) | |

Something was gone for good in the air, or the VIO began again with other coordinates: 78 flights, on the ground after 1.8-4.7 s (median 3.3), 0.47 m away in the median and 1.35 m at most.

| Sensor noise | Hovers | Off its place, root mean square / farthest (m) | Flights around the pole | Nearest to the pole, median / smallest (m) | Nearer than the propellers reach |
|---|---|---|---|---|---|
| weak | 6 | 0.03 / 0.08 | 20 | 0.85 / 0.78 | 0 |
| medium | 6 | 0.08 / 0.23 | 20 | 0.87 / 0.75 | 0 |
| strong | 6 | 0.27 / 0.77 | 20 | 0.79 / 0.26 | 2 |

**Not as expected (6 of 334).** Five with the pole and strong noise:

- Sweep, flight 6, and active search, flight 3: passed the pole at 0.26 m. The propellers reach 0.42 m, so a real drone would have touched it.
- Sweep, flight 9: broke both rules. It landed 2.14 m from the target and came within 0.40 m of the pole (0.43 m while the program steered).
- Active search, flights 8 and 10: landed 0.94 m and 0.79 m from the target (allowed 1-2 m).

One with the VIO gone during the landing (active search): the motors did not stop, see "The motors that did not stop".

## The search

**What was wrong.** After the order to stop turning, PX4 turns the drone on by 6-9 degrees, so that it ends 3-6 degrees past the wanted heading (median 5, measured in 234 views). The program allowed 3 degrees. So it took the first answer of every new view for one from an old view, threw it away and waited for a second one. Every view cost two answers.

**How it was found.** On 27 December the new "not found" rule was flown for the first time. 4 of 5 flights ran into the 180 s limit, with 22-24 answers for 12 views.

**What was changed.** The program now waits 0.5 s after a turn and allows 10 degrees while it looks. In the logs of the version before, the heading was corrected 76 times while the VLM was looking, in 144 views (120 missions). Now it is 2 times in 228 views (127 missions), both after the VIO had lost a turn.

| Case (weak noise, sweep) | Before: answers / in the air | Now: answers / in the air |
|---|---|---|
| target behind the drone's right shoulder (3 flights each) | 12-14 / 104-114 s | 7 / 82.5-82.6 s |
| target ahead, free way (3 flights each) | 2 / 28.9 s | 2 / 29.5 s |
| VIO silent in the first turn, target behind (2 flights each) | 17-19 / 122-131 s | 6 / 69 s |

In the Gazebo series the fault did not occur (2 corrections in 693 views of the seven series checked), because the simulated drone there stops turning more exactly.

**The object is not there.** In 14 of 14 flights the drone looked in every direction, said "looked in every direction, the red box is not here" and landed. With the sweep this took 12 answers and 138-141 s in the air, with the active search 11 answers and 101-105 s. The stand-in for the VLM never errs, so this tests the rule and not the VLM.

**Which search is faster** when the object can be anywhere around the drone: `../search_directions/` (360 flights). The active search needs half the time of the sweep and is now the default of `fly_mission.py`.

## The motors that did not stop

**What happened.** In one flight with the active search the VIO was taken away 0.5 s after the order to land. The drone was on the ground after 1.8 s, but the motors were still on when the test ended more than three minutes later. The program had said again and again that it is still not on the ground.

**Why.** PX4's own log of a repeat shows it (`gone_while_landing/px4_log_of_flight_35.csv`). PX4's simulated barometer had stopped sending data by itself, long before, and the simulated battery at the same moment. This is a fault of the simulator on the lab workstation: 20 of the 789 flights kept from there (2.5 %), never in the 339 flights on the other computer. Without VIO and barometer PX4 has no height. After 2 s it lowers the drone blindly, by thrust alone (96 % of the thrust for hovering). Its land detector waits for a commanded speed downwards and never reports the ground. So the motors go on.

**Flown 80 more times** (VIO gone during the landing, `gone_while_landing/`). With the barometer the motors stopped in 76 of 76 flights, 3.8 s after the touch-down in the median and 4.6 s at most. With the barometer dead they stopped in 0 of 4.

**On the real drone** this needs two failures at once. Only a person can then stop the motors, with the emergency stop in QGroundControl. PX4 refuses a normal disarm because it believes it flies.

**What was changed.** The flight program now says after 12 s "the motors are still on, ... If the drone stands on the ground, or if something is wrong: EMERGENCY STOP in QGroundControl". The manual says so too. The barometer must stay on as a second source of height.

## A VIO that begins again, laid onto its old coordinates

**What it is.** NVIDIA promises nothing about the coordinates after a loss of the tracking. If the VIO then begins again at zero, the headings of PX4 and the VIO do not fit any more, and the program lands: safe, but the mission is over. For this case `neurodrone/bridge.py` can lay the new coordinates onto the old ones (`Anchor`). It takes the last pose before the loss, lets speed and turn go on for 0.7 s, and puts the first pose after the loss there. The goal is thrown away in any case and measured again. It is off unless the VIO is started with `ND_REANCHOR=1`, because nobody knows yet whether the real VIO needs it (`scripts/vio_frame_test.py` finds out).

**Flown** on 27 December (24 flights, `reanchor/`, weak sensor noise, active search). The VIO was silent for 0.8 s and then began again at zero.

| | With `ND_REANCHOR=1` | Without |
|---|---|---|
| begins again during the search, turned by more than 80 deg | 4 of 4 arrived | 6 of 6 landed at the place of the loss (table above) |
| during the flight to the goal, box ahead | 4 of 4 arrived | 2 of 2 landed there |
| during the flight to the goal, box 90 deg to the right | 4 of 4 arrived | 2 of 2 landed there |
| nothing fails; VIO goes on where it was after a loss | 8 of 8 arrived | |

The 12 flights that went on landed 1.61 to 1.74 m from the target. After the loss PX4's place was wrong by 0.05 m in the median (at most 0.10 m) and its heading by 1.0 deg (at most 4.8 deg). A first version that did not carry the turn on left the heading 15 deg wrong after a loss in the middle of a turn, and the drone landed after all.

**Limits.** A loss of 0.8 s. The longer it lasts, the less the last speed tells about the way in between. A drone that hits something during the loss is not covered.

## Comparison flights

- **`before_the_search_fix/`** (160 flights, commit 7c1d15e). The series of the version before: 156 of 160 as expected, the other four with the pole and strong noise. The guard and the rules after a loss are the same as now, so its failures count as repeats. Together with the final series these are 117 flights with something gone for good or a VIO that began again with other coordinates: on the ground after at most 4.7 s, at most 1.44 m away. The search needed two answers per view.
- **`before_the_check/`** (10 flights, commit 80a38cf). A second instance of the AI assistant (Claude), which had not written the program, checked it and found three dangers that 105 flights had not shown, because the simulated VIO had been too good. With a VIO that misbehaves, the old program flew off in 2 of 2 flights when the VIO began again with another heading (on the ground after 14.3 and 20.4 s, 4.9 and 3.8 m away, up to 3.2 m/s). It broke off the take-off in 2 of 2 when the VIO was started on a table. It sank from 1.1 m to 0.7 m in 2 of 2 when the VIO was started tilted. The other four flights (GPS with a fix, turn lost) went well.
- **`before_the_memory/`** (20 flights around the pole, commit 764cfe0, each with its own noise). Medium noise: nearest 0.76-0.94 m, 0 of 10 nearer than the propellers reach. Strong noise: 0.22-1.74 m, 2 of 10. With the memory 3 of 30 flights with strong noise were nearer than the propellers reach (the final series and the one before it), without it 2 of 10. This is no clear difference, and with strong noise neither version keeps its distance from the pole.
- **`old_rules/`** (6 flights, the final program with old rules switched on). Wall, standing still with "zero speed": stood at 0.96-1.02 m after 2 s and crept on to 0.51-0.70 m within 19 s (3 of 3). Pole, go-around only when the guard blocks: never got past it (3 of 3).
- **`earlier_series/`**: commit 80a38cf, 105 flights, 103 as expected; commit 764cfe0, 129 flights, 128 as expected (one passed the pole at 0.24 m). All these flights had the same sensor noise, so repeats of a case were not independent tries.

## Files

`flights.json` (every flight: settings, events, modes, PX4's messages), `truth_10hz.npz` (true paths, 10 per second), `logs.tar.xz` (logs of the program, the link, PX4 and the world), `fig_flight_program.png`. These files in the main folder are the series with the sweep, except the figure, which shows both series. `active_search/` is the same list of cases with the active search. `reanchor/` holds the 24 flights with a VIO that begins again (those without the correction end in `_without`). `gone_while_landing/` holds the 80 repeats with the VIO gone during the landing (commit 9466b59, with the sweep) and, as a table, what PX4's own log says about the one that was looked at closely. The subfolders, now also `before_the_search_fix/`, hold the same files; `earlier_series/` has no logs except those of the flight at 0.24 m. The tables of both series together (in `neurodrone/`): `python scripts/analyze_flight_tests.py results/sim_flight_program results/sim_flight_program/active_search`. One series again: `bash sim/run_flight_tests.sh` (167 flights, about 80 min on two processor cores, 25 min on the workstation with `JOBS=10`; the active search is the default, with the sweep: `EXTRA="--extra --search sweep"`), then `python scripts/analyze_flight_tests.py --pack` (see `sim/README.md`).

## Limits

Drawn pictures, a VLM that never errs, a VIO that never drifts unnoticed, no wind, no effect of walls or ground on the air, few flights per case. Nothing of it has run on the Jetson yet: not the camera bridge, not VIO, VLM and flight program together, not the real USB cable. What the real VIO does after a loss is not known; `scripts/vio_frame_test.py` is to find out. PX4's simulator also sends a distance sensor that the real drone does not have; PX4's estimator did not use it (`EKF2_RNG_CTRL 0`, checked in PX4's logs of three flights).
