# Discussion {#sec:discussion}

## RQ1: How onboard perception works, and what it depends on

The perception module that came out of this work has a clear division of labour. The VLM answers one narrow question — where in this picture is the described object — and does so slowly and sometimes wrongly. Everything that has to be fast or reliable is done by classical code around it: the depth image turns a box into a place, a consensus of answers filters out single wrong answers, the search decides where to look, and a depth guard checks the path in every control step, whatever the VLM is doing. This split is what makes a model with seconds of delay usable on a moving vehicle. It has one hole: a wrong answer that the model repeats passes the consensus.

The factors that decided whether the module worked were, in the order in which they appeared:

Table: Factors that determine whether onboard VLM perception works, with the evidence from this thesis. {#tbl:factors}

| Factor | What was found | Where |
|---|---|---|
| Model choice | 4B parameters at 4 bit were as accurate on drone views as 30B; the 2B found only 44 % of the targets, the 4B 69 % | Chapter 4 |
| Answer format | boxes beat region names; a "not found" option changes some models' behaviour strongly; thinking modes are harmful | Chapter 4 |
| Hallucination | the best small model invents an absent object in about half of the cases and mostly invents it again when it is asked again; two agreeing answers of three do not filter this (49 % accepted against 51 % for one answer) | Chapters 3, 4 |
| Latency and motion | an answer is about a picture that is already old; the drone must hold still while looking, and answers to pictures taken while moving must be discarded | Chapter 5 |
| Shared compute | VLM and rendering (on the drone: VLM and VIO) competing for one GPU stalled the VLM completely | Chapter 5 |
| Sensor freshness | depth pictures can freeze or lag while still arriving, once even with fresh-looking time stamps; the guard needs the time at which the picture was taken and a frozen-picture check, not just "the newest message" | Chapter 5 |
| Geometry of the box | depth inside a box can belong to an occluder; boxes at the image edge are unreliable | Chapter 5 |
| Memory | the model takes about 5.1 GB of the Jetson's 8 GB; about 1.7 GB are left for the odometry and the flight program | Chapter 6 |
| Position | a pause of the visual position does not upset the balance, but the believed position goes wrong, by 1–6 cm after 0.5 s and by 8–69 cm after 3 s; PX4's default settings do not always bring the drone down when the position is gone | Chapter 6 |

Several of these are not properties of the model at all but of the system around it, and most of them would not show up in a benchmark of the model alone. This is the main answer to RQ1: whether onboard perception works depends as much on timing, freshness and the handling of wrong answers as on the model's accuracy.

## RQ2: Which model

Qwen3-VL-4B-Instruct at 4 bit gave the best grounding on drone views of all models that fit an 8 GB computer (69 % at IoU 0.5 on RefDrone), with no measurable loss against 8- and 16-bit versions and no gain from models up to 32 B. Accuracy did not grow with size beyond 4 B on drone views. The time per image did: 0.38 s for the 2B, 0.57 s for the 4B, 0.83 s for the 8B and 2.5 s for the dense 32B on the workstation. The 30B, of which only 3 B parameters are active at a time, took 0.83 s, as long as the 8B. The likely reason for the limit on drone views is that small targets are limited by the number of image tokens the server gives each picture, not by the model's capacity: tiling the picture, which gives each target more tokens, raised the drone-view accuracy most (to 73 %), and zooming in on the first box raised it by 2–3 points. The larger models' real advantage was in saying "not found" correctly (66–72 % against 49 %). The consensus rule is no substitute for this, because the small model repeats its invention when it sees the same scene again.

On the Jetson the same model file was as accurate as on the workstation within what the test could show, and one answer took 4.7 s (stage 1). In simulation the mission worked with this delay (stage 2). No other model has been run on the Jetson, so it is open whether the smaller LFM3-VL with tiles would be the better trade there. RefDrone is the best available proxy, not the lab: its targets are cars and people seen from greater heights. In the lab the model boxed the right object in 20 of 21 camera positions (stage 3), but these were three objects in seven set-ups.

## RQ3: Deployment

The interfaces were chosen to be standard so that the same modules can run in simulation and on the drone: MAVLink and OFFBOARD velocity setpoints to PX4, an HTTP call to the VLM server, and camera images with time stamps. This has been shown only in part. The VLM, the camera and the guard have run on the Jetson, but the complete flight program has flown only in simulation, and no real drone has flown yet. A simulator shows only the failures that somebody has put into it. The first 105 flights of the real drone's program missed three dangers, because the simulated odometry never changed its coordinates; an independent check of the program found them (Section @sec:flightprogram). The VLM can run on board (pipeline A) or on a ground station (pipeline B) without changing the mission code, while the guard always stays on board. Given Chapter 4's result that larger models do not draw better boxes on drone views, pipeline A should lose little accuracy by running a small model, and it gains independence from the network. It pays with time: 4.7 s per answer instead of about 0.6 s. Pipeline B itself has not been measured yet; stage 2c does this in simulation.

The largest open risk is the position. The visual odometry replaces the motion capture used in comparable work, and it has to share the Jetson with the VLM. The flights in PX4's own simulator (Section @sec:viogaps) showed that a late position makes the drone's idea of its place wrong but does not upset its balance, and that the settings decide whether it comes down safely when the position is gone. Three questions remain for the staged plan: whether the odometry and the VLM run together on the Jetson (stage 6a), how far the odometry drifts (stage 6), and how good the goals and the guard are on real depth along the planned paths (stage 4).

## Sweep versus active search

The active search, which chooses the next view from the VLM's answers, was expected to save answers. It did so for one target in one world. The barrel starts on the side that the sweep looks at second. In the empty world the active search needed about one answer less for it, on both computers (4.2 against 5.0). In the world with the poles the result was mixed: fewer answers with the laptop, more with the Jetson, where the sweep often accepted the barrel from the first view because its box just passed the 2 % limit of the edge rule. In the laptop series no difference stays significant after correction for the number of tests, and over all 60 runs with the Jetson's VLM both searches needed practically the same number of answers (99 with the sweep, 100 with the active search). SkySearcher [@vianello2026skysearcher], which uses the same VLM, gained much from choosing its views: 81 % success in simulation against 30 % when it only tried to see new ground. It searches whole outdoor scenes with up to 50 decisions. Here the target is never more than a few turns away, which leaves little to gain.

The test was weak in both directions: five runs per case, simple scenes, and targets that are at most just out of the picture. The active search may show an advantage when targets lie behind the drone or far to its side. This was not tested. Turning to centre a target that is cut off has a second use that does not depend on the number of answers: a centred target gives a depth that the edge rule does not have to reject.

## Limitations

- **No real flight yet.** All closed-loop results are from simulation with perfect depth. In Chapter 5 the VLM was about ten times slower than on the Jetson; the 60 runs of stage 2 used the Jetson's own. The kit of the drone has not arrived yet, and the visual odometry has not been tested together with the VLM.
- **Invented objects.** The consensus rule does not filter an object that the model invents again and again. In all 120 simulated missions the named object was there, so the complete stack has never been tested against this. Twelve flights with missing objects are part of stage 2c.
- **Occlusion.** The depth inside a box can belong to something in front of the target. This caused two of the three failures in Chapter 5. In both the first usable answer was right and was outvoted by two wrong ones that agreed. A check inside the box (for example the farther of two depth clusters) is still missing; it was left out so that the reported series test one fixed design.
- **Limits of the go-around.** In the simulated series it forgot an obstacle that had left the camera's view, and it did not see the outer side of its corridors (Section @sec:safety). No flight of Chapter 5 failed because of this. In PX4's simulator, with strong sensor noise, the first weakness did show (Section @sec:flightprogram), and the real drone's guard now remembers for 10 s what it has seen; the second is still open. The third failure and both close passes of Chapter 5 followed disturbances of the simulator on the overloaded laptop (Section @sec:simfail).
- **Benchmark scope.** One prompt per model, with a system message that the drone does not send; RefDrone as the proxy for drone views; on the Jetson only Qwen3-VL-4B at 4 bit.
- **Statistics.** Five runs per case can detect only large effects. The runs of a case start from the same place and see nearly the same picture, and the VLM has no randomness. They repeat a few scenes and are not a sample of many. The same holds for the five answers per camera position in stage 3.

## Future work

The next steps follow from the limitations: the visual odometry and the VLM together on the Jetson, and the lab flights of the staged plan; the occlusion check and the obstacle memory; a protection against invented objects that does more than ask the same question again, for example a second look from another place or a model that says "not found" more reliably; and a richer test world in which targets can be behind the drone. Tiling the picture raised the drone-view accuracy in the benchmark. On the Jetson it would make every view without the target expensive: five answers of about 3.5 s instead of one. A faster runtime would have to come first.
