# Closed-Loop Simulation {#sec:sim}

Before any hardware was available, the complete stack was flown in PX4 software-in-the-loop simulation with Gazebo. The simulation answers two questions: does the chain from sentence to goal to safe flight work in closed loop, and does the active-sensing search need fewer VLM answers than a fixed sweep? On the way it also showed which practical factors break such a system — most of them timing problems — which feeds into RQ1.

## Set-up

**Software.** PX4 v1.17.0 [@meier2015px4] in software-in-the-loop mode with Gazebo Harmonic (gz-sim 8.15.0) [@gazebo], the stock X500 quadrotor with a depth camera (`gz_x500_depth`: an RGB camera of 1920 × 1080 pixels with a 69° horizontal field of view, and a depth camera of 640 × 480 pixels with a 73° field of view). The mission code of Chapter @sec:design connects through MAVSDK-Python [@mavsdk] and reads the camera images directly from Gazebo's transport layer. The VLM is Qwen3-VL-4B-Instruct (q4_K_M) in Ollama 0.40.16.

**Machine.** A Windows 11 laptop (Intel Core i5-12500H, NVIDIA RTX 3050 Laptop GPU with 4 GB) runs PX4, Gazebo and the mission code in WSL2 (Ubuntu 24.04) and Ollama on Windows. Gazebo renders its cameras on the NVIDIA GPU through WSL's Direct3D 12 route, without a window. The 4 GB GPU cannot hold Gazebo's rendering and the model at the same time, so the VLM runs entirely on the CPU and takes about **50 s per answer**. That is about 80 times slower than on the workstation GPU of Chapter 4 and, as measured later (Section @sec:stage2), about ten times slower than on the Jetson. The simulation therefore tests the logic under an extreme VLM delay, not the timing of the real system.

**Worlds and targets.** Two worlds were built on PX4's default world (Figure @fig:worlds). Both contain four objects: a red box 12 m straight ahead of the start, a blue barrel at (8 m, 5 m to the left), a green box at (9 m, 6 m to the right) and a white box as a distractor. At the start, the red box is in the middle of the camera image, while the barrel and the green box are at its left and right edges, cut off or only just in view. The world `nd_obstacles` adds one yellow pole (radius 0.15 m) on the way to each target, 0.2 m off the straight line, so that the drone must go around it.

![The two simulation worlds seen from above. The drone starts at the origin facing +x. Poles are only present in nd_obstacles.](figures/fig_worlds.png){#fig:worlds width=80%}

**Protocol.** Each target ("the red box", "the blue barrel", "the green box") was flown five times in each world with each search: 3 targets × 2 worlds × 5 runs × 2 searches = 60 runs. Every run starts a fresh PX4 and Gazebo. The drone takes off to 2 m, searches, flies to the accepted goal, hovers and lands, or gives up after 360 s. A run that fails because the simulator itself did not start (PX4 refuses to arm, take-off times out) is repeated once and not counted. Gazebo's depth image is perfect (no noise, no missing pixels); this was kept on purpose, so that the later comparison with the real RealSense isolates the sim-to-real difference.

**Success criteria.** A run succeeds when the drone (1) reports arrival, (2) at the right target, (3) with a final distance of 0.5–2.5 m between the drone's centre and the target's surface, and (4) without propeller contact with a pole. The propeller tips of the simulated X500 reach 0.42 m from its centre (arm 0.25 m plus half a 13-inch propeller; the real kit has 10-inch propellers, which reach 0.38 m); the closest *propeller clearance* is the smallest distance between a pole's surface and that circle. Positions are PX4's estimates. Compared with the pole distances that the depth camera measured, they are right to about 0.15 m along the flight path; PX4's heading is about 6° off (see Threats to validity). The simulator did not record contacts, so a clearance smaller than this does not prove that nothing was touched.

## Validating the simulation harness

The first series failed for reasons that had nothing to do with the method, and each failure revealed a factor that will matter on the real drone as well. They are listed here because they are the practical answer to the second part of RQ1: what makes onboard perception work or fail.

1. **The VLM did not answer at all** while Gazebo ran: model and renderer competed for the 4 GB GPU, and the GPU work stalled. Fix: the model on the CPU, Gazebo alone on the GPU. *Lesson:* VLM and other GPU users (on the Jetson: visual odometry) must be planned for together.
2. **The search never confirmed a target.** The drone kept turning while the VLM answered; by the time the answer came, the camera looked elsewhere, and two answers never agreed. Fix: turn, stop and look (Section @sec:search). *Lesson:* with a VLM that answers every few seconds, the drone must hold still for each look.
3. **Every view cost two answers,** because the answer already running when the drone stopped belonged to a picture taken while turning. Fix: the VLM worker is held while the drone turns and the first picture after a turn must be newer than the end of the turn. The first view still costs two answers: its first picture is taken just before the search starts, so this answer cannot end the view. In all 73 flights of this chapter and of stage 2 (120 in all) in which the drone had to turn, the first view took at least two answers.
4. **The goal was in front of a pole.** A target cut off at the image edge had the pole in front of the visible part; the median depth in the box was the pole's. Fix: no goal from a box touching the image edge (Section @sec:perception).
5. **The guard saw the floor** when the drone pitched forward. Fix: the guard's corridor is levelled with the drone's attitude.
6. **The guard was blind with fresh-looking images.** After a Windows update, Gazebo's depth pictures (a) froze while carrying new time stamps, and later (b) arrived 4–5 s late, because Gazebo rendered on the CPU and a 30 Hz full-HD RGB stream filled the message queue; the drone passed poles with almost no clearance. Fixes: Gazebo back on the GPU; the RGB camera rendered at 2 Hz (the VLM needs a picture every few seconds); and two new checks in the stack — the age of each picture in simulation time, and a watchdog that treats a depth picture as frozen if it does not change while the drone moves 0.5 m. *Lesson:* "the newest message" is not "a recent picture"; on the real drone a USB camera can freeze or lag in the same way, and the same checks apply with the RealSense's frame time stamps. The age check does not catch every case: in one run of the final series late pictures passed it (Section @sec:simfail).
7. **The drone sank or rose during long searches,** because zero velocity left the altitude to PX4's estimate drift. Fix: the altitude is held actively in every phase.

After these fixes, the 60 runs below were flown in one session. No run had a frozen depth picture or a PX4 failsafe, in every run 99 % of the depth images were younger than 0.63 s by their time stamps, and the altitude while searching was 1.4–2.2 m in 59 of the 60 runs. A later check of the logs found three runs that the simulator on the overloaded laptop had disturbed visibly. In one, the drone was thrown to an altitude of 3.4 m and up to 1.9 m aside during the search; PX4's log of this run reports a time-out of the accelerometer. In one, the depth pictures came about 1.8 s late but with fresh time stamps. In one, the depth stream stopped for about a second and the drone then flew faster than commanded. One of the three failures and both close passes below happened in these runs. In two more runs the control loop stopped once, for 1.5 s and 3.4 s; both reached the target.

## Results

Table @tbl:simresults lists the results per case, and Figure @fig:simresults summarises them.

Table: Results of the final series (5 runs per row). VLM answers and stand-off are medians over all runs of a row. Time to goal is the median over the runs in which the drone reported arrival, including the two that stopped in front of a pole. Propeller clearance is the minimum over all runs of the row. {#tbl:simresults}

| World | Target | Search | Success | VLM answers (median) | Time to goal (s) | Stand-off (m) | Min. propeller clearance (m) |
|---|---|---|---|---|---|---|---|
| empty | red box | sweep | 5/5 | 2 | 117 | 1.88 | – |
| empty | red box | active | 5/5 | 2 | 123 | 1.91 | – |
| empty | green box | sweep | 5/5 | 4 | 206 | 2.04 | – |
| empty | green box | active | 5/5 | 4 | 220 | 2.05 | – |
| empty | blue barrel | sweep | 5/5 | 5 | 263 | 1.89 | – |
| empty | blue barrel | active | 5/5 | 4 | 218 | 1.91 | – |
| poles | red box | sweep | 5/5 | 2 | 113 | 1.92 | 0.23 |
| poles | red box | active | 4/5 | 2 | 113 | 1.96 | 0.48 |
| poles | green box | sweep | 4/5 | 4 | 219 | 2.04 | 0.04 |
| poles | green box | active | 5/5 | 4 | 223 | 2.05 | 0.59 |
| poles | blue barrel | sweep | 4/5 | 6 | 241 | 1.98 | 0.40 |
| poles | blue barrel | active | 5/5 | 3 | 160 | 2.00 | 0.55 |

![Simulation results: (a) successful runs per target and search, (b) VLM answers needed per successful run.](figures/fig_sim_results.png){#fig:simresults width=100%}

**Overall.** The stack reached the named target in **57 of 60 runs**: 28 of 30 with the sweep and 29 of 30 with the active search (Fisher's exact test p = 1.0, no difference in success at this sample size). By PX4's position no propeller touched a pole. In the worlds with poles, the drone went around every pole it met except one, spending a median of 3–4 s in the go-around.

The median stand-off was 2.0 m from the target's surface, 0.5 m more than the aim of 1.5 m. Two effects add up to this. The accepted goals lay 0.7–1.3 m (median 0.9 m) beside the line from the drone to the target's centre, because PX4's heading in the simulation is off. This puts them about 1.7 m from the target's surface. And the drone stops as soon as it is inside the arrival circle of 0.5 m, in the end about 0.26 m from the goal.

**Search effort.** The two searches differ only where the target starts (Table @tbl:effort). For the red box, in view at the start, both needed the minimum of two answers. For the green box, at the right edge, both needed four. The sweep's first turn (+30°, to the right) happens to be the right one, so both searches make one turn. The active search took 10 s longer (Mann-Whitney p = 0.03), but not because of its turn, which lasted 2.4 s against 2.2 s: the same four VLM answers took 210 s in its runs and 199 s in the sweep's.

For the barrel, at the left edge, the sweep first looks to the right, the wrong side. It needed 4.7 answers on average, the active search 3.7 (p = 0.04). The active search also reached the goal 46 s earlier, but this difference is not significant (p = 0.11). When the four tests of this section are corrected for their number (Holm), none of the differences is significant (smallest p = 0.12). The gain comes from the empty world, with 5.0 against 4.2 answers. In the world with the poles the result depended on the edge rule. There the left side of the barrel's box lay between 0 and 4 % of the picture's width, around the limit of 2 %. In two of the five sweep runs the box counted as complete, and the goal was accepted from the first view without any search.

Table: Search effort in the successful runs (means). {#tbl:effort}

| Target | At the start | VLM answers, sweep / active | Time to goal (s), sweep / active |
|---|---|---|---|
| Red box | centre of the image | 2.0 / 2.0 | 115 / 115 |
| Green box | at the right edge | 4.0 / 4.0 | 213 / 223 |
| Blue barrel | at the left edge | 4.7 / 3.7 | 248 / 202 |

With 50 s per answer, one answer is worth 50 s here. With the Jetson's VLM, which answers in about 5 s, the series was flown again, and over all its runs both searches needed practically the same number of answers (Section @sec:stage2). The five runs of a case also start from the same place, see nearly the same picture and ask a VLM that has no randomness. The tests above therefore describe these six scenes, not searches in general. A world in which targets can be behind or far to the side of the drone says more. It was flown later with the program of the real drone (Section @sec:directions). There the active search needed half the time of the sweep.

## Failure analysis {#sec:simfail}

The three failures and the two close passes have two kinds of cause: a depth that belongs to something in front of the target, and disturbances of the simulation on the overloaded laptop. Figure @fig:failures shows the two weaknesses of the design that this section discusses.

- **Occlusion inside the box (2 runs: sweep, green box; active, red box).** The pole stood in front of the target inside the VLM's box, the median depth in the box was the pole's, and the drone "arrived" 5.8 m and 7.3 m short of the target. In both runs the first usable answer had the right depth (10.3 m and 11.4 m). The next two had the pole's (5.6 m and 5.8 m), agreed with each other and won the vote of the consensus rule. The edge rule only covers boxes at the image edge. Possible fixes: take the farther of two depth clusters in the box, or check that the depth agrees with the size of the box.
- **No free way around (1 run: sweep, barrel).** At the pole none of the directions within ±30° was free for 2.5 m, and the drone stayed stopped until the time limit. Stopping is the safe outcome, but the mission fails. This is the run in which the drone had been thrown upwards and aside during the search. It set off 1.3 m away from its starting point and so met the pole on another line than the one the world was built for.
- **Close passes (sweep, green box: 0.04 m propeller clearance; sweep, red box: 0.23 m).** In both runs the closest point lies inside the go-around, 0.2 s and 2.0 s after it began, and both follow a timing fault of the simulation. In the first run the depth pictures reached the guard about 1.8 s late. The distances it used fit the drone's path only when they are shifted by this time: the difference is then 5 cm, without the shift 1.7 m. The go-around therefore began when the pole was already beside the drone. The time stamps did not show it, probably because the simulator's clock reached the program late as well. In the other 59 runs with poles, of this chapter and of stage 2, the pictures were at most 0.3 s late. In the second run the depth stream had stopped for about a second. The drone then covered 1.4 m per second at a commanded 1.0 m/s, probably because the simulator was catching up, and the guard had less time to react. A clearance of 0.04 m is below the accuracy of the position, so a touch cannot be excluded in the first run.

Over all obstacle runs, the median propeller clearance was 0.53 m (sweep) and 0.59 m (active). The difference between the searches here is chance: it depends on the go-around, not on the search.

The go-around has no memory of an obstacle that has left the camera's view. This is a weakness of the design, but no flight of the simulated series showed it: in 57 of the 60 runs with poles (this chapter and stage 2) the closest point lay inside the go-around, not after it, and the other three are the failed runs above. A short memory of what has left the view would remove it. The flight program of the real drone has one (Section @sec:safety), because in PX4's own simulator the corner was cut (Section @sec:flightprogram). For the real drone the late pictures matter as well: a picture has to be judged by the time at which the camera took it, not by when it arrived.

![Two weaknesses of the design, drawn from above. (a) The pole inside the VLM's box gives a goal in front of the pole; this happened in two runs. (b) After the side-step the pole is outside the camera's view and the drone could cut the corner; this did not happen in the flights of this chapter.](figures/fig_failures.png){#fig:failures width=90%}

## Threats to validity

- **Perfect depth.** Gazebo's depth image has no noise, no holes and no reflections. The real RealSense will be worse, especially on thin poles, dark or shiny surfaces and at short range; this is measured in stages 3, 4 and 8 of the deployment plan.
- **Camera geometry.** The simulated depth camera sees 73° horizontally; the real D435i sees about 87° and works best between about 0.3 and 3 m [@intel_d435i]. The go-around angles were chosen so that the middle of each corridor stays inside the narrower simulated view. The corridor's outer side does not (Section @sec:safety).
- **VLM latency.** About 50 s per answer is unrealistically slow. It makes searches long and favours the search that needs fewer answers. The series with the Jetson's VLM (Section @sec:stage2) removes this limit. The guard does not wait for the VLM in either series.
- **Heading.** PX4's heading in these simulations is about 6° off (3–8°), in both series and in every run. This was found by comparing the direction of the VLM's boxes with the known places of the objects. It shifts every goal sideways, by about 0.9 m at the distances used here. The real drone flies without a compass and takes its heading from the visual odometry, so its error will be a different one. How accurate the goals are on real data is measured in stage 4.
- **Simple scenes.** Four objects with distinct colours on a flat plane, one pole per path. The VLM had an easy task, and similar objects can be harder: on drone photographs it found about 70 % of the targets per answer (Chapter 4), on real objects in the lab 104 of 105 (Section @sec:stage3).
- **The target always exists.** In all 120 flights of this chapter and of stage 2 the named object was in the world. Only 15 pictures did not show it, and the VLM answered "not found" to all of them. What the stack does when the object is missing was tested afterwards in twelve flights: it invented nothing (Section @sec:stage2c).
- **Sample size.** Five runs per case can show large differences only. The success rates of the two searches cannot be told apart, and no difference in search effort stays significant after correcting for the number of tests.
- **Simulator artefacts.** Several harness problems were found and fixed during the work; earlier series affected by them were discarded and are not reported. Three of the 60 runs of the final series were still visibly disturbed by the simulator: one failure and both close passes. In stage 2, with the simulator on a faster computer, the same flight code flew 60 runs without such a disturbance, and its closest pass was 0.40 m.
