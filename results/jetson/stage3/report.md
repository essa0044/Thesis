# Stage 3: the RealSense camera on the bench

Runs on 9, 10 and 11 Dec 2026 in the lab. Primary record: [`NOTES.md`](NOTES.md) (raw numbers as pasted from the
Jetson; logs in `~/nd_results/stage3/` on the Jetson).

## Set-up

- RealSense on its tripod, firmware 5.13.0.50; colour 1280x720 at 15 frames/s, depth 848x480 at 30 frames/s.
- `realsense_bench.py` on the Jetson host with `--no-imu`: the container has no pyrealsense2 module. The IMU was
  checked through ROS on 8 Dec.
- Plan: `docs/PLAN.md` section 4.2. Changes: far-range depth not measured (decision 10 Dec); 7 of 12 VLM set-ups;
  lab objects instead of the planned targets; edge test at 1.5 m and TTC test not done.

## 1. Timing (9 Dec, `timing --no-imu --duration 60`)

| run | VLM | guard ms median / p99 / max | late steps (>75 ms) | frames delivered/s | frame age median / p99 / max (s) | VLM answers, median | 20 Hz ok |
|---|---|---|---|---|---|---|---|
| timing_1 (before fix) | no | 26.6 / 29.6 / 40.9 | 0.0 % | 18.8 | 0.054 / 0.074 / 0.128 | - | no |
| timing_vlm_1 (before fix) | yes | 33.3 / 72.6 / 1302.8 | 1.6 % | 19.1 | 0.061 / 0.099 / 0.149 | 10, 5.03 s | no |
| timing_2 (after fix 4a6be21) | no | 3.8 / 6.3 / 30.5 | 0.0 % | 22.4 (455 camera frames skipped) | 0.053 / 0.089 / 0.127 | - | yes |
| timing_vlm_2 | yes | 4.1 / 20.6 / 69.3 | 0.77 % | 23.9 | 0.058 / 0.095 / 0.132 | 12, 5.04 s | yes |
| timing_vlm_3 | yes | 4.3 / 19.0 / 123.8 | 1.04 % | 25.5 | 0.061 / 0.098 / 0.155 | 12, 5.06 s | no (late share just over 1 %) |

- Before the fix the guard sampled every 2nd pixel of the depth aligned to 1280x720 colour (~230k points, 3x the
  simulation's 640x480): 27-33 ms per frame. Fix: ~320 samples whatever the size, float32, partition; 7x faster on the
  workstation, same distances.
- Remaining: ~1 % of depth frames arrive > 75 ms late with the VLM running. Cause: software depth-to-colour alignment
  per frame on the CPU, competing with the VLM. The guard was never blind (max age 0.155 s < 0.5 s).

## 2. Depth accuracy (9 Dec, `depth --emitter both --roi 0.05`)

Cardboard box on an office chair; median depth in the centre region; two placements (chair rolled away and back).

| floor mark | projector on | projector off | note |
|---|---|---|---|
| 0.5 m | 0.566, 0.565 | 0.565, 0.567 | 5.2-6.7 cm beyond the mark at 0.5-1 m (5.4-9.2 cm at 2 m): set-up offset |
| 1.0 m | 1.062, 1.052 | 1.064, 1.058 | |
| 2.0 m | 2.092, 2.092 | 2.054, 2.066 | minus 6 cm: -0.6 to +3.2 cm; over 0.5-2 m -0.8 to +3.2 cm (corrected 11 Dec) |
| 3.0 m | 3.147, 3.104 | 3.090, 3.104 | borderline |
| 4.0 m | 4.27, 4.26 | 4.34, 4.37 | not usable: box (~20 cm, ~18 px) narrower than the region; smaller regions give 4.06-4.62 |
| 5.0 m | 5.69, 5.77 | 5.94, 5.99 | not usable: background (5.7-6.6 m with a 1 % region) |

- Fill 0.95-1.0 on the cardboard with the projector on and off.
- The gap between the floor-tape zero and the camera glass was not measured, so the absolute error is not established.
- Far range not re-measured (decision 10 Dec): the guard acts within about 1.2 m (TTC 2 s), so the range it uses is
  covered; beyond 2 m the thesis cites the D400 datasheet.

## 3. VLM on real objects (10 Dec, `vlm --no-imu --condition lab`), folder [`vlm_20261210/`](vlm_20261210/)

Black plastic storage box, cardboard box, wooden lab chair; "the yellow ball" never in the room. Set-ups 1-7 of 12:
every object at every distance class (1.5 / 3 / 4.5 / 6 m, eyeballed) and in every lane at least once. 5 shots per
position: 105 answers on present objects, 35 on the absent one. Lab in normal use. Reviewed from the saved pictures
(`setupN_shot0.jpg`, `index.html`, `review.csv`); score in `vlm_score.json`.

| | black box | cardboard box | chair | all |
|---|---|---|---|---|
| found | 35/35 | 34/35 | 35/35 | 104/105 (99.0 %) |
| box on the right object | 35/35 | 34/35 | 30/35 | 99/105 (94.3 %) |
| positions right by majority | 7/7 | 7/7 | 6/7 | 20/21 |

- Absent "yellow ball": not found 35/35.
- The one miss (p006 shot 4): a person walked in front of the cardboard box, so "not found" was right
  (`p006_s3_s4_occluded.jpg`); counted as a miss in `vlm_score.json`.
- Wrong object (set-up 2, position 7, all 5 shots): "the chair" boxed a blue office chair at ~7.5 m instead of the
  wooden chair at ~6 m. Ambiguous instruction; every other chair answer picked the wooden chair. Lesson: name targets
  uniquely ("the wooden chair").
- Latency: 4.90 s median with a box (max 4.94 s; first call 12.3 s = warm-up), 3.68 s for "not found".
- Distance under the box: steady on solid objects (cardboard 1.74-1.75 m, black box 1.67-1.69 m); on the open chair
  the median sees through to the background (set-up 6: 7.8-8.5 m for a chair at ~6 m). Use a near percentile.

## 4. Depth guard (11 Dec, `guard --no-imu`), folder [`guard_20261211/`](guard_20261211/)

Lens ~1 m above the floor, level, looking down a clear strip. Corridor radius 0.8 m, stop 1.2 m, TTC 2 s at 0.5 m/s.
Loop ~22 Hz (2596-3394 pictures per run), depth age median 0.051-0.053 s. Each run folder holds
`guard_summary.json` and the `block_NNN.jpg` pictures.

Set-up checks (not results):

- `check/`: lens too low, clutter beside the camera: 6 stops at 0.69-0.92 m from the floor and furniture in the tube.
  Camera raised to 1 m and moved into the open aisle.
- `check2/`: 1 stop from 18 stray points at 0.46 m on a dark board ~4 m away, in 1 picture of 468. `GuardConfirm`
  added: a block must be seen in 2 pictures in a row (costs one picture, 2-5 cm at 0.5-1 m/s); "no fresh depth" still
  blocks at once. All runs below use it; raw = without it.

| run | what | stops (raw) | stop distance (m) | notes |
|---|---|---|---|---|
| false_on | empty strip, 2 min, projector on | 0 (0) | - | nearest in tube 3.38 m |
| false_off | empty strip, 2 min, projector off | 0 (0) | - | nearest in tube 2.35 m |
| box_on | cardboard box, 5 approaches | 5/5 (5) | 1.155-1.183 | 2-5 cm past 1.2 m |
| pole_on | broom handle, 5 approaches | 5/5 (5) | 1.149-1.191 | handle alone in 1-3, holding hand in 4-5 |
| person_on | person walking, 5 approaches | 5/5 (6) | 1.00-1.173 | leading hand or knee |
| edge | box 1 m ahead, 0.6 / 1.0 m to the side | - | - | set-up flawed |

- Thin pole: caught on its own in 3 of 3 clean approaches; the other 2 were triggered by the holding hand and do not
  count for the pole.
- Person: in approaches 3 and 4 the body was tracked at 1.23 m, then a swinging hand jumped to 1.06 m within one picture
  (first raw block, 1.062 and 1.016 m in `guard.jsonl`); the block was confirmed one picture later at 1.01 and 1.0 m.
- Edge: aligned depth has the colour field of view (70 deg), so at 1 m it sees only +-0.70 m sideways; mark B (1.0 m)
  was outside the picture and A (0.6 m) at its edge. The tube edge was not tested. The full tube width (0.8 m) is
  covered only from 1.14 m on, just inside the stop distance; closer is a side blind spot. Remedy: guard on the raw
  depth, 87 deg wide (covers the tube from 0.84 m), which also removes the alignment from the guard path.
- Not done: edge test at 1.5 m with stop 2.0 m; TTC test at 1 m/s (`box_fast`). The TTC rule is arithmetic on the
  measured distance and covered by the unit tests.
- `false_on/` on the Jetson also holds 3 block pictures from an earlier aborted attempt (before the camera was moved);
  not copied here, the run's summary has 0 stops.

## Caveats

- Depth carries the unmeasured floor-mark to camera-glass offset; absolute error at 0.5-2 m not established.
- VLM distances eyeballed from floor marks; 7 of 12 set-ups.
- The 20 Hz check after the fix with the VLM running passed in run 2 (0.77 %) and failed narrowly in run 3 (1.04 %).
- Edge and TTC tests not done.

## Outcome

Passed, with limits. Next: stage 4 recordings. For stage 5: align depth only for VLM frames and run the guard on the
raw depth; goal distance from a near percentile in the box; unique target names.
