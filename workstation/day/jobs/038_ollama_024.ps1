# The PC's NVIDIA driver (546.12) is too old for Ollama >= 0.30: its CUDA kernels are compressed and need
# driver 550+ ("CUDA error: device kernel image is invalid", ollama/ollama#16449). Updating the driver needs
# admin rights, so run Ollama 0.24.0 (the last release before compressed kernels) from a portable zip.
# Nothing is uninstalled; the downloaded models are shared.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$ver = "0.24.0"
$dir = Join-Path $base "tools\ollama-$ver"
if (-not (Test-Path (Join-Path $dir "ollama.exe"))) {
    $zip = Join-Path $env:TEMP "ollama-$ver-windows-amd64.zip"
    "downloading Ollama $ver (portable zip) " + (Get-Date -Format HH:mm:ss)
    & curl.exe -sS -L --retry 3 -o $zip "https://github.com/ollama/ollama/releases/download/v$ver/ollama-windows-amd64.zip"
    "zip: " + (Get-Item $zip).Length + " bytes"
    New-Item -ItemType Directory -Force $dir | Out-Null
    & tar.exe -xf $zip -C $dir
    "unpacked " + (Get-Date -Format HH:mm:ss)
}
if (-not (Test-Path (Join-Path $dir "ollama.exe"))) { "ollama.exe not found after unpacking"; Get-ChildItem $dir; exit 1 }
"stopping the installed Ollama 0.40 (server and tray app)"
Get-Process -Name "ollama app", "ollama" -ErrorAction SilentlyContinue | ForEach-Object { "  stop " + $_.Name + " " + $_.Id; Stop-Process -Id $_.Id -Force }
Start-Sleep 4
$env:OLLAMA_CONTEXT_LENGTH = "8192"      # image (~1000 tokens) + prompt fit easily; fixed for reproducibility
$env:OLLAMA_KEEP_ALIVE = "60m"
$env:OLLAMA_MAX_LOADED_MODELS = "5"      # all five benchmark models stay on the 48 GB GPU
$env:OLLAMA_NUM_PARALLEL = "1"
$slog = Join-Path $base "results\logs\ollama_$ver.log"
Start-Process -FilePath (Join-Path $dir "ollama.exe") -ArgumentList "serve" -NoNewWindow -RedirectStandardError $slog -RedirectStandardOutput ($slog + ".out")
function Up { try { (Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3).Content } catch { $null } }
for ($i = 0; $i -lt 30 -and -not (Up); $i++) { Start-Sleep 2 }
"server: " + (Up)
"=== request test"
& ".venv\Scripts\python.exe" day\jobs\diag_ollama.py qwen3-vl:2b-instruct qwen2.5vl:3b 2>&1
"---- server log tail"
Get-Content $slog -Tail 25
