# Corrections to the thesis text (check of 26 Dec 2026)

Every number in `thesis/chapters/` was compared with the raw files by a separate checker that had not written the text. This is its list, sorted by weight.
**Status: open.** Nothing here has been changed in the chapters yet. `NN:line` = chapter file and line at commit `0307ae8`. "Checked twice" = computed
again from the raw files, by separate code, before it went into this list.

**What holds:** all main numbers. The re-analysis of all 120 simulated flights gives the stored results (28/29/30/30 successes, 211.9 s -> 31.7 s), the VLM scores of
Chapter 4 come out the same, stage 2's and stage 3's counts, latencies and guard distances agree with the raw files, all references resolve. What has to change are
mostly **explanations** and claims that go further than the data.

## A. Wrong, or contradicted by our own data

1. **The 2-of-3 rule does not filter invented objects** (03:66, 04:48, 04:104, 07:5, 07:15, 07:26, 08:5). *Checked twice.* On the RefDrone targets that are not in
   the picture, one look accepts 46-54 % (six picture sizes), 2 of 3 looks at the same scene accept 44-53 % (median 49 %); an object invented at 1,024 px is invented again
   at 1,280 px in 95 % of the cases. The rule only removes errors that change from picture to picture. In the 120 flights the target was always there, so the rule was never
   tested against invention. New: "The rule removes only errors that change between pictures; on absent RefDrone targets three looks at the same scene
   still accepted 49 % against 51 % for one look, so invented objects remain an open risk." Stage 2c part C (12 flights with absent targets) and stage 4 give numbers from flight pictures.
2. **The two close passes were the simulator's fault, not a missing memory of the obstacle** (05:31, 05:76, 05:78, 05:87, 00:7, 07:41). *The first one checked twice:* in
   the pass at 0.04 m the depth picture lagged the movement by about 1.7 s (in the other 59 flights with a pole at most 0.15-0.3 s); our age check did not see it. The pass at 0.23 m followed a depth stall of ~1 s. One
   of the three failures also followed a simulator upset (accelerometer timeout in PX4's log). New: "Two of three failures came from the pole's depth inside the box;
   the third followed a simulator upset, and both close passes coincided with timing faults of the simulator on the overloaded laptop."
   Consequence for the real drone: judge a picture by the time it was taken, not by when it arrived.
3. **Active search** (05:58, 05:68, 06:149, 07:36, 00:7, 08:7). "46 s less" has p = 0.11 (only the number of answers has p = 0.04, and with four tests that becomes 0.13); "10 s slower because it first turns"
   is wrong (both make one turn); a turn costs 2-3.4 s, an answer 4.6-5.2 s; on the Jetson both searches needed 3.9 answers for the barrel. New: "The active search saved about one
   answer for the barrel in the empty world on both computers; in the world with the pole the result depended on the 2 % edge rule, and over all Jetson flights there was no advantage."
4. **"Same request", "exact prompt", "same code"** (01:28, 01:35, 03:3, 03:24, 04:3, 04:21, 06:36, 07:32). *Checked twice.* The benchmark sent a system prompt, the flights send none; benchmark 1,024 px and 256 tokens, drone 896 px and 128.
   The mission program has not run on the Jetson with the RealSense yet.
5. **Stage 3 distances** (06:188, 06:209, 06:236, 06:238, 06:82). "Steady on solid objects" quotes the 2 steadiest of 14 positions; the others spread by 7-100 cm over 5 shots.
   The goal's distance was not measured against the tape. New: "Below 2 m the distance varied by 1-10 cm between shots, at 3-6 m by 7-100 cm; the goal's accuracy is still to be measured."
6. **"20 Hz holds"** (06:173, 01:36, 08:3). The 1 % limit was met in one of two runs with the VLM and in none of the nine guard runs of 11 Dec (1.9-3.7 % late, without VLM; the live preview may have
   been on). "75 ms late" should read "75 ms after the step before".
7. **Go-around directions "all inside the camera's view"** (03:81, 05:83). Only the middle of each corridor is; at 20 and 30 degrees its outer side is unseen and counts as free.
8. **RefDrone sample size** (04:17, 04:56). *Checked twice:* 1,102 targets + 152 without = 1,254 in all, not 1,254 + 152.
9. **"The stack now checks for each of them"** (08:7) contradicts 07:41: the occlusion check does not exist.
10. **Stand-off of 2.0 m** (05:17, 05:56): not "plus braking". *Checked twice:* the simulated drone's heading is off by about 6 degrees in the November flights and 5 degrees on 7 Dec, which puts the goal
    0.4-1.5 m (median about 1 m) beside the line to the target's centre; the drone then stops inside the 0.5 m arrival circle. Belongs into the text as a limit of the simulation.
11. **Two-step strategies** (04:96): at 896 px tiles lower "not found" from 51 to 32 % (29 % is the 1,024 px run); the yes/no check costs 14 and 26 points on RefCOCO, not 1-2.
12. **"USB link and encoding add at most 0.5 s"** (06:143): the difference is the answer's format (one line 4.64 s, several lines 5.17 s); the link adds nothing measurable.

## B. Goes further than the data

13. Stage 3 VLM (06:192-203): the 5 shots per position are near-copies, so n = 21 positions (20 of 21, 95 % CI 76-99.9 %) and 7 set-ups for the one absent object. The answers were judged by Claude
    from the saved pictures: say so, and **Essa confirms them** (`review.csv`).
14. Guard bench (06:213-230): "at higher speed" was a setting, the box moved at 0.3-0.5 m/s; these are detection distances, not a drone's stopping distances. The dropped edge run is not mentioned: one honest sentence.
15. LFM3-VL and other quantisations were never run on the Jetson (04:104, 07:28, 02:64, 04:70).
16. Latency statements (07:26, 07:13, 08:5, 06:115, 02:62), "4B best on every task" (04:44: tie with the 8B on RefCOCO testB, p = 0.18), "seven families" not six (01:35).
17. Pipeline B (06:21) was never measured: stage 2c part A closes this.
18. **Novelty** (02:15, 02:62, 02:111, 01:15): "none runs on the 8 GB Orin Nano" is wrong. SINGER (Orin Nano 8 GB) and GRaD-Nav++ (Orin Nano) fly with small vision-language encoders on it. What is left and still true: no published drone that
    runs a generative VLM of billions of parameters on this board, and nobody who measured VIO and VLM together on one Jetson (`docs/related_work/onboard_vio_and_vlm.md`).

## C. Outdated or missing

19. Outdated: 00:3, 00:7, 01:37-38, 03:28, 03:34 (Kingston SSD), 03:87, 06:3, 06:44, 06:59, 06:67, 06:85-86, 07:28, 07:32, 07:40, 07:47, 08:9, `metadata.yaml`:5 ("on order", safety pilot, remote control, expected memory).
20. Missing decisions of 22-26 Dec: the VIO goes first; no VLM call once the goal is confirmed (contradicts 03:66, 06:147); landing when the position is gone; the dead-man's switch and the fence; optical flow as fallback.
21. Guard description (03:15, 03:79): two pictures in a row, about 320 samples across, not "one control step" and "every second row".
22. Failsafe (03:16, 03:87): the commands do **not** stop when the program hangs, because MAVSDK repeats the last one (Report 18.6; closed by the dead-man's switch).
23. Stage 2: 60/60 against 57/60 is not significant (p = 0.24); the stand-off spread more (closest 0.99 m).
24. Memory (06:117-119): the out-of-memory error of 11 Dec with 4.5 GB free is missing. Stage 1: 68.3 % is on 1,002 targets, 68.1 % on 1,102.
25. Pose only, no velocity, goes to PX4 (06:48 against 06:65). "Every view cost two answers, fixed" (05:28): the first view still does.
26. Small: medians in 05:37 include failed runs; 04:50 "84-89 %" is the native prompt (the drone's prompt: 79-89 %); 04:80 LFM3-VL not on the full set; Chapter 6's VIO parameters (barometer) changed on 26 Dec.
