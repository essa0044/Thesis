# The classical (non-spiking) baseline on the same recordings: event-based normal flow from the
# surface of active events + a global expansion fit (Benosman et al. 2014; Clady et al. 2014).
# Its one alarm setting (TTC threshold) is chosen by the same leave-one-sequence-out rule as the
# spiking detector's beta. Waits for job 082 so the CPU timings are not shared with it.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
for ($i = 0; $i -lt 720 -and -not (Test-Path "day\jobs\082_event_checks.done"); $i++) { Start-Sleep 10 }
"=== tests  " + (Get-Date -Format HH:mm:ss)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_ttc_classical.py tests\test_eval_events.py 2>&1 | Select-Object -Last 2; Pop-Location
"=== classical baseline, all sequences, TTC thresholds 0.5-8 s from one run  " + (Get-Date -Format HH:mm:ss)
& $py "$S\eval_events.py" run --data data --out results\events_classical --impl classical --save-traces --tau-grid 0.5 1 1.5 2 2.5 3 4 5 6 8 2>&1 | Select-String -Pattern "EvTTC|MVSEC|Error|Traceback|cl_tau_alarm_s.: 3.0"
"=== cross-validated TTC threshold  " + (Get-Date -Format HH:mm:ss)
& $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "results\events_classical\run.json" --out results\events_cv_classical 2>&1
"=== report  " + (Get-Date -Format HH:mm:ss)
& $py "$S\report_results.py" --results results --out results\REPORT.md 2>&1 | Out-Null
"=== done  " + (Get-Date -Format HH:mm:ss)
