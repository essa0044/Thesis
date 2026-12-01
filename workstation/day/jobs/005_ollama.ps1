# Replaces the slow Ollama step of setup_workstation.ps1: stop it, fetch the installer with curl, install, pull models.
$ErrorActionPreference = "Continue"
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*setup_workstation.ps1*' } | ForEach-Object {
    "stopping the slow setup step (pid " + $_.ProcessId + ")"; Stop-Process -Id $_.ProcessId -Force }
$ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
if (-not (Test-Path $ollama)) {
    $exe = Join-Path $env:TEMP "OllamaSetup_curl.exe"
    "downloading the installer with curl"
    & curl.exe -sS -L -o $exe "https://ollama.com/download/OllamaSetup.exe"
    "installer: " + (Get-Item $exe).Length + " bytes"
    "installing (silent, this user only)"
    Start-Process -FilePath $exe -ArgumentList "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES" -Wait
}
if (-not (Test-Path $ollama)) { "Ollama is still not installed"; exit 1 }
"version: " + (& $ollama --version 2>&1)
function Up { try { Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3 | Out-Null; $true } catch { $false } }
if (-not (Up)) { "starting the server"; Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden; for ($i = 0; $i -lt 30 -and -not (Up); $i++) { Start-Sleep 2 } }
if (-not (Up)) { "server not reachable"; exit 1 }
"server up"
foreach ($m in @("qwen3-vl:2b", "qwen3-vl:4b", "qwen2.5vl:3b", "qwen3-vl:8b", "qwen2.5vl:3b-fp16")) {
    $t0 = Get-Date
    & $ollama pull $m *> $null
    "pulled $m (exit $LASTEXITCODE) in " + [int]((Get-Date) - $t0).TotalSeconds + " s"
}
& $ollama list
