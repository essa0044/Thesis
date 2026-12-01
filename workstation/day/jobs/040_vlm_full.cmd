@echo off
cd /d "%~dp0..\.."
set PY=.venv\Scripts\python.exe
set B=neurodrone\scripts\bench_grounding.py
powershell -NoProfile -Command "try { (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 3) | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_ollama_vulkan.ps1"
echo === A1-A4: drone prompt, 500 scored + 50 calibration samples per task, all models  %TIME%
%PY% %B% --data data --out results\vlm\full --n 500 --calib 50 --server-note "Vulkan backend" --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen2.5vl:3b qwen3-vl:8b-instruct qwen2.5vl:3b-fp16 --tasks refcoco:testA refcoco:testB refcoco:val grefcoco:val refdrone:test
echo === harness check: each model's own grounding prompt on RefCOCO (compare with the published numbers)  %TIME%
%PY% %B% --data data --out results\vlm\native --prompt native --server-note "Vulkan backend" --n 500 --calib 50 --models qwen2.5vl:3b-fp16 qwen2.5vl:3b qwen3-vl:2b-instruct --tasks refcoco:testA refcoco:testB refcoco:val
echo === A5: image size sweep  %TIME%
for %%s in (1024 768 512 384) do %PY% %B% --data data --out results\vlm\size --max-side %%s --server-note "Vulkan backend" --n 200 --calib 50 --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct --tasks refcoco:testA refdrone:test
echo === finished  %TIME%
