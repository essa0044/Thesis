# Block B, restarted with a wider tuning grid. The first sweep showed that at EvTTC event rates the
# adaptive part of the spiking threshold (beta * recent activity) dominates and theta0 hardly matters:
# an E neuron fires when the net outward share (out - in) / (out + in) exceeds about beta. beta 0.08-0.2
# was too sensitive, so the grid now goes to 0.7 (still TRAIN sequences only, same selection rule).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*060_events.ps1*' -or $_.CommandLine -like '*eval_events.py*' } | ForEach-Object { "stopping pid " + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 2
if (Test-Path "results\events_sweep") { Move-Item "results\events_sweep" "results\events_sweep_narrow_grid"; "kept the first (narrow) sweep as results\events_sweep_narrow_grid" }
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_events.py"
"=== B2 sweep on TRAIN  " + (Get-Date -Format HH:mm:ss)
& $py $E sweep --data data --out results\events_sweep --theta0 6 24 96 --beta 0.12 0.2 0.3 0.4 0.5 0.7 --theta 4 6 8 12 16 2>&1
"=== B1/B3/B4 default settings, all sequences  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_default --save-traces 2>&1
"=== tuned settings, all sequences  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_tuned --tuned results\events_sweep\chosen.json --save-traces 2>&1
"=== B5 tuned + region of interest rows 10-60 % (drops the road)  " + (Get-Date -Format HH:mm:ss)
& $py $E run --data data --out results\events_tuned_roi --tuned results\events_sweep\chosen.json --roi-y 0.1 0.6 --skip-mvsec 2>&1
"=== report  " + (Get-Date -Format HH:mm:ss)
& $py neurodrone\scripts\report_results.py --results results --out results\REPORT.md 2>&1 | Out-Null
"=== done  " + (Get-Date -Format HH:mm:ss)
