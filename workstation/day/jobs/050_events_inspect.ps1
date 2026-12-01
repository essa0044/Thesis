# Block B, step 1: once the first EvTTC event file is complete, print the file layouts and do a short
# timing run (3 s of each available recording) to check loading, time alignment and CPU cost.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$first = Join-Path $base "data\evttc\CCRs-1-low-100%\CCRs-1-low-100%.hdf5"
for ($i = 0; $i -lt 720 -and -not (Test-Path -LiteralPath $first); $i++) { Start-Sleep 10 }
if (-not (Test-Path -LiteralPath $first)) { "first EvTTC file never arrived"; exit 1 }
"=== inspect  " + (Get-Date -Format HH:mm:ss)
& $py neurodrone\scripts\eval_events.py inspect --data data --out results\events 2>&1
"=== timing run, 300 packets (3 s) per recording  " + (Get-Date -Format HH:mm:ss)
& $py neurodrone\scripts\eval_events.py run --data data --out results\events_check --max-packets 300 2>&1
"=== done  " + (Get-Date -Format HH:mm:ss)
