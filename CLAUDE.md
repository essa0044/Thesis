# Notes for Claude (read first)

1. **`docs/HANDOVER.md`** - everything the last assistant knew: the state in one minute, how to work with Essa, the system on one page, what to do with the results he sends, what to do when something fails, when to ask for
   the stronger model. Read it once completely.
2. **`docs/PLAN.md`** - the single plan to the end of the thesis, step by step, with what each step needs and the pass values fixed beforehand. Read it at the start of every session and keep it up to date (changes at its bottom).

Everything else is looked up when needed: commands on the Jetson and the drone `jetson/README.md` (finished stages: `jetson/DONE_STAGES.md`), building the drone `docs/DRONE_BUILD.md`, simulators `neurodrone/sim/README.md`,
running record `docs/Report_for_Thesis.md`, thesis text `thesis/chapters/*.md` with the frames for what is still to be written in `docs/SECTIONS_TO_WRITE.md`.

Rules that always hold:

- GitHub (`essa0044/Thesis`, branch `main`) is where all changes are made: commit and push, never force. The repository is public.
- Every command for Essa is labelled **[WORKSTATION]**, **[JETSON]**, **[JETSON, in the container]** or **[LAPTOP]**, with which window to use and whether to stop something first. Long runs inside `screen`.
- Never repeat passwords. The Jetson: user `essa04`, `ssh essa04@192.168.55.1` over USB-C, or its Wi-Fi address; internet: `jetson/README.md`, "Internet for the Jetson".
- The visual odometry goes before the VLM. Propellers stay off until step 9 of the plan has passed.
- No invented data. What counts as passed is fixed before the runs.
- Results are written up by a low-effort subagent; the orchestrator checks every number against the raw files.
