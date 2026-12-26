# What the drone does when the visual position (VIO) is late, lost or gone (26 Dec 2026)

125 flights in PX4 v1.17.0's own simulator (SIH; no Gazebo, no graphics card, no pictures) with the vehicle code of the thesis and the PX4 parameters of the
real drone. The position comes only from a simulated VIO: the simulator's true pose + 5 mm noise, 60 per second, 50 ms late. No GPS, no compass. Height 1.5 m.
Then the VIO is interrupted, delayed, slowed down, moved, or stopped for good, or the flight program is frozen or killed. Truth = the simulator's state, 200 per second.

**Two strengths of motion-sensor noise.** "Strong" is the simulator's own (0.5-1.7 m/s^2 and 0.03-0.14 rad/s per sample: far worse than a real Pixhawk; the
drone wanders by ~0.5 m while hovering); "weak" is a tenth of it (hovers within 5-8 cm, like our Gazebo flights). The real drone will be somewhere between.

![Result](fig_vio_gaps.png)

*Figure. (a) How wrong the position is that PX4 believes at the end of a pause of the VIO while hovering; small marks single pauses (n = 14-15 per point, 15
flights), large marks medians. (b) The VIO, or the whole Jetson, stops for good: time until the drone is on the ground and distance from its spot then (never
landed: largest distance within 60 s); 15 flights with PX4's defaults, 12 with our settings, both strengths of noise.*

## Results

| Pause while hovering | weak noise: off by, median (largest) | strong noise: off by, median (largest) | largest tilt, median, weak / strong |
|---|---|---|---|
| none | - | - | 0.3 / 3.0 deg |
| 0.1 s | 0.5 cm (1) | 3 cm (6) | 0.3 / 3.2 deg |
| 0.2 s | 0.7 cm (1) | 4 cm (8) | 0.2 / 2.7 deg |
| 0.5 s | 1.0 cm (2) | 6 cm (16) | 0.3 / 2.7 deg |
| 1 s | 2.1 cm (3) | 15 cm (30) | 0.3 / 3.2 deg |
| 2 s | 3.4 cm (7) | 38 cm (88) | 0.4 / 3.8 deg |
| 3 s | 7.8 cm (21) | 69 cm (275) | 0.5 / 3.9 deg |

- **Balance:** the tilt during a pause is that of an undisturbed hover. (Largest single value 10 degrees: after 3 s, holding the spot by position, flying back.)
- **No lasting offset when the VIO is right again:** 2-3 s after the pause the error had changed by 1.2-1.9 cm (weak) and 12-20 cm (strong), as much as in 3 s without any pause
  (1.3 and 12.8 cm). If the tracking was *lost*, the movement in the meantime is missing for good.
- **Later or slower:** up to 400 ms late (PX4 told 50) or down to 3 poses per second: always in OFFBOARD, tilt under 5 degrees, within 0.2 m (weak) and 0.5-1.6 m (strong) of the spot.

| Something stops for good | settings | n | landed | on the ground after, median (range) | away from the spot, median (largest) |
|---|---|---|---|---|---|
| VIO, or VIO + program, or the whole Jetson; strong noise | PX4's defaults | 8 | 5 | 7.8 s (5.3-18.7) | 3.6 m (36.4) |
| the same, weak noise | PX4's defaults | 7 | 7 | 17.6 s (4.0-24.7) | 0.8 m (0.9) |
| VIO; strong noise | ours | 3 | 3 | 4.2 s (3.9-5.0) | 1.1 m (1.6) |
| whole Jetson; strong noise | ours | 3 | 3 | 5.0 s (4.0-5.3) | 1.7 m (1.9) |
| VIO, or whole Jetson; weak noise | ours | 2 | 2 | 3.9, 4.2 s | 0.1 m |
| program frozen while flying at 0.5 m/s | ours, no dead-man's switch | 2 | **0** | flew on until the recording ended (26 s) | 11.1, 12.2 m |
| the same | ours + dead-man's switch | 5 | 5 | 4.1 s (3.9-4.2) | 1.1 m (1.3) |
| the same | ours + fence at 4 m, no switch | 2 | 2 | 7.6, 10.0 s | 2.7, 3.6 m |

"Ours" = `px4_params.py --profile vio` + `--profile failsafe`: Land at once, barometer on, `EKF2_NOAID_TOUT` 2 s. **2 s, not 1 s:** PX4 takes 1 s off this value; with 1 s a pause of 0.5 s already
made it land (8 of 8), with 2 s all 16 pauses of 0.5-1.3 s passed without a reaction and all 4 of 1.6 s led to Land. As soon as the VIO is back PX4 returns to OFFBOARD by itself; by then the
drone had sunk by up to 1.1 m.

| Other cases | result |
|---|---|
| origin at the lab's real altitude (370 m), pause of 0.5 s | PX4's height jumps from 1.5 m to -368.5 m, the drone climbs: the origin must be at altitude 0 |
| VIO jumps by 1 m, weak noise | hovering by "zero speed": the drone moves 0.1 m; by "back to the spot": 1.0 m |
| half a turn on the spot, camera 15 cm in front of the centre | not told to PX4: moves by up to 31-37 cm; told (`--cam 0.15 0 0`): 10 cm, as with the camera in the centre |

## Files

`gaps.csv` (every pause), `end.csv` (something stops for good), `levels.csv` (delay, rate), `moves.csv` (turns, jumps), `stream.csv` (longest unasked pause per flight: at most 0.11 s),
`flights_10hz.npz` (every flight at 10 Hz: time, true N E D roll pitch yaw, PX4's N E D), `flights.json` (settings, events, modes, PX4's messages). Column `series`: 1-4, in the order flown; series 2 and
part of 3 used a blind limit of 1 s, series 4 has the final settings. Meaning of the columns: head of `scripts/analyze_vio_gaps.py`. Again: `bash sim/run_vio_gaps.sh` (~45 min).

## Limits

No pictures, no wind, no walls, no ground effect, no vibration, and the simulated VIO never runs away unnoticed. Few flights per case (n in the tables). The numbers show the mechanism and the order of
size; the real ones are measured on the bench and in the first hover (docs/PLAN.md, steps 2, 8, 10).
