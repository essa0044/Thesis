# Thesis: VLM-guided drone with a depth-camera guard

Backup of everything related to the MSc thesis (NeuroDrone): code, results, procurement lists, drafts and the
running report. Each machine's files are kept in their own folder so versions can be compared.

| Folder | What | From |
|---|---|---|
| `docs/PLAN.md` | **The plan to the end of the thesis. Start here.** Every step: what you need, what you do, how you see that it worked, what to send; dates, shopping list, pass values, risks | this repo |
| `docs/HANDOVER.md` | For the assistant (Claude) that goes on: state, decisions with their reasons, how results are evaluated and written up, faults and their way out | this repo, 27 Dec 2026 |
| `docs/DRONE_BUILD.md` | Building the drone: assembly, wiring, firmware, calibration, motor test, propellers | this repo, 27 Dec 2026 |
| `jetson/` | **Every command on the Jetson and the drone** (`README.md`), scripts for the start of a day, packing results, the visual odometry. What is done: `DONE_STAGES.md` | this repo |
| `results/jetson/` | Results of the tests on the real Jetson and camera | this repo |
| `thesis/` | The thesis text (`chapters/*.md`), figures, `build.sh` makes the Word file | this repo |
| `docs/SECTIONS_TO_WRITE.md`, `docs/TEXT_CORRECTIONS.md`, `docs/PLAN_HISTORY.md` | frames for the sections that are still to be written; corrections already made; older versions of the plan | this repo |
| `docs/Report_for_Thesis.md` | The running report (every decision, version, test and result). This is the copy to edit from now on. | Exported from the Claude Docs "Report for Thesis", rev 90, 12 Nov 2026 |
| `docs/Report_for_Thesis.docx` | Snapshot of the report as Word at the export (rev 90), including the five charts that the Markdown export replaces with placeholders. Not updated; the Markdown file is the current one | same |
| `neurodrone/` | **The working code**: VLM goal, search, depth guard and go-around, the flight program of the real drone (`scripts/fly_mission.py`), its link to PX4, the evaluation scripts, tests, two simulators (`sim/`), results of all simulated flights (`results/`) | this repo |
| `personal-pc/NeuroDrone-Thesis/` | Folder `Downloads\NeuroDrone-Thesis` on the personal laptop: early code (`neurodrone/`), first VLM test (`vlm_test/`), notes, hardware list, thesis plan and draft (state of mid October) | personal laptop |
| `personal-pc/downloads/` | Other thesis files from `Downloads`: procurement lists (Beschaffung, several versions), thesis draft, the simulation kit sent to WSL (`neurodrone_sim.tar.gz`, `setup_sim_ubuntu.sh`, `nd_update/` with the go-around change) and an older handoff zip | personal laptop |
| `personal-pc/wsl-neurodrone/` | The code that ran in Ubuntu 24.04 (WSL2) with PX4 + Gazebo, the four mission logs of 10 Nov (`mission_*.jsonl`) and the saved VLM frames | personal laptop, WSL (`~/neurodrone`, copied 12 Nov) |
| `workstation/` | Copy of the lab workstation's `NeuroDrone-Thesis` folder of 1 Dec 2026, only for reference; the working code is `neurodrone/` | lab workstation |

Not included: Python virtual environments, caches, large datasets (TartanAir, EvTTC, ODA), and the PX4 source.
