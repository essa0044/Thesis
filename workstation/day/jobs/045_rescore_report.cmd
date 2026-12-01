@echo off
cd /d "%~dp0..\.."
set PY=.venv\Scripts\python.exe
set B=neurodrone\scripts\bench_grounding.py
echo === waiting for the VLM benchmark (040) to finish  %TIME%
:wait
if not exist day\jobs\040_vlm_full.done (timeout /t 30 /nobreak > nul & goto wait)
echo === re-scoring every saved answer with the final parser ("[]" = not found); no new model calls  %TIME%
%PY% %B% --data data --out results\vlm\full --n 500 --calib 50 --server-note "Vulkan backend" --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct qwen2.5vl:3b qwen3-vl:8b-instruct qwen2.5vl:3b-fp16 --tasks refcoco:testA refcoco:testB refcoco:val grefcoco:val refdrone:test
%PY% %B% --data data --out results\vlm\native --prompt native --server-note "Vulkan backend" --n 500 --calib 50 --models qwen2.5vl:3b-fp16 qwen2.5vl:3b qwen3-vl:2b-instruct --tasks refcoco:testA refcoco:testB refcoco:val
for %%s in (1024 768 512 384) do %PY% %B% --data data --out results\vlm\size --max-side %%s --server-note "Vulkan backend" --n 200 --calib 50 --models qwen3-vl:2b-instruct qwen3-vl:4b-instruct --tasks refcoco:testA refdrone:test
echo === tests  %TIME%
cd neurodrone
"..\.venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider
cd ..
echo === report  %TIME%
%PY% neurodrone\scripts\report_results.py --results results --out results\REPORT.md > nul
echo === done  %TIME%
