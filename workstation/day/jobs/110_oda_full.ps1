# Job 110 (Wed 4 Nov): ODA, second full round (results\oda2). Job 109's first numbers: the spiking detector's best
# setting sat on the edge of its grid (theta0 24, beta 0.08: the most sensitive tried), so the grid is extended
# to theta0 6 / 12 and beta 0.04, and the one-distance designs (2 px or 4 px only, as on EvTTC) are added.
# A second false-alarm measure is recorded: the share of clear flight time with the alarm on (not inflated
# by an alarm that flickers). Classical and hybrid are re-run for that measure. Then 5-fold CV as before.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$O = "neurodrone\scripts\eval_oda.py"
$R = "results\oda2"
$W = "14"
New-Item -ItemType Directory -Force "$R\spiking", "$R\spiking_delta", "$R\classical", "$R\hybrid" | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_oda.py 2>&1 | Select-Object -Last 1; Pop-Location

$g = @()
foreach ($th in 6, 12, 24, 48, 96, 192) { foreach ($b in 0.04, 0.08, 0.12, 0.16, 0.24, 0.32, 0.45) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
$g = @()
foreach ($d in 2, 4) { foreach ($th in 6, 12, 24) { foreach ($b in 0.04, 0.08, 0.16) { $g += '{"sn_deltas_px": [' + $d + '], "sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } } }
Set-Content -Path "$R\grid_spiking_delta.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_hybrid.json" -Value '[{"hy_theta": 1}, {"hy_theta": 1.5}, {"hy_theta": 2}, {"hy_theta": 3}, {"hy_theta": 4}, {"hy_theta": 6}, {"hy_theta": 8}]' -Encoding ascii
$pat = "trials x|done in|skipped|Error|Traceback"

"=== spiking, 42 settings  " + (T)
& $py $O run --oda data\oda --out "$R\spiking" --impl spiking --grid "$R\grid_spiking.json" --workers $W 2>&1 | Select-String -Pattern $pat
"=== spiking, one distance only, 18 settings  " + (T)
& $py $O run --oda data\oda --out "$R\spiking_delta" --impl spiking --grid "$R\grid_spiking_delta.json" --workers $W 2>&1 | Select-String -Pattern $pat
"=== classical, 10 thresholds  " + (T)
& $py $O run --oda data\oda --out "$R\classical" --impl classical --tau-grid 0.5 0.75 1 1.5 2 3 4 5 6 8 --workers $W 2>&1 | Select-String -Pattern $pat
"=== hybrid, 7 thresholds  " + (T)
& $py $O run --oda data\oda --out "$R\hybrid" --impl hybrid --grid "$R\grid_hybrid.json" --workers $W 2>&1 | Select-String -Pattern $pat

"=== cross-validated settings (rule: hit rate >= 0.85 on the training folds, then fewest false alarms)  " + (T)
& $py $O cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta --out "$R\cv_spiking" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\spiking_delta\run.json" --impl spiking --param sn_deltas_px sp_theta0 sp_beta --out "$R\cv_spiking_delta" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s --less-sensitive lower --out "$R\cv_classical" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta --out "$R\cv_hybrid" 2>&1 | Select-Object -Last 2
"=== same, at a hit-rate target of 0.70 (an operating point every detector can reach)  " + (T)
& $py $O cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta --min-hit 0.70 --out "$R\cv70_spiking" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\spiking_delta\run.json" --impl spiking --param sn_deltas_px sp_theta0 sp_beta --min-hit 0.70 --out "$R\cv70_spiking_delta" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s --less-sensitive lower --min-hit 0.70 --out "$R\cv70_classical" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta --min-hit 0.70 --out "$R\cv70_hybrid" 2>&1 | Select-Object -Last 2
"=== job 110 finished  " + (T)
