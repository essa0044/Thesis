# What the drone does when the visual position (VIO) is late, lost or gone (26-27 Dec 2026)

161 flights (125 on 26 December, 36 on 27 December) in PX4 v1.17.0's own simulator (SIH; no Gazebo, no graphics card, no pictures) with the vehicle code of the thesis and the PX4 parameters of the
real drone. The position comes only from a simulated VIO: the simulator's true pose + 5 mm noise, 60 per second, 50 ms late. No GPS, no compass. Height 1.5 m.
Then the VIO is interrupted, delayed, slowed down, moved, or stopped for good, or the flight program is frozen or killed. Truth = the simulator's state, 200 per second.

**Two strengths of motion-sensor noise.** "Strong" is the simulator's own (0.5-1.7 m/s^2 and 0.03-0.14 rad/s per sample: far worse than a real Pixhawk; the
drone wanders by ~0.5 m while hovering); "weak" is a tenth of it (hovers within 5-8 cm, like our Gazebo flights). The real drone will be somewhere between.

**Flown again on 27 December: the flights with strong noise.** PX4's simulator starts its noise from a fixed number (1234, in two of its modules), so all 125 flights of 26 December had the same noise, and
three flights of the same case were nearly the same flight three times (for example 9.0, 9.1 and 9.7 s until the landing). `sim/sih_noise.patch` now makes that number adjustable. The 36 flights with
strong noise on which the two tables and the figure rest were flown again, each with a noise of its own (folder `own_noise/`). The tables give these, and for weak noise, where the drone hardly wanders, the flights
of 26 December. What changed: the pauses hardly (1 s: 12 cm instead of 15 cm); with PX4's defaults 11 of 12 landed instead of 5 of 8; with our settings the drone came down nearer to its spot (0.5 m instead of 1.1 m).

![Result](fig_vio_gaps.png)

*Figure. (a) How wrong the position is that PX4 believes at the end of a pause of the VIO while hovering; small marks single pauses (n = 14-15 per point, 15
flights), large marks medians. (b) The VIO, or the whole Jetson, stops for good: time until the drone is on the ground and distance from its spot then (never
landed: largest distance within 60 s); 19 flights with PX4's defaults, 15 with our settings, both strengths of noise.*

## Results

| Pause while hovering | weak noise: off by, median (largest) | strong noise: off by, median (largest) | largest tilt, median, weak / strong |
|---|---|---|---|
| none | - | - | 0.3 / 2.7 deg |
| 0.1 s | 0.5 cm (1) | 2 cm (3) | 0.3 / 2.2 deg |
| 0.2 s | 0.7 cm (1) | 3 cm (6) | 0.2 / 2.0 deg |
| 0.5 s | 1.0 cm (2) | 4 cm (15) | 0.3 / 2.5 deg |
| 1 s | 2.1 cm (3) | 12 cm (22) | 0.3 / 2.4 deg |
| 2 s | 3.4 cm (7) | 37 cm (97) | 0.4 / 3.4 deg |
| 3 s | 7.8 cm (21) | 68 cm (193) | 0.5 / 3.4 deg |

- **Balance:** the tilt during a pause is that of an undisturbed hover. (Largest single value 10 degrees: after 3 s, holding the spot by position, flying back.) The two points
  below, the other cases and the rows with the fence are from the flights of 26 December.
- **No lasting offset when the VIO is right again:** 2-3 s after the pause the error had changed by 1.2-1.9 cm (weak) and 12-20 cm (strong), as much as in 3 s without any pause
  (1.3 and 12.8 cm). If the tracking was *lost*, the movement in the meantime is missing for good.
- **Later or slower:** up to 400 ms late (PX4 told 50) or down to 3 poses per second: always in OFFBOARD, tilt under 5 degrees, within 0.2 m (weak) and 0.5-1.6 m (strong) of the spot.

| Something stops for good | settings | n | landed | on the ground after, median (range) | away from the spot, median (largest) |
|---|---|---|---|---|---|
| VIO, or VIO + program, or the whole Jetson; strong noise | PX4's defaults | 12 | 11 | 5.8 s (3.3-25.2) | 2.4 m (42.8) |
| the same, weak noise | PX4's defaults | 7 | 7 | 17.6 s (4.0-24.7) | 0.8 m (0.9) |
| VIO; strong noise | ours | 8 | 8 | 3.9 s (2.8-4.6) | 0.5 m (1.2) |
| whole Jetson; strong noise | ours | 4 | 4 | 3.2 s (2.9-3.8) | 0.5 m (0.8) |
| VIO, or whole Jetson; weak noise | ours | 3 | 3 | 4.0 s (3.9-4.2) | 0.1 m (0.1) |
| program frozen while flying at 0.5 m/s | ours, no dead-man's switch | 2 | **0** | flew on until the recording ended (26 s) | 12.2, 12.6 m |
| the same, or program killed | ours + dead-man's switch | 5 | 5 | 4.1 s (3.7-4.2) | 1.2 m (1.2) |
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
part of 3 used a blind limit of 1 s, series 4 has the final settings. `own_noise/`: the same files for the 36 flights of 27 December (which ones: the keys of `own_noise/flights.json`; their options, the number of the noise included: `args`). Meaning of the columns: head of `scripts/analyze_vio_gaps.py`. Again: `bash sim/run_vio_gaps.sh` (~45 min).

## Limits

No pictures, no wind, no walls, no ground effect, no vibration, and the simulated VIO never runs away unnoticed. Few flights per case (n in the tables). The numbers show the mechanism and the order of
size; the real ones are measured on the bench and in the first hover (docs/PLAN.md, steps 2, 8, 10).
