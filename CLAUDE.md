# Notes for Claude (read first)

- **Plan to the end of the thesis: `docs/PLAN.md`** - current stage, milestones, what to arrange, the protocol of every
  remaining test. Read it at the start of a session and keep it up to date (note changes at its bottom).
- Operating manuals: `jetson/README.md` (Jetson, camera, stages 1-6, route 1 for the IMU), `neurodrone/sim/README.md`
  (simulation). Running record: `docs/Report_for_Thesis.md`. Thesis text: `thesis/chapters/*.md`.
- GitHub (`essa0044/Thesis`) is where all changes are made: commit and push.
- Every command for Essa is labelled **[WORKSTATION]**, **[JETSON]**, **[JETSON, in the container]** or **[LAPTOP]**,
  with which window to use and whether to stop something first. Long runs inside `screen`.
- Never repeat passwords. The Jetson: user `essa04`, `ssh essa04@192.168.55.1` over USB-C from the lab workstation;
  its internet goes through the workstation (NAT, `jetson/README.md`), lost after either machine restarts.
- Results are written up by a low-effort subagent; the orchestrator checks every number against the raw files.
