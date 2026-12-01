# Job 127 (Thu 5 Nov, night, GPU): starts when job 125 is done (waits for its .done marker).
#  1. zoom\ : the two-step strategies (zoom, confirm, tiles, tiles_confirm) for the new small models that answered
#             with valid boxes in job 125 (LFM3-VL 2B, Bonsai-2 4B, Nemotron-3.5-Bolt E4B; Bonsai-2 2B as well)
#  2. seed1\: a second sample draw (seed 1) for the Jetson candidates: Qwen3-VL-4B at 1024 and 896 px and 8-bit,
#             Qwen3-VL-2B at 1024 px - how stable are the differences of job 125?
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
"=== waiting for job 125 to finish  " + (T)
while (-not (Test-Path "day\jobs\125_gpu_day.done")) { Start-Sleep -Seconds 60 }
"=== job 125 done, starting  " + (T)
foreach ($m in "lfm3-vl:2b", "bonsai-2:4b", "nemotron-3.5-bolt:e4b", "bonsai-2:2b") {
    if (-not (Have $m)) { "--- $m not present, skipped"; continue }
    EnsureOllama
    "=== 1. strategies, $m  " + (T)
    & $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom" --api native --models $m --tasks "refdrone:test" "grefcoco:val" --n 1000 2>&1 | Select-String -Pattern $pat
    Unload
}
foreach ($cfg in @(@("qwen3-vl:4b-instruct", 1024), @("qwen3-vl:4b-instruct", 896), @("qwen3-vl:4b-instruct-q8_0", 1024), @("qwen3-vl:2b-instruct", 1024))) {
    $m = $cfg[0]; $ms = $cfg[1]
    EnsureOllama
    "=== 2. seed 1, $m at $ms px  " + (T)
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\seed1" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" "grefcoco:val" --n 500 --seed 1 --max-side $ms 2>&1 | Select-String -Pattern $pat
    Unload
}
"=== job 127 finished  " + (T)
