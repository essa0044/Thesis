# Qwen2.5-VL works on Ollama 0.24 (CUDA). Qwen3-VL crashes there (GGML_ASSERT in llama-context.cpp).
# Try two other ways to run Qwen3-VL on this PC (old driver, no admin), then leave 0.24 running.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$o24 = Join-Path $base "tools\ollama-0.24.0\ollama.exe"
$o40 = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
function Up { try { (Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3).Content } catch { $null } }
function Serve($exe, $tag, $extra) {
    Get-Process -Name "ollama app", "ollama" -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 4
    foreach ($k in @("OLLAMA_NEW_ENGINE", "OLLAMA_VULKAN", "CUDA_VISIBLE_DEVICES", "GGML_VK_VISIBLE_DEVICES")) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
    $env:OLLAMA_CONTEXT_LENGTH = "8192"; $env:OLLAMA_KEEP_ALIVE = "60m"; $env:OLLAMA_MAX_LOADED_MODELS = "5"; $env:OLLAMA_NUM_PARALLEL = "1"
    foreach ($k in $extra.Keys) { Set-Item "Env:$k" $extra[$k] }
    $log = Join-Path $base "results\logs\ollama_$tag.log"
    Start-Process -FilePath $exe -ArgumentList "serve" -NoNewWindow -RedirectStandardError $log -RedirectStandardOutput ($log + ".out")
    for ($i = 0; $i -lt 30 -and -not (Up); $i++) { Start-Sleep 2 }
    "######## $tag  server: " + (Up) + "  env: " + (($extra.Keys | ForEach-Object { "$_=" + $extra[$_] }) -join " ")
    return $log
}
$log = Serve $o24 "024_newengine" @{ "OLLAMA_NEW_ENGINE" = "1" }
& ".venv\Scripts\python.exe" day\jobs\diag_ollama.py qwen3-vl:2b-instruct 2>&1
Select-String -Path $log -Pattern "GGML_ASSERT|error|vulkan|Vulkan|runner started|ollama-engine" | Select-Object -Last 12 | ForEach-Object { "   log: " + $_.Line.Substring(0, [Math]::Min(250, $_.Line.Length)) }

$log = Serve $o40 "040_vulkan" @{ "OLLAMA_VULKAN" = "1"; "CUDA_VISIBLE_DEVICES" = "-1" }
& ".venv\Scripts\python.exe" day\jobs\diag_ollama.py qwen3-vl:2b-instruct qwen2.5vl:3b 2>&1
Select-String -Path $log -Pattern "GGML_ASSERT|error|vulkan|Vulkan|runner started|inference compute" | Select-Object -Last 12 | ForEach-Object { "   log: " + $_.Line.Substring(0, [Math]::Min(250, $_.Line.Length)) }

$log = Serve $o24 "024" @{}
"left Ollama 0.24 (CUDA) running"
