# Frames for the sections that are still to be written

For the assistant (see `docs/HANDOVER.md`, section 6). One frame per remaining stage: copy it into `thesis/chapters/06_deployment.md`, section "Results of the stages", after the last stage there; replace every `<...>` by a
number from the evaluation script's output; delete what does not apply. Alternatives stand as `{passed: ... | not passed: ...}`. A placeholder that you cannot fill from a file is deleted with its sentence, not guessed.
The findings below are only the ones that can be expected. **If the data show something else, that is the finding, and it comes first.**

Before pushing: `grep -nE '<>|<[a-zA-Z0-9/][^>|]*>|\{(passed|not passed)' thesis/chapters/*.md` must find nothing.

After each section also: the table `{#tbl:stages}` in Chapter 6 (last column: "- passed" / "- not passed, see Section ..."), the list "Where this chapter stands" if there is one, `docs/Report_for_Thesis.md` (new section 18.x:
what was run, problems and fixes, result table, findings, limits; more detail than the thesis), and the sentences named under "Elsewhere".

---

## Stage 6a: the VIO beside the VLM (steps 2 and 3 of the plan)

Source: `stage6a.md`, `stage6a.json`, figure from `analyze_stage6a.py --figure`.

```markdown
### Stage 6a: visual odometry and VLM together on the Jetson {#sec:stage6a}

**Why.** The drone's position comes from a program that needs the same GPU and the same 8 GB as the VLM. We found no measurement of the two together on this board (Section @sec:rw-shared). This stage decides whether the
drone can fly on its own camera.

**How.** Camera and Jetson were fixed on one board and carried by hand on <date>. Isaac ROS Visual SLAM 3.2 computed positions from the two infrared pictures (640 × 360, <60/30> per second) and the camera's motion
sensor; in the setting "full" the same camera also sent colour and depth, as in flight. Each test had three phases without a break: the odometry alone (60 s), with the VLM answering without a pause (180 s), and alone again
(60 s). In each phase the board was moved in a loop and laid back onto its mark. The limits were fixed before the first run: at least 30 positions per second in the worst 5 s, no pause above 0.2 s, tracking never lost, at
most 0.2 m off at the mark, at least 500 MB of free memory.

Table: The visual odometry alone and beside the VLM. {#tbl:stage6a}

| Test | Phase | Positions/s, worst 5 s | Longest pause | Age, median / 99 % | Off at the mark | Free memory | VLM answers |
|---|---|---|---|---|---|---|---|
| infrared only | alone | <> | <> s | <> / <> ms | <> m | <> MB | – |
| | with the VLM | <> | <> s | <> / <> ms | <> m | <> MB | <> (<> s each) |
| full | alone | | | | | | |
| | with the VLM | | | | | | |
| {full, 30 pictures per second | alone, with the VLM: two rows more, only if it was needed} | | | | | | | |
| full, without the rule (60 pictures) | with the VLM | | | | | | |
| fly zone, 3 walks | with the VLM | | | | | | |

![<caption: positions per second and their age over time; grey: the VLM computes; left with the rule, right without it>](figures/fig_stage6a.png){#fig:stage6a width=100%}

**{passed: The odometry kept its pace beside the VLM. | not passed: The odometry did not keep its pace beside the VLM.}** While the VLM computed, <rate> positions per second arrived in the worst 5 s, against <rate> without it, and the longest
pause was <gap> s. A position was <lag> ms old when it arrived{, <x> ms more than without the VLM}. <memory> MB of memory stayed free.

**The rule "the odometry goes first" {made the difference | was hardly needed}.** Without it the rate fell to <> per second and the longest pause was <> s. With it <n> of <m> VLM calls were cut off, and one answer took <> s instead of 4.7 s.

**After a loss of the tracking the odometry {goes on where it was | begins again at zero}.** <verdict and numbers from frame_loss.json: tries, change of heading, change of place>. {begins again: Its new coordinates are laid onto the old ones (Section @sec:viofirst); | Every loss therefore ends the flight with a landing.}

**In the fly zone** the board was <min>–<max> m off after a walk of 3 × 3 m and three rounds ({passed|not passed}, limit 0.2 m). <what was changed: posters, light>

**A blank wall.** With the dot projector off the guard stopped <n> of 5 times before <surface>, at <min>–<max> m; <k> of the stops came from the rule "too little measured". <share> of the picture had a depth.

**The complete flight program, carried by hand,** led to the black box in <n> of 3 runs. <what it said when the lens was covered>

**Limits.** One room, one day, a person's hands instead of a flying drone: vibration and the flight program's own load beside it are not in it. The mark on the table is the only truth.
```

Elsewhere: abstract (one sentence), Ch. 1 contributions (RQ3), Ch. 3 hardware ("have run on the Jetson only in test programs" is then out of date), Ch. 6 "Software on the Jetson" (memory budget: whether it fits), "Indoor positioning" (the sentence
"What the thesis adds to this recipe"), Ch. 7 RQ3 ("Three questions remain"), limitations ("No real flight yet"), future work, Ch. 8 last paragraphs. Also: Ch. 3 the priority rules ("Rule 1 can only be tested on the Jetson", "None of the rules has been tried with the real VIO yet") and Ch. 6 the opening paragraph, the row 6a of the
stage table, "A mission can go on when the VIO begins again" ("nobody knows yet how often") and "Memory is the tightest point". Find the rest with `grep -n "stage 6a\|not yet\|yet" thesis/chapters/*.md`.

If only 30 pictures per second passed: say both results. The pass value is 30 positions per second with 60 pictures and 25 with 30; both were fixed on 27 Dec 2026, before the first run.

---

## Stage 4a: missions carried by hand (step 5)

Source: `lab.md`, `lab.csv`, figure from `analyze_lab.py --figure`.

```markdown
### Stage 4a: complete missions, carried by hand {#sec:stage4a}

**Why.** Everything of the flight except the motors can be tried without a drone: camera, odometry, VLM, search, goal, guard and go-around on the drone's own computer in a real room.

**How.** A person carried camera and Jetson on one board, about 1.2 m above the floor, and did what the flight program told him through a phone: "turn right slowly", "walk forward slowly", "STOP". Three objects (a black box, a cardboard box, a
wooden chair) stood 4–5 m from the start, each with a free way and with a pole in the way, and at the start in front of the person, at his right-hand side and behind him: 18 runs. In three more runs the named object, a yellow ball, was not in the
room. A run counted as in the simulation: the program says that it has arrived, it is the right object, the tape shows 0.5–2.5 m to it, and nothing was touched. The rule was fixed before the first run.

Table: The carried missions. {#tbl:stage4a}   <rows from lab.md: all, free way, pole, front, side, behind, not in the room; columns success, confirmed after, VLM answers, tape, went round, VIO lost>

**<n> of 18 missions reached the right object.** <one sentence on the others, from "Not successful">

**The place was confirmed after <median> s,** <in front> s with the object in front, <behind> s with it behind. In the simulation it was 33 s on average over all directions (Section @sec:directions).

**At the pole** the program <went round in n of 9 / stopped>. <touches, from the notes>

**When the object was not there,** the program said so in <n> of 3 runs{; in the others it led to <what>}.

**The odometry was lost <n> times in <m> runs.** <what the program did then>

**Against the simulation.** <table "Against the simulation" of lab.md, only with the object in front>

**Limits.** A person walks more slowly and stops later than a drone, and he sees the goal himself. Three objects in one room; <n> runs per case.
```

Elsewhere: abstract, Ch. 1 contributions, Ch. 7 (RQ1: what limits the system in reality; invented objects; sweep versus active only if both were run), limitations, Ch. 8.

---

## Stage 4b: recordings replayed (step 5)

Source: `replays.md`, figure from `analyze_replays.py --figure`.

```markdown
### Stage 4b: recordings on a cart, replayed {#sec:stage4b}

**Why.** <in one sentence: the distance to the goal on real pictures against a tape, which a carried mission does not give at several distances>

**How.** Six paths and two half turns were recorded on a cart with colour, aligned depth and raw depth. The cart stood still at tape marks 6.0, 4.0, 2.5 and 1.5 m before the object. The recordings were then replayed through the mission's own functions with two
settings: aligned depth with the median inside the box, as in stage 3, and the depth camera's own picture with the 20th percentile, as in the flight program.

Table: Distance from box and depth against the tape. {#tbl:stage4b}   <the two tables of replays.md>

**With the 20th percentile <n> of <m> distances were within 0.5 m of the tape,** with the median <n>. <where it was wrong: chair, far away>

**The guard blocked at the pole in <n> of <m> marks and on the free ways in <n> of <m>.**

**Limits.** The camera's own place is unknown in the replay, so only the marks can be compared.
```

---

## Stage 5: the Pixhawk on the bench (steps 7 and 8)

Source: `px4.csv` / `px4.json` of `analyze_ulog.py`, `runs.csv` of `analyze_flights.py`, the list of the tries (`--note`).

```markdown
### Stage 5: taking things away, propellers off {#sec:stage5}

**How.** The finished drone was tied to a table without propellers, battery connected. PX4 v1.17.0 had the settings of Section @sec:viofirst. The motors turned while one thing after the other was taken away, each <2> times.

Table: Until PX4 switched to Land by itself. {#tbl:stage5}

| Taken away | Simulator | Real, try 1 / 2 |
|---|---|---|
| visual odometry stopped | 1.0 s | <> / <> s |
| camera cable pulled | 1.0 s | |
| flight program killed / frozen | 1.0 / 1.1 s | |
| link killed | 1.0 s | |
| USB cable pulled | 1.0 s | |
| Jetson without power | 1.1 s | |
| ground station closed | 13 s | |
| "Disarm" pressed | at once | |

**Every failure ended in Land** {| except <...>}. <differences from the simulator and their cause>

**The positions reached PX4 <lag> ms after the picture was taken,** <rate> per second. <message rates, control loop in Hz>

**Limits.** On the table PX4 knows that it never took off; how the drone comes down is only shown by the flights.
```

---

## Stage 6: the finished drone carried, and the first hover (steps 9 and 10)

Source: `runs.csv` (`from start`, `spot max`, `spot rms`, `height`), `px4.csv`, `vio_check.py gps` (`gps_summary.json`).

```markdown
### Stage 6: indoor position and first hover {#sec:stage6}

**GPS indoors.** With the drone standing still for 5 minutes the GPS position wandered by <> m <near the window> and <> m <in the middle of the lab>, with <> satellites. {no fix at all: say so}

**Carried through the fly zone** with the propellers off, the drone was <a>, <b> and <c> m off when it was back on its mark. <turn on the spot; 3 m straight ahead: change of height>

**First hover.** <date>, <number> take-offs, <heights>. <what went wrong first and what was changed>

Table: Hover. {#tbl:stage6}

| | Duration | Farthest from its spot | Root mean square | Height within | Positions/s to PX4, least | Vibration |
|---|---|---|---|---|---|---|
| without the VLM | | | | | | |
| with the VLM answering | | | | | | |

**{passed: With the VLM answering the drone stayed within <> m of its spot (limit 0.3 m). | not passed: ...}** <difference with and without the VLM>

**The odometry was stopped on purpose at 0.7 m:** the drone was on the ground after <> s, <> m away (simulator: 3.5 s, 0.5 m).

**Limits.** The distance from the spot is what the odometry itself believes; the tape on the floor showed <> m.
```

---

## Stage 7: first flights (step 11)

```markdown
### Stage 7: first flights, step by step {#sec:stage7}

<square: closing error `from start` and by tape | towards the foam block: stop distance by tape, simulator 1.2 m | round the pole: nearest distance on the video/tape, went round n of m | first missions: outcome, time, tape>

Table: ... {#tbl:stage7}

**What did not work at first:** <...>
```

---

## Stage 8: the lab series (step 12)

Source: `lab.md`, `lab.csv`, figure from `analyze_lab.py --figure --simulation ...`. This is the main result of the thesis: also compare with `{#tbl:directions}` and Chapter 5.

```markdown
### Stage 8: the lab series {#sec:stage8}

**How.** <36/24> flights on <dates>: three objects, free way and pole in the way, the object in front of the drone, at its side and behind it, each with the sweep and with the active search directly after each other, in changing order. Nothing on the
ground took part: the Wi-Fi was switched off when a person had armed the drone, and on again after the landing. The flights counted as in the simulation; the rule was fixed before the first flight.

Table: The lab flights. {#tbl:stage8}   <rows of lab.md>

![<caption>](figures/fig_lab.png){#fig:stage8 width=100%}

**<n> of <m> flights reached the right object** (95 % interval <>–<> %). <the others, each with its reason>

**The active search needed <> s less than the sweep until the place was confirmed** (95 % interval <>–<> s, p = <>, <k> pairs). {no clear difference: say so, with the interval}

**Against the simulation.** <table; what is worse in reality and why>

**The position.** <VIO lost in n flights; age; drift back to the mark at the end of a session>

**Limits.** One room, three objects, one drone; <...>
```

Elsewhere, after stage 8: abstract (rewrite), Ch. 1 contributions, Ch. 3 hardware table (as built, mass, flight time), Ch. 7 all three RQs, "Limitations" ("No real flight yet" goes), "Future work", Ch. 8 (rewrite the last three paragraphs), title page date.

---

## If the position from the camera is not good enough (steps 2, 3 or 10)

Essa's decision of 27 Dec 2026: no second sensor, the thesis reports what came out. Which case it is and what was still done: the table at the end of section 3 of `docs/PLAN.md`. The finding belongs into the abstract, not only into the limitations:

> On the Jetson Orin Nano (8 GB) the visual odometry {alone delivered <x> positions per second, beside the VLM <y> in the worst 5 s, below the 30 that PX4 needs | lost its track <n> times in <m> walks through the fly zone |
> held in the hand but not in the air}. {Half the picture rate / a smaller VLM / more light and texture} did not change this. The two could therefore not be used together on this board <in this room>, and no mission was flown with the VLM.

Chapter 7, RQ3: this is the answer to the question, with the numbers of step 2 ("by how much"). "Limitations": one camera, one room, one version of the software. "Future work": a position that does not share the Jetson (the optical-flow
sensor of SINGER [@adang2025singer]), a board with more memory bandwidth, a VLM that is asked only while the drone stands on the ground. Do not write "impossible": it did not work with this set-up.

---

## If there are no flights (the kit comes after 26 Feb, or the drone never hovers well enough)

The thesis then says so in the abstract, in Section 1 (scope) and in Chapter 7 ("Limitations", first point), and does not promise flights any more:

> The drone could not be flown within the time of this thesis (<reason>). The complete system was therefore tested in three parts: the whole program in closed-loop simulation with failures on purpose, camera, odometry and VLM together on the drone's
> computer, and complete missions in a real room in which a person took the place of the motors. What is missing is the real drone's dynamics: vibration, wind from the propellers, and the odometry in fast movements.

Chapter 6: stages 5–8 stay in the table with "not done: <reason>". Chapter 7, RQ3: what the carried missions show and what they cannot. The supervisor must have agreed to this way before (docs/PLAN.md, section 4).
Take out what was only announced: "Stage 6 measures this directly in the lab" (Ch. 6, "Why not GPS?") if the GPS was not measured.

---

## The last four weeks (step 14)

1. Abstract, contributions, discussion and conclusion rewritten from the results. Every sentence that says "will", "is planned", "has not arrived yet" checked: `grep -nE "will |planned|not arrived|not yet|has not|remains open" thesis/chapters/*.md`.
2. Numbers: a second agent that has not written the text compares every number in the text with the files (as on 26 Dec, `docs/TEXT_CORRECTIONS.md`). Use the strongest model for this.
3. References: every entry opened once (title, year, DOI).
4. Formal things: title page, declaration, AI-use statement, German abstract, page limit: from the supervisor's answer.
5. `bash thesis/build.sh`, look at every page of the PDF: tables that break, figures too small, `??`.
