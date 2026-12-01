# Job 116 (Wed 4 Nov, night): GPU queue. Native API. Results under results\vlm\.
#  1. zoom\ : the new "tiles_confirm" strategy (a box found only in a tile must pass the yes/no check) for the two
#     models of job 104 - their full-image, tile and check answers are cached, so only the new checks are asked
#  2. think\: thinking mode ON for Qwen3.5-4B and -9B (300 + 50 calibration samples of RefDrone and gRefCOCO):
#     does reasoning help grounding, and what does it cost in latency?
#  3. zoom\ : all four strategies for Qwen3-VL-2B and -8B (instruct) on RefDrone and gRefCOCO (1000 samples)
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
$pat = "^==|samples$|GIVING UP|Error|Traceback"
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_bench_zoom.py tests\test_bench_grounding.py 2>&1 | Select-Object -Last 1; Pop-Location

foreach ($m in "qwen3-vl:4b-instruct", "qwen3.5:4b") {
    EnsureOllama
    "=== 1. tiles_confirm, $m  " + (T)
    & $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom" --api native --models $m --tasks "refdrone:test" "grefcoco:val" "refcoco:testA" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
foreach ($m in "qwen3.5:4b", "qwen3.5:9b") {
    foreach ($pass in 1, 2) {
        EnsureOllama
        "=== 2. thinking on, $m, pass $pass  " + (T)
        & $py "$S\bench_grounding.py" --data data --out "results\vlm\think" --api native --think --max-tokens 4096 --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" --n 300 2>&1 | Select-String -Pattern $pat
    }
    Unload
}
foreach ($m in "qwen3-vl:2b-instruct", "qwen3-vl:8b-instruct") {
    foreach ($pass in 1, 2) {
        EnsureOllama
        "=== 3. strategies, $m, pass $pass  " + (T)
        & $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom" --api native --models $m --tasks "refdrone:test" "grefcoco:val" --n 1000 2>&1 | Select-String -Pattern $pat
    }
    Unload
}
"=== summaries  " + (T)
& $py day\jobs\show_vlm_summary.py "results\vlm\think\summary.json" 2>&1
"=== job 116 finished  " + (T)
