# Workstation snapshot (lab PC m4001-23-01)

Copy of `C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis` on the lab workstation (NVIDIA RTX 6000 Ada), taken
1 December 2026. It is kept as it was on that machine, for reference and for comparing versions. **The live code is in
`neurodrone/` at the top of this repository**; edit it there, not here.

| Folder | What it is |
|---|---|
| `neurodrone/` | the workstation's code line (Nov 2026). Shared files (mission, gz_camera, vehicle, sim_mission, bench_grounding and their tests) are **older** here than in the top-level `neurodrone/`; the scripts and tests that existed only here were copied into the top-level package. |
| `results/vlm/` | Chapter 4 evidence: every VLM benchmark run (per-sample answers `*.jsonl`, the sample lists, `summary.json`) |
| `results/REPORT.md`, `NOTES_2026-10-29.md`, `environment.txt` | generated report of the October runs, notes, software versions |
| `results/events*`, `oda*`, `tartanair*`, `sweep`, `onsets*` | event-camera / spiking-detector side study (EvTTC, MVSEC, ODA, TartanAir) |
| `results/logs/jobs/` | the log of every job the runner executed |
| `day/` | the job runner (`runner.ps1`) and all job scripts (`jobs/*.ps1`, `*.cmd`, helper `*.py`) |
| `setup/`, `vlm_test/` | first workstation checks and the first small VLM test (32 COCO images) |
| top level | early plan, hardware list and status notes |

**Left out on purpose** (size, or can be re-made):

- `.venv/`, `__pycache__/`; `data/` (datasets, ~20 GB: COCO cache, gRefCOCO, MVSEC; re-downloaded by
  `neurodrone/scripts/get_datasets.py`, `get_oda.py`, `get_tartanair.py`); `tools/ollama-0.24.0/` (Ollama binaries).
- `results/logs/ollama_*.log` (up to 6.8 GB of server logs), `results/slices/*.npz` and other `*.npz` event traces.
- Files over 20 MB: `results/oda/spiking/run.json`, `oda2/spiking/run.json`, the four `oda4/*/run.json` (46-127 MB).
- Spiking-detector per-parameter files: `curve_b*.json` / `settings*.json` in the `b0.xx` folders of `sweep/`,
  `events32/spiking`, `events_avail/spiking`, `events_beta_curve*`; their cross-validated results (`cv*.json`) are here.
- `results/tartanair2/`: only the summaries (`summary.json`, `grid*.json`); the per-sequence traces, `run.json` and
  `scores.json` files (~1,100 files) stayed on the workstation.
- `nd_update.zip`, `nd_sim_kit.tar.gz` (old transfer packages), the runner's `.started` / `.done` marker files.
