# Job 104 (Wed 4 Nov): after job 102. Two-step grounding strategies and a stricter prompt, for the current
# drone model (Qwen3-VL-4B-instruct) and the best new model of job 102 (pick_winner.py). Native API, thinking off.
#  1. bench_zoom.py (results\vlm\zoom): zoom-in refinement, yes/no confirmation of the box, tile search when
#     not found; RefDrone test, gRefCOCO val, RefCOCO testA, 1000 seed-0 samples each (+50 calibration)
#  2. strict prompt (results\vlm\strict): "only found=true if every detail matches"; RefDrone test in full,
#     gRefCOCO val 500 (the no-target errors were the main weakness)
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
function T { Get-Date -Format "ddd HH:mm:ss" }
function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
function EnsureOllama {
    if (-not (Up)) {
        "--- Ollama not answering, starting it  " + (T)
        & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1"
    }
}
function Unload {
    try {
        $ps = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/ps -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
        foreach ($m in $ps.models) {
            $body = '{"model": "' + $m.name + '", "keep_alive": 0}'
            Invoke-WebRequest -Uri http://127.0.0.1:11434/api/generate -Method POST -Body $body -ContentType "application/json" -UseBasicParsing -TimeoutSec 60 | Out-Null
        }
    } catch { "--- unload: $_" }
}

"=== waiting for job 102 (one VLM run at a time on the GPU)  " + (T)
$until = (Get-Date).AddHours(40)
while (-not (Test-Path "day\jobs\102_gpu_new.done")) {
    if ((Get-Date) -gt $until) { "--- job 102 still running after 40 h: going ahead anyway  " + (T); break }
    Start-Sleep 120
}
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_bench_zoom.py 2>&1 | Select-Object -Last 2; Pop-Location
# re-score job 102's stored answers with the current parser (4 Nov 13:55: 0-1 answers from models that
# usually answer 0-1000 are now read correctly); nothing is asked again unless a request had failed
"=== re-scoring results\vlm\new_models  " + (T)
foreach ($m in "qwen3.5:4b", "qwen3.5:2b", "gemma4:e4b", "gemma4:e2b", "qwen3.5:9b", "qwen3.5:0.8b", "gemma4:12b", "qwen3-vl:4b-instruct") {
    EnsureOllama
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\new_models" --api native --server-note "Vulkan backend" --models $m --tasks "refdrone:test" --full 2>&1 | Select-String -Pattern "^=="
    & $py "$S\bench_grounding.py" --data data --out "results\vlm\new_models" --api native --server-note "Vulkan backend" --models $m --tasks "refcoco:testA" "refcoco:testB" "grefcoco:val" 2>&1 | Select-String -Pattern "^=="
}
& $py day\jobs\show_vlm_summary.py "results\vlm\new_models\summary.json" 2>&1
& $py day\jobs\pick_winner.py "results\vlm\new_models\summary.json" 2>&1 | Out-Host
$win = (& $py day\jobs\pick_winner.py "results\vlm\new_models\summary.json" 2>$null | Select-Object -Last 1)
$win = "$win".Trim()
$models = @("qwen3-vl:4b-instruct")
if ($win -ne "qwen3-vl:4b-instruct") { $models += $win }
"=== models: $($models -join ', ')  " + (T)

foreach ($m in $models) {
    foreach ($pass in 1, 2) {
        EnsureOllama
        "=== 1. strategies, $m, pass $pass  " + (T)
        & $py "$S\bench_zoom.py" --data data --out "results\vlm\zoom" --api native --models $m --tasks "refdrone:test" "grefcoco:val" "refcoco:testA" --n 1000 2>&1 |
            Select-String -Pattern "^==|samples$|Error|Traceback"
    }
    foreach ($pass in 1, 2) {
        EnsureOllama
        "=== 2. strict prompt, $m, pass $pass  " + (T)
        & $py "$S\bench_grounding.py" --data data --out "results\vlm\strict" --api native --prompt strict --server-note "Vulkan backend" --models $m --tasks "refdrone:test" --full 2>&1 |
            Select-String -Pattern "^==|GIVING UP|Error|Traceback"
        & $py "$S\bench_grounding.py" --data data --out "results\vlm\strict" --api native --prompt strict --server-note "Vulkan backend" --models $m --tasks "grefcoco:val" 2>&1 |
            Select-String -Pattern "^==|GIVING UP|Error|Traceback"
    }
    Unload
}
"=== strict prompt results  " + (T)
& $py day\jobs\show_vlm_summary.py "results\vlm\strict\summary.json" 2>&1
"=== job 104 finished  " + (T)
