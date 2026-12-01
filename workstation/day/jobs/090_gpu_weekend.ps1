# Weekend GPU queue (one VLM run at a time). Results under results\vlm\:
#  1. fullsets       : the three Qwen3-VL instruct models (q4_K_M) on the FULL test sets
#                      (RefDrone test: every single-target and no-target expression; gRefCOCO val: every
#                      ref; RefCOCO testA/testB: every expression), minus 50 calibration samples each
#  2. quant          : q8_0 and bf16 of the same models; RefDrone in full, RefCOCO testA/testB and
#                      gRefCOCO val on the seed-0 500-sample sets, i.e. the same samples as vlm\full (q4_K_M)
#  3. size_refdrone  : image size on drone photos: 4B at 512-2048 px, 2B at 1536 and 2048 px (RefDrone full)
#  4. large          : two big reference models (30B-A3B MoE, 32B dense), same sets as the quant test
# Every stage runs twice: the second pass only re-asks requests that failed (the script resumes).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$B = "neurodrone\scripts\bench_grounding.py"

function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
function EnsureOllama {
    if (-not (Up)) {
        "--- Ollama not answering, starting it  " + (Get-Date -Format "ddd HH:mm:ss")
        & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1"
    }
}
function HasModel($m) {
    try { $t = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/tags -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
          return [bool]($t.models | Where-Object { $_.name -eq $m }) } catch { return $false }
}
# (these two return a bool: everything they print goes to the host, not into the return value)
function WaitModel($m, $hours) {
    $until = (Get-Date).AddHours($hours)
    while (-not (HasModel $m)) {
        if ((Get-Date) -gt $until) { Write-Host "--- $m still not pulled after $hours h: skipped"; return $false }
        if (Test-Path "day\jobs\091_pull.done") {
            Start-Sleep 30
            if (-not (HasModel $m)) { Write-Host "--- ${m}: the pull job ended without it: skipped"; return $false }
        }
        Start-Sleep 60
    }
    return $true
}
# 12 quick requests first: a model that falls back to the CPU (or is very slow on Vulkan) would block
# the queue for a day, so it is skipped if its median latency is above $maxs seconds
function FastEnough($m, $maxs) {
    EnsureOllama | Out-Host
    & $py $B --data data --out "results\vlm\_speedcheck" --server-note "Vulkan backend" --models $m --tasks "refcoco:testA" --n 10 --calib 2 2>&1 |
        Select-String -Pattern "^==|GIVING UP|Traceback" | Out-Host
    try { $ps = (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/ps -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json
          foreach ($x in $ps.models) { Write-Host "    loaded: $($x.name)  size $([math]::Round($x.size / 1GB, 1)) GiB, on GPU $([math]::Round($x.size_vram / 1GB, 1)) GiB" } } catch { }
    $lat = 999
    try { $s = Get-Content "results\vlm\_speedcheck\summary.json" -Raw | ConvertFrom-Json
          $lat = ($s | Where-Object { $_.model -eq $m } | Select-Object -First 1).latency_s_median } catch { }
    if ($lat -eq $null -or $lat -gt $maxs) { Write-Host "--- ${m}: median latency $lat s > $maxs s: skipped"; Unload | Out-Host; return $false }
    Write-Host "--- ${m}: median latency $lat s on the speed check"
    return $true
}
function Bench([string]$out, [string[]]$models, [string[]]$tasks, [string[]]$extra) {
    foreach ($pass in 1, 2) {
        EnsureOllama
        "=== pass $pass  $out  $($models -join ' ')  $($tasks -join ' ')  $($extra -join ' ')  " + (Get-Date -Format "ddd HH:mm:ss")
        & $py $B --data data --out $out --server-note "Vulkan backend" --models $models --tasks $tasks $extra 2>&1 |
            Select-String -Pattern "^==|GIVING UP|Error|Traceback|samples loaded"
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

"=== weekend GPU queue starts  " + (Get-Date -Format "ddd HH:mm:ss")
EnsureOllama

# 1. full test sets, the model to fly first
foreach ($m in "qwen3-vl:4b-instruct", "qwen3-vl:2b-instruct", "qwen3-vl:8b-instruct") {
    Bench "results\vlm\fullsets" @($m) @("refdrone:test", "grefcoco:val", "refcoco:testA", "refcoco:testB") @("--full")
    Unload
}

# 2. quantisation (q4_K_M = the default tags above)
foreach ($m in "qwen3-vl:4b-instruct-q8_0", "qwen3-vl:4b-instruct-bf16", "qwen3-vl:2b-instruct-q8_0",
               "qwen3-vl:2b-instruct-bf16", "qwen3-vl:8b-instruct-q8_0", "qwen3-vl:8b-instruct-bf16") {
    if ((WaitModel $m 6) -and (FastEnough $m 6)) {
        Bench "results\vlm\quant" @($m) @("refdrone:test") @("--full")
        Bench "results\vlm\quant" @($m) @("refcoco:testA", "refcoco:testB", "grefcoco:val") @("--n", "500", "--seed", "0")
        Unload
    }
}

# 3. image size on drone photos (1024 px is in fullsets)
foreach ($s in "512", "768", "1280", "1536", "2048") {
    Bench "results\vlm\size_refdrone" @("qwen3-vl:4b-instruct") @("refdrone:test") @("--full", "--max-side", $s)
}
foreach ($s in "1536", "2048") {
    Bench "results\vlm\size_refdrone" @("qwen3-vl:2b-instruct") @("refdrone:test") @("--full", "--max-side", $s)
}
Unload

# 4. large reference models
foreach ($m in "qwen3-vl:30b-a3b-instruct", "qwen3-vl:32b-instruct") {
    if ((WaitModel $m 6) -and (FastEnough $m 8)) {
        Bench "results\vlm\large" @($m) @("refdrone:test") @("--full")
        Bench "results\vlm\large" @($m) @("refcoco:testA", "refcoco:testB", "grefcoco:val") @("--n", "500", "--seed", "0")
        Unload
    }
}

Unload
"=== weekend GPU queue finished  " + (Get-Date -Format "ddd HH:mm:ss")
