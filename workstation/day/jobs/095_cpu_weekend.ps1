# Job 095 replaces 093: same, but keeps retrying the downloads until Monday morning (Drive's per-file quota).
# Weekend CPU queue. Results under results\events32\.
#  1. download the 20 EvTTC recordings not used so far (job 093 replaces 092: longer retry window) (all 32: 18 car approaches, 9 pedestrian
#     dummies, 5 near misses), retrying through Google Drive's quota limits
#  2. all three detectors on all 32 + the 4 MVSEC flights: spiking at 10 beta values (theta0 96),
#     classical at 10 TTC thresholds, hybrid at theta 4; traces saved
#  3. leave-one-sequence-out choice of the setting, rule A (car approaches only, fixed 29 Oct) and
#     rule B (cars and pedestrians, fixed 30 Oct before these runs); onset analysis vs ego motion
#  4. lower event rate (1 ms / 5 ms merge) and a finer resolution (2x binning, 640x360) for both
#  5. when the GPU queue (090) has finished: a clean CPU-timing run, one process, nothing else running
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
$E = "$S\eval_events.py"
$R = "results\events32"
$W = "8"     # recordings processed in parallel (of 32 threads; the GPU job needs little CPU)
New-Item -ItemType Directory -Force $R | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
function Settings($path, $json) { Set-Content -Path $path -Value $json -Encoding ascii }

"=== 1. downloads  " + (T)
# Google Drive answered "quota exceeded" for every file on Fri 15:18 (after ~88 GB from this PC on 29 Oct).
# Its download quota resets within about a day: retry every 45 min for up to 44 h, then go on with
# whatever has arrived (the runs below use every downloaded recording).
$deadline = (Get-Date).AddHours(46)   # job 095 (Sat 10:05): retry until Mon ~08:00
$i = 0
while ($true) {
    $i++
    & $py "$S\get_datasets.py" --root data --only evttc-all evttc-gt --workers 3 2>&1 | Select-String -Pattern "FINISHED|SKIP|^\S+ done|not ok"
    if ($LASTEXITCODE -eq 0) { "--- all downloaded  " + (T); break }
    if ((Get-Date) -gt $deadline) { "--- 46 h passed: going on with what has been downloaded  " + (T); break }
    "--- downloads incomplete (attempt $i), next try in 45 min  " + (T)
    Start-Sleep 2700
}
& $py -c "import os; d='data/evttc'; s=[n for n in sorted(os.listdir(d)) if os.path.exists(os.path.join(d,n,n+'.hdf5'))]; print(len(s), 'EvTTC recordings with events:', s)"

"=== ground truth of every sequence  " + (T)
& $py $E inspect --data data --out "$R\inspect" --gt-only 2>&1 | Select-String -Pattern "->"

"=== tests  " + (T)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_eval_events.py tests\test_ttc_classical.py 2>&1 | Select-Object -Last 2; Pop-Location

"=== 2a. spiking detector, 10 beta values, all sequences  " + (T)
foreach ($b in "0.12", "0.14", "0.16", "0.18", "0.2", "0.22", "0.25", "0.3", "0.35", "0.4") {
    $d = "$R\spiking\b$b"; New-Item -ItemType Directory -Force $d | Out-Null
    Settings "$d\settings.json" ('{"spiking": {"sp_theta0": 96.0, "sp_beta": ' + $b + '}}')
    "--- beta $b  " + (T)
    & $py $E run --data data --seqs all --workers $W --out $d --impl spiking --tuned "$d\settings.json" --tag "curve_b$b" --save-traces 2>&1 | Select-String -Pattern "Error|Traceback"
}
"=== 2b. classical baseline, TTC thresholds 1-12 s  " + (T)
& $py $E run --data data --seqs all --workers $W --out "$R\classical" --impl classical --save-traces --tau-grid 1 2 3 4 5 6 7 8 10 12 2>&1 | Select-String -Pattern "Error|Traceback"
"=== 2c. hybrid baseline, theta 4  " + (T)
Settings "$R\hybrid_settings.json" '{"hybrid": {"hy_theta": 4.0}}'
& $py $E run --data data --seqs all --workers $W --out "$R\hybrid" --impl hybrid --tuned "$R\hybrid_settings.json" --save-traces 2>&1 | Select-String -Pattern "Error|Traceback"

"=== 3. cross-validated settings  " + (T)
$sp = "$R\spiking\b*\curve_b*.json"
& $py "$S\select_beta_cv.py" --runs $sp --out "$R\cv_spiking_A" 2>&1 | Select-Object -Last 1
& $py "$S\select_beta_cv.py" --runs $sp --out "$R\cv_spiking_B" --hit-categories "collision course" "pedestrian dummy" 2>&1 | Select-Object -Last 1
& $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "$R\classical\run.json" --out "$R\cv_classical_A" 2>&1 | Select-Object -Last 1
& $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "$R\classical\run.json" --out "$R\cv_classical_B" --hit-categories "collision course" "pedestrian dummy" 2>&1 | Select-Object -Last 1
"=== onsets vs ego motion  " + (T)
& $py "$S\analyse_onsets.py" --data data --traces "$R\spiking" --out "$R\onsets_spiking" 2>&1 | Select-String -Pattern "=="
& $py "$S\analyse_onsets.py" --data data --traces "$R\hybrid" --impl hybrid --out "$R\onsets_hybrid" 2>&1 | Select-String -Pattern "=="

"=== 4a. lower event rate  " + (T)
Settings "$R\dedup_settings.json" '{"spiking": {"sp_theta0": 96.0, "sp_beta": 0.2}, "hybrid": {"hy_theta": 4.0}}'
foreach ($dd in "1000", "5000") {
    "--- one event per binned pixel and polarity per $dd us  " + (T)
    & $py $E run --data data --seqs all --workers $W --out "$R\dedup_$dd" --impl spiking classical hybrid --tuned "$R\dedup_settings.json" --tau-grid 1 2 3 4 5 6 7 8 10 12 --dedup-us $dd --skip-mvsec 2>&1 | Select-String -Pattern "Error|Traceback"
}
"=== 4b. 2x binning (640x360), spiking 10 betas + classical  " + (T)
foreach ($b in "0.12", "0.14", "0.16", "0.18", "0.2", "0.22", "0.25", "0.3", "0.35", "0.4") {
    $d = "$R\scale2\spiking\b$b"; New-Item -ItemType Directory -Force $d | Out-Null
    Settings "$d\settings.json" ('{"spiking": {"sp_theta0": 96.0, "sp_beta": ' + $b + '}}')
    & $py $E run --data data --seqs all --workers $W --scale 2 --skip-mvsec --out $d --impl spiking --tuned "$d\settings.json" --tag "curve_b$b" 2>&1 | Select-String -Pattern "Error|Traceback"
}
& $py $E run --data data --seqs all --workers $W --scale 2 --skip-mvsec --out "$R\scale2\classical" --impl classical --tau-grid 1 2 3 4 5 6 7 8 10 12 2>&1 | Select-String -Pattern "Error|Traceback"
& $py "$S\select_beta_cv.py" --runs "$R\scale2\spiking\b*\curve_b*.json" --out "$R\scale2\cv_spiking_A" 2>&1 | Select-Object -Last 1
& $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "$R\scale2\classical\run.json" --out "$R\scale2\cv_classical_A" 2>&1 | Select-Object -Last 1
"=== CPU queue main part finished  " + (T)

"=== 5. waiting for the GPU queue to finish before the timing run  " + (T)
$until = (Get-Date).AddHours(60)
while (-not (Test-Path "day\jobs\090_gpu_weekend.done") -and (Get-Date) -lt $until) { Start-Sleep 300 }
Start-Sleep 120
"--- other python processes still running: " + ((Get-Process python -ErrorAction SilentlyContinue | Measure-Object).Count - 0)
$tseq = @("CCRs-1-low-100%", "CCRs-3-low-100%", "CCRm-low-100%", "CPNA-low", "CCRs-side-low")
Settings "$R\timing_settings.json" '{"spiking": {"sp_theta0": 96.0, "sp_beta": 0.2}, "classical": {"cl_tau_alarm_s": 4.0}, "hybrid": {"hy_theta": 4.0}}'
foreach ($impl in "spiking", "classical", "hybrid") {
    "--- timing $impl, 426x240 + MVSEC  " + (T)
    & $py $E run --data data --seqs $tseq --out "$R\timing\scale3_$impl" --impl $impl --tuned "$R\timing_settings.json" 2>&1 | Select-String -Pattern "Error|Traceback"
}
foreach ($impl in "spiking", "classical") {
    "--- timing $impl, 640x360  " + (T)
    & $py $E run --data data --seqs $tseq --scale 2 --skip-mvsec --out "$R\timing\scale2_$impl" --impl $impl --tuned "$R\timing_settings.json" 2>&1 | Select-String -Pattern "Error|Traceback"
    "--- timing $impl, 1280x720 (full sensor)  " + (T)
    & $py $E run --data data --seqs "CCRs-1-low-100%" "CCRs-3-low-100%" --scale 1 --skip-mvsec --out "$R\timing\scale1_$impl" --impl $impl --tuned "$R\timing_settings.json" 2>&1 | Select-String -Pattern "Error|Traceback"
}
"=== weekend CPU queue finished  " + (T)
