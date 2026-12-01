# NeuroDrone - workstation setup (no admin rights needed). Safe to run again: finished steps are skipped.
#  1. Python environment in ..\.venv with the packages the tests need
#  2. starts the dataset downloads in their own window (get_datasets.py)
#  3. installs Ollama for this user (if missing) and pulls the five VLMs
$ErrorActionPreference = "Continue"
$day  = Split-Path -Parent $MyInvocation.MyCommand.Path
$base = Split-Path -Parent $day
$logs = Join-Path $base "results\logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$log = Join-Path $logs "setup.log"
function Log([string]$m) { $line = (Get-Date -Format "HH:mm:ss") + " " + $m; Write-Host $line; Add-Content -Path $log -Value $line -Encoding utf8 }
function Status([string]$k, [string]$v) { Add-Content -Path (Join-Path $logs "setup_status.txt") -Value ((Get-Date -Format "HH:mm:ss") + " " + $k + " = " + $v) -Encoding utf8 }
Log "=== setup started in $base"

# ---------------------------------------------------------------- 1. Python
$venv = Join-Path $base ".venv"
$py = Join-Path $venv "Scripts\python.exe"
$pkgs = @("numpy", "pillow", "pyyaml", "pytest", "h5py", "hdf5plugin", "pandas", "pyarrow", "huggingface_hub", "gdown", "tqdm", "requests")
function Make-Venv([string[]]$launcher) {
    if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }
    Log ("creating venv with: " + ($launcher -join " "))
    & $launcher[0] $launcher[1..($launcher.Length-1)] -m venv $venv 2>&1 | ForEach-Object { Log ("  " + $_) }
    if (-not (Test-Path $py)) { return $false }
    & $py -m pip install --upgrade pip 2>&1 | Select-Object -Last 2 | ForEach-Object { Log ("  " + $_) }
    & $py -m pip install @pkgs 2>&1 | ForEach-Object { Add-Content -Path $log -Value ("  pip: " + $_) -Encoding utf8 }
    & $py -c "import numpy, PIL, yaml, h5py, hdf5plugin, pandas, pyarrow, huggingface_hub, gdown; print('imports ok, python', __import__('sys').version)" 2>&1 | ForEach-Object { Log ("  " + $_) }
    return ($LASTEXITCODE -eq 0)
}
$ok = $false
if (Test-Path $py) {
    & $py -c "import numpy, PIL, yaml, h5py, hdf5plugin, pandas, pyarrow, huggingface_hub, gdown" 2>$null
    if ($LASTEXITCODE -eq 0) { $ok = $true; Log "venv already complete" }
}
if (-not $ok) { $ok = Make-Venv @("py", "-3.14") }
if (-not $ok) {
    Log "Python 3.14 did not work for all packages; installing Python 3.12 for this user (py install 3.12)"
    & py install 3.12 2>&1 | ForEach-Object { Log ("  " + $_) }
    $ok = Make-Venv @("py", "-V:3.12")
}
if (-not $ok) { Status "python" "FAILED (see setup.log)"; Log "Python environment FAILED"; }
else { Status "python" "ok"; Log "Python environment ok" }

# ---------------------------------------------------------------- 2. downloads, in their own window
if ($ok) {
    $dl = Join-Path $day "get_datasets.bat"
    Log "starting dataset downloads in a new window: $dl"
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"$dl`"" -WorkingDirectory $day
    Status "downloads" "started"
}

# ---------------------------------------------------------------- 3. Ollama + models
$ollamaDir = Join-Path $env:LOCALAPPDATA "Programs\Ollama"
$ollama = Join-Path $ollamaDir "ollama.exe"
if (-not (Test-Path $ollama)) {
    $setupExe = Join-Path $env:TEMP "OllamaSetup.exe"
    Log "downloading Ollama installer"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    try { Invoke-WebRequest -Uri "https://ollama.com/download/OllamaSetup.exe" -OutFile $setupExe -UseBasicParsing } catch { Log ("download failed: " + $_) }
    if (Test-Path $setupExe) {
        Log "installing Ollama for this user (silent)"
        Start-Process -FilePath $setupExe -ArgumentList "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES" -Wait
    }
}
if (Test-Path $ollama) { Status "ollama-install" "ok"; Log ("Ollama: " + (& $ollama --version 2>&1)) } else { Status "ollama-install" "FAILED"; Log "Ollama not installed"; exit 1 }

function Server-Up { try { Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3 | Out-Null; return $true } catch { return $false } }
if (-not (Server-Up)) {
    Log "starting Ollama server"
    Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Server-Up); $i++) { Start-Sleep -Seconds 2 }
}
if (Server-Up) { Status "ollama-server" "ok" } else { Status "ollama-server" "FAILED"; Log "Ollama server not reachable"; exit 1 }

foreach ($m in @("qwen3-vl:2b", "qwen3-vl:4b", "qwen2.5vl:3b", "qwen3-vl:8b", "qwen2.5vl:3b-fp16")) {
    Log "pulling $m"
    & $ollama pull $m 2>&1 | Select-Object -Last 1 | ForEach-Object { Log ("  " + $_) }
    if ($LASTEXITCODE -eq 0) { Status ("model " + $m) "ok" } else { Status ("model " + $m) "FAILED" }
}
& $ollama list 2>&1 | ForEach-Object { Log ("  " + $_) }
Log "=== setup finished"
Status "setup" "finished"
