# Classical baseline, second version. Version 1 (results\events_classical_v1, kept) used a 500 ms
# time-surface window: in textured real scenes neighbours the edge has not reached yet still hold
# EARLIER edges' timestamps, which flipped the flow and gave negative expansion during approaches.
# Version 2 uses a 100 ms window, chosen on short slices of the two TRAINING sequences only
# (results\slices): its estimate is always expansion there and roughly tracks the ground truth.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
if (Test-Path "results\events_classical") { Move-Item "results\events_classical" "results\events_classical_v1"; Move-Item "results\events_cv_classical" "results\events_cv_classical_v1" -ErrorAction SilentlyContinue }
"=== tests  " + (Get-Date -Format HH:mm:ss)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_ttc_classical.py tests\test_eval_events.py 2>&1 | Select-Object -Last 2; Pop-Location
"=== classical baseline v2, all sequences, TTC thresholds 1-12 s from one run  " + (Get-Date -Format HH:mm:ss)
& $py "$S\eval_events.py" run --data data --out results\events_classical --impl classical --save-traces --tau-grid 1 2 3 4 5 6 7 8 10 12 2>&1 | Select-String -Pattern "EvTTC|MVSEC|Error|Traceback|cl_tau_alarm_s.: 6.0"
"=== cross-validated TTC threshold  " + (Get-Date -Format HH:mm:ss)
& $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "results\events_classical\run.json" --out results\events_cv_classical 2>&1
"=== report  " + (Get-Date -Format HH:mm:ss)
& $py "$S\report_results.py" --results results --out results\REPORT.md 2>&1 | Out-Null
"=== done  " + (Get-Date -Format HH:mm:ss)
