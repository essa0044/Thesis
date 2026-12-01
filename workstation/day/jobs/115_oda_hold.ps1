# Job 115 (Wed 4 Nov, night): ODA (labels with walls + mm fix, as results\oda3), the same settings re-scored with
# two cheap post-processing steps (results\oda4): alarm hold time 0/100/250/500 ms (does the SNN flicker go
# away?) and a gyro gate (alarm ignored while the smoothed turn rate is above 0.3 / 0.6 rad/s: simplest use of the IMU).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$O = "neurodrone\scripts\eval_oda.py"
$R = "results\oda4"
$S3 = "results\oda3"
$W = "16"
New-Item -ItemType Directory -Force "$R\spiking", "$R\spiking_delta", "$R\classical", "$R\hybrid" | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_oda.py 2>&1 | Select-Object -Last 1; Pop-Location
$A = "$S3\arena.json"
$post = @("--hold-ms", "0", "100", "250", "500", "--gyro-gate", "0", "0.3", "0.6")
$pat = "trials x|done in|Error|Traceback"
"=== spiking  " + (T)
& $py $O run --oda data\oda --out "$R\spiking" --impl spiking --grid "$S3\grid_spiking.json" --arena $A --workers $W $post 2>&1 | Select-String -Pattern $pat
"=== spiking, one distance  " + (T)
& $py $O run --oda data\oda --out "$R\spiking_delta" --impl spiking --grid "$S3\grid_spiking_delta.json" --arena $A --workers $W $post 2>&1 | Select-String -Pattern $pat
"=== classical  " + (T)
& $py $O run --oda data\oda --out "$R\classical" --impl classical --tau-grid 0.5 0.75 1 1.5 2 3 4 5 6 8 --arena $A --workers $W $post 2>&1 | Select-String -Pattern $pat
"=== hybrid  " + (T)
& $py $O run --oda data\oda --out "$R\hybrid" --impl hybrid --grid "$S3\grid_hybrid.json" --arena $A --workers $W $post 2>&1 | Select-String -Pattern $pat
"=== CV (hold time and gate chosen with the detector setting), 85 % and 70 % targets  " + (T)
foreach ($t in "0.85", "0.70") {
    & $py $O cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta hold_ms gyro_gate --min-hit $t --out "$R\cv$t`_spiking" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\spiking_delta\run.json" --impl spiking --param sn_deltas_px sp_theta0 sp_beta hold_ms gyro_gate --min-hit $t --out "$R\cv$t`_spiking_delta" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s hold_ms gyro_gate --less-sensitive lower --min-hit $t --out "$R\cv$t`_classical" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta hold_ms gyro_gate --min-hit $t --out "$R\cv$t`_hybrid" 2>&1 | Select-Object -Last 1
}
"=== job 115 finished  " + (T)
