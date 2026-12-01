# Block B: looming detectors on EvTTC (+ MVSEC flights). Tuning on the two TRAIN sequences only, with the
# selection rule fixed in eval_events.choose(); then default and tuned settings on everything.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_events.py"
"waiting for the downloads to finish (max 40 min)  " + (Get-Date -Format HH:mm:ss)
for ($i = 0; $i -lt 240 -and -not (Test-Path "day\jobs\007_downloads.done"); $i++) { Start-Sleep 10 }
"=== B2 sweep on TRAIN  " + (Get-Date -Format HH:mm:ss)
& $py $E sweep --data data --out results\events_sweep 2>&1
"=== B1/B3/B4 default settings, all sequences  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_default --save-traces 2>&1
"=== tuned settings, all sequences  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_tuned --tuned results\events_sweep\chosen.json --save-traces 2>&1
"=== B5 tuned + region of interest rows 10-60 % (drops the road)  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_tuned_roi --tuned results\events_sweep\chosen.json --roi-y 0.1 0.6 --skip-mvsec 2>&1
"=== report  " + (Get-Date -Format HH:mm:ss)
& $py neurodrone\scripts\report_results.py --results results --out results\REPORT.md 2>&1 | Out-Null
"=== done  " + (Get-Date -Format HH:mm:ss)
