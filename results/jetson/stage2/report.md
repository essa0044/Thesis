# Stage 2a: the Jetson's VLM in the simulated mission

Runs on 7 Dec 2026, about 11:23 to 12:41. Code commit 063c739.

## Set-up

- VLM: Jetson Orin Nano Super, MAXN SUPER with jetson_clocks; Ollama 0.40.21; qwen3-vl:4b-instruct q4_K_M (digest
  84f7ed8042fa); num_ctx 2048; prompt cache off (`LLAMA_ARG_CACHE_RAM=0`). Reached over the USB-C link (192.168.55.1).
- Lab workstation (Ubuntu 22.04): PX4 v1.17.0, Gazebo Harmonic 8.15.0 (headless) and the mission program.
- Series: the same 60 runs as the Chapter 5 final series. 2 worlds (nd_test; nd_obstacles, with a pole in the way) ×
  3 targets (the red box, the green box, the blue barrel) × 5 runs, once with the sweep search and once with the active
  search. Limit 360 s; consensus 2 of 3 answers. PX4 and Gazebo restarted for every run; both series together took
  about 80 minutes.
- Commands: `OLLAMA=http://192.168.55.1:11434 HEADLESS=1 bash sim/run_series.sh`, then the same with `SEARCH=active`
  (workstation); `jetson_tegra_log.py --out ~/nd_results/stage2/tegra_<time>.jsonl` (Jetson, whole series).
- Stage 2b (mission program on the Jetson against the simulator) was not run.
- Reference: Chapter 5 final series, 15 Nov, laptop with the VLM on its CPU (`docs/Report_for_Thesis.md` section 15.8,
  `neurodrone/results/series/final_20261115.md`).
- Raw runs (log per run, PX4 log per run, VLM check, run_info.txt): `neurodrone/results/series/20261207_1123_sweep`
  and `20261207_1202_active`. Re-running `analyze_series.py` on them gives the two tables exactly. The VLM pictures
  (`frames/`) stayed on the lab workstation.

## Raw tables

Per group (world × target × search), with all columns:

- sweep search: [`summary_sweep.md`](summary_sweep.md)
- active search: [`summary_active.md`](summary_active.md)

## Comparison with Chapter 5

Ranges are over the group medians (6 groups per search, 12 in all).

| | Stage 2a: Jetson VLM, lab workstation | Chapter 5: laptop CPU |
|---|---|---|
| Success, sweep / active | 30/30 / 30/30 | 28/30 / 29/30 |
| Time to goal (OFFBOARD start to arrival) | 20.6–38.7 s | 113.0–262.7 s |
| Time to goal, median of the 12 group medians | 31.7 s | 211.9 s |
| VLM answer time | 4.61–5.19 s | 49.2–55.2 s |
| VLM answers per run | 4–7 | 2–6 |
| Stand-off (aim 1.5 m, band 0.5–2.5 m) | 1.57–2.11 m | 1.88–2.05 m |
| Closest propeller pass at the pole | 0.40 m | 0.04 m |
| Going around the pole | 2.9–3.8 s | 3.0–3.8 s |
| Failed VLM calls | 0 | – |
| Control loop, slowest run per group | 19.6 Hz; at most 0.2 % of steps > 75 ms late | – |
| Simulation speed (RTF, slowest run per group) | 0.93–0.96 | – |

Per group, the time to goal was 4.9 to 11.7 times shorter (median 6.3 times). No simulator errors and no frozen-depth
steps.

## Jetson health

tegrastats every second over the whole 81 min (4,837 samples), logged by `neurodrone/scripts/jetson_tegra_log.py`;
summary in [`tegra_summary.json`](tegra_summary.json).

| | Value |
|---|---|
| RAM used, max | 5,905 of 7,620 MB (≥ 1,715 MB free) |
| Swap, max | 127 MB |
| Temperature | max 60.4 °C, median 56.5 °C |
| Power | 10.6 W mean, 18.8 W max |
| GPU busy | 38 % of the time (idle while PX4 and Gazebo restart) |
| GPU clock | 1,020 MHz from first to last minute: no throttling |

## Findings

1. Every run reached the right target: 60/60, against 57/60 on the laptop.
2. The answer is about 10 times faster (4.61–5.19 s against 49.2–55.2 s). nd_obstacles about 4.6–5.0 s, nd_test about
   5.1–5.2 s. Stage 1 measured 4.69 s on the Jetson alone, so the USB link and the picture encoding add at most about
   0.5 s.
3. The time to goal is about 6 times shorter, not 10 times. The flight and the going-around do not get faster, and with
   fast answers they are now a large part of the time. Example: nd_test, red box: 21.1 s, of which 2 matching answers
   (about 10 s) before the drone sets off and about 11 s of flying.
4. More answers per run (median 4–7 against 2–6). With 5-s answers several arrive during the flight, and each accepted
   answer updates the goal. On the laptop almost none arrived during the flight.
5. Stand-off: in nd_obstacles closer to the aim (1.57–2.00 m against 1.92–2.05 m), in nd_test about the same
   (1.94–2.11 m against 1.88–2.05 m). With 5 runs per group this is not a clear difference.
6. Sweep and active search take about the same time (median of group medians: sweep 28.0 s, active 31.7 s). For the
   blue barrel the active search was 7.7 s faster in nd_test (31.0 against 38.7 s) but 11.8 s slower in nd_obstacles
   (32.4 against 20.6 s). On the laptop it saved about one answer (about 50 s) for the barrel. With 5-s answers a turn
   costs about as much as an answer, so the choice of search matters much less.
7. No failed VLM calls in all 60 runs. Two HTTP 500 errors in an earlier check run did not come back; the series table
   now counts failed calls and the run logs keep Ollama's own error text.
8. The VLM's delay is wall-clock time. At a real-time factor of 0.93–0.96 it was about 4–7 % shorter in simulated time
   than measured; this does not change the comparison. With the Gazebo window open the factor had been 0.53 in a test,
   so the series ran headless.
9. The Jetson stayed cool (max 60.4 °C), unthrottled (1,020 MHz throughout) and kept at least 1.7 GB free.

## Pass check

| Check | Measured | Result |
|---|---|---|
| success comparable to stage 0 | 60/60 against 57/60 | pass |
| 20 Hz held on the Jetson | not covered: the mission program ran on the workstation (19.6 Hz there) | moves to stages 3 and 5 |

Stage 2a passed. The 20 Hz check moves to stage 3 (frame timing and the depth guard on the Jetson while the VLM answers
non-stop) and stage 5 (the full program on the Jetson with the real flight controller).
