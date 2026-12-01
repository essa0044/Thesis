@echo off
cd /d "%~dp0..\.."
".venv\Scripts\python.exe" neurodrone\scripts\wait_models.py qwen3-vl:2b qwen3-vl:4b qwen2.5vl:3b qwen3-vl:8b qwen2.5vl:3b-fp16
if errorlevel 1 exit /b 1
echo === smoke test: 20 scored + 10 calibration samples per task, all models
".venv\Scripts\python.exe" neurodrone\scripts\bench_grounding.py --data data --out results\vlm\smoke --n 20 --calib 10 --models qwen3-vl:2b qwen3-vl:4b qwen2.5vl:3b qwen3-vl:8b qwen2.5vl:3b-fp16 --tasks refcoco:testA grefcoco:val refdrone:test
