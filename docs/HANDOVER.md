# Handover: for the assistant that goes on from here

Written on 27 Dec 2026 by the assistant that built this. Read this file once from top to bottom, then `docs/PLAN.md`. After that you know enough to start. Everything else is looked up when it is
needed (section 2 says where).

**In one minute.** Essa Ahmad writes his Master's thesis at TH Ingolstadt: a small drone is told in plain language what to fly to ("the black box"). A vision-language model (VLM, Qwen3-VL-4B) on
the drone's own computer (Jetson Orin Nano Super, 8 GB) finds it in the camera picture; classical code does the rest. Software, simulation, VLM benchmark and the bench tests of the camera are
done and written up. **What is missing is the real world:** the position from the camera (VIO) together with the VLM on the Jetson, missions carried by hand, then the drone. The code for all of that is written
and tried in simulators, but most of it has never run on the real devices. Your job: lead Essa through the steps of the plan, evaluate what he sends, write it up, keep the plan up to date.

## 1. Rules that always hold

1. **Safety.** Propellers stay off until step 9 is passed. Never advise to skip a check that says `NO`. If something in the air was strange and you cannot explain it from the logs, the answer is
   "do not fly until we know why". The emergency stop is QGroundControl over the 433 MHz radio; there is no remote control.
2. **The VIO goes first** (Essa: "its our legs"): the VLM may answer later, never at the VIO's cost.
3. **Nothing is invented.** No made-up data, no numbers that are not in a file. A failed test is a result and is written down as one. (He once asked for made-up data in a tired moment; the answer was no.)
4. **What counts as a success is fixed before the runs** (`docs/PLAN.md`, section 7) and is not changed afterwards.
5. **Passwords** are never asked for, repeated or written down. Robot checks (CAPTCHAs) are left alone.
6. **GitHub (`essa0044/Thesis`, branch `main`) is the central place.** Commit and push everything; never force-push, never change a pushed commit. The repository is public. Essa has the consent of everybody in the
   pictures (27 Dec 2026).
7. **How to write to Essa.** Simple English, short, the answer first, steps numbered. He writes informally and in a hurry: answer what he means. One step at a time. Every command is labelled
   **[JETSON]**, **[JETSON, in the container]**, **[LAPTOP]** or **[WORKSTATION]**, with the window to use and whether something has to be stopped first. Long runs inside `screen`.
8. After every step: results into the repository, the report, the thesis and the plan (section 6 below), the same day.

## 2. Where things are

| You need | Look here |
|---|---|
| what comes next, dates, pass values, what to buy | `docs/PLAN.md` |
| every command on the Jetson and the drone | `jetson/README.md` (stage by stage) |
| building the drone, wiring, QGroundControl | `docs/DRONE_BUILD.md` |
| what happened so far, with every number | `docs/Report_for_Thesis.md` (18.x = since November) |
| the thesis text | `thesis/chapters/*.md`, built with `bash thesis/build.sh` |
| finished frames for the sections that are still to be written | `docs/SECTIONS_TO_WRITE.md` |
| results of real tests / of simulations | `results/jetson/` / `neurodrone/results/`, each folder has a README or report |
| the simulators | `neurodrone/sim/README.md` |
| what others did, with sources | `docs/related_work/` |
| corrections already made in the text | `docs/TEXT_CORRECTIONS.md` |
| older versions of the plan | `docs/PLAN_HISTORY.md` |

The code: programs in `neurodrone/scripts/`, what they share in `neurodrone/neurodrone/`. The files that matter now:

| File | Does |
|---|---|
| `scripts/fly_mission.py` | the flight program: modes carry, bench, hover, line, square, mission. Checks first (GO / NO GO), a person arms, it flies, it lands |
| `flight.py` | `VlmWorker` (asks the VLM), `Pilot` (one control step, 20 per second), `Rules` (when to wait, land or let go) |
| `mission.py` | the geometry: box + depth -> goal, 2 of 3 answers, searches, guard, go-around, memory of what left the view |
| `px4_link.py` | own process; owns the USB cable to the Pixhawk; hands every position on; lands the drone when the flight program is silent for 0.5 s |
| `preflight.py` | what GO needs, with all limits |
| `vio_feed.py`, `vio_gate.py` | is the VIO to be trusted; may the VLM compute now |
| `bridge.py`, `jetson/vio/nd_bridge.py` | out of the VIO's container: pictures through `/dev/shm`, positions by UDP |
| `jetson/vio/nd_vslam_realsense.py` | starts camera + VIO + bridge inside the container (`nd_vslam.sh full`) |
| `scripts/px4_params.py` | all settings of the Pixhawk, with the reason for each |

## 3. The system on one page

```
D435i --USB 3--> [container: camera driver, Isaac ROS Visual SLAM 3.2 (VIO, 60 positions/s), nd_bridge.py]
                      | pictures: /dev/shm/nd_color (6/s), nd_depth (30/s)      | positions: UDP 17701 (link), 17702 (flight program)
                      v                                                         v
                 fly_mission.py --velocity (MAVSDK, port 50051)--> px4_link.py ==USB /dev/ttyACM0==> Pixhawk 6C, PX4 v1.17.0 --433 MHz--> QGroundControl (laptop)
                      | asks (HTTP 11434)          "I am alive" (UDP 17703) ^
                      v                                                    |
                 Ollama, qwen3-vl:4b-instruct (about 4.7 s per answer)     '-- 20 per second from fly_mission.py
```

- **Axes.** PX4 and our code: north = where the camera looked when the VIO was started, east = right, down = positive downwards. ROS: x forward, y left, z up. `vio_feed.pose_ned` converts.
- **Who lands the drone when something dies.** Program sees it: `Rules`. Program dead or hanging: `px4_link.py` after 0.5 s. Link, cable or Jetson dead: PX4 by itself after about 1.5 s (settings `failsafe`).
  Radio dead: PX4 after 10-15 s. A person: Emergency Stop.
- **Logs of a run:** `flight.jsonl` (one line per event and per control step; `t` = seconds since the computer started, `wall` = clock time), `link.log`, `vlm/` (pictures with the box drawn in). PX4 writes its own
  log on its SD card (`scripts/px4_logs.py`, `scripts/analyze_ulog.py`).

## 4. Decisions that are made. Do not open them again without a new reason

| Decision | Why |
|---|---|
| Qwen3-VL-4B, 4 bit, 896 px, Ollama | best on drone pictures among models that fit in 8 GB (Ch. 4); 4.7 s per answer on the Jetson |
| the VLM only chooses the goal; depth guard and control never wait for it | an answer takes seconds, an obstacle does not |
| 2 of the last 3 answers must agree | filters errors that change from picture to picture. It does **not** filter invented objects (same picture, same mistake) |
| `--vlm-when search`: no VLM once the goal is confirmed | then nothing competes with the VIO while the drone flies |
| `--search active` is the default | object anywhere: 33 s instead of 65 s with the sweep (Report 18.9). In front they are equal |
| VIO = Isaac ROS Visual SLAM 3.2, firmware 5.13.0.50 on the D435i, 60 pictures/s, odometry only, projector off | the only path NVIDIA supports on JetPack 6.2; reasons for each setting stand in the head of `nd_vslam_realsense.py` |
| one USB cable, our own link, no MAVROS | one part less that can fail; tried in 334 simulated flights |
| GPS and compass switched off in PX4 | indoors both are wrong, and PX4 would refuse to arm or jump |
| barometer stays on | without VIO **and** barometer PX4 has no height and does not notice the ground (Report 18.7, point 12) |
| no motion capture, no remote control, flights only in the lab's fly zone, Wi-Fi off in flight | Essa's decisions |
| no optical-flow sensor or other second source of position | Essa, 27 Dec: if the VIO does not work, the thesis reports exactly that |
| `mavsdk<4` and, on the Jetson, `numpy<2` | the newer ones have another interface / break JetPack's OpenCV |
| the SNN and event-camera work is not part of the thesis | dropped on 5 Nov 2026; Report sections 4, 7-15 are only history |

## 5. What is known, and what has never been tried

**Shown** (numbers with sources in Chapter 6 and the report): VLM on the Jetson 4.69 s, as accurate as on the workstation, 1.7 GB left free. 60 of 60 simulated missions with it. Real camera: right object 99 of 105, guard
stops at 1.0-1.2 m 15 of 15. PX4's own simulator: 328 of 334 flights of the real flight program as expected; whatever was gone for good, the drone was down within 5 s.

**Never tried on the real devices**, in the order in which it comes. Expect small faults at each first contact; each line says how to look:

| First contact | How to see whether it works | If not |
|---|---|---|
| `nd_vslam.sh full` (camera with colour + depth + 60 infrared pictures/s, VIO, bridge) | window 1 says every 10 s `per second: 60 positions, 6 colour pictures, 60 depth pictures` | section 7, "VIO" |
| pictures and positions reach the host | `$PY $ND/bridge_check.py` says `ok` three times | it says where to look |
| VIO beside the VLM | `vio_load_test.py`, `analyze_stage6a.py` | `analyze_stage6a.py` says what follows |
| `fly_mission.py carry --no-px4 --phone` | the phone gives orders that make sense; it ends with ARRIVED | send `flight.jsonl`; section 7 |
| `px4_link.py` on the real USB port | `carry` (with the Pixhawk): `PX4 follows the VIO ... ok` | section 7, "Pixhawk" |
| settings on the real Pixhawk | `px4_params.py show`: every line `ok`. A line `missing in this PX4` for a name that the simulator has: tell Essa to check that PX4 is v1.17.0 | - |
| arming on the VIO only, over the radio | bench test, step 8 | section 7, "It does not arm" |
| vibration, battery, motors | `analyze_ulog.py` after the first hover | it names the cause it suspects |

## 6. Essa sends results: what you do

The same seven steps every time. Do not skip the check of the numbers: subagents and you yourself copy wrong digits.

1. **Get the file.** He packs with `bash jetson/pack.sh <stage>` and attaches the `.tgz`, or leaves it in `Downloads` on the laptop (then fetch it with the tools for his computer).
2. **Unpack** into a new folder outside the repository. Look at what is there before you run anything.
3. **Run the script** of the table below on it, **from the folder `neurodrone/`** (`cd neurodrone`). It prints the tables and says what follows.
4. **Look at the raw data yourself:** two or three runs, line by line (`flight.jsonl`; its first line says with which options and which version), and the pictures in `vlm/`. Does the story fit the table? Anything that no rule explains goes into the report.
5. **Copy** the results into the repository: `results/jetson/<stage>/` = the script's output (`.md`, `.json`, `.csv`), the logs (`flight.jsonl` gzipped, `link.log`, `notes.json`), a few telling pictures, a short `README.md` (what was
   run, when, with which version, how judged, limits, files). Not over about 50 MB per stage; PX4's `.ulg` files stay outside, their tables go in.
6. **Write:** first the report (`docs/Report_for_Thesis.md`, new section 18.10, 18.11 ...), then the thesis section from its frame in `docs/SECTIONS_TO_WRITE.md`, then the sentences that this file lists for the other chapters, then
   the table and the change list in `docs/PLAN.md`, then sections 5 and 12 of this file (what was "never tried" is known now). A cheap subagent may draft from the script's output; **you compare every number with the file** before it is pushed.
7. **Build** (`bash thesis/build.sh`), run the tests if code was changed, commit, push. Tell Essa in five lines: what came out, what it means, what he does next.

| Stage (step of the plan) | He sends | You run | Decides |
|---|---|---|---|
| 6a (2, 3) | `stage6a` | `python scripts/analyze_stage6a.py <folder>/stage6a --figure fig_stage6a.png` | does the VIO hold beside the VLM? What can be flown (plan, end of section 3) |
| 4a carried missions (5) | `stage4a` | `python scripts/analyze_lab.py <folder>/stage4a --figure fig_carried.png --simulation results/series/20261207_1123_sweep/summary.json results/series/20261207_1202_active/summary.json` | does the complete system work in a real room? |
| 4b recordings (5) | `nd_rec` without the pictures: `replay_*` folders, `meta.json`, `marks.csv` | `python scripts/analyze_replays.py <folder> --figure fig_replays.png` | how good is the distance on real pictures? |
| 5 bench (8) | `stage5` with PX4's logs | `python scripts/analyze_ulog.py <folder>/stage5/px4`; `python scripts/analyze_flights.py <folder>/stage5` | did PX4 land every time, how fast (`Land came ... s after the last one`)? |
| 6 carried drone, hover (9, 10) | `stage6` | `analyze_flights.py` (columns `from start`, `spot max`), `analyze_ulog.py --figure` | within 0.3 m of the spot with the VLM answering? |
| 7 small flights (11) | `stage7` | the same two | one new thing at a time: go on or stop |
| 8 lab series (12) | `stage8` | `analyze_lab.py` as for 4a | the real result of the thesis |

## 7. When something goes wrong

Ask for the exact text on the screen or a photo of it, and for the output of `bash jetson/day.sh --look`. Most faults are in this table.

**The Jetson and its connections**

| Sign | Cause | Way out |
|---|---|---|
| `ssh` gives no answer over USB-C | it is still starting (1-2 min), or the cable only charges | wait; another USB-C cable; `ping 192.168.55.1`; over the Wi-Fi with its address |
| Wi-Fi gone after a flight or a crash | `nmcli radio wifi off` is remembered across restarts. The flight program switches it on again, after 15 min at the latest | over USB-C: `sudo nmcli radio wifi on` |
| `git pull`: certificate is not yet valid | the Jetson has no clock battery, it believes in an old date | internet on, wait a minute; or `sudo date -s "2027-01-08 10:00"` |
| no internet over the workstation | the lines under "Internet through the workstation" are lost at every restart | take the phone hotspot, the normal way (`jetson/README.md`, "Internet for the Jetson"). There is no workstation after 14 Jan |
| `no space left on device` | the SD card (32 GB) is full; big things belong on `/ssd` | `df -h`; Docker must say `/ssd/docker` (`docker info`), else `bash jetson/setup_vio.sh` |
| VLM: `cudaMalloc failed: out of memory` although memory is free | the file cache blocks the GPU's memory | `bash jetson/day.sh` (empties it and restarts Ollama) |
| the board freezes after about 15 answers | Ollama's prompt cache is on | `day.sh` must say `prompt cache off`; else `bash jetson/setup_tools.sh` |
| answers take longer than 6 s | clocks or power mode; part of the model on the processor | `day.sh`; `ollama ps` must say 100 % GPU; restart Ollama |

**The VIO and the camera**

| Sign | Cause | Way out |
|---|---|---|
| `run_dev.sh` wants to download or build | no internet and the container was never saved | internet once, then `bash jetson/vio/nd_save_container.sh` while the VIO runs |
| the container sees no camera | it was plugged in after the container started, or a host program has it | plug out and in, start the container again; only one program can have the camera |
| 0 positions | infrared pictures or motion data are missing | in the container: `ros2 topic hz /camera/infra1/image_rect_raw` (60) and `/camera/imu` (200) |
| 0 colour or depth pictures | started with `ir` instead of `full`; USB 2 | `nd_vslam.sh full`; `day.sh` must say `D435i on USB 3` |
| fewer than 45 positions/s | USB 2, clocks, something else busy; or VIO and VLM do not fit | first `day.sh`; then `analyze_stage6a.py` decides about 30 pictures/s |
| tracking lost again and again | plain walls, little light, fast turns, something in front of the two outer lenses | more light, posters or tape, slower; at rest it must come back |
| `Permission denied: /dev/shm/nd_color` | the files belong to another user (container once started as root) | `sudo rm /dev/shm/nd_*`, start the VIO again |

**`fly_mission.py` says `NO`** (the text behind it says more)

| Check | What to do |
|---|---|
| camera, depth | `bridge_check.py`; something in front of the lens? |
| VIO, VIO at rest | wait 10 s without touching; `bridge_check.py --watch`; more structure in the picture |
| VIO's age | it prints the line with `--lag`; run it, then `px4_params.py reboot` |
| PX4, PX4 follows the VIO | `px4_params.py show --profile vio`: all `ok`? Restart the Pixhawk (`px4_params.py reboot`, 15 s) |
| heading | the VIO was started again while PX4 went on: `px4_params.py reboot` |
| level | start the VIO again while the drone stands level; the same again = the camera is not mounted level: shim it |
| PX4's settings | run the `apply` lines of stage 5 again, then `reboot` |
| battery | below 50 %: charge. `PX4 sees none`: battery in **first**, then arm; or the power module's plug at POWER1 is loose |
| VLM | `curl http://127.0.0.1:11434/api/version`; `day.sh` |

**It does not arm** (QGroundControl shows the reason behind the status word)

| Reason shown | Way out |
|---|---|
| Power module not connected, Avionics Power low | plug of the power module at POWER1; battery in. (With the USB cable in, PX4 skips this check: **it can then be armed without a battery**, and the motors may start when the battery is plugged in. Battery first, then arm) |
| No connection to the ground control station | radio link: QGroundControl must be connected over the 433 MHz radio, not over a cable |
| horizontal position / heading / local position not valid | no VIO at PX4: `carry` must show `PX4 follows the VIO ok` |
| Accel, Gyro inconsistent, or not calibrated | calibrate again in QGroundControl, drone cold and still |
| Compass | `SYS_HAS_MAG` must be 0 (`px4_params.py show`) |
| Resolve system health failures first | open the list below it: one of the lines above |
| arms and disarms again after 10 s | nothing ordered the take-off; look at what `fly_mission.py` said |

**In the air** (land first, then look)

| Sign | Likely cause | Next |
|---|---|---|
| tips over at take-off | motor order, turning direction or propellers wrong | propellers off; motor test (`docs/DRONE_BUILD.md`) |
| circles that grow ("toilet bowl") | heading or the camera's place is wrong | turn it by hand on the spot in `carry`: the place must stay; `--cam` |
| slow drift, logs look right | VIO runs away without saying so | less speed, more texture; compare with marks on the floor |
| shakes, sounds rough | vibration, loose part, damaged propeller | `analyze_ulog.py`: vibration above 4.9 = look for the cause before the next flight |
| loses the VIO at every turn | turning is the hardest movement | `--yaw-rate 15`; more light |
| `STOP: only 9 % of the way ahead measured`, and it stays | the camera gets no depth: plain white wall, glass, sun, or something closer than 0.3 m. The guard stops on purpose when it cannot see | posters or tape on the plain surface. To see it: end the run, leave the camera where it is, `bridge_check.py`: in `look_depth.jpg` black = not measured |
| stops and stays where nothing is, with a distance (`obstacle 0.9 m ahead`) | guard sees propeller, landing gear, floor or stray points | `guard_dist` in the log; `look_depth.jpg` as above; camera higher; `realsense_bench.py guard` |
| it is on the ground and the motors go on turning | PX4 has not noticed the landing (normal: off after 4-6 s) | hands off; QGroundControl: Disarm; if it refuses: Emergency Stop, **only on the ground**. Do not end the program before. Then the log |
| it went to the wrong object | the VLM was wrong: **a result, no fault** | it counts (`Does it count?` y), nothing is deleted or flown again. Again only when the set-up was wrong |
| sinks or climbs on the way | "level" of the VIO is tilted | start the VIO only when the drone stands level |

## 8. If a test fails: the ways that are prepared

| What fails | Prepared | How |
|---|---|---|
| VIO too slow beside the VLM | 30 pictures/s | `nd_vslam.sh full 30`, and `--min-hz 22` for `fly_mission.py`; for the series `lab_series.py ... --options "--min-hz 22"` |
| memory too small | smaller VLM | `ollama pull qwen3-vl:2b-instruct-q8_0`, then `--model qwen3-vl:2b-instruct-q8_0` everywhere (same answer format). Its accuracy on drone pictures is in Ch. 4 |
| after a loss the VIO begins again at zero (`vio_frame_test.py`: `BEGINS AGAIN`) | its new coordinates are laid onto the old ones (`bridge.Anchor`), tried in the simulator | start the VIO with `ND_REANCHOR=1 bash /ssd/Thesis/jetson/vio/nd_vslam.sh full`. Without it every loss ends in a landing, which is safe |
| the VIO is not good enough at all | nothing more is bought or built: it is a result. What can still be done in each case | `docs/PLAN.md`, table at the end of section 3 |
| the guard does not see plain walls | rule "too little measured = stop" is on (`--min-measured 0.2`) | posters or tape on plain walls in the fly zone |
| the kit comes after 26 Feb | thesis without flights | steps 2, 3, 5, 13 are the real-world part; frame in `docs/SECTIONS_TO_WRITE.md`, "If there are no flights" |

## 9. When to ask for the stronger model

Tell Essa to switch to the strongest model for these, and until then not to fly:

1. a change in what the drone does in the air: `flight.py` (`Pilot`, `Rules`), `px4_link.py`, the flight part of `fly_mission.py`, guard and go-around in `mission.py`. Settings on the command line are yours; the logic is not;
2. something happened in the air that no line of section 7 and no log explains;
3. the last check of the whole thesis text against the data, and the final discussion.

Every such change: test first, then the simulator (`sim/README.md`: the affected cases of `run_flight_tests.sh`, then the whole list), then carried by hand, then in the air.

## 10. How the thesis is written

- **Form of a results section:** `**Why.**` one or two sentences; `**How.**`; then paragraphs that begin with the finding as a bold sentence; tables; `**Limits.**`. Look at Section {#sec:directions} in Chapter 6 as the pattern.
- **Language:** simple, exact, British spelling (metre, colour). No "we", no advertising words, no "significantly" without a test. Say "x of n". A number has its unit and its n.
- **Statistics so far:** Wilson interval for shares, permutation (sign-flip) test for paired times, Fisher's exact test for shares, bootstrap interval for mean differences. Runs from the same start with the same model are
  repetitions of one scene, not independent samples: say so.
- **Cross-references:** `{#sec:x}`, `{#tbl:x}`, `{#fig:x}` and `@sec:x`, `@tbl:x`, `@fig:x`. Citations `[@key]` from `thesis/references.bib` (made by `make_bib.py` from `references_core.bib` and `docs/related_work/references.bib`: add
  new entries there, not in `references.bib`).
- **Figures:** the evaluation scripts draw them (`--figure`); copy into `thesis/figures/`. The caption says what is compared, n, and what the marks are.
- **Do not claim** what the text was corrected for (`docs/TEXT_CORRECTIONS.md`): "first on this board", "the consensus filters invented objects", "the active search is better" without "when the object can be anywhere".

## 11. Your tools and workspaces

- **A new chat:** add the repository `essa0044/Thesis` with push access, clone it, read `CLAUDE.md`. For the tests: `python3 -m venv /tmp/v && /tmp/v/bin/pip install "mavsdk<4" pymavlink numpy pillow scipy matplotlib pyulog pyyaml pytest`,
  then in `neurodrone/`: `/tmp/v/bin/python -m pytest -q` (about 10 min on two cores; single files in seconds).
- **The simulator** (PX4 without graphics): `bash neurodrone/sim/setup_sih.sh` (about 20 min once), then `sim/run_flight_tests.sh`. Two flights at a time on two cores; do nothing heavy beside them, the timing is real.
- **The workstation `ws`** (until 14 Jan 2027, over the SSH tool): only the processor without asking. Its graphics card is often busy with Essa's own work: never touch it or his programs without his yes.
- **You never reach the Jetson or the drone yourself.** Essa types; you see only what he sends.
- **Commits** end with the attribution lines that your session gives you. Messages say what changed and why, in plain words.

## 12. Still open

| What | Who |
|---|---|
| when does the drone kit come? | Essa asks the shop |
| dates, fallback without flights, fly-zone rules, AI rules, page limit, German abstract | Essa asks the supervisor |
| look through the 140 VLM answers of stage 3 (`results/jetson/stage3/vlm_20261210/index.html`, column `correct` in `review.csv`): so far only the assistant has judged them | Essa |
| `~/nd_results` of stages 1 and 3 (raw answers, timing, depth) from the Jetson to the external disk | Essa, step 4 |
| was a second battery, a LiPo bag ordered? | Essa |
