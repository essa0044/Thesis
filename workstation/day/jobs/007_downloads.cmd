@echo off
cd /d "%~dp0..\.."
echo === downloads restarted with the direct Drive URL (gdown was refused)  %DATE% %TIME% >> results\logs\downloads.log
".venv\Scripts\python.exe" neurodrone\scripts\get_datasets.py --root data --only evttc mvsec >> results\logs\downloads.log 2>&1
echo === extra EvTTC sequences  %TIME% >> results\logs\downloads.log
".venv\Scripts\python.exe" neurodrone\scripts\get_datasets.py --root data --only extra >> results\logs\downloads.log 2>&1
echo === downloads finished  %TIME% >> results\logs\downloads.log
