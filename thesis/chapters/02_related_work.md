# Related Work {#sec:related}

This chapter reviews what already exists: language-driven drone navigation (Section @sec:rw-vln), the perception approaches that run on drones today (Section @sec:rw-perception), the edge computers they run on (Section @sec:edge), what happens when the position and the language model share one chip (Section @sec:rw-shared), the grounding benchmarks and models (Section @sec:rw-grounding), depth-based obstacle avoidance (Section @sec:rw-avoid), active perception and object search (Section @sec:rw-search) and indoor state estimation (Section @sec:rw-state). Section @sec:rw-gap compares the closest works with this thesis and states the gap it addresses.

## Language-driven navigation for drones {#sec:rw-vln}

Aerial vision-and-language navigation began in simulation. AerialVLN [@liu2023aerialvln] provided city-scale scenes with natural-language routes, UAV-ON [@xiao2025uavon] open-world object-goal navigation with 1,270 targets in 14 Unreal Engine scenes, and FlySearch [@pardyl2025flysearch] tested whether VLMs can explore to find an object. In FlySearch the best model (Gemini 2.0 Flash) succeeded in about 42 % of the episodes against about 67 % for untrained humans, and small open-weight models scored near zero; typical failures were losing sight of the target, hallucinated objects and the lack of a consistent search strategy. Recent surveys name onboard deployment as an open problem [@xia2026vlnsurvey; @javaid2024llmuav].

Systems that have flown fall into three groups.

**VLM or LLM off board.** Most real-flight systems send the camera image to a ground computer or a cloud service. TypeFly [@chen2023typefly] lets an LLM write drone programs in a compact language to cut response time. See-Point-Fly [@hu2025spf] asks large commercial VLMs for a 2-D point in the image and turns it into a 3-D step for a DJI Tello, at about 1–3 s per query. VLFly [@zhang2025vlfly] runs CLIP and a LLaMA instruction encoder on a laptop GPU. AirHunt [@chen2026airhunt] queries a cloud VLM over 4G (more than 2 s, up to about 10 s per answer) asynchronously with an onboard frontier planner. Taking Flight with Dialogue [@lim2025takingflight] uses a Pixhawk 6C Mini and a Jetson Orin Nano on the drone, but its Ollama models ran on an RTX 3080 Ti ground workstation.

**Modular VLM on board.** VLN on the Fly [@tayar2026vln] runs a 4-bit Qwen-3.5-2B on a Jetson Orin NX with a Pixhawk 6C and a RealSense D435i — the same flight controller and camera as this thesis. The VLM picks one cell of a 3 × 3 image grid, the median depth in that cell gives a 3-D goal, three agreeing predictions are required, and EGO-Planner plans the path. OnFly [@zheng2026onfly] runs Qwen3-VL-4B (4-bit AWQ, TensorRT) on an Orin NX 16 GB with a depth camera and a LiDAR. SkySearcher [@vianello2026skysearcher] uses the same model on a Jetson NX 16 GB, on the X500 frame and with the camera of this thesis, to search from above for an object that is not yet in view (Section @sec:rw-search).

**End-to-end vision-language-action models on board.** OpenFlyV2 [@liu2026openflyv2] runs one model from image to waypoints on an Orin NX at 10 Hz; LiteVLA-H [@williams2026litevlah] runs a 256 M-parameter model on an AGX Orin at 19.7 Hz; VLA-AN [@wu2025vlaan] takes 0.49 s per inference on an Orin NX 16 GB, and so does VLN-AR [@wu2026vlnar] by the same group, in which a VLM plans and a small network steers. AeroVLA+ [@xu2026aerovlaplus] flies the airframe and flight controller of this thesis, an X500 V2 with a Pixhawk 6C. Its model, built on Qwen3-VL-2B, runs on an Orin NX 16 GB at 0.85 s per inference and reached the target in 9 of 16 outdoor trials with satellite positioning. These systems are fast but must be trained for the task, and their perception and safety cannot be inspected separately.

**Trained policies with a small vision-language encoder, on the Orin Nano.** Two systems fly drones by language on the same small computer as this thesis. SINGER [@adang2025singer] uses CLIPSeg, a small model that marks where in the image a phrase fits, and a trained control policy. On an Orin Nano 8 GB the model runs at up to 12 Hz beside the 20 Hz control loop. The drone completed 20 of 30 flights fully on board, and 23 of 30 when its heading was measured from outside. GRaD-Nav++ [@chen2025gradnav] runs CLIP in every tenth step of a 25 Hz policy, on an Orin Nano with a RealSense D435. It completed 16 of 24 flights with tasks it was trained on and 6 of 12 with new ones. CLIP and CLIPSeg compare an image with a phrase and are much smaller than a generative VLM, which answers in words. Both systems must be trained.

**A language model with a finished map, on the Orin Nano.** SARA-3D [@chen2026sara3d], published on 18 December 2026, is the only drone we found with a language model of billions of parameters on the 8 GB Orin Nano Super. It uses the text part of Qwen3-VL-4B, the VLM of this thesis, at 4 bit. This model does not look through the drone's camera. It reads a three-dimensional map of the room that was scanned before the flight and processed on a server, and it writes the waypoints of the whole flight while the drone hovers. The position came from motion capture, and 73 % of 41 flights succeeded. The planner took 6.2 of the 7.6 GB of memory and 5.9 s for a plan of 22 tokens; in the flights the median was 17.7 s. Chapter 6 finds similar values for the whole VLM on the same board: at most 5.9 GB and 4.7 s per answer.

## Onboard perception: detectors and VLMs {#sec:rw-perception}

Table @tbl:rw-perception compares how drone systems perceive their goal. Besides the small vision-language encoders named above, three families can be distinguished.

**Closed-vocabulary detectors (YOLO).** YOLO is the standard onboard detector: YOLOv8n runs at 52 frames per second on an Orin NX and 65 with 8-bit quantisation, while a Raspberry Pi 5 does not reach real time [@rey2025yolo]. Its limit is the fixed list of classes it was trained on.

**Open-vocabulary detectors.** YOLO-World [@cheng2024yoloworld] and Grounding DINO [@liu2023groundingdino] detect objects named in text. On an AGX Orin, NanoOWL takes about 10 ms and YOLO-World 26–46 ms per image; NanoOWL suits plain noun phrases, while YOLO-World copes better with longer referring expressions [@park2025openvocabedge]. Grounding DINO runs at 6.2 frames per second on the Orin Nano Super [@maheshwari2025jetpacksuper]. Follow Anything [@maalouf2023followanything] used open-set detection and tracking for a drone on a laptop GPU.

**Generative VLMs.** VLMs answer free-form instructions and can reason about relations ("the box next to the door"), but run at about one answer per second or slower. See-Point-Fly found it faster and more accurate to let the VLM also report the obstacles than to add a YOLO detector (1.08 s against 1.73 s per step, 88.8 % against 72.2 % success) [@hu2025spf].

Table: Perception approaches of drone systems. "Where" = where the model runs. {#tbl:rw-perception}

| Work | Computer | Perception | Where | Latency reported |
|---|---|---|---|---|
| VLN on the Fly [@tayar2026vln] | Jetson Orin NX | VLM (Qwen-3.5-2B, 4 bit): 3 × 3 grid cell + depth | on board | 0.79 s median |
| OnFly [@zheng2026onfly] | Jetson Orin NX 16 GB | VLM (Qwen3-VL-4B AWQ, TensorRT): pixel + depth | on board | 0.81 s per decision |
| SkySearcher [@vianello2026skysearcher] | Jetson NX 16 GB | VLM (Qwen3-VL-4B): box + confidence, projected onto the ground | on board | not reported |
| OpenFlyV2 [@liu2026openflyv2] | Jetson Orin NX | VLA (one model) | on board | 10 Hz |
| LiteVLA-H [@williams2026litevlah] | Jetson AGX Orin | VLA, 256 M parameters | on board | 51 ms per action |
| VLA-AN [@wu2025vlaan] | Jetson Orin NX 16 GB | VLA (one model) | on board | 0.49 s per inference |
| VLN-AR [@wu2026vlnar] | Jetson Orin NX | VLM + action network | on board | 0.49 s per inference |
| AeroVLA+ [@xu2026aerovlaplus] | Jetson Orin NX 16 GB | VLA on Qwen3-VL-2B (8 bit) | on board | 0.85 s per inference |
| SARA-3D [@chen2026sara3d] | Jetson Orin Nano Super 8 GB | text part of Qwen3-VL-4B (4 bit) on a map scanned before | planner on board, perception off board | 5.9 s for a short plan |
| SINGER [@adang2025singer] | Jetson Orin Nano 8 GB | CLIPSeg + trained policy | on board | CLIPSeg up to 12 Hz |
| GRaD-Nav++ [@chen2025gradnav] | Jetson Orin Nano | CLIP + trained policy | on board | 25 Hz policy, CLIP in every 10th step |
| Taking Flight [@lim2025takingflight] | Orin Nano (ground: RTX 3080 Ti) | LLM + VLM via Ollama (Gemma 3) | off board | not measured |
| See-Point-Fly [@hu2025spf] | DJI Tello + cloud | commercial VLMs: 2-D point | off board | 1–3 s |
| VLFly [@zhang2025vlfly] | laptop RTX 4070 | CLIP + LLaMA encoder | off board | 7–10 Hz control |
| AirHunt [@chen2026airhunt] | Intel NUC + cloud | cloud VLM + Grounding DINO + SAM 2 | VLM off board | > 2 s per VLM answer |
| Follow Anything [@maalouf2023followanything] | laptop GPU | open-set detection and tracking | off board | 6–20 frames/s |
| Rey et al. [@rey2025yolo] | Orin Nano / NX, RPi 5 | YOLOv8 | on board | 52–65 frames/s (Orin NX) |
| Park et al. [@park2025openvocabedge] | Jetson AGX Orin | NanoOWL, YOLO-World | on board (not flown) | 10–46 ms |
| This thesis | Jetson Orin Nano Super 8 GB | VLM (Qwen3-VL-4B, 4 bit): box + depth; depth guard | on board | 4.7 s (Jetson), 0.6 s (workstation GPU) |

## Edge computers: why the Jetson Orin Nano 8 GB {#sec:edge}

Table @tbl:rw-edge compares the computers used in the works above.

Table: Edge computers for onboard perception. AI performance in INT8 TOPS (sparse). {#tbl:rw-edge}

| Device | Brand | AI perf. | Memory | Power | Used for (in the literature) |
|---|---|---|---|---|---|
| Jetson Orin Nano 8 GB, Super mode | NVIDIA | 67 TOPS | 8 GB LPDDR5, shared CPU/GPU, 102 GB/s | 7–25 W | VLMs up to about 4 B at 4 bit, LLMs, Grounding DINO, YOLO [@maheshwari2025jetpacksuper; @nvidia2026trtedgellm; @rey2025yolo]; in flight: SINGER, GRaD-Nav++, SARA-3D [@adang2025singer; @chen2025gradnav; @chen2026sara3d] |
| Jetson Orin NX 16 GB, Super mode | NVIDIA | 157 TOPS | 16 GB, 102 GB/s | 10–40 W | onboard VLM drones: VLN on the Fly, OnFly, OpenFlyV2, VLA-AN, VLN-AR, AeroVLA+ [@tayar2026vln; @zheng2026onfly; @liu2026openflyv2; @wu2025vlaan; @wu2026vlnar; @xu2026aerovlaplus] |
| Jetson AGX Orin 32/64 GB | NVIDIA | 200–275 TOPS | 32/64 GB, 205 GB/s | 15–60 W | VLA models, open-vocabulary detectors [@williams2026litevlah; @park2025openvocabedge] |
| Raspberry Pi 5 | Raspberry Pi | CPU only | 2–16 GB | 5 V / 5 A supply | YOLO not in real time [@rey2025yolo; @raspberrypi2025pi5brief] |
| Raspberry Pi 5 + AI Kit (Hailo-8L) | Raspberry Pi / Hailo | 13 TOPS | Pi memory | – | CNN detection and segmentation only [@patuck2024aikit] |
| Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H) | Raspberry Pi / Hailo | 40 TOPS (INT4) | 8 GB on the board | – | LLMs of 1–1.5 B [@patuck2026aihat2] |
| ModalAI VOXL 2 | ModalAI (Qualcomm) | 15 TOPS | 8 GB | – | PX4 companion computer; no VLM use found [@px4_voxl2] |

The Orin Nano 8 GB in Super mode is the smallest and cheapest of these boards that runs a VLM of a few billion parameters on a GPU with CUDA and the llama.cpp, Ollama and TensorRT runtimes. The Raspberry Pi accelerators run CNNs or LLMs of about 1.5 B at most [@patuck2024aikit; @patuck2026aihat2]. JetPack 6.2's Super mode raised the Orin Nano from 40 to 67 TOPS and its memory bandwidth from 68 to 102 GB/s — the same bandwidth as the Orin NX — and bandwidth largely limits how fast a language model generates tokens [@maheshwari2025jetpacksuper; @shin2026smallvlmquant]. Its 25 W budget suits the X500's payload, and the Orin Nano was the most energy-efficient of the boards in a small-language-model study [@islam2025slmenergy].

The price is memory: the 8 GB are shared between CPU and GPU. NVIDIA's TensorRT Edge-LLM benchmarks list Qwen3-VL-2B on the Orin Nano 8 GB (190.9 ms prefill, 36.9 tokens/s), but Qwen3-VL-4B and 8B only on the Orin NX 16 GB (4B: 244.6 ms prefill, 31.2 tokens/s) [@nvidia2026trtedgellm]. These prefill times are for a prompt of 283 tokens, with the image encoder listed separately, so they cannot be compared directly with the times of Chapter 6. Community guides put about 4 B parameters at 4 bit as the upper limit of the Orin Nano [@adsahu2026orinnanoguide]. A 4-bit 4B model is therefore at the edge of what the board supports — which is why the thesis measures it there before flying (Chapter 6) and keeps a 2B-class fallback. The drones we found on which a generative VLM of billions of parameters looks at the camera images carry an Orin NX. On the Orin Nano we found SINGER and GRaD-Nav++ with their much smaller encoders, and SARA-3D, whose language model reads a finished map instead of images.

Two further findings from the edge literature matter for the design. On an AGX Orin, about 94 % of a small VLA's latency is the processing of the input (prefill), not the generation of the answer [@williams2026litevlah], so the number of image tokens drives the latency. Stage 1 of this thesis measured this on the Orin Nano: prefill takes two thirds of the answer time (Section @sec:stage1). And 4-bit quantisation saves memory but does not always speed up generation, because the weights must be de-quantised [@shin2026smallvlmquant]. This was not measured on the Jetson, where only the 4-bit model has been run.

## Position and language model on one chip {#sec:rw-shared}

On the drone of this thesis the visual odometry and the VLM run on the same Jetson and share its memory and GPU. The odometry alone is a light load: NVIDIA's cuVSLAM needs 6.2 ms per stereo image pair on the Orin Nano Super, measured with nothing else running [@korovko2025cuvslam]. Beside a large model this can change. Yun and Yoo [@yun2026zonemap] ran a mapping program and a VLM together on an Orin Nano 8 GB, in a simulated world. The map was updated 0.65 instead of 0.96 times per second, the position error grew from 0.14 to 0.31 m, and Qwen3-VL-4B did not start at all beside the map. When the map was kept small, the slowdown disappeared. The authors of EdgePace [@mei2026edgepace] see the reason for late camera work beside a language model in the shared memory bandwidth, not in a lack of computing power.

The language-driven drones with their model on board avoid this problem or do not report on it. They take their position from motion capture [@tayar2026vln; @chen2026sara3d], satellites [@xu2026aerovlaplus], a LiDAR [@zheng2026onfly] or an optical-flow sensor wired to the flight controller [@adang2025singer], or do not say where it comes from [@chen2025gradnav; @wu2025vlaan]. MIRA [@deoliveira2026mira], the platform of VLN on the Fly, leaves visual-inertial odometry to future work because of its load and delay. We found no work that measured a camera-based position and a VLM together on one Jetson in flight. The search, last repeated on 26 December 2026 in three literature databases, was not exhaustive, so this suggests a gap and does not prove one. Stage 6a of this thesis takes the measurement, at first without flying (Chapter 6).

## Grounding benchmarks and models {#sec:rw-grounding}

Referring-expression grounding — finding the object a phrase describes — is measured on RefCOCO, RefCOCO+ [@kazemzadeh2014referitgame; @yu2016refcoco] and RefCOCOg [@mao2016refcocog], built on COCO photographs [@lin2014coco]. gRefCOCO [@liu2023gres] adds expressions that refer to several objects or to none, which matters for a drone that must be able to say "not here" during a search. RefDrone [@sun2025refdrone], built on VisDrone [@zhu2020visdrone], is the drone-view counterpart: 17.9 k expressions on 8.5 k images, including expressions with no target. In its zero-shot tests, large multimodal models did poorly, especially on small objects, which the authors attribute to limited input resolution.

Among open models, Qwen2.5-VL [@bai2025qwen25vl] and Qwen3-VL [@bai2025qwen3vl] are trained to localise objects with boxes and come in sizes from 2 B parameters; the Qwen3-VL-4B model card claims stronger 2-D grounding than its predecessor [@qwen2025qwen3vl4bcard]. Liquid AI's LFM2-VL family [@amini2025lfm2; @liquidai2025lfm2vl] targets edge devices and processes large images as tiles. Gemma 3 [@gemmateam2025gemma3] also accepts images. Published grounding scores are usually measured at full precision with each model's own prompt; Chapter 4 measures them with the drone's question, with 4-bit quantisation and on drone views.

## Depth-based reactive obstacle avoidance {#sec:rw-avoid}

The Vector Field Histogram [@borenstein1991vfh] reduces range data to a polar histogram of obstacle density and steers through the free opening closest to the goal direction; 3DVFH+ [@vanneste2014vfh3d] extends it to three dimensions. The go-around of this thesis is a minimal form of the same idea, limited to directions inside the camera's view. Time to contact goes back to Lee's τ [@lee1976tau]. Recent drone work uses model-predictive control with control-barrier functions on RGB-D points [@saviolo2024reactive], dynamic-window planning on a LiDAR map [@bes2024dwa3d], or trajectory optimisation on an occupancy map, as EGO-Planner [@zhou2020egoplanner] in VLN on the Fly.

PX4 itself offers Collision Prevention [@px4_collisionprevention], which limits velocity setpoints from distance sensors — but only in Position mode, not in the OFFBOARD mode a companion computer flies in. The ROS-based PX4-Avoidance planner, which supported the RealSense D435, was archived in August 2024 [@px4_avoidance]. A guard on the companion computer, as in this thesis, is therefore the practical way to keep an OFFBOARD drone away from obstacles. The D435i's depth works best between about 0.3 and 3 m [@intel_d435i], which bounds the guard's horizon on the real drone.

## Active perception and object search {#sec:rw-search}

Active perception means moving the sensor to gain information [@bajcsy1988active; @aloimonos1988active]; Tsotsos [@tsotsos1992relative] showed that active search can make visual search tractable. Recent work combines this with VLMs. VLFM [@yokoyama2023vlfm] builds a map of how promising each frontier is according to a vision-language model; AirHunt [@chen2026airhunt] ranks frontiers by semantic value and distance and avoids redundant VLM queries; Srivastava et al. [@srivastava2026spatialsemantic] keep separate beliefs over where to look and which candidate is the target, choose views by expected information gain, and reduce the number of VLM queries this way. Closest to this thesis is SkySearcher [@vianello2026skysearcher], published in November 2026: the same VLM on a drone with the same frame and camera looks down on an outdoor area, notes on a map where the target or hints to it were seen, and chooses its next view by unseen ground, by these hints and by looking again at doubtful places. In simulation the last two raised the success from 30 % to 81 % of 107 searches. In the one real mission it describes, a person flew the drone to the views the planner proposed. FlySearch's finding that VLMs explore poorly on their own [@pardyl2025flysearch] supports keeping the search policy outside the VLM, as this thesis does with its sweep and its belief over viewing directions.

## Indoor state estimation {#sec:rw-state}

PX4 fuses external position and velocity estimates (`ODOMETRY` messages) in its EKF2 estimator, at 30–50 Hz with a tuned delay [@px4_extpos; @px4_vio]. Visual-inertial odometry on Jetson computers is available as NVIDIA's CUDA-accelerated cuVSLAM [@korovko2025cuvslam], packaged as Isaac ROS Visual SLAM [@nvidia_isaacrosvslam], and as the open-source OpenVINS [@geneva2020openvins] and VINS-Mono [@qin2018vinsmono]; Jeon et al. [@jeon2021vio] compared such methods on Jetson boards for drones. The closest VLM drone work localised with motion capture [@tayar2026vln; @chen2026sara3d], RTK-GPS [@vianello2026skysearcher] or LiDAR [@zheng2026onfly]; Taking Flight used a ZED Mini's VIO but ran its models off board [@lim2025takingflight]; SINGER flew with an optical-flow and distance sensor [@adang2025singer]. Without any VLM, Bernas [@bernas2025gpsdenied] documented GPS-free PX4 flight with the same Jetson Orin Nano and D435i using Isaac ROS Visual SLAM, which gives this thesis a tested recipe for its VIO (Chapter 6).

## Simulation and flight-controller interface {#sec:rw-sim}

PX4 [@meier2015px4] with Gazebo [@gazebo] provides an X500 with a forward depth camera (`gz_x500_depth`) in lockstep simulation [@px4_gazebo]. OFFBOARD mode needs a setpoint stream of more than 2 Hz before and during the mode and a configured failsafe for its loss [@px4_offboard]; MAVSDK's offboard plugin sends body-frame velocity and yaw-rate setpoints [@mavsdk_offboard]. No study was found that measures the sim-to-real gap of a PX4–Gazebo pipeline with a VLM in the loop; Taking Flight names missing motion blur and imaging artefacts as a limit of its simulation [@lim2025takingflight].

## Closest works and the gap {#sec:rw-gap}

Table @tbl:rw-closest compares the three works closest to this thesis.

Table: The closest works compared with this thesis. {#tbl:rw-closest}

| | VLN on the Fly [@tayar2026vln] | SkySearcher [@vianello2026skysearcher] | SARA-3D [@chen2026sara3d] | This thesis |
|---|---|---|---|---|
| Computer | Jetson Orin NX | Jetson NX 16 GB | Jetson Orin Nano Super 8 GB | Jetson Orin Nano Super 8 GB |
| Flight controller | Pixhawk 6C | Pixhawk 4 | not named | Pixhawk 6C |
| Sensors | RealSense D435i | RealSense D435i, tilted down by 60° | RGB-D scan of the room before the flight | RealSense D435i, looking forward |
| Model | Qwen-3.5-2B, 4 bit | Qwen3-VL-4B | text part of Qwen3-VL-4B, 4 bit, trained further | Qwen3-VL-4B q4 via Ollama |
| Model output | 1 of 9 grid cells | bounding box + confidence | waypoints of the whole flight | bounding box |
| Goal confirmation | 3 agreeing predictions | looks again, map of probabilities | asks the user when unsure | 2 of 3 agreeing answers |
| Target out of view | not handled | next view from coverage, hints and doubt | known from the map | sweep or active search |
| Obstacle handling | EGO-Planner on a depth map | not described (searches from above) | path checked against the map | depth guard + reactive go-around |
| Positioning | OptiTrack motion capture | RTK-GPS | Vicon motion capture | VIO from the D435i (planned) |
| Results | 13/15 flights reached the goal | 81 % of 107 searches in simulation; one mission outdoors, steered by a person | 73 % of 41 flights | 57/60 and 60/60 flights in simulation; lab flights pending |

VLN on the Fly also reports that its VLM said a visible object was not visible in 44–53 % of the frames, and that failures happened when the target left the view near the goal. OnFly [@zheng2026onfly], which flies the same 4B model on an Orin NX with a LiDAR, found that replacing it by the 2B lowered success in simulation from 67.8 % to 43.4 %, an independent argument for the 4B size.

**The gap.** We found no published drone on which a generative VLM of billions of parameters looks at the camera images on the 8 GB Orin Nano. The drones we found that do this carry a larger board of the Jetson NX class. On the Orin Nano fly much smaller encoders and, since December 2026, SARA-3D, whose language model reads a map prepared on a server and never sees an image in flight. We found none that combines VLM grounding with an explicit search for targets out of view and a reactive depth guard that works in OFFBOARD mode; SkySearcher has the search, but a person steers its drone. We also found none with the VLM on board that takes its position from visual-inertial odometry with the same camera, instead of from motion capture, satellites, a LiDAR or a separate sensor, and no measurement of the two together on one Jetson. And we found no study that compares several small VLMs on both everyday and drone-view grounding with the question and the quantisation used on the drone. The search behind these statements was not exhaustive. This thesis addresses these points; its flights on visual-inertial odometry are still to come (Chapter 6).
