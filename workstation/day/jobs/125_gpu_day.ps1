# Job 125 (Thu 5 Nov): GPU queue for the Jetson decision. Native API, Vulkan. Results under results\vlm\.
#  1. grid\  : region grounding as in "VLN on the Fly" (name one of 9 cells of a 3x3 grid + confidence, or "not
#              visible") for Qwen3-VL 2B/4B/8B, Gemma 4 E2B, Qwen3.5-4B; compared with the cell of the box the same
#              model drew (box_cell_acc, from results\vlm\zoom). Short answers: is it faster, and as reliable?
#  2. size\  : image size sent to the model, 448 / 640 / 896 px (1024 = the earlier runs), Qwen3-VL 2B and 4B:
#              accuracy vs latency (fewer image tokens = faster on the Jetson)
#  3. quant\ : 8-bit (q8_0) vs the default 4-bit for Qwen3-VL 2B and 4B
#  4. new\   : the new small models pulled by job 124 (skipped if the pull failed), boxes and grid
#  5. grid\  : RefCOCO testA/testB for Qwen3-VL 2B/4B (more grid data while the GPU is free)
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
function T { Get-Date -Format "ddd HH:mm:ss" }
function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
function EnsureOllama { if (-not (Up)) { "--- Ollama not answering, starting it (Vulkan)  " + (T); & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1" } }
function Unload {
    try { $ps = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/ps -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
          foreach ($m in $ps.models) { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/generate -Method POST -Body ('{"model": "' + $m.name + '", "keep_alive": 0}') -ContentType "application/json" -UseBasicParsing -TimeoutSec 60 | Out-Null } } catch { }
}
function Have($m) { try { $t = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/tags -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json; return [bool]($t.models | Where-Object { $_.name -eq $m }) } catch { return $false } }
$pat = "^==|samples$|GIVING UP|Error|Traceback"
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_bench_grid.py tests\test_bench_zoom.py tests\test_bench_grounding.py 2>&1 | Select-Object -Last 1; Pop-Location

foreach ($m in "qwen3-vl:4b-instruct", "qwen3-vl:2b-instruct", "qwen3-vl:8b-instruct", "gemma4:e2b", "qwen3.5:4b") {
    EnsureOllama
    "=== 1. grid, $m  " + (T)
    & $py "$S\bench_grid.py" --data data --out "results\vlm\grid" --box-cache "results\vlm\zoom" --models $m --tasks "refdrone:test" "grefcoco:val" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
foreach ($m in "qwen3-vl:4b-instruct", "qwen3-vl:2b-instruct") {
    foreach ($ms in 448, 640, 896) {
        EnsureOllama
        "=== 2. image size $ms px, $m  " + (T)
        & $py "$S\bench_grounding.py" --data data --out "results\vlm\size" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" --n 500 --max-side $ms 2>&1 | Select-String -Pattern $pat
        & $py "$S\bench_grid.py" --data data --out "results\vlm\size_grid" --models $m --tasks "refdrone:test" "grefcoco:val" --n 500 --max-side $ms 2>&1 | Select-String -Pattern $pat
    }
    EnsureOllama
    "=== 2. image size 1024 px (reference, same 500 samples), $m  " + (T)
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\size" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" --n 500 --max-side 1024 2>&1 | Select-String -Pattern $pat
    Unload
}
"=== waiting for the pulls of job 124 (up to 3 h)  " + (T)
& $py "$S\wait_models.py" qwen3-vl:4b-instruct-q8_0 qwen3-vl:2b-instruct-q8_0 2>&1 | Select-Object -Last 1
foreach ($m in "qwen3-vl:4b-instruct-q8_0", "qwen3-vl:2b-instruct-q8_0", "qwen3-vl:4b-instruct", "qwen3-vl:2b-instruct") {
    if (-not (Have $m)) { "--- $m not present, skipped"; continue }
    EnsureOllama
    "=== 3. quantisation, $m  " + (T)
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\quant" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" "refcoco:testA" --n 500 2>&1 | Select-String -Pattern $pat
    Unload
}
foreach ($m in "lfm3-vl:2b", "bonsai-2:2b", "bonsai-2:4b", "nemotron-3.5-bolt:e4b") {
    if (-not (Have $m)) { "--- $m not present (pull failed or still running), skipped"; continue }
    EnsureOllama
    "=== 4. new model, boxes, $m  " + (T)
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\new" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" "refcoco:testA" --n 500 2>&1 | Select-String -Pattern $pat
    "=== 4. new model, grid, $m  " + (T)
    & $py "$S\bench_grid.py" --data data --out "results\vlm\grid" --models $m --tasks "refdrone:test" "grefcoco:val" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
foreach ($m in "qwen3-vl:4b-instruct", "qwen3-vl:2b-instruct") {
    EnsureOllama
    "=== 5. grid on RefCOCO, $m  " + (T)
    & $py "$S\bench_grid.py" --data data --out "results\vlm\grid" --box-cache "results\vlm\zoom" --models $m --tasks "refcoco:testA" "refcoco:testB" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
"=== job 125 finished  " + (T)
