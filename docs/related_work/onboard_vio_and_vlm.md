# Flying with the position and the language model on one small computer: what others did

Collected 26 Dec 2026 for the question "can the VIO and the VLM share the Jetson Orin Nano Super 8 GB in flight?". Papers read in full
text unless marked. Nothing here is in the thesis text yet; the corrections it asks for in Chapter 2 are listed in `docs/PLAN.md`.

## Short answer

- **Nobody we found has measured a camera-based position (VIO) and a VLM together on one Jetson in flight.** They take the position from a
  separate sensor (optical flow, LiDAR) or from motion capture, or do not say where it comes from. Short search (11 papers opened), so this
  suggests a gap and does not prove one.
- **The one measurement on our computer class is a warning:** a mapping program (RTAB-Map) and a VLM on an Orin Nano 8 GB slowed each other
  badly, and Qwen3-VL-4B did not even start next to it.
- **The VIO alone is cheap:** 6.2 ms per picture pair on average on the Orin Nano Super. The risk is not the average load but single slow moments.

## Who takes the position from where

| Work | Computer | Position in flight | Language/vision model | Real flights | What we take from it |
|---|---|---|---|---|---|
| [Adang 2025](https://doi.org/10.48550/arXiv.2509.18610) SINGER | Orin Nano 8 GB | small optical-flow + distance sensor (ARK Flow) wired to the flight controller; no VIO | CLIPSeg, 3 Hz, up to 12 Hz optimised; control loop 20 Hz beside it | 20 of 30 fully onboard, 23 of 30 with the heading from outside | a separate sensor cannot be starved by the model; no compass indoors |
| [Chen 2025](https://doi.org/10.48550/arXiv.2506.14009) GRaD-Nav++ | Orin Nano | needs height and velocity; the source is **not stated** | CLIP in every 10th step of a 25 Hz loop: step 30 ms without, over 120 ms with it | trained tasks 16 of 24, unseen 6 of 12 | protect the loop rate first: with their largest model the loop fell to 10 Hz and only 3 of 24 worked |
| [Tayar 2026](https://doi.org/10.48550/arXiv.2609.20191) VLN on the Fly | Orin NX, Pixhawk 6C, D435i | OptiTrack | Qwen3.5-2B, one question per 2 s, median 0.79 s | 13 of 15 | closest hardware to ours; it avoids our problem and names the outside position as a simplification |
| [de Oliveira 2026](https://doi.org/10.48550/arXiv.2607.11785) MIRA, its platform (passages only) | Orin NX | OptiTrack; VIO is future work because of its load and delay | - | - | one log: the flight controller reset its position with a gap of ~2 s, time stamps 554 ms off: **check the clocks** |
| [Zheng 2026](https://doi.org/10.48550/arXiv.2603.10682) OnFly | Orin NX 16 GB | LiDAR (Mid360) | Qwen3-VL-4B, 0.81 s per decision | yes | our model, twice the memory, no camera-based position |
| [Wu 2025](https://doi.org/10.48550/arXiv.2512.15258) VLA-AN | Orin NX 16 GB | not stated (the photos look like a LiDAR drone) | 0.49 s per inference | no counts given | keep flying a checked short path while the model thinks |
| [Rasul 2025](https://doi.org/10.48550/arXiv.2512.09343) | Orin Nano Super | Isaac ROS Visual SLAM, downward D435i | YOLO detector | only a prototype **without** Jetson and cameras | no proof that VIO and a detector fly together; first a stable airframe, then the electronics |

## What happens on one shared chip

- [Yun 2026](https://doi.org/10.48550/arXiv.2603.29627): RTAB-Map + VLM on an Orin Nano 8 GB (simulated world): map updates 0.96 -> 0.65 per second, processing
  779 -> 5065 ms, position error 0.14 -> 0.31 m, two crashes for lack of memory; Qwen3-VL-4B failed to start. With a map that stays small the
  slowdown disappeared (0.96 -> 0.95). We switch the map off altogether (`enable_localization_n_mapping: False`).
- [Yun 2026b](https://doi.org/10.48550/arXiv.2610.33574): models served through Ollama; without a limit on the map Linux ended the model or the map in every pairing.
- [Mei 2026](https://doi.org/10.48550/arXiv.2610.37307) EdgePace (not read in full): the cause of late camera work beside a language model is the shared memory bandwidth, not a lack of
  computing power; short breaks inside the model's answer cut the misses. Our break is coarser: no call, or cutting the call off.
- [Korovko 2025](https://doi.org/10.48550/arXiv.2506.04359) cuVSLAM: one stereo camera 640x360 at 30 pictures/s on the Orin Nano Super, 25 W: 6.2 ms per call, ~9 % of the GPU. Measured with
  nothing else running; the longest call is not reported. For drones with a RealSense they advise 60 pictures/s.

## What the VIO and PX4 do when positions fail to come

- NVIDIA's cuVSLAM documentation: when the pictures fail it goes on with the motion sensor for under about 1 s, then with constant speed for
  about 0.5 s ([concepts page](https://nvidia-isaac-ros.github.io/concepts/visual_slam/cuvslam/index.html), read as a summary).
- PX4's documentation asks for 30-50 positions/s and warns to mount the camera softly: vibration makes the position drift in flight although
  it was fine when carried.
- Forum reports (single cases): 1.8 s without vision and then a 1.19 m reset ([PX4 49524](https://discuss.px4.io/t/49524)); 10-15 m of drift within seconds after motion capture was
  lost ([PX4 11237](https://discuss.px4.io/t/11237)); covering a D435i on an Orin Nano made the pose jump to a random place ([NVIDIA 321329](https://forums.developer.nvidia.com/t/321329)).
- Our own numbers for this: `neurodrone/results/sim_vio_gaps/README.md`.

## Repeated search, 26 Dec 2026 (evening): does the gap still hold?

Databases: OpenAlex (semantic search "vision-language model onboard quadrotor Jetson visual-inertial odometry running on the same embedded computer", from 2024; keyword search
"Orin Nano" AND (vision-language OR VLM OR language model) AND (drone OR UAV OR quadrotor OR aerial), 10 hits), SciSpace (two questions: who runs VLM and VIO together in flight; what a language
model does to SLAM on the same Jetson), Lacuna (onboard VLM + VIO + real flight). Six queries, 20 hits read per query by title and abstract; the works below were read in the parts named.

| Work | What it is | Computer | Position | Read |
|---|---|---|---|---|
| **SARA-3D**, Chen et al., arXiv 2612.30970, 18 Dec 2026 | text part of Qwen3-VL-4B (4 bit, llama.cpp) plans a whole indoor flight from a 3-D map scanned before; asks back when unsure; 41 flights, 73.2 % | **Orin Nano Super 8 GB** (perception off board, features on an H100) | Vicon | Sections 3.1-3.3, 5, 5.5, 6, App. I. 6.2 of 7.6 GB; 22 tokens in 5.9 s, 42 tokens in 11 s; median plan in the flights 17.7 s |
| **AeroVLA+**, Xu et al., arXiv 2612.03001, 2 Dec 2026 | end-to-end model on Qwen3-VL-2B (8 bit, llama.cpp) on **X500 V2 + Pixhawk 6C**; 9 of 16 outdoor trials | Orin NX 16 GB, 0.85 s per inference | GNSS | platform and result sections |
| **VLN-AR**, Wu et al., IEEE T-RO, accepted 9 Nov 2026 (arXiv 2611.23930) | VLM + action network, RealSense D435/D455 | Orin NX, 4.1 s -> 0.49 s per inference | not found in the parts read | platform and deployment sections |
| **SkySearcher**, Vianello et al. (Padua, Zaragoza), arXiv 2611.34485, Nov 2026 | **our VLM (Qwen3-VL-4B), our frame (X500) and our camera (D435i, tilted down by 60 degrees)**: search from above with a map of probabilities; next view from coverage, hints and looking again. Simulation: 81.3 % of 107 searches (coverage alone 29.6 %, best other method 22.5 %). One real mission described (22 x 20 m, 5 m high), **a person flew the drone** to the proposed views | Jetson NX 16 GB, Pixhawk 4; time per answer not reported | RTK-GPS | abstract, method, experiments, ablation, real test (through a fetch tool's account of the full text) |
| OpenFlyV2, arXiv 2610.39287 | known; 48 % of 100 real trials on a DJI M30T | Orin NX, 10 Hz | the DJI's own | platform section |

Two more web searches at 22:40 ("quadrotor onboard Qwen3-VL Jetson Orin visual-inertial odometry indoor object search real flight 2026"; "vision-language model drone "Orin Nano" onboard "visual-inertial" GPS-denied
language-guided flight arXiv 2026") brought no further work of this kind; VLN on the Fly has meanwhile also appeared at IMAV 2026 (paper 3).

**Result.** Still no work found that measures a camera-based position and a VLM together on one Jetson in flight. The older sentence "no published drone runs a generative model of billions of parameters
on the 8 GB Orin Nano" is **no longer true** (SARA-3D); Chapter 2 now says what is still open: a VLM that looks at the camera images on this board, with the position from the same camera.
SkySearcher was found last, by the name of its first author: his master's thesis (G. Vianello, "Spatial Intelligence with Vision Language Models Onboard Drones", University of Padua, 2025, thesis.unipd.it)
could not be opened from here and is worth a look by hand. It is the work with the most in common with this thesis; what differs: twice the memory, GPS instead of the camera for the position, a person at the sticks, no
obstacles. The sentences of the gap still hold.
