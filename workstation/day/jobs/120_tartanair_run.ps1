# Job 120 (Wed 4 Nov, night): first TartanAir V2 run (AbandonedFactory, 9 easy trajectories, ~14 min of flight).
# Simulated event camera 640x640 binned to 320x320 (scale 2), repeated events per binned pixel within 1 ms merged.
# Labels from TRUE depth (every surface counts): a frame is a threat when >= 50 px will pass within 0.5 m of the
# camera within 2 s, clear when nothing on course within 4 s. Spiking 3 theta0 x 3 beta, classical 10 thresholds,
# hybrid 3 thresholds, each also with a 250 ms alarm hold. CV over trajectories (3 folds). Results: results\tartanair\
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair"
$root = "data\tartanair2"
New-Item -ItemType Directory -Force "$R\spiking", "$R\classical", "$R\hybrid" | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
& $py -m pip install --disable-pip-version-check -q hdf5plugin 2>&1 | Select-Object -Last 1
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_tartanair.py 2>&1 | Select-Object -Last 1; Pop-Location
"=== unpack the event files  " + (T)
& $py $E unpack --root $root --env AbandonedFactory 2>&1 | Select-Object -Last 12
"=== labels  " + (T)
& $py $E labels --root $root --env AbandonedFactory --out $R 2>&1
"=== timing: 20 s of P-first trajectory, spiking + classical, one process  " + (T)
Set-Content -Path "$R\grid_timing.json" -Value '[{"sp_theta0": 96, "sp_beta": 0.16}]' -Encoding ascii
& $py $E run --root $root --env AbandonedFactory --out "$R\_timing" --impl spiking classical --grid "$R\grid_timing.json" --tau-grid 3 --max-s 20 --scale 2 --dedup-us 1000 --workers 1 2>&1 | Select-String -Pattern "detectors|done in|Error|Traceback" | Select-Object -First 3
$g = @(); foreach ($th in 24, 96, 384) { foreach ($b in 0.08, 0.16, 0.32) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_hybrid.json" -Value '[{"hy_theta": 2}, {"hy_theta": 4}, {"hy_theta": 8}]' -Encoding ascii
$common = @("--root", $root, "--env", "AbandonedFactory", "--scale", "2", "--dedup-us", "1000", "--hold-ms", "0", "250", "--workers", "24")
$pat = "trajectories x|detectors|done in|Error|Traceback"
"=== spiking, 9 settings  " + (T)
& $py $E run --out "$R\spiking" --impl spiking --grid "$R\grid_spiking.json" --chunk 3 $common 2>&1 | Select-String -Pattern $pat
"=== classical  " + (T)
& $py $E run --out "$R\classical" --impl classical --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 --chunk 1 $common 2>&1 | Select-String -Pattern $pat
"=== hybrid  " + (T)
& $py $E run --out "$R\hybrid" --impl hybrid --grid "$R\grid_hybrid.json" --chunk 1 $common 2>&1 | Select-String -Pattern $pat
"=== CV over trajectories, 85 % and 70 % targets  " + (T)
foreach ($t in "0.85", "0.70") {
    & $py $E cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta hold_ms --folds 3 --min-hit $t --out "$R\cv$t`_spiking" 2>&1 | Select-Object -Last 1
    & $py $E cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s hold_ms --less-sensitive lower --folds 3 --min-hit $t --out "$R\cv$t`_classical" 2>&1 | Select-Object -Last 1
    & $py $E cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta hold_ms --folds 3 --min-hit $t --out "$R\cv$t`_hybrid" 2>&1 | Select-Object -Last 1
}
"=== job 120 finished  " + (T)
