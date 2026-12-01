@echo off
cd /d "%~dp0..\.."
echo === stopping the old smoke job (it waited for the thinking variants)
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*wait_models.py*' -and $_.CommandLine -notlike '*instruct*' } | ForEach-Object { 'stopping pid ' + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force }"
".venv\Scripts\python.exe" neurodrone\scripts\wait_models.py qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen2.5vl:3b qwen3-vl:8b-instruct qwen2.5vl:3b-fp16
if errorlevel 1 exit /b 1
echo === smoke test: 20 scored + 10 calibration samples per task, all models
".venv\Scripts\python.exe" neurodrone\scripts\bench_grounding.py --data data --out results\vlm\smoke --n 20 --calib 10 --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen2.5vl:3b qwen3-vl:8b-instruct qwen2.5vl:3b-fp16 --tasks refcoco:testA grefcoco:val refdrone:test
