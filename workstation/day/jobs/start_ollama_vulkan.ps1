# Benchmark server: the installed Ollama 0.40 with its Vulkan backend. Its CUDA kernels need NVIDIA driver
# 550+ (this PC has 546.12, no admin rights to update); 0.24 still runs CUDA but crashes on Qwen3-VL.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Get-Process -Name "ollama app", "ollama" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 4
$env:OLLAMA_VULKAN = "1"
$env:CUDA_VISIBLE_DEVICES = "-1"          # keep the CUDA backend from loading (it crashes on this driver)
$env:OLLAMA_CONTEXT_LENGTH = "8192"
$env:OLLAMA_KEEP_ALIVE = "60m"
$env:OLLAMA_MAX_LOADED_MODELS = "5"
$env:OLLAMA_NUM_PARALLEL = "1"
$exe = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
$log = Join-Path $base ("results\logs\ollama_vulkan_" + (Get-Date -Format HHmm) + ".log")
Start-Process -FilePath $exe -ArgumentList "serve" -NoNewWindow -RedirectStandardError $log -RedirectStandardOutput ($log + ".out")
for ($i = 0; $i -lt 30; $i++) {
    try { $v = (Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3).Content; "Ollama up: $v (Vulkan), log $log"; exit 0 } catch { Start-Sleep 2 }
}
"Ollama did not come up"; exit 1
