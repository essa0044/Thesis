@echo off
cd /d "%~dp0..\.."
set PY=.venv\Scripts\python.exe
echo === report with seed 1, CV, onsets, energy  %TIME%
%PY% neurodrone\scripts\report_results.py --results results --out results\REPORT.md
echo === done  %TIME%
