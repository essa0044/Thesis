# Older versions of the plan: what was changed, and why

Newest first. The present plan is `docs/PLAN.md`; changes since the evening of 27 Dec 2026 stand at its end.

- 27 Dec 2026 (afternoon): **the active search is now the default of the flight program.** With the object anywhere around the drone it needs half the time of the sweep (33 s instead of 65 s, 360 simulated flights,
  Report 18.9). With the object in front only, the two hardly differ. So the carried missions (step 5) and the lab flights (step 12) begin with the object in front, at the side and behind.
  The whole list of failures was flown a second time, with the active search: 334 flights together, 328 as expected (Report 18.7). New: in one flight the motors did not stop after the landing. PX4 had
  neither a position nor a barometer (the simulated one had failed by itself) and did not notice the ground. On the real drone this needs two failures at once, and only a person can then stop the motors.
  After 12 s the program now says that the motors are still on, and that the emergency stop in QGroundControl is to be used if the drone stands on the ground.
- 27 Dec 2026 (noon): **"not found" is in the flight program, and every view of the search costs one answer again.** When every direction was in two pictures without the object, the drone says so and lands (`--looks 2`).
  Flying it on the workstation showed an older fault: PX4 turns on a little after a turn, to 5 degrees past the wanted heading, just more than the tolerance, so every view cost two VLM answers instead of one. Corrected.
  Steps 2, 3 and 5 need no tripod, no cart and no helper any more: one board, laptop over the hotspot, and the phone reads the orders aloud (Essa's camera cable is 30 cm long).
- 27 Dec 2026: **stage 2c is flown and evaluated (step 1 done)**, correction 17 is closed: Chapter 6 has a new section and the numbers in the table of the two pipelines, Chapters 0, 1, 5, 7 and 8 one
  sentence each. New: `neurodrone/scripts/compare_series.py`, `neurodrone/results/stage2c/` (Report 18.8). Seen on the way: the program has no rule for "the object is not here". In the 12 flights
  with a missing object the drone had looked everywhere after 64 s and went on turning until its time was up (180 s). A small change, not made yet: once around without a box -> land and say so.
- 26-27 Dec 2026 (night): **the flight program for the real drone is written (step 6) and the 26 corrections are in the thesis text**, after Essa's "do whatever you can". Everything goes over the
  one USB cable to the Pixhawk: no adapter, no MAVROS, one order less. New in step 3: the whole program carried by hand, without a drone, in January. "Kill button" is now called what
  QGroundControl calls it: `Disarm` on the ground, `Emergency Stop` in the air. Hovering means "back to the spot" again, with limits (section 3, rule 6). Behind it: 160 flights in PX4's own
  simulator with the unchanged program, most with something broken on purpose (Report 18.7, `neurodrone/results/sim_flight_program/`).
  **A checker who had not written the program read it before anything flies.** It found twelve points that 105 flights had not shown, because the simulated VIO was too good: after a loss the
  real one may begin again with another heading (the simulated drone then flew off with 3 m/s), it may be started tilted (the drone sinks) or on a table (it does not take off). All are corrected
  and flown again. New in step 2: 10 minutes that show what the real VIO does after a loss.
  **One of the next 129 flights came within 0.24 m of a pole** (ten times the sensor noise; the propellers reach 0.42 m): the pole had left the camera's view while it was still beside the drone. The guard
  now remembers for 10 s what has left the view (section 3, rule 9). On the way it turned out that PX4's simulator gives every flight the same sensor noise; now every flight has its own,
  and the 36 flights with strong noise behind the tables of 26 Dec were flown again (section 3 has the new numbers: PX4's own settings are less bad than they looked, ours better). With little and
  medium noise the pole was passed at 0.8 m or more in 20 of 20 flights, with ten times the noise one of 10 still came too near: the hover test in step 10 therefore decides whether the drone may fly near
  anything.
  **Chapter 2 has a more precise gap statement:** a paper of 18 Dec 2026 (SARA-3D, arXiv 2612.30970) runs the text part of our model on our Jetson on an indoor drone, but with a map made
  beforehand on a server and with motion capture. "The first with a model of this size on the Orin Nano" can no longer be said; "the first whose VLM looks through the drone's camera on this board,
  with the position from the same camera" still can (search of 26 Dec, `docs/related_work/onboard_vio_and_vlm.md`). **The paper with the most in common is SkySearcher** (Padua, arXiv 2611.34485, Nov 2026):
  our VLM, our frame, our camera, an active search; but a Jetson with twice the memory, GPS, and a person who flies the drone. The supervisor may know it: read it before you talk to him.

- 26 Dec 2026 (afternoon): **plan rewritten** after Essa's question how the VIO and the VLM share the Jetson and what a late VIO does. New: the steps in 3-4 sentences each, the
  build states with the propellers, the dates counted from the day the kit arrives, the VIO/VLM rules. Behind it: 125 flights in PX4's own simulator (Report 18.6,
  `neurodrone/results/sim_vio_gaps/`), a check of the whole thesis text against the raw files (`docs/TEXT_CORRECTIONS.md`), a look at what others fly with
  (`docs/related_work/onboard_vio_and_vlm.md`). Code: dead-man's switch and indoor origin in `vehicle.py`; `px4_params.py` with `--profile failsafe`, `--cam`, `--fence`; the VIO at 60 instead of
  90 pictures/s, without map, with a longer motion-sensor queue (untested on the Jetson); `vio_load_test.py` measures lag and drift; the guard bench writes how much of the picture was measured.
  Corrected: the first hover does **not** need a gamepad or remote control (said on 26 Dec at noon): PX4's own take-off, hold and landing worked on the VIO alone in the simulator.
  The milestones M1-M7 of 7 Dec are replaced by section 4.

- 26 Dec 2026 (later): **the flights run without Wi-Fi** (Essa): everything needed is on board; a link is only for
  starting and for fetching logs, and the Wi-Fi is switched off before take-off as evidence. Only the telemetry radio for
  the kill button stays on. Stage 2c is one command now: `neurodrone/sim/stage2c.sh start` (A: 60 runs with a fast GPU,
  same settings as 7 Dec; B: 60 runs with the flight code of 22 Dec; C: 12 runs with absent targets).
  First try 26 Dec 12:41: another job of Essa's was using the workstation's GPU, Ollama put 3 % of the model on it (16.6 s
  per answer); nothing flown. The script now waits until the GPU has been free for 10 minutes.

- 26 Dec 2026: **no access to the lab workstation from 15 Jan 2027.** Nothing on the drone needs it: the Windows laptop
  takes over as the Jetson's screen, as ground station (QGroundControl + telemetry radio) and, if needed, for the
  simulator (it flew the 15 Nov series; with the VLM on the Jetson its small GPU only draws Gazebo). The Jetson gets its
  internet over Wi-Fi (jetson/README.md, "Without the workstation").
  **To do on the workstation while it is there (lab days 7-14 Jan), in this order:**
  1. stage 2c, pipeline B in simulation: the only job that needs its fast GPU (RQ3); unattended, can run beside the
     Jetson tests;
  2. simulation with the changed guard (`--guard-confirm 2`), with `--vlm-when search`, and with an absent target;
  3. copy what exists only there to an external disk: `~/ssd_backup`, `~/stage3_vlm`, `~/stage3_guard`, the VLM
     pictures of stage 2 (not on GitHub), and the Windows side's benchmark folder;
  4. the image of the Jetson's SD card (item 9), onto the external disk, not the workstation;
  5. test the laptop link, the Jetson's Wi-Fi, and QGroundControl with the radio on the laptop.

- 22 Dec 2026 (rule, Essa): **the VIO has priority; the VLM may answer later but never at the VIO's cost.** Kept in three
  layers: processor cores and memory (`jetson/vio/nd_priority.sh`), GPU (`neurodrone/vio_gate.py`: no VLM call while the
  VIO is weak, a running call is cut off), flight (`--vlm-when search`: no VLM call once the goal is confirmed). A Jetson
  has no GPU priority setting (NVIDIA forum; the default driver gives equal ~1 ms slices, arXiv 2406.05221), so only the
  third layer is a full guarantee in flight: **the first flights use `--vlm-when search`**, whatever stage 6a shows.
  The flight program takes the gate already; it gets the VIO's poses from the ROS 2 camera class still to be written.

- 22 Dec 2026 (later): **no motion capture** (Essa's decision), neither for flying nor as a reference. The drone's own
  movement comes from the VIO; fallback if the VIO fails: the H-Flow optical-flow sensor. Accuracy is measured with floor
  marks and a tape (`vio_check.py drift`, `vio_load_test.py`).

- 22 Dec 2026: **stage 6a added and moved to the first lab day in January, before the assembly:** VIO + VLM non-stop on
  the Jetson with only the camera (`vio_load_test.py`, jetson/README.md "Stage 6a"). If the VIO slows down, the VLM
  takes turns (`sim_mission.py --vlm-when search`: no calls once the goal is confirmed). `GuardConfirm` was so far only
  in the bench and replay tools; it is now in the flight program too (`--guard-confirm 2`). The simulation series of
  15 Nov and 7 Dec flew without it: repeat a short series in the simulator before the first flight.
  `nd_vslam_realsense.py`: the colour profile had a parameter name the 4.51.1 driver ignores; fixed.
  Still to write: a camera class reading colour and depth from the ROS 2 topics (the VIO owns the camera).
  Status: no recordings (stage 4) or assembly in the repository since 11 Dec; M1 (18 Dec) is open.

- 11 Dec 2026: stage 3 done, passed with limits (Chapter 6 @sec:stage3, Report 18.5, results/jetson/stage3/report.md).
  Guard: 2-pictures-in-a-row confirmation added (GuardConfirm). Edge test dropped from the write-up (set-up flawed;
  the blind spot is shown by geometry); TTC test at 1 m/s run 11 Dec evening. For stage 5: align depth only for VLM frames and run the guard on raw depth (87 deg, removes the
  side blind spot below 1.14 m); goal distance from a near percentile in the box; unique target names.

- 10 Dec 2026 (later): flights in the lab's dedicated fly zone; no RC transmitter planned (Essa: control from the PC).
  Stop path independent of the Jetson: QGroundControl on the PC over a telemetry radio pair (Pixhawk TELEM1),
  its Kill button (decided 10 Dec; the lab has no RC requirement). The X500 V2 kit ordered (item 1) includes a SiK
  Telemetry Radio V3, 433 MHz (EU-legal): nothing extra to buy. Propellers stay off through stage 5; fitted for the first hover (stage 6). Camera mount ordered, screws available.
  Stage 3.2 done (7 of 12 set-ups, enough: every object at every distance and lane). Code still to write for stage 5:
  RealSense camera option in the mission program, a bench mode (OFFBOARD without take-off), failsafe test logging.

- 10 Dec 2026: stage 3.1 depth accuracy ends with the 9 Dec data (0.5-2 m usable after the 6 cm floor-mark offset).
  No far-range (3-6 m) depth test: the guard stops at 1.2 m (time-to-contact 2 s), so the range it acts on is
  covered; beyond 2 m the thesis cites the D400 datasheet. Stage 3.2 uses the lab objects (black box, cardboard box,
  chair; "the yellow ball" absent) in 12 arrangements, distances read from the floor marks.

- 8 Dec 2026: route 1 done (firmware 5.13.0.50, container built, IMU at 200 Hz, axis convention confirmed). The
  container has no pyrealsense2 module, so stage 3 runs on the host with `--no-imu`; IMU for our own tools later via ROS.

- 7 Dec 2026: first version (after stage 2a).
- 7 Dec 2026: USB-to-serial adapter moved from "arrange now" to "only if the free ways fail" (stage 6).
