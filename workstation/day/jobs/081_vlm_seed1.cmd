@echo off
cd /d "%~dp0..\.."
set PY=.venv\Scripts\python.exe
powershell -NoProfile -Command "try { (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 3) | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_ollama_vulkan.ps1"
echo === stability check: same benchmark, new samples (seed 1), the three Qwen3-VL models  %TIME%
%PY% neurodrone\scripts\bench_grounding.py --data data --out results\vlm\seed1 --seed 1 --n 500 --calib 50 --server-note "Vulkan backend" --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen3-vl:8b-instruct --tasks refcoco:testA refcoco:testB refcoco:val grefcoco:val refdrone:test
echo === finished  %TIME%
