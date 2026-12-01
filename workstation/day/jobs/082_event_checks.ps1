# Open checks from 29 Oct (no new hardware):
#  1. spiking detector at more beta values (theta0 96 throughout), with traces
#  2. beta chosen by leave-one-sequence-out cross-validation (rule fixed in select_beta_cv.py)
#  3. what the ego car is doing when the alarms go off (EvTTC's own GNSS/INS and IMU)
#  4. lower event rate, closer to a 640x480 sensor (one event per binned pixel and polarity per window)
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
$out = "results\events_beta_curve2"
New-Item -ItemType Directory -Force $out | Out-Null
foreach ($b in @("0.12", "0.14", "0.18", "0.2", "0.22", "0.4")) {
    $d = Join-Path $out "b$b"
    $f = Join-Path $out "settings_b$b.json"
    Set-Content -Path $f -Value ('{"spiking": {"sp_theta0": 96.0, "sp_beta": ' + $b + '}}') -Encoding ascii
    "=== beta $b  " + (Get-Date -Format HH:mm:ss)
    & $py "$S\eval_events.py" run --data data --out $d --impl spiking --tuned $f --tag "curve_b$b" --save-traces 2>&1 | Select-String -Pattern "spiking|EvTTC|MVSEC|Error|Traceback"
}
"=== cross-validated beta  " + (Get-Date -Format HH:mm:ss)
& $py "$S\select_beta_cv.py" --runs "results\events_beta_curve\curve_b*.json" "results\events_beta_curve2\b*\curve_b*.json" --out results\events_cv 2>&1
"=== alarm onsets vs ego motion  " + (Get-Date -Format HH:mm:ss)
& $py "$S\analyse_onsets.py" --data data --traces $out --out results\onsets 2>&1
& $py "$S\analyse_onsets.py" --data data --traces results\events_default --impl hybrid --out results\onsets_hybrid_default 2>&1
foreach ($dd in @("1000", "5000")) {
    "=== lower event rate: one event per binned pixel and polarity per $dd us (beta 0.2; hybrid theta 4)  " + (Get-Date -Format HH:mm:ss)
    $f = "results\events_dedup_settings.json"
    Set-Content -Path $f -Value '{"spiking": {"sp_theta0": 96.0, "sp_beta": 0.2}, "hybrid": {"hy_theta": 4.0}}' -Encoding ascii
    & $py "$S\eval_events.py" run --data data --out "results\events_dedup_$dd" --tuned $f --dedup-us $dd --skip-mvsec --tag run 2>&1 | Select-String -Pattern "spiking|hybrid|EvTTC|Error|Traceback"
}
"=== report  " + (Get-Date -Format HH:mm:ss)
& $py "$S\report_results.py" --results results --out results\REPORT.md 2>&1 | Out-Null
"=== done  " + (Get-Date -Format HH:mm:ss)
