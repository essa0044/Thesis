# The flight program of the real drone, flown in PX4's own simulator with failures on purpose (27 Dec 2026)

160 flights of `scripts/fly_mission.py` (commit 7c1d15e, the final version) in PX4 v1.17.0's own simulator (SIH; no Gazebo, no graphics card). The program, its link to PX4 and MAVSDK run unchanged, as they will on the Jetson. **156 of 160 flights went as expected.** The other four met a pole with strong sensor noise.

**How it was flown.** `scripts/sih_world.py` plays the world: the VIO (true pose of the camera + 5 mm noise, 60 per second, 60 ms late), drawn colour and depth pictures, and a stand-in for the VLM that finds the red box by its colour and answers after 4.7 s. The VLM's own mistakes are therefore not part of this test. The link talks to PX4 over a serial line that PX4 takes for USB. The "person" at the ground station has a link as slow as the telemetry radio (1,200 bytes per second). PX4 has the settings of `scripts/px4_params.py`, a GPS without a fix (two flights with one) and no compass. Speed 0.5 m/s, height 1.2 m in the missions. **The worlds.** Free: a red box 5 m ahead and 1.8 m to the left. Pole: a pole of 16 cm, 2.7 m ahead on the straight way to the box. Behind: the box behind the drone's right shoulder. Wall: a wall 3.5 m ahead.

**How it was judged.** By rules fixed before the flights, from the simulator's true positions and not from what the program believes. A mission must land 1-2 m from the target's surface, and the centre of the drone must never be closer than 0.45 m to anything (the propellers reach 0.42 m). After a loss of the position or of the program the drone must be on the ground within 9 s and 2 m. **Noise of the motion sensors.** Weak = 0.1 of the simulator's own, medium = 0.3 of it, strong = the simulator's own. Weak where nothing else is said. Every flight of this series has its own noise.

![Result](fig_flight_program.png)

*The real drone's flight program in PX4's own simulator. When the position, the program, the link or the computer failed for good, the drone was on the ground within 4 s, and without the radio after 14 s. With strong sensor noise it did not always keep its distance from a pole. (a) Nearest distance between the drone's centre and the pole's surface, 10 flights per column: the final program, and the version before the last correction. (b) The visual position is silent for 0.8 s and begins again at zero after the drone has turned: distance from the place of the loss, before the independent check (2 flights) and with the final program (3 flights), each up to the landing. (c, d) Time until the drone was on the ground and its distance then, one mark per flight; failures while flying or searching at 1.2 m. PX4 v1.17.0's own simulator, simulated VIO and VLM.*

## All cases

Seconds and metres: median (largest), counted from the moment of the failure. "-": the number means nothing here, for example because the mission went on and landed at the target. "Landed ... m from the target" is measured to the target's surface.

| Case | As expected | On the ground after (s) | Metres away then | Remark |
|---|---|---|---|---|
| **Nothing fails** | | | | |
| hover at 1 m for 20 s | 3 of 3 | - | - | at most 0.06 m off its place |
| hover at 1 m for 2 min | 1 of 1 | - | - | 128.3 s in the air |
| hover at 0.7 m for 10 s | 2 of 2 | - | - | |
| two hovers, PX4 not restarted | 2 of 2 | - | - | |
| hover while the VLM answers | 2 of 2 | - | - | 4 answers in each flight |
| square of 1 m | 2 of 2 | - | - | |
| line towards a wall | 2 of 2 | - | - | nearest to the wall 1.09 m |
| line around a pole | 2 of 2 | - | - | nearest to the pole 0.82 m |
| mission, free way | 3 of 3 | - | - | landed 1.61 (1.68) m from the target |
| mission, target behind the drone | 3 of 3 | - | - | landed 1.62 (1.62) m from the target |
| mission, pole in the way | 10 of 10 | - | - | landed 1.63 (1.67) m from the target |
| **The VIO is disturbed and comes back** | | | | |
| silent for 0.4 s, flight to the goal | 2 of 2 | - | - | landed 1.62 (1.62) m from the target |
| silent for 0.8 s, flight to the goal | 2 of 2 | - | - | landed 1.64 (1.67) m from the target |
| silent for 0.8 s, still on the ground | 1 of 1 | - | - | stayed on the ground |
| silent for 0.8 s, movement lost, flight to the goal | 2 of 2 | - | - | landed 1.67 (1.68) m from the target |
| jumps by 1 m, flight to the goal | 2 of 2 | - | - | landed 1.67 (1.68) m from the target |
| jumps by 1 m, search | 1 of 1 | - | - | landed 1.61 m from the target |
| jumps 0.5 m up, flight to the goal | 1 of 1 | - | - | landed 1.65 m from the target |
| jumps 0.5 m up, search | 2 of 2 | - | - | landed 1.62 (1.63) m from the target |
| tracking lost for 1.5 s, flight to the goal | 2 of 2 | - | - | landed 1.63 (1.65) m from the target |
| **The VIO's own coordinates** | | | | |
| started on a table 0.75 m high, hover | 2 of 2 | - | - | 0.70 and 0.72 m high (asked for 0.7) |
| started on a table, mission | 1 of 1 | - | - | 1.22 m high (asked for 1.2); landed 1.65 m from the target |
| started tilted by 8 deg | 2 of 2 | - | - | refused before the take-off (NO GO) |
| GPS with a fix, fence at 3 m, hover | 2 of 2 | - | - | |
| silent for 0.8 s in the first turn, turn and way lost | 2 of 2 | - | - | landed 1.63 (1.64) m from the target |
| begins again at zero, search, turned by more than 80 deg | 3 of 3 | 3.5 (3.6) | 0.16 (0.17) | headings 91-92 deg apart: lands |
| begins again at zero, flight to the goal | 1 of 1 | 3.5 | 0.51 | headings 22 deg apart: lands |
| **On the way up, about 0.6 m high** | | | | |
| VIO silent for 0.4 s | 1 of 1 | - | - | landed 1.66 m from the target |
| VIO silent for 0.8 s | 2 of 2 | 2.3 (2.3) | 0.02 (0.03) | lands |
| VIO jumps by 1 m | 2 of 2 | 1.5 (1.5) | 0.31 (0.33) | lands |
| VIO gone | 2 of 2 | 2.4 (2.4) | 0.01 (0.02) | |
| flight program killed | 2 of 2 | 2.3 (2.3) | 0.04 (0.09) | |
| Jetson dead | 2 of 2 | 3.1 (3.1) | 0.03 (0.04) | |
| **The VIO is gone for good** | | | | |
| flight to the goal | 3 of 3 | 3.5 (3.5) | 0.52 (0.56) | |
| search | 2 of 2 | 3.5 (3.5) | 0.05 (0.06) | |
| landing | 2 of 2 | 1.8 (1.8) | 0.04 (0.06) | it was landing already |
| still on the ground | 2 of 2 | - | - | stayed on the ground |
| VIO and pictures gone, flight to the goal | 2 of 2 | 3.4 (3.5) | 0.47 (0.50) | |
| **Depth pictures, flight to the goal** | | | | |
| no more pictures | 2 of 2 | 36.0 (36.0) | 0.18 (0.20) | in all six flights: stops at once and stands until the time limit (45 s in the air) |
| the same picture again and again | 2 of 2 | 36.0 (36.0) | 0.53 (0.55) | as above |
| empty pictures | 2 of 2 | 36.0 (36.0) | 0.04 (0.05) | as above |
| **Program, cable, Jetson** | | | | |
| flight program killed, flight to the goal | 3 of 3 | 2.8 (2.8) | 0.48 (0.52) | |
| flight program killed, search | 1 of 1 | 2.8 | 0.01 | |
| flight program killed, still on the ground | 1 of 1 | - | - | stayed on the ground |
| flight program hangs, flight to the goal | 3 of 3 | 2.8 (2.8) | 0.46 (0.49) | |
| link killed, flight to the goal | 2 of 2 | 3.5 (3.5) | 0.75 (0.77) | |
| USB cable pulled, flight to the goal | 2 of 2 | 3.4 (3.4) | 0.77 (0.80) | |
| Jetson dead, flight to the goal | 3 of 3 | 3.4 (3.4) | 0.78 (0.79) | |
| VLM never answers, search | 1 of 1 | 45.8 | 0.03 | ended by the same time limit |
| **The person, his radio and the fence** | | | | |
| Hold, then Land, flight to the goal | 2 of 2 | 8.3 (8.3) | 0.28 (0.29) | the program hands over |
| Ctrl+C, flight to the goal | 1 of 1 | 2.3 | 0.30 | |
| emergency stop, flight to the goal | 2 of 2 | 0.6 (0.6) | 0.17 (0.17) | motors off in the air |
| radio gone, search | 2 of 2 | 14.3 (14.4) | 0.15 (0.25) | |
| line, PX4's fence at 2 m | 2 of 2 | - | - | PX4 lands by itself |
| **On the bench, motors without propellers** | | | | |
| nothing fails | 1 of 1 | - | - | |
| VIO gone; program killed; program hangs; link killed; Jetson dead; cable pulled | 6 of 6 | - | - | one try each; PX4 in Land after 1.0-1.1 s |
| radio gone | 1 of 1 | - | - | PX4 in Land after 13.2 s |
| **More sensor noise** | | | | |
| medium: hover at 1 m for 20 s | 3 of 3 | - | - | at most 0.14 m off its place |
| medium: mission, pole in the way | 10 of 10 | - | - | landed 1.67 (1.81) m from the target |
| strong: hover at 1 m for 20 s | 3 of 3 | - | - | at most 0.68 m off its place |
| strong: hover at 0.7 m for 10 s | 2 of 2 | - | - | |
| strong: mission, free way | 3 of 3 | - | - | landed 1.34 (1.35) m from the target |
| strong: mission, pole in the way | **6 of 10** | - | - | landed 1.54 (2.29) m from the target; see below |
| strong: VIO silent for 0.8 s, movement lost | 2 of 2 | - | - | landed 1.71 (1.77) m from the target |
| strong: VIO gone, flight to the goal | 3 of 3 | 3.3 (3.9) | 1.25 (1.44) | |
| strong: flight program killed, flight to the goal | 3 of 3 | 2.8 (3.0) | 0.46 (0.91) | |

Something was gone for good in the air, or the VIO began again with other coordinates: 39 flights, on the ground after 1.8-3.9 s (median 3.3), 0.46 m away in the median and 1.44 m at most.

| Sensor noise | Hovers | Off its place, root mean square / farthest (m) | Flights around the pole | Nearest to the pole, median / smallest (m) | Nearer than the propellers reach |
|---|---|---|---|---|---|
| weak | 3 | 0.03 / 0.06 | 10 | 0.84 / 0.81 | 0 |
| medium | 3 | 0.07 / 0.14 | 10 | 0.86 / 0.80 | 0 |
| strong | 3 | 0.26 / 0.68 | 10 | 0.66 / 0.37 | 1 |

**Not as expected (4 of 160), all with the pole and strong noise.** Flight 2 landed 2.04 m from the target. Flight 3 came within 0.37 m of the pole. In flight 5 the nearest distance to anything was 0.44 m. Flight 6 broke both rules: 2.29 m and 0.42 m.

## Comparison flights

- **`before_the_check/`** (10 flights, commit 80a38cf). A second instance of the AI assistant (Claude), which had not written the program, checked it and found three dangers that 105 flights had not shown, because the simulated VIO had been too good. With a VIO that misbehaves, the old program flew off in 2 of 2 flights when the VIO began again with another heading (on the ground after 14.3 and 20.4 s, 4.9 and 3.8 m away, up to 3.2 m/s). It broke off the take-off in 2 of 2 when the VIO was started on a table. It sank from 1.1 m to 0.7 m in 2 of 2 when the VIO was started tilted. The other four flights (GPS with a fix, turn lost) went well.
- **`before_the_memory/`** (20 flights around the pole, commit 764cfe0, each with its own noise). Medium noise: nearest 0.76-0.94 m, 0 of 10 nearer than the propellers reach. Strong noise: 0.22-1.74 m, 2 of 10. The final program: 1 of 10 with strong noise. Ten against ten flights show no clear difference, and with strong noise neither version keeps its distance from the pole.
- **`old_rules/`** (6 flights, the final program with old rules switched on). Wall, standing still with "zero speed": stood at 0.96-1.02 m after 2 s and crept on to 0.51-0.70 m within 19 s (3 of 3). Pole, go-around only when the guard blocks: never got past it (3 of 3).
- **`earlier_series/`**: commit 80a38cf, 105 flights, 103 as expected; commit 764cfe0, 129 flights, 128 as expected (one passed the pole at 0.24 m). All these flights had the same sensor noise, so repeats of a case were not independent tries.

## Files

`flights.json` (every flight: settings, events, modes, PX4's messages), `truth_10hz.npz` (true paths, 10 per second), `logs.tar.xz` (logs of the program, the link, PX4 and the world), `fig_flight_program.png`. The subfolders hold the same files; `earlier_series/` has no logs except those of the flight at 0.24 m. Again: `bash sim/run_flight_tests.sh` (about 80 min), then `python scripts/analyze_flight_tests.py --pack` (see `sim/README.md`).

## Limits

Drawn pictures, a VLM that never errs, a VIO that never drifts unnoticed, no wind, no effect of walls or ground on the air, few flights per case. Nothing of it has run on the Jetson yet: not the camera bridge, not VIO, VLM and flight program together, not the real USB cable. What the real VIO does after a loss is not known; `scripts/vio_frame_test.py` is to find out.
