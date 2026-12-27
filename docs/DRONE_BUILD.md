# Building and setting up the drone, step by step
State of 27 Dec 2026, written **before the kit arrived**, from the official pages. The link stands behind each fact; all links are in section 13. Nobody has done these steps with our parts yet.
- **NOT CONFIRMED** = no official page was found for this. Look at your kit, do not trust the text.
- Commands are marked **[LAPTOP]** or **[JETSON]**. No step in this file needs the **[WORKSTATION]**.
- The order of `docs/PLAN.md` counts. Our own commands are explained in `jetson/README.md`; this file only points to them. If the two differ, `jetson/README.md` counts.

> **The short version**
>
> | | What | Section | Time for a beginner |
> |---|---|---|---|
> | 1 | Check the parts, lay out the tools, learn the charger | 1 | 1 h |
> | 2 | Build the frame: rods, plates, power board, legs, arms | 2.1 | 2-4 h |
> | 3 | Mount Pixhawk, radio, GPS, Jetson, camera, battery. Find the balance point. Weigh | 2.2-2.4 | 2-3 h |
> | 4 | Plug in all cables without power. Make the Jetson's power lead | 3.1-3.4 | 2-3 h |
> | 5 | USB only: QGroundControl, PX4 v1.17.0, airframe | 4 | 1 h |
> | 6 | USB only: calibrate the motion sensors | 5 | 45 min |
> | 7 | USB only: our own settings, then read them back | 9 | 1 h |
> | 8 | Radio. **Only now the battery for the first time:** measure the Jetson's lead, then the battery settings | 6, 3.5, 7 | 2 h |
> | 9 | Motor test **without propellers** | 8 | 1 h |
> | 10 | Tests of `docs/PLAN.md` steps 8 and 9. **Only then the propellers** (step 10 of the plan) | 9, 10 | days 4-8, then week 2-3 |
>
> Lines 1-9 are step 7 of the plan (days 1-3). The times are estimates. PX4's own pages say 55 minutes for the [V2 kit][build5x] and 3.75 hours for the [older X500][oldx500]; a first build takes longer.

## 0. What this is, and the safety rules
This is the guide from the closed boxes to a drone that is ready for its first hover in the lab's fly zone.

**Words.** Pixhawk = the small computer that balances the drone. PX4 = the program inside the Pixhawk. QGroundControl (QGC) = the laptop program for it. ESC = motor controller, one per motor.
Power module (PM02) = feeds the Pixhawk and measures the battery. Power board = splits the battery's power. LiPo = the type of battery. 4S = four battery cells in a row. Airframe = PX4's word for the type
of drone. Arm / disarm = motors may turn / are off. VIO = position worked out from camera pictures. Failsafe = what PX4 does when something fails. CW / CCW = clockwise / counter-clockwise, always seen from above.

**Safety rules**
1. **The propellers stay in their bag until step 10 of `docs/PLAN.md`.** No "only a quick try".
2. Battery: in last, out first, and **never plug it in while the drone is armed**. Before you touch a cable, a plug or a motor: battery out.
3. Charge only in the LiPo bag, on stone or metal, while you are in the room. Swollen, dented, hot or smelling battery: do not use it, tell the lab.
4. Plus and minus of the battery must never touch: no loose screws or tools on the table, tape over open plugs.
5. Before every motor start: drone tied down, safety glasses on, hands, hair and cables away, say "motors on" aloud. Others stay 2 m away.
6. With propellers: only in the closed fly zone. **Nobody is inside, you too stand outside the net**, the laptop open at the emergency stop.
7. After a flight: motors stand still, disarmed, then one person goes in and pulls the battery. Propellers off again.
8. For everything with the battery (sections 3.5, 7, 8, 10) a second person is in the room and knows where the fire extinguisher is.

## 1. What you need on the table
"Order list" = our list of 5 Nov 2026. Compare it with what really comes.

| Part | What for | Have / buy |
|---|---|---|
| Holybro "PX4 Development Kit X500 V2", **433 MHz** version with M10 GPS and Pixhawk 6C | the drone | ordered (premium-modellbau.de). Check at once: does 433 MHz stand on both radios? |
| Holybro depth camera mount for S500 / X500 / X500 V2 | holds the D435i | ordered |
| **One** battery Gens Ace 4S 5000 mAh 14.8 V 60C, XT90 plug, and the Holybro adapter XT90 male to XT60 female | flight power | ordered |
| Second battery and a second adapter | one charge is good for about 5 short flights (`docs/PLAN.md`, step 12); then charging takes more than an hour | only "optional" on the order list: **buy if not there** |
| Charger ISDT K1 Duo | charges two batteries up to 6S, mains plug built in | ordered |
| LiPo bag | keeps a battery fire inside while charging and storing; many labs demand it | only "optional" on the order list: **buy if not there** |
| XT30 plug and socket with 10 cm cable (18 AWG) + barrel plug 5.5 x 2.5 mm with screws (Delock 65487) | you **make** the Jetson's power lead from them (section 3.4) | ordered. 10 cm is short: measure the way from the power board to the Jetson |
| USB-A to USB-C **data** cable | Jetson to Pixhawk | ordered, 1 m long. Fix both ends and tie up the rest, no loop near a propeller. One of 20-30 cm is easier to fix |
| Hex keys 1.5, 2.0, 2.5 mm; socket wrench 5.5 mm for the M3 nuts | almost all screws and nuts | the kit brings hand tools ([Holybro][holy]) and a small cross wrench ([PX4][build]). The sizes are from PX4's page for the [older X500][oldx500]. NOT CONFIRMED for the V2: check on your kit |
| Phillips screwdriver 3 mm, small flat screwdriver, wire cutter, tweezers | plugs, cable ties, small parts | have / buy |
| Multimeter (measures volts), with beep test | before the first battery, section 3.5 | ask the lab, else buy |
| Scale up to 3 kg or more, ruler, tape measure, spirit level (or phone) | weight, camera place, level parts | have; a kitchen scale is good enough |
| Thread locker, medium strength (blue) | one small drop, only where a screw turns into **metal** and has no locknut. Never on plastic, never on propellers. Not sure? Leave it out | buy |
| Cable ties; double-sided foam tape; heat-shrink tube or insulating tape | cables away from the propellers; Pixhawk, radio, small boxes; the Jetson's lead | ties are in the kit ([picture][build5x]), foam pads in the Pixhawk's box ([PX4][quick]). Buy more of each |
| Foam or rubber dampers | under the camera, against shaking | buy (`docs/PLAN.md`, section 5) |
| Spare propellers | they break | the kit has 6 = one spare pair ([Holybro][holy]). Buy 2 more sets (`docs/PLAN.md`, section 5), but **wait for the kit** and buy the type printed on yours: PX4 calls the 1045 of its page "superseded" ([PX4][build5x]) |
| microSD card for the Pixhawk | flight logs | comes with the Pixhawk ([PX4][quick]) |
| Two straps or a rope, safety glasses, coloured tape, pen | tie the drone down, mark parts | have / buy |

**Charger settings for our battery (4S, 5000 mAh)**

| Setting | Value |
|---|---|
| Battery type | **LiPo**. Not "LiHV", not "Li-Ion" |
| Cells | **4S**. One cell is 3.7 V on paper, so the label says 14.8 V ([PX4][bat]) |
| Full | 4.2 V per cell = **16.8 V** ([PX4][build]) |
| Current | at most **5.0 A** = "1C", one times the capacity ([what C means][chem]); 2.5 A if you have time. If the label on the battery allows less, the label counts |
| Plugs | always both: the thick XT90 and the thin balance plug |
| Storage (no flight for some days) | the charger's **Storage** program. Usual value: about 3.8 V per cell = 15.2 V. NOT CONFIRMED: check the paper of battery and charger |
| Lowest | 3.5 V per cell = **14.0 V** while flying. 3.0 V per cell = 12.0 V damages the battery ([PX4][bat]) |

## 2. Mechanical assembly
Every picture on [PX4's build page][build] opens a short video. **Watch the video of a step first, then do it.** Order, screws and numbers below come from that page and from its [sister page][build5x].
The screw bags have labels with the size. Tightening force: NOT CONFIRMED (no page gives a number): short hex key, two fingers, stop when it is firm. Carbon plates crack.

### 2.1 The frame
1. Lay everything out and compare it with the picture "what's inside" on the [sister page][build5x].
2. Press the rubber rings into the 8 hangers (small black holders for the rods). Fingers only, nothing sharp.
3. Screw the battery board to its two clips, and 4 hangers to the platform board (the small plate with slots): sunk screws M2.5 x 6, 12 pieces.
4. Push all onto the two rods. Order from the rear to the front: platform board, hanger, battery board, hanger, **free end** (the camera goes there).
5. Bottom plate: 4 screws M3 x 14 through the plate, a nylon spacer M3 x 5 on each, the power board on top, 4 locknuts M3.
6. Screw the bottom plate to the 4 single hangers on the rods: 8 socket screws M2.5 x 6.
7. Legs: loosen the screws at the cross bar, push the upright tube in, tighten. Then screw both legs to the bottom plate: socket screws M3 x 8.
8. Lay the power module's cable and the Jetson's lead (section 3.4) **now**. Under the top plate there is little room later.
9. Arms: motors and ESCs are already in them. Each arm has a number (M1-M4) on a label at its cable. The same numbers are printed on the plate, with an arrow for the turning direction. The arrow in the middle of the
   top plate shows the front; "X500 V2" is printed at the front edge, "Holybro" at the rear edge. **M1 front right, M2 rear left, M3 front left, M4 rear right.**
10. Plug the four yellow XT30 plugs of the arms into four **Out** sockets of the power board. The six sockets are equal.
11. Pull the thin white-black signal cables up through the openings of the top plate. Put the top plate on.
12. 16 screws M3 x 38 with flange nuts M3. First all of them loose. Only when all four arms sit right, tighten them crosswise.

### 2.2 What goes on the frame, and where
13. **Pixhawk:** middle of the top plate, flat, its arrow to the front, on the foam pads from its box. As near to the balance point as possible ([PX4][quick]).
14. **PWM box** (small black box, "PWM IN" on one side, "PWM OUT 1-8" on the other; two are in the box, you need one): with tape beside the Pixhawk or under the top plate.
15. **Radio** (the one marked AIR, section 6): with tape on the top plate, antenna up, away from propellers and camera.
16. **GPS mast:** 4 screws M3 x 10 with locknuts M3 on the platform board at the rear ([PX4][build]), or on the top plate if the Jetson needs the room. GPS glued on top, arrow to the front. We do not fly with GPS,
    but it holds the buzzer. Tighten the mast well: loose parts shake the drone ([PX4][vib]).
17. **Jetson:** on the platform board, under the rear of the drone, as in PX4's [picture][build] of a small computer. Kit screws: M2.5 x 12, spacers M2.5 x 5, locknuts M2.5, 4 each.
    NOT CONFIRMED that the holes fit (PX4 writes "TBD"; the picture shows a Raspberry Pi): check on your kit; else foam and cable ties. Size 103 x 90.5 x 35 mm ([NVIDIA][nvspec]).
    **Carbon conducts electricity: the underside of the Jetson must never touch a carbon plate.** Fan free, power socket and USB sockets easy to reach.
18. **Camera:** Holybro mount on the free front ends of the two rods ([PX4][build]). Its USB cable is 30 cm long: try the way to the Jetson before you fix the Jetson.
    - Lens straight to the front, right way up (thread for the tripod at the bottom). Level: put a spirit level on the camera and on the top plate, both must show the same (within 1 degree).
    - Free view: no propeller, leg or cable in the picture. Look at it: [JETSON] `cd /ssd/Thesis && ~/nd_venv/bin/python neurodrone/scripts/rs_preview.py`, then [LAPTOP] browser `http://192.168.55.1:8090`. Ctrl+C ends it.
    - Soft: thin foam or rubber between mount and camera. Cameras do not like shaking ([PX4][vio]). But it must not wobble: push it, it must come back to the same place.
    - Use only the screws that come with mount or camera, and never force them. NOT CONFIRMED: thread and longest screw of the D435i.
19. **Battery:** on the battery board under the body, on the rubber pad, both straps tight, cable to the rear. **Do not connect it.**

### 2.3 The balance point (centre of gravity)
PX4 takes for granted that it lies in the middle between the four motors ([airframe file][4019]: all four at the same distance).
1. Everything is mounted, the battery is strapped in but not connected, no propellers.
2. Put one finger under the left and one under the right edge of the top plate, exactly halfway between front and rear motors. Lift the drone 2 cm.
3. The nose goes down = too heavy in front: push the battery board to the rear. The tail goes down: push it to the front. Until it stays level.
4. The same with the fingers under the front and the rear edge. If one side goes down, move radio, PWM box or cables.
5. Mark the battery's place with tape. It goes to this place before **every** flight. Mark the balance point on the top plate with a small cross: you need it in section 9.

### 2.4 Weight and motors
| Part | Grams | From |
|---|---|---|
| Kit: frame, motors, ESCs, power board | 610 | [Holybro][holy] |
| Pixhawk 6C / power module | 59 / 20 | [PX4][pix] / [PX4][pm02] |
| GPS | 32 | [PX4][gps], for the M8N / M9N. M10: weigh it |
| Jetson developer kit | 175 | [NVIDIA][nvspec] |
| Battery, camera with mount, SSD, radio, mast, cables | weigh them | our guess: battery 500, camera 72, the rest 150-250 |
| **Together** | **about 1.6-1.8 kg** | a guess until you have weighed it |

1. Put the complete drone on the scale, the propellers in their bag beside it. Write the number down: the thesis needs it (Chapter 3, table of the hardware).
2. Compare: Holybro says that the kit carries **about 1 kg of load with a 4S 5000 mAh battery at 70 % power** ([Holybro][holy]). So at 70 % the motors lift about 610 + 500 + 1000 g = **2.1 kg**.
3. Full power is more: about 2.1 / 0.7² = 4.3 kg, if the thrust grows with the square of the power (our assumption). 4.3 kg / 1.7 kg = 2.5. The usual rule is: at least 2.
4. **More than 2.1 kg on the scale: do not fly, ask first.** NOT CONFIRMED: Holybro's own thrust table of the 2216 KV920 motor was not opened.

## 3. The wiring
Sections 3.1 to 3.4 are done **without battery and without USB**. Take the power away before you plug anything ([PX4][asm]).

### 3.1 What goes where
| From | Plug | To | Plug | It carries | If it is missing or wrong |
|---|---|---|---|---|---|
| Battery | XT90 | adapter, then power module PM02 | XT60 | all power, 12.8-16.8 V | nothing works |
| Power module, other end | XT60 | power board, **BAT IN** | XT60 | battery voltage for motors and Jetson | the Pixhawk lives, motors and Jetson are dead |
| Power module, small white socket | cable with 6 wires | Pixhawk **POWER1** | 6-pin | 5.2 V for the Pixhawk ([PM02][pm02]), battery volts and amperes | no battery shown in QGC; our program says `NO` (in `carry`, where nothing is armed, only `WARN`) |
| Power board, 4 x **Out** | XT30 | the ESCs in the arms | XT30 | battery voltage | this motor is dead |
| ESC signal cables M1-M4 | flat plug, 2 wires | PWM box, **PWM OUT** 1-4 | **white wire up**, black wire down ([PX4][build]) | speed order for each motor | motor does not turn |
| PWM box, **PWM IN** | cable with many wires | Pixhawk **FMU PWM OUT** | 10-pin | the orders for all motors | no motor turns |
| GPS | thick black cable | Pixhawk **GPS1** | 10-pin | GPS, compass, buzzer, safety button | no sounds |
| Radio AIR | cable with 6 wires | Pixhawk **TELEM1** | 6-pin | data 57600 baud, power for the radio | no arming, **no emergency stop: no flight** |
| Radio GROUND | micro-USB (USB-C adapter in the box) | laptop | USB | the same data | the same |
| Jetson | USB-A | Pixhawk, socket on its side | USB-C | commands **and** positions | in flight: the drone lands. Fix the cable with a tie |
| Power board, a free **Out** | XT30 | Jetson, round power socket | 5.5 x 2.5 mm, **centre = plus** | battery voltage | Jetson stays off. **Wrong way round can destroy it** (3.4, 3.5) |
| Camera D435i | USB-C, its own cable | Jetson | blue USB-A (all four are USB 3.2, [NVIDIA][nvusb]) | pictures, camera motion | no position, no flight |
| microSD card | - | Pixhawk, card slot | - | flight logs | warning "Missing FMU SD Card", no logs |

These stay empty: **POWER2, GPS2, TELEM2, TELEM3, DSM, PPM/SBUS RC, SBUS OUT, I2C, CAN1, CAN2, I/O PWM OUT** and the small white **USB** socket on top. We have no remote control.
The power module sits **between** the battery and the power board. Its two XT60 ends are different, so it fits only one way.

### 3.2 The motors
| Motor | Place, seen from above | Turns | Tip of the motor shaft | PWM OUT | In QGC |
|---|---|---|---|---|---|
| **M1** | front right | counter-clockwise (CCW) | silver / white | 1 | AUX 1 = Motor 1 |
| **M2** | rear left | counter-clockwise (CCW) | silver / white | 2 | AUX 2 = Motor 2 |
| **M3** | front left | clockwise (CW) | black | 3 | AUX 3 = Motor 3 |
| **M4** | rear right | clockwise (CW) | black | 4 | AUX 4 = Motor 4 |

From the [airframe file of v1.17.0][4019] and PX4's [drawing "Quadrotor x"][airframes]. The print on the top plate says the same. Colours of the tips: [older X500 page][oldx500] (black = clockwise, white = counter-clockwise).

**FMU PWM OUT, not I/O PWM OUT.** PX4's build page has the motors there. It is the faster way, and the digital motor signal "DShot" works only there ([PX4][asm]).
QGC calls **FMU PWM OUT** "PWM AUX" and **I/O PWM OUT** "PWM MAIN" ([PX4][quick]). (The Pixhawk's wiring page names I/O PWM OUT for motors. We do not follow it.)

### 3.3 The Jetson's power: what is allowed
- NVIDIA allows **9 to 20 V** at the round socket. The plug is 5.5 mm outside, for a 2.5 mm pin, **centre = plus**, at most 3.5 A ([NVIDIA, carrier board specification v1.1, pages 3, 26, 27][nvspec]).
- Our battery gives 16.8 V when full and 14.0 V at the lowest while flying. Even 12.8 V is still inside 9-20 V. So **no voltage converter is needed**.
- The **Out** sockets of the power board give the battery's voltage: the board has one input "BAT IN" and six equal "Out" and no converter (pictures on the [build page][build]); the ESCs hang on the same sockets. Measure it all the same (3.5).
- Our own tests: 17 W on average with the VLM answering without a break (stage 1), at most 18.8 W in the simulated missions (stage 2). That is about 1.3 A at 14 V; the plug is good for 3.5 A. The VIO comes on top (not measured yet).
- NOT CONFIRMED: the NVIDIA document is from 2023, for the "Orin Nano Developer Kit". Check your "Super" kit: the label on its own 19 V supply must show plus in the middle.
- The Jetson has one power socket: on the table its own 19 V supply, on the drone the lead. Never plug the 19 V supply into the power board.

### 3.4 Making the Jetson's power lead
You make it from two parts. Nothing is connected to battery or Jetson while you work. In words, it looks like this:
```
power board, "Out"        XT30 half with the two PINS                  barrel plug
   plus   (+) =========== pin === red wire ====== screw "+" ========== INNER contact: the metal inside the hole in the middle
   minus  (-) =========== pin === black wire ==== screw "-" ========== OUTER contact: the shiny metal tube outside
```
1. **XT30:** the two halves are yellow. One has two gold pins, the other two holes. The **Out** sockets have holes, so take the half **with the pins**. Try it: it goes in only one way round. Pull it out again.
2. **Barrel plug:** a metal tube with a hole in the middle, at its back a small block with two screws. The screws are often marked + and -. NOT CONFIRMED for ours, so find out yourself:
   multimeter on beep test, one tip into the **hole in the middle**, the other tip on one screw, then on the other. **The screw that beeps belongs to the inner contact = plus.** Mark it red.
3. If you use heat-shrink tube: push it over the wires **now**.
4. Take 5 mm of insulation off both wires and twist the ends. **Red wire under the marked plus screw, black wire under the other.** Tighten. No single hair of wire may stick out.
5. **Pull test:** hold the plug and pull each wire as strongly as you would lift a full bottle. It must not move.
6. **Beep test of the finished lead:** hole in the middle to the pin of the red wire = beep. Outer tube to the pin of the black wire = beep. Hole to outer tube = **no** beep.
7. Heat-shrink tube or tape around the screws: no open metal.
8. **Strain relief** (so that a pull does not reach the screws): cable tie around both wires at the plug, a second one that holds the wires to the frame 3-5 cm before the plug.
9. If 10 cm is too short: let somebody who can solder make both wires longer with the same thickness (18 AWG = 0.8 mm², enough for 6 A by PX4's rule of 1 mm² for 8 A, [PX4][cables]). Then steps 5-7 again.

**It does not touch the Jetson before section 3.5 is done.**

### 3.5 Measure before the first connection
**When:** the battery goes in here for the first time, so do it only after sections 4, 5, 9 and 6 (line 8 of the short version). Before it: photos of the drone from four sides, for Claude (`docs/PLAN.md`, step 7).
The barrel plug hangs free. Propellers in the bag. A second person plugs the battery in, you measure.
1. No battery. Beep test between plus and minus of a free **Out** socket (a small "+" is printed beside it). One short beep is fine. **A beep that goes on = short circuit: do not connect the battery**, look for the fault.
2. Multimeter on DC volts (V with a straight line), range 20 V or more. Black cable in COM, red cable in V.
3. Drone on the table, nothing metal under it, the lead in a free **Out** socket. Now the battery in.
4. Red tip straight **into the hole in the middle**, black tip on the outer tube. The red tip must not touch both. It must show **+12.8 to +16.8 V**.
   A minus sign = wrong way round: battery out, swap the two wires, test and measure again.
5. Battery out. Only now put the plug into the Jetson. Fix it with tape: it must not slip out in flight.

## 4. First power, over USB only
PX4 must be **exactly v1.17.0**: all our simulator flights were flown with it. The battery stays out.
1. [LAPTOP] Install QGroundControl from its [download page][qgcinst]. Which Windows it needs stands there. Start it.
2. [LAPTOP] Download the firmware (the program for the Pixhawk): **[`px4_fmu-v6c_default.px4`][file]**, 1.7 MB, from the [release v1.17.0][release] under "Assets". Not the files with `bootloader`, `neural`, `rover` or `v6x`.
3. microSD card into the Pixhawk. The Jetson's USB cable out of the Pixhawk.
4. In QGC: **Q** (top left) > **Vehicle Setup** > **Firmware**. The Pixhawk is still without any power ([PX4][fw]).
5. Now plug the Pixhawk with a USB **data** cable directly into the laptop, no hub.
6. Choose **PX4 Pro Stable Release**, tick **Advanced settings**, choose **Custom Firmware file...** in the list, press **OK**, choose the downloaded file ([PX4][fw]).
   Do not take the plain "Stable Release": it installs the newest version, and that may be newer than 1.17.0.
7. Wait until it is finished. The Pixhawk restarts by itself.
8. Check the version: [LAPTOP] QGC, **Q** > **Analyze** > **MAVLink Console** ([PX4][console]), type `ver all`. It must name **1.17.0**.
9. **Vehicle Setup** > **Airframe** > group **Quadrotor x** > **Holybro X500 V2** (number **4019**, [PX4][airframes]). Then **Apply and Restart**, **Apply** ([PX4][airframe]).
   PX4's build page writes "Holybro 500 V2": the same one.
10. Check: **Vehicle Setup** > **Parameters**, search `SYS_AUTOSTART`: it must be 4019.

Choose the airframe **first**. If you choose it again later, PX4 keeps only the sensor calibration and sets everything else back ([PX4][params], `SYS_AUTOCONFIG`): do sections 5 (orientation, level), 7, 8 and 9 again.
"Radio" and "Flight Modes" stay red in the side bar. That is for a remote control. We have none: leave it. "Not Ready" is normal too: PX4 has no position yet.

**Restarting the Pixhawk** (needed several times below, only while it is disarmed). Nobody has to pull a plug; on the finished drone pulling USB alone would not help, because the battery feeds the Pixhawk too:
[JETSON] `$PY $ND/px4_params.py reboot`, then wait 15 s (`PY` and `ND`: section 9, step 2). Or [LAPTOP] QGC: **Vehicle Setup** > **Parameters** > **Tools** (top right) > **Reboot Vehicle** ([PX4][tools]).

## 5. Calibrations in QGroundControl
The Pixhawk is fixed on the drone. You turn the **whole drone** in your hands: battery strapped in but not connected, long USB cable. **Vehicle Setup** > **Sensors**. The buttons have slightly different names in different versions.
1. **Orientation.** Arrow of the Pixhawk to the front, top side up: change nothing ("No rotation"). If you had to mount it turned, tell PX4 **before** you calibrate: **Orientations** (newer: row **Autopilot**, **Rotation**; [PX4][orient], [QGC][qgcsens]).
   Seen from above: arrow to the right = **Yaw 90**, to the rear = **Yaw 180**, to the left = **Yaw 270**.
   Test: tilt the drone to the right, then the nose down. The picture of the drone in QGC must do the same. If you change the orientation later, do steps 2 and 4 again.
2. **Accelerometer** (feels "down"). QGC shows six positions. Put the drone into one, hold it still when the picture turns yellow, wait until it is green, then the next. It need not be exactly 90 degrees ([PX4][accel]).
3. **Gyroscope** (feels turning). Drone on the table, do not touch it. If it moves, the calibration begins again by itself ([PX4][gyro]).
4. **Level Horizon.** After steps 2 and 3 ([QGC][qgcsens]). Stand the drone as it hovers: **top plate level**. Check with the spirit level, put paper under a leg if needed ([PX4][level]).
   This matters for us: our program compares "level" of camera and Pixhawk and does not fly with more than 3 degrees between them.
5. **Compass: not needed for our flights.** Our settings switch it off (`SYS_HAS_MAG 0`, section 9), and then PX4 does not ask for it any more ([PX4][params]). PX4's build page calls it mandatory, because normal drones fly with it.
   It is useful only if somebody later flies outdoors with GPS. If you want to do it once: far from steel, not on an office table ([PX4][compass]). If it fails: go on.
   Until section 9 is done, the warning "Compass 0 uncalibrated" is normal.

## 6. The radio (your emergency stop)
1. The two radios are the same, each can be on either side ([Holybro][holysik]). Mark one **AIR**, one **GROUND**. On both cases **and** both antennas must stand **433 MHz**.
2. Screw the antennas on before the radios get power.
3. AIR: 6-wire cable to **TELEM1**. GROUND: USB to the laptop. Windows installs the driver itself; the radio appears in the Device Manager under "Ports (COM & LPT)" as "USB Serial Port" ([PX4][sik]).
4. TELEM1 works with 57600 baud ([PX4][params], `SER_TEL1_BAUD`), the radio too ([Holybro][holysik]): nothing to set there. **But set the power:** in Germany everybody may use 433.05-434.79 MHz with at most
   **10 mW** ([Bundesnetzagentur][bnetza], Vfg. 91/2025), and these radios are usually sold with 100 mW. It is enough across a lab. Both radios, one after the other on the laptop's USB, with the terminal as described
   at the end of this section: `ATI5` lists `S4: TXPOWER` in dBm (20 = 100 mW, 10 = 10 mW), then `ATS4=10`, `AT&W`, `ATZ`, and `ATI5` again. Afterwards the link must still stand in the farthest corner of the fly zone.
5. Give the Pixhawk power, but **not from the laptop**: USB cable to the Jetson or to a phone charger. Otherwise QGC connects over USB and you test nothing.
6. Lights on both radios ([PX4][sik]): **green blinks** = looks for the other radio. **Green stays on** = the two have found each other. **Red blinks** = sends data. **Red stays on** = waits for new firmware: unplug it, plug it in again.
7. [LAPTOP] QGC connects by itself after some seconds. If not: **Q** > **Application Settings** > **Comm Links** > add one: type Serial, the radio's COM port, 57600, connect.
8. **Find the three buttons.** Click on the status word at the top left (`Ready To Fly`, `Not Ready`). In this panel is **Arm**; when armed on the ground **Disarm**; in the air **Emergency Stop** (`jetson/README.md`, "The flight program"). Only look, do not press yet.

**Green keeps blinking?** In this order: both have power and antennas - both say 433 MHz - put them 1-2 m apart - Net ID. The Net ID is the number that makes them a pair; it must be the same on both.
Look at it [LAPTOP]: radio on USB, a serial terminal (for example PuTTY) on its COM port with 57600. Wait 1 s, type `+++`, wait 1 s, type `ATI5`: it lists the settings.
Change it: `ATS3=55`, `AT&W`, `ATZ`, the same on the other radio, then take both off power once ([PX4][siknet]). Still nothing: ask the shop.

## 7. The battery for the first time, and its settings
Section 3.5 is done. Propellers in the bag, drone tied down and **disarmed**, second person in the room.
1. Connect the battery. Expected: the ESCs beep, the Pixhawk's lights go on, the Jetson starts by itself. Smoke, smell or something hot: battery out at once.
2. QGC over the radio: **Vehicle Setup** > **Power** ([PX4][bat]):

   | Field | Value |
   |---|---|
   | Source | Power Module |
   | Number of Cells | **4** |
   | Full Voltage (per cell) | **4.05 V** (a full cell drops a little soon after charging) |
   | Empty Voltage (per cell) | **3.60 V** (PX4's standard value) |
   | Voltage divider | about 18.1 for the Pixhawk 6C ([source][board]), then calibrate it: step 3 |
   | Amps per volt | about 36.4 ([source][board]). Leave it: you have no meter for such currents |
3. Measure the battery at a free **Out** socket with the multimeter. Press **Calculate** beside "Voltage divider", type in the measured volts, take over the new value. (By hand: new = old x multimeter / QGC.)
   Then QGC and multimeter should agree within 0.1 V.
4. With these values 100 % = 16.2 V, 50 % = 15.3 V, 0 % = 14.4 V. Our program does not take off below 50 %.
5. **What PX4 does when the battery gets empty:** **Vehicle Setup** > **Safety**, "Low Battery Failsafe Trigger". PX4's levels are 15 % (warning), 7 % (failsafe), 5 % (emergency) ([what they do][safety], [the numbers][params]: `BAT_LOW_THR`, `BAT_CRIT_THR`, `BAT_EMERGEN_THR`). Leave them.
   PX4's own action is only a warning. Our settings (section 9) change it to **Land** at 7 % (`COM_LOW_BAT_ACT 2`).
6. Before you pull the battery: [JETSON] `sudo shutdown now`, wait until its light is off. Then the battery out.

**Motor test and bench test need the battery:** USB does not feed the motors. But do not take "nothing turns" for "safe": with the USB cable in, PX4 v1.17.0 skips its power check ([source][powercheck]) and **can be armed without a battery**.
If somebody plugs the battery in then, the motors may start at once. Our own program says `NO` when PX4 sees no battery, but the **Arm** button in QGC works without our program too.
So always: **battery in first, then arm.** Before you plug it in, look at QGC: it must not say "Armed".

## 8. Motor test, WITHOUT propellers
**All four propellers are in the bag. Look again.** Drone tied to the table, battery in, QGC over the radio, **Vehicle Setup** > **Actuators** ([PX4][act]).
1. "Geometry": 4 motors, 1 and 2 with **Direction CCW** (tick **Advanced** to see it). The drawing must look like the table in 3.2.
2. Tab **PWM AUX**, group **AUX 1-4**: AUX 1 = Motor 1 ... AUX 4 = Motor 4. **If "Disabled" stands there, set it by hand.** (The build page says that the airframe brings this along. The airframe file of v1.17.0 does not contain it.)
3. The field beside "AUX 1-4" is the type of signal. Choose **DShot300**: it needs no ESC calibration, and a motor can be reversed with a button ([PX4][dshot]). Restart the Pixhawk (end of section 4).
   NOT CONFIRMED that the ESCs of the kit take DShot (Holybro calls them "BLHeli_S 20A"). If no motor reacts: back to **PWM 400 Hz**, restart, and do the ESC calibration at the end of this section.
4. Stick a small flag of tape on each motor, so that you see how it turns.
5. Switch on **Propellers are removed - Enable sliders**. A motor turns only when you move its slider.
6. Slider **Motor 1** slowly up until it snaps in: only the front right motor turns, slowly and evenly. Slider down: it stops. The same with 2 (rear left), 3 (front left), 4 (rear right).
7. Compare each turning direction with 3.2 and with the arrow on the top plate.
8. All four together (**All Motors**), about a quarter of the way up, 3 seconds: even sound, no smell, nothing loose. Then all sliders down, sliders off.

| What you see | What to do |
|---|---|
| The wrong motor turns | swap the plugs at the PWM box, or change the motor numbers in the tab. With "Identify & Assign Motors" QGC turns one motor after the other and you click on the one that turned |
| The right motor turns the wrong way | first look: does this arm sit in the right corner (silver tip = CCW = front right and rear left)? If yes: with DShot press **Set Spin Direction 1** or **2** below the sliders (try both). With PWM: battery out, swap any two of the three motor wires ([PX4][act]). NOT CONFIRMED whether these wires are plugged or soldered in the V2 arms |
| Only with PWM: motor does not turn at the first snap | raise "Minimum" in steps of 25 until it starts slowly and surely every time. It must stand still at "Disarmed" |
| QGC refuses the test | the drone is armed: press **Disarm** |

**ESC calibration, only for PWM** ([PX4][esc]): propellers off - battery out, Pixhawk on USB - **Vehicle Setup** > **Power**, at the bottom "ESC PWM Minimum and Maximum Calibration", **Calibrate** - connect the battery when QGC says so - wait for the beeps and for the end - battery out.

## 9. Our own settings and checks
Do this right after section 5: it needs only USB (`docs/PLAN.md`, state A). The Pixhawk's USB cable is now in the **Jetson**, QGC is not on this cable.

**The camera's place, for `--cam X Y Z`.** Stand the drone level and measure with a ruler from the balance point (the cross of section 2.3; for the height take the lower carbon plate) to the **left of the two outer lenses**, seen from behind the camera: the VIO tells the place of
this lens ([RealSense][rsros]: `camera_link` = left infrared camera). It sits about 2 cm to the left of the camera's middle, so a camera in the middle of the drone has Y = -0.02.
**X** = how far in front, **Y** = how far to the right (left = minus), **Z** = how far below (above = minus): forward, right and down are positive ([PX4][act]; settings `EKF2_EV_POS_X`, `_Y`, `_Z`, [PX4][params]).
Write metres with a point; 15 cm in front, camera in the middle, 5 cm below is `--cam 0.15 -0.02 0.05`.

1. [JETSON] once: `cd /ssd/Thesis && bash jetson/setup_flight.sh`. It asks for the sudo password, lets you open the Pixhawk's port and switches off a Linux program that takes the Pixhawk for a modem. If it says so: log out and in again.
2. [JETSON] once per window: `cd /ssd/Thesis; PY=~/nd_venv/bin/python; ND=neurodrone/scripts`
3. [JETSON] the three lines, with **your** camera numbers and **your** fence (half the width of the fly zone less 1.5 m, and the height). Only one program can use the cable: end `fly_mission.py` first.
   ```
   $PY $ND/px4_params.py apply --profile vio --cam 0.15 -0.02 0.05 --yes
   $PY $ND/px4_params.py apply --profile failsafe --fence 3 2 --yes
   $PY $ND/px4_params.py apply --profile log --yes
   ```
4. [JETSON] `$PY $ND/px4_params.py reboot`, then wait 15 s. Many of these settings work only after a restart.
5. [JETSON] the same three lines with `show` instead of `apply` and without `--yes`: every line must say `ok`.

What these settings mean, and all checks after them: **`jetson/README.md`, stage 5** (position reaches PX4, arming, the "take away" list with `fly_mission.py bench --propellers-off`) and `docs/PLAN.md` steps 8 and 9.

**Two things that PX4 v1.17.0 allows by itself** ([PX4][params]): arming with the USB cable in (`CBRK_USB_CHK` = 197848; our Jetson needs this cable. PX4's makers advise against flying with USB, but write that it has worked for years on research drones),
and arming without pressing the safety button on the GPS (`CBRK_IO_SAFETY` = 22027).

## 10. Propellers
**Only when step 9 of `docs/PLAN.md` has passed three times. Only in the fly zone. As the very last thing.** Battery out while you do it.

| Propeller | Goes on | Turns |
|---|---|---|
| **silver / white** cap | motors with silver / white tip: **M1 front right, M2 rear left** | CCW |
| **black** cap | motors with black tip: **M3 front left, M4 rear right** | CW |

([PX4][build]: silver on silver; tips: [older X500 page][oldx500].)
1. **Which side up:** the closed cap and the raised lock marks are on top, the open hole with the thread is below (picture on the [build page][build]).
   Second check: look at a blade from the side. The edge that goes first must be the **higher** one. If not, it is the wrong propeller or upside down.
2. **Tighten:** hold the motor with one hand, screw the propeller on with the other. The propeller shows itself which way locks and which way opens ([PX4][build]). Hand-tight, no tool, no thread locker.
3. **Last check**, every time: 4 right propellers, no crack, all tight - turn each by hand: it touches no cable, no antenna - screws of arms, legs and mast tight - battery at its mark, straps tight - camera glass clean - QGC over the radio, battery above 50 %. Then the printed list "Flight day" in `jetson/README.md`.
4. Drone on the floor, level, nose into the fly zone. Battery in. Everybody out, net closed. QGC open at the panel with **Arm** and **Emergency Stop**.
5. **The first arming with propellers is the first hover.** Do not arm "to see if it works". Start the VIO (window 1) as in `jetson/README.md`, "The flight program". Then in window 2, one after the other:
   - [JETSON] `$PY $ND/px4_params.py reboot`, wait 15 s (after **every** start of the VIO, else PX4 keeps the old heading)
   - [JETSON] `$PY $ND/fly_mission.py hover --alt 0.7 --seconds 10 --out ~/nd_results/stage6/hover10_1`
6. It checks everything. Only after `GO` you press **Arm** [LAPTOP]. The drone takes off 2 s later, holds, lands, switches the motors off.
7. **Ctrl+C** in window 2 = land. **Emergency Stop** = motors off at once, the drone falls: for danger, or if it stands on the floor and the motors do not stop.
8. After the **first** flight stop and look at PX4's log before the second (`jetson/README.md`, stage 6, point 3).
9. After the session: battery out, **propellers off again**, back into the bag.

## 11. When something goes wrong
Click on the status word at the top left in QGC: PX4 lists there why it does not arm ([PX4][checks]). The texts below are from PX4 v1.17.0. In messages they begin with "Preflight Fail". Faults of the Jetson, the VIO and our program: `docs/HANDOVER.md`, section 7.

| Sign | Probable cause | What to do |
|---|---|---|
| QGC does not find the Pixhawk | cable only for charging, hub, or the cable is still in the Jetson | other **data** cable, directly into the laptop. Device Manager > Ports: does a new port appear? Restart QGC |
| Firmware does not load | the Pixhawk had power before QGC was on the Firmware page | battery and USB out, again from section 4, step 4 |
| "Accelerometer 0 uncalibrated", "Gyro 0 uncalibrated", "High Accelerometer Bias", "Accel 0 inconsistent" | not calibrated, or badly | section 5, steps 2 and 3, on a firm table ([PX4][checks]) |
| "Compass 0 uncalibrated", "Compass inconsistent", "Strong magnetic interference" | steel nearby, or our settings are missing | section 9, then restart the Pixhawk |
| "Horizontal position unstable", "No valid position estimate", "Resolve system health failures first" | PX4 gets no position | is the VIO running? `jetson/README.md`, "The flight program" and stage 5, points 2 and 3 |
| "No connection to the ground control station" | the radio link is gone; our settings demand it | section 6 |
| "Press safety button first" | should not come: v1.17.0 does not ask for the button. Then `CBRK_IO_SAFETY` was changed | press the button on the GPS for 1 second ([PX4][quick]); set it back to 22027 |
| "Missing FMU SD Card", two double beeps at the start | card not in, or broken | push it in until it clicks; other card, at most 32 GB |
| No battery in QGC, "Avionics Power low", "Power module not connected" | battery not in, or the cable of the power module is loose | plug at **POWER1**. The Pixhawk wants 4.9-5.5 V ([PX4][pix]) |
| No motor turns in the test | battery not in; outputs "Disabled"; cable in **I/O PWM OUT**; ESCs do not take DShot | section 8, steps 2 and 3; section 3.1 |
| One motor does not turn | XT30 loose, signal plug upside down or loose | battery out. Plug its signal cable into the output of a motor that works: does it turn now? Yes = output or setting. No = ESC, motor or XT30 |
| One motor turns the wrong way | arm in the wrong corner, or motor wires | table in section 8 |
| An ESC goes on beeping | it gets no signal | Pixhawk on? White wire up? Output not "Disabled"? |
| Radio does not connect, green blinks | other side without power, other frequency, other Net ID | section 6 |
| Radio: green stays on, but QGC shows nothing | wrong COM port or baud, or QGC hangs on another link | Comm Links: 57600, the radio's port |
| Jetson does not start on the battery | plug not fully in, lead broken, wrong way round | battery out, **measure again** (3.5) before you try anything else |
| Jetson restarts when the motors start | its voltage drops: battery nearly empty, loose XT30 or barrel plug, a wire loose under its screw | charge; pull test (3.4); measure at the lead while the motors turn (without propellers): it must stay far above 9 V; fix the plug with tape |
| Camera runs as USB 2, few pictures | wrong cable or socket, plug not fully in | its own cable, blue socket, plug in quickly and fully. Check: [JETSON] `bash jetson/day.sh --look` must say that the D435i is on USB 3 |
| `px4_params.py` gets no answer | another program holds the USB cable | end `fly_mission.py`; [JETSON] `pgrep -af px4_link` must show nothing |
| Settings are back at the old values, or do not work | Pixhawk not restarted after the change, or airframe chosen again | restart (end of section 4), section 9 again |
| Drone tips over at take-off | wrong motor order, wrong direction, wrong or upside-down propeller, wrong orientation of the Pixhawk | PX4 stops the motors itself when it flips at take-off ([PX4][safety]); else Emergency Stop. Battery out, propellers off, then sections 5, 8, 10 from the start |
| Drone drifts away in the hover | VIO wrong, camera place wrong, camera not level, balance point | land. Propellers off, then `jetson/README.md`, stage 6, point 2: half a turn on the spot, 3 m straight |
| Shaking, humming, VIO lost only in flight | loose leg or mast, damaged propeller, camera mount | tighten everything, new propellers ([PX4][vib]); softer camera mount |
| Battery percentage wrong or jumps | number of cells, divider | section 7. Trust the multimeter |
| Motors do not stop after the landing | PX4 did not notice the ground | **Emergency Stop** (`jetson/README.md`, "The three buttons") |

## 12. Rules
The EU drone rules (Regulation (EU) 2019/947) are for flights outdoors. EASA, the EU's aviation agency, writes in its guidance that "operation of unmanned aircraft systems" does **not** include indoor flights: flights in a house or building, or in a closed space from
which the drone very probably cannot get out into the open air ([EASA, guidance to Article 1, page 5][easa]). That is the first issue, of 2019; NOT CONFIRMED that the newest issue has the same words. So keep doors and windows of the fly zone closed.
What still counts: the lab's safety rules, the supervisor's permission, and insurance. Ask the supervisor **in writing before the first flight** who pays if somebody is hurt or something breaks.
For outdoors EASA says that most countries want insurance also for light drones ([EASA][easains]). A flight outdoors is not planned; it would need its own check of the rules.

The radio: 433.05-434.79 MHz may be used by everybody in Germany with at most 10 mW ([Bundesnetzagentur][bnetza]: list of 17 Nov 2025, Vfg. 91/2025). Set both radios to it: section 6, step 4. NOT CONFIRMED: with which power yours are delivered (the case says it, for example "100 mW").

## 13. Sources, and what to check on the kit
PX4's pages were read in the text of the release v1.17.0 itself (folder `docs/en` of its source code, commit d6f12ad, the same as the release); the links lead to the same text on the web. The other pages were opened on 27 Dec 2026, some as copies stored since October.
- Build: [X500 V2 + Pixhawk 6C][build], [the same frame with Pixhawk 5X, more text][build5x], [older X500: tools, colours of the motors][oldx500], [assembling a multicopter][asm], [vibration][vib], [cables][cables], [Holybro's page of the kit][holy]
- Pixhawk, power: [Pixhawk 6C][pix], [its wiring][quick], [power module PM02][pm02], [GPS][gps], [battery settings][bat], [battery types, C rating][chem], [power check in the source][powercheck], [battery values of the Pixhawk 6C in the source][board]
- Firmware, settings: [release v1.17.0][release], [the file][file], [loading firmware][fw], [choosing the airframe][airframe], [list of airframes][airframes], [airframe file 4019][4019], [console][console], [list of all settings][params], [settings page, restart][tools]
- Sensors, motors: [orientation][orient], [accelerometer][accel], [gyroscope][gyro], [level horizon][level], [compass][compass], [the same in QGroundControl][qgcsens], [Actuators page][act], [DShot][dshot], [ESC calibration][esc]
- Radio, safety: [PX4][sik], [Holybro][holysik], [Net ID][siknet], [failsafes][safety], [checks before arming][checks], [camera and position][vio]. QGroundControl: [download][qgcinst] (not opened, only linked)
- Jetson: [NVIDIA's carrier board specification SP-11324-001 v1.1][nvspec] (a copy on a shop's server; NVIDIA's own file did not open), [hardware layout][nvusb]. Rules: [EASA, guidance to 2019/947][easa], [EASA on insurance][easains]
- Ours: `docs/PLAN.md`, `jetson/README.md`, order list of 5 Nov 2026 (`personal-pc/downloads/Beschaffung_VLM_Drone.xlsx`)

**When the kit is there, look at these and tell Claude, so that this file gets corrected:** sizes of the hex keys - do the holes of the platform board fit the Jetson - is there room for Jetson **and** GPS mast at the rear - thread and length of the camera screws -
plus in the middle on the label of the Jetson's supply - marks on the barrel plug's screws - motor wires plugged or soldered - do the ESCs take DShot - does QGC show Motor 1-4 at AUX 1-4 by itself - power printed on the radios and shown by `ATI5` - charge limit and storage voltage in the battery's paper -
weight of battery, camera, GPS and of the whole drone.

[build]: https://docs.px4.io/v1.17/en/frames_multicopter/holybro_x500v2_pixhawk6c
[build5x]: https://docs.px4.io/v1.17/en/frames_multicopter/holybro_x500V2_pixhawk5x
[oldx500]: https://docs.px4.io/v1.17/en/frames_multicopter/holybro_x500_pixhawk4
[asm]: https://docs.px4.io/v1.17/en/assembly/assembly_mc
[vib]: https://docs.px4.io/v1.17/en/assembly/vibration_isolation
[cables]: https://docs.px4.io/v1.17/en/assembly/cable_wiring
[holy]: https://docs.holybro.com/drone-development-kit/px4-development-kit-x500v2
[pix]: https://docs.px4.io/v1.17/en/flight_controller/pixhawk6c
[quick]: https://docs.px4.io/v1.17/en/assembly/quick_start_pixhawk6c
[pm02]: https://docs.px4.io/v1.17/en/power_module/holybro_pm02
[gps]: https://docs.px4.io/v1.17/en/gps_compass/gps_holybro_m8n_m9n
[bat]: https://docs.px4.io/v1.17/en/config/battery
[chem]: https://docs.px4.io/v1.17/en/power_systems/battery_chemistry
[powercheck]: https://github.com/PX4/PX4-Autopilot/blob/v1.17.0/src/modules/commander/HealthAndArmingChecks/checks/powerCheck.cpp
[board]: https://github.com/PX4/PX4-Autopilot/blob/v1.17.0/boards/px4/fmu-v6c/init/rc.board_defaults
[release]: https://github.com/PX4/PX4-Autopilot/releases/tag/v1.17.0
[file]: https://github.com/PX4/PX4-Autopilot/releases/download/v1.17.0/px4_fmu-v6c_default.px4
[fw]: https://docs.px4.io/v1.17/en/config/firmware
[airframe]: https://docs.px4.io/v1.17/en/config/airframe
[airframes]: https://docs.px4.io/v1.17/en/airframes/airframe_reference#copter_quadrotor_x_holybro_x500_v2
[4019]: https://raw.githubusercontent.com/PX4/PX4-Autopilot/v1.17.0/ROMFS/px4fmu_common/init.d/airframes/4019_x500_v2
[console]: https://docs.px4.io/v1.17/en/debug/mavlink_shell
[params]: https://docs.px4.io/v1.17/en/advanced_config/parameter_reference
[tools]: https://docs.px4.io/v1.17/en/advanced_config/parameters
[orient]: https://docs.px4.io/v1.17/en/config/flight_controller_orientation
[accel]: https://docs.px4.io/v1.17/en/config/accelerometer
[gyro]: https://docs.px4.io/v1.17/en/config/gyroscope
[level]: https://docs.px4.io/v1.17/en/config/level_horizon_calibration
[compass]: https://docs.px4.io/v1.17/en/config/compass
[qgcsens]: https://docs.qgroundcontrol.com/master/en/qgc-user-guide/setup_view/sensors_px4.html
[qgcinst]: https://docs.qgroundcontrol.com/master/en/qgc-user-guide/getting_started/download_and_install.html
[act]: https://docs.px4.io/v1.17/en/config/actuators
[dshot]: https://docs.px4.io/v1.17/en/peripherals/dshot
[esc]: https://docs.px4.io/v1.17/en/advanced_config/esc_calibration
[sik]: https://docs.px4.io/v1.17/en/telemetry/holybro_sik_radio
[holysik]: https://docs.holybro.com/radio/sik-telemetry-radio-v3
[siknet]: https://docs.px4.io/v1.17/en/data_links/sik_radio
[bnetza]: https://www.bundesnetzagentur.de/DE/Fachthemen/Telekommunikation/Frequenzen/SpezielleAnwendungen/Kurzzeitzuteilungen/BNetzAGreenList_D_E.html?nn=1053256
[rsros]: https://github.com/IntelRealSense/realsense-ros
[safety]: https://docs.px4.io/v1.17/en/config/safety
[checks]: https://docs.px4.io/v1.17/en/flying/pre_flight_checks
[vio]: https://docs.px4.io/v1.17/en/computer_vision/visual_inertial_odometry
[nvspec]: https://uelectronics.com/wp-content/uploads/2023/05/Jetson-Orin-Nano-DevKit-Carrier-Board-Specification.pdf
[nvusb]: https://docs.nvidia.com/jetson/orin-nano-devkit/user-guide/latest/hardware_layout.html
[easa]: <https://www.easa.europa.eu/sites/default/files/dfu/AMC%20&%20GM%20to%20Commission%20Implementing%20Regulation%20(EU)%202019-947%20%E2%80%94%20Issue%201.pdf>
[easains]: https://www.easa.europa.eu/en/faq/116469
