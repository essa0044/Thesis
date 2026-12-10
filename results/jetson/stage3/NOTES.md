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
| 0.5 | 0.566, 0.565 | 0.565, 0.567 | constant +5.5-6.5 cm at 0.5-2 m: set-up offset (floor tape zero vs camera glass, not yet measured) |
| 1.0 | 1.062, 1.052 | 1.064, 1.058 | |
| 2.0 | 2.092, 2.092 | 2.054, 2.066 | minus 6 cm: +1 to +4 cm (0.5-2 %) |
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
