# Corrections to the thesis text (check of 26 Dec 2026)

Every number in `thesis/chapters/` was compared with the raw files by a separate checker that had not written the text. This is its list, sorted by weight.
**Status: applied in the chapters on 26-27 Dec 2026.** 25 of 26 points are done. One is partly done and waits: 13 (Essa's own check of the stage 3 pictures). The line under each point says where. `NN:line` = chapter file and line at commit `0307ae8`, before the corrections. "Checked twice" = computed again from the raw files, by separate code,
before it went into this list.

**What holds:** all main numbers. The re-analysis of all 120 simulated flights gives the stored results (28/29/30/30 successes, 211.9 s -> 31.7 s), the VLM scores of
Chapter 4 come out the same, stage 2's and stage 3's counts, latencies and guard distances agree with the raw files, all references resolve. What has to change are
mostly **explanations** and claims that go further than the data.

## A. Wrong, or contradicted by our own data

1. **The 2-of-3 rule does not filter invented objects** (03:66, 04:48, 04:104, 07:5, 07:15, 07:26, 08:5). *Checked twice.* On the RefDrone targets that are not in
   the picture, one look accepts 46-54 % (six picture sizes), 2 of 3 looks at the same scene accept 44-53 % (median 49 %); an object invented at 1,024 px is invented again
   at 1,280 px in 95 % of the cases. The rule only removes errors that change from picture to picture. In the 120 flights the target was always there, so the rule was never
   tested against invention. New: "The rule removes only errors that change between pictures; on absent RefDrone targets three looks at the same scene
   still accepted 49 % against 51 % for one look, so invented objects remain an open risk." Stage 2c part C (12 flights with absent targets) and stage 4 give numbers from flight pictures.
    **-> done.** 03 Consensus, 04 (new paragraph on the replay; Decision), 07 RQ1, table, RQ2, Limitations, 08, 00. The text says 43-53 % for 2 of 3 looks (20
    combinations of three sizes, centres within 0.11 of the picture); the median is the same 49 %. Numbers from flight pictures: stage 2c part C (27 Dec: 0 of 12 flights, 372 answers
    "not found", but simple scenes; 05, 06, 07), stage 4 still to come.
2. **The two close passes were the simulator's fault, not a missing memory of the obstacle** (05:31, 05:76, 05:78, 05:87, 00:7, 07:41). *The first one checked twice:* in
   the pass at 0.04 m the depth picture lagged the movement by about 1.7 s (in the other 59 flights with a pole at most 0.15-0.3 s); our age check did not see it. The pass at 0.23 m followed a depth stall of ~1 s. One
   of the three failures also followed a simulator upset (accelerometer timeout in PX4's log). New: "Two of three failures came from the pole's depth inside the box;
   the third followed a simulator upset, and both close passes coincided with timing faults of the simulator on the overloaded laptop."
   Consequence for the real drone: judge a picture by the time it was taken, not by when it arrived.
    **-> done.** 05 rewritten (section "Failure analysis", caption, Threats), 00, 07; 03 and 05 say that a picture is judged by the time it was taken. The
    text says 1.8 s late (fit: 1.75-1.80 s). 27 Dec: panel (b) of `fig_failures.png` has a new title. The same night the missing memory did show, in one flight of the real drone's
    program in PX4's simulator with strong sensor noise; that program has a memory of 10 s now (03, 05, 06, 07).
3. **Active search** (05:58, 05:68, 06:149, 07:36, 00:7, 08:7). "46 s less" has p = 0.11 (only the number of answers has p = 0.04, and with four tests that becomes 0.13); "10 s slower because it first turns"
   is wrong (both make one turn); a turn costs 2-3.4 s, an answer 4.6-5.2 s; on the Jetson both searches needed 3.9 answers for the barrel. New: "The active search saved about one
   answer for the barrel in the empty world on both computers; in the world with the pole the result depended on the 2 % edge rule, and over all Jetson flights there was no advantage."
    **-> done.** 05 Search effort, 06 stage 2, 07, 08, 00.
4. **"Same request", "exact prompt", "same code"** (01:28, 01:35, 03:3, 03:24, 04:3, 04:21, 06:36, 07:32). *Checked twice.* The benchmark sent a system prompt, the flights send none; benchmark 1,024 px and 256 tokens, drone 896 px and 128.
   The mission program has not run on the Jetson with the RealSense yet.
    **-> done.** 01, 03, 04 (three differences named: system message, picture size, answer length), 06, 07.
5. **Stage 3 distances** (06:188, 06:209, 06:236, 06:238, 06:82). "Steady on solid objects" quotes the 2 steadiest of 14 positions; the others spread by 7-100 cm over 5 shots.
   The goal's distance was not measured against the tape. New: "Below 2 m the distance varied by 1-10 cm between shots, at 3-6 m by 7-100 cm; the goal's accuracy is still to be measured."
    **-> done.** 06 says 1-10 cm (three positions nearer than 2.1 m) and 7-100 cm (eleven positions at 2.8-5.8 m), and that the goal's accuracy is measured in stage
    4.
6. **"20 Hz holds"** (06:173, 01:36, 08:3). The 1 % limit was met in one of two runs with the VLM and in none of the nine guard runs of 11 Dec (1.9-3.7 % late, without VLM; the live preview may have
   been on). "75 ms late" should read "75 ms after the step before".
    **-> done.** 06 stage 3, 01, 07, 08. 20 Hz with the complete program: stage 5.
7. **Go-around directions "all inside the camera's view"** (03:81, 05:83). Only the middle of each corridor is; at 20 and 30 degrees its outer side is unseen and counts as free.
    **-> done.** 03 Go-around (outer side seen from 1.6 / 2.7 / 7.0 m on at 10 / 20 / 30 degrees), 05 Threats.
8. **RefDrone sample size** (04:17, 04:56). *Checked twice:* 1,102 targets + 152 without = 1,254 in all, not 1,254 + 152.
    **-> done.** 04, both tables; also the captions of the newer models and of gRefCOCO.
9. **"The stack now checks for each of them"** (08:7) contradicts 07:41: the occlusion check does not exist.
    **-> done.** 08, 07 Limitations: the check is still missing.
10. **Stand-off of 2.0 m** (05:17, 05:56): not "plus braking". *Checked twice:* the simulated drone's heading is off by about 6 degrees in the November flights and 5 degrees on 7 Dec, which puts the goal
    0.4-1.5 m (median about 1 m) beside the line to the target's centre; the drone then stops inside the 0.5 m arrival circle. Belongs into the text as a limit of the simulation.
    **-> done.** 05 (stand-off; new point "Heading" in Threats). Recomputed with the picture's age: 6.2-6.3 degrees in both series (3.1-7.8), accepted goals 0.7-1.3
    m beside the line (median 0.9 m).
11. **Two-step strategies** (04:96): at 896 px tiles lower "not found" from 51 to 32 % (29 % is the 1,024 px run); the yes/no check costs 14 and 26 points on RefCOCO, not 1-2.
    **-> done.** 04: 51 -> 32 % at 896 px, 14 and 26 points on RefCOCO, 2.0 s when the tiles are asked.
12. **"USB link and encoding add at most 0.5 s"** (06:143): the difference is the answer's format (one line 4.64 s, several lines 5.17 s); the link adds nothing measurable.
    **-> done.** 06 stage 2.

## B. Goes further than the data

13. Stage 3 VLM (06:192-203): the 5 shots per position are near-copies, so n = 21 positions (20 of 21, 95 % CI 76-99.9 %) and 7 set-ups for the one absent object. The answers were judged by Claude
    from the saved pictures: say so, and **Essa confirms them** (`review.csv`).
    **-> partly done.** 06 gives 20 of 21 positions with the interval, and says that an AI assistant (Claude) judged the pictures. Missing: Essa's own check of
    `review.csv`; afterwards the last two sentences of the paragraph "The objects were ..." in 06 have to be changed.
14. Guard bench (06:213-230): "at higher speed" was a setting, the box moved at 0.3-0.5 m/s; these are detection distances, not a drone's stopping distances. The dropped edge run is not mentioned: one honest sentence.
    **-> done.** 06 stage 3: setting instead of speed, distances of detection, the failed attempt at the side of the tube, 0 stops in 4 minutes = up to 0.75 per
    minute. Stopping distance: stage 7.
15. LFM3-VL and other quantisations were never run on the Jetson (04:104, 07:28, 02:64, 04:70).
    **-> done.** 04, 06, 07, 02.
16. Latency statements (07:26, 07:13, 08:5, 06:115, 02:62), "4B best on every task" (04:44: tie with the 8B on RefCOCO testB, p = 0.18), "seven families" not six (01:35).
    **-> done.** p = 0.5 for 4B against 8B on RefCOCO testB with the scoring behind the table (0.18 belongs to the newer parser).
17. Pipeline B (06:21) was never measured: stage 2c part A closes this.
    **-> done** (27 Dec). Measured in simulation: 0.42 s per answer against 5.1 s, 15 s per mission against 29 s, 60 of 60 in both. 06 (table of the pipelines, new section "Stage 2c"), 07 RQ3,
    08, 00, 01. The radio link was not simulated; the text says so.
18. **Novelty** (02:15, 02:62, 02:111, 01:15): "none runs on the 8 GB Orin Nano" is wrong. SINGER (Orin Nano 8 GB) and GRaD-Nav++ (Orin Nano) fly with small vision-language encoders on it. What is left and still true: no published drone that
    runs a generative VLM of billions of parameters on this board, and nobody who measured VIO and VLM together on one Jetson (`docs/related_work/onboard_vio_and_vlm.md`).
    **-> done.** 02 (trained policies on the Orin Nano, new section "Position and language model on one chip", tables, gap), 06. Six new entries in
    `thesis/references.bib`; `make_bib.py` overwrites this file, so they must also go into `references_core.bib`.

## C. Outdated or missing

19. Outdated: 00:3, 00:7, 01:37-38, 03:28, 03:34 (Kingston SSD), 03:87, 06:3, 06:44, 06:59, 06:67, 06:85-86, 07:28, 07:32, 07:40, 07:47, 08:9, `metadata.yaml`:5 ("on order", safety pilot, remote control, expected memory).
    **-> done.** All text places, and on 27 Dec the two drawings (`fig_wiring.png`: no RC receiver, the radio and the laptop with the emergency stop, 2 TB; `fig_architecture.png`: the link to PX4).
20. Missing decisions of 22-26 Dec: the VIO goes first; no VLM call once the goal is confirmed (contradicts 03:66, 06:147); landing when the position is gone; the dead-man's switch and the fence; optical flow as fallback.
    **-> done.** 03 new section "Rules for the visual position", 06 (stage 2, VIO section, new section on the 125 flights), 02.
21. Guard description (03:15, 03:79): two pictures in a row, about 320 samples across, not "one control step" and "every second row".
    **-> done.** 03.
22. Failsafe (03:16, 03:87): the commands do **not** stop when the program hangs, because MAVSDK repeats the last one (Report 18.6; closed by the dead-man's switch).
    **-> done.** 03, 06.
23. Stage 2: 60/60 against 57/60 is not significant (p = 0.24); the stand-off spread more (closest 0.99 m).
    **-> done.** 06 stage 2.
24. Memory (06:117-119): the out-of-memory error of 11 Dec with 4.5 GB free is missing. Stage 1: 68.3 % is on 1,002 targets, 68.1 % on 1,102.
    **-> done.** 06 stage 1.
25. Pose only, no velocity, goes to PX4 (06:48 against 06:65). "Every view cost two answers, fixed" (05:28): the first view still does.
    **-> done.** 06 VIO section, 05 point 3 of the harness.
26. Small: medians in 05:37 include failed runs; 04:50 "84-89 %" is the native prompt (the drone's prompt: 79-89 %); 04:80 LFM3-VL not on the full set; Chapter 6's VIO parameters (barometer) changed on 26 Dec.
    **-> done.** 05 table caption, 04, 06.

## D. Found while applying, not in the list above

- "1.7 GB left" is what is free beside the operating system **and** the VLM, not for the operating system too (06, 07). The large models need about six times the memory of the 4B, not
  6-7 times (04). Only the 2B and 0.8B versions of Qwen3.5 say "found" to almost everything (04). Zooming also raised the accuracy on drone views, by 2-3 points (07). Not all raw data are in
  the repository (08, 01).
- Two more runs of the November series had one stop of the control loop (3.4 s, 1.5 s); both reached the target (05).
- 06 still describes Bernas's way of the position to the Pixhawk (MAVROS, TELEM2) and names the new way over the USB cable in one sentence. If `px4_link.py` becomes the only way, change it there.
