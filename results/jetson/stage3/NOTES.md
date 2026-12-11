# Stage 3 notes (raw numbers as pasted from the Jetson; logs in ~/nd_results/stage3/ on the Jetson)

## 9 Dec 2026 - timing (`realsense_bench.py timing --no-imu --duration 60`, colour 1280x720@15, depth 848x480@30, FW 5.13.0.50)

| run | VLM load | guard ms median / p99 / max | late steps (>75 ms) | frames delivered/s | frame age median / p99 / max (s) | VLM answers, median | loop_20hz_ok |
|---|---|---|---|---|---|---|---|
| timing_1 (before fix) | no | 26.6 / 29.6 / 40.9 | 0.0 % | 18.8 | 0.054 / 0.074 / 0.128 | - | false |
| timing_vlm_1 (before fix) | yes | 33.3 / 72.6 / 1302.8 | 1.6 % | 19.1 | 0.061 / 0.099 / 0.149 | 10, 5.03 s | false |
| timing_2 (after fix 4a6be21) | no | 3.8 / 6.3 / 30.5 | 0.0 % | 22.4 (455 camera frames skipped) | 0.053 / 0.089 / 0.127 | - | true |
| timing_vlm_2 | yes | 4.1 / 20.6 / 69.3 | 0.77 % | 23.9 | 0.058 / 0.095 / 0.132 | 12, 5.04 s | true |
| timing_vlm_3 | yes | 4.3 / 19.0 / 123.8 | 1.04 % | 25.5 | 0.061 / 0.098 / 0.155 | 12, 5.06 s | false (late share just over 1 %) |

- Before the fix the guard sampled every 2nd pixel of the depth aligned to 1280x720 colour (~230k points, 3x the
  simulation's 640x480): 27-33 ms per frame on the Jetson. Fix: ~320 samples across whatever the size (sim unchanged),
  float32, partition: 7x faster on the workstation, same distances.
- Remaining: ~1 % of depth frames arrive > 75 ms after the previous one with the VLM running; cause = software
  depth-to-colour alignment per frame (CPU, competes with the VLM). Guard never blind (max age 0.16 s < 0.5 s).
  Possible fix for stage 5: align only when the VLM needs a frame; guard on unaligned depth.

## 9 Dec 2026 - depth, cardboard box on an office chair (`depth --emitter both --roi 0.05`), distances from floor marks

Median depth in the centre region (m); repetitions = chair rolled away and back.

| tape (floor mark) | measured, projector on | measured, off | note |
|---|---|---|---|
| 0.5 | 0.566, 0.565 | 0.565, 0.567 | 5.2-6.7 cm beyond the mark at 0.5-1 m (5.4-9.2 cm at 2 m): set-up offset (floor tape zero vs camera glass, not yet measured) |
| 1.0 | 1.062, 1.052 | 1.064, 1.058 | |
| 2.0 | 2.092, 2.092 | 2.054, 2.066 | minus 6 cm: -0.6 to +3.2 cm; over 0.5-2 m -0.8 to +3.2 cm (corrected 11 Dec) |
| 3.0 | 3.147, 3.104 | 3.090, 3.104 | borderline |
| 4.0 | 4.27, 4.26 | 4.34, 4.37 | NOT usable: box (~20 cm wide, ~18 px in depth) narrower than the region; smaller regions give 4.06-4.62 |
| 5.0 | 5.69, 5.77 | 5.94, 5.99 | NOT usable: background (5.7-6.6 m with a 1 % region) |

Fill 0.95-1.0 on the cardboard with the projector on and off. Decision 9 Dec: no separate far-range test; the far-range
depth error comes from the VLM test (box + depth against rough floor-mark distances). Open: measure the floor-tape
zero to camera-glass gap to correct 0.5-2 m.

## 10 Dec 2026 - VLM on the real targets (`vlm --no-imu --condition lab`), folder `vlm_20261210/`

Objects: black plastic storage box, cardboard box, wooden lab chair; "the yellow ball" never in the room. Set-ups 1-7
of the 12 (PLAN 4.2): every object at every distance class (1.5 / 3 / 4.5 / 6 m, eyeballed) and in every lane at
least once. Distances typed as `p`; distance = camera depth under the VLM box. 5 shots per position: 105 answers on
present objects, 35 on the absent one. Lab in normal use (people walking, other furniture). Review (`correct`) by
Claude from the saved pictures (boxes identical within +-0.005 across the 5 shots of a position; sheets
`setupN_shot0.jpg`), to be confirmed by Essa.

| | black box | cardboard box | chair | all |
|---|---|---|---|---|
| found | 35/35 | 34/35 | 35/35 | 104/105 (99.0 %) |
| box on the right object | 35/35 | 34/35 | 30/35 | 99/105 (94.3 %) |
| positions right by majority | 7/7 | 7/7 | 6/7 | 20/21 |

- Absent "yellow ball": not found 35/35 (no invented objects).
- The one miss (p006 shot 4): a person walked in front of the cardboard box; the box was hidden, so "not found" was
  right (`p006_s3_s4_occluded.jpg`). Counted as a miss in vlm_score.json.
- The wrong object (set-up 2, position 7, all 5 shots): "the chair" boxed a blue office chair in the background
  (~7.5 m) instead of the wooden chair placed at ~6 m on the left. The instruction was ambiguous (office chairs are in
  view in every set-up); every other chair answer picked the wooden chair. Lesson for the flight tests: name targets
  uniquely ("the wooden chair").
- Latency: 4.90 s median with a box (max 4.94; first call 12.3 s = model warm-up), 3.68 s for "not found".
- Distance from the box: steady across shots on solid objects (e.g. cardboard 1.74-1.75 m, black box 1.67-1.69 m);
  on the open-frame chair the median depth in the box partly sees through to the background (set-up 6: 7.8-8.5 m
  for a chair at ~6 m). The goal distance should use a near percentile in the box, not the median, for open objects.

## 11 Dec 2026 - guard on the real camera (`guard --no-imu`), folder `guard_20261211/`

Camera on its tripod, lens ~1 m above the floor, level, looking down a clear strip of the lab (people further back).
Guard as in the mission: corridor radius 0.8 m, stop 1.2 m, TTC 2 s at 0.5 m/s. Every new BLOCKED saves
`block_NNN.jpg` with the points that caused it in red. Loop ~22 Hz (2596-3394 pictures per 120-150 s run), depth age
median 0.051-0.053 s.

Set-up checks (not results):
- `check`: lens too low / clutter beside the camera: 6 stops at 0.69-0.92 m from the floor and furniture inside the
  tube. Camera raised to 1 m and moved into the open aisle.
- `check2`: 1 stop in 20 s from 18 stray points at 0.46 m on a dark board ~4 m away, in 1 picture of 468 (block_001).
  -> `GuardConfirm` added to the mission code: a block must be seen in 2 pictures in a row (costs one picture,
  2-5 cm at 0.5-1 m/s); "no fresh depth" still blocks at once. All runs below use it; `raw_*` = without it.

| run | what | stops | stop distance (m) | notes |
|---|---|---|---|---|
| false_on | empty strip, 2 min, projector on | 0 (raw 0) | - | nearest in tube 3.38 m |
| false_off | empty strip, 2 min, projector off | 0 (raw 0) | - | nearest in tube 2.35 m |
| box_on | cardboard box at chest, 5 approaches | 5/5 (raw 5) | 1.155-1.183 | 2-5 cm past 1.2 m |
| box_fast (evening) | same, `--speed 1.0`: TTC 2 s -> expected 2.0 m | 5/5 (raw 13 on the approaches) | 1.927-1.971 | summary has 6 events / 14 raw: the 1st (t = 0.1 s, 1.466 m, 9,340 points, block_001) is Essa walking out to the start |
| pole_on | broom handle at arm's length, 5 approaches | 5/5 (raw 5) | 1.149-1.191 | 49-300 points; handle itself red in 1-3, holding hand in 4-5 |
| person_on | Essa walking, 5 approaches | 5/5 (raw 6) | 1.00-1.173 | leading hand or knee; in 3 and 4 the body was tracked at 1.23 m, then a swinging hand jumped to 1.06 m within one picture |
| edge | box held 1 m ahead, 0.6 m / 1.0 m to the side (A/B) | see below | - | test set-up flawed |

- Thin pole: caught on its own in 3 of 3 clean approaches; in 2 more the holding hand (same distance) was what
  triggered, so those 2 do not prove the pole alone.
- Edge run: at 1 m the aligned depth (colour field of view 70 deg: fx 912.3 px, 1280 px wide) sees only +-0.70 m sideways, so mark B (1.0 m) was
  outside the picture and A (0.6 m) at its edge. First A hold blocked for the whole 5.5 s; A holds 2 and 3 blocked
  2.3 s and 1.3 s (box further out, mostly outside the picture); B holds never blocked (not visible). The tube's
  edge was therefore not tested. Finding: the camera covers the full tube width (0.8 m) only from 0.8 m x 912.3/640
  = 1.14 m on - just inside the stop distance; closer, objects entering from the side are in a blind spot. Remedy for
  stage 5: run the guard on the raw (unaligned) depth, 87 deg wide (covers the tube from 0.84 m) - also removes the
  CPU-bound alignment from the guard path (see timing, 9 Dec).
- Not done (Essa's decision): edge test at 1.5 m with stop 2.0 m. The edge run is left out of the write-up (set-up
  flawed); the side blind spot is stated from the geometry.
- `false_on/` on the Jetson also holds 3 block pictures from an earlier aborted attempt (before the camera was
  moved); not copied here, the run's summary has 0 stops.
