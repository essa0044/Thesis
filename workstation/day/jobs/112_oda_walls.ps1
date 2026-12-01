# Job 112 (Wed 4 Nov, night): ODA with the arena walls/nets in the labels (results\oda3). Until now only the poles
# counted as obstacles, so flying at the net counted as "clear" and an alarm then as false. The arena rectangle
# is estimated from where all trials flew (+0.5 m); heading for it within 3 s is its own state (not clear, not
# a pole threat). Re-run of the settings that matter (the ones CV picked in results\oda2 and their neighbours).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$O = "neurodrone\scripts\eval_oda.py"
$R = "results\oda3"
$W = "16"
New-Item -ItemType Directory -Force "$R\spiking", "$R\spiking_delta", "$R\classical", "$R\hybrid" | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_oda.py 2>&1 | Select-Object -Last 1; Pop-Location
"=== arena bounds  " + (T)
& $py $O bounds --oda data\oda --out $R --workers $W 2>&1 | Select-Object -Last 2
$A = "$R\arena.json"
$g = @(); foreach ($th in 6, 12, 24) { foreach ($b in 0.04, 0.08, 0.16) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_spiking_delta.json" -Value '[{"sn_deltas_px": [2], "sp_theta0": 6, "sp_beta": 0.04}, {"sn_deltas_px": [2], "sp_theta0": 12, "sp_beta": 0.08}, {"sn_deltas_px": [4], "sp_theta0": 6, "sp_beta": 0.04}, {"sn_deltas_px": [4], "sp_theta0": 12, "sp_beta": 0.08}]' -Encoding ascii
Set-Content -Path "$R\grid_hybrid.json" -Value '[{"hy_theta": 1.5}, {"hy_theta": 2}, {"hy_theta": 4}, {"hy_theta": 8}]' -Encoding ascii
$pat = "trials x|done in|skipped|Error|Traceback"
"=== spiking  " + (T)
& $py $O run --oda data\oda --out "$R\spiking" --impl spiking --grid "$R\grid_spiking.json" --arena $A --workers $W 2>&1 | Select-String -Pattern $pat
"=== spiking, one distance  " + (T)
& $py $O run --oda data\oda --out "$R\spiking_delta" --impl spiking --grid "$R\grid_spiking_delta.json" --arena $A --workers $W 2>&1 | Select-String -Pattern $pat
"=== classical  " + (T)
& $py $O run --oda data\oda --out "$R\classical" --impl classical --tau-grid 0.5 0.75 1 1.5 2 3 4 5 6 8 --arena $A --workers $W 2>&1 | Select-String -Pattern $pat
"=== hybrid  " + (T)
& $py $O run --oda data\oda --out "$R\hybrid" --impl hybrid --grid "$R\grid_hybrid.json" --arena $A --workers $W 2>&1 | Select-String -Pattern $pat
"=== CV, 85 % and 70 % targets  " + (T)
foreach ($t in "0.85", "0.70") {
    & $py $O cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta --min-hit $t --out "$R\cv$t`_spiking" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\spiking_delta\run.json" --impl spiking --param sn_deltas_px sp_theta0 sp_beta --min-hit $t --out "$R\cv$t`_spiking_delta" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s --less-sensitive lower --min-hit $t --out "$R\cv$t`_classical" 2>&1 | Select-Object -Last 1
    & $py $O cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta --min-hit $t --out "$R\cv$t`_hybrid" 2>&1 | Select-Object -Last 1
}
"=== job 112 finished  " + (T)
