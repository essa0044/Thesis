# System Design {#sec:design}

This chapter derives the requirements of the perception module (objective 1), describes the hardware and the software architecture, and explains each module and the data flow between them. The same modules are meant for the simulation (Chapter 5) and the drone (Chapter 6); only the source of the camera images and the connection to the flight controller change. So far the complete program has flown only in simulation, and parts of it have run on the Jetson.

## Requirements

**Mission.** The drone takes off, receives a target in plain language ("the red box"), finds the target, flies to a point about 1.5 m in front of it at a fixed altitude and lands. It must not touch obstacles on the way, and it must stop rather than fly blind when it is unsure.

**Functional requirements.**

- F1: Open-vocabulary goal selection: the target is named in free text, not chosen from a fixed list of classes.
- F2: A 3-D goal from the camera: the image position of the target and its distance must give a point in the drone's local frame.
- F3: Robustness to wrong answers: a single wrong or invented detection must not send the drone anywhere.
- F4: Search: if the target is not in view, the drone must look for it.
- F5: Obstacle safety independent of the VLM: obstacles in the flight direction must stop or divert the drone within a few control steps, whatever the VLM is doing.
- F6: Fail safe: missing, frozen or late depth images must stop the drone. When the position, the link or the flight program is lost, the drone must land by itself, without help from the Jetson.

**Non-functional requirements.**

- N1: Everything runs on board an 8 GB embedded computer (no network needed in flight).
- N2: The VLM may be slow (one answer every few seconds); the control loop must not wait for it (20 Hz).
- N3: Standard, replaceable parts: PX4 flight controller, MAVLink, an off-the-shelf RGB-D camera.
- N4: Indoor operation: no GPS; the position comes from the camera (visual-inertial odometry, Chapter 6).
- N5: Reproducibility: the same modules in simulation and on the drone; every run logged.

## Hardware

Table: Hardware of the quadrotor. State of 26 December 2026: the Jetson with its storage and the camera are in use; the X500 V2 kit is ordered and has not arrived yet. {#tbl:hardware}

| Part | Model | Role |
|---|---|---|
| Airframe and flight controller | Holybro PX4 Development Kit X500 V2 with Pixhawk 6C, M10 GPS | 500 mm quadrotor; PX4 keeps the drone stable and executes velocity setpoints |
| Companion computer | NVIDIA Jetson Orin Nano Super Developer Kit, 8 GB (67 TOPS) | runs the VLM, the perception and safety code and the visual-inertial odometry |
| Storage | Lexar NM620 2 TB NVMe SSD; 32 GB microSD card | models, containers, data and logs; operating system |
| Camera | Intel RealSense D435i | RGB image for the VLM, depth image for the 3-D goal and the guard, IMU for odometry |
| Camera mount | Holybro depth-camera mount for X500 V2 | forward-looking camera |
| Battery | Gens Ace 4S 5000 mAh LiPo (XT90, with XT90→XT60 adapter) | flight power; the Jetson is fed from the power distribution board (XT30 lead, 5.5 × 2.5 mm barrel plug) |
| Link | USB-A to USB-C cable | commands and visual positions from the Jetson to the Pixhawk 6C (MAVLink) |
| Stop path | SiK Telemetry Radio V3, 433 MHz (part of the kit), and QGroundControl on a laptop | arming and emergency stop without using the Jetson; there is no remote control |

The Jetson Orin Nano was chosen because it is the smallest NVIDIA module with a GPU that runs the CUDA-based VLM runtimes and the NVIDIA visual-odometry library, at a mass and power a 500 mm quadrotor can carry; Section @sec:edge compares it with other edge computers. The RealSense D435i gives aligned RGB and depth and an IMU from one USB connection.

## Software architecture {#sec:arch}

The stack is split by speed (Figure @fig:arch). PX4 on the Pixhawk runs the attitude and velocity controllers at hundreds of hertz. The companion computer runs the mission code, also called the flight program below: a **control loop at 20 Hz** that reads the vehicle state and the newest depth image, steers towards the current goal, checks the path with the depth guard and sends a velocity setpoint; and a **VLM worker** in its own thread that takes a picture, asks the VLM, and turns the answer into a goal candidate. The VLM never commands the drone directly: it only proposes goals, and the control loop decides what to send.

![Software architecture and the two deployment pipelines. Pipeline A runs everything on the companion computer; in pipeline B the RGB stream goes to a ground station that runs the VLM and returns goal candidates, while the depth guard and the control loop stay on board. In simulation, Gazebo provides the camera images and the vehicle physics in place of the real hardware.](figures/fig_architecture.png){#fig:arch width=100%}

**Pipeline A — everything on board.** Camera → companion computer (VLM, 3-D goal, search, guard, control) → MAVLink → PX4. No network is needed; the VLM's speed is limited by the companion computer.

**Pipeline B — VLM on a ground station.** The RGB stream is sent to a ground station (for example as an RTSP video stream), which runs a larger or faster VLM and returns goal candidates over the network. The depth guard and the control loop stay on board, so a slow or broken link only delays the goal, not the safety layer. Pipeline B allows larger models but depends on a radio link and adds its latency.

The thesis implements pipeline A as the target design. The simulation set-up is a form of pipeline B: the VLM runs in Ollama on the Windows host and the mission code in the Linux environment of the same laptop, connected over a local network socket (Chapter 5).

## Perception: from a sentence to a 3-D goal {#sec:perception}

**2-D grounding.** The VLM receives the RGB image, scaled so that the longest side is 896 px, and the prompt:

> Mission target: *the red box*. Look at the image. If the target is visible, give its bounding box in normalised image coordinates (0,0 = top-left, 1,1 = bottom-right) as [x1, y1, x2, y2]. If it is not visible, say found=false. Reply with ONLY JSON, either {"found": true, "box": [x1, y1, x2, y2]} or {"found": false}.

Requests use temperature 0 and at most 128 output tokens; "thinking" modes are switched off (Chapter 4 shows they make grounding worse and many times slower). A tolerant parser reads the first JSON object and accepts the coordinate conventions the models actually use (Qwen3-VL answers in 0–1000 rather than 0–1).

**3-D goal.** The centre of the box gives a viewing ray of the RGB camera; the median depth inside the central half of the box, read from the depth image at the same ray angles, gives the distance. With the camera's mounting offset and the drone's position and attitude at the moment the picture was taken, this gives the object's position in the local NED frame. The goal is the point 1.5 m short of the object on the horizontal line from the drone, at the mission altitude.

**Edge rule.** A box that touches the left or right image edge is not turned into a goal: the object is cut off, the box centre is not the object's centre, and the depth inside the box may belong to something in front of it (Chapter 5 shows such a case). The search treats it as a hint to turn instead.

**Consensus.** A goal is accepted only when two of the last three answers give goals within 1.5 m of each other; "not found" answers count as votes. A single wrong answer therefore cannot move the drone. The rule removes only errors that change from picture to picture, however. The best small model draws a box for about half of the drone targets that are not in the picture. When it was asked several times about the same scene, two of three answers still agreed on such a box in 49 % of the cases, against 51 % for one answer (Chapter 4). Invented objects therefore remain an open risk. VLN on the Fly [@tayar2026vln] uses a similar rule with three consecutive agreeing predictions. Once accepted, the goal is a fixed point in the room. In the simulated flights later answers could still replace it by agreeing on a new point; on the drone the VLM is not asked again once the goal is confirmed (Section @sec:viofirst).

## Search {#sec:search}

While no goal is accepted, the drone searches by **turn, stop and look**: it turns to a heading, holds still until the VLM has answered for a picture taken after the turn ended, and moves on only if that answer finds nothing. Holding still matters because one answer takes seconds: a drone that keeps turning has looked elsewhere by the time the answer arrives, and two answers never agree. During the search the drone also holds its mission altitude actively.

- **Sweep (baseline).** A fixed list of headings around the start heading: 0°, +30°, −30°, +60°, −60° … 180°.
- **Active search.** A belief over 36 directions (10° each, uniform at the start) is updated by every answer. "Not found" multiplies the directions inside the camera's 69° view by 0.3 — not zero, because the VLM sometimes misses targets. "Found" moves 80 % of the belief to the direction of the box and turns the drone to centre the box, so the confirming answer comes from a different picture. The next view, when nothing is found, is the heading whose view holds the most belief, minus 0.15 per 180° of turning; the view just seen is skipped. This is a simple form of active perception [@bajcsy1988active; @aloimonos1988active]: the sensor is moved to where the next answer is expected to be most informative.
- **Once around (for comparison).** A fixed list that goes to the right in steps of 55° and then a second time between the first views. It was added for the comparison in Section @sec:directions.

The active search is the default of the real drone's program, because it was the fastest when the object can be anywhere (Section @sec:directions). There the next picture is taken 0.5 s after a turn has ended, because the drone turns on a little after the order to stop.

**When the object is not there.** The program counts for every direction in how many pictures the VLM answered "not found". When every direction was in two of them, the drone says that the object is not there and lands. With the sweep this takes the twelve views of one round, with the active search about eleven. A picture that shows the object, even cut off or without a usable depth, sets the directions in it back to zero. This rule was added after stage 2c (Section @sec:stage2c). The series flown in Gazebo did not have it: there the drone searched until its time was up.

## Safety layer: depth guard and go-around {#sec:safety}

The safety layer uses only the depth image and runs in every control step.

**Depth guard.** The depth image is sampled at about 320 columns, whatever its size: every second pixel in simulation, every fourth of the 1,280-pixel image of the real camera, and the rows in the same way. Each sample becomes a 3-D point. The points are rotated by the drone's roll and pitch into a level frame, so that a drone tilting forward does not see the floor in its path. The guard takes the points inside a horizontal corridor of radius 0.8 m around the commanded flight direction (the propeller tips reach 0.42 m from the centre of the simulated X500 with its 13-inch propellers, and 0.38 m with the 10-inch propellers of the real kit) and uses the 8th-closest of them as the obstacle distance, so that single noisy pixels do not count. The motion is blocked if the obstacle is closer than 1.2 m or would be reached in less than 2 s at the commanded speed. Since the tests with the real camera, a block must be seen in two depth images in a row, because stray points in a single image had caused a false stop (Section @sec:stage3). The series of Chapter 5 and stage 2a were flown without this confirmation, part B of stage 2c with it.

**Go-around.** If the straight path is blocked, the guard tests corridors turned by 10°, 20° and 30° to either side, and the drone flies the first one that is free for 2.5 m at 0.5 m/s, keeping its nose towards the goal. It keeps that direction for 2 s after the straight path is free again, then flies to the goal. If no direction is free, the drone stays stopped. The go-around has no map: in the simulated series it knew only what the camera saw in the current image.

On the real drone, which flies slower, this go-around begins earlier: as soon as something in the way is nearer than 2.5 m, but not for anything that stands behind the goal. At 0.5 m/s the guard lets the drone come to 1.2 m before it blocks, and from there no corridor turned by at most 30° passes the obstacle at 0.8 m, because 1.2 m × sin 30° is only 0.6 m. In the simulator the drone then stood in front of the pole for good (Section @sec:flightprogram). In the simulated series, flown at up to 1 m/s, the time-to-contact rule blocked at 2 m, where a way round is left.

The guard of the real drone also remembers. The camera looks forward only, so an obstacle that the drone flies around leaves the image while it is still beside the drone, and the way to the goal then looks free. In PX4's simulator, with strong sensor noise, the drone cut the corner in this way and passed a pole at 0.2 m, nearer than its propellers reach (Section @sec:flightprogram). The flight program therefore keeps for 10 s the places where two images in a row showed something at the drone's height and nearer than 2.5 m. The places are cells of 10 cm in the ground plan, and inside a corridor they count like something the camera sees now. Where the current image has measured, it alone counts. This is a short memory and not a map: after 10 s a place is forgotten, and all of them at once when the visual position jumps.

One gap is left. The middle of each corridor lies inside the depth camera's view, but its outer side does not. With the simulated camera, which is 73° wide, the outer edge comes into view only from 1.6 m ahead at 10°, from 2.7 m at 20° and from 7.0 m at 30°. What the camera does not see counts as free. The same holds for pixels without a depth value, for example on a plain wall when the dot projector is off. For the real drone the guard has therefore been given a further rule: it also blocks when less than a fifth of the way ahead has been measured. It has been tried in the simulator (Section @sec:flightprogram), but not yet with the camera.

**Stale and frozen depth.** A depth image older than 0.5 s counts as missing, and missing depth blocks all motion. The age is the larger of the time since the image arrived and, in simulation, the simulation time since it was taken (image time stamps against the world clock). A depth image that has not changed while the drone moved more than 0.5 m counts as frozen and is treated as missing too. Both checks were added after they were needed in simulation (Chapter 5). They did not catch every case: in one simulated flight the depth images were 1.8 s late although their time stamps looked fresh (Section @sec:simfail). On the drone an image is therefore judged by the time at which the camera took it, which the RealSense reports with every frame.

## Control and the PX4 interface

The mission code talks to PX4 [@meier2015px4] through MAVSDK [@mavsdk] (MAVLink). It arms the drone, takes off to 2 m, switches to OFFBOARD mode and then sends a body-frame velocity setpoint (forward, right, down, yaw rate) every 50 ms. The steering law turns the drone to face the goal (at most 30°/s), flies forward at a speed proportional to the remaining distance (at most 1 m/s) once the heading error is below 30°, holds the altitude with a proportional term, and declares arrival within 0.5 m of the goal; after 3 s of hovering at the goal the drone lands. The telemetry streams the code uses (position, velocity, attitude) are requested at 25 Hz. In the lab the drone will fly lower and at most at 0.5 m/s (Chapter 6).

"Zero speed" does not keep a drone at its place. Every small error of the estimated speed moves it, and nothing brings it back. In the simulator the guard stopped the drone 1.3 m before a wall. It came to a stand at 1.0 m and then crept on to 0.5–0.7 m within 19 s (3 flights). When the drone has to stand still, the flight program therefore steers it back to one spot, with at most 0.5 m/s. This is the place where it comes to a stand by itself, 0.6 s times its speed further on (measured in the simulator); only if an obstacle ahead stopped it, it goes back to where the stop began. For the same reason an arrived drone counts as arrived until it is 0.8 m from the goal; before this rule, a little drift out of the 0.5 m circle made it set off again. After a loss or a jump of the visual position, and when the spot is more than 1 m away, it takes a new one, so that a wrong position does not pull the drone across the room.

PX4 keeps its own failsafes. If the setpoints stop, it leaves OFFBOARD mode and, with the settings chosen here, lands. The setpoints do not stop by themselves when the flight program hangs: MAVSDK runs as a process of its own and repeats the last command. The next section describes what is done about this. There is no remote control. A person arms the drone in the ground station program QGroundControl and can stop the motors there at any time with its emergency stop, over a telemetry radio that does not use the Jetson. The flight program begins the take-off only after the person has armed. As both orders take the same radio, a flight cannot begin without a working stop path.

## Rules for the visual position {#sec:viofirst}

On the drone the position comes from the camera, by visual-inertial odometry (VIO), and the VIO shares the Jetson with the VLM. A late answer of the VLM only costs time. A late or wrong position can send the drone to the wrong place. The VIO therefore always goes first. The following rules were set between 22 and 26 December 2026; Sections @sec:viogaps and @sec:flightprogram show the measurements behind them.

1. **The VIO goes first.** The VLM server may use only two of the Jetson's six processor cores, at low priority. On the GPU this is not possible: NVIDIA's driver gives all programs equal turns, and changing this would need a modified driver [@wang2024gcaps]. The flight program therefore starts a VLM call only while the VIO delivers at least 45 of its 60 positions per second without a gap of more than 0.1 s. When the VIO falls below this, a running call is cut off.
2. **The VLM is asked only while the drone hovers or turns on the spot.** Once the goal is confirmed it is not asked again, so during the flight to the goal the VIO has the GPU to itself.
3. **After a loss or a jump of the position the goal is thrown away.** The goal is a point in the VIO's coordinates. If these have shifted, the point is wrong. The drone stops and searches again. As a loss counts: no position for 0.5 s, tracking reported as lost, or a jump of more than 0.3 m. The new search begins when the VIO has been good for 1 s.
4. **The VIO's coordinates are compared with PX4.** The VIO counts from where its camera was when it was started: this is its zero, its "level" and its "straight ahead". NVIDIA promises the same coordinates only until the tracking is lost [@nvidia_cuvslam_h]. If the VIO begins again with another heading, PX4 takes over the new position at once but keeps its own heading, and every correction then goes in a wrong direction. The flight program therefore compares the VIO's heading and level with those of PX4, which come from its motion sensors. Before the take-off they may differ by 5° and 3°, in flight by 15° and 6°; beyond that the drone lands. The height is counted from the floor on which the drone stands at the take-off.
5. **Without a position the drone lands.** After 1 s without a position the flight program orders the landing, also when the VIO is not to be trusted for 4 s, has been lost for the fourth time, or is 0.5 m away from what PX4 believes for 1 s. If no program is left on the Jetson, PX4 lands by itself about 1.5 s after the last position or 1 s after the last command.
6. **Dead-man's switch.** The USB cable to PX4 belongs to a small second process, the link. It passes the VIO's positions on and lets the commands of the flight program through only while that program shows several times per second that it is at work. After 0.5 s of silence the link lets no command through any more and orders PX4 to land. The positions go on until the drone is down.
7. **Fence.** PX4 lands when the drone leaves a set distance from the take-off point or a set height.

Rules 2 to 7 have been flown in PX4's own simulator with the complete flight program (Section @sec:flightprogram). Rule 1 can only be tested on the Jetson. None of the rules has been tried with the real VIO yet. One case is not covered by any rule: a VIO that drifts away slowly without reporting it. The fence does not help there, because it uses the same wrong position. What remains against it are drift tests before the flight, a low speed and height, a closed fly zone and a person at the emergency stop. If the VIO turns out not to be good enough, the drone flies only what its position allows, and this is reported as a result. No second source of position is added.

## Data flow

Figure @fig:seq shows one cycle of a mission as a sequence diagram: which module sends which data to which other module. The control loop never waits for the VLM; the VLM worker publishes goal candidates and the latest answer, which the search and the control loop read in their next step.

![Sequence of one mission: data relayed between the camera, the VLM worker, the VLM server, the control loop (search, steering, guard) and PX4.](figures/fig_sequence.png){#fig:seq width=100%}
