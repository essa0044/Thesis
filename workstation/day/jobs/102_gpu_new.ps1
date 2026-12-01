# Job 102 (Wed 4 Nov): the newer small VLM families on the same grounding benchmark. Results: results\vlm\new_models\
#   Qwen3.5 0.8B / 2B / 4B / 9B and Gemma 4 E2B / E4B / 12B (default q4_K_M quantisation, vision built in),
#   through Ollama's native API with thinking switched OFF (a drone cannot wait for reasoning),
#   plus Qwen3-VL-4B-instruct through the same API as the link to the earlier results.
#   Per model: speed + format check on 10 RefCOCO images (raw answers logged), then RefDrone test in full
#   and the seed-0 500-sample RefCOCO testA / testB / gRefCOCO val sets (same samples as results\vlm\full).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$B = "neurodrone\scripts\bench_grounding.py"
$OUT = "results\vlm\new_models"
function T { Get-Date -Format "ddd HH:mm:ss" }
function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
function EnsureOllama {
    if (-not (Up)) {
        "--- Ollama not answering, starting it  " + (T)
        & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1"
    }
}
function HasModel($m) {
    try { $t = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/tags -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
          return [bool]($t.models | Where-Object { $_.name -eq $m }) } catch { return $false }
}
# (these return a bool: everything they print goes to the host, not into the return value)
function WaitModel($m, $hours) {
    $until = (Get-Date).AddHours($hours)
    while (-not (HasModel $m)) {
        if ((Get-Date) -gt $until) { Write-Host "--- $m still not pulled after $hours h: skipped"; return $false }
        if (Test-Path "day\jobs\101_pull_new.done") {
            Start-Sleep 30
            if (-not (HasModel $m)) { Write-Host "--- ${m}: the pull job ended without it: skipped"; return $false }
        }
        EnsureOllama | Out-Host
        Start-Sleep 60
    }
    return $true
}
function Unload {
    try {
        $ps = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/ps -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
        foreach ($m in $ps.models) {
            $body = '{"model": "' + $m.name + '", "keep_alive": 0}'
            Invoke-WebRequest -Uri http://127.0.0.1:11434/api/generate -Method POST -Body $body -ContentType "application/json" -UseBasicParsing -TimeoutSec 60 | Out-Null
        }
    } catch { Write-Host "--- unload: $_" }
}
function Speed($m, $sc) {
    & $py $B --data data --out $sc --api native --server-note "Vulkan backend" --models $m --tasks "refcoco:testA" --n 10 --calib 2 2>&1 |
        Select-String -Pattern "^==|GIVING UP|Traceback" | Out-Host
    $tag = $m.Replace(':', '_').Replace('/', '_')
    & $py day\jobs\show_answers.py "$sc\${tag}__refcoco_testA__drone__1024__native.jsonl" 3 2>&1 | Out-Host
    $lat = $null
    try { $s = Get-Content "$sc\summary.json" -Raw | ConvertFrom-Json
          $lat = ($s | Where-Object { $_.model -eq $m } | Select-Object -First 1).latency_s_median } catch { }
    return $lat
}
# 10 quick requests first (raw answers logged, to see the box format). A model that does not answer, or is
# too slow, is skipped instead of blocking the queue. If it does not answer at all, Ollama is restarted on the
# Vulkan backend once and the check repeated (the CUDA backend crashes on this PC's driver).
function FastEnough($m, $maxs) {
    EnsureOllama | Out-Host
    $sc = "results\vlm\_smoke102"
    $lat = Speed $m $sc
    if ($lat -eq $null -or [double]::IsNaN([double]$lat)) {
        Write-Host "--- ${m}: no answers; restarting Ollama (Vulkan) and trying once more"
        & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1" | Out-Host
        $lat = Speed $m $sc
    }
    try { $ps = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/ps -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
          foreach ($x in $ps.models) { Write-Host "    loaded: $($x.name)  size $([math]::Round($x.size / 1GB, 1)) GiB, on GPU $([math]::Round($x.size_vram / 1GB, 1)) GiB" } } catch { }
    if ($lat -eq $null -or [double]::IsNaN([double]$lat) -or $lat -gt $maxs) { Write-Host "--- ${m}: median latency $lat s > $maxs s (or no answers): skipped"; Unload | Out-Host; return $false }
    Write-Host "--- ${m}: median latency $lat s on the speed check"
    return $true
}
function Bench([string[]]$models, [string[]]$tasks, [string[]]$extra) {
    foreach ($pass in 1, 2) {   # the second pass only re-asks requests that failed (the script resumes)
        EnsureOllama
        "=== pass $pass  $($models -join ' ')  $($tasks -join ' ')  $($extra -join ' ')  " + (T)
        & $py $B --data data --out $OUT --api native --server-note "Vulkan backend" --models $models --tasks $tasks $extra 2>&1 |
            Select-String -Pattern "^==|GIVING UP|Error|Traceback|samples loaded"
    }
}

"=== job 102 starts  " + (T)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_bench_grounding.py 2>&1 | Select-Object -Last 2; Pop-Location
EnsureOllama
foreach ($m in "qwen3.5:4b", "qwen3.5:2b", "gemma4:e4b", "gemma4:e2b", "qwen3.5:9b", "qwen3.5:0.8b", "gemma4:12b", "qwen3-vl:4b-instruct") {
    "=== $m  " + (T)
    if (-not (WaitModel $m 10)) { continue }
    if (-not (FastEnough $m 8)) { continue }
    Bench @($m) @("refdrone:test") @("--full")
    Bench @($m) @("refcoco:testA", "refcoco:testB", "grefcoco:val") @()
    Unload
}
"=== results  " + (T)
& $py day\jobs\show_vlm_summary.py "$OUT\summary.json" 2>&1
"=== job 102 finished  " + (T)
