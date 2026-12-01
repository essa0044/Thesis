@echo off
cd /d "%~dp0..\.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_ollama_vulkan.ps1"
if errorlevel 1 exit /b 1
if exist results\vlm\smoke move results\vlm\smoke results\vlm\_smoke_before_vulkan
echo === smoke test on Ollama 0.40 Vulkan: 20 scored + 10 calibration samples per task, all models  %TIME%
".venv\Scripts\python.exe" neurodrone\scripts\bench_grounding.py --data data --out results\vlm\smoke --n 20 --calib 10 --server-note "Vulkan backend; CUDA needs driver 550+, PC has 546.12" --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen2.5vl:3b qwen3-vl:8b-instruct qwen2.5vl:3b-fp16 --tasks refcoco:testA grefcoco:val refdrone:test
echo === done  %TIME%
