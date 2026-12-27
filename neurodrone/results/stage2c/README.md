# Stage 2c: 132 simulated missions with the VLM on a fast GPU (26 Dec 2026)

**All 120 flights to a real target succeeded, and all 12 flights to a missing object ended without a goal.** On the fast GPU one answer took 0.42 s instead of 5.1 s on the Jetson, but the mission was only 1.5 to 2.2 times shorter. Two new flight rules cut the VLM's answers by 73 %. Their price is a larger stand-off: 1.96 m instead of 1.55 m.

![Result](fig_stage2c.png)

## How it was flown

Lab workstation (NVIDIA RTX 6000 Ada), 14:57 to 17:46. PX4 v1.17.0, Gazebo 8.15.0 without a window, Ollama 0.40.26, flight code at commit 0307ae8, colour pictures at 2 Hz. The model file is the Jetson's (Qwen3-VL-4B-Instruct q4_K_M, digest 84f7ed8042fa). PX4 and Gazebo were restarted for every flight.

- **Part A, 60 flights:** exactly the flights of stage 2a (two worlds, three targets, two searches, five runs each), only with the VLM on the fast GPU.
- **Part B, 60 flights:** the same with two rules of 22 December. Once the goal is confirmed, the VLM is not asked any more. The guard stops the drone only after two pictures in a row that show something in the way.
- **Part C, 12 flights:** an object that is not in the world ("the yellow ball", "the chair"), two worlds, three runs each, sweep search, time limit 180 s, rules of part B.

## Comparison

| | Jetson (stage 2a) | Fast GPU (part A) | Fast GPU, new rules (part B) |
|---|---|---|---|
| Success | 60/60 | 60/60 | 60/60 |
| One VLM answer (median) | 5.1 s | 0.42 s | 0.45 s |
| Time to the goal, median of the 12 cases (smallest–largest) | 31.7 s (20.6–38.7) | 14.9 s (12.5–18.3) | 14.2 s (12.1–17.8) |
| Mean time per flight: waiting for answers / turning / on the way | 17.2 / 1.5 / 10.3 s | 3.4 / 1.4 / 10.4 s | 3.5 / 1.4 / 9.9 s |
| VLM answers until the goal was accepted | 2–5 | 2–5 | 2–5 |
| VLM answers per flight | 4–7 | 11–14 | 2–5 |
| Stand-off, median (closest–farthest), aim 1.5 m | 1.94 m (0.99–2.35) | 1.55 m (1.10–1.78) | 1.96 m (1.54–2.07) |
| First / last goal: distance beside the line to the target's centre (median) | 0.93 / 0.74 m | 0.93 / 0.42 m | 0.91 / 0.91 m |
| Closest propeller pass at a pole | 0.40 m | 0.43 m | 0.42 m |

No VLM call failed and no depth picture froze. The simulation ran at 0.99 of real time or faster in all parts.

## Findings

1. **A fast ground computer shortens only the waiting.** The mean mission took 15.3 s against 29.0 s, and flying took 10 s in both. A radio link could add 4.7 s to every answer before the ground computer would be as slow as the Jetson. The loss of a link is the problem, not its delay.
2. **The new rules ask the VLM 197 times instead of 717, and the drone stops further away.** Success and distance to the poles stay the same, the mean time is 0.5 s shorter because the drone stops earlier, and all 60 stand-offs are inside the allowed 0.5–2.5 m. The first goal is the least exact: it is computed from 9–12 m away, where the simulated heading error of 6 degrees puts it 0.9 m to the side. In part A the later answers corrected this to 0.4 m. The real drone takes heading and position from the same visual odometry, so this error is not expected there (not measured).
3. **Two agreeing answers in three kept every wrong goal away from the drone.** Of the 495 answers in part A that gave a goal (717 answers in all), 7 put it more than 2.75 m from the target's surface (a pole in the box, or a depth from behind the target). No goal that was flown to lay more than 1.9 m from the target's surface. With the new rules a wrong goal, once confirmed, would not be corrected any more. In 72 flights this did not happen.
4. **Missing objects: 12 of 12 flights right, in an easy test.** All 372 answers were "not found", from 48 different views of simple scenes. The true rate of wrong flights can still be as high as 26 % (95 % confidence interval), or 60 % if the three flights of a case count as one. The program has no rule that says "it is not here": the drone had looked in all 12 directions after 64 s and went on until 180 s.
5. **The active search saves one answer, for one target.** For the barrel in the empty world it needs four answers instead of five (its ten flights took 13.7–14.5 s, the ten with the sweep 17.7–18.4 s); for the two boxes there is no difference; for the barrel in the world with the poles the picture is mixed (sweep 12–14 s or 20 s, active 12–17 s). Mean over the 120 flights of parts A and B: 14.6 s against 15.5 s (permutation test within the cases, p < 0.001), but the flights of a case are nearly copies of each other.

## Limits

- One computer ran everything. No radio link and no video encoding was simulated, so the times are a best case.
- Each case has the same five starts and the VLM has no randomness, so the runs repeat a few scenes.
- The depth is perfect and the scenes are simple.

## Files

- `runs.csv`: one row per flight, these 132 and the 120 of the laptop (15 Nov) and of the Jetson (7 Dec). The columns are explained in `scripts/analyze_series.py` and `scripts/compare_series.py`.
- `logs.tar.xz`: the raw logs (20 lines per second, every VLM answer), settings and tables of the five parts, and the log of the whole series. The camera pictures are only on the lab workstation.
- `fig_stage2c.png`: the figure of the thesis.

All numbers of the table again, from the raw logs (in `neurodrone/`):

    mkdir -p /tmp/s2c && tar -xJf results/stage2c/logs.tar.xz -C /tmp/s2c
    S=results/series; R=/tmp/s2c
    python scripts/compare_series.py --out runs.csv \
      laptop=$S/20261115_1817_sweep,$S/20261115_2035_active jetson=$S/20261207_1123_sweep,$S/20261207_1202_active \
      fast_gpu=$R/stage2c_A_sweep,$R/stage2c_A_active new_rules=$R/stage2c_B_sweep,$R/stage2c_B_active absent=$R/stage2c_C_absent
