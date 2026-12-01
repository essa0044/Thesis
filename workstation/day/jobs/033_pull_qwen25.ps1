# 005 hangs after the install (Start-Process -Wait also waits for the Ollama app the installer starts),
# so it never reached its pulls. Stop it and pull the Qwen2.5-VL models here.
$ErrorActionPreference = "Continue"
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*005_ollama.ps1*' } | ForEach-Object { "stopping job 005 (pid " + $_.ProcessId + ")"; Stop-Process -Id $_.ProcessId -Force }
$ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
"version: " + (& $ollama --version 2>&1)
foreach ($m in @("qwen2.5vl:3b", "qwen2.5vl:3b-fp16")) {
    $t0 = Get-Date
    & $ollama pull $m *> $null
    "pulled $m (exit $LASTEXITCODE) in " + [int]((Get-Date) - $t0).TotalSeconds + " s"
}
& $ollama list
"GPU check:"
& nvidia-smi --query-gpu=name,memory.used,memory.total,driver_version --format=csv 2>&1
