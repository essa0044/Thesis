# Job 100 (Wed 4 Nov): the TU Delft ODA dataset (Dupeyroux et al. 2021): 1,369 indoor drone flights
# towards poles, DVS 240x180 + IMU + OptiTrack. Results under results\oda\.
#  1. pip install rosbags (reads the ROS bags; the dataset's CSV files have per-sensor clocks)
#  2. download the one ~98 GB zip from 4TU (resumes after errors, retries for 30 h, md5 checked),
#     unpack only the bags + trial_overview.csv into data\oda
#  3. all three detectors on every trial: spiking 4 theta0 x 6 beta, classical 8 TTC thresholds,
#     hybrid 5 thresholds; then 5-fold cross-validated choice of the setting (fixed seed)
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
$O = "$S\eval_oda.py"
$R = "results\oda"
$W = "14"
New-Item -ItemType Directory -Force $R | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }

"=== 1. rosbags  " + (T)
& $py -m pip install --disable-pip-version-check -q rosbags 2>&1 | Select-Object -Last 3
& $py -c "import rosbags.rosbag1; print('rosbags import ok')"

"=== 2. download + unpack  " + (T)
& $py "$S\get_oda.py" --out data\oda --deadline-h 30
if ($LASTEXITCODE -ne 0) { "--- ODA download/unpack did not finish (see above): stopping  " + (T); exit 1 }

"=== tests  " + (T)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_oda.py tests\test_get_oda.py 2>&1 | Select-Object -Last 2; Pop-Location

"=== smoke run, 20 trials  " + (T)
& $py $O run --oda data\oda --out "$R\smoke" --impl spiking classical --tau-grid 2 4 --limit 20 --workers 8 2>&1 | Select-Object -Last 8

"=== 3a. spiking, 24 settings, every trial  " + (T)
$g = @()
foreach ($th in 24, 48, 96, 192) { foreach ($b in 0.08, 0.12, 0.16, 0.24, 0.32, 0.45) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
New-Item -ItemType Directory -Force "$R\spiking" | Out-Null
Set-Content -Path "$R\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
& $py $O run --oda data\oda --out "$R\spiking" --impl spiking --grid "$R\grid_spiking.json" --workers $W 2>&1 | Select-String -Pattern "trials|done in|skipped|Error|Traceback"

"=== 3b. classical, 8 thresholds  " + (T)
& $py $O run --oda data\oda --out "$R\classical" --impl classical --tau-grid 1 1.5 2 3 4 5 6 8 --workers $W 2>&1 | Select-String -Pattern "trials|done in|skipped|Error|Traceback"

"=== 3c. hybrid, 5 thresholds  " + (T)
New-Item -ItemType Directory -Force "$R\hybrid" | Out-Null
Set-Content -Path "$R\grid_hybrid.json" -Value '[{"hy_theta": 2}, {"hy_theta": 3}, {"hy_theta": 4}, {"hy_theta": 6}, {"hy_theta": 8}]' -Encoding ascii
& $py $O run --oda data\oda --out "$R\hybrid" --impl hybrid --grid "$R\grid_hybrid.json" --workers $W 2>&1 | Select-String -Pattern "trials|done in|skipped|Error|Traceback"

"=== 3d. cross-validated settings  " + (T)
& $py $O cv --runs "$R\spiking\run.json" --impl spiking --param sp_theta0 sp_beta --out "$R\cv_spiking" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\classical\run.json" --impl classical --param cl_tau_alarm_s --less-sensitive lower --out "$R\cv_classical" 2>&1 | Select-Object -Last 2
& $py $O cv --runs "$R\hybrid\run.json" --impl hybrid --param hy_theta --out "$R\cv_hybrid" 2>&1 | Select-Object -Last 2
foreach ($impl in "spiking", "classical", "hybrid") {
    "--- $impl, every setting (all trials):"
    Get-Content "$R\$impl\summary.json" -ErrorAction SilentlyContinue | Select-Object -First 400 | Out-Host
}
"=== ODA job finished  " + (T)
