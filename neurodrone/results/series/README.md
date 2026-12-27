# Simulated missions (PX4 + Gazebo): one folder per series

Every folder holds one log per flight (`<world>__<target>__<run>.jsonl`, 20 lines per second and every VLM answer), `run_info.txt` (versions, settings), PX4's own output (`px4/`), the table
(`summary.md`, `.csv`, `.json`) and the pictures the VLM saw (`frames/`). Tables again: `scripts/analyze_series.py`; series side by side: `scripts/compare_series.py`.

| Folder | What | Used in the thesis |
|---|---|---|
| `20261114_1816_sweep`, `20261114_1903_active` | first try on the laptop, 2 x 12 flights, VLM on the processor | no (Report 15.6) |
| `20261115_0005_sweep`, `20261115_0247_active` | second try, after the first fixes; the active half was interrupted | no (Report 15.7) |
| `20261115_1817_sweep`, `20261115_2035_active` | **final series on the laptop**, 2 x 30 flights, VLM about 50 s per answer | Chapter 5 |
| `20261207_1036_first_try` | lab workstation: cameras and the Jetson's VLM only, no flight | no |
| `20261207_1056_sweep`, `20261207_1101_sweep` | lab workstation: broken off while PX4 was still being built | no |
| `20261207_1107_sweep` | lab workstation: the first complete flight with the Jetson's VLM | no |
| `20261207_1123_sweep`, `20261207_1202_active` | **stage 2a**, 2 x 30 flights, the Jetson's VLM, about 5 s per answer | Chapter 6, stage 2a |
| `stage2c_A_sweep`, `stage2c_A_active` | **stage 2c, part A**, 2 x 30 flights, VLM on the fast graphics card, 0.4 s per answer | Chapter 6, stage 2c |
| `stage2c_B_sweep`, `stage2c_B_active` | **part B**, the same with the flight rules of 22 December | Chapter 6, stage 2c |
| `stage2c_C_absent` | **part C**, 12 flights with an object that is not there | Chapter 6, stage 2c |

Stage 2c together: `../stage2c/README.md` (its log: `stage2c.log`).
