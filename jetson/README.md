# The Jetson and the drone: every command for everything that is still to come

In the order in which it is used. What was done before (set-up from nothing, stages 1-3, the camera's firmware): `jetson/DONE_STAGES.md`. Why and when: `docs/PLAN.md`. Building the drone: `docs/DRONE_BUILD.md`.

| Section | Step of the plan | Needs |
|---|---|---|
| [Every day](#every-day) | all | - |
| [Stage 6a](#stage-6a-do-the-vio-and-the-vlm-fit-on-the-jetson-together) VIO and VLM together | 2, 3 | Jetson, camera |
| [Leaving the workstation](#leaving-the-workstation) | 4 | external disk |
| [The flight program](#the-flight-program-how-everything-is-started) | 3, 5, 8-13 | read it before stage 4a |
| [Stage 4a](#stage-4a-21-missions-carried-by-hand) carried missions | 5 | Jetson, camera |
| [Stage 4b](#stage-4b-optional-record-and-replay) recordings, optional | 5 | cart |
| [Stage 5](#stage-5-pixhawk-on-the-bench-propellers-off) bench | 7, 8 | the drone, propellers OFF |
| [Stage 6](#stage-6-carried-drone-and-first-hover) carried drone, first hover | 9, 10 | fly zone |
| [Flight day](#flight-day) checklist | 10-12 | fly zone |
| [Stage 7](#stage-7-small-flights) small flights | 11 | foam block, soft pole |
| [Stage 8](#stage-8-the-lab-series) the lab series | 12 | three objects |

**Where a command is typed:** **[LAPTOP]** = Windows PowerShell on your laptop. **[JETSON]** = the same window after `ssh`. **[JETSON, in the container]** = after `run_dev.sh`; the prompt begins with `admin@`.
**[WORKSTATION]** = the lab computer's Ubuntu side, until 14 Jan 2027. The simulator has its own manual, `neurodrone/sim/README.md`.

Everything here is tested on fakes (camera, Ollama, Pixhawk) or in PX4's own simulator; **most of it has not run on the real devices yet.** Check every first result: is it plausible?

## Every day

**1. Connect** [LAPTOP]: over the USB-C cable `ssh essa04@192.168.55.1`, or over the Wi-Fi with the address that `day.sh` shows (`ssh essa04@192.168.43.17`, for example).

**2. Make it ready** [JETSON]. This is the first command of every day, and after every restart:
```
cd /ssd/Thesis && git pull && bash jetson/day.sh
```
It sets the clocks to full speed, empties the file cache (it can block the GPU's memory), gives the VIO priority over the VLM and lists everything: every line must say `ok` or `note`. A line with `NO` says what to do.
`bash jetson/day.sh --look` only looks (also while a test runs).

**3. The two short names** used in every command below [JETSON], once per window:
```
cd /ssd/Thesis; PY=~/nd_venv/bin/python; ND=neurodrone/scripts
```

**4. At the end** [JETSON]: pack the results; the last lines show the command that brings them to the laptop.
```
bash jetson/pack.sh stage6a          # the name of the stage; without a name: what is there
```
Then drop the file from `Downloads` into the chat. If it is too big for the chat, leave it there and tell me its name.

**5. Switch it off** [JETSON]: `sudo shutdown now`, wait until the light is off, then pull the plug.

**`screen`** keeps a program running when the connection breaks. `screen -S vio` opens a window with a name, Ctrl+A then D leaves it running, `screen -r vio` comes back, `screen -ls` lists them.

### Internet for the Jetson

Only needed for `git pull`, for the first start of the VIO in a new container, and for new packages. **Never in flight.**

**Over the phone's hotspot** (the normal way). Once [JETSON]:
```
nmcli dev wifi list                                  # is the hotspot listed? (no list at all = card or antenna missing)
sudo nmcli --ask dev wifi connect "HOTSPOT NAME"     # asks for the hotspot's password
ping -c 2 github.com
```
It reconnects by itself after a restart, and the clock then sets itself (the Jetson has no clock battery). If the workstation's lines below were run since the last start, restart the Jetson first: they send everything to the workstation.

**Over the workstation**, lost when either machine restarts:
```
# [WORKSTATION], once per workstation start
IF=$(ip route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="dev") print $(i+1)}')
sudo sysctl -w net.ipv4.ip_forward=1
sudo iptables -t nat -A POSTROUTING -s 192.168.55.0/24 -o $IF -j MASQUERADE
sudo iptables -I FORWARD 1 -s 192.168.55.0/24 -j ACCEPT
sudo iptables -I FORWARD 1 -d 192.168.55.0/24 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
# [WORKSTATION], after every Jetson start: gateway, name server and the clock
DNS=$(awk '/^nameserver/{print $2; exit}' /run/systemd/resolve/resolv.conf); ssh -t essa04@192.168.55.1 "sudo ip route replace default via 192.168.55.100 dev l4tbr0 && sudo resolvectl dns l4tbr0 $DNS 1.1.1.1 && sudo resolvectl domain l4tbr0 '~.' && sudo date -u -s '$(date -u '+%Y-%m-%d %H:%M:%S')'"
```

### The board and the phone (steps 2, 3 and 5)

**Camera and Jetson on one board.** No tripod, no cart, no long camera cable:
- a piece of wood or a stiff box lid, about 40 x 30 cm. Camera at the front edge, level, looking forward, nothing in front of the lenses; the Jetson behind it, nothing over its fan. Fix both with tape or cable ties, the camera's cable
  too: it goes into a blue USB port and must not slip out;
- power: the Jetson's own power supply on an extension lead, its cable taped to the board as well;
- you hold the board like a tray, about 1.2 m high, and move everything together, as on the drone later;
- the mark is the board's outline, taped on the table or the floor: start there, put it back into the outline at the end.

**Laptop without a cable:** phone hotspot on, Jetson and laptop both in it. `day.sh` shows the Jetson's address at its end.

**The phone tells you what to do.** Tests with `--phone` print a line like `PHONE: open http://192.168.43.17:8091`. Open that address in the phone's browser, press START, switch the phone's screen lock off for that time and the sound on. It
shows the newest order in big letters and reads it aloud (`turn right slowly`, `STOP`, `BACK ON THE MARK`). It turns red and says `NO CONNECTION, stand still` when the Wi-Fi breaks.

## Stage 6a: do the VIO and the VLM fit on the Jetson together?

Steps 2 and 3 of the plan, 3-4 hours together. Needs only the Jetson and the camera on the board, one book, and later something plain and smooth.

**What the VIO is.** A program on the Jetson, in the Docker container of 8-9 December (NVIDIA's Isaac ROS Visual SLAM). The camera only gives pictures and movement data; the program compares every picture with the one before and works out how the
camera has moved.

**The rule: the VIO goes first.** It is the drone's sense of its own movement; the VLM may answer later, never at the VIO's cost. Three layers keep it:

| layer | what | how sure |
|---|---|---|
| processor and memory | `nd_priority.sh on` (`day.sh` does it): Ollama gets 2 of the 6 cores at the lowest priority; if memory runs out, Linux ends Ollama first | set by Linux, does not depend on our program |
| GPU | a Jetson has no priority setting for it (NVIDIA); the driver gives each program ~1 ms in turn. So the program calling the VLM watches the VIO (`vio_gate.py`): no call while it is weak, a call under way is cut off at < 45 poses/s, a 0.1 s gap or lost tracking - before the drone's own limit of 30/s | reacts within ~0.1 s; tested here |
| flight | `--vlm-when search`: no VLM call at all once the goal is confirmed | the only full guarantee while flying towards the goal; during the search (hovering, turning on the spot) both still share the GPU |

**1. Ready.** Camera in a blue USB port, then power. "Every day", points 1-3. Internet is needed today.

**2. Window 1: the container and the VIO, infrared only** (the easy case) [JETSON]: `screen -S vio`, then
```
cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS
```
[JETSON, in the container]
```
bash /ssd/Thesis/jetson/vio/nd_vslam.sh ir
```
The first start in a new container installs the packages (internet, a few minutes). Leave this window running.

**3. Window 2** [LAPTOP: a new PowerShell window, `ssh` again, then the short names of "Every day", point 3]. The board lies on the table, its outline taped.
```
$PY $ND/vio_load_test.py --config ir --phone --out ~/nd_results/stage6a/ir_1
```
Press Enter when the board lies on its mark, then take it in your hands. 5 minutes in three phases: VIO alone (1 min), VIO + VLM without a pause (3 min), VIO alone (1 min). In each phase move the board slowly in a loop of a metre or
two, the camera looking into the room and not at you, and lay it back into its outline when it says `BACK ON THE MARK`. Then about 20 s for a last check: whether cutting off a VLM call really frees the GPU. It ends with a table and
`RESULT: PASS` or the reasons why not. (`lag` = how old the positions are when they arrive, `drift` = how far off the position is back on the mark.)

**4. The case the flight needs.** Window 1: Ctrl+C, then [JETSON, in the container]
```
bash /ssd/Thesis/jetson/vio/nd_vslam.sh full
```
(also colour for the VLM and depth for the guard). Every 10 s it says about `per second: 60 positions, 6 colour pictures, 60 depth pictures`. Then look once what arrives [JETSON, window 2]:
```
$PY $ND/bridge_check.py
```
Three times `ok`; otherwise it says where to look. It also saves `~/nd_results/look/look_color.jpg` and `look_depth.jpg`. Then the test:
```
$PY $ND/vio_load_test.py --config full --phone --out ~/nd_results/stage6a/full_1
```
Repeat a test once if the result was close to a limit (`ir_2`, `full_2`). If `full` fails on rate, gaps or drift, try half the pictures: window 1 `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full 30`, window 2 the same line with
`--min-hz 25 --gate-hz 22 --out ~/nd_results/stage6a/full30_1`. If only that passes, the flight program needs `--min-hz 22` from then on, in every command (series: `--options "--min-hz 22"`).

**5. For the thesis, the same without the rule** (shows what the rule is worth). Window 1 stays as it is; window 2:
```
bash jetson/vio/nd_priority.sh off
$PY $ND/vio_load_test.py --config full --rule off --phone --out ~/nd_results/stage6a/full_norule
bash jetson/vio/nd_priority.sh on
```

**5b. What does the VIO do after a loss?** (10 minutes, camera on the table, `full` still running.) NVIDIA promises nothing about the coordinates after a loss. In PX4's simulator a VIO that began again with another heading made the drone fly off
with 3 m/s; now the flight program lands in this case. Here we find out what the real one does. Window 2, and do what it says (it tells you when to turn the camera and when to cover its lenses):
```
$PY $ND/vio_frame_test.py
```
`GOES ON where it was` = a mission can go on after a loss. `BEGINS AGAIN` = every loss ends the flight, safely, unless the VIO is started with the prepared correction:
`ND_REANCHOR=1 bash /ssd/Thesis/jetson/vio/nd_vslam.sh full` (its new coordinates are laid onto the old ones). Start it so and run the test again: it must now say `GOES ON`. Then the second question, what it takes for
"level" (needs the book; it says when to start window 1 again):
```
$PY $ND/vio_frame_test.py --tilted
```

**5c. From now on without internet** [JETSON, window 2, while window 1 runs]: `bash jetson/vio/nd_save_container.sh` (a minute or two). From then on window 1 starts without internet. Undo: the same line with `undo`.

**6. Can the guard see a blank wall?** (10 minutes; the VIO off: Ctrl+C in window 1, then `exit`.) The VIO needs the camera's dot projector off. Without the dots a plain wall can come back without any depth, and the guard would take "nothing
measured" for "nothing there"; its rule "too little measured = stop" is on in this test as in flight. Take the plainest smooth surface there is, at least about 1.5 m wide: a white wall, a door, a cupboard, a whiteboard. A cardboard box
does not count: it has edges and texture. Stand 3 m in front of it with the board, level and about 1 m high. Window 2, one line at a time:
```
$PY $ND/realsense_bench.py guard --no-imu --emitter off --duration 90 --phone --out ~/nd_results/stage6a/wall_off
$PY $ND/realsense_bench.py guard --no-imu --emitter on --duration 90 --phone --out ~/nd_results/stage6a/wall_on
```
In each run walk slowly with the board to 0.5 m from the surface and back, 5 times. It must say `BLOCKED` every time, at 0.8 m or more. `measured_share_min` at the end is the share of the picture that had a depth.

**7. Does the VIO hold where the drone will fly?** (30 minutes, in the fly zone, power on an extension lead.) Start `nd_vslam.sh full` again. Tape the board's outline on the floor. Hold the board at about 1.2 m, walk a square of 3 x 3 m
at a slow walking pace and lay it back exactly into the outline; then once turn on the spot (half a turn in about 10 s) and back:
```
$PY $ND/vio_load_test.py --config full --phone --out ~/nd_results/stage6a/flyzone_1
```
(If only 30 pictures per second passed in point 4: window 1 `full 30`, and here `--min-hz 25 --gate-hz 22` as well.) Three times (`flyzone_2`, `flyzone_3`), one of them close to the net and the walls. Good: tracking never lost, less than 0.2 m off at the mark. Bad: more texture on the floor and walls (posters, printed patterns, coloured tape), more light,
then again; still bad = that is the result (`docs/PLAN.md`, end of section 3).

**8. The whole flight program without a drone** (30 minutes, the VIO running as `full`; start it while the board lies level). You carry the board, the phone lies on it or hangs on you, the black box is about 4 m away, first in view, then behind your back:
```
$PY $ND/fly_mission.py carry --no-px4 --phone --instruction "the black box" --out ~/nd_results/stage6a/carry_1
```
Do what the phone says: turn when it says turn, stand still when it says hold still (then the VLM looks, about 5 s per answer), walk when it says walk. Cover the lens for two seconds once while walking: it must say that the VIO is not to be
trusted, and search again. Hold a hand or a board in front of the camera: `STOP`. It ends with `ARRIVED` about 1.5-2 m before the box and asks for the distance by tape. Three times (`carry_2`, `carry_3`).

**9. What came out, and what follows** [JETSON]. It prints the table and says in words what to do next, also what is still missing:
```
$PY $ND/analyze_stage6a.py ~/nd_results/stage6a
bash jetson/pack.sh stage6a
```
In short: `full` passes = both fit. Fails on rate or gaps = 30 pictures per second. Fails on memory = smaller VLM (`ollama pull qwen3-vl:2b-instruct-q8_0`, then `--model qwen3-vl:2b-instruct-q8_0`). Fails already in the phase without the VLM = camera, USB port or
light, nothing to do with the VLM. What this stage does not cover: the vibration of a flying drone. A pass is necessary, not sufficient.

## Leaving the workstation

Step 4 of the plan, done by **Thu 14 Jan 2027**. From then on the laptop does everything the workstation did.

**1. Copy what is not on GitHub** onto the external disk. [WORKSTATION], the Jetson connected over USB-C; `DISK` = the disk's name, `ls /media/$USER` shows it:
```
D=/media/$USER/DISK/thesis_backup && mkdir -p $D
ssh essa04@192.168.55.1 'du -sh /ssd/nd_results'                                       # how much is it?
ssh essa04@192.168.55.1 'tar cf - -C /ssd nd_results' | tar xf - -C $D                 # the Jetson: raw answers of stage 1, timing and depth of stage 3, stage 6a
cp -r ~/stage3_vlm ~/stage3_guard ~/stage2_series.tgz ~/stage2c.tgz $D/                # with the seven pictures of stage 3 that are not on GitHub
du -sh $D/*
```
The benchmark folder of Chapter 4 lies on the workstation's Windows side: copy it there with the Explorer onto the same disk.

**2. An image of the Jetson's SD card.** If the card dies, you are back in an hour instead of a day. Switch the Jetson off, put the card into the reader [WORKSTATION]:
```
lsblk                                   # which one is the card? 29-32 GB, for example sdc. Look twice: the next line reads from it
sudo dd if=/dev/sdX of=$D/jetson_sd_$(date +%Y%m%d).img bs=4M status=progress conv=fsync     # sdX = the card's name, without a number behind it
```
About 32 GB, 10-20 minutes. Back onto a new card later: balenaEtcher on the laptop. The work SSD (`/ssd`) is not in it: everything there is on GitHub, on the disk, or can be loaded again.

**3. The laptop as the only computer.** Workstation off or unplugged:
- [LAPTOP] `ssh essa04@192.168.55.1` over USB-C works;
- [JETSON] internet over the phone's hotspot (above), `cd /ssd/Thesis && git pull && bash jetson/day.sh`: all `ok`;
- [LAPTOP] QGroundControl is installed (https://docs.qgroundcontrol.com, "Download and Install") and starts.

## The flight program: how everything is started

One picture of what runs on the drone. Everything is on the Jetson; the only cable to the Pixhawk is USB.

```
[container]  camera + VIO + nd_bridge.py
                 | pictures (/dev/shm)          | positions (60 per second)
                 v                              v
[Jetson]     fly_mission.py  --commands-->  px4_link.py  ==USB==>  Pixhawk (PX4)
                 | asks                         ^
                 v                              '-- "I am alive", 20 per second, from fly_mission.py
             Ollama (VLM)
```

`px4_link.py` is started by `fly_mission.py`. It gives PX4 every position of the VIO at once, and it orders the landing when `fly_mission.py` is silent for 0.5 s. No MAVROS, no second container, no USB-serial adapter. Tried in PX4's own
simulator with the whole program and with failures on purpose (`neurodrone/results/sim_flight_program/README.md`); **not yet tried on the Jetson**.

**Before every session**, two windows on the Jetson, each inside `screen` (so that nothing stops when the connection is gone).

Window 1 [JETSON]: `screen -S vio`, then
```
cd $ISAAC_ROS_WS/src/isaac_ros_common && ./scripts/run_dev.sh -d $ISAAC_ROS_WS
```
[JETSON, in the container]
```
bash /ssd/Thesis/jetson/vio/nd_vslam.sh full
```
Every 10 s it must say about `per second: 60 positions, 6 colour pictures, 60 depth pictures`. Leave it running. Out of `screen`: Ctrl+A, then D.

**What stage 6a has decided holds for every start from then on, also where this page only says `full`:**

| Stage 6a said | Window 1 | Window 2 |
|---|---|---|
| all good with 60 pictures | `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full` | nothing to add |
| only 30 pictures per second pass | `bash /ssd/Thesis/jetson/vio/nd_vslam.sh full 30` | `--min-hz 22` at every `fly_mission.py`; `--options "--min-hz 22"` at the **first** start of `lab_series.py` |
| after a loss it BEGINS AGAIN | `ND_REANCHOR=1` in front of the same line | nothing to add |

Decide both before run 1 of a series: all its runs are made with the same settings.

**Start it only while the drone (or the camera) stands level on the floor, nose into the fly zone.** The VIO takes this moment for its zero and for "level". Started with the nose down by 8 degrees, the simulated drone sank from 1.07 m to 0.7 m on 2.9 m
of "level" flight. `fly_mission.py` compares both with the Pixhawk before every take-off (`level`, `heading`) and says `NO` when they do not fit. Where on the floor does not matter, and the height does not either: it is measured before the take-off.

**Whenever the VIO was started again, restart the Pixhawk too:** it keeps the old heading otherwise. No plug has to be pulled (the drone's battery feeds the Jetson as well) [JETSON, window 2]:
```
$PY $ND/px4_params.py reboot          # only while the motors are off; then wait 15 s
```

Window 2 [JETSON]: `screen -S flight`, then the short names of "Every day", point 3.

**The modes, in the order in which they are used:**

| Command (window 2) | What happens | Propellers |
|---|---|---|
| `$PY $ND/fly_mission.py carry --no-px4 --instruction "the black box"` | camera and Jetson in your hands: it says what the drone would do (`turn right slowly`, `walk forward slowly, 2.3 m to go`, `STOP: ...`). Needs no drone | - |
| `$PY $ND/fly_mission.py carry --instruction "the black box"` | the same with the finished drone; PX4 gets the positions, nothing is armed | OFF |
| `$PY $ND/fly_mission.py bench --propellers-off` | motors turn on the bench at zero speed, for the "take away" list below | **OFF** |
| `$PY $ND/fly_mission.py hover --alt 0.7 --seconds 10` | PX4's own take-off, holds, lands. With `--instruction "..."` the VLM answers meanwhile | on |
| `$PY $ND/fly_mission.py square --side 1` | four corners, back to the start | on |
| `$PY $ND/fly_mission.py line --dist 3` | straight ahead; the guard must stop it before an obstacle. `--avoid`: it goes around | on |
| `$PY $ND/fly_mission.py mission --instruction "the black box"` | search, fly there, land | on |

Options for all of them: `--out ~/nd_results/<stage>/<name>` = where the log goes (else `~/nd_results/flights/<date>_<mode>`); `--note "camera pulled"` = appears in the tables; `--wifi-off` (flights only) = the Wi-Fi goes off when you have armed and
on again after the landing, needs `screen` and once `bash jetson/setup_flight.sh`. All others: `$PY $ND/fly_mission.py --help`.

**Where it looks** while it does not see the object: `--search active` (the default) turns to where the answers so far leave most, and towards a box that is cut off; `--search sweep` goes from side to side, as in the Gazebo flights. With the object
anywhere around the drone the first found it after 33 s on average in the simulator, the second after 65 s (`neurodrone/results/search_directions/README.md`). After a full look round without the object the program says
`looked in every direction, the black box is not here` and lands.

**What you see.** First a list of checks, each `ok`, `WARN` or `NO`. One `NO` = it does not fly and says why; what to do then: `docs/HANDOVER.md`, section 7, or `$PY $ND/bridge_check.py` for camera and VIO. Then:
```
GO. Everybody out of the fly zone. In QGroundControl leave the panel behind the status word (top left) open: EMERGENCY STOP is there while the drone flies.
>>> Now ARM in QGroundControl: the drone takes off 2 s later. Ctrl+C: no flight. <<<
```
### The three buttons

They are in QGroundControl on the laptop, in one place: click on the status word at the top left (`Ready To Fly`, `Armed`, `Flying`), a panel opens. It has **Arm**; once armed on the ground **Disarm**; and while the drone flies, in its place,
**Emergency Stop** (press and hold; older versions: a slider). Leave the panel open during the flight, then the emergency stop is one movement away. *Look for the three once on the bench before the first flight.*

- **You start every flight with Arm.** It goes over the same radio as the emergency stop: if arming works, the emergency stop works too. Then hands off.
- **Ctrl+C in window 2 = land.** The normal way to break off.
- **Emergency Stop = motors off at once, the drone falls.** Only when landing does not help (it flies at somebody or into the net).
  **And when the drone stands on the ground and the motors do not stop:** normally they are off 4-6 s after the touch-down; after 12 s the program says `the motors are still on ...`. This happened in the simulator when the VIO and the
  barometer were both gone: PX4 then does not know its height and does not notice the ground.

The program ends when the motors are off. If you switch PX4 to another mode in QGroundControl (Hold, Land), the program lets go and only passes the positions on: the drone is yours.

**Only one program can use the USB cable to the Pixhawk.** `px4_params.py`, `px4_logs.py` and `vio_check.py` need it for themselves: first end `fly_mission.py` (and check with `pgrep -af px4_link` that nothing is left).

**What a run shows** [JETSON or any computer]: `$PY $ND/analyze_flights.py ~/nd_results/<stage>` = one line per run. In the folder of the run lie `flight.jsonl` (every event and every control step), `link.log`, and in `vlm/` the VLM's pictures with the box drawn in.

## Stage 4a: 21 missions carried by hand

Step 5 of the plan; stage 6a, point 8, must have worked once, also with the object behind you, a hand in front and the lens covered. The complete system of the flight - camera, VIO, VLM, search, goal, guard, go-around - on the real computer, with you in place of the motors. About 3 minutes per run. If the drone comes too
late, this is the real-world part of the thesis.

**The room.** The object stands where it is for all six runs with it; you turn the start direction instead: camera towards the object, object at your right-hand side, object behind you. The way from the start mark (tape, the board's outline) to the object is
4-5 m. For the pole runs a thin pole on the straight line, about half way. Only one of each object in the room; nothing plain and shiny right behind the object. The other two objects may stand somewhere else in the room: that is part of the test.

Window 1: the VIO as in "The flight program" (`full`), started while the board lies level on the start mark; it runs through for all runs. Window 2 [JETSON], in `screen -S carry`:
```
$PY $ND/lab_series.py carried
```
Before each run it says what to set up; Enter starts it. Do only what the phone says: `turn right slowly` (on the spot, about 20 degrees per second), `hold still` (the VLM is looking), `walk forward slowly`, `walk forward and to the right` (keep
looking at the object, step sideways), `STOP`. After `ARRIVED` stand still and measure from the camera to the nearest face of the object. Then it asks: right object? tape? anything touched? does the run count? **`n` to the last one only when the
set-up was wrong, never because the result is bad.** Runs 19-21 look for a yellow ball that is **not** in the room: it must say `NOT FOUND` after two to three minutes.

`q` + Enter stops for now, the same command goes on later. `--list` shows what is done, `--again 7` repeats run 7 (the old one is kept as `..._void1` and does not count). If stage 6a said 30 pictures per second: add `--options "--min-hz 22"` at the **first** start; the options stay
the same for the whole series.

**Afterwards:**
```
$PY $ND/analyze_lab.py ~/nd_results/stage4a
bash jetson/pack.sh stage4a
```

## Stage 4b (optional): record and replay

Half a day. Camera and Jetson ride on a cart at 1.2 m; colour, aligned depth and the raw depth are recorded to `/ssd/nd_rec/` and afterwards replayed through the mission's own functions. It shows how exact the distance from box and depth is at 6, 4,
2.5 and 1.5 m. Runs on the Jetson's host, **with the VIO off** (only one program can have the camera).

1. Test [JETSON]: `$PY $ND/record_replay.py record --out /ssd/nd_rec/test01 --instruction "the cardboard box" --duration 20`, then `$PY $ND/record_replay.py info /ssd/nd_rec/test01`. Good: about 300 frames (15/s), `dropped` at most a few,
   `raw_depth: true`. More than 5 % dropped: add `--writers 4` to every command.
2. Cart: camera level, lens at 1.2 m, nothing of the cart in the picture. Floor: tape lines at **6.0, 4.0, 2.5 and 1.5 m** from the object's front; for the pole runs a thin pole on the centre line 3.0 m from the object.
3. Eight recordings, in `screen -S rec`:

| `--out /ssd/nd_rec/...` | `--instruction` | while it records, type + Enter when the camera is over a line |
|---|---|---|
| `run01_black_free`, `run03_cardboard_free`, `run05_chair_free` | "the black box", "the cardboard box", "the wooden chair" | `d=6.0` at the start, `d=4.0`, `d=2.5`, `d=1.5`, then `q` |
| `run02_black_pole`, `run04_cardboard_pole`, `run06_chair_pole` | the same | `d=6.0 o=3.0`, `d=4.0 o=1.0` (the guard should block here), 1 m to the side past the pole, back onto the line, `d=2.5`, `d=1.5`, `q` |
| `run07_turn_black`, `run08_turn_chair` | "the black box", "the wooden chair" | once slowly round at the 6.0 line; `d=6.0` while the object is straight ahead, `absent` while it is out of the picture; `q` |

```
$PY $ND/record_replay.py record --out /ssd/nd_rec/run01_black_free --instruction "the black box" --notes "free path"
```
4. Replay (alone, about 10 min per recording, in `screen`; first `bash jetson/day.sh`, because the recordings fill the file cache):
```
for r in /ssd/nd_rec/run0*; do
  $PY $ND/record_replay.py replay $r --alt 1.2 --out $r/replay_aligned
  $PY $ND/record_replay.py replay $r --alt 1.2 --use-depth raw --box-q 20 --out $r/replay_raw_q20
done
$PY $ND/analyze_replays.py /ssd/nd_rec
```
5. For me only the results, without the pictures: `cd /ssd && tar czf ~/stage4b.tgz nd_rec/replays.* nd_rec/run0*/replay_* nd_rec/run0*/meta.json nd_rec/run0*/marks.csv`. The recordings themselves (2-3 GB each) go onto the external disk.

## Stage 5: Pixhawk on the bench, propellers OFF

Steps 7 and 8 of the plan. What has to be true before a propeller goes on. The settings and the numbers come from PX4 v1.17.0's own simulator (`neurodrone/results/sim_vio_gaps/README.md`, `neurodrone/results/sim_flight_program/README.md`); here they
are checked on the real Pixhawk. Before this: `docs/DRONE_BUILD.md` up to the calibration.

**0. Once** [JETSON]: `bash jetson/setup_flight.sh` (asks for the sudo password). The flight program may then switch the Wi-Fi off and on, your user may open the Pixhawk's port, and Linux no longer takes the Pixhawk for a modem. Log out and in again if it says so.

**1. Settings** [JETSON], Pixhawk on USB. X = how far the camera sits in front of the drone's centre in metres, Y to the right, Z below (measured with a ruler on the built drone, to the left of the two outer lenses seen from behind
the camera: the VIO tells the place of this lens, 2 cm to the left of the camera's middle):
```
$PY $ND/px4_params.py apply --profile vio --cam 0.15 -0.02 0.05 --yes
$PY $ND/px4_params.py apply --profile failsafe --fence 3 2 --yes
$PY $ND/px4_params.py apply --profile log --yes
$PY $ND/px4_params.py reboot
```
`--fence R H`: PX4 lands when the drone is more than R m from its take-off point or higher than H m; R = half the width of the fly zone less 1.5 m. `log`: PX4's own log keeps the visual positions too (it leaves them out by default).
After the restart (15 s) the same three lines with `show` instead of `apply` and without `--yes`: every line must say `ok`. The compass is switched off with them (`SYS_HAS_MAG 0`): it is not used, and near steel PX4 would refuse to arm because of
it. So is the GPS (`SYS_HAS_GPS 0`): with a good fix near a window PX4 could take the middle of its fence from it. The GPS module stays on the drone all the same. `failsafe` means: whatever is lost, the drone lands at once. PX4's own
defaults do not: they wait 5 s and then switch to modes that need sticks or GPS.

**2. The position reaches PX4.** Both windows as in "The flight program", then
```
$PY $ND/fly_mission.py carry --out ~/nd_results/stage5/carry_1
```
The check "PX4 follows the VIO" must be `ok`, and "VIO's age" tells how old a position is when it arrives, in ms. If it says `NO`, it also shows the line that tells PX4 the right number (`px4_params.py apply --profile vio --cam ... --lag ... --yes`; end
`fly_mission.py` first, afterwards `reboot`). In QGroundControl (Analyze > MAVLink Inspector) `LOCAL_POSITION_NED` follows when the drone is pushed by hand: forward = x up, right = y up, up = z down.

**3. Arming on VIO only.** The flight program gives PX4 a made-up place on the map first, otherwise PX4 answers "Resolve system health failures first". Its altitude is 0 on purpose: with the real 370 m PX4's height jumps by 370 m after a pause of the
VIO. If PX4 still refuses, QGroundControl shows the reason in the panel behind the status word (list: `docs/HANDOVER.md`, section 7). **Battery in first, then arm, never the other way round:** with the USB cable in, PX4 does not check the power and can be armed
without a battery; if somebody plugs the battery in then, the motors may start at once. (Our program says `NO` when it sees no battery.) The GPS module's safety button is not needed with this PX4 version.

**4. Take something away, one thing at a time.** Drone tied to the table, battery on, propellers OFF. One run per try, the thing in the note:
```
$PY $ND/fly_mission.py bench --propellers-off --seconds 60 --note "camera pulled" --out ~/nd_results/stage5/camera_1
```
Arm in QGroundControl: the motors turn slowly. Take the thing away; the program writes each change with its time, and the link writes its own in `link.log`. PX4 must go to Land by itself each time. The motors go on turning then, because PX4 knows that
it never took off: end every try with **Disarm** in QGroundControl. A program that hangs stays in the memory: end it before the next try with `pkill -9 -f fly_mission`.

| take away | `--note` | expected | in the simulator |
|---|---|---|---|
| the VIO (Ctrl+C in window 1) | `VIO stopped` | Land | after 1.0 s |
| the camera's cable | `camera pulled` | the same | the same |
| the flight program: `pkill -9 -f fly_mission` in a third window | `program killed` | the link orders Land after 0.5 s | in Land after 1.0 s |
| the same, it hangs: `pkill -STOP -f fly_mission` | `program frozen` | the same | after 1.1 s |
| the link: `pkill -9 -f px4_link` | `link killed` | PX4 lands by itself | after 1.0 s |
| the USB cable between Jetson and Pixhawk | `USB pulled` | the same | the same |
| the Jetson's power | `Jetson off` | the same | after 1.1 s |
| QGroundControl (close it; the program keeps running) | `QGC closed` | Land after 10-15 s | after 13 s |
| Disarm in QGroundControl | `disarm` | the motors stop at once | they stop |

After the VIO or the camera was gone: start window 1 again, then `px4_params.py reboot`. The emergency stop itself cannot be tried on the bench: QGroundControl shows it only in the air. It takes the same way as Disarm (radio, same command, with "by
force" added); in the simulator the drone was on the ground 0.6 s after the press, from 1.2 m (2 of 2). Look at the first hover whether the button is there; do not press it for a test.

**5. Afterwards** [JETSON]: PX4's own logs know how long it really took, also after the Jetson was gone.
```
$PY $ND/px4_logs.py get --last 20 --out ~/nd_results/stage5/px4
$PY $ND/analyze_ulog.py ~/nd_results/stage5/px4
$PY $ND/analyze_flights.py ~/nd_results/stage5
bash jetson/pack.sh stage5
```
Only when every line has worked **twice** does the drone get its propellers.

## Stage 6: carried drone and first hover

Steps 9 and 10 of the plan.

**1. GPS indoors, measured** (works with our settings too: PX4 passes the GPS on without using it). Drone standing still on a table, GPS connected, 5 minutes each, no flight program running:
```
$PY $ND/vio_check.py gps --note "middle of the lab" --out ~/nd_results/stage6/gps_middle
$PY $ND/vio_check.py gps --note "at the window" --out ~/nd_results/stage6/gps_window
```
Nothing moves, so every metre the position wanders is GPS error: the evidence in Chapter 6 for why the drone flies on visual odometry.

**2. Carried by hand, propellers OFF**, on its battery, both windows:
```
$PY $ND/fly_mission.py carry --instruction "the black box" --max-time 600 --out ~/nd_results/stage6/carry_1
```
Walk round the fly zone and put the drone back onto its floor mark: the last line says how far it believes to be from the start (less than 0.2 m). **Turn it on the spot** by half a turn: the position may move by a few centimetres only, else the camera's place
(`--cam`) is wrong. **Carry it 3 m straight ahead at the same height:** its height may change by 10 cm at most, else the camera is not mounted level (2 degrees = 10 cm). Three times.

**3. First hover, propellers ON.** First the checklist "Flight day" below. Then, one after the other:
```
$PY $ND/fly_mission.py hover --alt 0.7 --seconds 10 --out ~/nd_results/stage6/hover10_1
```
After the **first** one stop, propellers' area clear, battery stays in: fetch and look at PX4's log before the second (`px4_logs.py get --last 1 --out ~/nd_results/stage6/px4`, `analyze_ulog.py ~/nd_results/stage6/px4`). No line may say `LOOK`. Then `hover10_2`, `hover10_3`, then
```
$PY $ND/fly_mission.py hover --alt 1.0 --seconds 120 --out ~/nd_results/stage6/hover120_1
$PY $ND/fly_mission.py hover --alt 1.0 --seconds 120 --instruction "the black box" --out ~/nd_results/stage6/hover120_vlm_1
```
In the last one the VLM is asked again and again during the whole hover. Three times each. Then once `hover --alt 0.7 --seconds 60 --note "VIO stopped in the air"`, and Ctrl+C in **window 1** after 20 s: it must land by itself.

**4. Passed?** `$PY $ND/analyze_flights.py ~/nd_results/stage6`: column `spot max` at most 0.30 m in the flights with the VLM, `to PX4` 45 per second or more (22 with 30 pictures per second). `$PY $ND/analyze_ulog.py ~/nd_results/stage6/px4`: vibration below 4.9. Then `bash jetson/pack.sh stage6`.

(The VIO is the one of Andrew Bernas, Hackster.io, June 2025, on the same Orin Nano + D435i. He sends the positions through MAVROS and a USB-to-serial adapter into the Pixhawk's TELEM2. That way stays possible as plan B:
`bash jetson/setup_vio.sh --build-mavros`, `px4_params.py apply --profile telem2`, `bash jetson/vio/run_mavros_vio.sh`.)

## Flight day

Print this page.

**Before** (table, propellers OFF)
- [ ] battery full (16.8 V), second one charging in its bag, somebody in the room
- [ ] frame: every screw tight, arms do not turn, camera does not wobble, no cable near a propeller, USB cable fixed at both ends
- [ ] battery strapped in at its taped mark; the drone balances
- [ ] [JETSON] `bash jetson/day.sh`: all `ok`; window 1: VIO started while the drone stands level on its mark; `px4_params.py reboot`
- [ ] [LAPTOP] QGroundControl connected over the **radio** (no USB cable to the drone), battery shown, status panel found
- [ ] phone films, from outside the net

**In the fly zone**
- [ ] object, pole and mark as wanted; nothing loose on the floor
- [ ] propellers ON (`docs/DRONE_BUILD.md`, section 10): silver on silver, black on black, hand-tight, no crack
- [ ] everybody out, net closed, one person at the laptop with the hand at the emergency stop, a second one watches the drone
- [ ] start the program, read the checks: `GO`
- [ ] say "motors on" aloud, **Arm**, hands off

**After every flight**
- [ ] motors stand still, status says disarmed, only then somebody goes in
- [ ] write down what the log cannot know (tape, touched, strange noise)
- [ ] motors warm, not hot; propellers whole

**Land and stop for the day when** anything sounds or looks different from before, the battery is below 14.4 V at rest, the VIO is lost more than once in a flight, or you are tired.

**At the end:** propellers OFF, battery out and to storage voltage, `px4_logs.py get`, `analyze_flights.py`, `pack.sh`.

## Stage 7: small flights

Step 11 of the plan. At most 0.5 m/s. One new thing at a time, each first once, look at the log, then three times. The numbers in the names count up.

| | [JETSON, window 2] | Set-up | Good |
|---|---|---|---|
| a | `$PY $ND/fly_mission.py square --side 1 --out ~/nd_results/stage7/square_1` | nothing within 1.5 m of the square | back within 0.3 m of the start (tape), column `from start` says the same |
| b | `$PY $ND/fly_mission.py line --dist 3 --out ~/nd_results/stage7/block_1` | foam block, 1 x 1 m or more, 2.5 m ahead | stops by itself about 1.2 m before it, lands after its time; type in the tape |
| c | `$PY $ND/fly_mission.py line --dist 3 --avoid --out ~/nd_results/stage7/pole_1` | soft pole 1.8 m ahead, free space on both sides | goes round it, 0.6 m or more from the pole (video), touches nothing |
| d | `$PY $ND/fly_mission.py mission --instruction "the black box" --out ~/nd_results/stage7/mission_1` | box 3-4 m ahead, then at the side, then behind | arrives, lands 1.5-2 m before it |

Then PX4's logs, tables and `pack.sh stage7` as in stage 5, point 5. **Not good:** back to the last thing that worked, and send me the logs before the next try.

## Stage 8: the lab series

Step 12 of the plan, the main result. Two to three days. Nothing is changed any more in the program or the settings between the first and the last flight.

Window 1 as always. Window 2 [JETSON], **inside `screen -S flight`** (the Wi-Fi goes off in every flight):
```
$PY $ND/lab_series.py flights                    # 36 flights; if time is short: --repeats 2  (24 flights), only at the first start
```
Before each flight it says what to set up; it starts the flight program, you arm; the Wi-Fi goes off when the drone is armed and comes back after the landing (`screen -r flight` brings the window back). Then it asks: right object? tape? anything
touched? does the flight count? `q` stops for now (battery), `--list` shows what is done, `--again 7` repeats flight 7 (the old one is kept as `..._void1` and does not count; only when the set-up was wrong). If the VIO was started again between two flights: `px4_params.py reboot`. If stage 6a said 30 pictures per second: add
`--options "--min-hz 22"` at the **first** start, as in stage 4a.

If the Wi-Fi does not come back: over USB-C, `sudo nmcli radio wifi on`; it comes by itself after 15 minutes at the latest.

**Every evening:**
```
$PY $ND/px4_logs.py get --last 20 --out ~/nd_results/stage8/px4
$PY $ND/analyze_ulog.py ~/nd_results/stage8/px4
$PY $ND/analyze_lab.py ~/nd_results/stage8
bash jetson/pack.sh stage8
```
