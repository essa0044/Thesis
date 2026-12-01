# Job 131 (Fri 6 Nov, GPU): firm up the LFM3-VL 2B result before relying on it.
#  1. seed 1 (a second sample draw) for LFM3-VL 2B, all strategies (full / zoom / confirm / tiles / tiles_confirm)
#  2. LFM3-VL 2B and Qwen3-VL-4B strategies on RefCOCO testA/testB (more data on ground-level photos)
#  3. Qwen3-VL-4B strategies at 896 px (the Jetson setting) on RefDrone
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
EnsureOllama
"=== 1. LFM3-VL 2B, seed 1  " + (T)
& $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom_seed1" --api native --models lfm3-vl:2b --tasks "refdrone:test" "grefcoco:val" --n 1000 --seed 1 2>&1 | Select-String -Pattern $pat
Unload
foreach ($m in "lfm3-vl:2b", "qwen3-vl:4b-instruct") {
    EnsureOllama
    "=== 2. RefCOCO testA/testB strategies, $m  " + (T)
    & $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom" --api native --models $m --tasks "refcoco:testA" "refcoco:testB" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
EnsureOllama
"=== 3. Qwen3-VL-4B strategies at 896 px  " + (T)
& $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom_896" --api native --models qwen3-vl:4b-instruct --tasks "refdrone:test" --n 1000 --max-side 896 2>&1 | Select-String -Pattern $pat
Unload
"=== job 131 finished  " + (T)
